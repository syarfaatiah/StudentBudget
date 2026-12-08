from tests.conftest import TODAY


def test_register_login_logout_and_password_hashed(client, app):
    client.register("alice")
    from app import db
    c = db.connect()
    h = c.execute("SELECT password_hash FROM users WHERE username='alice'").fetchone()[0]
    assert h.startswith("pbkdf2:sha256") and "Passw0rdX" not in h
    assert client.get("/api/me").get_json()["username"] == "alice"
    client.logout()
    assert client.get("/api/me").status_code == 401
    assert client.login("alice", "wrong").status_code == 401
    assert client.login("alice").status_code == 200


def test_weak_password_and_duplicate_rejected(client):
    r = client.post("/api/auth/register", {"username": "bob", "email": "bob@x.my", "password": "12345678"})
    assert r.status_code == 400
    client.register("bob2")
    r = client.post("/api/auth/register", {"username": "bob2", "email": "other@x.my", "password": "Passw0rdX"})
    assert r.status_code == 400


def test_csrf_required(client):
    client.register("carl")
    r = client.c.post("/api/transactions", json={"amount": 5, "category": "food"})  # no token
    assert r.status_code == 403


def test_login_throttling(client):
    client.register("dina")
    client.logout()
    codes = [client.login("dina", "bad").status_code for _ in range(7)]
    assert 429 in codes


def test_expense_crud_filters_and_validation(client):
    client.register("eli")
    assert client.post("/api/transactions", {"amount": -5, "category": "food"}).status_code == 400
    assert client.post("/api/transactions", {"amount": 5, "category": "bogus"}).status_code == 400
    assert client.post("/api/transactions", {"amount": 5, "category": "food", "date": "2999-01-01"}).status_code == 400
    r = client.post("/api/transactions", {"amount": 8.5, "category": "food", "description": "lunch", "date": TODAY})
    tid = r.get_json()["transaction"]["id"]
    client.post("/api/transactions", {"amount": 20, "category": "transport", "date": "2026-12-01"})
    assert client.get("/api/transactions?category=food").get_json()["count"] == 1
    assert client.get("/api/transactions?min=10").get_json()["count"] == 1
    assert client.get("/api/transactions?from=2026-12-05").get_json()["count"] == 1
    assert client.put(f"/api/transactions/{tid}", {"amount": 9}).get_json()["transaction"]["amount"] == 9
    assert client.delete(f"/api/transactions/{tid}").status_code == 200
    assert client.get("/api/transactions").get_json()["count"] == 1
    from app import db
    acts = [r[0] for r in db.connect().execute("SELECT action FROM audit_logs WHERE entity='transaction' ORDER BY id")]
    assert acts.count("create") == 2 and "update" in acts and "delete" in acts


def test_user_cannot_touch_other_users_data(make_client):
    a, b = make_client("ann"), make_client("ben")
    tid = a.post("/api/transactions", {"amount": 5, "category": "food"}).get_json()["transaction"]["id"]
    assert b.put(f"/api/transactions/{tid}", {"amount": 1}).status_code == 404
    assert b.delete(f"/api/transactions/{tid}").status_code == 404
    assert b.get("/api/transactions").get_json()["count"] == 0


def test_student_cannot_open_admin_api_or_page(client):
    client.register("fay")
    assert client.get("/api/admin/welfare").status_code == 403
    assert client.get("/admin").status_code == 403


def test_pages_require_login(client):
    for p in ("/dashboard", "/chat", "/groups"):
        r = client.get(p)
        assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_profile_validation_and_burn_rate_example(client):
    client.register("gus")
    r = client.put("/api/profile", {"period_start_day": 40})
    assert r.status_code == 400
    r = client.put("/api/profile", {"opening_balance": 420.50, "next_allowance_date": "2026-12-22", "monthly_allowance": 500})
    assert r.status_code == 200, r.get_json()
    b = client.get("/api/burn-rate").get_json()
    assert b["balance"] == 420.5 and b["days_remaining"] == 15 and b["safe_daily_limit"] == 28.03


def test_budget_alerts_80_and_100_once(client):
    client.register("hana")
    client.put("/api/budget", {"categories": {"food": 100}})
    r = client.post("/api/transactions", {"amount": 79, "category": "food", "date": TODAY}).get_json()
    assert r["alerts"] == []
    r = client.post("/api/transactions", {"amount": 5, "category": "food", "date": TODAY}).get_json()
    assert [a["level"] for a in r["alerts"]] == [80]
    r = client.post("/api/transactions", {"amount": 1, "category": "food", "date": TODAY}).get_json()
    assert [a["level"] for a in r["alerts"]] == [80]  # response shows the current state ...
    r = client.post("/api/transactions", {"amount": 20, "category": "food", "date": TODAY}).get_json()
    assert [a["level"] for a in r["alerts"]] == [100]
    n = client.get("/api/notifications").get_json()["items"]
    assert sum(1 for x in n if x["type"].startswith("budget")) == 2  # ... but only ONE stored notification per threshold


def test_csv_export_neutralises_formulas(client):
    client.register("ivy")
    client.post("/api/transactions", {"amount": 5, "category": "food", "description": "=HYPERLINK(1)"})
    csv_text = client.get("/api/export.csv").get_data(as_text=True)
    assert "'=HYPERLINK" in csv_text


def test_dashboard_and_analytics_empty_state(client):
    client.register("joel")
    d = client.get("/api/dashboard").get_json()
    assert d["has_data"] is False and d["forecast"]["enough_data"] is False
    a = client.get("/api/analytics").get_json()
    assert a["insights"]["enough_data"] is False and a["unusual"]["enough_data"] is False
