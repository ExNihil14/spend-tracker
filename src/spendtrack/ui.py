"""Общий UI-слой роутеров: Jinja-окружение с хелперами форматирования и OOB-фрагменты htmx."""
from __future__ import annotations

from html import escape

from fastapi.templating import Jinja2Templates

from spendtrack.assets import static_url
from spendtrack.cat_icons import cat_icon
from spendtrack.colors import badge_text_color
from spendtrack.config import PKG_DIR
from spendtrack.store import (
    conf_level,
    currency_symbol,
    delta_words,
    fmt_date,
    fmt_money,
    fmt_month,
)

# Одно окружение на все роутеры: единый набор глобалов и общий кэш шаблонов.
templates = Jinja2Templates(directory=PKG_DIR / "templates")
templates.env.globals.update(
    fmt_money=fmt_money, fmt_month=fmt_month, fmt_date=fmt_date, conf_level=conf_level,
    delta_words=delta_words, badge_text=badge_text_color, static=static_url, cat_icon=cat_icon,
    currency_symbol=currency_symbol,
)


def oob_toast(text: str) -> str:
    """OOB-тост с подтверждением действия (aria-live; авто-скрытие — скрипт в base.html).

    Заменяет `#toast` (outerHTML) и несёт `data-flash="1"`: app.js показывает сообщение
    и гасит его через ~1.8 с. Разметка совпадает с базовым `#toast` (токены, не палитра).
    """
    return (
        '<div id="toast" hx-swap-oob="outerHTML" data-flash="1" role="status" aria-live="polite"'
        ' class="fixed bottom-4 right-4 z-50 transition-opacity duration-200 bg-surface-2'
        ' border border-line-strong text-fg-strong text-sm rounded-lg px-4 py-2 shadow-xl">'
        f"{escape(text)}</div>"
    )
