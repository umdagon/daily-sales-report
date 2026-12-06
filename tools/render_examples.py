"""Render the example posts shown in the README, one per scenario, plus docs/cover.png.

For each example it writes docs/examples/<name>/ with
    message.txt   the report text
    chart.png     the chart that is attached to the post
    post.png      a rendered preview of the Telegram post
and finally docs/cover.png.

Previews are rendered with a local Chromium-based browser in headless mode
(Edge or Chrome), so emoji, Hebrew and fonts look like in the real app.
Set BROWSER=/path/to/browser if it is not found automatically.

    python tools/render_examples.py
"""
import dataclasses
import html
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import daily_report as dr  # noqa: E402
from config import load_config  # noqa: E402
from generate_data import generate  # noqa: E402
from i18n import date_long, t  # noqa: E402

OUT = ROOT / "docs" / "examples"
BG = (230, 235, 238)
TODAY = date(2026, 12, 7)  # Monday, so "yesterday" is a Sunday and the weekly block shows up


@dataclasses.dataclass
class Example:
    name: str
    scenario: str
    lang: str = "en"
    currency: str = "$"
    today: date = date(2026, 12, 6)  # report day: Saturday 5 Dec 2026


EXAMPLES = [
    Example("01-category-drop", "category-drop"),
    Example("02-outage", "outage"),
    Example("03-spike", "spike"),
    Example("04-weekly-summary-ru", "normal", lang="ru", today=TODAY),
    Example("05-bad-data-he", "bad-data", lang="he", currency="₪"),
]


def find_browser() -> str:
    candidates = [
        os.getenv("BROWSER", ""),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("chromium") or "", shutil.which("google-chrome") or "", shutil.which("microsoft-edge") or "",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    sys.exit("No Edge/Chrome found. Set BROWSER=/path/to/browser")


def screenshot(browser: str, html_file: Path, png: Path, width: int, height: int) -> None:
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run(
            [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
             f"--user-data-dir={profile}", "--force-device-scale-factor=2",
             f"--window-size={width},{height}", f"--screenshot={png}", html_file.as_uri()],
            check=True, capture_output=True, timeout=120,
        )


def crop_to_content(png: Path, pad: int = 40) -> None:
    img = Image.open(png).convert("RGB")
    arr = np.asarray(img).astype(int)
    diff = np.abs(arr - np.array(BG)).sum(axis=2) > 12
    rows, cols = np.where(diff)
    if rows.size:
        box = (max(cols.min() - pad, 0), max(rows.min() - pad, 0),
               min(cols.max() + pad, img.width), min(rows.max() + pad, img.height))
        img = img.crop(box)
    img.save(png, optimize=True)


CSS = """
body { margin:0; background: rgb%s; font-family: "Segoe UI", system-ui, -apple-system, Roboto, sans-serif; }
.wrap { padding: 40px; }
.post { width: 460px; background:#fff; border-radius: 14px; overflow:hidden;
        box-shadow: 0 1px 2px rgba(0,0,0,.12); }
.head { display:flex; align-items:center; gap:10px; padding: 10px 14px; }
.avatar { width:34px; height:34px; border-radius:50%%; background:#2f5d9e; color:#fff;
          display:flex; align-items:center; justify-content:center; font-weight:700; font-size:15px; }
.name { font-weight:600; color:#2f5d9e; font-size:15px; }
.sub { color:#8a96a3; font-size:12px; }
.post img { width:100%%; display:block; }
.text { padding: 10px 14px 4px; white-space: pre-wrap; font-size: 14.5px; line-height: 1.42; color:#111; }
.time { text-align:right; color:#8a96a3; font-size:12px; padding: 0 12px 8px; }
""" % (BG,)


def post_html(message_html: str, chart: Path | None, lang: str) -> str:
    direction = "rtl" if lang == "he" else "ltr"
    img = f'<img src="{chart.as_uri()}">' if chart else ""
    return f"""
<div class="post">
  <div class="head"><div class="avatar">S</div>
    <div><div class="name">Daily Sales Report · Demo</div><div class="sub">channel</div></div></div>
  {img}
  <div class="text" dir="{direction}">{message_html}</div>
  <div class="time">07:00</div>
</div>"""


def page(body: str, extra_css: str = "") -> str:
    return f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}{extra_css}</style></head>' \
           f'<body>{body}</body></html>'


def render_post(browser, tmp: Path, name: str, message_html: str, chart: Path | None, lang: str, out: Path):
    html_file = tmp / f"{name}.html"
    html_file.write_text(page(f'<div class="wrap">{post_html(message_html, chart, lang)}</div>'), encoding="utf-8")
    screenshot(browser, html_file, out, 540, 1600)
    crop_to_content(out)


def build_example(ex: Example, browser: str, tmp: Path, base_cfg) -> tuple[str, Path]:
    folder = OUT / ex.name
    folder.mkdir(parents=True, exist_ok=True)
    csv = tmp / f"{ex.name}.csv"
    generate(120, 7, ex.scenario, ex.today).to_csv(csv, index=False)
    cfg = dataclasses.replace(base_cfg, data_source=str(csv), report_date=ex.today - timedelta(days=1),
                              lang=ex.lang, currency=ex.currency, demo_mode=True)
    _, text, chart = dr.generate(cfg, tmp / ex.name)
    shutil.copy(chart, folder / "chart.png")
    (folder / "message.txt").write_text(dr.html_to_text(text), encoding="utf-8")
    render_post(browser, tmp, ex.name, text, folder / "chart.png", ex.lang, folder / "post.png")
    print(f"  {ex.name}")
    return text, folder / "chart.png"


def build_failure_example(browser: str, tmp: Path) -> str:
    """What the owner gets when the sheet itself is broken."""
    folder = OUT / "06-data-source-error"
    folder.mkdir(parents=True, exist_ok=True)
    day = date(2026, 12, 5)
    text = "\n".join([t("en", "e_header", date=date_long("en", day)), "",
                      t("en", "e_missing_columns", cols="order_date, revenue"), "", t("en", "e_hint")])
    (folder / "message.txt").write_text(dr.html_to_text(text), encoding="utf-8")
    render_post(browser, tmp, "error", text, None, "en", folder / "post.png")
    print("  06-data-source-error")
    return text


def build_cover(browser: str, tmp: Path, posts: dict, error_text: str) -> None:
    features = [
        ("📉", "Revenue & orders vs the same weekday last week"),
        ("🧯", "Category collapse even when the total looks fine"),
        ("🚨", "Days with no orders: site or checkout down"),
        ("🧾", "Broken rows, duplicates, a sheet that stopped updating"),
        ("🔥", "Good news too: record days, products taking off"),
        ("📅", "Weekly summary every Sunday"),
        ("🌐", "English · Русский · עברית"),
    ]
    items = "".join(f'<li><span>{e}</span>{html.escape(s)}</li>' for e, s in features)
    cover_css = """
    body { width:1600px; height:1000px; overflow:hidden; }
    .cover { padding: 44px 56px; }
    h1 { font-size: 46px; margin: 0 0 6px; color:#1d2b3a; letter-spacing:-.5px; }
    .tag { font-size: 20px; color:#55687b; margin-bottom: 28px; }
    .cols { display:flex; gap: 32px; align-items:flex-start; }
    .cols .post { width: 440px; }
    .cols .text { font-size: 13px; line-height: 1.38; }
    .feat { width: 470px; }
    .feat h2 { font-size: 22px; color:#1d2b3a; margin: 4px 0 14px; }
    .feat ul { list-style:none; padding:0; margin:0; }
    .feat li { font-size: 18px; color:#2b3a4a; margin: 0 0 14px; display:flex; gap:12px; line-height:1.35; }
    .feat li span { width: 28px; flex: none; }
    .stack { margin-top: 22px; font-size: 16px; color:#55687b; }
    .feat .post { width: 470px; margin-top: 26px; }
    .feat .caption { font-size: 15px; color:#55687b; margin: 26px 0 -14px; }
    """
    body = f"""<div class="cover">
      <h1>Automated Daily Sales Report</h1>
      <div class="tag">Every morning the store owner gets yesterday's numbers in Telegram, with a warning when something looks wrong.</div>
      <div class="cols">
        {post_html(*posts["01-category-drop"], "en")}
        {post_html(*posts["03-spike"], "en")}
        <div class="feat"><h2>What it catches</h2><ul>{items}</ul>
          <div class="stack">Python · pandas · matplotlib · Google Sheets / CSV · Telegram · GitHub Actions</div>
          <div class="caption">And when the sheet itself breaks:</div>
          {post_html(error_text, None, "en")}</div>
      </div></div>"""
    html_file = tmp / "cover.html"
    html_file.write_text(page(body, cover_css), encoding="utf-8")
    out = ROOT / "docs" / "cover.png"
    screenshot(browser, html_file, out, 1600, 1000)
    Image.open(out).resize((1600, 1000), Image.LANCZOS).save(out, optimize=True)
    print("  cover.png")


def main() -> None:
    browser = find_browser()
    os.environ.pop("REPORT_DATE", None)
    base_cfg = load_config()
    if OUT.exists():
        shutil.rmtree(OUT)
    print("Building examples:")
    with tempfile.TemporaryDirectory() as tmp_name:
        tmp = Path(tmp_name)
        posts = {}
        for ex in EXAMPLES:
            posts[ex.name] = build_example(ex, browser, tmp, base_cfg)
        error_text = build_failure_example(browser, tmp)
        build_cover(browser, tmp, posts, error_text)
    print(f"Done: {OUT.relative_to(ROOT)} and docs/cover.png")


if __name__ == "__main__":
    main()
