# Automated Daily Sales Report

Every morning the store owner gets one Telegram post with yesterday's numbers, the top products and a warning if something looks wrong. If the data itself is broken, an alert arrives instead of silence. No dashboards to open, no spreadsheets to check.

**Live demo:** subscribe to [@YOUR_DEMO_CHANNEL](https://t.me/YOUR_DEMO_CHANNEL). A bot posts a fresh report there every morning, around 7–8 am Israel time, using synthetic data that rotates through normal days, problems and good days.

![Report example](docs/cover.png)

## The problem

Small online stores usually keep orders in a spreadsheet or export them from their shop platform. Checking the numbers takes time, so it is done irregularly, and problems (a product out of stock, a broken product page, a dead checkout) are noticed days later.

## What the report shows

| Block | Details |
|---|---|
| Revenue, orders, average order | Compared with the **same weekday last week**: weekdays differ a lot, so Friday vs Thursday is misleading |
| Units sold, share sold with a discount | Explains why the average order changed |
| Top 3 products | What sells right now |
| ⚠️ Needs attention | Alert rules below |
| 🔥 Highlights | Revenue up 30%+, best weekday in N weeks, products selling 2× their usual |
| 📅 Weekly summary | On the last day of the week: week vs previous week, best, growing and declining categories |
| 🧾 Data check | Skipped broken rows, removed duplicates, a sheet that stopped updating |

Languages: English, Russian, Hebrew (`REPORT_LANG=en|ru|he`). Product and category names come from the sheet (cleaned of line breaks and link-like characters, see Security).

## Alert rules

Simple thresholds a store owner can understand. All of them are environment variables, so changing them never requires editing code:

| Rule | Default | Setting |
|---|---|---|
| Revenue down vs the same weekday last week | 30% | `ALERT_REVENUE_DROP` |
| Orders down vs the same weekday last week | 30% | `ALERT_ORDERS_DROP` |
| A category down vs its average for that weekday over the last 4 weeks | 60% | `ALERT_CATEGORY_DROP` |
| Ignore categories smaller than (per usual day) | 100 | `ALERT_MIN_CATEGORY_BASELINE` |
| No orders at all, or several empty days in a row | always on | |
| Highlight: revenue up | 30% | `HIGHLIGHT_REVENUE_UP` |
| Highlight: product up vs its usual | 100% | `HIGHLIGHT_PRODUCT_UP` |
| Ignore products smaller than (per usual day) | 150 | `HIGHLIGHT_MIN_PRODUCT_BASELINE` |

Other settings: `REPORT_DATE` (YYYY-MM-DD, default yesterday), `REPORT_TZ`, `REPORT_LANG`, `CURRENCY`, `WEEK_END_DAY` (`mon`…`sun`, default `sun`), `DATE_DAYFIRST`, `DEMO_MODE`.

Why the category rule matters: total revenue can look almost normal while one category collapses. In the first example below revenue is down only 27% (no total alert), but the category rule catches that *Home Textile* sold nothing.

## Examples

Generated with `python tools/render_examples.py` (needs Edge or Chrome for the previews), so they always match the current code. Each folder has the post preview, the chart and the message text.

| Scenario | Post |
|---|---|
| One category collapses | [01-category-drop](docs/examples/01-category-drop/post.png) |
| No orders at all (site down) | [02-outage](docs/examples/02-outage/post.png) |
| Record day, a product goes viral | [03-spike](docs/examples/03-spike/post.png) |
| Sunday with the weekly summary, in Russian | [04-weekly-summary-ru](docs/examples/04-weekly-summary-ru/post.png) |
| Broken and duplicate rows, in Hebrew with ₪ (the skipped rows also make *Office* look low, and the post says the numbers may be understated) | [05-bad-data-he](docs/examples/05-bad-data-he/post.png) |
| The sheet lost its columns: alert instead of a report | [06-data-source-error](docs/examples/06-data-source-error/post.png) |

## How it works

```
Google Sheet / CSV  →  Python (pandas)  →  metrics, alerts, data checks  →  chart (matplotlib)  →  Telegram
                                   ↑
                    GitHub Actions runs it every morning
```

- The report and chart go out as **one post** (photo with caption). A long report, e.g. with the weekly summary, is split into photo + message.
- Real-world sheets are read as they are: ISO and `06.11.2026` dates (`DATE_DAYFIRST`, default on for RU/HE), timestamps with time zones, amounts like `$1,234.50`, `10,50` or `(15)` for a refund, lines without an order id, extra columns.
- Bad rows are skipped and **listed in the post**, exact duplicates are removed.
- Days without sales count as zero, so an empty day raises an alert instead of disappearing or crashing the script.
- If the data cannot be used at all (sheet unreachable, columns renamed, no valid rows), a short alert explains what to fix. If the job fails for any other reason, a last-resort alert with a link to the run is sent.
- "Yesterday" is calculated in the store's time zone (`REPORT_TZ`), not the server's.

## Security

The demo bot posts to a public channel, so the setup is locked down:

- **Send-only bot.** It only calls `sendMessage` / `sendPhoto`; it never reads updates and has no webhook, so there is nothing for strangers to talk to. In @BotFather, also set `/setjoingroups` → Disable.
- **Least channel rights.** Add the bot to the channel as an admin with only *Post messages*.
- **Secrets only in GitHub Secrets.** The token is never printed: network errors are rebuilt without the request URL (which contains the token), and Telegram's error text is masked. The sheet link is treated the same way.
- **No injection into the post.** Product and category names come from a sheet anyone with edit access can change. They are HTML-escaped, line breaks and invisible characters (e.g. RTL override) are removed, and characters that Telegram turns into links by itself (`evil.io`, `t.me/x`, `@user`, `#tag`, `$TAG`) are replaced with look-alikes that are not clickable. Link previews are off.
- **Strict inputs.** Token and chat id are format-checked; the data source must be `https://` or a local file (no `http://`, `file://`). Every redirect hop is checked for https, the download has a size limit and one overall deadline.
- **Hardened workflow.** `permissions: contents: read`, actions pinned to commit SHAs, `persist-credentials: false`, manual inputs passed through env (no script injection), job timeout, Dependabot for actions and packages. Dependencies are installed with `--require-hashes`, so a tampered package cannot run next to the token.
- **Real data stays private.** The demo workflow always uses synthetic data and marks every post "Demo · synthetic data". With real data (`DEMO_MODE` off) the report text is not printed to the Actions log. For a real store, use a private repository, a private chat for reports, and `TELEGRAM_ALERT_CHAT_ID` pointing to a private chat.

## Run it locally

Python 3.12+.

```bash
pip install --require-hashes -r requirements.txt -r requirements-dev.txt
python src/generate_data.py --scenario category-drop   # or normal, outage, spike, bad-data, auto
python src/daily_report.py      # prints the report, saves output/message.html, message.txt, revenue_chart.png
python -m pytest -q             # 74 tests: rules, edge cases, messy data, languages, security
```

To change dependencies, edit `requirements.in` / `requirements-dev.in` and run `pip-compile --generate-hashes`.

Without Telegram settings, the report is only saved to `output/`.

## Set up the public demo channel

1. Create a bot with @BotFather, copy the token, then `/setjoingroups` → Disable.
2. Create a public channel, add the bot as an admin with only *Post messages*.
3. In the repository: Settings → Secrets and variables → Actions → add secrets `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (`@your_channel`). Optional: `TELEGRAM_ALERT_CHAT_ID` to send failure alerts to a private chat instead of the channel; variables `REPORT_LANG`, `CURRENCY`.
4. Actions → Daily sales report → Run workflow to post the first report (pick any scenario).

## Use with real data

1. Keep orders in a Google Sheet with columns `order_id, order_date, product, category, revenue` (optional: `quantity`, `discount`; other columns are ignored). Use a **private** repository: Actions logs of public repositories are public.
2. Publish the sheet as CSV (File → Share → Publish to web → CSV) and save the link as the secret `DATA_SOURCE`.
3. In `.github/workflows/daily-report.yml`: delete the "Generate demo data" step, set `DATA_SOURCE: ${{ secrets.DATA_SOURCE }}`, remove `DEMO_MODE`, and set `REPORT_TZ` to the store's time zone (plus `CURRENCY`, `DATE_DAYFIRST` if needed).
4. Send reports to a **private** chat: the owner's chat id or a private channel.

## About the data

The demo uses synthetic data for a fictional home goods store (`src/generate_data.py`): weekday seasonality, slow growth, discounts, and a selectable situation on the last day: `normal`, `category-drop`, `outage`, `spike`, `bad-data`, or `auto` (rotates through them by date, mostly normal days).

## Tech

Python, pandas, matplotlib, requests, GitHub Actions, pytest.
