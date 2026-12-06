"""Daily sales report for a small online store, delivered to Telegram.

Reads order data (local CSV or a Google Sheet published as CSV), calculates
the report day's key numbers, checks for anomalies and data problems, draws
one chart and posts everything to Telegram as a single message. If the data
cannot be read, a short alert is posted instead, so silence never means
"something broke". Without Telegram settings the report is only saved to
the output folder.

All settings are environment variables; see config.py and the README.
    DATA_SOURCE             path to CSV or https:// link to a Google Sheets CSV export
    TELEGRAM_BOT_TOKEN      bot token (keep it in GitHub Secrets)
    TELEGRAM_CHAT_ID        chat or @channel that receives the report
    TELEGRAM_ALERT_CHAT_ID  optional: where failure alerts go (default: TELEGRAM_CHAT_ID)
"""
import html
import io
import os
import re
import sys
import time
import traceback
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests

import telegram
from config import Config, ConfigError, LANGUAGES, load_config
from i18n import best_weekday, date_long, date_short, t

REQUIRED_COLUMNS = {"order_id", "order_date", "product", "category", "revenue"}
MAX_SOURCE_BYTES = 20 * 1024 * 1024
DOWNLOAD_DEADLINE = 90   # seconds for the whole download, not per read
MAX_REDIRECTS = 5
MAX_NAME_LENGTH = 40
MAX_ALERTS = 5           # keeps the post within one Telegram caption
OUTPUT_DIR = Path("output")
ALERT_MARKER = ".alert_sent"   # tells the workflow's failure step an alert already went out


class DataError(Exception):
    """The order data cannot be used. `key` is an i18n message key."""

    def __init__(self, key: str, **params):
        super().__init__(key)
        self.key = key
        self.params = params


# ---------------------------------------------------------------- data
def _download(url: str) -> bytes:
    """Fetch the sheet over https only. Redirects are followed by hand so that
    every hop is checked, and the whole download has one deadline."""
    deadline = time.monotonic() + DOWNLOAD_DEADLINE
    try:
        for _ in range(MAX_REDIRECTS + 1):
            if time.monotonic() > deadline:
                raise DataError("e_source_unreachable", reason="timeout")
            if urlparse(url).scheme != "https":
                raise DataError("e_source_scheme")
            with requests.get(url, timeout=(10, 30), stream=True, allow_redirects=False) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers.get("Location", ""))
                    continue
                if resp.status_code != 200:
                    raise DataError("e_source_unreachable", reason=f"HTTP {resp.status_code}")
                if "text/html" in resp.headers.get("Content-Type", ""):
                    raise DataError("e_not_csv")
                chunks, total = [], 0
                for chunk in resp.iter_content(64 * 1024):
                    total += len(chunk)
                    if total > MAX_SOURCE_BYTES:
                        raise DataError("e_source_too_large", mb=MAX_SOURCE_BYTES // 2**20)
                    if time.monotonic() > deadline:
                        raise DataError("e_source_unreachable", reason="timeout")
                    chunks.append(chunk)
                return b"".join(chunks)
        raise DataError("e_source_unreachable", reason="too many redirects")
    except DataError:
        raise
    except Exception as exc:
        # `from None` and only the class name: exception texts contain the private sheet URL
        raise DataError("e_source_unreachable", reason=type(exc).__name__) from None


def read_source(source: str) -> pd.DataFrame:
    """Only https:// links and local paths are accepted (no http://, file://, ftp://...)."""
    scheme = urlparse(source).scheme.lower()
    is_windows_drive = len(scheme) == 1
    if scheme == "https":
        buffer = io.BytesIO(_download(source))
    elif scheme == "" or is_windows_drive:
        path = Path(source)
        if not path.is_file():
            raise DataError("e_source_not_found")
        if path.stat().st_size > MAX_SOURCE_BYTES:
            raise DataError("e_source_too_large", mb=MAX_SOURCE_BYTES // 2**20)
        buffer = io.BytesIO(path.read_bytes())
    else:
        raise DataError("e_source_scheme")
    try:
        return pd.read_csv(buffer)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError, ValueError):
        raise DataError("e_unreadable") from None


_DOT_BEFORE_LETTER = re.compile(r"[.。．｡](?=[^\W\d_])")   # "evil.io" but not "1.5 kg" or "v1.2"
_ZWJ = "\u200d"   # joins emoji sequences; harmless, so it is kept


def safe_name(value) -> str:
    """Make a product/category name safe for a public post.

    Escaping HTML is not enough: Telegram turns bare links (evil.io, t.me/x),
    @mentions, #hashtags and $cashtags into clickable entities by itself, and a
    newline could forge an extra report line. So: whitespace and control
    characters become one space, invisible format characters (e.g. RTL
    override) are dropped, and link-making characters are swapped for
    look-alikes that Telegram does not link.
    """
    text = "".join(
        " " if ch.isspace() or unicodedata.category(ch) in ("Cc", "Zl", "Zp") else ch
        for ch in str(value) if unicodedata.category(ch) != "Cf" or ch == _ZWJ
    )
    text = " ".join(text.split())
    text = text.replace("://", ":∕∕").replace("@", "＠").replace("#", "＃").replace("$", "＄")
    text = _DOT_BEFORE_LETTER.sub("\u2024", text)   # one-dot leader: looks like "." but is no domain
    return text[:MAX_NAME_LENGTH].strip() or "—"


_TZ_SUFFIX = re.compile(r"(?:Z|[+-]\d\d:?\d\d)$")
_THOUSANDS_ONLY = re.compile(r"^-?\d{1,3}(,\d{3})+$")
_DOT_THOUSANDS = re.compile(r"^-?\d{1,3}(\.\d{3}){2,}$")   # 1.234.567 (one dot stays a decimal point)
_ISO_PREFIX = re.compile(r"^\d{4}-")


def parse_dates(values: pd.Series, dayfirst: bool, tz: str) -> pd.Series:
    """Dates as a sheet really has them: ISO dates and timestamps mixed together,
    "06.11.2026" style dates, timestamps with different UTC offsets.
    Timestamps with an offset are moved to the store's time zone first."""
    text = values.astype("string").str.strip()
    result = pd.Series([pd.NaT] * len(text), index=text.index, dtype="datetime64[ns]")
    with_tz = text.str.contains(_TZ_SUFFIX, na=False)
    if with_tz.any():
        aware = pd.to_datetime(text[with_tz], errors="coerce", utc=True, format="ISO8601")
        result[with_tz] = aware.dt.tz_convert(tz).dt.tz_localize(None)
    naive = ~with_tz & text.notna()
    if naive.any():
        iso = pd.to_datetime(text[naive], errors="coerce", format="ISO8601")
        result[naive] = iso
        rest = naive & result.isna() & ~text.str.match(_ISO_PREFIX, na=False)  # bad ISO stays bad
        if rest.any():  # anything non-ISO: day-first or month-first, as configured
            result[rest] = pd.to_datetime(text[rest], errors="coerce", format="mixed", dayfirst=dayfirst)
    return result.dt.date


def parse_number(value) -> float:
    """'1,234.50', '$20', '₪ 10,50', '1.234,50' -> float; anything else -> NaN."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    raw = str(value).strip()
    try:
        return float(raw)          # plain numbers, including 1e3
    except ValueError:
        pass
    negative = (raw.startswith("(") and raw.endswith(")")) or raw.endswith("-")   # accounting style
    text = re.sub(r"[^\d,.\-]", "", raw).strip("-") if negative else re.sub(r"[^\d,.\-]", "", raw)
    if re.search(r"[A-Za-z]", re.sub(r"[A-Z]{3}$|^[A-Z]{3}", "", raw.strip("() -"))):
        return float("nan")        # words in the cell (e.g. "CR 5", "n/a"): do not guess
    if "," in text and "." in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        text = text.replace("." if decimal == "," else ",", "").replace(decimal, ".")
    elif "," in text:
        text = text.replace(",", "") if _THOUSANDS_ONLY.match(text) else text.replace(",", ".")
    elif _DOT_THOUSANDS.match(text):
        text = text.replace(".", "")
    try:
        number = float(text)
    except ValueError:
        return float("nan")
    return -number if negative else number


def clean_orders(df: pd.DataFrame, dayfirst: bool = False, tz: str = "UTC") -> tuple[pd.DataFrame, list]:
    """Validate and normalise raw rows. Returns the clean frame and data-check notes."""
    try:
        return _clean_orders(df, dayfirst, tz)
    except DataError:
        raise
    except (ValueError, TypeError, KeyError, OverflowError):
        raise DataError("e_unreadable") from None


def _clean_orders(df: pd.DataFrame, dayfirst: bool, tz: str) -> tuple[pd.DataFrame, list]:
    df = df.copy()
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    if df.columns.duplicated().any():
        dup = sorted({safe_name(c) for c in df.columns[df.columns.duplicated()]})
        raise DataError("e_duplicate_columns", cols=", ".join(dup))
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise DataError("e_missing_columns", cols=", ".join(sorted(missing)))

    notes = []
    df["order_date"] = parse_dates(df["order_date"], dayfirst, tz)
    revenue = df["revenue"]
    if not pd.api.types.is_numeric_dtype(revenue):
        revenue = revenue.map({v: parse_number(v) for v in revenue.dropna().unique()})
    df["revenue"] = pd.to_numeric(revenue, errors="coerce").replace([np.inf, -np.inf], np.nan)
    bad = df["order_date"].isna() | df["revenue"].isna()
    if bad.any():
        notes.append(("d_skipped", {"n": int(bad.sum())}))
    df = df[~bad].copy()
    if df.empty:
        raise DataError("e_empty")

    # A line without an order id is still a sale: count it as its own order
    no_id = df["order_id"].isna() | (df["order_id"].astype(str).str.strip() == "")
    df["order_id"] = df["order_id"].astype(str).str.strip()
    df.loc[no_id, "order_id"] = [f"row-{i}" for i in df.index[no_id]]

    for col in ("product", "category"):
        df[col] = df[col].fillna("—").astype(str)
        df[col] = df[col].map({v: safe_name(v) for v in df[col].unique()})
    for col in ("quantity", "discount"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # After normalising, so "Mug " and "Mug" count as the same line
    dupes = df.duplicated()
    if dupes.any():
        notes.append(("d_duplicates", {"n": int(dupes.sum())}))
        df = df[~dupes]
    return df, notes


def load_orders(cfg: Config) -> tuple[pd.DataFrame, list[tuple[str, dict]]]:
    return clean_orders(read_source(cfg.data_source), cfg.date_dayfirst, cfg.tz)


def daily_totals(df: pd.DataFrame, end: date) -> pd.DataFrame:
    """Revenue and orders per day, every day present: days without sales are 0, not missing.
    The range runs up to `end` even if the data stops earlier (e.g. a dead checkout)."""
    daily = df.groupby("order_date").agg(revenue=("revenue", "sum"), orders=("order_id", "nunique"))
    full_range = pd.date_range(daily.index.min(), max(daily.index.max(), end)).date
    return daily.reindex(full_range, fill_value=0)


def pct_change(new: float, old: float) -> float | None:
    """None when there is no meaningful base: nothing (or net refunds) to compare with."""
    if old > 0:
        return (new - old) / old
    return None


# ---------------------------------------------------------------- report
@dataclass
class Fmt:
    lang: str
    currency: str

    def money(self, v: float, cents: bool = False) -> str:
        sign = "-" if v < 0 else ""
        return f"{sign}{self.currency}{abs(v):,.2f}" if cents else f"{sign}{self.currency}{abs(v):,.0f}"

    def signed(self, c: float) -> str:
        """'+12%' that keeps its sign in front in a right-to-left (Hebrew) message."""
        text = f"{c:+.0%}" if round(c * 100) else "0%"
        return f"\u2066{text}\u2069" if self.lang == "he" else text  # LTR isolate

    def change(self, c: float | None) -> str:
        if c is None:
            return "—"
        arrow = "▲" if round(c * 100) > 0 else "▼" if round(c * 100) < 0 else "•"
        return f"{arrow} {self.signed(c)}"

    @staticmethod
    def esc(s) -> str:
        return html.escape(str(s), quote=False)


@dataclass
class Report:
    report_date: date
    revenue: float
    orders: int
    aov: float
    revenue_change: float | None
    orders_change: float | None
    aov_change: float | None
    has_history: bool
    week_ago: date
    top_products: list[tuple[str, float]]
    units: int | None = None
    discount_share: float | None = None
    alerts: list[str] = field(default_factory=list)
    highlights: list[str] = field(default_factory=list)
    data_notes: list[str] = field(default_factory=list)
    weekly: list[str] = field(default_factory=list)
    weekly_title: str = ""
    daily: pd.DataFrame | None = field(default=None, repr=False)


def _same_weekdays(d: date, first: date, weeks: int) -> list[date]:
    days = [d - timedelta(days=7 * k) for k in range(1, weeks + 1)]
    return [x for x in days if x >= first]


def build_report(df: pd.DataFrame, cfg: Config, notes: list[tuple[str, dict]] | None = None) -> Report:
    d, fmt = cfg.report_date, Fmt(cfg.lang, cfg.currency)
    first, last = min(df["order_date"]), max(df["order_date"])
    if d < first:
        raise DataError("e_before_start", start=first.isoformat())

    daily = daily_totals(df, d)
    row = daily.loc[d]
    revenue, orders = float(row.revenue), int(row.orders)
    aov = revenue / orders if orders else 0.0

    week_ago = d - timedelta(days=7)
    has_history = week_ago >= first
    if has_history:
        prev = daily.loc[week_ago]
        prev_aov = prev.revenue / prev.orders if prev.orders else 0.0
        # Average order value is undefined on a day without orders
        aov_change = pct_change(aov, prev_aov) if orders and prev.orders else None
        changes = (pct_change(revenue, prev.revenue), pct_change(orders, prev.orders), aov_change)
    else:
        changes = (None, None, None)

    day_df = df[df["order_date"] == d]
    top = day_df.groupby("product")["revenue"].sum().sort_values(ascending=False).head(3)

    report = Report(
        report_date=d, revenue=revenue, orders=orders, aov=aov,
        revenue_change=changes[0], orders_change=changes[1], aov_change=changes[2],
        has_history=has_history, week_ago=week_ago,
        top_products=list(top.items()), daily=daily,
    )
    if "quantity" in df.columns:
        report.units = int(day_df["quantity"].sum())
    if "discount" in df.columns and revenue > 0:
        report.discount_share = float(day_df.loc[day_df["discount"] > 0, "revenue"].sum() / revenue)

    report.alerts = find_alerts(df, daily, report, cfg, fmt, first)
    report.highlights = find_highlights(df, daily, report, cfg, fmt, first)
    report.data_notes = [t(cfg.lang, key, **params) for key, params in (notes or [])]
    if last < d:
        report.data_notes.append(t(cfg.lang, "d_stale", date=date_long(cfg.lang, last)))
    if d.weekday() == cfg.week_end_day and d - timedelta(days=13) >= first:
        report.weekly_title, report.weekly = weekly_summary(df, daily, d, cfg, fmt)
    return report


def find_alerts(df, daily, r: Report, cfg: Config, fmt: Fmt, first: date) -> list[str]:
    lang, alerts = cfg.lang, []

    if r.orders == 0:
        # Count the run of empty days ending on the report day
        streak = 0
        for value in reversed(daily.loc[:r.report_date, "orders"].tolist()):
            if value:
                break
            streak += 1
        key = "a_no_orders_streak" if streak > 1 else "a_no_orders"
        # Drop and category rules would only repeat the same news
        return [t(lang, key, days=streak)]

    if r.revenue_change is not None and r.revenue_change <= cfg.revenue_drop:
        alerts.append(t(lang, "a_revenue_drop", pct=f"{abs(r.revenue_change):.0%}"))
    if r.orders_change is not None and r.orders_change <= cfg.orders_drop:
        alerts.append(t(lang, "a_orders_drop", pct=f"{abs(r.orders_change):.0%}"))

    # Category check: compare with the average of the same weekday over the last 4 weeks
    same_days = _same_weekdays(r.report_date, first, 4)
    if len(same_days) >= 2:
        days = df[df["order_date"].isin([r.report_date] + same_days)]  # small table, whatever the sheet size
        by_cat = days.groupby(["order_date", "category"])["revenue"].sum().unstack(fill_value=0)
        by_cat = by_cat.reindex([r.report_date] + same_days, fill_value=0)
        baseline, current = by_cat.loc[same_days].mean(), by_cat.loc[r.report_date]
        for cat in baseline.sort_values(ascending=False).index:
            if baseline[cat] < cfg.min_category_baseline:
                continue
            change = pct_change(current[cat], baseline[cat])
            if change is not None and change <= cfg.category_drop and len(alerts) < MAX_ALERTS:
                alerts.append(t(lang, "a_category_drop", cat=f"<b>{fmt.esc(cat)}</b>",
                                value=fmt.money(current[cat]), usual=fmt.money(baseline[cat]),
                                change=fmt.signed(change)))
    return alerts


def find_highlights(df, daily, r: Report, cfg: Config, fmt: Fmt, first: date) -> list[str]:
    lang, out = cfg.lang, []
    if r.orders == 0:
        return out
    if r.revenue_change is not None and r.revenue_change >= cfg.revenue_up:
        out.append(t(lang, "h_revenue_up", pct=f"{r.revenue_change:.0%}"))

    history = _same_weekdays(r.report_date, first, 12)
    if len(history) >= 4 and r.revenue > daily.loc[history, "revenue"].max():
        out.append(best_weekday(lang, r.report_date.weekday(), len(history) + 1))

    same_days = _same_weekdays(r.report_date, first, 4)
    if len(same_days) >= 2:
        days = df[df["order_date"].isin([r.report_date] + same_days)]
        by_prod = days.groupby(["order_date", "product"])["revenue"].sum().unstack(fill_value=0)
        by_prod = by_prod.reindex([r.report_date] + same_days, fill_value=0)
        baseline, current = by_prod.loc[same_days].mean(), by_prod.loc[r.report_date]
        rising = []
        for product in baseline.index:
            if baseline[product] < cfg.min_product_baseline:
                continue
            change = pct_change(current[product], baseline[product])
            if change is not None and change >= cfg.product_up:
                rising.append((change, product))
        for change, product in sorted(rising, reverse=True)[:2]:
            out.append(t(lang, "h_product_up", product=f"<b>{fmt.esc(product)}</b>",
                         value=fmt.money(current[product]), usual=fmt.money(baseline[product]),
                         change=fmt.signed(change)))
    return out


def weekly_summary(df, daily, d: date, cfg: Config, fmt: Fmt) -> tuple[str, list[str]]:
    lang = cfg.lang
    cur_start, prev_start, prev_end = d - timedelta(days=6), d - timedelta(days=13), d - timedelta(days=7)
    cur, prev = daily.loc[cur_start:d], daily.loc[prev_start:prev_end]
    rev_c = pct_change(cur["revenue"].sum(), prev["revenue"].sum())
    ord_c = pct_change(cur["orders"].sum(), prev["orders"].sum())
    vs = t(lang, "vs_prev_week")
    lines = [
        f"{t(lang, 'revenue')}: <b>{fmt.money(cur['revenue'].sum())}</b>  {fmt.change(rev_c)} {vs}",
        f"{t(lang, 'orders')}: <b>{int(cur['orders'].sum())}</b>  {fmt.change(ord_c)}",
    ]
    in_cur = df[(df["order_date"] >= cur_start) & (df["order_date"] <= d)]
    in_prev = df[(df["order_date"] >= prev_start) & (df["order_date"] <= prev_end)]
    cat_cur = in_cur.groupby("category")["revenue"].sum()
    cat_prev = in_prev.groupby("category")["revenue"].sum()
    if not cat_cur.empty:
        best = cat_cur.idxmax()
        lines.append(t(lang, "best_category", cat=fmt.esc(best), value=fmt.money(cat_cur[best])))
    changes = {
        cat: pct_change(cat_cur.get(cat, 0.0), base)
        for cat, base in cat_prev.items() if base >= cfg.min_category_baseline * 3
    }
    changes = {c: v for c, v in changes.items() if v is not None}
    if changes:
        up, down = max(changes, key=changes.get), min(changes, key=changes.get)
        if changes[up] >= 0.10:
            lines.append(t(lang, "growing", cat=fmt.esc(up), change=fmt.change(changes[up])))
        if changes[down] <= -0.10:
            lines.append(t(lang, "declining", cat=fmt.esc(down), change=fmt.change(changes[down])))
    title = t(lang, "weekly", start=date_short(lang, cur_start), end=date_short(lang, d))
    return title, lines


# ---------------------------------------------------------------- output
def format_message(r: Report, cfg: Config) -> str:
    """Telegram HTML. Every value from the data is escaped before it gets here."""
    lang, fmt = cfg.lang, Fmt(cfg.lang, cfg.currency)
    lines = [
        t(lang, "title", date=date_long(lang, r.report_date)),
        "",
        f"{t(lang, 'revenue')}: <b>{fmt.money(r.revenue)}</b>  {fmt.change(r.revenue_change)}",
        f"{t(lang, 'orders')}: <b>{r.orders}</b>  {fmt.change(r.orders_change)}",
        f"{t(lang, 'aov')}: <b>{fmt.money(r.aov, cents=True)}</b>  {fmt.change(r.aov_change)}"
        if r.orders else f"{t(lang, 'aov')}: —",
        f"<i>{t(lang, 'vs_week') if r.has_history else t(lang, 'no_history')}</i>",
    ]
    if r.units is not None and r.orders:
        lines.append(t(lang, "units", units=r.units))
    if r.discount_share is not None:
        lines.append(t(lang, "discounted", share=f"{r.discount_share:.0%}"))

    lines += ["", t(lang, "top")]
    if r.top_products:
        lines += [f"{i}. {fmt.esc(name)} — {fmt.money(value)}" for i, (name, value) in enumerate(r.top_products, 1)]
    else:
        lines.append(t(lang, "no_sales"))

    lines.append("")
    if r.alerts:
        lines += [t(lang, "attention")] + [f"• {a}" for a in r.alerts]
    else:
        lines.append(t(lang, "all_good"))
    if r.highlights:
        lines += ["", t(lang, "highlights")] + [f"• {h}" for h in r.highlights]
    if r.weekly:
        lines += ["", r.weekly_title] + r.weekly
    if r.data_notes:
        lines += ["", t(lang, "data_check")] + [f"• {n}" for n in r.data_notes]
    if cfg.demo_mode:
        lines += ["", t(lang, "demo")]
    return "\n".join(lines)


html_to_text = telegram.strip_html


def draw_chart(r: Report, cfg: Config, path: Path) -> Path:
    lang, fmt = cfg.lang, Fmt(cfg.lang, cfg.currency)
    label = str  # matplotlib >= 3.11 lays out Hebrew right-to-left by itself
    daily = r.daily
    start = max(r.report_date - timedelta(days=29), daily.index.min())
    window = daily.loc[start:r.report_date]
    idx = pd.to_datetime(pd.Index(window.index))
    rolling = daily["revenue"].rolling(7).mean().loc[window.index]

    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    ax.bar(idx, window["revenue"], color="#c9d6ea", width=0.8, label=label(t(lang, "chart_daily")))
    ax.plot(idx, rolling.values, color="#2f5d9e", linewidth=2, label=label(t(lang, "chart_avg")))
    if r.has_history and r.week_ago >= start:
        ax.bar(pd.Timestamp(r.week_ago), daily.loc[r.week_ago, "revenue"], color="#8ea6c8", width=0.8,
               label=label(t(lang, "chart_last_week")))
    color = "#d1495b" if r.alerts else "#2f9e6b" if r.highlights else "#2f5d9e"
    ax.bar(idx[-1], r.revenue, color=color, width=0.8, label=label(t(lang, "chart_today")))
    if r.revenue == 0:  # an empty bar is invisible: shade the day instead
        half = pd.Timedelta(hours=10)
        ax.axvspan(idx[-1] - half, idx[-1] + half, color=color, alpha=0.18, linewidth=0)

    top = max(float(window["revenue"].max()), 1.0)
    ax.set_ylim(0, top * 1.18)
    note = fmt.money(r.revenue) + (f"  {r.revenue_change:+.0%}" if r.revenue_change is not None else "")
    label_y = r.revenue if r.revenue > top * 0.08 else top * 0.4   # keep it off the axis on empty days
    ax.annotate(note, (idx[-1], label_y), xytext=(-4, 6), textcoords="offset points",
                ha="right", va="bottom", fontsize=9, fontweight="bold", color=color,
                bbox={"boxstyle": "round,pad=0.25", "facecolor": "white", "edgecolor": "none", "alpha": 0.9})

    title_loc = "right" if lang == "he" else "left"
    ax.set_title(label(t(lang, "chart_title")), loc=title_loc, fontsize=12, fontweight="bold", pad=26)
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="lower left", bbox_to_anchor=(0, 1.0),
              handlelength=1.2, columnspacing=1.2)
    ax.yaxis.set_major_formatter(lambda v, _: fmt.money(v))
    ax.set_xticks(idx[::-1][::7][::-1])   # weekly ticks that end on the report day
    ax.xaxis.set_major_formatter(lambda v, _: date_short(lang, mdates.num2date(v).date()))
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def generate(cfg: Config, out_dir: Path) -> tuple[Report, str, Path]:
    """Build the report and write message.html, message.txt and revenue_chart.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    df, notes = load_orders(cfg)
    report = build_report(df, cfg, notes)
    text = format_message(report, cfg)
    chart = draw_chart(report, cfg, out_dir / "revenue_chart.png")
    (out_dir / "message.html").write_text(text, encoding="utf-8")
    (out_dir / "message.txt").write_text(html_to_text(text), encoding="utf-8")
    return report, text, chart


# ---------------------------------------------------------------- delivery
def _telegram_settings(alert: bool = False) -> tuple[str, str] | None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if alert:
        chat = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip() or chat
    return (token, chat) if token and chat else None


def send_failure_alert(lang: str, report_date: date, reason: str) -> None:
    text = "\n".join([t(lang, "e_header", date=date_long(lang, report_date)), "",
                      html.escape(reason, quote=False), "", t(lang, "e_hint")])
    print(html_to_text(text))
    settings = _telegram_settings(alert=True)
    if not settings:
        return
    try:
        telegram.send_text(*settings, text)
    except telegram.TelegramError as exc:
        print(f"Could not send the alert to Telegram: {exc}", file=sys.stderr)
        return
    OUTPUT_DIR.mkdir(exist_ok=True)
    (OUTPUT_DIR / ALERT_MARKER).write_text("1", encoding="utf-8")
    print("Alert sent to Telegram")


def main() -> int:
    try:
        cfg = load_config()
    except ConfigError as exc:
        lang = os.getenv("REPORT_LANG", "en").strip().lower()
        lang = lang if lang in LANGUAGES else "en"
        try:
            tz = ZoneInfo(os.getenv("REPORT_TZ", "UTC").strip() or "UTC")
        except (ZoneInfoNotFoundError, ValueError):
            tz = timezone.utc
        yesterday = datetime.now(tz).date() - timedelta(days=1)
        send_failure_alert(lang, yesterday, t(lang, "e_config", reason=str(exc)))
        return 1

    try:
        _, text, chart = generate(cfg, OUTPUT_DIR)
    except DataError as exc:
        send_failure_alert(cfg.lang, cfg.report_date, t(cfg.lang, exc.key, **exc.params))
        return 1
    except Exception:
        traceback.print_exc()
        send_failure_alert(cfg.lang, cfg.report_date, t(cfg.lang, "e_internal"))
        return 1

    settings = _telegram_settings()
    if cfg.demo_mode or not settings:
        print(html_to_text(text))
    else:
        # Real sales figures stay out of CI logs, which may be public
        print(f"Report for {cfg.report_date} built (text not printed: real data)")
    if not settings:
        print(f"\nTelegram is not configured: report saved to {OUTPUT_DIR}/ only")
        return 0
    try:
        telegram.send_report(*settings, text, chart)
    except telegram.TelegramError as exc:
        print(f"Telegram delivery failed: {exc}", file=sys.stderr)
        return 1
    print("\nSent to Telegram")
    return 0


if __name__ == "__main__":
    sys.exit(main())
