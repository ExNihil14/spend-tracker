from __future__ import annotations

import pytest

from spendtrack.csv_import import MAX_CSV_BYTES, import_csv, missing_columns, sniff_bank, summarize
from spendtrack.store import parse_amount

SBER_CSV = """Номер документа;Дата операции;Дата платежа;Номер карты;Статус;Сумма операции;Валюта операции;Сумма платежа;Валюта платежа;Категория;Описание
1;01.09.2026 10:00;01.09.2026;1234;Выполнено;-1234,50;RUB;-1234,50;RUB;Продукты;ЛЕНТА
2;01.09.2026 11:00;01.09.2026;1234;Выполнено;250000,00;RUB;250000,00;RUB;Зарплата;ЗАРАБОТНАЯ ПЛАТА
"""

TINKOFF_CSV = """Дата;Сумма операции;Категория;Описание;Счёт
02.09.2026;-1200,00;Транспорт;UBER MUNCHEN;40817810000000000000
02.09.2026;-1549,00;Подписки;NETFLIX.COM;40817810000000000000
"""

YANDEX_CSV = """datetime;operation;amount;currency;category;title;merchant;description
2026-09-02T10:00:00;payment;-12.00;RUB;Транспорт;МЕТРО;МЕТРО;МЕТРО
"""


def _stub_classify():
    """Оффлайн-классификатор для тестов импорта: никогда не ходит в сеть."""

    def classify(tx, store, taxonomy):
        from spendtrack.categorize import categorize_rules_only
        rule = categorize_rules_only(tx, taxonomy, store)
        if rule:
            return {"category": rule, "confidence": 1.0, "merchant": tx.get("merchant"),
                    "reason": "rule", "source": "rule"}
        return {"category": "other", "confidence": 0.5, "merchant": tx.get("merchant"),
                "reason": "stub", "source": "llm_pending_review"}

    return classify


def test_reimport_identical_rows_is_noop(store):
    """Two legitimate identical rows must both persist; re-import adds none."""
    header = SBER_CSV.splitlines()[0]
    row = "1;01.09.2026 10:00;01.09.2026;1234;Выполнено;-1234,50;RUB;-1234,50;RUB;Продукты;ЛЕНТА"
    raw = "\n".join([header, row, row.replace("1;", "2;", 1)]) + "\n"
    first = import_csv(raw, store, classify=_stub_classify())
    assert first["added"] == 2, first
    second = import_csv(raw, store, classify=_stub_classify())
    assert second["added"] == 0, second
    assert second["dupes"] == 2
    assert len(store.list_transactions(limit=100)) == 2


def test_sniff_sber():
    rows = [{"Дата операции": "1", "Описание": "x"}]
    assert sniff_bank(rows) == "sber"


def test_sniff_tinkoff():
    rows = [{"Дата": "1", "Счёт": "c"}]
    assert sniff_bank(rows) == "tinkoff"


def test_sniff_real_headers():
    """Реальные шапки (ресёрч публичных образцов 23.09): email-Сбер → sber; 13-колоночный Т-Банк → tinkoff.

    Раньше реальный Т-Банк («Дата операции» + MCC) опознавался как Сбер и импортировался случайно.
    """
    from synth_bank import SBER_EMAIL_HEADER, TINKOFF_REAL_HEADER

    sber_email = dict.fromkeys(SBER_EMAIL_HEADER.split(";"), "")
    tbank = dict.fromkeys(TINKOFF_REAL_HEADER.split(";"), "")
    assert sniff_bank([sber_email]) == "sber"
    assert sniff_bank([tbank]) == "tinkoff"


def test_real_sber_email_imports(store):
    """Golden-shape Сбера (email-CSV): реальная 12-колоночная шапка, суммы из «валюты счёта», edge `-,01`."""
    from synth_bank import gen_sber_email

    res = import_csv(gen_sber_email(n=5, seed=9), store, classify=_stub_classify())
    assert res["status"] == "ok" and res["bank"] == "sber"
    assert res["added"] == 9  # 5 + доход + возврат + дубль + «В обработке» (в email-CSV статуса нет)

    txs = store.list_transactions(limit=1000)
    assert all(t["currency"] == "RUB" for t in txs)
    assert -1 in [t["amount_kopecks"] for t in txs]  # «-,01» → −1 копейка


def test_real_tinkoff_imports_and_skips_non_ok(store):
    """Golden-shape Т-Банка: 13 колонок (cp1251), не-OK статус пропущен с причиной."""
    from synth_bank import gen_tinkoff_real

    res = import_csv(gen_tinkoff_real(n=5, seed=11, encoding="cp1251"), store,
                     classify=_stub_classify())
    assert res["status"] == "ok" and res["bank"] == "tinkoff"
    assert res["added"] == 8  # 5 + доход + возврат + дубль; «В обработке» пропущена
    assert res["reasons"].get("status") == 1


LATIN_O = chr(0x6F)  # «о» латиницей — PDF-мост Приорбанка может отдать именно её (гомоглиф)


def test_sniff_priorbank_not_sber():
    """Приорбанк: «Дата операции» есть и у Сбера — уникальный маркер («Детализация операции»)
    обязан выигрывать у sber-эвристики (урок «Т-Банк раньше Сбера»)."""
    from synth_bank import PRIORBANK_HEADER

    header = dict.fromkeys(PRIORBANK_HEADER.split(";"), "")
    assert sniff_bank([header]) == "priorbank"


def test_sniff_priorbank_homoglyph_header():
    """Гомоглифы в шапке (латинские o в «oперации») не ломают снеффинг и обязательные колонки."""
    from synth_bank import PRIORBANK_HEADER

    hg = PRIORBANK_HEADER.replace("операции", LATIN_O + "перации")
    header = dict.fromkeys(hg.split(";"), "")
    assert sniff_bank([header]) == "priorbank"
    assert missing_columns("priorbank", list(header)) == []


def test_real_priorbank_imports(store):
    """Приорбанк (образец 14.10): суммы «1,577.92» (запятая-тысячи), знак — из пары
    Списание/Поступление, служебные строки без даты пропущены, проценты — фолбэк описания."""
    from synth_bank import gen_priorbank

    res = import_csv(gen_priorbank(n=10, seed=5), store, classify=_stub_classify())
    assert res["status"] == "ok" and res["bank"] == "priorbank"
    assert res["added"] == 13  # 10 покупок + легитимный дубль + зачисление + проценты
    assert res["reasons"].get("status") == 3  # Входящий/Итого оборотов/Исходящий
    txs = store.list_transactions(limit=1000)
    assert len(txs) == 13
    assert all(t["currency"] == "BYN" for t in txs)
    amounts = [t["amount_kopecks"] for t in txs]
    assert amounts.count(-157_792) == 2  # «1,577.92» → копейки; дубль в один день сохранён
    assert 470_711 in amounts and 246 in amounts  # приходы положительные
    assert any(t["description"] == "Уплата процентов" for t in txs)  # фолбэк «Вид операции»
    assert all(t["account_anon"] for t in txs)  # счёт псевдонимизирован
    assert all(t["date"].startswith("2026-06") for t in txs)


def test_priorbank_yo_header_keeps_account_and_dedup(store):
    """Адъюдикация wave13 S4: шапка «Счёт» (с ё) — тот же счёт: (а) account_anon не теряется,
    (б) реимпорт выписки с альтернативным написанием видит те же операции (дедуп по счёту)."""
    from synth_bank import gen_priorbank

    base = gen_priorbank(n=4, seed=5)
    yo = base.replace("Счет", "Счёт", 1)
    assert "Счёт" in yo.splitlines()[0], "шапка не переименована — тест не о том"

    first = import_csv(base, store, classify=_stub_classify())
    assert first["added"] > 0
    txs = store.list_transactions(limit=1000)
    assert all(t["account_anon"] for t in txs), "счёт потерян при написании «Счет»"

    second = import_csv(yo, store, classify=_stub_classify())
    assert second["added"] == 0, "«Счёт» дал другой отпечаток — счёт потерян в адаптере"
    assert second["dupes"] == first["added"]
    txs2 = store.list_transactions(limit=1000)
    assert all(t["account_anon"] for t in txs2), "счёт потерян при написании «Счёт»"


def test_priorbank_rerun_is_noop(store):
    """Повторный импорт той же выписки — no-op (fingerprint + export_rowid)."""
    from synth_bank import gen_priorbank

    c = _stub_classify()
    assert import_csv(gen_priorbank(n=6, seed=5), store, classify=c)["added"] == 9
    res = import_csv(gen_priorbank(n=6, seed=5), store, classify=c)
    assert res["added"] == 0 and res["dupes"] == 9


@pytest.mark.parametrize("form", ["12,34", "1577,92", "1.577,92", "1 577,92"])
def test_priorbank_amount_drift_is_visible_skip(store, form):
    """C1 (адъюдикация wave13): чужая форма суммы — не тихая сумма, а amount_unparsed.

    Раньше «12,34» → 123400 копеек, «1577,92» → ×100, «1.577,92» → ×1000 вниз — сквозь весь
    конвейер импорта без диагностики. Форма Ф1: «1,577.92» (запятая-тысячи) или «1577.92»;
    всё прочее — видимый пропуск строки.
    """
    from synth_bank import gen_priorbank

    raw = gen_priorbank(n=3, seed=5).replace("ЕВРООПТ;BYN, Минск;1,577.92;",
                                             f"ЕВРООПТ;BYN, Минск;{form};", 1)
    res = import_csv(raw, store, classify=_stub_classify())
    assert res["status"] == "ok"
    assert res["reasons"].get("amount_unparsed") == 1, "дрейф суммы должен быть видимой причиной"
    assert res["added"] == 5  # 6 операций − 1 строка с чужой формой суммы


def test_priorbank_plain_amount_form_accepted(store):
    """C1: форма без группировки («1577.92») — легитимна: та же сумма в копейках."""
    from synth_bank import gen_priorbank

    raw = gen_priorbank(n=3, seed=5).replace("1,577.92", "1577.92")
    res = import_csv(raw, store, classify=_stub_classify())
    assert res["status"] == "ok" and res["added"] == 6
    amounts = [t["amount_kopecks"] for t in store.list_transactions(limit=1000)]
    assert amounts.count(-157_792) == 2  # легитимный дубль сохранён в новой форме


@pytest.mark.parametrize("renamed", ["Обороты Списание", "Поступление"])
def test_priorbank_two_mandatory_amount_columns(store, renamed):
    """C2 (адъюдикация wave13): «Обороты Списание» и «Поступление» — две РАЗНЫЕ обязательные
    колонки. Раньше «или»-группа пропускала переименование одной: списания молча становились
    нулевыми, а без «Поступление» терялись доходы. Теперь дрейф шапки — format_error до адаптера."""
    from synth_bank import gen_priorbank

    raw = gen_priorbank(n=3, seed=5).replace(renamed, "Переименовано", 1)
    assert renamed not in raw.splitlines()[0]
    res = import_csv(raw, store, classify=_stub_classify())
    assert res["status"] == "format_error"
    assert any(renamed in group for group in res["missing_columns"])
    assert store.list_transactions(limit=10) == []


def test_import_sber(store):
    res = import_csv(SBER_CSV, store, classify=_stub_classify())
    assert res["status"] == "ok"
    assert res["added"] == 2
    assert res["dupes"] == 0
    tx = store.list_transactions()
    by_amount = {t["amount_kopecks"]: t for t in tx}
    assert by_amount[parse_amount("-1234.50")]["category"] == "groceries"
    assert by_amount[parse_amount("250000")]["category"] == "income"


def test_import_tinkoff(store):
    res = import_csv(TINKOFF_CSV, store, classify=_stub_classify())
    assert res["bank"] == "tinkoff"
    assert res["added"] == 2


def test_import_rerun_is_noop(store):
    c = _stub_classify()
    assert import_csv(SBER_CSV, store, classify=c)["added"] == 2
    res = import_csv(SBER_CSV, store, classify=c)
    assert res["added"] == 0
    assert res["dupes"] == 2


def test_import_empty(store):
    res = import_csv("", store)
    assert res["status"] == "empty"


def test_same_day_repeat_not_deduped(store):
    """Fable review: два одинаковых кофе в один день — легитимные повторы, не дубли."""
    csv_text = SBER_CSV + "3;01.09.2026 12:00;01.09.2026;1234;Выполнено;-1234,50;RUB;-1234,50;RUB;Продукты;ЛЕНТА\n"
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 3


def test_whitespace_normalized_not_deduped_different(store):
    """Fable review: реэкспорт с изменёнными пробелами = тот же дедуп."""
    csv_text = SBER_CSV.replace(" 10:00", "  10:00   ").replace("ЛЕНТА\n2", "ЛЕНТА\n2")
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 2


def test_sber_thousand_separator_space(store):
    """Реальный Сбербанк: пробел-разделитель тысяч в сумме (-1 234,56)."""
    csv_text = """Номер документа;Дата операции;Дата платежа;Номер карты;Статус;Сумма операции;Валюта операции;Сумма платежа;Валюта платежа;Категория;Описание
1;01.09.2026 10:00;01.09.2026;1234;Выполнено;-1 234,56;RUB;-1 234,56;RUB;Продукты;ЛЕНТА
2;02.09.2026 11:00;02.09.2026;1234;Выполнено;25 000,00;RUB;25 000,00;RUB;Зарплата;ЗАРАБОТНАЯ ПЛАТА
"""
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 2
    by_amount = {t["amount_kopecks"]: t for t in store.list_transactions()}
    assert -123456 in by_amount
    assert 2500000 in by_amount


def test_sber_non_breaking_space_separator(store):
    """Сбер использует NBSP (\\u00a0) как разделитель тысяч в суммах."""
    csv_text = """Номер документа;Дата операции;Дата платежа;Номер карты;Статус;Сумма операции;Валюта операции;Сумма платежа;Валюта платежа;Категория;Описание
1;01.09.2026 10:00;01.09.2026;1234;Выполнено;-1\u00a0234,56;RUB;-1\u00a0234,56;RUB;Продукты;ЛЕНТА
"""
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 1
    assert -123456 in {t["amount_kopecks"] for t in store.list_transactions()}


def test_sber_dates_stored_iso(store):
    """Реальная выписка: DD.MM.YYYY → ISO; иначе month-фильтры и дашборд ломаются."""
    import_csv(SBER_CSV, store, classify=_stub_classify())
    dates = {t["date"] for t in store.list_transactions()}
    assert dates == {"2026-09-01"}
    assert len(store.list_transactions(month="2026-09")) == 2


def test_sber_pending_status_skipped(store):
    """«В обработке» — не проведённая операция, в БД не попадает."""
    csv_text = SBER_CSV + (
        "3;03.09.2026 12:00;03.09.2026;1234;В обработке;-500,00;RUB;-500,00;RUB;Продукты;МАГНИТ\n"
    )
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 2
    assert all("МАГНИТ" not in t["description"] for t in store.list_transactions())


def test_cp1251_bytes_decoded(store):
    """Файл Сбербанка в cp1251: кириллица должна декодироваться (иначе правила/LLM слепнут)."""
    csv_text = (
        "Номер документа;Дата операции;Номер карты;Статус;Сумма операции;Валюта операции;Описание\n"
        "1;01.09.2026 10:00;1234;Выполнено;-100,00;RUB;ЛЕНТА\n"
    )
    res = import_csv(csv_text.encode("cp1251"), store, classify=_stub_classify())
    assert res["added"] == 1
    assert store.list_transactions()[0]["category"] == "groceries"


def test_unicode_minus_amount(store):
    """Экспорт может использовать типографский минус U+2212 — не должен падать."""
    csv_text = SBER_CSV.replace("-1234,50", "\u22121 234,50")
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 2
    assert parse_amount("-1234.50") in {t["amount_kopecks"] for t in store.list_transactions()}


def test_reexport_with_shifted_rows_not_duplicated(store):
    """Новая строка сверху сдвигает позиции — дедуп не должен ломаться (occurrence, не rownum)."""
    c = _stub_classify()
    assert import_csv(SBER_CSV, store, classify=c)["added"] == 2
    header, rows = SBER_CSV.split("\n", 1)
    new_line = "0;30.08.2026 09:00;30.08.2026;1234;Выполнено;-999,00;RUB;-999,00;RUB;Прочее;НОВОЕ\n"
    res = import_csv(header + "\n" + new_line + rows, store, classify=c)
    assert res["added"] == 1  # только новая строка
    assert res["dupes"] == 2


def test_reexport_with_extra_identical_copy_adds_one(store):
    """В файле стало 2 одинаковых покупки (была 1) → добавляется ровно одна."""
    c = _stub_classify()
    import_csv(SBER_CSV, store, classify=c)
    header, rows = SBER_CSV.split("\n", 1)
    dup_line = "9;01.09.2026 10:00;01.09.2026;1234;Выполнено;-1234,50;RUB;-1234,50;RUB;Продукты;ЛЕНТА\n"
    res = import_csv(header + "\n" + dup_line + rows, store, classify=c)
    assert res["added"] == 1
    assert res["dupes"] == 2


YANDEX_CSV = """datetime;operation;amount;currency;category;title;merchant;description
2026-09-02T10:00:00;payment;-1200.00;RUB;Транспорт;UBER MUNCHEN;UBER;Поездка
"""


def test_import_yandex(store):
    """Yandex-адаптер: snapshot формата (ранее не был покрыт)."""
    res = import_csv(YANDEX_CSV, store, classify=_stub_classify())
    assert res["bank"] == "yandex"
    assert res["added"] == 1
    t = store.list_transactions()[0]
    assert t["date"] == "2026-09-02"
    assert t["amount_kopecks"] == -120000
    assert t["description"] in ("Поездка", "UBER MUNCHEN")


def test_comma_delimiter_with_dot_decimal(store):
    """CSV с запятой-разделителем (и точкой в десятичных) — _guess_sep обрабатывает."""
    csv_text = ("Номер документа,Дата операции,Номер карты,Статус,Сумма операции,Описание\n"
                "1,01.09.2026 10:00,1234,Выполнено,-100.00,ЛЕНТА\n")
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 1
    assert store.list_transactions()[0]["amount_kopecks"] == -10000


def test_sber_rejected_status_skipped(store):
    csv_text = SBER_CSV + "4;04.09.2026 12:00;04.09.2026;1234;Отклонено;-700,00;RUB;-700,00;RUB;Продукты;АШАН\n"
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 2
    assert all("АШАН" not in t["description"] for t in store.list_transactions())

def test_csv_size_limit_rejected(store):
    """Файл больше лимита — явная ошибка, а не OOM/тихий парсинг."""
    with pytest.raises(ValueError):
        import_csv("x" * (MAX_CSV_BYTES + 1), store)


def test_absurd_amount_marked_invalid(store):
    """Мусорная сумма (≈100 млрд руб) — в отчёт invalid, в БД не попадает."""
    csv_text = (
        "Номер документа;Дата операции;Номер карты;Статус;Сумма операции;Валюта операции;Категория;Описание\n"
        "1;01.09.2026 10:00;1234;Выполнено;99999999999,99;RUB;Продукты;АНТИКВАРИАТ\n"
        "2;01.09.2026 11:00;1234;Выполнено;-100,00;RUB;Продукты;ЛЕНТА\n")
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["invalid"] == 1
    assert res["added"] == 1
    assert all("АНТИКВАРИАТ" not in t["description"] for t in store.list_transactions())


def test_no_invalid_key_on_clean_import(store):
    res = import_csv(SBER_CSV, store, classify=_stub_classify())
    assert res["invalid"] == 0


def test_size_limit_counts_bytes_not_chars(store):
    """Кириллица = 2 байта/символ: лимит обязан считаться в байтах (P0 ревью 19.09)."""
    cyrillic = "ф" * (MAX_CSV_BYTES // 2 + 1)  # символов ~5 М, байт >10 М
    with pytest.raises(ValueError):
        import_csv(cyrillic, store)


# ── Дрейф формата (P1 #1): явный отчёт вместо тихого мисс-парсинга ───────────

def test_renamed_date_column_reports_format_error(store):
    """Банк переименовал колонку → format_error с просьбой прислать образец, не «0 добавлено»."""
    csv_text = SBER_CSV.replace("Дата операции", "Дата проводки")
    res = import_csv(csv_text, store)
    assert res["status"] == "format_error"
    assert any("Дата операции" in label for label in res["missing_columns"])
    assert "образец" in res["message"]
    assert res["added"] == 0 and store.list_transactions() == []


def test_removed_amount_column_reports_format_error(store):
    csv_text = ("Номер документа;Дата операции;Номер карты;Статус;Валюта операции;Описание\n"
                "1;01.09.2026 10:00;1234;Выполнено;RUB;ЛЕНТА\n")
    res = import_csv(csv_text, store)
    assert res["status"] == "format_error"
    assert any("Сумма операции" in label for label in res["missing_columns"])


def test_unknown_headers_auto_reports_format_error(store):
    """Ни один банк не опознан — явная ошибка, а не молчаливый дефолт на sber."""
    csv_text = "Дата проводки;Назначение;Сумма\n01.09.2026;ЛЕНТА;100\n"
    res = import_csv(csv_text, store)
    assert res["status"] == "format_error"
    assert res["bank"] is None
    assert "found_columns" in res and "Дата проводки" in res["found_columns"]
    assert "образец" in res["message"]


def test_explicit_wrong_bank_reports_format_error(store):
    """Явно не тот банк: Yandex-шапка с bank=sber → format_error (у Сбера нет колонок даты/суммы)."""
    res = import_csv(YANDEX_CSV, store, bank="sber")
    assert res["status"] == "format_error"
    assert res["bank"] == "sber"


def test_unknown_bank_name_reports_format_error(store):
    res = import_csv(SBER_CSV, store, bank="sber2")
    assert res["status"] == "format_error"
    assert "Неизвестный банк" in res["message"]


def test_ambiguous_column_set_imports_without_format_error(store):
    """Колонки без уникальных маркеров подходят нескольким банкам — это не дрейф, импорт работает."""
    csv_text = "Дата;Сумма;Описание\n01.09.2026;-100,00;ЛЕНТА\n"
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["status"] == "ok"
    assert res["added"] == 1


def test_amount_limit_boundary(store):
    """Ровно лимит — импортируется; лимит+1 копейка — в отчёт amount_limit."""
    csv_text = (
        "Номер документа;Дата операции;Номер карты;Статус;Сумма операции;Валюта операции;Категория;Описание\n"
        "1;01.09.2026 10:00;1234;Выполнено;1000000000.00;RUB;Прочее;ЛИМИТ\n"
        "2;01.09.2026 11:00;1234;Выполнено;1000000000.01;RUB;Прочее;СВЕРХ\n")
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["added"] == 1
    assert res["invalid"] == 1
    assert res["reasons"] == {"amount_limit": 1}


def test_missing_columns_helper():
    assert missing_columns("sber", ["Дата операции", "Описание", "Сумма операции"]) == []
    assert missing_columns("sber", ["Дата", "Категория", "Сумма"]) == []
    assert missing_columns("sber", ["Дата операции", "Описание"]) == [
        "Сумма в валюте счета / Сумма в валюте операции / Сумма операции / Сумма"]


# ── Отчёт импорта «добавлено / пропущено / подозрительно» (P1 #2) ────────────

def test_report_counts_skipped_and_suspicious(store):
    csv_text = (
        "Номер документа;Дата операции;Номер карты;Статус;Сумма операции;Валюта операции;Категория;Описание\n"
        "1;01.09.2026 10:00;1234;Выполнено;-100,00;RUB;Продукты;ЛЕНТА\n"            # added
        "2;02.09.2026 10:00;1234;В обработке;-200,00;RUB;Продукты;МАГНИТ\n"        # status
        "3;03.09.2026 10:00;1234;Выполнено;;RUB;Продукты;ПЯТЁРОЧКА\n"              # missing_fields
        "4;04.09.2026 10:00;1234;Выполнено;abc;RUB;Продукты;АШАН\n"                # amount_unparsed
        "5;05/09/2026;1234;Выполнено;-300,00;RUB;Продукты;ОЗОН\n")                # date_unrecognized
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["status"] == "ok"
    assert res["added"] == 1            # только ЛЕНТА: нераспознанную дату не выдумываем (аудит 24.09)
    assert res["skipped"] == 4
    assert res["suspicious"] == 0
    assert res["reasons"] == {"status": 1, "missing_fields": 1, "amount_unparsed": 1,
                              "date_unrecognized": 1}
    assert res["suspicious_reasons"] == {}


@pytest.mark.parametrize("bad_amount", ["nan", "inf", "1e400"])
def test_import_skips_unparseable_amounts(store, bad_amount):
    """§J-2 (контракт parse_amount): 'nan'/'inf'/'1e400' — строка в amount_unparsed, импорт не падает."""
    csv_text = (
        "Номер документа;Дата операции;Номер карты;Статус;Сумма операции;Валюта операции;Категория;Описание\n"
        f"1;01.09.2026 10:00;1234;Выполнено;{bad_amount};RUB;Продукты;ЛЕНТА\n")
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["status"] == "ok" and res["added"] == 0
    assert res["reasons"] == {"amount_unparsed": 1}


# ── Ревью Opus 5.5 (деньги/целостность): календарная дата и Т-Банк «Сумма платежа» ──

def test_import_rejects_invalid_calendar_date(store):
    """31.02/13-й месяц — не «добавлено невидимо»: date_unrecognized (ревью Opus 5.5, P1-4)."""
    csv_text = (
        "Номер документа;Дата операции;Номер карты;Статус;Сумма операции;Валюта операции;Категория;Описание\n"
        "1;31.02.2026 10:00;1234;Выполнено;-100,00;RUB;Продукты;ЛЕНТА\n"
        "2;15.13.2026 10:00;1234;Выполнено;-200,00;RUB;Продукты;МАГНИТ\n")
    res = import_csv(csv_text, store, classify=_stub_classify())
    assert res["status"] == "ok" and res["added"] == 0
    assert res["reasons"] == {"date_unrecognized": 2}


def test_tinkoff_foreign_purchase_uses_payment_amount(store):
    """Зарубежная покупка по рублёвой карте: в ₽-итоги идёт «Сумма платежа» (−950 ₽), не USD-операция
    (ревью Opus 5.5, P1-1)."""
    csv_text = (
        "Дата операции;Дата платежа;Номер карты;Статус;Сумма операции;Валюта операции;"
        "Сумма платежа;Валюта платежа;Кэшбэк;Категория;MCC;Описание;Бонусы (включая кэшбэк)\n"
        "01.09.2026 10:00;01.09.2026;*8305;OK;-10,00;USD;-950,00;RUB;0;Прочее;5411;AMAZON;0\n")
    res = import_csv(csv_text, store, bank="auto", classify=_stub_classify())
    assert res["added"] == 1
    row = store.conn.execute("SELECT amount_kopecks, currency FROM transactions").fetchone()
    assert (row["amount_kopecks"], row["currency"]) == (-95000, "RUB")


def test_tinkoff_incomplete_payment_pair_falls_back_to_operation(store):
    """Неполная пара «платежа» (есть сумма, нет валюты) — берём пару операции целиком, не смешивая
    сумму платежа с чужой валютой (ревью $0, «не подтверждено»)."""
    csv_text = (
        "Дата операции;Дата платежа;Номер карты;Статус;Сумма операции;Валюта операции;"
        "Сумма платежа;Валюта платежа;Кэшбэк;Категория;MCC;Описание;Бонусы (включая кэшбэк)\n"
        "01.09.2026 10:00;01.09.2026;*8305;OK;-10,00;USD;-950,00;;0;Прочее;5411;AMAZON;0\n")
    res = import_csv(csv_text, store, bank="auto", classify=_stub_classify())
    assert res["added"] == 1
    row = store.conn.execute("SELECT amount_kopecks, currency FROM transactions").fetchone()
    assert (row["amount_kopecks"], row["currency"]) == (-1000, "USD")


def test_summarize_mentions_counts_and_reasons(store):
    csv_text = (
        "Номер документа;Дата операции;Номер карты;Статус;Сумма операции;Валюта операции;Категория;Описание\n"
        "1;01.09.2026 10:00;1234;Выполнено;-100,00;RUB;Продукты;ЛЕНТА\n"
        "2;02.09.2026 10:00;1234;В обработке;-200,00;RUB;Продукты;МАГНИТ\n"
        "3;05/09/2026;1234;Выполнено;-300,00;RUB;Продукты;ОЗОН\n")
    res = import_csv(csv_text, store, classify=_stub_classify())
    text = summarize(res)
    assert "+1 добавлено" in text
    assert "2 пропущено" in text and "не проведены банком" in text and "нераспознанная дата" in text
    assert "банк=sber" in text


def test_summarize_format_error_returns_message(store):
    res = import_csv(SBER_CSV.replace("Сумма операции", "Итог"), store)
    assert res["status"] == "format_error"
    assert summarize(res) == res["message"]


def test_summarize_empty():
    assert summarize({"status": "empty"}) == "Пустой файл"


# ── CLI-ветка отчёта ─────────────────────────────────────────────────────────

def test_cli_import_json_format_error(tmp_path, monkeypatch, capsys):
    import json

    bad = tmp_path / "bad.csv"
    bad.write_text("Дата проводки;Назначение;Сумма\n01.09.2026;ЛЕНТА;100\n", encoding="utf-8")
    monkeypatch.setenv("SPENDTRACK_DB_PATH", str(tmp_path / "cli.db"))
    from spendtrack import cli

    assert cli.main(["import", str(bad), "--json"]) == 1
    body = json.loads(capsys.readouterr().out)
    assert body["status"] == "format_error"

    assert cli.main(["import", str(bad)]) == 1
    assert "образец" in capsys.readouterr().err


def test_cli_import_reports_summary(tmp_path, monkeypatch, capsys):
    good = tmp_path / "good.csv"
    good.write_text("Дата;Сумма операции;Категория;Описание;Счёт\n"
                    "02.09.2026;-1200,00;Транспорт;UBER MUNCHEN;4081781\n", encoding="utf-8")
    monkeypatch.setenv("SPENDTRACK_DB_PATH", str(tmp_path / "cli.db"))
    from spendtrack import cli

    assert cli.main(["import", str(good)]) == 0
    out = capsys.readouterr().out
    assert "Импорт:" in out and "добавлено" in out and "банк=tinkoff" in out


def test_import_commits_batch_transaction(store):
    """Импорт — одна транзакция на партию: после импорта открытых транзакций нет."""
    res = import_csv(SBER_CSV, store, classify=_stub_classify())
    assert res["added"] == 2
    assert store.conn.in_transaction is False


def test_import_rolls_back_rows_and_pseudonyms_on_midbatch_failure(store):
    """Регресс (ресёрч слоёв 23.09): pseudonymize не коммитит внутри партии — сбой в середине
    не оставляет ни строк, ни псевдонимов счетов (раньше первый pseudonymize коммитил уже
    добавленные строки, и rollback их не откатывал)."""
    calls = {"n": 0}

    def failing(tx, st, taxonomy):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("сбой классификатора")
        return {"category": "other", "source": "rule", "confidence": 1.0,
                "merchant": None, "review_status": "approved", "category_llm": None}

    with pytest.raises(RuntimeError):
        import_csv(SBER_CSV, store, classify=failing)

    assert store.conn.execute("SELECT COUNT(*) c FROM transactions").fetchone()["c"] == 0
    assert store.conn.execute("SELECT COUNT(*) c FROM account_pseudonyms").fetchone()["c"] == 0
    assert store.conn.execute("SELECT COUNT(*) c FROM import_batches").fetchone()["c"] == 0  # аудит 24.09
    assert store.conn.in_transaction is False


def test_import_rolls_back_on_classify_error(store):
    """Сбой в середине партии: половина строк не оседает в БД, транзакция закрыта."""
    calls = {"n": 0}

    def failing(tx, st, taxonomy):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("сбой классификатора")
        return {"category": "other", "source": "rule", "confidence": 1.0,
                "merchant": None, "review_status": "approved", "category_llm": None}

    with pytest.raises(RuntimeError):
        import_csv(SBER_CSV, store, classify=failing)

    assert store.conn.in_transaction is False
    assert store.conn.execute("SELECT COUNT(*) c FROM transactions").fetchone()["c"] == 0

