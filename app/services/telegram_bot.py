"""Handles incoming Telegram messages (webhook OR the local long-polling script share this code).

Linking: the student sends `/start CODE` (code shown on their Profile page). After that, plain messages go through the
same chatbot as the website, with the same confirmation rule for money-changing actions ('yes' / 'no').
"""
import re

from app import db as dbm
from app.integrations import notify as telegram
from app.services.chat import ChatService

_chat = None


def _svc():
    global _chat
    if _chat is None:
        _chat = ChatService()
    return _chat


def handle_update(c, update, send=None):
    """Returns the reply text (also sent via `send`, default Telegram). Never raises on malformed updates."""
    send = send or telegram.send_telegram
    msg = (update or {}).get("message") or {}
    text = (msg.get("text") or "").strip()
    chat_id = str((msg.get("chat") or {}).get("id") or "")
    if not text or not chat_id:
        return None
    m = re.match(r"^/start(?:\s+([A-Za-z0-9]{4,12}))?$", text)
    if m:
        code = (m.group(1) or "").upper()
        row = c.execute("SELECT user_id FROM user_profiles WHERE telegram_link_code=?", (code,)).fetchone() if code else None
        if not row:
            reply = "Welcome to StudentBudget! To link your account, open Profile on the website, copy your link code and send: /start YOURCODE"
        else:
            c.execute("UPDATE user_profiles SET telegram_chat_id=? WHERE user_id=?", (chat_id, row["user_id"]))
            dbm.audit(c, row["user_id"], "telegram_link", "user", row["user_id"])
            reply = "Linked. You will now get budget alerts here, and you can chat with me like on the website (e.g. 'spent RM8 on lunch')."
    else:
        row = c.execute("SELECT u.* FROM users u JOIN user_profiles p ON p.user_id=u.id WHERE p.telegram_chat_id=? AND u.is_active=1 AND u.role='student'", (chat_id,)).fetchone()
        if not row:
            reply = "This chat is not linked yet. Send /start YOURCODE (code is on your Profile page)."
        else:
            res = _svc().handle(c, row, text, channel="telegram")
            reply = res["reply"]
            if res.get("confirmation"):
                reply += "\n\nReply *yes* to save or *no* to cancel."
    c.commit()
    send(chat_id, reply)
    return reply
