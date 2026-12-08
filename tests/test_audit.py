"""Final audit suite: calculations with hand-computed expectations, CRUD, validation, authorisation, security, DB integrity.
Test IDs (C=calculation, V=validation, A=authorisation, S=security, D=database, G=goals/savings, X=chat) are used in reports/audit_report.md."""
import math

import pytest

from tests.conftest import TODAY


def profile(cl, **kw):
    base = {"opening_balance": 0, "monthly_allowance": 0}
    base.update(kw)
    assert cl.put("/api/profile", base).status_code == 200


def tx(cl, amount, cat="food", date=TODAY, desc=None, **kw):
    return cl.post("/api/transactions", {"amount": amount, "category": cat, "date": date, "description": desc or f"t{amount}{cat}{date}", **kw})


def inc(cl, amount, src="allowance", date=TODAY, note=None):
    return cl.post("/api/income", {"amount": amount, "source": src, "date": date, "note": note or f"i{amount}{src}{date}"})


def dash(cl):
    return cl.get("/api/dashboard").get_json()


# ------------------------------------------------------------------ calculations
def test_C01_decimal_sums_have_no_float_noise(make_client):
    c = make_client("c01")
    for a in (0.1, 0.2, 0.3):
        assert tx(c, a).status_code == 201
    assert c.get("/api/transactions").get_json()["total"] == 0.6
    assert dash(c)["spent"] == 0.6


def test_C02_balance_is_opening_plus_income_minus_expenses(make_client):
    c = make_client("c02")
    profile(c, opening_balance=500, next_allowance_date="2026-12-22")
    inc(c, 300)
    tx(c, 120.55)
    b = c.get("/api/burn-rate").get_json()
    assert b["balance"] == 679.45
    assert b["safe_daily_limit"] == round(679.45 / 15, 2)


def test_C03_edit_and_delete_update_totals(make_client):
    c = make_client("c03")
    profile(c, opening_balance=100)
    t1 = tx(c, 10).get_json()["transaction"]["id"]
    t2 = tx(c, 20, desc="second").get_json()["transaction"]["id"]
    assert dash(c)["spent"] == 30
    assert c.put(f"/api/transactions/{t1}", {"amount": 15.5}).status_code == 200
    assert dash(c)["spent"] == 35.5 and c.get("/api/burn-rate").get_json()["balance"] == 64.5
    assert c.delete(f"/api/transactions/{t2}").status_code == 200
    assert dash(c)["spent"] == 15.5 and c.get("/api/burn-rate").get_json()["balance"] == 84.5
    assert c.get("/api/transactions").get_json()["count"] == 1


def test_C04_income_counted_once_and_delete_removes_it(make_client):
    c = make_client("c04")
    i = inc(c, 250).get_json()["income"]["id"]
    assert dash(c)["income"] == 250
    assert c.get("/api/burn-rate").get_json()["balance"] == 250
    c.delete(f"/api/income/{i}")
    assert dash(c)["income"] == 0 and c.get("/api/burn-rate").get_json()["balance"] == 0


def test_C05_spec_example_burn_rate(make_client):
    c = make_client("c05")
    profile(c, opening_balance=420.50, next_allowance_date="2026-12-22")
    assert c.get("/api/burn-rate").get_json()["safe_daily_limit"] == 28.03


def test_C06_zero_and_negative_balance_never_divide_or_go_negative(make_client):
    c = make_client("c06")
    b = c.get("/api/burn-rate").get_json()
    assert b["balance"] == 0 and b["safe_daily_limit"] == 0
    profile(c, opening_balance=10)
    tx(c, 50)
    b = c.get("/api/burn-rate").get_json()
    assert b["balance"] == -40 and b["safe_daily_limit"] == 0 and b["status"] == "out_of_budget"


def test_C07_budget_remaining_and_warning_states(make_client):
    c = make_client("c07")
    assert c.put("/api/budget", {"total_limit": 500, "categories": {"food": 100}}).status_code == 200
    tx(c, 85)
    b = c.get("/api/budget").get_json()
    f = b["categories"][0]
    assert f["pct"] == 85 and f["state"] == "warning" and f["remaining"] == 15
    assert b["remaining"] == 415 and b["utilisation_pct"] == 17
    tx(c, 20, desc="more")
    f = c.get("/api/budget").get_json()["categories"][0]
    assert f["state"] == "over" and f["remaining"] == -5


def test_C08_budget_uses_current_period_only(make_client):
    c = make_client("c08")
    c.put("/api/budget", {"total_limit": 300, "categories": {}})
    tx(c, 40, date="2026-11-20")          # previous month
    tx(c, 25, date="2026-12-02")
    b = c.get("/api/budget").get_json()
    assert b["spent"] == 25 and b["period_start"] == "2026-12-01"


def test_C09_decimal_rounding_half_up(make_client):
    c = make_client("c09")
    assert tx(c, 10.005).get_json()["transaction"]["amount"] == 10.01
    assert tx(c, 2.675, desc="b").get_json()["transaction"]["amount"] == 2.68
    assert tx(c, "12.50", desc="c").get_json()["transaction"]["amount"] == 12.5


def test_C10_daily_average_is_total_over_days(make_client):
    c = make_client("c10")
    profile(c, opening_balance=1000, next_allowance_date="2026-12-22")
    tx(c, 30, date="2026-12-05"); tx(c, 30, date="2026-12-06", desc="x"); tx(c, 60, date="2026-12-07", desc="y")
    b = c.get("/api/burn-rate").get_json()
    assert b["avg_window_days"] == 3 and b["avg_daily_spending"] == 40


def test_C11_category_breakdown_matches_total(make_client):
    c = make_client("c11")
    tx(c, 10.10, "food"); tx(c, 5.05, "transport", desc="a"); tx(c, 4.85, "food", desc="b")
    d = dash(c)
    assert d["by_category"] == {"food": 14.95, "transport": 5.05} and d["spent"] == sum(d["by_category"].values()) == 20


def test_C12_month_without_transactions_is_empty_not_error(make_client):
    c = make_client("c12")
    d = dash(c)
    assert d["spent"] == 0 and d["income"] == 0 and d["has_data"] is False and d["recent"] == []
    r = c.get("/api/transactions?from=2020-01-01&to=2020-01-31").get_json()
    assert r["count"] == 0 and r["total"] == 0 and r["items"] == []


def test_C13_filters_match_database(make_client):
    c = make_client("c13")
    tx(c, 10, "food", "2026-12-01"); tx(c, 20, "transport", "2026-12-02", desc="a"); tx(c, 30, "food", "2026-11-30", desc="b")
    r = c.get("/api/transactions?category=food&from=2026-12-01&to=2026-12-31").get_json()
    assert r["count"] == 1 and r["total"] == 10
    r = c.get("/api/transactions?min=15&max=25").get_json()
    assert r["count"] == 1 and r["total"] == 20


def test_C14_csv_export_matches_ledger(make_client):
    c = make_client("c14")
    tx(c, 12.5); inc(c, 100)
    rows = c.get("/api/export.csv").get_data(as_text=True).strip().splitlines()
    assert len(rows) == 3 and any(",expense,food,12.5," in r for r in rows) and any(",income,allowance,100.0," in r for r in rows)


# ------------------------------------------------------------------ goals / savings
def test_G01_goal_progress_and_remaining(make_client):
    c = make_client("g01")
    gid = c.post("/api/goals", {"name": "Laptop", "target": 1200, "months": 12}).get_json()["id"]
    r = c.post(f"/api/goals/{gid}/contribute", {"amount": 300})
    assert r.status_code == 200
    g = [x for x in c.get("/api/goals").get_json()["items"] if x["id"] == gid][0]
    assert g["saved"] == 300 and g["remaining"] == 900 and g["pct"] == 25 and g["monthly_needed"] == 100


def test_G02_goal_contribution_validation_and_no_overdraw(make_client):
    c = make_client("g02")
    gid = c.post("/api/goals", {"name": "Trip", "target": 500, "months": 5}).get_json()["id"]
    assert c.post(f"/api/goals/{gid}/contribute", {"amount": -5}).status_code == 400
    assert c.post(f"/api/goals/{gid}/contribute", {"amount": 0}).status_code == 400
    assert c.post(f"/api/goals/{gid}/contribute", {"amount": 600}).status_code == 200   # over target is allowed; capped at 100%
    g = c.get("/api/goals").get_json()["items"][0]
    assert g["pct"] == 100 and g["remaining"] == 0
    assert c.post(f"/api/goals/{gid}/contribute", {"amount": -1000}).status_code == 400
    c.put(f"/api/goals/{gid}", {"saved": 50})
    assert c.get("/api/goals").get_json()["items"][0]["saved"] == 50


def test_G03_goal_savings_do_not_change_ledger(make_client):
    c = make_client("g03")
    profile(c, opening_balance=100)
    gid = c.post("/api/goals", {"name": "X", "target": 100, "months": 2}).get_json()["id"]
    c.post(f"/api/goals/{gid}/contribute", {"amount": 40})
    assert c.get("/api/burn-rate").get_json()["balance"] == 100 and dash(c)["spent"] == 0


# ------------------------------------------------------------------ income edit
def test_C15_income_can_be_edited_and_totals_follow(make_client):
    c = make_client("c15")
    i = inc(c, 100).get_json()["income"]["id"]
    r = c.put(f"/api/income/{i}", {"amount": 150.25, "source": "ptptn"})
    assert r.status_code == 200 and r.get_json()["income"]["source"] == "ptptn"
    assert dash(c)["income"] == 150.25
    assert c.put(f"/api/income/{i}", {"amount": -1}).status_code == 400
    assert c.put("/api/income/99999", {"amount": 5}).status_code == 404


# ------------------------------------------------------------------ validation
BAD = [-5, 0, "abc", "", None, float("nan"), float("inf"), 1e12, True, [1], {"a": 1}]


@pytest.mark.parametrize("amt", BAD)
def test_V01_expense_rejects_invalid_amounts(make_client, amt):
    c = make_client("v01")
    assert tx(c, amt).status_code == 400
    assert c.get("/api/transactions").get_json()["count"] == 0


@pytest.mark.parametrize("amt", BAD)
def test_V02_income_rejects_invalid_amounts(make_client, amt):
    c = make_client("v02")
    assert inc(c, amt).status_code == 400


def test_V03_dates_and_categories(make_client):
    c = make_client("v03")
    assert tx(c, 5, date="2027-01-01").status_code == 400            # future
    assert tx(c, 5, date="2010-01-01").status_code == 400            # too old
    assert tx(c, 5, date="31/12/2026").status_code == 400
    assert tx(c, 5, date="2026-02-30").status_code == 400
    assert tx(c, 5, cat="weapons").status_code == 400
    assert tx(c, 5, cat="").status_code == 400
    assert c.post("/api/transactions", {}).status_code == 400
    assert c.post("/api/transactions", None).status_code == 400


def test_V04_profile_rejects_nan_inf_and_ranges(make_client):
    c = make_client("v04")
    for k in ("monthly_allowance", "opening_balance", "low_balance_threshold"):
        for bad in (float("nan"), float("inf"), "x"):
            assert c.put("/api/profile", {k: bad}).status_code == 400, (k, bad)
    assert c.put("/api/profile", {"period_start_day": 31}).status_code == 400
    assert c.put("/api/profile", {"monthly_allowance": -1}).status_code == 400
    p = c.get("/api/profile").get_json()
    assert all(isinstance(p[k], (int, float)) and math.isfinite(p[k]) for k in ("monthly_allowance", "opening_balance", "low_balance_threshold"))


def test_V05_budget_rejects_invalid_limits(make_client):
    c = make_client("v05")
    assert c.put("/api/budget", {"total_limit": -10}).status_code == 400
    assert c.put("/api/budget", {"categories": {"food": "abc"}}).status_code == 400
    assert c.put("/api/budget", {"categories": {"hacking": 10}}).status_code == 400
    assert c.put("/api/budget", {"total_limit": float("nan")}).status_code == 400


def test_V06_duplicate_double_submit_is_blocked_unless_forced(make_client):
    c = make_client("v06")
    assert tx(c, 8, desc="nasi lemak", date=TODAY).status_code == 201
    r = tx(c, 8, desc="nasi lemak", date=TODAY)
    assert r.status_code == 409 and "duplicate" in r.get_json()["error"].lower()
    assert tx(c, 8, desc="nasi lemak", date=TODAY, force=True).status_code == 201
    assert c.get("/api/transactions").get_json()["count"] == 2


def test_V07_list_params_are_validated_not_crashing(make_client):
    c = make_client("v07")
    for qs in ("limit=abc", "offset=-5", "min=abc", "limit=99999999", "from=garbage", "category=%27%20OR%201=1--"):
        assert c.get(f"/api/transactions?{qs}").status_code in (200, 400), qs


def test_V08_password_and_registration_rules(make_client):
    c = make_client()
    ok = {"username": "pwuser", "email": "pw@x.my", "display_name": "P"}
    assert c.post("/api/auth/register", {**ok, "password": "short1"}).status_code == 400
    assert c.post("/api/auth/register", {**ok, "password": "12345678"}).status_code == 400
    assert c.post("/api/auth/register", {**ok, "email": "bad", "password": "Passw0rdX"}).status_code == 400
    assert c.post("/api/auth/register", {**ok, "username": "a b", "password": "Passw0rdX"}).status_code == 400
    assert c.post("/api/auth/register", {**ok, "password": "Passw0rdX"}).status_code == 201
    c.tok = None
    assert c.post("/api/auth/register", {**ok, "password": "Passw0rdX"}).status_code == 400   # duplicate


# ------------------------------------------------------------------ authorisation
def test_A01_user_b_cannot_touch_user_a_records(make_client):
    a, b = make_client("usera"), make_client("userb")
    tid = tx(a, 10).get_json()["transaction"]["id"]
    iid = inc(a, 50).get_json()["income"]["id"]
    gid = a.post("/api/goals", {"name": "G", "target": 100, "months": 2}).get_json()["id"]
    did = a.post("/api/debts", {"person": "Ali", "amount": 20, "direction": "owe"}).get_json()
    assert b.put(f"/api/transactions/{tid}", {"amount": 1}).status_code == 404
    assert b.delete(f"/api/transactions/{tid}").status_code == 404
    assert b.put(f"/api/income/{iid}", {"amount": 1}).status_code == 404
    assert b.delete(f"/api/income/{iid}").status_code == 404
    assert b.delete(f"/api/goals/{gid}").status_code == 404
    assert b.post(f"/api/goals/{gid}/contribute", {"amount": 5}).status_code == 404
    assert b.get("/api/transactions").get_json()["count"] == 0 and b.get("/api/income").get_json()["items"] == []
    assert a.get("/api/transactions").get_json()["items"][0]["amount"] == 10          # untouched
    assert b.get("/api/goals").get_json()["items"] == []
    assert dash(b)["spent"] == 0 and dash(b)["income"] == 0


def test_A02_unauthenticated_requests_are_rejected(make_client):
    c = make_client()
    for url in ("/api/transactions", "/api/income", "/api/budget", "/api/dashboard", "/api/analytics", "/api/profile", "/api/goals",
                "/api/groups", "/api/debts", "/api/reminders", "/api/notifications", "/api/receipts", "/api/export.csv", "/api/chat/history", "/api/burn-rate"):
        assert c.get(url).status_code == 401, url


def test_A03_student_cannot_use_admin_endpoints(make_client):
    c = make_client("a03")
    for url in ("/api/admin/welfare", "/api/admin/chatbot-metrics", "/api/admin/evaluation"):
        assert c.get(url).status_code == 403, url
    assert c.get("/admin").status_code in (302, 403)


def test_A04_csrf_required_for_state_changes(make_client):
    cl = make_client("a04")
    r = cl.c.post("/api/transactions", json={"amount": 5, "category": "food"})          # no token header
    assert r.status_code == 403
    assert cl.c.delete("/api/transactions/1").status_code == 403


def test_A05_group_data_only_for_members(make_client):
    a, b, o = make_client("grpa1"), make_client("grpb1"), make_client("grpo1")
    gid = a.post("/api/groups", {"name": "Secret"}).get_json()["id"]
    a.post(f"/api/groups/{gid}/invite", {"identifier": "grpb1"}); b.post(f"/api/groups/{gid}/respond", {"accept": True})
    assert o.get(f"/api/groups/{gid}").status_code == 403
    assert o.post(f"/api/groups/{gid}/expenses", {"amount": 5, "description": "x"}).status_code == 403
    assert o.post(f"/api/groups/{gid}/invite", {"identifier": "grpa1"}).status_code == 403


def test_A06_pending_settlements_cannot_exceed_debt(make_client):
    a, b = make_client("setta"), make_client("settb")
    gid = a.post("/api/groups", {"name": "Rumah"}).get_json()["id"]
    a.post(f"/api/groups/{gid}/invite", {"identifier": "settb"}); b.post(f"/api/groups/{gid}/respond", {"accept": True})
    a.post(f"/api/groups/{gid}/expenses", {"amount": 100, "description": "Groceries", "date": TODAY})
    ids = {m["name"]: m["user_id"] for m in a.get(f"/api/groups/{gid}").get_json()["members"]}
    body = {"from_user": ids["Settb"], "to_user": ids["Setta"], "amount": 40}
    assert b.post(f"/api/groups/{gid}/settlements", body).status_code in (200, 201)
    assert b.post(f"/api/groups/{gid}/settlements", {**body, "amount": 20}).status_code == 400    # 40 + 20 > 50 owed
    assert b.post(f"/api/groups/{gid}/settlements", {**body, "amount": 10}).status_code in (200, 201)


# ------------------------------------------------------------------ security
def test_S01_sql_injection_attempts_do_not_leak_or_crash(make_client):
    a, b = make_client("s1a"), make_client("s1b")
    tx(a, 10, desc="secret-a")
    r = b.get("/api/transactions?q=%27%20OR%20%271%27%3D%271")
    assert r.status_code == 200 and r.get_json()["count"] == 0
    r = b.get("/api/transactions?category=food%27%20OR%201%3D1--")
    assert r.status_code == 200 and r.get_json()["count"] == 0
    assert b.post("/api/auth/login", {"username": "' OR 1=1 --", "password": "x"}).status_code == 401


def test_S02_like_wildcards_are_literal(make_client):
    c = make_client("s02")
    tx(c, 10, desc="plain lunch"); tx(c, 11, desc="100% juice", date=TODAY)
    assert c.get("/api/transactions?q=%25").get_json()["count"] == 1     # '%' matches only the literal percent sign
    assert c.get("/api/transactions?q=_").get_json()["count"] == 0


def test_S03_csv_export_neutralises_formulas(make_client):
    c = make_client("s03")
    tx(c, 5, desc="=HYPERLINK(\"http://evil\",\"x\")")
    assert "'=HYPERLINK" in c.get("/api/export.csv").get_data(as_text=True)


def test_S04_secrets_not_exposed(make_client):
    c = make_client("s04")
    for url in ("/api/me", "/api/profile"):
        t = c.get(url).get_data(as_text=True).lower()
        assert "password" not in t and "hash" not in t and "pbkdf2" not in t
    assert "telegram_chat_id" not in c.get("/api/profile").get_data(as_text=True)


def test_S05_security_headers_and_no_cache_on_api(make_client):
    c = make_client("s05")
    r = c.get("/api/me")
    assert r.headers["Cache-Control"] == "no-store" and r.headers["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]


def test_S06_login_is_throttled_after_repeated_failures(make_client):
    c = make_client("s06")
    codes = [c.post("/api/auth/login", {"username": "s06", "password": "wrongpass1"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[-1] == 429


def test_S07_stored_html_is_returned_as_data_only(make_client):
    c = make_client("s07")
    tx(c, 5, desc="<img src=x onerror=alert(1)>")
    r = c.get("/api/transactions")
    assert r.mimetype == "application/json"          # the UI escapes every field with esc() (checked in chat/transactions JS)


# ------------------------------------------------------------------ database
def test_D01_constraints_and_foreign_keys_enforced(app):
    import sqlite3
    from app import db as dbm
    with app.app_context():
        c = dbm.connect()
        assert c.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        c.execute("INSERT INTO users(username,email,password_hash,role,created_at) VALUES('dbuser1','d1@x.my','x','student','now')")
        uid = c.execute("SELECT id FROM users WHERE username='dbuser1'").fetchone()[0]
        for sql in ("INSERT INTO transactions(user_id,amount,category,date,created_at) VALUES(%d,-5,'food','2026-12-01','n')" % uid,
                    "INSERT INTO transactions(user_id,amount,category,date,created_at) VALUES(%d,0,'food','2026-12-01','n')" % uid,
                    "INSERT INTO transactions(user_id,amount,category,date,created_at) VALUES(99999,5,'food','2026-12-01','n')",
                    "INSERT INTO income(user_id,amount,source,date,created_at) VALUES(%d,-1,'x','2026-12-01','n')" % uid):
            with pytest.raises(sqlite3.IntegrityError):
                c.execute(sql)


def test_D02_deleting_a_user_cascades_to_financial_rows(app):
    from app import db as dbm
    with app.app_context():
        c = dbm.connect()
        c.execute("INSERT INTO users(username,email,password_hash,role,created_at) VALUES('dbuser2','d2@x.my','x','student','now')")
        uid = c.execute("SELECT id FROM users WHERE username='dbuser2'").fetchone()[0]
        c.execute("INSERT INTO transactions(user_id,amount,category,date,created_at) VALUES(?,5,'food','2026-12-01','n')", (uid,))
        c.execute("INSERT INTO income(user_id,amount,source,date,created_at) VALUES(?,5,'x','2026-12-01','n')", (uid,))
        c.execute("DELETE FROM users WHERE id=?", (uid,))
        assert c.execute("SELECT COUNT(*) FROM transactions WHERE user_id=?", (uid,)).fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM income WHERE user_id=?", (uid,)).fetchone()[0] == 0


def test_D03_audit_log_records_create_update_delete(make_client, app):
    from app import db as dbm
    c = make_client("d03")
    t = tx(c, 5).get_json()["transaction"]["id"]
    c.put(f"/api/transactions/{t}", {"amount": 6}); c.delete(f"/api/transactions/{t}")
    with app.app_context():
        acts = [r[0] for r in dbm.connect().execute("SELECT action FROM audit_logs WHERE entity='transaction' ORDER BY id")]
    assert acts == ["create", "update", "delete"]


# ------------------------------------------------------------------ chatbot <-> ledger
def test_X01_chat_expense_is_saved_only_after_confirm_and_matches_ledger(make_client):
    from tests.test_chat_api import say
    c = make_client("x01")
    profile(c, opening_balance=200, next_allowance_date="2026-12-22")
    r = say(c, "belanja rm12.50 nasi ayam")
    assert r["decision"] == "confirm" and c.get("/api/transactions").get_json()["count"] == 0
    c.post("/api/chat/confirm", {"pending_id": r["confirmation"]["pending_id"], "decision": "confirm"})
    assert c.get("/api/transactions").get_json()["total"] == 12.5
    assert "187.50" in say(c, "baki berapa")["reply"]


def test_X02_chat_never_shows_another_users_money(make_client):
    from tests.test_chat_api import say
    a, b = make_client("x02a"), make_client("x02b")
    profile(a, opening_balance=9999); profile(b, opening_balance=5)
    assert "9,999" not in say(b, "baki berapa")["reply"] and "5.00" in say(b, "baki berapa")["reply"]


def test_X03_chat_rejects_negative_zero_and_huge_amounts(make_client):
    from tests.test_chat_api import say
    c = make_client("x03")
    for q in ("belanja rm-50", "makan rm0", "belanja rm99999999"):
        assert say(c, q)["decision"] == "reject", q
    assert c.get("/api/transactions").get_json()["count"] == 0


def test_S08_secret_key_is_not_the_public_default():
    from app import config
    assert config.SECRET_KEY != "dev-only-change-me" and len(config.SECRET_KEY) >= 32


def test_D04_failed_request_rolls_back_all_changes(make_client, app):
    """A group expense that fails half-way (custom split not adding up) must leave no expense row and no personal ledger rows."""
    a = make_client("rolla")
    gid = a.post("/api/groups", {"name": "Rollback"}).get_json()["id"]
    r = a.post(f"/api/groups/{gid}/expenses", {"amount": 50, "description": "x", "split_type": "custom", "custom_shares": {"1": 10}})
    assert r.status_code == 400
    assert a.get("/api/transactions").get_json()["count"] == 0
    assert a.get(f"/api/groups/{gid}").get_json()["expenses"] == []


def test_D05_error_midway_through_multi_step_write_rolls_everything_back(make_client, monkeypatch):
    from app.services import groups as gsvc
    a, b = make_client("rollx"), make_client("rolly")
    gid = a.post("/api/groups", {"name": "Half"}).get_json()["id"]
    a.post(f"/api/groups/{gid}/invite", {"identifier": "rolly"}); b.post(f"/api/groups/{gid}/respond", {"accept": True})
    real, calls = gsvc.ledger.add_expense, {"n": 0}

    def flaky(*args, **kw):
        calls["n"] += 1
        if calls["n"] == 2:                       # the second participant's ledger row fails
            raise gsvc.ledger.ValidationError("boom")
        return real(*args, **kw)
    monkeypatch.setattr(gsvc.ledger, "add_expense", flaky)
    assert a.post(f"/api/groups/{gid}/expenses", {"amount": 20, "description": "Dinner", "date": TODAY}).status_code == 400
    monkeypatch.setattr(gsvc.ledger, "add_expense", real)
    assert a.get("/api/transactions").get_json()["count"] == 0 and b.get("/api/transactions").get_json()["count"] == 0
    assert a.get(f"/api/groups/{gid}").get_json()["expenses"] == []
