"""Settings read from environment variables, validated once at start-up.

Every threshold a store owner may want to tune lives here, so changing the
report never requires editing code. Percent values are given as plain
numbers: ALERT_REVENUE_DROP=30 means "alert when revenue falls 30% or more".
"""
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LANGUAGES = ("en", "ru", "he")
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class ConfigError(Exception):
    """A setting is missing or has an invalid value."""


@dataclass(frozen=True)
class Config:
    data_source: str
    report_date: date
    tz: str
    lang: str
    currency: str
    revenue_drop: float          # e.g. -0.30
    orders_drop: float           # e.g. -0.30
    category_drop: float         # e.g. -0.60
    min_category_baseline: float
    revenue_up: float            # e.g. 0.30, positive highlight
    product_up: float            # e.g. 1.00, a product doubled its usual sales
    min_product_baseline: float
    week_end_day: int            # 0=Mon .. 6=Sun; weekly summary is added on this day
    date_dayfirst: bool          # how to read non-ISO dates: 06.11.2026 = 6 Nov (True) or 11 Jun
    demo_mode: bool


def _percent(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default / 100
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from None
    if not 0 < value <= 1000:
        raise ConfigError(f"{name} must be between 0 and 1000 (percent), got {raw!r}")
    return value / 100


def _amount(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"{name} must be a number, got {raw!r}") from None
    if value < 0:
        raise ConfigError(f"{name} must not be negative")
    return value


def today_in(tz: str) -> date:
    return datetime.now(ZoneInfo(tz)).date()


def load_config() -> Config:
    tz = os.getenv("REPORT_TZ", "UTC").strip() or "UTC"
    try:
        ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        raise ConfigError(f"REPORT_TZ is not a valid time zone: {tz!r}") from None

    raw_date = os.getenv("REPORT_DATE", "").strip()
    if raw_date:
        try:
            report_date = date.fromisoformat(raw_date)
        except ValueError:
            raise ConfigError(f"REPORT_DATE must be YYYY-MM-DD, got {raw_date!r}") from None
    else:
        # "Yesterday" in the store's time zone, not the server's (GitHub runners use UTC)
        report_date = today_in(tz) - timedelta(days=1)

    lang = os.getenv("REPORT_LANG", "en").strip().lower() or "en"
    if lang not in LANGUAGES:
        raise ConfigError(f"REPORT_LANG must be one of {', '.join(LANGUAGES)}, got {lang!r}")

    week_end = os.getenv("WEEK_END_DAY", "sun").strip().lower() or "sun"
    if week_end not in WEEKDAYS:
        raise ConfigError(f"WEEK_END_DAY must be one of {', '.join(WEEKDAYS)}, got {week_end!r}")

    currency = os.getenv("CURRENCY", "$").strip() or "$"
    if len(currency) > 3 or any(ch in "<>&\"'" for ch in currency):
        raise ConfigError("CURRENCY must be a short symbol such as $, € or ₪")

    dayfirst_raw = os.getenv("DATE_DAYFIRST", "").strip().lower()
    if dayfirst_raw and dayfirst_raw not in ("1", "0", "true", "false", "yes", "no"):
        raise ConfigError("DATE_DAYFIRST must be true or false")
    # Default follows the language: Russian and Hebrew sheets usually write 06.11.2026 for 6 November
    date_dayfirst = dayfirst_raw in ("1", "true", "yes") if dayfirst_raw else lang in ("ru", "he")

    return Config(
        data_source=os.getenv("DATA_SOURCE", "data/orders.csv").strip() or "data/orders.csv",
        report_date=report_date,
        tz=tz,
        lang=lang,
        currency=currency,
        revenue_drop=-_percent("ALERT_REVENUE_DROP", 30),
        orders_drop=-_percent("ALERT_ORDERS_DROP", 30),
        category_drop=-_percent("ALERT_CATEGORY_DROP", 60),
        min_category_baseline=_amount("ALERT_MIN_CATEGORY_BASELINE", 100),
        revenue_up=_percent("HIGHLIGHT_REVENUE_UP", 30),
        product_up=_percent("HIGHLIGHT_PRODUCT_UP", 100),
        min_product_baseline=_amount("HIGHLIGHT_MIN_PRODUCT_BASELINE", 150),
        week_end_day=WEEKDAYS.index(week_end),
        date_dayfirst=date_dayfirst,
        demo_mode=os.getenv("DEMO_MODE", "").strip().lower() in ("1", "true", "yes"),
    )
