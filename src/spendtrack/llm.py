from __future__ import annotations

import ipaddress
import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from openai import OpenAI

from spendtrack.config import Settings, load_settings
from spendtrack.redact import redact
from spendtrack.resilience import CircuitBreaker

log = logging.getLogger("spendtrack")

REQUEST_TIMEOUT_S = httpx.Timeout(30.0, connect=3.0)  # read=30 (батч), connect=3 (мёртвый порт)

# Включающие LLM переменные — ЕДИНЫЙ источник списка: им же чистит окружение гард «нулевой сети»
# (tests/test_offline.py) и сверяется раздел «Как выключить» в PRIVACY.md (test_docs_consistency).
# SPENDTRACK_ALLOW_LOCAL_LLM читается напрямую из os.environ (_allow_local_llm), остальные — поля
# Settings (env_prefix SPENDTRACK_). Маска `SPENDTRACK_LLM_*` не покрывает OPENROUTER/FREEL/ALLOW —
# буквальное «удалите SPENDTRACK_LLM_*» оставляет free-режим включённым (wave13 fb_d, C1).
LLM_ENV_VARS = (
    "SPENDTRACK_LLM_PROVIDER",
    "SPENDTRACK_LLM_BASE_URL",
    "SPENDTRACK_LLM_MODEL",
    "SPENDTRACK_LLM_API_KEY",
    "SPENDTRACK_OPENROUTER_API_KEY",
    "SPENDTRACK_FREEL_LLM_API_KEY",
    "SPENDTRACK_ALLOW_LOCAL_LLM",
)

_breakers: dict[str, CircuitBreaker] = {}
_br_lock = threading.Lock()
# W2 ресёрча ошибок: последний сбой по провайдеру (тип + время) — для llm-status; без тел/промптов.
# Astra site_tail 05.10: публикация/чтение — под локом, «старая» запись не затирает более новую.
_err_lock = threading.Lock()
_last_errors: dict[str, dict] = {}


@dataclass(frozen=True)
class LLMProvider:
    """Неизменяемое описание провайдера: куда идти, что запрашивать и с каким ключом."""

    base_url: str
    model: str
    api_key: str
    source: str  # byo | ollama | primary | fallback | deepseek | override
    local: bool = False


def _breaker(source: str) -> CircuitBreaker:
    with _br_lock:
        if source not in _breakers:
            _breakers[source] = CircuitBreaker(source, fail_threshold=3, recovery_s=1800.0)
        return _breakers[source]


def _mark_error(source: str, err_type: str) -> None:
    """Публикация последнего сбоя провайдера (тип + время) — под локом, «старая» запись не затирает новую.

    Astra site_tail 05.10: без синхронизации медленный поток мог опубликовать сбой ПОЗЖЕ более нового
    (диагностика врала); время берём внутри критической секции. HTTP-вызов под лок не помещаем.
    """
    now = time.time()
    with _err_lock:
        prev = _last_errors.get(source)
        if prev is None or now >= prev.get("at", 0.0):
            _last_errors[source] = {"type": err_type, "at": now}


def _env_key_for(base_url: str, cfg: Settings) -> str:
    """Ключ по ТОЧНОМУ origin (S13, Astra 01.10): подстрока «openrouter» в чужом URL
    (query/путь/хост-обманка) больше не получает OpenRouter-ключ."""
    host = (urlparse(base_url).hostname or "").lower()
    if host == "openrouter.ai" or host.endswith(".openrouter.ai"):
        return cfg.openrouter_api_key
    return cfg.freel_llm_api_key


def _is_local(url: str) -> bool:
    """Локальность по IP-адресу (loopback-диапазон), а не по трём строкам (Astra 01.10, S14).

    127.0.0.2–127.255.255.255 — тоже loopback; строка «localhost» поддерживается отдельно.
    """
    host = (urlparse(url).hostname or "").lower()
    if not host:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _allow_local_llm() -> bool:
    """Локальные эндпоинты (shim) — только явный opt-in: они тоже проксируют наружу."""
    return os.environ.get("SPENDTRACK_ALLOW_LOCAL_LLM", "").strip().lower() in ("1", "true", "yes")


def _resolve_ollama(cfg: Settings, base: str, model: str, key: str) -> tuple[LLMProvider, ...]:
    """Пресет ollama: только loopback-адрес (Astra 01.10, C4).

    Для удалённого сервера нужен явный BYO (SPENDTRACK_LLM_BASE_URL без provider).
    """
    base = base or cfg.llm.offline.base_url
    if not _is_local(base):
        log.warning("llm: ollama-пресет с нелокальным base_url=%r — отказ "
                    "(для внешнего сервера используйте BYO)", base)
        return ()
    return (LLMProvider(base, model or cfg.llm.offline.model, key or "no-key", "ollama", True),)


def resolve_providers(cfg: Settings | None = None) -> tuple[LLMProvider, ...]:
    """Чистый резолв провайдеров без сети (тестируемый): BYO/Ollama → free-цепочка → ().

    Приоритет: BYO-эндпоинт пользователя (SPENDTRACK_LLM_BASE_URL или пресет ollama)
    полностью вытесняет free-цепочку — данные уходят ровно туда, куда указал пользователь,
    без «тихих» фолбэков в чужое облако. Пустой результат = офлайн-режим.

    C4 (Astra 01.10): неизвестное непустое имя провайдера — тоже пустой результат (fail-closed),
    а не тихий откат в free-цепочку при сохранённом облачном ключе.
    """
    cfg = cfg or load_settings()
    provider = (cfg.llm_provider or "").strip().lower()
    base = (cfg.llm_base_url or "").strip()
    model = (cfg.llm_model or "").strip()
    key = (cfg.llm_api_key or "").strip()

    if provider == "ollama":  # локальный пресет: полностью на своей машине
        return _resolve_ollama(cfg, base, model, key)

    if provider and not base:
        log.warning("llm: неизвестный SPENDTRACK_LLM_PROVIDER=%r — LLM выключен "
                    "(ожидается 'ollama' или BYO через SPENDTRACK_LLM_BASE_URL)", provider)
        return ()

    if base:  # BYO: явное согласие пользователя, ALLOW_LOCAL_LLM не требуется
        local = _is_local(base)
        if not model:  # без явной модели берём осмысленный дефолт и предупреждаем
            model = cfg.llm.offline.model if local else cfg.llm.primary.model
            log.warning("llm: SPENDTRACK_LLM_MODEL не задан — использую %r (укажите модель вашего сервера)",
                        model)
        return (LLMProvider(base, model, key or "no-key", "byo", local),)

    chain = (
        (cfg.llm.primary.base_url, cfg.llm.primary.model,
         _env_key_for(cfg.llm.primary.base_url, cfg), "primary"),
        (cfg.llm.fallback.base_url, cfg.llm.fallback.model,
         _env_key_for(cfg.llm.fallback.base_url, cfg), "fallback"),
        (cfg.llm.deepseek.base_url, cfg.llm.deepseek.model, "", "deepseek"),
    )
    providers = []
    for base_url, model_name, api_key, source in chain:
        local = _is_local(base_url)
        if local:  # шимы-прокси наружу — только явный opt-in (ключ сам по себе не согласие)
            if _allow_local_llm():
                # "no-key": локальные шимы (3001/3201) авторизацию не проверяют, а openai-SDK
                # требует непустой api_key; так работало и до BYO (deepseek-шим без ключа).
                providers.append(LLMProvider(base_url, model_name, api_key or "no-key", source, True))
        elif api_key:
            providers.append(LLMProvider(base_url, model_name, api_key, source, False))
    return tuple(providers)


def _safe_origin(url: str) -> str:
    """Безопасный origin для статуса: scheme://host[:port] — без userinfo/query/path (S15, Astra 01.10).

    `base_url` может содержать пароль, query-token или секрет в пути — в диагностику он не попадает.
    """
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(url)
    except ValueError:
        return "?"
    if not parts.scheme or not parts.hostname:
        return "?"
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname}{port}"


def llm_status(cfg: Settings | None = None) -> dict[str, Any]:
    """Текущий режим LLM без сети и без секретов (для CLI/диагностики).

    Возвращает новый dict на каждый вызов; внутреннее состояние модуля не шарится (значение-снимок),
    включая диагностику W2: состояние breaker и последний сбой по провайдеру (тип + время).
    ВАЖНО (Astra site_tail 05.10): диагностика process-local — история другого процесса (serve/CLI) здесь
    не видна; «последний сбой» относится к текущему процессу.
    """
    cfg = cfg or load_settings()
    providers = resolve_providers(cfg)
    if not providers:
        return {"mode": "off", "providers": [],
                "note": "LLM выключен: данные не покидают машину, спорные строки — в очередь"}
    first = providers[0]
    mode = first.source if first.source in ("byo", "ollama") else "free"
    with _err_lock:  # согласованный снимок last_error (breaker читается под своим локом в state())
        last_errors = {src: dict(err) for src, err in _last_errors.items()}
    return {
        "mode": mode,
        "providers": [
            {"source": p.source, "base_url": _safe_origin(p.base_url), "model": p.model,
             "local": p.local, "has_key": p.api_key != "no-key",
             "breaker": _breaker(p.source).state(),
             "last_error": last_errors.get(p.source)}
            for p in providers
        ],
    }


def call_llm(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 400,
    temperature: float = 0.1,
    endpoint_override: str | None = None,
    model_override: str | None = None,
) -> dict[str, Any]:
    """Вызов LLM. Возвращает {'content': str, 'model': str, 'source': str}.

    Offline-first: провайдер участвует только если он задан явно — BYO (SPENDTRACK_LLM_BASE_URL /
    пресет ollama — свой ключ/сервер пользователя) или free-канал с ключом (локальные шимы — с
    SPENDTRACK_ALLOW_LOCAL_LLM=1). Без этого сеть не трогается вообще — неизвестные операции
    уходят в очередь подтверждения. BYO вытесняет free-цепочку и в неё не откатывается.

    `endpoint_override` — внутренний механизм (тесты/диагностика): ключ подбирается по URL, локальный
    хост требует ALLOW_LOCAL_LLM=1 (в отличие от BYO-конфига пользователя, где согласие уже явное).
    """
    cfg = load_settings()
    providers = list(resolve_providers(cfg))

    if endpoint_override:
        key = _env_key_for(endpoint_override, cfg)
        local = _is_local(endpoint_override)
        if (local and _allow_local_llm()) or (not local and key):
            providers.insert(0, LLMProvider(
                endpoint_override, model_override or cfg.llm.primary.model,
                key or "no-key", "override", local,
            ))
    if not providers:
        log.info("llm: провайдеры не настроены — офлайн-режим (сеть не трогаем)")
        return {"content": "", "model": "none", "source": "offline"}

    for provider in providers:
        br = _breaker(provider.source)
        if not br.allowed():
            log.info("llm[%s]: circuit open — пропуск без вызова", provider.source)
            continue
        try:
            # S1 (ревью 28.09): SDK-ретраи выключены — повторы делает цепочка провайдеров + брейкер,
            # иначе один провайдер = до 3 запросов × timeout и «тройной» износ лимитов free-канала.
            # Опт-аут redaction (`SPENDTRACK_LLM_REDACT=0`) допустим только для доверенного
            # прямого local-инференса (ollama). Loopback-шимы могут форвардить payload
            # наружу, поэтому им opt-out не доверяем; удалённые провайдеры — всегда redact.
            raw_local = provider.local and provider.source == "ollama"
            outbound_system = system_prompt if raw_local else redact(system_prompt)
            outbound_user = user_prompt if raw_local else redact(user_prompt)
            client = OpenAI(base_url=provider.base_url, api_key=provider.api_key,
                            timeout=REQUEST_TIMEOUT_S, max_retries=0)
            try:
                resp = client.chat.completions.create(
                    model=provider.model,
                    messages=[
                        {"role": "system", "content": outbound_system},
                        {"role": "user", "content": outbound_user},
                    ],
                    max_tokens=max_tokens,
                    temperature=temperature,
                )
            finally:
                # S12 (Astra 01.10): HTTP-клиент закрываем всегда — соединения не зависят от GC
                client.close()
            content = resp.choices[0].message.content or ""
            if not content.strip():
                # S10 (Astra 01.10): HTTP-200 с пустым телом — не «успех»: breaker не закрываем,
                # fallback должен иметь шанс; пустой ответ бесполезен вызывающему коду.
                log.warning("llm[%s]: пустой ответ — трактуем как сбой", provider.source)
                _mark_error(provider.source, "empty_response")
                br.report_failure()
                continue
            br.report_success()
            return {"content": content, "model": provider.model, "source": provider.source}
        except Exception as e:  # noqa: BLE001
            # S2: сбой виден в логе (тип ошибки; тело ответа не логируем — там может быть эхо промпта)
            log.warning("llm[%s]: %s", provider.source, type(e).__name__)
            _mark_error(provider.source, type(e).__name__)
            br.report_failure()
            continue

    return {"content": "", "model": "none", "source": "failed"}


def parse_llm_json(raw: str) -> dict | None:
    """Парсит JSON из ответа LLM; возвращает dict или None.

    S9 (Astra 01.10): если тело — валидный JSON, но не объект (массив/скаляр), возвращаем None
    сразу: regex-фолбэк не должен «выковыривать» объект из массива, обходя запрет не-объектного JSON.
    """
    if not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        pass
    else:
        return parsed if isinstance(parsed, dict) else None
    import re
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if m:
        try:
            parsed = json.loads(m.group())
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return None
