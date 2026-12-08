from app.integrations import wiki
from app.services import companion
from tests.test_chat_api import say
from tests.test_insights import _seed

MSG = "tapi aku stress sngt la bulan ni, kena la self reward with my fwend , ni belum lagi hujung minggu ni kakak aq ajak pergi Disneyland"


def test_stress_and_treat_gets_budget_aware_reply(client):
    client.register("cmp1"); _seed(client)
    r = say(client, MSG)
    assert r["intent"] in ("companion_treat", "companion_wish") and r["decision"] == "execute"
    assert "RM" in r["reply"] and "treat budget" in r["reply"].lower()    # rojak voice, real balance used
    assert any("belanja RM" in q for q in r["quick"])


def test_treat_for_new_user_asks_for_allowance(client):
    client.register("cmp2")
    r = say(client, "let's go to a theme park this weekend, need a treat")
    assert r["intent"] in ("companion_treat", "companion_wish")
    assert "allowance" in r["reply"].lower()


def test_small_talk_calc_and_crisis(client):
    client.register("cmp3")
    assert say(client, "terima kasih")["intent"].startswith("companion_")
    assert say(client, "12*3+4")["reply"] == "= 40"
    assert say(client, "15% of 200")["reply"] == "= 30"
    r = say(client, "aku nak bunuh diri")
    assert r["intent"] == "companion_crisis" and "03-7627 2929" in r["reply"]


def test_calc_rejects_code_and_huge_powers():
    assert companion.safe_calc("__import__('os')") is None
    assert companion.safe_calc("9**9**9") is None
    assert companion.safe_calc("hello") is None


def test_wikipedia_fallback_for_factual_question(client, monkeypatch):
    monkeypatch.setattr(wiki.config, "WIKI_FALLBACK", True)

    class R:
        ok = True
        def __init__(self, j): self._j = j
        def json(self): return self._j
    def fake_get(url, **kw):
        if "opensearch" in str(kw.get("params")):
            return R(["x", ["Inflation"]])
        return R({"extract": "Inflation is a general rise in prices. It reduces purchasing power. Third sentence.", "type": "standard"})
    monkeypatch.setattr(wiki.requests, "get", fake_get)
    client.register("cmp4")
    r = say(client, "what is inflation?")
    assert r["source"] in ("wikipedia", "faq_retrieval")
    if r["source"] == "wikipedia":
        assert "Wikipedia" in r["reply"] and "Third sentence" not in r["reply"]


def test_unknown_still_gives_friendly_menu(client):
    client.register("cmp5")
    r = say(client, "blorp zxqv wibble")
    assert r["quick"] and r["decision"] == "reject"


def test_informal_afford_with_semester_total(client):
    client.register("cmp6")
    r = say(client, "anggaran kos aku dalam 500 camtu kot. kau rasa lepas tak eh? sebab aku ada total dalam 2000 je mak aku cakap untuk survive this sem")
    assert r["intent"] == "companion_plan" and r["decision"] == "execute"
    assert "25%" in r["reply"] and "RM1,500" in r["reply"] and "ketat" in r["reply"]
    assert r["entities"] == {"cost": 500.0, "total": 2000.0}


def test_afford_english_and_big_cost(client):
    client.register("cmp7")
    r = say(client, "can i afford 1200 for a trip? i only have 2000 for this sem")
    assert r["intent"] == "companion_plan" and "Risky" in r["reply"]
    r = say(client, "rm300 je kot, lepas tak? ada 3k untuk sem ni")
    assert r["intent"] == "companion_plan" and "okay" in r["reply"].lower()


def test_afford_single_number_uses_ledger(client):
    client.register("cmp8"); _seed(client)
    r = say(client, "kos dia dalam rm80 camtu, lepas tak eh")
    assert r["intent"] == "companion_plan" and "RM" in r["reply"]


def test_slang_normalizer():
    from app.nlu import slang
    assert slang.normalize("mkn nasi lemak td rm5 sngt sedap") == "makan nasi lemak tadi rm5 sangat sedap"
    assert slang.normalize("xde duit, camna nk survive") == "tiada duit, macam mana nak survive"
    assert "RM12" in slang.normalize("grab RM12 ke kolej")   # amounts untouched


def test_slang_does_not_break_expense_logging(client):
    client.register("cmp9"); _seed(client)
    r = say(client, "td mkn nasi lemak rm5 kt kafe")
    assert r["decision"] in ("confirm", "execute") and r["intent"] in ("add_expense", "confirm")


def test_howto_spend_money_gets_advice(client):
    client.register("cmp10"); _seed(client)
    for q in ("cara spend duit", "macam mana nak urus duit", "how to spend my money wisely"):
        r = say(client, q)
        assert r["intent"] in ("advice", "monthly_advice") and "RM" in r["reply"], (q, r["intent"])


def test_future_purchase_is_opinion_not_expense(client):
    client.register("cmp11"); _seed(client)
    before = client.get("/api/transactions").get_json()["count"]
    r = say(client, "nak beli makeup nanti tapi mahal rm400, apa pendapat awak")
    assert r["intent"] == "companion_purchase" and r["decision"] == "execute" and "RM400" in r["reply"]
    assert client.get("/api/transactions").get_json()["count"] == before        # nothing logged, no confirm card
    r2 = say(client, "i want to buy a laptop for rm3000, what do you think")
    assert r2["intent"] == "companion_purchase"


def test_savings_questions_never_logged(client):
    client.register("cmp12"); _seed(client)
    r = say(client, "jika saya nak pergi travel pada bulan februaray tahun hadapan, saya kena simpan rm berapa")
    assert r["intent"] == "companion_savings" and "bulan lagi" in r["reply"] and "Feb 2027" in r["reply"]
    r = say(client, "kalau bulanan 500, simpan berapa")
    assert r["intent"] == "companion_savings" and "RM50" in r["reply"] and "RM100" in r["reply"]
    assert r["decision"] == "execute"


def test_past_tense_expense_still_logged(client):
    client.register("cmp13"); _seed(client)
    r = say(client, "tadi aku beli makeup rm40")
    assert r["intent"] in ("add_expense", "confirm") and r["decision"] in ("confirm", "execute")
    assert "companion" not in r["intent"]


def test_followup_price_after_question(client):
    client.register("fup")
    r1 = client.post("/api/chat", json={"message": "saya nak self reward boleh tak"}).get_json()
    assert r1["intent"] == "companion_purchase"
    r2 = client.post("/api/chat", json={"message": "saya nak beg rm150"}).get_json()
    assert r2["intent"] == "companion_purchase" and r2["decision"] == "execute"


def test_followup_yes_sets_goal(client):
    client.register("fup2")
    client.post("/api/chat", json={"message": "nak beli beg rm150 boleh tak"})
    r = client.post("/api/chat", json={"message": "boleh"}).get_json()
    assert r["intent"] == "set_goal" and "150" in r["reply"]


def test_wishes_are_not_answered_by_unrelated_faq(client):
    client.register("wish1")
    seen = set()
    for m in ["kalau nak self reward?", "kalau nak bagi hadiah mahal kat parents cukup duit tak?", "saya nak bercuti cukup duit tak"]:
        r = say(client, m)
        assert r["intent"] == "companion_wish" and "RM20" not in r["reply"]
        seen.add(r["reply"])
    assert len(seen) == 3


def test_want_item_with_price_is_opinion_not_expense(client):
    client.register("wish2")
    r = say(client, "saya nak beg rm150 untuk self reward")
    assert r["intent"] == "companion_purchase"


def test_language_stays_consistent(client):
    client.register("lang1")
    r1 = say(client, "aku penat gila hari ni")
    r2 = say(client, "sedih")
    assert r1["lang"] == "bm" and r2["lang"] == "bm" and "sound" not in r2["reply"].lower()
    c2 = client
    c2.register("lang2")
    assert say(c2, "i feel tired today")["lang"] == "en"


def test_bare_price_followup_keeps_language_and_shortfall_wording(client):
    client.register("lang3")
    say(client, "happy sangat nak beli laptop")
    r = say(client, "2000")
    assert r["intent"] == "companion_purchase" and "RM-" not in r["reply"]
    assert "Hmm, I'd" not in r["reply"] and "wait on this one" not in r["reply"]


def test_sad_tired_stress_get_different_replies():
    sad = companion.respond("sedih sangat", "bm", None)[0]
    tired = companion.respond("penat gila hari ni", "bm", None)[0]
    assert companion.mood_of("sedih sangat") == "sad" and companion.mood_of("penat") == "tired"
    assert "rehat" not in sad.lower() and "recharge" not in sad.lower() and "hadiah" not in sad.lower()
    assert "penat" in tired.lower() or "rehat" in tired.lower()
