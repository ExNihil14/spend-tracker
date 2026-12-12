from __future__ import annotations

import io
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, Response

from spendtrack.config import PKG_DIR, base_currency, load_settings
from spendtrack.deps import get_store
from spendtrack.digest import build_digest
from spendtrack.export import csv_bytes, export_filename, write_xlsx
from spendtrack.goals import goals_snapshot
from spendtrack.recurring import detect_recurring, recurring_summary
from spendtrack.reports import (
    budgets_progress,
    categories_with_totals,
    report_daily,
    report_month,
)
from spendtrack.store import Store, fmt_amount, valid_month
from spendtrack.taxonomy import load_taxonomy
from spendtrack.ui import templates

router = APIRouter()

PAGE_DAYS = 31  # размер keyset-страницы списка транзакций (целыми днями)


@router.get("/", response_class=HTMLResponse)
def index(request: Request, store: Annotated[Store, Depends(get_store)], month: str | None = None, month_delta: int = 0,
          category: str | None = None, q: str | None = None, sort: str | None = None):
    taxonomy = load_taxonomy()
    current = _resolve_month(store, month, month_delta)
    sort = sort if sort in ("recent", "amount") else "recent"
    has_more = False
    next_after: str | None = None
    if sort == "recent":
        # keyset-страница целыми днями (готовность к большим спискам; «показать ещё» — sentinel)
        transactions, next_after, has_more = store.list_transactions_days(
            month=current, category=category or None, search=q or None, days=PAGE_DAYS)
    else:
        transactions = store.list_transactions(month=current, category=category or None,
                                               search=q or None, sort=sort)
    group_days = sort == "recent"  # группировка только в хронологии (см. брейншторм 14.09)
    day_totals, day_fx = _day_totals(transactions if group_days else [])
    pending = store.queued_for_review()
    report = report_month(store, current)
    totals = categories_with_totals(store, current)
    cats = {c.name: c.color for c in taxonomy.categories}
    has_any = store.has_transactions()  # EXISTS вместо GROUP BY (замеры bench.py)

    return templates.TemplateResponse(
        request, "index.html",
        {
            "transactions": transactions,
            "pending": pending,
            "report": report,
            "totals": totals,
            "current": current,
            "prev_month": _shift_month(current, -1),
            "next_month": _shift_month(current, 1),
            "cat_colors": cats,
            "catname": taxonomy.display,
            "all_categories": [c.name for c in taxonomy.categories],
            "category": category or "",
            "q": q or "",
            "sort": sort,
            "group_days": group_days,
            "day_totals": day_totals,
            "day_fx": day_fx,
            "has_more": has_more,
            "more_url": _more_url(current, category, q, sort, next_after, PAGE_DAYS) if has_more else None,
            "fmt": fmt_amount,
            "has_any": has_any,
            # «Первый запуск»: ни операций, ни импортов — показываем чек-лист 4 шагов (P2 #10).
            "first_run": not has_any and store.batch_count() == 0,
        },
    )


@router.get("/capture", response_class=FileResponse)
def capture_page():
    """Mobile quick-capture: тот же static-файл, но по короткому URL `/capture`."""
    return FileResponse(PKG_DIR / "static" / "capture.html", media_type="text/html")


@router.get("/goals", response_class=HTMLResponse)
def goals_page(request: Request, store: Annotated[Store, Depends(get_store)]):
    """Страница целей/копилок (Ф1): прогресс, формы взносов, журнал, архив."""
    return templates.TemplateResponse(request, "goals.html", goals_snapshot(store))


def _day_totals(rows: list[dict]) -> tuple[dict[str, int], dict[str, int]]:
    """Итоги по дням: (сумма в базовой валюте, число валютных операций).

    Вторая часть — S (Astra 02.10): день без базовой валюты показывается «только в валюте»,
    а не ложным «итог 0,00».
    """
    base = base_currency()
    totals: dict[str, int] = {}
    foreign: dict[str, int] = {}
    for t in rows:
        if ((t["currency"] or "").upper() or base) == base:  # итог базовой (K6 §J-2: зеркало SQL)
            totals[t["date"]] = totals.get(t["date"], 0) + t["amount_kopecks"]
        else:
            foreign[t["date"]] = foreign.get(t["date"], 0) + 1
    return totals, foreign


def _export_rows(store: Store, month: str | None, category: str | None,
                 q: str | None) -> tuple[dict, ...]:
    """Строки текущего фильтра списка для выгрузки; невалидный месяц — без фильтра месяца."""
    return store.export_transactions(month=month if valid_month(month) else None,
                                     category=category or None, search=q or None)


@router.get("/export.csv")
def export_csv(store: Annotated[Store, Depends(get_store)], month: str | None = None, category: str | None = None,
               q: str | None = None):
    """Выгрузка текущего фильтра списка в CSV (utf-8-sig, «;») — «выход без потерь».

    Произвольный диапазон дат (`--from/--to`) доступен только в CLI.
    """
    return Response(
        csv_bytes(_export_rows(store, month, category, q)),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{export_filename("csv")}"'},
    )


@router.get("/export.xlsx")
def export_xlsx(store: Annotated[Store, Depends(get_store)], month: str | None = None, category: str | None = None,
                q: str | None = None):
    """Та же выгрузка в XLSX (нативные дата/число, автофильтр)."""
    buf = io.BytesIO()
    write_xlsx(_export_rows(store, month, category, q), buf)
    return Response(
        buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{export_filename("xlsx")}"'},
    )


@router.get("/approve", response_class=HTMLResponse)
def approve(request: Request, store: Annotated[Store, Depends(get_store)]):
    taxonomy = load_taxonomy()
    return templates.TemplateResponse(
        request, "approve.html",
        {"pending": store.queued_for_review(), "fmt": fmt_amount, "catname": taxonomy.display,
         "all_categories": [c.name for c in taxonomy.categories],
         "threshold": load_settings().acceptance.auto_accept_confidence},
    )


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request, store: Annotated[Store, Depends(get_store)]):
    """Помощь: быстрый старт, how-to, глоссарий, легенда, FAQ (структура — RESEARCH_HELP_FAQ_BEST_PRACTICES.md).

    Контент статический, но порог авто-приёма и список категорий берём из конфига,
    чтобы справка не расходилась с поведением приложения.
    """
    taxonomy = load_taxonomy()
    settings = load_settings()
    return templates.TemplateResponse(
        request, "help.html",
        {
            "categories": [c.name for c in taxonomy.categories],
            "threshold": settings.acceptance.auto_accept_confidence,
            "pending": store.queued_for_review(),
        },
    )


def _month_elapsed_pct(month: str, today: date) -> int:
    """Доля прошедшего месяца для маркера темпа на бюджетах (прошлый месяц — 100, будущий — 0)."""
    try:
        first = date.fromisoformat(f"{month}-01")
    except ValueError:
        return 0
    next_first = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    if today < first:
        return 0
    if today >= next_first:
        return 100
    last_day = (next_first - timedelta(days=1)).day
    return round(today.day / last_day * 100)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, store: Annotated[Store, Depends(get_store)], month: str | None = None, month_delta: int = 0):
    taxonomy = load_taxonomy()
    current = _resolve_month(store, month, month_delta)
    report = report_month(store, current)
    daily = report_daily(store, current)
    cats = {c.name: c.color for c in taxonomy.categories}
    colors = [cats.get(c["category"], "#9ca3af") for c in report["categories"]]
    budgets = budgets_progress(store, current, known=set(cats))
    today = datetime.now(UTC).date()  # одна опорная дата на страницу: рекурринги и дайджест согласованы
    subscriptions = detect_recurring(store, today)
    recurring = recurring_summary(store, today, subscriptions=subscriptions)
    digest = build_digest(store, subscriptions=subscriptions, today=today)
    return templates.TemplateResponse(
        request, "dashboard.html",
        {
            "report": report,
            "daily": daily,
            "budgets": budgets,
            "recurring": recurring,
            "digest": digest,
            "current": current,
            "month_elapsed": _month_elapsed_pct(current, today),
            "prev_month": _shift_month(current, -1),
            "next_month": _shift_month(current, 1),
            "pending": store.queued_for_review(),
            "fmt": fmt_amount,
            "cat_colors": cats,
            "catname": taxonomy.display,
            "has_data": store.has_transactions(),
            "categories_json": [dict(c, label=taxonomy.display(c["category"])) for c in report["categories"]],
            "daily_json": daily,
            "colors_json": colors,
        },
    )


def _more_url(month: str | None, category: str | None, q: str | None,
              sort: str, after: str | None, days: int) -> str:
    params: dict[str, str] = {"sort": sort, "days": str(days)}
    if month:
        params["month"] = month
    if category:
        params["category"] = category
    if q:
        params["q"] = q
    if after:
        params["after"] = after
    return "/transactions/more?" + urlencode(params)


@router.get("/transactions/more", response_class=HTMLResponse)
def more_rows(request: Request, store: Annotated[Store, Depends(get_store)], month: str | None = None, category: str | None = None,
              q: str | None = None, sort: str = "recent", after: str | None = None,
              days: int = PAGE_DAYS):
    """Keyset-догрузка целыми днями (htmx sentinel): rows + итоги + следующий sentinel."""
    days = max(1, min(int(days), 92))
    taxonomy = load_taxonomy()
    rows, next_after, has_more = store.list_transactions_days(
        month=month or None, category=category or None, search=q or None,
        days=days, after_date=after or None)
    day_totals, day_fx = _day_totals(rows)
    cats = {c.name: c.color for c in taxonomy.categories}
    return templates.TemplateResponse(
        request, "partials/tx_rows.html",
        {"transactions": rows, "day_totals": day_totals, "day_fx": day_fx, "group_days": True,
         "cat_colors": cats, "fmt": fmt_amount, "catname": taxonomy.display,
         "has_more": has_more,
         "has_any": True, "category": category or "", "q": q or "", "current": month or "",
         "more_url": _more_url(month, category, q, sort, next_after, days)},
    )


def _shift_month(month: str, delta: int) -> str:
    """YYYY-MM ± delta (абсолютные ссылки навигации, а не относительные)."""
    idx = int(month[:4]) * 12 + int(month[5:7]) - 1 + delta
    return f"{idx // 12}-{idx % 12 + 1:02d}"


def _resolve_month(store: Store, month: str | None, delta: int) -> str:
    """Месяц страницы: явный (только валидный YYYY-MM) → MAX(date) (только валидный) → текущий.

    Невалидные входы не роняют страницу (аудит 24.09): `?month=abc` и мусорный MAX(date)
    из старых импортов больше не дают 500 на `/` и `/dashboard`.
    """
    if not valid_month(month):
        row = store.conn.execute("SELECT MAX(date) m FROM transactions").fetchone()
        month = (row["m"] or "")[:7]
        if not valid_month(month):
            month = datetime.now(UTC).strftime("%Y-%m")
    return _shift_month(month, delta)
