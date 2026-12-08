"""Telegram Bot API client (outbound messages + long-polling for local testing).

Everything returns (ok, detail) instead of raising, so a Telegram outage never breaks a web request.
"""
import requests

from app import config

API = "https://api.telegram.org/bot{token}/{method}"


def _call(method, payload=None, timeout=15):
    if not config.TELEGRAM_BOT_TOKEN:
        return False, "TELEGRAM_BOT_TOKEN is not set"
    try:
        r = requests.post(API.format(token=config.TELEGRAM_BOT_TOKEN, method=method), json=payload or {}, timeout=timeout)
        return r.ok, (r.json() if r.ok else r.text[:200])
    except requests.RequestException as e:
        return False, str(e)


def send_telegram(chat_id, text):
    if not chat_id:
        return False, "no chat id"
    ok, d = _call("sendMessage", {"chat_id": chat_id, "text": text[:3900], "parse_mode": "Markdown", "disable_web_page_preview": True})
    if not ok and isinstance(d, str) and "parse entities" in d:  # message contained stray Markdown characters
        ok, d = _call("sendMessage", {"chat_id": chat_id, "text": text[:3900]})
    return ok, d


def get_updates(offset=None, timeout=25):
    """Long-poll for new messages (used by scripts/telegram_poll.py when no public webhook URL is available)."""
    payload = {"timeout": timeout, "allowed_updates": ["message"]}
    if offset is not None:
        payload["offset"] = offset
    return _call("getUpdates", payload, timeout=timeout + 10)


def set_webhook(url, secret=""):
    return _call("setWebhook", {"url": url, "secret_token": secret} if secret else {"url": url})


def delete_webhook():
    return _call("deleteWebhook")
