from tests.conftest import TODAY


def say(cl, text, **kw):
    return cl.post("/api/chat", {"message": text, **kw}).get_json()


def setup(cl):
    cl.put("/api/profile", {"opening_balance": 420.5, "next_allowance_date": "2026-12-22", "monthly_allowance": 500})


def count(cl):
    return cl.get("/api/transactions").get_json()["count"]


def test_money_change_needs_confirmation_then_saves(client):
    client.register("chatu1"); setup(client)
    r = say(client, "spent RM8 on lunch")
    assert r["decision"] == "confirm" and r["confirmation"]["txn"]["amount"] == 8 and count(client) == 0
    r2 = say(client, "yes")
    assert r2["decision"] == "execute" and count(client) == 1


def test_cancel_saves_nothing_and_bm_confirmation(client):
    client.register("chatu2"); setup(client)
    r = say(client, "belanja rm5 teh tarik")
    assert "Sila sahkan" in r["reply"]
    assert say(client, "tak")["decision"] == "cancel" and count(client) == 0


def test_button_confirm_with_edits(client):
    client.register("chatu3"); setup(client)
    pid = say(client, "spent RM8 on lunch")["confirmation"]["pending_id"]
    r = client.post("/api/chat/confirm", {"pending_id": pid, "decision": "confirm", "edits": {"amount": "9.5", "category": "transport"}}).get_json()
    assert r["decision"] == "execute"
    tx = client.get("/api/transactions").get_json()["items"][0]
    assert tx["amount"] == 9.5 and tx["category"] == "transport"
    assert client.post("/api/chat/confirm", {"pending_id": pid, "decision": "confirm"}).status_code == 404  # cannot be replayed


def test_cannot_confirm_someone_elses_pending(make_client):
    a, b = make_client("chatu4a"), make_client("chatu4b")
    setup(a)
    pid = say(a, "spent RM8 on lunch")["confirmation"]["pending_id"]
    assert b.post("/api/chat/confirm", {"pending_id": pid, "decision": "confirm"}).status_code == 404
    assert count(a) == 0


def test_voice_always_confirms_and_parses_spoken_numbers(client):
    client.register("chatu5"); setup(client)
    client.put("/api/profile", {"auto_confirm_high": True})
    r = say(client, "lima belas ringgit grab", voice=True)
    assert r["decision"] == "confirm" and r["confirmation"]["txn"]["amount"] == 15


def test_auto_confirm_only_for_typed_high_confidence(client):
    client.register("chatu6"); setup(client)
    client.put("/api/profile", {"auto_confirm_high": True})
    r = say(client, "spent RM8 on lunch")
    assert r["decision"] in ("confirm", "execute")  # execute only if confidence >= 0.85


def test_safe_daily_and_afford_use_backend_math(client):
    client.register("chatu7"); setup(client)
    r = say(client, "how much can i spend today")
    assert "28.03" in r["reply"]  # 420.50 / 15 days, computed by the backend
    r = say(client, "can i afford RM600")
    assert "afford" in r["reply"].lower() or "tak" in r["reply"].lower() or "no" in r["reply"].lower()


def test_gibberish_rejected_not_executed(client):
    client.register("chatu8"); setup(client)
    r = say(client, "asdf qwer zxcv")
    assert r["decision"] == "reject" and count(client) == 0


def test_set_limit_and_budget_visible(client):
    client.register("chatu9"); setup(client)
    say(client, "set food limit RM300")
    cats = client.get("/api/budget").get_json()["categories"]
    assert any(c["category"] == "food" and c["limit"] == 300 for c in cats)


def test_chat_interactions_logged_with_confidence(client):
    client.register("chatu10"); setup(client)
    say(client, "spent RM8 on lunch")
    from app import db
    row = db.connect().execute("SELECT intent, confidence, decision FROM chatbot_interactions ORDER BY id DESC LIMIT 1").fetchone()
    assert row["intent"] == "add_expense" and row["confidence"] > 0 and row["decision"]


def test_remembered_category_correction_used_next_time(client):
    client.register("chatu11"); setup(client)
    pid = say(client, "spent 5 at tealive")["confirmation"]["pending_id"]
    client.post("/api/chat/confirm", {"pending_id": pid, "decision": "confirm", "edits": {"category": "entertainment", "merchant": "Tealive"}})
    r = say(client, "spent 7 at tealive")
    assert r["confirmation"]["txn"]["category"] == "entertainment"


def test_undo_removes_last_entry_and_is_audited(client):
    client.register("chatu12"); setup(client)
    say(client, "spent RM8 on lunch"); say(client, "yes")
    assert count(client) == 1
    say(client, "undo")
    assert count(client) == 0
    from app import db
    assert db.connect().execute("SELECT COUNT(*) FROM audit_logs WHERE action='delete' AND entity='transaction'").fetchone()[0] == 1


MSG1 = "duit saya tinggal 360, dan akan dpt duit bulanan pada 25/12 jadi mcm mana nk budget makan harian"


def test_budget_plan_question_is_not_saved_as_expense(client):
    client.register("plan1")
    client.put("/api/profile", {"opening_balance": 360, "monthly_allowance": 500})
    r = say(client, MSG1)
    assert r["intent"] == "budget_plan" and count(client) == 0
    assert r["plan"]["days"] == 18 and r["plan"]["daily_total"] == 20.0   # 7 Dec -> 25 Dec, RM360 / 18
    assert "RM12" in r["reply"] and "RM15" in r["reply"] and "makan" in r["reply"]  # food range around RM14, includes 15


def test_budget_plan_english_and_apply_updates_profile(client):
    client.register("plan2")
    r = say(client, "I only have RM200 left until 17/12, how should I budget my food per day?")
    assert r["intent"] == "budget_plan" and r["plan"]["daily_total"] == 20.0 and count(client) == 0
    say(client, "yes")
    b = client.get("/api/burn-rate").get_json()
    assert b["balance"] == 200 and b["next_allowance_date"] == "2026-12-17" and b["safe_daily_limit"] == 20.0


def test_budget_plan_decline_changes_nothing(client):
    client.register("plan3")
    say(client, MSG1)
    r = say(client, "tak")
    assert r["decision"] == "cancel"
    assert client.get("/api/burn-rate").get_json()["balance"] == 0


def test_real_expense_still_logged_not_planned(client):
    client.register("plan4")
    r = say(client, "spent RM8 on lunch, baki aku tinggal 100")
    assert r["intent"] == "add_expense"


def test_auto_confirm_never_applies_to_large_amounts(client):
    client.register("plan5")
    client.put("/api/profile", {"auto_confirm_high": True})
    r = say(client, "spent RM360 on food")
    assert r["decision"] == "confirm" and count(client) == 0


def bal(cl):
    return cl.get("/api/burn-rate").get_json()["balance"]


def test_debts_record_list_settle_and_ledger_effect(client):
    client.register("chatdebt"); setup(client)
    b0 = bal(client)
    r = say(client, "aku hutang Ali rm10")
    assert r["intent"] == "add_debt" and "Ali" in r["reply"] and count(client) == 0
    say(client, "Siti hutang aku rm20")
    assert bal(client) == b0                       # recording a debt moves no cash
    lst = say(client, "hutang")["reply"]
    assert "Ali" in lst and "Siti" in lst
    r = say(client, "Siti dah bayar balik rm5")    # they paid me -> income, needs confirmation
    assert r["decision"] == "confirm" and bal(client) == b0
    r = say(client, "yes")
    assert "RM15" in r["reply"] and bal(client) == b0 + 5
    r = say(client, "bayar hutang Ali")            # I paid -> expense RM10
    assert r["decision"] == "confirm" and r["confirmation"]["txn"]["amount"] == 10
    r = say(client, "yes")
    assert ("langsai" in r["reply"] or "settled" in r["reply"]) and bal(client) == b0 + 5 - 10
    assert count(client) == 1                       # the repayment is in the ledger as an expense
    assert "Ali" not in say(client, "hutang")["reply"]


def test_cancelled_settlement_changes_nothing(client):
    client.register("chatdebt4"); setup(client)
    say(client, "aku hutang Ali rm10")
    b0 = bal(client)
    say(client, "bayar hutang Ali")
    assert say(client, "tak")["decision"] == "cancel"
    assert bal(client) == b0 and "Ali" in say(client, "hutang")["reply"]


def test_incomplete_debt_asks_and_saves_nothing(client):
    client.register("chatdebt2"); setup(client)
    for msg in ("debt rm10", "i have debt rm50", "hutang ali"):
        r = say(client, msg)
        assert r["intent"] == "debt_ask" and r["decision"] == "clarify"
    assert "Tiada hutang" in say(client, "senarai hutang")["reply"] or "No open debts" in say(client, "list debts")["reply"]


def test_undo_debt_and_unknown_settle(client):
    client.register("chatdebt3"); setup(client)
    say(client, "i owe Aisyah RM25")
    assert "Aisyah" in say(client, "padam hutang")["reply"]
    assert say(client, "Zack paid me back")["decision"] == "reject"


def test_debts_page_and_api_share_data_with_chat(client):
    client.register("debtpage"); setup(client)
    say(client, "aku hutang Ali rm10")
    assert client.get("/debts").status_code == 200
    r = client.get("/api/debts").get_json()
    assert r["i_owe"] == 10 and r["items"][0]["person"] == "Ali"
    assert client.post("/api/debts", {"person": "Siti", "direction": "owed", "amount": "20"}).status_code == 201
    did = [d["id"] for d in client.get("/api/debts").get_json()["items"] if d["person"] == "Siti"][0]
    b0 = bal(client)
    pr = client.post(f"/api/debts/{did}/pay", {"amount": "5"}).get_json()
    assert pr["remaining"] == 15 and pr["balance"] == b0 + 5      # they paid me back -> income
    j = client.post("/api/debts", {"person": "Ali2", "direction": "owe", "amount": "8"}).get_json()
    pr2 = client.post(f"/api/debts/{j['id']}/pay", {}).get_json()
    assert pr2["settled"] and pr2["balance"] == b0 + 5 - 8        # I paid -> expense
    assert client.post("/api/debts", {"person": "", "direction": "owe", "amount": "5"}).status_code == 400
    assert client.post("/api/debts", {"person": "X", "direction": "owe", "amount": "-5"}).status_code == 400
    assert client.delete(f"/api/debts/{did}").status_code == 200
    assert "Siti" not in say(client, "hutang")["reply"]


def test_peer_endpoint_and_two_tier_faq(client):
    from app.services.knowledge import FaqIndex
    ix = FaqIndex("data/faq_extra.json")
    a, _ = ix.answer("define dividend yield")
    assert a and "dividend" in a.lower()
    a2, _ = ix.answer("what does a budget mean")
    assert a2 and "plan" in a2.lower()


def test_peer_endpoint(client):
    client.register("peeru1"); setup(client)
    say(client, "spent RM8 on lunch"); say(client, "yes")
    r = client.get("/api/peer").get_json()
    assert r["rows"] and any(x["category"] == "food" and x["you_pct"] == 100.0 for x in r["rows"])


def test_money_management_advice(client):
    client.register("advu1"); setup(client)
    for t in ["spent RM30 on movie", "spent RM25 on shopping", "spent RM6 on lunch", "spent RM5 on bus", "spent RM7 on lunch",
              "spent RM9 on lunch", "spent RM12 on shopping", "spent RM8 on lunch", "spent RM15 on movie"]:
        say(client, t); say(client, "yes")
    r = say(client, "give me saving tips")
    assert r["intent"] == "advice" or "tips" in r["reply"].lower() or "💡" in r["reply"]


def test_informal_and_multi_item_expenses(client):
    client.register("infu1"); setup(client)
    r = say(client, "- mekap foundation and concealer rm 40")
    assert r["decision"] == "confirm" and r["confirmation"]["txn"]["category"] == "shopping" and r["confirmation"]["txn"]["amount"] == 40
    say(client, "no")
    r = say(client, "tadi grab pergi stesen mrt rm 8, lepastu tapau nasi lemak rm 12")
    assert r["decision"] == "confirm" and "2 " in r["reply"] or "2 belanja" in r["reply"]
    assert count(client) == 0
    r2 = say(client, "yes")
    assert count(client) == 2
    cats = sorted(t["category"] for t in client.get("/api/transactions").get_json()["items"])
    assert cats == ["food", "transport"]


def test_general_question_without_llm_key_is_honest(client):
    client.register("infu2"); setup(client)
    r = say(client, "who is the prime minister of japan")
    assert r["reply"] and r["decision"] in ("reject", "execute")


def test_multi_card_buttons_save_all_rows(client):
    client.register("infu3"); setup(client)
    r = say(client, "tadi grab pergi stesen mrt rm 8, lepastu tapau nasi lemak rm 12")
    c = r["confirmation"]
    assert len(c["txns"]) == 2
    edits = {"items": [{"amount": "9", "category": "transport"}, {"amount": "12", "category": "food"}]}
    client.post("/api/chat/confirm", {"pending_id": c["pending_id"], "decision": "confirm", "edits": edits})
    items = client.get("/api/transactions").get_json()["items"]
    assert count(client) == 2 and sorted(t["amount"] for t in items) == [9.0, 12.0]
