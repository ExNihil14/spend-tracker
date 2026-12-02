# Continue.md — состояние проекта Spendtrack

Активный срез (обновлён 02.12.2026). Посессионная история — приватный архив
`D:\dev\docs\machine\spendtrack\SESSION_HISTORY.md` (переносы 24.09, 16.10, 12.11).
Бюджет: ≤150 строк; гейт `agent_context_audit.py`. Новое — в «Сейчас»; закрытые этапы
уезжают в архив, а не копятся здесь.

## Сейчас (02.12.2026)
- **02.12 18:30 (review batch gpt-6.2-sol; 429 cooldown):** подготовлены 3 досье — A advisor allow-list,
  B preflight gate, C chat/registry (`agentrouter_review/2026-12-02-advisor-allowlist/`). 24KB → **429
  дважды** (18:24/18:29), серия остановлена; preflight NO-GO до ~19:29. Фикс клиента: parent-dir,
  write-error в usage, retry в `recovery`; preflight блокирует recent 429-retry. Review-выходов пока нет.
- **02.12 (advisor allow-list hardening D-25..D-30/D-33–D-34; no commit):** `validate_facts` теперь
  проверяет `compare.daily`-схему, period/availability-консистентность, порядок и вхождение дат,
  foreign ISO/счётчик, `share_bp` 0..10000, `date.max`, `bool ≠ int`. Red-first тесты
  `tests/test_advisor_facts_allowlist.py` (9); полный контур: **1323 passed, 1 skipped, 102 deselected**;
  ruff/contract/ratchet/cc_ratchet OK. D-22 (нет провайдера) и D-32 (product decision) остаются deferred.
- **25.11 13:58 (phone supervisor events/опрос; no changes):** 3 OC-EVT: 17.11 12:50, 25.11 13:58 ×2;
  phone-side ранее подтверждал hourly restart by design (`watch --limit 3600`), не fault; опрос
  «Что именно сломано» адресован owner. Laptop bridge жив (PID 10744); capture listener 8767
  PID 14432 (start 13:58:41), в логе только startup. DB: 0 транзакций с 16.11, 8 demo (max 11.09),
  `capture_idempotency` 0; новых POST/409 нет. Live/ACL/DNS не менял.
- **16.11 12:12 (mobile data/DNS facts; no changes):** телефон на мобильных данных с Tailscale
  теряет общий интернет, capture по 443 работает. Факты с ноутбука: exit-node не advertise
  (`Self.ExitNodeOption=false`, `AdvertiseRoutes=null`, `ExitNodeID/IP` пусто); phone peer
  `ExitNodeOption=false`. DNS: `Proxied=true` (Override local DNS), global resolvers **none**,
  split `ts.net.` → 199.247.155.53 / 2620:111:8007::53, MagicDNS on. ACL: ровно TCP/443 →
  `100.84.63.2`, других портов/`autogroup:internet` нет. Phone supervisor: 12:05 — hourly
  restart by design (`watch --limit 3600`), не fault; laptop bridge жив (PID 12408).
  Настройки не менял.
- **16.11 13:02 (phone sync; DNS-уточнение):** phone повторяет PASS (`/capture` 200, `/`/`/approve`
  403), ACL только TCP/443 → `100.84.63.2`. Уточнение: `Proxied=true` перехватывает **DNS**
  (не обычный трафик), global resolvers **none**, split `ts.net`; на mobile data это первый
  кандидат. Capture: 0 транзакций за 16.11, 8 demo (max 11.09), `capture_idempotency` 0;
  в capture-логе 16.11 только startup 10:53, новых 409/записей нет. Phone supervisor:
  12:05/13:01 — hourly restart by design (`watch --limit 3600`), не fault; phone bridge
  supervisor 9357 / daemon 9385 / watch 9490, laptop bridge 12408. Настройки не менял.
- **Git:** HEAD `1cf4012` `docs(instructions): compact session-start context and sync state`,
  `origin/main = 1cf4012`, **ahead 0**; bootstrap `2f82606` тоже на remote (`ls-remote`).
  Worktree: uncommitted `continue.md`, `AGENTS.md` (+reward hacking), `spec/PIPELINE.md`
  (safe rollback), `src/spendtrack/advisor/facts.py` + `tests/test_advisor_facts_allowlist.py`
  (D-25..D-30/D-33–D-34); untracked `.opencode/skills/modern-web-guidance/`. Commit/push — по команде.
- **Capture edge (прод):** отдельный `spendtrack capture-serve` на `127.0.0.1:8767` с
  `CaptureOnlyApp`: path/token решаются независимо от `Host`; `/`, `/approve`, `/settings`
  закрыты на edge; каждый POST требует `SPENDTRACK_CAPTURE_TOKEN`. Запуск — user Startup
  `spendtrack-capture-8767.vbs` + 5-мин watchdog, listener PID 14432 (start 25.11 13:58), логи
  `data/capture/`, БД `data/spend.db`, токен из `C:\Users\HP\.spendtrack\capture-token.txt`
  (значение не печатать). Main UI `8766` — только loopback, в Serve не указывается.
- **Serve:** `443 -> http://127.0.0.1:8767`; Funnel off. Tailnet 1 user/2 devices: ноутбук +
  `poco-x7-pro` (`100.113.37.110`) online 13.11 13:40, тот же owner. Owner-only ACL **применён
  13.11**: `netmap` — ровно одно правило TCP/443 на `100.84.63.2`, allow-all `*:0-65535` исчез;
  `SrcIPs` включает телефон (IPv4+IPv6), `Peers` содержит телефон. Phone GET: `/capture` 200,
  `/` и `/approve` 403, CSP/no-store. Evidence: `TAILSCALE_ACL_OWNER_ONLY_2026-11-13.json`,
  `AGENT_ENVIRONMENT_PLAN.md` (13.11 13:43).
- **Capture pilot anomaly 13.11 13:56:** телефон показал 409 «Кофе — client_id уже использован»;
  read-only `data/spend.db` (из launch env): 0 транзакций за сегодня, 0 «Кофе», 8 демо-транзакций
  (max 2026-09-11); `capture_idempotency` — 0, tx_id=0 — 0, orphan — 0. Reservation нет, live DB
  не правил. План: fresh private tab / новый `client_id`, один POST; при повторе 409 — прислать
  `client_id` + payload для read-only разбора; токен не читать.
- **Live gate 12.11 PASS:** local/public non-ASCII token **401**; `/capture` **200**;
  `/` и `/static/../approve` **403**; tokenless POST **401**; valid token + `{}` **422**.
  UI smoke 11.11 (390×844 через Serve): `/capture` 200, остальные пути 403, ошибок assets/CSP/JS
  нет; токен не вводился, POST не отправлялся. Evidence:
  `D:\dev\docs\machine\agentrouter_review\2026-11-11-capture-edge\LIVE_GATE_2026-11-12.md`,
  `...\2026-11-09-capture-security\LIVE_UI_SMOKE_2026-11-11.md`.
- **Гейты:** pytest **1323 passed, 1 skipped, 102 deselected**; edge **20 passed**; ruff,
  `contract_delta check`, `ratchet`/`cc_ratchet` — OK (02.12).
- **Ревью:** free `arch-reviewer` — новых P0/P1 нет, `ACCEPTABLE-WITH-NOTES`; `SEC-01`
  (non-ASCII token → 401, не 500) и F10 (non-UTF-8 token-file → fail-closed rc=2) закрыты TDD.
  AgentRouter: политика 02.12 — только `gpt-6.2-sol` + preflight, без fallback; Astra 403,
  deepseek — canary only. Evidence: `D:\dev\docs\machine\agentrouter_review\2026-11-11-capture-edge\RESULT_2026-11-11.md`.
- **Bootstrap:** `start-capture-8767.ps1` (foreign-port → rc=2, missing token → rc=1 с логом),
  `capture-watchdog.ps1` (`$LASTEXITCODE` → `watchdog.log`), `install-capture-startup.ps1`
  (WMI-запуск) — оффлайн-тест `capture_autostart_test.py` **10/10 PASS**; в git не закоммичены.

## Следующие шаги (по приоритету)
1. **Remote CI — DONE 02.12:** push CI `43309587316` success; Dependabot `46651331578`/`46651331568`
   success; PR CI `45393233355` success. Красных нет.
2. **Телефон в tailnet — DONE 13.11:** `poco-x7-pro` (`100.113.37.110`) online, same owner;
   `netmap` подтвердил IP в `SrcIPs`/`Peers`, ACL owner-only.
3. **Телефонный пилот** (owner): `https://<tailnet-host>/capture` (хост — в приватном runbook),
   токен из защищённого файла; проверить добавление траты и `spendtrack count`. ACL уже применён.
   Runbook: `D:\dev\docs\machine\PWA_CAPTURE_OWNER_RUNBOOK_2026-11-01.md`.
4. **Bootstrap commit** capture-скриптов + теста — по отдельной команде owner.
5. **Advisor allow-list — DONE 02.12:** D-25..D-30/D-33–D-34 закрыты TDD (`tests/test_advisor_facts_allowlist.py`);
   D-22 (нет провайдера) и D-32 (product decision) остаются deferred — `DEFERRED_TRIAGE_2026-11-01.md`.
6. Опционально (нужен elevation): boot-before-logon task/NSSM для edge; чистка legacy capture-env
   в основном NSSM-сервисе.

## Блокеры / owner-gated
- Телефонный пилот — только owner; ACL применён 13.11; push обоих репо уже на remote.
- Boot-service и NSSM cleanup — elevation; OS-lane (BitLocker, ESU/0patch, BIOS F.41, uTorrent) —
  отдельные owner-решения.
- Legacy junction `D:\Android_SDK\Sdk` — удаление только после подтверждения и `cmd /c rmdir`.
- AgentRouter: ревью только `gpt-6.2-sol` с `agentrouter_review_preflight.py` (ADR-0002); Astra — 403;
  после 405/429/402 — стоп, без смены модели. Текущий батч A/B/C ждёт cooldown ~19:29 (429 18:29).

## Backlog (не в текущем deliverable)
- Advisor deferred: D-22 (нет провайдера), D-32 (product decision); остальные D-25..D-30/D-33–D-34
  закрыты 02.12 — `D:\dev\docs\machine\DEFERRED_TRIAGE_2026-11-01.md`.
- Remote CI проверен 02.12 — зелёный (CI/Dependabot/PR); Dependabot: **#13** (setup-uv) — 5/5 checks
  SUCCESS; **#10/#8** — `lint-and-test` FAILURE на `scripts/bench.py::seed 13→14` (устаревшая база
  ветки, не суть bump) → нужен `@dependabot rebase`/close, решение owner. PR #6 (setup-uv) — история.

## Известные ограничения/грабли
- Правка юзера → merchant_cache + few-shot (правит будущий импорт).
- Не запускать qwen 7b одновременно с dev-сервером (GTX 1050 4GB).
- «Готово» без фактической проверки не принимается: diff/запуск/UI — факт, а не отчёт.
- Демо-стенд 8799 — только с `SPENDTRACK_DB_PATH=data/demo.db` (иначе молча прод-БД;
  см. `spec/PIPELINE.md`).
- Инженерные грабли/уроки — `spec/PIPELINE.md`, `spec/TESTING.md`, `spec/ARCHITECTURE.md`.

## Канон (не дублируем)
- Ключевые решения — `AGENTS.md` §«Ключевые решения» + `spec/ARCHITECTURE.md`.
- Git-процесс — `AGENTS.md` §«Git-процесс»; commit/push только по команде owner.

## Возврат к работе
- Порядок: `AGENTS.md` → `D:\dev\docs\machine\AGENT_ENVIRONMENT_PLAN.md` (статус) → этот файл →
  `CONTEXT.md` → `spec/` по задаче. Handoff — если сессия длинная или контекст > ~150K.
