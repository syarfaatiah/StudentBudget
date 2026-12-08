"""Notifications are rows in the DB first (shown in the app), then delivered to Telegram when linked.

Every call comes from a real backend event (a budget threshold crossed, the scheduler tick, a group invite ...).
`dedupe_key` makes alerts idempotent: the same event never produces two notifications.
"""
import threading

from flask import g, has_request_context

from app import config
from app import db as dbm
from app.integrations import notify as telegram


def notify(c, uid, type_, title, body, dedupe_key=None):
    """Insert a notification. Returns its id, or None if an identical event was already recorded."""
    if dedupe_key and c.execute("SELECT 1 FROM notifications WHERE user_id=? AND dedupe_key=?", (uid, dedupe_key)).fetchone():
        return None
    cur = c.execute(
        "INSERT INTO notifications(user_id,type,title,body,dedupe_key,created_at) VALUES(?,?,?,?,?,?)",
        (uid, type_, title, body, dedupe_key, dbm.now_iso()),
    )
    if has_request_context():
        g.notify_dirty = True
    return cur.lastrowid


def list_for(c, uid, limit=50, unread_only=False):
    q = "SELECT * FROM notifications WHERE user_id=?" + (" AND read_at IS NULL" if unread_only else "") + " ORDER BY id DESC LIMIT ?"
    return [dict(r) for r in c.execute(q, (uid, limit)).fetchall()]


def unread_count(c, uid):
    return c.execute("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND read_at IS NULL", (uid,)).fetchone()["n"]


def mark_read(c, uid, ids=None):
    if ids:
        ph = ",".join("?" * len(ids))
        c.execute(f"UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL AND id IN ({ph})", (dbm.now_iso(), uid, *ids))
    else:
        c.execute("UPDATE notifications SET read_at=? WHERE user_id=? AND read_at IS NULL", (dbm.now_iso(), uid))


def deliver_pending(c, send=None):
    """Push undelivered notifications to Telegram. Returns number sent.

    pending -> sent | skipped (no token / not linked / user opted out) | failed (API error, retried next run)
    """
    send = send or telegram.send_telegram
    rows = c.execute(
        "SELECT n.id, n.title, n.body, p.telegram_chat_id chat, p.notify_telegram opt FROM notifications n "
        "JOIN user_profiles p ON p.user_id=n.user_id WHERE n.telegram_status IN ('pending','failed') "
        "AND n.created_at >= datetime('now','-2 day','localtime') ORDER BY n.id LIMIT 200"
    ).fetchall()
    sent = 0
    for r in rows:
        if not config.TELEGRAM_BOT_TOKEN or not r["chat"] or not r["opt"]:
            c.execute("UPDATE notifications SET telegram_status='skipped' WHERE id=?", (r["id"],))
            continue
        ok, _ = send(r["chat"], f"*{r['title']}*\n{r['body']}")
        c.execute("UPDATE notifications SET telegram_status=? WHERE id=?", ("sent" if ok else "failed", r["id"]))
        sent += int(ok)
    return sent


def deliver_async():
    """Run delivery in a background thread with its own DB connection (never blocks the web request)."""
    def _run():
        conn = dbm.connect()
        try:
            deliver_pending(conn)
            conn.commit()
        except Exception:
            pass
        finally:
            conn.close()
    threading.Thread(target=_run, daemon=True).start()
