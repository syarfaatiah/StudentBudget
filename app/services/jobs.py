"""Scheduled jobs (idempotent: every notification carries a dedupe key, so running a job twice never double-sends).

Run by the in-process scheduler (ENABLE_SCHEDULER=1) or by `python scripts/run_scheduler.py` / Windows Task Scheduler.
"""
import threading
import time
from datetime import date, datetime, timedelta

from app import config
from app import db as dbm
from app.services import alerts, analytics, ledger, notifications, periods


def _students(c):
    return c.execute("SELECT p.* FROM user_profiles p JOIN users u ON u.id=p.user_id WHERE u.role='student' AND u.is_active=1").fetchall()


def daily_summary(c, now=None, force=False):
    """Once per day at the student's chosen hour (or later the same day): spent today, balance, safe limit."""
    now = now or datetime.now()
    n = 0
    for p in _students(c):
        if not p["notify_daily_summary"] or (now.hour < p["daily_summary_hour"] and not force):
            continue
        today = now.date()
        uid = p["user_id"]
        spent = ledger.totals(c, uid, today, today)[1]
        br = periods.burn_rate(c, uid, today)
        if br["status"] == "no_data":
            continue
        body = (f"Today you spent RM{spent:,.2f}. Balance RM{br['balance']:,.2f}; {br['days_remaining']} day(s) to your next allowance, "
                f"so about RM{br['safe_daily_limit']:,.2f}/day is safe.")
        if notifications.notify(c, uid, "daily_summary", f"Daily summary - {today.strftime('%d %b')}", body, f"daily:{today.isoformat()}"):
            n += 1
    return n


_LOG_MSG = {
    "en": ("Log today's money in / out", "You have not logged anything today. Add what you spent or received, even RM0 days count: open Chat and type e.g. 'I spent RM8 on lunch'."),
    "bm": ("Jangan lupa catat duit masuk / keluar", "Hari ini kamu belum catat apa-apa. Catat belanja atau duit masuk: buka Chat dan taip contohnya 'saya belanja RM8 makan tengah hari'."),
    "rojak": ("Dah log duit masuk / keluar hari ni?", "Hari ni you belum log apa-apa lagi. Add yang you spend atau dapat: buka Chat, type macam 'aku belanja rm8 lunch'."),
}


def log_reminders(c, now=None, force=False):
    """Once a day, from the student's chosen hour: nudge only if NOTHING was logged today (no own expense and no income)."""
    from app.nlu import advice_text
    now = now or datetime.now()
    today = now.date().isoformat()
    n = 0
    for p in _students(c):
        if not p["notify_log_reminder"] or (now.hour < p["log_reminder_hour"] and not force):
            continue
        uid = p["user_id"]
        done = c.execute("SELECT (SELECT COUNT(*) FROM transactions WHERE user_id=? AND date=? AND source<>'group')"
                         " + (SELECT COUNT(*) FROM income WHERE user_id=? AND date=?) n", (uid, today, uid, today)).fetchone()["n"]
        if done:
            continue
        title, body = _LOG_MSG[advice_text.recent_style(c, uid)]
        if notifications.notify(c, uid, "log_reminder", title, body, f"logrem:{today}"):
            n += 1
    return n


def low_balance_sweep(c, today=None):
    today = today or date.today()
    return sum(1 for p in _students(c) if alerts.check_low_balance(c, p["user_id"], today))


def saving_reminders(c, today=None):
    """Weekly (Monday-keyed) nudge, only when the student has real, repeated habits to point at."""
    today = today or date.today()
    wk = analytics.week_start(today).isoformat()
    n = 0
    for p in _students(c):
        uid = p["user_id"]
        sug = analytics.saving_suggestions(c, uid, today)
        if not sug:
            continue
        s = sug[0]
        if notifications.notify(c, uid, "saving_reminder", "Saving idea for this week", s["text"], f"save:{wk}"):
            n += 1
    return n


def advice_nudges(c, today=None):
    """Weekly chatbot-style money advice (monthly review) in the voice the student types in: English, BM or rojak."""
    from app.nlu import advice_text
    from app.services import insights
    today = today or date.today()
    wk = analytics.week_start(today).isoformat()
    n = 0
    for p in _students(c):
        uid = p["user_id"]
        cnt = c.execute("SELECT COUNT(*) n FROM transactions WHERE user_id=? AND date>=?", (uid, (today - timedelta(days=30)).isoformat())).fetchone()["n"]
        if cnt < analytics.MIN_TX_FOR_INSIGHTS:
            continue
        style = advice_text.recent_style(c, uid)
        body = advice_text.short(insights.build(c, uid, today, "monthly", "mid"), style, __import__("app.ml.bandit", fromlist=["x"]).ranker(c, uid))
        if notifications.notify(c, uid, "advice", advice_text.TITLE[style], body, f"advice:{wk}"):
            n += 1
    return n


def due_reminders(c, today=None):
    today = today or date.today()
    n = 0
    for r in c.execute("SELECT * FROM reminders WHERE due_date BETWEEN ? AND ?", (today.isoformat(), (today + timedelta(days=1)).isoformat())).fetchall():
        amt = f" (RM{r['amount']:.2f})" if r["amount"] else ""
        if notifications.notify(c, r["user_id"], "reminder", f"Reminder: {r['title']}", f"Due {r['due_date']}{amt}.", f"rem:{r['id']}:{today.isoformat()}"):
            n += 1
    return n


def run_all(now=None, force_summary=False):
    now = now or datetime.now()
    c = dbm.connect()
    try:
        res = {"daily_summary": daily_summary(c, now, force_summary), "log_reminder": log_reminders(c, now, force_summary), "low_balance": low_balance_sweep(c, now.date()),
               "saving": saving_reminders(c, now.date()), "advice": advice_nudges(c, now.date()), "reminders": due_reminders(c, now.date())}
        c.commit()
        notifications.deliver_pending(c)
        c.commit()
        return res
    finally:
        c.close()


_started = False


def start_background(interval=900):
    global _started
    if _started or not config.ENABLE_SCHEDULER:
        return
    _started = True

    def loop():
        while True:
            try:
                run_all()
            except Exception as e:  # keep the thread alive
                print("[scheduler]", e)
            time.sleep(interval)
    threading.Thread(target=loop, daemon=True, name="sb-scheduler").start()
