"""Last-resort Telegram alert when the workflow fails.

Runs from the workflow's `if: failure()` step. Uses only the standard
library, so it still works when installing dependencies was what failed.
Skips sending if daily_report.py already posted a specific alert.
The message holds only a link to the run, never error details.
"""
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

MESSAGES = {
    "en": "⚠️ The daily sales report could not be sent today. Details: {url}",
    "ru": "⚠️ Сегодня отчёт о продажах не отправлен. Подробности: {url}",
    "he": "⚠️ דוח המכירות היומי לא נשלח היום. פרטים: {url}",
}
TOKEN_RE = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{30,50}")
CHAT_RE = re.compile(r"-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31}")


def main() -> int:
    if Path("output/.alert_sent").exists():
        print("An alert was already sent by the report script")
        return 0
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = (os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip() or os.getenv("TELEGRAM_CHAT_ID", "").strip())
    if not (TOKEN_RE.fullmatch(token) and CHAT_RE.fullmatch(chat)):
        print("Telegram is not configured or has an invalid format; no alert sent")
        return 0

    run_url = "{}/{}/actions/runs/{}".format(
        os.getenv("GITHUB_SERVER_URL", "https://github.com"),
        os.getenv("GITHUB_REPOSITORY", ""),
        os.getenv("GITHUB_RUN_ID", ""),
    )
    lang = os.getenv("REPORT_LANG", "en").strip().lower()
    text = MESSAGES.get(lang, MESSAGES["en"]).format(url=run_url)
    body = json.dumps({"chat_id": chat, "text": text, "link_preview_options": {"is_disabled": True}}).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/sendMessage",
        data=body, headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            ok = json.load(resp).get("ok")
    except Exception as exc:  # never print the exception text: it can include the URL with the token
        print(f"Failure alert not sent ({type(exc).__name__})", file=sys.stderr)
        return 1
    print("Failure alert sent" if ok else "Telegram rejected the failure alert")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
