"""Send-only Telegram delivery.

Security notes:
- The bot only calls sendMessage / sendPhoto. It never reads updates and has
  no webhook, so there is nothing inbound to attack.
- The token is part of the API URL. Exceptions from `requests` contain that
  URL, so they are never re-raised as-is: errors are rebuilt from the HTTP
  status and Telegram's description, with the token masked.
- Token and chat id are validated before use, so a malformed secret cannot
  change the request path.
- Message text is built from escaped values only (see format_message), so
  data from the order sheet cannot inject links or markup into a public post.
"""
import html
import json
import re
import time
from pathlib import Path

import requests

API = "https://api.telegram.org"
CAPTION_LIMIT = 1000   # Telegram allows 1024; keep a margin
TEXT_LIMIT = 4000      # Telegram allows 4096
TIMEOUT = 30

_TOKEN_RE = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{30,50}")
_CHAT_RE = re.compile(r"-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,31}")
TAG_RE = re.compile(r"<[^>]+>")


class TelegramError(Exception):
    """Delivery failed. The message never contains the bot token."""


def validate(token: str, chat_id: str) -> None:
    if not _TOKEN_RE.fullmatch(token or ""):
        raise TelegramError("TELEGRAM_BOT_TOKEN has an invalid format")
    if not _CHAT_RE.fullmatch(chat_id or ""):
        raise TelegramError("Telegram chat id must be a number or @channelname")


def strip_html(html_text: str) -> str:
    """Plain text as the reader sees it: tags removed, entities decoded."""
    return html.unescape(TAG_RE.sub("", html_text))


def visible_length(html_text: str) -> int:
    """Length Telegram counts against its limits: UTF-16 code units (an emoji counts as 2)."""
    return len(strip_html(html_text).encode("utf-16-le")) // 2


def _post(token: str, method: str, data: dict, files: dict | None = None) -> dict:
    url = f"{API}/bot{token}/{method}"
    for attempt in range(3):
        try:
            resp = requests.post(url, data=data, files=files, timeout=TIMEOUT)
        except requests.RequestException as exc:
            # `from None`: the original exception text includes the URL with the token
            if attempt == 2:
                raise TelegramError(f"{method}: network error ({type(exc).__name__})") from None
            time.sleep(2 * (attempt + 1))
            continue
        try:
            payload = resp.json()
        except ValueError:
            payload = {}
        if resp.ok and payload.get("ok"):
            return payload
        retry_after = (payload.get("parameters") or {}).get("retry_after")
        if attempt < 2 and (resp.status_code == 429 or resp.status_code >= 500):
            time.sleep(min(int(retry_after or 3), 30))
            if files:  # rewind uploaded files before retrying
                for f in files.values():
                    f.seek(0)
            continue
        description = str(payload.get("description", ""))[:200].replace(token, "***")
        raise TelegramError(f"{method} failed: HTTP {resp.status_code} {description}".strip())
    raise TelegramError(f"{method} failed after retries")


def _base(chat_id: str) -> dict:
    return {
        "chat_id": chat_id,
        "parse_mode": "HTML",
        "link_preview_options": json.dumps({"is_disabled": True}),
    }


def _split(html_text: str, limit: int = TEXT_LIMIT) -> list[str]:
    """Split on line breaks; every line of our messages is self-contained HTML."""
    parts, current = [], ""
    for line in html_text.split("\n"):
        candidate = f"{current}\n{line}" if current else line
        if visible_length(candidate) > limit and current:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


def send_text(token: str, chat_id: str, html_text: str) -> None:
    validate(token, chat_id)
    for part in _split(html_text):
        _post(token, "sendMessage", {**_base(chat_id), "text": part})


def send_report(token: str, chat_id: str, html_text: str, chart: Path) -> None:
    """One post: the chart with the report as its caption. Falls back to
    photo + separate message when the text is longer than a caption allows."""
    validate(token, chat_id)
    with open(chart, "rb") as f:
        if visible_length(html_text) <= CAPTION_LIMIT:
            data = {"chat_id": chat_id, "parse_mode": "HTML", "caption": html_text}
            _post(token, "sendPhoto", data, files={"photo": f})
            return
        _post(token, "sendPhoto", {"chat_id": chat_id}, files={"photo": f})
    send_text(token, chat_id, html_text)
