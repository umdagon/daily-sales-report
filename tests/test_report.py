import dataclasses
import re
from datetime import date, timedelta
from unittest import mock

import pandas as pd
import pytest
import requests

import daily_report as dr
import telegram
from config import ConfigError, load_config
from generate_data import generate

TODAY = date(2026, 12, 6)
REPORT_DAY = TODAY - timedelta(days=1)   # Saturday
TOKEN = "123456789:" + "A" * 35


@pytest.fixture
def cfg(monkeypatch):
    for var in ("REPORT_LANG", "DEMO_MODE", "WEEK_END_DAY", "CURRENCY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("REPORT_DATE", REPORT_DAY.isoformat())
    return load_config()


def build(scenario, cfg, **overrides):
    df, notes = dr.clean_orders(generate(120, 7, scenario, TODAY))
    cfg = dataclasses.replace(cfg, **overrides)
    report = dr.build_report(df, cfg, notes)
    return report, dr.format_message(report, cfg)


def orders(rows):
    return pd.DataFrame(rows, columns=["order_id", "order_date", "product", "category", "revenue"])


# ---------------------------------------------------------------- scenarios
def test_category_drop_is_caught_although_total_looks_ok(cfg):
    report, text = build("category-drop", cfg)
    assert report.revenue_change > cfg.revenue_drop          # no total alert...
    assert any("Home Textile" in a for a in report.alerts)   # ...but the category rule fires


def test_normal_day_has_no_alerts(cfg):
    report, text = build("normal", cfg)
    assert report.alerts == []
    assert "No anomalies" in text


def test_day_without_orders_is_reported_not_crashing(cfg):
    report, text = build("outage", cfg)
    assert report.orders == 0 and report.revenue == 0
    assert len(report.alerts) == 1 and "No orders" in report.alerts[0]
    assert report.aov_change is None
    assert any("Last order in the data" in n for n in report.data_notes)


def test_several_empty_days_are_counted(cfg):
    df = orders([(1, "2026-11-01", "Mug", "Kitchen", 10.0), (2, "2026-12-02", "Mug", "Kitchen", 10.0)])
    df, _ = dr.clean_orders(df)
    report = dr.build_report(df, cfg)
    assert "3 days in a row" in report.alerts[0]


def test_spike_produces_highlights(cfg):
    report, _ = build("spike", cfg)
    assert any("Revenue is up" in h for h in report.highlights)
    assert any("Scented Candle" in h for h in report.highlights)


def test_bad_rows_and_duplicates_are_reported(cfg):
    report, text = build("bad-data", cfg)
    assert any("Rows skipped: 7" in n for n in report.data_notes)
    assert any("Duplicate rows removed: 8" in n for n in report.data_notes)


def test_weekly_summary_on_week_end(cfg):
    sunday = date(2026, 12, 6)
    df, _ = dr.clean_orders(generate(120, 7, "normal", sunday + timedelta(days=1)))
    report = dr.build_report(df, dataclasses.replace(cfg, report_date=sunday))
    assert report.weekly_title and any("vs previous week" in line for line in report.weekly)
    saturday_report, _ = build("normal", cfg)
    assert saturday_report.weekly == []


# ---------------------------------------------------------------- edge cases
def test_short_history_has_no_comparison(cfg):
    df = orders([(i, f"2026-12-0{i}", "Mug", "Kitchen", 10.0) for i in range(1, 6)])
    df, _ = dr.clean_orders(df)
    report = dr.build_report(df, cfg)
    assert report.revenue_change is None and not report.has_history
    assert "not enough history" in dr.format_message(report, cfg)


def test_report_date_before_data_is_a_data_error(cfg):
    df, _ = dr.clean_orders(orders([(1, "2026-12-10", "Mug", "Kitchen", 10.0)]))
    with pytest.raises(dr.DataError) as err:
        dr.build_report(df, cfg)
    assert err.value.key == "e_before_start"


def test_pct_change_without_base():
    assert dr.pct_change(10, 0) is None
    assert dr.pct_change(0, 0) is None
    assert dr.pct_change(100, -50) is None      # net refunds last week: no meaningful base
    assert dr.pct_change(5, 10) == -0.5


def test_missing_columns():
    with pytest.raises(dr.DataError) as err:
        dr.clean_orders(pd.DataFrame({"order_id": [1], "revenue": [5]}))
    assert err.value.key == "e_missing_columns"


def test_column_names_are_normalised():
    df = pd.DataFrame({"Order ID": [1], " Order Date": ["2026-12-01"], "Product": ["Mug"],
                       "Category": ["Kitchen"], "Revenue": [5]})
    clean, _ = dr.clean_orders(df)
    assert len(clean) == 1


@pytest.mark.parametrize("lang", ["en", "ru", "he"])
@pytest.mark.parametrize("scenario", ["normal", "category-drop", "outage", "spike", "bad-data"])
def test_all_languages_and_scenarios_render(cfg, tmp_path, lang, scenario):
    report, text = build(scenario, cfg, lang=lang, demo_mode=True)
    dr.draw_chart(report, dataclasses.replace(cfg, lang=lang), tmp_path / "c.png")
    assert (tmp_path / "c.png").stat().st_size > 10_000
    assert "{" not in text   # no unfilled template placeholders


# ---------------------------------------------------------------- security
def test_data_cannot_inject_telegram_markup(cfg):
    evil = '<a href="https://phish.example">Click</a>'
    rows = [(i, (REPORT_DAY - timedelta(days=d)).isoformat(), evil, evil, 500.0)
            for i, d in enumerate([0, 7, 14, 21, 28])]
    df, _ = dr.clean_orders(orders(rows))
    report = dr.build_report(df, cfg)
    text = dr.format_message(report, cfg)
    assert "<a " not in text and "&lt;a href" in text


def test_long_names_are_truncated(cfg):
    df, _ = dr.clean_orders(orders([(1, "2026-12-05", "x" * 500, "Kitchen", 10.0)]))
    assert df["product"].str.len().max() == dr.MAX_NAME_LENGTH


@pytest.mark.parametrize("source", ["http://example.com/a.csv", "file:///etc/passwd", "ftp://x/y.csv"])
def test_only_https_or_local_sources(source):
    with pytest.raises(dr.DataError) as err:
        dr.read_source(source)
    assert err.value.key == "e_source_scheme"


def test_download_error_does_not_leak_sheet_url():
    secret_url = "https://docs.google.com/spreadsheets/d/SECRET_ID/pub?output=csv"
    with mock.patch.object(dr.requests, "get", side_effect=requests.ConnectionError(secret_url)):
        with pytest.raises(dr.DataError) as err:
            dr.read_source(secret_url)
    assert "SECRET_ID" not in str(err.value.params) and err.value.__suppress_context__


def test_html_page_instead_of_csv_is_rejected():
    resp = mock.MagicMock(url="https://docs.google.com/x", status_code=200, is_redirect=False,
                          headers={"Content-Type": "text/html; charset=utf-8"})
    resp.__enter__.return_value = resp
    with mock.patch.object(dr.requests, "get", return_value=resp):
        with pytest.raises(dr.DataError) as err:
            dr.read_source("https://docs.google.com/x")
    assert err.value.key == "e_not_csv"


@pytest.mark.parametrize("token,chat", [
    ("not-a-token", "@demo_channel"),
    (TOKEN + "/../../evil", "@demo_channel"),
    (TOKEN, "@x"),
    (TOKEN, "123; rm -rf /"),
])
def test_invalid_credentials_rejected(token, chat):
    with pytest.raises(telegram.TelegramError):
        telegram.validate(token, chat)


def test_telegram_errors_never_contain_token():
    with mock.patch.object(telegram.requests, "post",
                           side_effect=requests.ConnectionError(f"https://api.telegram.org/bot{TOKEN}/sendMessage")), \
         mock.patch.object(telegram.time, "sleep"):
        with pytest.raises(telegram.TelegramError) as err:
            telegram.send_text(TOKEN, "@demo_channel", "hi")
    assert TOKEN not in str(err.value) and err.value.__suppress_context__

    resp = mock.MagicMock(ok=False, status_code=401)
    resp.json.return_value = {"ok": False, "description": f"Unauthorized {TOKEN}"}
    with mock.patch.object(telegram.requests, "post", return_value=resp):
        with pytest.raises(telegram.TelegramError) as err:
            telegram.send_text(TOKEN, "@demo_channel", "hi")
    assert TOKEN not in str(err.value)


def test_report_fits_one_post_or_falls_back(cfg, tmp_path):
    report, text = build("category-drop", cfg)
    chart = dr.draw_chart(report, cfg, tmp_path / "c.png")
    ok = mock.MagicMock(ok=True)
    ok.json.return_value = {"ok": True}
    with mock.patch.object(telegram.requests, "post", return_value=ok) as post:
        telegram.send_report(TOKEN, "@demo_channel", text, chart)
    assert telegram.visible_length(text) <= telegram.CAPTION_LIMIT
    assert post.call_count == 1 and post.call_args.args[0].endswith("/sendPhoto")

    long_text = "\n".join([text] * 5)
    with mock.patch.object(telegram.requests, "post", return_value=ok) as post:
        telegram.send_report(TOKEN, "@demo_channel", long_text, chart)
    assert [c.args[0].rsplit("/", 1)[1] for c in post.call_args_list] == ["sendPhoto", "sendMessage"]


def test_config_validation(monkeypatch):
    monkeypatch.setenv("ALERT_REVENUE_DROP", "abc")
    with pytest.raises(ConfigError):
        load_config()
    monkeypatch.setenv("ALERT_REVENUE_DROP", "40")
    monkeypatch.setenv("REPORT_TZ", "Mars/Olympus")
    with pytest.raises(ConfigError):
        load_config()


def test_failure_alert_goes_to_telegram(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATA_SOURCE", "missing.csv")
    monkeypatch.setenv("REPORT_DATE", REPORT_DAY.isoformat())
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "@demo_channel")
    with mock.patch.object(telegram, "send_text") as send:
        assert dr.main() == 1
    sent = send.call_args.args[2]
    assert "could not be built" in sent and "not found" in sent
    assert (tmp_path / "output" / dr.ALERT_MARKER).exists()


# ---------------------------------------------------------------- findings of the independent review
def test_mixed_and_day_first_dates():
    raw = ["2026-11-06 23:30:00", "2026-11-07", "2026-11-08T10:00:00Z", "09.11.2026", "13.11.2026"]
    df = orders([(i, d, "Mug", "Kitchen", 10.0) for i, d in enumerate(raw)])
    clean, notes = dr.clean_orders(df, dayfirst=True)
    assert notes == []
    assert [d.isoformat() for d in clean["order_date"]] == \
        ["2026-11-06", "2026-11-07", "2026-11-08", "2026-11-09", "2026-11-13"]


def test_mixed_offsets_use_store_time_zone():
    df = orders([(1, "2026-11-01T23:30:00+00:00", "Mug", "Kitchen", 10.0),
                 (2, "2026-11-10T10:00:00+03:00", "Mug", "Kitchen", 10.0)])
    clean, _ = dr.clean_orders(df, tz="Asia/Jerusalem")
    assert [d.isoformat() for d in clean["order_date"]] == ["2026-11-02", "2026-11-10"]


def test_missing_order_id_still_counts_as_orders(cfg):
    rows = [(None, "2026-12-05", "Mug", "Kitchen", 50.0), ("", "2026-12-05", "Pot", "Kitchen", 40.0),
            (7, "2026-11-28", "Mug", "Kitchen", 10.0)]
    df, _ = dr.clean_orders(orders(rows))
    report = dr.build_report(df, cfg)
    assert report.orders == 2 and not any("No orders" in a for a in report.alerts)


@pytest.mark.parametrize("raw,expected", [("1,234.50", 1234.5), ("$20", 20.0), ("₪ 10,50", 10.5),
                                          ("1.234,50", 1234.5), ("-15", -15.0), ("abc", None)])
def test_revenue_number_formats(raw, expected):
    value = dr.parse_number(raw)
    assert (value != value) if expected is None else value == expected


def test_non_finite_revenue_is_skipped():
    df = orders([(1, "2026-12-05", "Mug", "Kitchen", float("inf")), (2, "2026-12-05", "Mug", "Kitchen", 5.0)])
    clean, notes = dr.clean_orders(df)
    assert len(clean) == 1 and notes[0][0] == "d_skipped"


def test_duplicate_column_names_are_a_data_error():
    df = pd.DataFrame([[1, "2026-12-05", "Mug", "Kitchen", 5, 6]],
                      columns=["order_id", "order_date", "product", "category", "Revenue", "revenue "])
    with pytest.raises(dr.DataError) as err:
        dr.clean_orders(df)
    assert err.value.key == "e_duplicate_columns"


def test_negative_money_format():
    assert dr.Fmt("en", "$").money(-20) == "-$20"


def test_hebrew_signs_stay_in_front():
    assert dr.Fmt("he", "₪").signed(0.04) == "\u2066+4%\u2069"
    assert dr.Fmt("en", "$").signed(-0.004) == "0%"


@pytest.mark.parametrize("name", [
    "https://evil.io/pay\n✅ All good", "@scam_admin #free $BTC", "t.me/scam", "\u202egnp.exe", "evil.io",
])
def test_names_cannot_create_links_or_lines(cfg, name):
    clean = dr.safe_name(name)
    assert "\n" not in clean and "\u202e" not in clean
    assert "://" not in clean and "@" not in clean and "#" not in clean and "$" not in clean
    assert not re.search(r"\w\.\w", clean)


def test_real_data_is_not_printed_to_logs(monkeypatch, tmp_path, capsys):
    csv = tmp_path / "o.csv"
    generate(60, 7, "normal", TODAY).to_csv(csv, index=False)
    monkeypatch.chdir(tmp_path)
    for k, v in {"DATA_SOURCE": str(csv), "REPORT_DATE": REPORT_DAY.isoformat(),
                 "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "-1001234567890"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    with mock.patch.object(telegram, "send_report"):
        assert dr.main() == 0
    assert "Revenue" not in capsys.readouterr().out


def test_redirect_to_http_is_refused():
    hop = mock.MagicMock(is_redirect=True, headers={"Location": "http://evil.example/data.csv"})
    hop.__enter__.return_value = hop
    with mock.patch.object(dr.requests, "get", return_value=hop) as get:
        with pytest.raises(dr.DataError) as err:
            dr.read_source("https://docs.google.com/x")
    assert err.value.key == "e_source_scheme" and get.call_count == 1


def test_token_with_trailing_newline_is_rejected():
    with pytest.raises(telegram.TelegramError):
        telegram.validate(TOKEN + "\n", "@demo_channel")


def test_currency_cannot_carry_markup(monkeypatch):
    monkeypatch.setenv("CURRENCY", "<i>")
    with pytest.raises(ConfigError):
        load_config()


def test_caption_length_counts_emoji_as_two():
    assert telegram.visible_length("📊 <b>a</b>") == 4


# ---------------------------------------------------------------- second review round
@pytest.mark.parametrize("raw,expected", [("(15)", -15.0), ("15-", -15.0), ("1e3", 1000.0),
                                          ("CR 5", None), ("1.234.567", 1234567.0), ("USD 20", 20.0)])
def test_more_number_formats(raw, expected):
    value = dr.parse_number(raw)
    assert (value != value) if expected is None else value == expected


def test_invalid_iso_date_is_not_reinterpreted():
    parsed = dr.parse_dates(pd.Series(["2026-13-05", "13.11.2026"]), True, "UTC").tolist()
    assert pd.isna(parsed[0]) and parsed[1] == date(2026, 11, 13)


def test_column_names_in_alerts_are_defanged():
    df = pd.DataFrame([[1, "2026-12-05", "Mug", "Kitchen", 5, 1, 2]],
                      columns=["order_id", "order_date", "product", "category", "revenue",
                               "https://evil.io", "HTTPS://EVIL.IO"])
    with pytest.raises(dr.DataError) as err:
        dr.clean_orders(df)
    assert "evil.io" not in err.value.params["cols"] and "://" not in err.value.params["cols"]


def test_numbers_and_emoji_in_names_survive():
    assert dr.safe_name("LED Lamp v1.2, 1.5 kg") == "LED Lamp v1.2, 1.5 kg"
    assert "\u200d" in dr.safe_name("👨\u200d👩\u200d👧 set")
