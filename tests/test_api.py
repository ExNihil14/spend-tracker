from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from spendtrack.csv_import import MAX_AMOUNT_KOPECKS
from spendtrack.main import _setup_logging, app
from spendtrack.store import Store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """API-тесты против временной БД через env (pydantic-settings читает SPENDTRACK_DB_PATH)."""
    monkeypatch.setenv("SPENDTRACK_DB_PATH", str(tmp_path / "api.db"))
    return TestClient(app)


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "transactions": 0}


def test_get_one_returns_whitelist_only(client):
    """get_one (тикет 03.10): ответ — только публичные поля; служебная внутрянка не утекает."""
    tx_id = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-123.45",
    }).json()["id"]

    body = client.get(f"/api/transactions/{tx_id}").json()
    assert set(body) == {
        "id", "date", "description", "amount_kopecks", "currency", "category",
        "category_llm", "category_source", "confidence", "merchant",
        "review_status", "created", "updated",
    }
    assert not {"fingerprint", "account_anon", "export_rowid", "import_batch"} & set(body)


def test_create_json_body_limit_413(client, monkeypatch):
    """Dash 4.8 (тикет 03.10): тело POST /api/transactions ограничено ДО парсинга JSON."""
    monkeypatch.setattr("spendtrack.routers.api.MAX_JSON_BYTES", 100)
    r = client.post("/api/transactions",
                    json={"date": "2026-09-12", "description": "x" * 200, "amount": "-1"})
    assert r.status_code == 413


def test_import_json_over_limit_hx_fragment(client, monkeypatch):
    """HX-413 (тикет 03.10): переразмерный JSON в /api/import для htmx — фрагмент, а не сырой 413."""
    monkeypatch.setattr("spendtrack.routers.api.MAX_CSV_BYTES", 10)
    r = client.post("/api/import", json={"bank": "auto", "csv": "x" * 100},
                    headers={"hx-request": "true"})
    assert r.status_code == 200 and "Ошибка импорта" in r.text


def test_chunked_json_without_content_length_limit(client, monkeypatch):
    """Chunked stream without Content-Length must be bounded before model validation."""
    monkeypatch.setattr("spendtrack.routers.api.MAX_JSON_BYTES", 100)
    body = (
        b'{"date":"2026-09-12","description":"' + b"x" * 140
        + b'","amount":"-1"}'
    )
    r = client.post(
        "/api/transactions",
        content=iter([body[:100], body[100:]]),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 413


def test_import_chunked_json_without_content_length_413(client, monkeypatch):
    """Import JSON is also stream-bounded when the client omits Content-Length."""
    monkeypatch.setattr("spendtrack.routers.api.MAX_CSV_BYTES", 10)
    body = b'{"bank":"auto","csv":"' + b"x" * 100 + b'"}'
    r = client.post(
        "/api/import",
        content=iter([body[:40], body[40:]]),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 413


def test_api_budgets(client):
    """Бюджеты: настройка через /settings, прогресс через GET /api/budgets (месяц последней транзакции)."""
    r = client.post("/settings/budgets", data={"category": "groceries", "amount": "2000"})
    assert r.status_code == 200
    client.post("/api/transactions", json={"date": "2026-09-10", "description": "ЛЕНТА", "amount": "-500"})
    body = client.get("/api/budgets?month=2026-09").json()
    assert body["month"] == "2026-09"
    item = {i["category"]: i for i in body["items"]}["groceries"]
    assert (item["budget_k"], item["spent_k"], item["pct"]) == (200_000, 50_000, 25.0)

    body2 = client.get("/api/budgets").json()  # месяц не задан → из последней транзакции
    assert body2["month"] == "2026-09"


def test_logging_idempotent():
    """Повторный вызов _setup_logging() не плодит handler'ы (дублирование строк в файле)."""
    before = list(logging.getLogger("spendtrack").handlers)
    _setup_logging()
    _setup_logging()
    after = list(logging.getLogger("spendtrack").handlers)
    assert len(after) == max(len(before), 1)  # 1 настроенный handler, не 2


def test_create_transaction_rule_category(client):
    r = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-123.45",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["category"] == "groceries"
    assert body["source"] == "rule"


def test_create_transaction_htmx_form(client):
    """htmx-форма шлёт application/x-www-form-urlencoded, а не JSON."""
    r = client.post("/api/transactions", data={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-123.45",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["category"] == "groceries"


def test_create_transaction_hx_request_html(client):
    """htmx-запрос (HX-Request: true) должен вернуть HTML-фрагмент, JSON-API не трогаем."""
    head = {"hx-request": "true"}
    r = client.post("/api/transactions", data={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-123.45",
    }, headers=head)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "Добавлено" in r.text
    assert "groceries" in r.text


def test_create_transaction_hx_duplicate_reports_honestly(client):
    """HELP1 #2 (wave13): htmx-коллизия отпечатка (id=None) — «Не добавлено…уже есть»,
    а не тихое «Добавлено» (паритет с CLI `dup`)."""
    head = {"hx-request": "true"}
    form = {"date": "2026-09-12", "description": "ДУБЛЬ КОФЕ", "amount": "-123.45"}
    first = client.post("/api/transactions", data=form, headers=head)
    assert first.status_code == 200 and "Добавлено:" in first.text

    second = client.post("/api/transactions", data=form, headers=head)
    assert second.status_code == 200
    assert "Не добавлено" in second.text and "уже есть" in second.text
    assert "Добавлено:" not in second.text


def test_create_transaction_hx_duplicate_db_count_is_one(client):
    """fb_b №5 (тест-пакет 0005): «уже есть» — не только текст ответа: в БД ровно одна строка
    (count(*)=1), повторный htmx-пост не создаёт скрытый дубль."""
    head = {"hx-request": "true"}
    form = {"date": "2026-09-12", "description": "ДУБЛЬ СЧЁТ", "amount": "-123.45"}
    assert "Добавлено:" in client.post("/api/transactions", data=form, headers=head).text
    assert "Не добавлено" in client.post("/api/transactions", data=form, headers=head).text

    store = Store(Path(os.environ["SPENDTRACK_DB_PATH"]))  # путь задан фикстурой client
    try:
        count = store.conn.execute(
            "SELECT COUNT(*) c FROM transactions WHERE description='ДУБЛЬ СЧЁТ'").fetchone()["c"]
    finally:
        store.close()
    assert count == 1, f"дубль htmx-поста создал {count} строк"


def test_patch_category(client):
    tx = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-50.00",
    }).json()
    assert tx["id"] is not None
    r = client.patch(f"/api/transactions/{tx['id']}", json={"category": "household"})
    assert r.status_code == 200
    assert r.json()["ok"] is True


def test_patch_invalid_category_422(client):
    tx = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-50.00",
    }).json()
    r = client.patch(f"/api/transactions/{tx['id']}", json={"category": "hacker_cat"})
    assert r.status_code == 422


def test_import_error_fragment_is_alert(client):
    """W2 ресёрча ошибок: ошибка импорта (HX) — role=alert (скринридер озвучит, не только цвет)."""
    r = client.post("/api/import", json={"bank": "auto", "csv": "Дата проводки;Назначение;Сумма\n01.09.2026;ЛЕНТА;100\n"},
                    headers={"hx-request": "true"})
    assert r.status_code == 200 and 'role="alert"' in r.text


def test_import_endpoint(client):
    csv_data = "Дата;Сумма операции;Категория;Описание;Счёт\n02.09.2026;-1200,00;Транспорт;UBER MUNCHEN;4081781"
    r = client.post("/api/import", json={"bank": "tinkoff", "csv": csv_data})
    assert r.status_code == 200
    assert r.json()["added"] == 1


def test_pending_count(client):
    client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "СТРОЙКАОПТ X", "amount": "-50.00",
    })
    r = client.get("/api/pending-count")
    assert r.status_code == 200
    assert r.json()["count"] >= 0


def test_index_category_and_search_filters(client):
    client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-50.00",
    })
    r = client.get("/?category=groceries")
    assert r.status_code == 200
    assert "ЛЕНТА" in r.text
    r2 = client.get("/?category=household")
    assert r2.status_code == 200
    assert "ЛЕНТА" not in r2.text
    assert "Ничего не найдено по этому фильтру" in r2.text
    r3 = client.get("/?q=ЛЕНТА")
    assert r3.status_code == 200
    assert "ЛЕНТА" in r3.text
    assert "СТРОЙКАОПТ" not in r3.text


def test_import_hx_request_returns_html(client):
    """htmx-форма импорта шлёт HX-Request → получает HTML-фрагмент, не JSON."""
    csv_data = "Тип операции;Дата;Номер карты;Статус;Сумма операции;Валюта операции;Описание\n" \
               "Перевод с карты;20.02.2026;****1234;Выполнено;-1 234,56;RUB;ЛЕНТА\n"
    r = client.post("/api/import", json={"bank": "sber", "csv": csv_data},
                    headers={"HX-Request": "true"})
    assert r.status_code == 200
    assert "<p" in r.text
    assert "+1 добавлено" in r.text
    assert "банк=sber" in r.text
    assert "<script" not in r.text


def test_import_json_client_gets_json(client):
    """Обычный JSON-клиент (curl/CLI) → JSON, не фрагмент."""
    csv_data = "Дата;Сумма операции;Категория;Описание;Счёт\n02.09.2026;-1200,00;Транспорт;UBER MUNCHEN;4081781"
    r = client.post("/api/import", json={"bank": "tinkoff", "csv": csv_data})
    assert r.status_code == 200
    assert isinstance(r.json(), dict)
    assert r.json()["added"] >= 1
    assert "<p" not in r.text

def test_import_limit_json_413(client):
    """Файл больше лимита → 413 с понятным текстом (а не 500)."""
    cyrillic = "ф" * (10 * 1024 * 1024 // 2 + 10)  # >10 МБ в байтах
    r = client.post("/api/import", json={"bank": "sber", "csv": cyrillic})
    assert r.status_code == 413
    assert "лимит" in r.json()["detail"]


def test_import_limit_htmx_shows_error(client):
    """HTMX-ветка: лимит показывается красным текстом, без 500 (ASCII: 1 байт/символ)."""
    big = "x" * (10 * 1024 * 1024 + 10)
    r = client.post("/api/import", data={"bank": "sber", "csv": big},
                    headers={"hx-request": "true"})
    assert r.status_code == 200
    assert "Ошибка импорта" in r.text


def test_import_hx_format_drift_shows_error_with_hint(client):
    """HTMX-ветка: дрейф формата → красный текст с просьбой прислать образец, БД не тронута."""
    csv_data = "Дата проводки;Назначение;Сумма\n01.09.2026;ЛЕНТА;100\n"
    r = client.post("/api/import", data={"bank": "auto", "csv": csv_data},
                    headers={"hx-request": "true"})
    assert r.status_code == 200
    assert "Ошибка импорта" in r.text
    assert "образец" in r.text
    assert client.get("/health").json()["transactions"] == 0


def test_import_invalid_json_body_gives_400(client):
    """Битое/не-UTF-8 тело: 400 с понятным текстом, а не 500 (live-смоук 21.09)."""
    r = client.post("/api/import", content=b'{"bank":"auto","csv":"\xff\xfe"}',
                    headers={"content-type": "application/json"})
    assert r.status_code == 400
    assert "UTF-8" in r.json()["detail"]


def test_transactions_missing_fields_gives_422(client):
    """Неполный JSON → 422 (валидация), а не 500."""
    r = client.post("/api/transactions", json={"date": "2026-09-12"})
    assert r.status_code == 422


def test_import_json_format_error_status(client):
    """Не-HTML клиент получает JSON со статусом format_error и найденными колонками."""
    csv_data = "Дата проводки;Назначение;Сумма\n01.09.2026;ЛЕНТА;100\n"
    r = client.post("/api/import", json={"bank": "auto", "csv": csv_data})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "format_error"
    assert body["missing_columns"] == []  # банк не определён — конкретной нехватки нет
    assert "Дата проводки" in body["found_columns"]
    assert "образец" in body["message"]


def test_import_hx_report_shows_skipped_and_suspicious(client):
    """HTMX-отчёт: «+N добавлено · пропущено · подозрительно» с причинами."""
    csv_data = ("Дата;Сумма операции;Категория;Описание;Счёт\n"
                "02.09.2026;-1200,00;Транспорт;UBER MUNCHEN;4081781\n")
    r = client.post("/api/import", data={"bank": "auto", "csv": csv_data},
                    headers={"hx-request": "true"})
    assert "Импортировано" in r.text
    assert "+1 добавлено" in r.text
    assert "банк=tinkoff" in r.text


def test_form_missing_required_field_returns_422(client):
    """Форма без обязательного поля → 422 (как JSON-ветка), а не 500 (ресёрч слоёв 23.09)."""
    r = client.post("/api/transactions", data={"description": "БЕЗ СУММЫ"})
    assert r.status_code == 422


def test_import_hx_empty_and_generic_error(client, monkeypatch):
    """HX-ветки импорта: пустой файл и generic-исключение (аудит 23.09, P1)."""
    r = client.post("/api/import", data={"bank": "auto", "csv": ""},
                    headers={"hx-request": "true"})
    assert r.status_code == 200
    assert "Пустой файл" in r.text

    def boom(*args, **kwargs):
        raise RuntimeError("внезапный сбой")

    monkeypatch.setattr("spendtrack.routers.api.import_csv", boom)
    r2 = client.post("/api/import", data={"bank": "auto", "csv": "x"},
                     headers={"hx-request": "true"})
    assert r2.status_code == 200
    assert "Ошибка импорта" in r2.text and "внезапный сбой" in r2.text


def test_import_limit_error_hx_and_json(client, monkeypatch):
    """Лимит импорта: HX → понятный фрагмент, JSON → 413 (ветка api.py:280)."""
    from spendtrack.csv_import import ImportLimitError

    def too_big(*args, **kwargs):
        raise ImportLimitError("CSV превышает лимит 10 МБ (99999999 байт)")

    monkeypatch.setattr("spendtrack.routers.api.import_csv", too_big)
    r_hx = client.post("/api/import", data={"bank": "auto", "csv": "x"},
                       headers={"hx-request": "true"})
    assert r_hx.status_code == 200
    assert "Ошибка импорта" in r_hx.text
    r_json = client.post("/api/import", json={"bank": "auto", "csv": "x"})
    assert r_json.status_code == 413


def _seed_tx(tmp_path, description="АЗС", category_source="llm_pending_review",
             category="other", review_status="pending") -> int:
    """Прямая запись в ту же БД, что у client-фикстуры (env SPENDTRACK_DB_PATH)."""
    s = Store(db_path=tmp_path / "api.db")
    s.add_transaction(date="2026-09-10", description=description, amount_kopecks=-1000,
                      category=category, category_source=category_source, confidence=0.5,
                      category_llm="transport", review_status=review_status)
    tx_id = s.conn.execute("SELECT id FROM transactions ORDER BY id DESC LIMIT 1").fetchone()["id"]
    s.close()
    return tx_id


def test_reviews_count_endpoint(client, tmp_path):
    """GET /api/reviews/count — OOB-бейдж счётчика (аудит 23.09: роут без тестов)."""
    _seed_tx(tmp_path)
    r = client.get("/api/reviews/count")
    assert r.status_code == 200
    assert 'id="pending-count"' in r.text
    assert ">1<" in r.text
    # v2 (29.09): OOB-фрагмент — только семантические токены (soft-чип), без tailwind-палитры
    assert "bg-warn-soft" in r.text and "text-warn" in r.text
    assert "amber" not in r.text


def test_review_and_tx_4xx_branches(client, tmp_path):
    """Ветки ошибок очереди/транзакций: approve/skip 404/409, PATCH/GET 404 (аудит 23.09)."""
    pending_id = _seed_tx(tmp_path)
    approved_id = _seed_tx(tmp_path, description="ЛЕНТА", category_source="rule",
                           category="groceries", review_status="approved")

    assert client.post("/api/reviews/999999/approve", data={"category": "other"}).status_code == 404
    assert client.post(f"/api/reviews/{approved_id}/approve",
                       data={"category": "other"}).status_code == 409
    assert client.post("/api/reviews/999999/skip").status_code == 404
    assert client.post(f"/api/reviews/{approved_id}/skip").status_code == 409
    assert client.patch("/api/transactions/999999",
                        json={"category": "other"}).status_code == 404

    r_ok = client.get(f"/api/transactions/{pending_id}")
    assert r_ok.status_code == 200
    assert r_ok.json()["description"] == "АЗС"
    assert client.get("/api/transactions/999999").status_code == 404


def test_health_503_when_db_unavailable(client, monkeypatch):
    """/health отдаёт 503, если БД не открывается (ветка main.py:104, аудит 23.09)."""
    class BrokenStore:
        def __init__(self, *args, **kwargs):
            raise RuntimeError("db unavailable")

    monkeypatch.setattr("spendtrack.store.Store", BrokenStore)
    assert client.get("/health").status_code == 503


# ── M-6: импорт файлом (multipart) ──────────────────────────────────────────

def test_import_multipart_file_upload(client):
    """CSV из <input type=file> (multipart) импортируется; имя файла — источник партии."""
    csv_data = ("Номер документа;Дата операции;Номер карты;Статус;Сумма операции;"
                "Валюта операции;Категория;Описание\n"
                "1;01.09.2026 10:00;1234;Выполнено;-1 234,56;RUB;Продукты;ЛЕНТА ФАЙЛ\n")
    r = client.post("/api/import", data={"bank": "sber"},
                    files={"file": ("sber.csv", csv_data.encode("utf-8"), "text/csv")})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["added"] == 1
    assert client.get("/health").json()["transactions"] == 1


def test_import_multipart_cp1251_bytes(client):
    """Файл в cp1251 (реальный экспорт Т-Банка) читается байтами без «кракозябр»."""
    csv_data = ("Дата;Сумма операции;Категория;Описание;Счёт\n"
                "02.09.2026;-1200,00;Транспорт;АЗС ЛУКОЙЛ;4081781\n")
    r = client.post("/api/import", data={"bank": "auto"},
                    files={"file": ("tbank.csv", csv_data.encode("cp1251"), "text/csv")})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["bank"] == "tinkoff" and body["added"] == 1


def test_import_multipart_empty_file_falls_back_to_text(client):
    """Пустой file (filename="") не ломает форму: используется текст из textarea."""
    csv_data = ("Дата;Сумма операции;Категория;Описание;Счёт\n"
                "02.09.2026;-1200,00;Транспорт;АЗС ЛУКОЙЛ;4081781\n")
    r = client.post("/api/import", data={"bank": "auto", "csv": csv_data},
                    files={"file": ("", b"", "application/octet-stream")})
    assert r.status_code == 200
    assert r.json()["added"] == 1


def test_import_same_content_different_filename_no_dupes(client):
    """Тот же CSV с другим именем файла — no-op: fingerprint считается по строкам, не по имени (ревью 24.09)."""
    csv_data = ("Дата;Сумма операции;Категория;Описание;Счёт\n"
                "02.09.2026;-1200,00;Транспорт;АЗС ЛУКОЙЛ;4081781\n")
    r1 = client.post("/api/import", data={"bank": "auto"},
                     files={"file": ("first.csv", csv_data.encode("utf-8"), "text/csv")})
    assert r1.json()["added"] == 1
    r2 = client.post("/api/import", data={"bank": "auto"},
                     files={"file": ("second.csv", csv_data.encode("utf-8"), "text/csv")})
    body = r2.json()
    assert body["added"] == 0 and body["dupes"] == 1


# ── Аудит 24.09: валидация create, экранирование, лимит JSON-тела ───────────

def test_create_rejects_bad_amount_and_date(client):
    """«abc» в сумме и не-ISO дата → 422, а не 500/мусор в БД (аудит 24.09)."""
    r1 = client.post("/api/transactions", json={"date": "2026-09-12", "description": "X", "amount": "abc"})
    r2 = client.post("/api/transactions", json={"date": "2026/09/12", "description": "X", "amount": "-10.00"})
    assert r1.status_code == 422 and r2.status_code == 422
    assert client.get("/health").json()["transactions"] == 0


@pytest.mark.parametrize("bad", ["nan", "inf", "1e400", "", "abc"])
def test_create_rejects_unparseable_amount(client, bad):
    """§J-2 (контракт parse_amount): не-число/переполнение/пусто → 422, не 500 и не срыв запроса."""
    r = client.post("/api/transactions",
                    json={"date": "2026-09-12", "description": "X", "amount": bad})
    assert r.status_code == 422, r.text
    assert client.get("/health").json()["transactions"] == 0


def test_create_escapes_description_in_htmx(client):
    """Описание — пользовательский ввод: в htmx-ответе экранируется (аудит 24.09)."""
    r = client.post("/api/transactions",
                    data={"date": "2026-09-12", "description": "<img src=x onerror=alert(1)>ЛЕНТА",
                          "amount": "-10.00"},
                    headers={"hx-request": "true"})
    assert r.status_code == 200
    assert "<img" not in r.text and "&lt;img" in r.text


def test_import_json_body_limit_413(client, monkeypatch):
    """Огромное JSON-тело отсекается по Content-Length до разбора (аудит 24.09)."""
    monkeypatch.setattr("spendtrack.routers.api.MAX_CSV_BYTES", 10)
    r = client.post("/api/import", json={"bank": "auto", "csv": "x" * 100})
    assert r.status_code == 413


# ---- ревью web_api (AgentRouter claude-opus-5, 30.09) ----

def test_create_normalizes_iso_basic_date(client):
    """F1: «20260912» (basic ISO) нормализуется в 2026-09-12 — иначе запись молча выпадает
    из месячных срезов (LIKE 'YYYY-MM%') и бюджетов (MAX(date)[:7])."""
    r = client.post("/api/transactions", json={
        "date": "20260912", "description": "ЛЕНТА", "amount": "-50.00"})
    assert r.status_code == 200
    tx_id = r.json()["id"]
    assert client.get(f"/api/transactions/{tx_id}").json()["date"] == "2026-09-12"


def test_create_rejects_impossible_date(client):
    r = client.post("/api/transactions", json={
        "date": "2026-02-30", "description": "ЛЕНТА", "amount": "-1"})
    assert r.status_code == 422


@pytest.mark.parametrize("body", [b'"x"', b"[]", b"null", b"5"])
@pytest.mark.parametrize("url", ["/api/transactions", "/api/import"])
def test_non_object_json_body_400(client, url, body):
    """F2: JSON-тело не-объект → 400, а не TypeError→500 в функции-«щите»."""
    r = client.post(url, content=body, headers={"content-type": "application/json"})
    assert r.status_code == 400


@pytest.mark.parametrize("bad", ["1e20", "99999999999999999999", "-1e19"])
def test_create_rejects_out_of_range_amount(client, bad):
    """F3: сумма вне int64-безопасного диапазона → 422, а не OverflowError→500 в sqlite."""
    r = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "X", "amount": bad})
    assert r.status_code == 422
    assert client.get("/health").json()["transactions"] == 0


def _rub(kopecks: int) -> str:
    return f"{kopecks // 100}.{kopecks % 100:02d}"


def test_create_rejects_over_limit_amount(client):
    """Dash 4.8: лимит суммы API — тот же санитарный предел, что у CSV-импорта.

    5 млрд ₽ раньше принимались POST /api/transactions, но молча отбрасывались импортом
    как `amount_limit` — одна БД, два входа: рассинхрон ±10^15 vs ±10^11 копеек.
    """
    r = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "X",
        "amount": _rub(5_000_000_000 * 100)})  # 5 млрд ₽ > MAX_AMOUNT_KOPECKS
    assert r.status_code == 422, r.text
    assert client.get("/health").json()["transactions"] == 0


def test_create_accepts_limit_amount(client):
    """Граница санитарного предела (1 млрд ₽ = MAX_AMOUNT_KOPECKS) принимается, лимит+1 коп — нет."""
    r_ok = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "X", "amount": _rub(MAX_AMOUNT_KOPECKS)})
    r_over = client.post("/api/transactions", json={
        "date": "2026-09-13", "description": "X", "amount": _rub(MAX_AMOUNT_KOPECKS + 1)})
    assert r_ok.status_code == 200, r_ok.text
    assert r_over.status_code == 422, r_over.text


def test_form_blank_optional_fields_ok(client):
    """F6: пустое поле формы ≠ «не передано»: blank currency/account не дают 422 и мусор."""
    r = client.post("/api/transactions", data={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-10.00",
        "currency": "", "account": ""})
    assert r.status_code == 200


def test_create_rejects_oversized_description(client):
    """F8: длина строк ограничена (description ≤ 512) — иначе мусор любого размера
    ложится в БД и едет во все отчёты/экспорты."""
    r = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "x" * 600, "amount": "-1"})
    assert r.status_code == 422


def test_validation_422_truncates_input_echo(client):
    """Опционал: эхо input в 422 обрезается — ответ не разрастается до мегабайт."""
    r = client.post("/api/transactions", json={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "9" * 5000})
    assert r.status_code == 422
    assert "9" * 201 not in json.dumps(r.json())


def test_correction_clears_queue_and_survives_approve_all(client, tmp_path):
    """F4: ручная коррекция снимает запись с очереди; approve-all не затирает её LLM-догадкой."""
    tx_id = _seed_tx(tmp_path)
    assert client.get("/api/pending-count").json()["count"] == 1
    r = client.patch(f"/api/transactions/{tx_id}", json={"category": "household"})
    assert r.status_code == 200
    assert r.json()["pending_count"] == 0  # снята с очереди той же правкой
    assert client.post("/api/reviews/approve-all", data={"min_confidence": "0"}).status_code == 200
    body = client.get(f"/api/transactions/{tx_id}").json()
    assert body["category"] == "household"
    assert body["category_source"] == "correction"


def test_create_hx_response_includes_oob_badge(client):
    """Опционал: HX-ответ create несёт OOB-бейдж — счётчик очереди живёт без перезагрузки."""
    r = client.post("/api/transactions", data={
        "date": "2026-09-12", "description": "ЛЕНТА", "amount": "-10.00"},
        headers={"hx-request": "true"})
    assert r.status_code == 200
    assert 'hx-swap-oob="true"' in r.text


def test_import_multipart_oversize_field_hx_fragment(client):
    """Опционал (ревью web_api): multipart-поле больше max_part_size (2×MAX_CSV_BYTES) —
    starlette конвертирует MultiPartException в свой HTTPException(400); htmx должен получить
    красный фрагмент (конвенция ImportLimitError), а не JSON 400/500."""
    big = "x" * (2 * 10 * 1024 * 1024 + 1024)  # > 2*MAX_CSV_BYTES
    r = client.post("/api/import", files={"dummy": ("", b"", "text/plain")},
                    data={"bank": "auto", "csv": big}, headers={"hx-request": "true"})
    assert r.status_code == 200
    assert "Ошибка импорта" in r.text


def test_import_multipart_oversize_field_json_413(client):
    """Тот же случай для JSON-клиента: понятный 413, а не 400 из глубины starlette."""
    big = "x" * (2 * 10 * 1024 * 1024 + 1024)
    r = client.post("/api/import", files={"dummy": ("", b"", "text/plain")},
                    data={"bank": "auto", "csv": big})
    assert r.status_code == 413
    assert "лимит" in r.json()["detail"]


def test_import_generic_error_logged(client, monkeypatch):
    """F5: неожиданный сбой HX-импорта пишется в лог — сейчас это тихий зелёный 200."""
    records: list[logging.LogRecord] = []

    class _Cap(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    def boom(*args, **kwargs):
        raise RuntimeError("boom-import")

    lg = logging.getLogger("spendtrack")
    handler = _Cap()
    lg.addHandler(handler)
    try:
        monkeypatch.setattr("spendtrack.routers.api.import_csv", boom)
        r = client.post("/api/import", json={"bank": "auto", "csv": "a;b\n1;2"},
                        headers={"hx-request": "true"})
        assert r.status_code == 200  # UX для htmx прежний
        assert any(rec.levelno >= logging.ERROR and rec.exc_info is not None
                   and "boom-import" in str(rec.exc_info[1])
                   for rec in records)
    finally:
        lg.removeHandler(handler)
