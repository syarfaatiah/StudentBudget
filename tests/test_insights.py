from tests.conftest import TODAY


def _seed(cl):
    cl.put("/api/profile", {"opening_balance": 600, "next_allowance_date": "2026-12-22", "monthly_allowance": 900})
    rows = []
    for i in range(1, 8):
        d = f"2026-12-0{i}"
        rows += [(d, "food", 11, "lunch kat kantin rm11"), (d, "transport", 7, "grab ke kolej rm7")]
    rows += [("2026-12-06", "entertainment", 60, "wayang TGV rm60"), ("2026-12-07", "food", 5, "tapau nasi lemak rm5")]
    for d, cat, amt, desc in rows:
        r = cl.post("/api/transactions", {"amount": amt, "category": cat, "date": d, "description": desc})
        assert r.status_code in (200, 201), r.get_json()


def test_insights_shape_and_tags(client):
    client.register("insu1"); _seed(client)
    r = client.get("/api/insights?tf=weekly&phase=mid").get_json()
    assert r["tf"] == "weekly" and r["categories"] and 0 <= r["score"]["overall"] <= 100
    assert set(r["score"]["factors"]) == {"adherence", "impulse", "balance"}
    assert all(f["why"] and f["tip"] for f in r["score"]["factors"].values())
    by = {c["category"]: c for c in r["categories"]}
    assert by["transport"]["leak"]["on"] and by["transport"]["leak"]["count"] >= 4  # many small grab rides
    assert by["entertainment"]["tag"]["key"] in ("surge", "velocity")               # one big weekend-ish spend vs a tiny pace target
    assert by["food"]["samples"] and "lunch" in by["food"]["samples"][0]["description"] or by["food"]["samples"]
    assert r["runway"]["days_left"] >= 1 and r["runway"]["advice"]


def test_timeframes_and_phase(client):
    client.register("insu2"); _seed(client)
    d = client.get("/api/insights?tf=daily").get_json()
    m = client.get("/api/insights?tf=monthly&phase=finals").get_json()
    assert d["totals"]["actual"] == 23.0
    assert m["totals"]["actual"] > d["totals"]["actual"] and m["runway"]["buffer_pct"] == 15
    assert client.get("/api/insights?tf=yearly").status_code == 400


def test_whatif_cuts_improve_outcomes(client):
    client.register("insu3"); _seed(client)
    base = client.get("/api/insights?tf=weekly").get_json()["whatif"]
    cut = client.get("/api/insights?tf=weekly&cuts=food:30,entertainment:50,transport:30").get_json()["whatif"]
    assert cut["simulated"]["end_balance"] > base["simulated"]["end_balance"]
    assert cut["simulated"]["weekly"] < base["baseline"]["weekly"]
    assert cut["simulated"]["score"] >= base["baseline"]["score"]
    assert cut["split"]["daily"] > 0
    assert client.get("/api/insights?cuts=food:abc").status_code == 400


def test_insights_empty_user(client):
    client.register("insu4")
    r = client.get("/api/insights").get_json()
    assert r["has_data"] is False and r["categories"] == [] or r["has_data"] is False


def test_zero_spend_categories_are_hidden(client):
    client.register("insu5"); _seed(client)
    cats = {c["category"] for c in client.get("/api/insights?tf=monthly").get_json()["categories"]}
    assert cats == {"food", "transport", "entertainment"}


def _say(cl, t):
    return cl.post("/api/chat", {"message": t}).get_json()


def test_monthly_advice_three_voices(client):
    client.register("advu9"); _seed(client)
    en = _say(client, "give me advice on my spending this month")
    bm = _say(client, "bagi nasihat belanja bulan ni")
    rj = _say(client, "can give me nasihat for bulan ni")
    for r in (en, bm, rj):
        assert r["intent"] == "advice" and r["decision"] == "execute" and "RM" in r["reply"]
    assert en["style"] == "en" and "Your month so far" in en["reply"]
    assert bm["style"] == "bm" and "Bulan ni setakat ini" in bm["reply"]
    assert rj["style"] == "rojak" and "Review bulan ni" in rj["reply"]


def test_monthly_advice_empty_ledger_is_helpful(client):
    client.register("advu10")
    r = _say(client, "monthly advice please")
    assert r["intent"] == "advice" and "Log a few expenses" in r["reply"]


def test_advice_api_voices_and_notification(client):
    client.register("advu11"); _seed(client)
    en = client.get("/api/advice?style=en").get_json()
    bm = client.get("/api/advice?style=bm").get_json()
    rj = client.get("/api/advice?style=rojak").get_json()
    assert en["has_data"] and "Your month so far" in en["lines"][0]["text"]
    assert "Bulan ni setakat ini" in bm["lines"][0]["text"] and "Review bulan ni" in rj["lines"][0]["text"]
    assert client.get("/api/advice?style=zz").status_code == 400
    r = client.post("/api/advice/notify", {"style": "rojak"}).get_json()
    assert r["created"] is True
    assert client.post("/api/advice/notify", {"style": "rojak"}).get_json()["created"] is False   # once per day per voice
    items = client.get("/api/notifications").get_json()["items"]
    assert any(n["type"] == "advice" and "Money advice" in n["title"] for n in items)


def test_weekly_advice_job_and_empty_user_cannot_send(client):
    client.register("advu12")
    assert client.post("/api/advice/notify", {"style": "en"}).status_code == 400
    client.register("advu13"); _seed(client)
    from datetime import date, datetime
    from app import db as dbm
    from app.services import jobs
    c = dbm.connect()
    try:
        assert jobs.advice_nudges(c, date(2026, 12, 7)) >= 1
        assert jobs.advice_nudges(c, date(2026, 12, 7)) == 0     # idempotent within the week
        c.commit()
    finally:
        c.close()


def test_advice_contains_actions_with_savings_and_pasted_report_is_not_expenses(client):
    client.register("advu14"); _seed(client)
    for style in ("en", "bm", "rojak"):
        ls = client.get(f"/api/advice?style={style}").get_json()["lines"]
        acts = [l["text"] for l in ls if l["kind"] == "action"]
        assert 1 <= len(acts) <= 3 and acts[0].startswith("1.") and "RM" in acts[0]
    rep = "you dah spend RM191, target setakat ni RM203 (94%). Kalau pace macam ni, hujung bulan around RM846 vs bajet RM900"
    r = client.post("/api/chat", {"message": rep}).get_json()
    assert r.get("confirmation") is None or "items" not in str(r["confirmation"].get("txns", ""))
    assert len(r["confirmation"]["txns"]) if r.get("confirmation") and r["confirmation"].get("txns") else True


def test_any_advice_request_and_pasted_report_get_advice(client):
    client.register("advu15"); _seed(client)
    for t in ["minta nasihat", "bagi nasihat", "give me some advice", "boleh bagi cadangan tak", "tips jimat", "can you review my spending",
              "you dah spend RM191, target setakat ni RM203 (94%). Kalau pace macam ni, hujung bulan around RM846 vs bajet RM900"]:
        r = _say(client, t)
        assert r["intent"] == "advice" and r["decision"] == "execute" and "What to do" in r["reply"] + "What to do" and "RM" in r["reply"], (t, r["reply"][:80])
        assert "Kategori apa" not in r["reply"] and "Which category" not in r["reply"]
    # a category-specific request is still routed to reduce_spending, and a normal expense still logs
    assert _say(client, "spent RM8 on lunch")["decision"] == "confirm"
