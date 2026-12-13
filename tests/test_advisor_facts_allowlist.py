"""Regression tests for the advisor fact-sheet allow-list (D-25..D-30, D-33, D-34).

These are structural (no DB, no LLM): they call validate_facts on otherwise valid sheets and
mutate one field. The expected failure is ValueError; a pass means the allow-list is too loose.
"""
from __future__ import annotations

import copy

import pytest

from spendtrack.advisor.facts import Period, build_facts, validate_facts
from spendtrack.config import base_currency
from spendtrack.store import Store
from spendtrack.taxonomy import load_taxonomy


def range_facts() -> dict:
    return {
        "period": {"start": "2024-03-01", "end": "2024-03-02",
                   "label": "последние 2 дней", "month": None},
        "base_currency": base_currency(),
        "total": 0,
        "tx_count": 0,
        "categories": None,
        "budgets": None,
        "daily": [],
        "excluded_foreign": {"count": 0, "currencies": []},
        "compare": {"total": 0, "daily": [], "label": "2024-02-28..2024-02-29"},
        "unavailable": ["categories", "budgets"],
    }


def month_facts() -> dict:
    return {
        "period": {"start": "2024-03-01", "end": "2024-03-31",
                   "label": "2024-03", "month": "2024-03"},
        "base_currency": base_currency(),
        "total": 100,
        "tx_count": 1,
        "categories": [{"name": "groceries", "sum": 100, "count": 1, "share_bp": 10000}],
        "budgets": [],
        "daily": [{"date": "2024-03-01", "sum": 100}],
        "excluded_foreign": {"count": 0, "currencies": []},
        "compare": {"total": 0, "daily": [], "label": "2024-02"},
        "unavailable": [],
    }


def rejects(facts: dict) -> None:
    with pytest.raises(ValueError):
        validate_facts(facts, taxonomy=load_taxonomy())


def test_compare_daily_schema_is_checked() -> None:
    facts = range_facts()
    facts["compare"]["daily"] = [{"date": "2024-02-28", "sum": 0, "extra": 1}]
    rejects(facts)

    facts = range_facts()
    facts["compare"]["daily"] = ["not a daily row"]
    rejects(facts)

    facts = range_facts()
    facts["compare"]["daily"] = [{"date": "2024-02-30", "sum": 0}]
    rejects(facts)


def test_period_and_availability_are_cross_validated() -> None:
    facts = range_facts()
    facts["categories"] = []
    rejects(facts)

    facts = range_facts()
    facts["unavailable"] = ["categories"]
    rejects(facts)

    facts = month_facts()
    facts["period"]["month"] = "2024-02"
    rejects(facts)

    facts = month_facts()
    facts["unavailable"] = ["categories"]
    rejects(facts)


def test_period_order_and_daily_containment() -> None:
    facts = range_facts()
    facts["period"]["start"] = "2024-03-03"
    rejects(facts)

    facts = range_facts()
    facts["total"] = 1
    facts["tx_count"] = 1
    facts["daily"] = [{"date": "2024-03-03", "sum": 1}]
    rejects(facts)

    facts = range_facts()
    facts["daily"] = [{"date": "2024-03-02", "sum": 1},
                      {"date": "2024-03-01", "sum": 1}]
    rejects(facts)

    facts = range_facts()
    facts["daily"] = [{"date": "2024-03-01", "sum": 1},
                      {"date": "2024-03-01", "sum": 2}]
    rejects(facts)


def test_month_period_must_be_a_full_calendar_month() -> None:
    facts = month_facts()
    facts["period"]["start"] = "2024-03-02"
    facts["daily"][0]["date"] = "2024-03-02"  # isolate the full-month check from containment
    rejects(facts)


def test_foreign_codes_and_count_are_validated() -> None:
    for bad in (
        {"count": 1, "currencies": ["not-a-currency-code"]},
        {"count": -1, "currencies": []},
        {"count": 1, "currencies": []},
        {"count": 1, "currencies": ["RUB"]},
        {"count": 1, "currencies": ["usd"]},
        {"count": 1, "currencies": ["USD", "EUR"]},
    ):
        facts = range_facts()
        facts["excluded_foreign"] = bad
        rejects(facts)


def test_share_bp_bounds() -> None:
    for bad in (10001, -1):
        facts = month_facts()
        facts["categories"][0]["share_bp"] = bad
        rejects(facts)


def test_date_max_overflow_is_rejected() -> None:
    facts = range_facts()
    facts["period"]["start"] = "9999-12-01"
    facts["period"]["end"] = "9999-12-31"
    rejects(facts)


def test_bool_is_not_an_int() -> None:
    facts = month_facts()
    facts["total"] = True
    rejects(facts)

    facts = month_facts()
    facts["tx_count"] = True
    rejects(facts)

    facts = month_facts()
    facts["categories"][0]["sum"] = True
    rejects(facts)

    facts = month_facts()
    facts["categories"][0]["share_bp"] = True
    rejects(facts)

    facts = month_facts()
    facts["daily"][0]["sum"] = True
    rejects(facts)

    facts = month_facts()
    facts["compare"]["total"] = True
    rejects(facts)

    facts = month_facts()
    facts["excluded_foreign"]["count"] = True
    rejects(facts)


def test_period_label_must_be_generated() -> None:
    facts = month_facts()
    facts["period"]["label"] = "synthetic private memo"
    rejects(facts)

    facts = month_facts()
    facts["period"]["label"] = "2024-02"
    rejects(facts)

    facts = range_facts()
    facts["period"]["label"] = "synthetic private memo"
    rejects(facts)


def test_range_label_must_match_period_length() -> None:
    facts = range_facts()
    facts["period"]["label"] = "последние 3 дней"
    rejects(facts)


def test_unavailable_malformed_is_value_error() -> None:
    facts = range_facts()
    facts["unavailable"] = [[]]
    rejects(facts)

    facts = range_facts()
    facts["unavailable"] = ("categories", "budgets")
    rejects(facts)

    facts = range_facts()
    facts["unavailable"] = ["categories", "budgets", "categories"]
    rejects(facts)


def test_str_subclass_is_not_accepted() -> None:
    class S(str):
        __hash__ = None  # type: ignore[assignment]

    facts = range_facts()
    facts["unavailable"] = [S("categories"), "budgets"]
    rejects(facts)

    facts = range_facts()
    facts["excluded_foreign"] = {"count": 1, "currencies": [S("USD")]}
    rejects(facts)


def test_compare_label_must_be_derived() -> None:
    facts = month_facts()
    facts["compare"]["label"] = "synthetic private memo"
    rejects(facts)

    facts = range_facts()
    facts["compare"]["label"] = "synthetic private memo"
    rejects(facts)


def test_direct_range_validation_rejects_unrepresentable_previous_window() -> None:
    facts = range_facts()
    facts["period"]["start"] = "0001-01-02"
    facts["period"]["end"] = "0001-01-03"
    facts["period"]["label"] = "последние 2 дней"
    facts["compare"] = None
    rejects(facts)


def test_builder_crash_is_mapped_to_value_error(tmp_path) -> None:
    store = Store(db_path=tmp_path / "facts.db")
    try:
        with pytest.raises(ValueError):
            build_facts(
                store,
                Period("0001-01-02", "9999-12-31", "последние 2 дней", None),
                taxonomy=load_taxonomy(),
            )
        with pytest.raises(ValueError):
            build_facts(
                store,
                Period(123, "2024-03-02", "последние 2 дней", None),
                taxonomy=load_taxonomy(),
            )
    finally:
        store.close()


def test_range_builder_rejects_unrepresentable_previous_window(tmp_path) -> None:
    store = Store(db_path=tmp_path / "facts.db")
    try:
        for start, end, label in (
            ("0001-01-02", "0001-01-03", "последние 2 дней"),
            ("0001-01-01", "0001-01-01", "последние 1 дней"),
        ):
            with pytest.raises(ValueError):
                build_facts(
                    store,
                    Period(start, end, label, None),
                    taxonomy=load_taxonomy(),
                )
    finally:
        store.close()


def test_valid_sheets_still_pass() -> None:
    validate_facts(range_facts(), taxonomy=load_taxonomy())
    validate_facts(month_facts(), taxonomy=load_taxonomy())
    # deep copy guard: the helpers must not alias each other
    assert copy.deepcopy(month_facts())["period"]["month"] == "2024-03"
