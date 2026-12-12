from datetime import datetime
from app import db as dbm
from app.services import jobs


def _n(app, uid):
    c = dbm.connect()
    try:
        return c.execute("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND type='log_reminder'", (uid,)).fetchone()["n"]
    finally:
        c.close()


def test_log_reminder_flow(make_client, app):
    a = make_client("lrem1")
    uid = a.get("/api/me").get_json()["id"] if "id" in (a.get("/api/me").get_json() or {}) else 1
    c = dbm.connect(); uid = c.execute("SELECT id FROM users WHERE username='lrem1'").fetchone()["id"]; c.close()
    day = datetime(2026, 12, 7, 21, 0)
    early = day.replace(hour=8)
    c = dbm.connect(); assert jobs.log_reminders(c, early) == 0; c.commit(); c.close()      # before the hour
    c = dbm.connect(); assert jobs.log_reminders(c, day) >= 1; c.commit(); c.close()         # nothing logged -> reminder
    c = dbm.connect(); assert jobs.log_reminders(c, day) == 0; c.commit(); c.close()         # once per day
    assert _n(app, uid) == 1


def test_no_reminder_when_logged_or_off(make_client, app):
    a, b = make_client("lrem2"), make_client("lrem3")
    r = a.post("/api/transactions", {"amount": 5, "category": "food", "description": "tea"})
    assert r.status_code in (200, 201)
    assert b.put("/api/profile", {"notify_log_reminder": False, "log_reminder_hour": 18}).status_code == 200
    assert b.put("/api/profile", {"log_reminder_hour": 30}).status_code == 400
    day = datetime(2026, 12, 7, 21, 0)
    c = dbm.connect(); jobs.log_reminders(c, day); c.commit()
    ids = {u: c.execute("SELECT id FROM users WHERE username=?", (u,)).fetchone()["id"] for u in ("lrem2", "lrem3")}
    c.close()
    assert _n(app, ids["lrem2"]) == 0 and _n(app, ids["lrem3"]) == 0
