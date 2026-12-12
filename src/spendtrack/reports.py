from __future__ import annotations

import math

from spendtrack.config import base_currency
from spendtrack.store import Store, month_bounds

CALIBRATION_TARGET_ERROR = 0.10   # допустимая доля ошибок среди авто-принятых (верхняя граница Wilson)
CALIBRATION_MIN_SAMPLE = 20       # минимум принятых решений, чтобы оценка порога была осмысленной


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Доверительный интервал Wilson (95% при z=1.96) для доли successes/n.

    Устойчив к малым n и крайностям (0/n, n/n), в отличие от нормального приближения;
    n=0 → (0.0, 1.0) — «данных нет, максимальная неопределённость». Невалидные счётчики → ValueError.
    """
    if n < 0 or successes < 0 or successes > n:
        raise ValueError(f"невалидные счётчики: successes={successes}, n={n}")
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    z2 = z * z
    denom = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def _foreign_count_with_base(store: Store, start: str, end: str, base: str,
                             exclude_categories: tuple[str, ...] = ()) -> int:
    """Ядро сноски «не в базовой валюте» с ЯВНОЙ базой — один снимок на операцию (wave5 №5)."""
    sql = ("SELECT COUNT(*) c FROM transactions"
           " WHERE COALESCE(UPPER(NULLIF(currency, '')), 'RUB') <> ? AND date >= ? AND date < ?")
    params: list[str] = [base, start, end]
    if exclude_categories:
        ph = ",".join("?" * len(exclude_categories))
        sql += f" AND category NOT IN ({ph})"
        params.extend(exclude_categories)
    row = store.conn.execute(sql, params).fetchone()
    return int(row["c"])


def foreign_transactions_count(store: Store, start: str, end: str,
                               exclude_categories: tuple[str, ...] = ()) -> int:
    """Операции не в базовой валюте за [start, end) — в агрегаты не входят (честная сноска, K6).

    Предикат — зеркальный агрегатам (§J-2): NULL/пустая строка трактуются как RUB (историческая
    эпоха; под другой базой такие строки честно попадают в сноску), 'rub'/'Rub' — тоже RUB;
    иначе строка молча выпадала и из итогов, и из сноски.

    `exclude_categories` — зеркальность потребителю: если итоги исключают категории (дайджест —
    переводы), сноска не должна считать их «не учтёнными» (ревью Sonnet 5.5, 30.09).
    """
    return _foreign_count_with_base(store, start, end, base_currency(), exclude_categories)


def report_month(store: Store, month: str) -> dict:
    start, end = month_bounds(month)
    base = base_currency()  # wave5 №5: единственный снимок базы на весь отчёт (итоги и сноска — об одной)
    rows = store.conn.execute(
        "SELECT category, SUM(amount_kopecks) AS total_k, COUNT(*) AS n"
        " FROM transactions WHERE date >= ? AND date < ? AND COALESCE(UPPER(NULLIF(currency, '')), 'RUB') = ?"
        " GROUP BY category ORDER BY total_k",
        (start, end, base),
    ).fetchall()
    income = sum(r["total_k"] for r in rows if r["total_k"] > 0)
    expense = sum(r["total_k"] for r in rows if r["total_k"] < 0)
    return {
        "month": month,
        "income_k": income,
        "expense_k": expense,
        "balance_k": income + expense,
        # K6: сколько операций не в базовой валюте молча выпало из итогов (курсы не смешиваем) — для сноски в UI/CLI
        "foreign_count": _foreign_count_with_base(store, start, end, base),
        "categories": [
            {"category": r["category"], "total_k": r["total_k"], "count": r["n"]}
            for r in rows
        ],
    }


def categories_with_totals(store: Store, month: str | None = None) -> list[dict]:
    base = base_currency()
    sql = ("SELECT category, COUNT(*) n, SUM(amount_kopecks) total_k FROM transactions"
           " WHERE COALESCE(UPPER(NULLIF(currency, '')), 'RUB') = ?")
    params: list[str] = [base]
    if month:
        sql += " AND date >= ? AND date < ?"
        params.extend(month_bounds(month))
    sql += " GROUP BY category ORDER BY category"
    rows = store.conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def report_daily(store: Store, month: str) -> list[dict]:
    """Дневной ряд расходов за месяц (непродажные дни отсутствуют в выводе)."""
    start, end = month_bounds(month)
    base = base_currency()
    rows = store.conn.execute(
        "SELECT date, SUM(amount_kopecks) AS total_k FROM transactions"
        " WHERE date >= ? AND date < ? AND COALESCE(UPPER(NULLIF(currency, '')), 'RUB') = ? GROUP BY date ORDER BY date",
        (start, end, base),
    ).fetchall()
    return [{"date": r["date"], "total_k": r["total_k"]} for r in rows]


BUDGET_EXCLUDED = {"income", "transfers"}  # не потребление: лимиты на них не ставим


def budgets_progress(store: Store, month: str, known: set[str] | None = None) -> list[dict]:
    """Прогресс по бюджетам категорий за месяц (знаковая сумма: возвраты уменьшают расход).

    `known` — имена категорий таксономии: бюджеты удалённых категорий (ручная правка TOML) не выводим.
    """
    budgets = store.budget_map()
    if not budgets:
        return []
    start, end = month_bounds(month)
    base = base_currency()
    spent_rows = store.conn.execute(
        "SELECT category, SUM(amount_kopecks) AS s FROM transactions"
        " WHERE date >= ? AND date < ? AND COALESCE(UPPER(NULLIF(currency, '')), 'RUB') = ? GROUP BY category",
        (start, end, base),
    ).fetchall()
    spent = {r["category"]: -r["s"] for r in spent_rows}  # расход = минус знаковая сумма
    out: list[dict] = []
    for category, budget_k in sorted(budgets.items()):
        if category in BUDGET_EXCLUDED or (known is not None and category not in known):
            continue
        spent_k = spent.get(category, 0)
        spend_for_limits = max(0, spent_k)  # возвраты сверх трат не увеличивают остаток
        pct = (spend_for_limits / budget_k * 100) if budget_k else 0.0
        out.append({
            "category": category,
            "budget_k": budget_k,
            "spent_k": spent_k,
            "remaining_k": budget_k - spend_for_limits,
            "over_k": max(0, spend_for_limits - budget_k),
            "over": spend_for_limits > budget_k,
            "pct": pct,
        })
    # Сортировка по риску (дизайн-ревью M-5): перерасход → ближе к лимиту, а не по алфавиту.
    out.sort(key=lambda b: (-b["pct"], b["category"]))
    return out


def confidence_calibration(store: Store, current_threshold: float = 0.9,
                           candidates: tuple[float, ...] = (0.4, 0.5, 0.6, 0.7, 0.8, 0.9),
                           target_error: float = CALIBRATION_TARGET_ERROR,
                           min_sample: int = CALIBRATION_MIN_SAMPLE) -> dict:
    """Калибровка порога авто-приёма по фактам: где LLM ошибался (человек исправил категорию).

    Берутся строки с предложением LLM (`category_llm`). «Решено» = review_status != 'pending';
    «совпало» = итоговая категория равна предложению LLM; «исправлено» = человек выбрал другую
    (в т.ч. автопринятые, позже поправленные: source='correction'). skipped — не сигнал качества.
    Для кандидатных порогов t считается: сколько бы авто-приняли и сколько из них ошибочных.
    """
    rows = store.conn.execute(
        "SELECT confidence, category, category_llm, review_status FROM transactions"
        " WHERE category_llm IS NOT NULL AND category_llm != ''").fetchall()

    resolved = [r for r in rows if r["review_status"] != "pending" and r["review_status"] != "skipped"]
    pending = sum(1 for r in rows if r["review_status"] == "pending")
    skipped = sum(1 for r in rows if r["review_status"] == "skipped")

    def _wrong(row) -> bool:
        return row["category"] != row["category_llm"]

    buckets: dict[str, dict] = {}
    for r in resolved:
        key = f"{int(r['confidence'] * 10) / 10:.1f}"
        b = buckets.setdefault(key, {"bucket": key, "n": 0, "agreed": 0, "corrected": 0})
        b["n"] += 1
        b["corrected" if _wrong(r) else "agreed"] += 1
    for b in buckets.values():
        b["wrong_rate"] = b["corrected"] / b["n"] if b["n"] else 0.0

    thresholds = []
    for t in candidates:
        accepted = [r for r in resolved if r["confidence"] >= t]
        wrong = sum(1 for r in accepted if _wrong(r))
        thresholds.append({
            "threshold": t,
            "accepted": len(accepted),
            "corrected": wrong,
            "coverage": len(accepted) / len(resolved) if resolved else 0.0,
            "wrong_rate": wrong / len(accepted) if accepted else 0.0,
            # верхняя граница Wilson для доли ошибок: честная оценка «худшего случая» при малых n
            "wrong_high": wilson_interval(wrong, len(accepted))[1],
        })

    recommendation: dict = {
        "status": "low_data",
        "threshold": None,
        "target_error": target_error,
        "min_sample": min_sample,
        "reason": "",
    }
    if not resolved:
        recommendation["reason"] = "решённых LLM-предложений пока нет — калибровать нечего"
    else:
        enough = [t for t in thresholds if t["accepted"] >= min_sample]
        if not enough:
            recommendation["reason"] = (f"набрано меньше {min_sample} принятых решений — "
                                        "оценка порога статистически ненадёжна")
        else:
            safe = [t for t in enough if t["wrong_high"] <= target_error]
            if safe:
                best = min(safe, key=lambda t: t["threshold"])  # максимальное покрытие при надёжности
                recommendation.update(
                    status="ok",
                    threshold=best["threshold"],
                    reason=(f"ошибок ≤ {target_error:.0%} с 95% уверенностью "
                            f"(принято {best['accepted']}, ошибочных {best['corrected']})"),
                )
            else:
                recommendation.update(
                    status="no_candidate",
                    reason=(f"ни один порог не даёт ошибок ≤ {target_error:.0%} "
                            f"с 95% уверенностью при ≥{min_sample} принятых"),
                )

    return {
        "total": len(rows),
        "resolved": len(resolved),
        "pending": pending,
        "skipped": skipped,
        "low_data": len(resolved) < 20,
        "buckets": sorted(buckets.values(), key=lambda b: float(b["bucket"]), reverse=True),
        "thresholds": thresholds,
        "recommendation": recommendation,
        "current_threshold": float(current_threshold),
    }
