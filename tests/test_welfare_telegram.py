import json

from tests.conftest import TODAY


def make_admin(app):
    from app import db
    from app.security import create_user
    c = db.connect()
    create_user(c, "admin1", "admin1@uni.my", "Admin1234!", "admin", "Admin")
    c.commit()
    c.close()


def populate(make_client, n):
    cls = []
    for i in range(n):
        cl = make_client(f"wstud{i}")
        cl.put("/api/profile", {"monthly_allowance": 400, "opening_balance": 100, "welfare_opt_in": True})
        for d in ("2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"):
            cl.post("/api/transactions", {"amount": 12 + i, "category": "food", "date": d, "description": f"secret-meal-{i}"})
        cls.append(cl)
    return cls


def admin_client(app):
    from tests.conftest import Client
    make_admin(app)
    ad = Client(app)
    assert ad.login("admin1", "Admin1234!").status_code == 200
    return ad


def test_welfare_suppressed_below_k(app, make_client):
    populate(make_client, 3)
    ad = admin_client(app)
    d = ad.get("/api/admin/welfare").get_json()
    assert d["overview"]["suppressed"] is True and d["trend"] == []


def test_welfare_shows_aggregates_without_identities(app, make_client):
    populate(make_client, 6)
    ad = admin_client(app)
    raw = ad.get("/api/admin/welfare").get_data(as_text=True)
    d = json.loads(raw)
    assert d["overview"]["suppressed"] is False and d["overview"]["opted_in"] == 6
    for leak in ("wstud", "secret-meal", "@x.my", "user_id", "username"):
        assert leak not in raw
    assert d["overview"]["category_share_30d"][0]["category"] == "food"


def test_opted_out_students_are_excluded(app, make_client):
    cls = populate(make_client, 6)
    cls[0].put("/api/profile", {"welfare_opt_in": False})
    ad = admin_client(app)
    assert ad.get("/api/admin/welfare").get_json()["overview"]["opted_in"] == 5
    cls[1].put("/api/profile", {"welfare_opt_in": False})
    assert ad.get("/api/admin/welfare").get_json()["overview"]["suppressed"] is True


def test_exam_period_comparison_and_validation(app, make_client):
    populate(make_client, 6)
    ad = admin_client(app)
    assert ad.post("/api/admin/exam-periods", {"label": "bad", "start_date": "2026-12-05", "end_date": "2026-12-01"}).status_code == 400
    assert ad.post("/api/admin/exam-periods", {"label": "Finals", "start_date": "2026-12-03", "end_date": "2026-12-06"}).status_code == 201
    ex = ad.get("/api/admin/welfare").get_json()["exam"][0]
    assert ex["status"] in ("past", "ongoing") and ex["during"] is not None


def test_student_cannot_manage_exam_periods(client):
    client.register("notadmin")
    assert client.post("/api/admin/exam-periods", {"label": "x", "start_date": "2026-12-01", "end_date": "2026-12-02"}).status_code == 403


def test_admin_cannot_use_student_endpoints(app):
    ad = admin_client(app)
    assert ad.get("/api/transactions").status_code == 403
    assert ad.get("/dashboard").status_code == 302


def test_telegram_link_and_chat(app, make_client):
    cl = make_client("tguser")
    code = cl.get("/api/profile").get_json()["telegram_link_code"]
    from app import db
    from app.services import telegram_bot
    sent = []
    c = db.connect()
    send = lambda chat, text: sent.append((chat, text)) or (True, {})
    telegram_bot.handle_update(c, {"message": {"chat": {"id": 555}, "text": f"/start {code}"}}, send)
    assert "Linked" in sent[-1][1]
    telegram_bot.handle_update(c, {"message": {"chat": {"id": 555}, "text": "spent RM8 on lunch"}}, send)
    assert "yes" in sent[-1][1].lower()
    telegram_bot.handle_update(c, {"message": {"chat": {"id": 555}, "text": "yes"}}, send)
    assert c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 1
    telegram_bot.handle_update(c, {"message": {"chat": {"id": 999}, "text": "spent 5 lunch"}}, send)
    assert "not linked" in sent[-1][1]
    assert c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 1


def test_notification_delivery_states_and_dedupe(app, make_client, monkeypatch):
    from app import config, db
    from app.services import notifications
    cl = make_client("notiuser")
    c = db.connect()
    uid = c.execute("SELECT id FROM users WHERE username='notiuser'").fetchone()[0]
    assert notifications.notify(c, uid, "t", "T", "B", "k1") and notifications.notify(c, uid, "t", "T", "B", "k1") is None
    notifications.deliver_pending(c)  # no token -> skipped, never 'sent'
    assert c.execute("SELECT telegram_status FROM notifications").fetchone()[0] == "skipped"
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
    c.execute("UPDATE user_profiles SET telegram_chat_id='42' WHERE user_id=?", (uid,))
    notifications.notify(c, uid, "t", "T2", "B2", "k2")
    got = []
    notifications.deliver_pending(c, send=lambda chat, text: got.append(chat) or (True, {}))
    assert got == ["42"] and c.execute("SELECT telegram_status FROM notifications WHERE dedupe_key='k2'").fetchone()[0] == "sent"
    notifications.notify(c, uid, "t", "T3", "B3", "k3")
    notifications.deliver_pending(c, send=lambda chat, text: (False, "boom"))
    assert c.execute("SELECT telegram_status FROM notifications WHERE dedupe_key='k3'").fetchone()[0] == "failed"


def test_webhook_requires_secret(app, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(config, "TELEGRAM_WEBHOOK_SECRET", "s3cret")
    c = app.test_client()
    assert c.post("/telegram/webhook", json={}).status_code == 403
    assert c.post("/telegram/webhook", json={}, headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"}).status_code == 200


def test_jobs_are_idempotent(app, make_client):
    from datetime import datetime
    from app import db
    from app.services import jobs
    cl = make_client("jobuser")
    cl.put("/api/profile", {"opening_balance": 200, "next_allowance_date": "2026-12-20", "monthly_allowance": 300})
    cl.post("/api/transactions", {"amount": 10, "category": "food", "date": TODAY})
    c = db.connect()
    now = datetime(2026, 12, 7, 21, 0)
    assert jobs.daily_summary(c, now) == 1 and jobs.daily_summary(c, now) == 0
    assert jobs.daily_summary(c, datetime(2026, 12, 7, 9, 0)) == 0  # before the chosen hour for a different day key is irrelevant here
