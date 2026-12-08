"""Final QA regression: routing + arithmetic for the seeded student (opening 600, 16 txns = RM191, next allowance 2026-12-22)."""
import pytest

from app.nlu import entities
from app.services import companion
from tests.test_chat_api import say
from tests.test_insights import _seed

ROUTES = [
    ("baki berapa", "check_balance", "409.00"), ("masih ada duit tak", "check_balance", "409.00"), ("balans", "check_balance", "409.00"),
    ("lu duit abis ke belom", "check_balance", "409.00"), ("kaw kaw duit aku tinggal brapa dowh", "check_balance", "409.00"),
    ("wassup money check", "check_balance", "409.00"), ("what's my balance", "check_balance", "409.00"),
    ("sehari boleh spend brapa", "safe_daily", "27.27"), ("how much can i spend today", "safe_daily", "27.27"),
    ("had belanja harian", "safe_daily", "27.27"), ("berapa boleh belanja sehari", "safe_daily", "27.27"),
    ("tunjuk ringkasan", "summary", "191.00"), ("summary bulan ni", "summary", "191.00"),
    ("berapa aku habis utk makan", "summary", "82.00"), ("how much did i spend on transport", "summary", "49.00"),
    ("last 5 transactions", "history", "Latest 5"),
    ("will my money last until next allowance", "forecast", "2026-12-22"), ("ramalan baki", "forecast", "2026-12-22"),
    ("aku xde duit langsung ada bantuan tak", "aid_help", ""), ("need financial help", "aid_help", ""),
    ("aku risau duit tak cukup", "monthly_advice", "RM"),
    ("simpan rm200 sebulan boleh dapat berapa", "save_projection", "2,400.00"),
    ("what is ptptn", "faq", "PTPTN"), ("apa itu asb", "faq", "ASB"),
]


@pytest.mark.parametrize("q,intent,needle", ROUTES)
def test_read_only_questions_route_and_compute(client, q, intent, needle):
    client.register("fq" + str(abs(hash(q)) % 10**6)); _seed(client)
    r = say(client, q)
    assert r["intent"] == intent and r["decision"] == "execute", (q, r["intent"], r["decision"])
    assert needle in r["reply"], (q, r["reply"])


@pytest.mark.parametrize("q", ["12345", "' OR 1=1 --", "<script>alert(1)</script>", "drop table users"])
def test_junk_and_injection_rejected_safely(client, q):
    client.register("fj" + str(abs(hash(q)) % 10**6)); _seed(client)
    r = say(client, q)
    assert r["decision"] == "reject" and r["intent"] in ("out_of_scope", "unknown")


@pytest.mark.parametrize("q,val", [("15% of 200", "30"), ("50*3", "150"), ("20% of rm1500", "300"), ("10 percent of 80", "8"),
                                   ("(10+5)*2", "30"), ("1000-250-300", "450"), ("12.5% of 840", "105"), ("100/4", "25")])
def test_calculator_answers(client, q, val):
    client.register("fc" + str(abs(hash(q)) % 10**6))
    r = say(client, q)
    assert r["intent"] == "companion_calc" and r["reply"] == f"= {val}"


@pytest.mark.parametrize("q", ["100 / 0", "2**100"])
def test_calculator_refuses_gracefully(client, q):
    client.register("fr" + str(abs(hash(q)) % 10**6))
    r = say(client, q)
    assert r["intent"] == "companion_calc" and "can't calculate" in r["reply"]


def test_split_and_parsers(client):
    client.register("fs1")
    for q, each in [("split rm90 with 3 friends", "22.50"), ("bahagi bil rm60 dgn 3 org", "15.00"), ("split rm100 among 4", "25.00"), ("bagi rm45 kat 5 orang", "7.50")]:
        r = say(client, q)
        assert r["intent"] == "split_bill" and each in r["reply"], (q, r["reply"])
        say(client, "tak")
    assert entities.parse_amount("beli kopi rm 3 50") == 3.5
    assert entities.parse_goal_name("goal rm1200 for phone 4 months") == "phone"
    assert entities.parse_goal_name("nak simpan rm500 utk trip") == "trip"
    assert entities.parse_people("bahagi bil rm60 dgn 3 org") == 3


def test_goal_limit_whatif_numbers(client):
    client.register("fg1"); _seed(client)
    assert "RM500.00 per month" in say(client, "save rm3000 for laptop in 6 months")["reply"]
    assert "RM16.40" in say(client, "what if i cut food by 20%")["reply"]
    r = say(client, "budget shopping rm80")
    assert "shopping budget" in r["reply"].lower() or "bajet shopping" in r["reply"].lower()


def test_afford_arithmetic(client):
    client.register("fa1"); _seed(client)
    assert "-RM591.00" in say(client, "afford rm1000?")["reply"]


def test_language_follows_the_message(client):
    client.register("fl1")
    assert "Baki" in say(client, "siapa kau")["reply"] or "kawan bajet" in say(client, "siapa kau")["reply"]
    assert companion.calc_problem("5/0") and companion.safe_calc("5/0") is None


# ---- weird mixed-Manglish regressions (chat_fixes5) ----
def _say_seeded(client, text):
    from tests.test_chat_api import say
    return say(client, text)


def test_manglish_weird_cases(client):
    from tests.test_insights import _seed
    client.register("mw1"); _seed(client)
    cases = {
        "lepak mamak rm18 dgn geng, split 4 la": "split_bill",
        "xde duit nak bayar sewa, ada bantuan tak": "aid_help",
        "aku nak simpan rm100 sebulan utk raya, dapat berapa": "save_projection",
        "belanja rm-50": "add_expense",
        "best nasi lemak kat mana": "find_food",
        "nak makan apa malam ni": "find_food",
    }
    for text, intent in cases.items():
        r = _say_seeded(client, text)
        assert r["intent"] == intent, (text, r["intent"])
    assert _say_seeded(client, "belanja rm-50")["decision"] == "reject"
    assert _say_seeded(client, "belanja rm99999999")["decision"] == "reject"
    r = _say_seeded(client, "eh tadi aku topup grab rm30, tolong catat")
    assert "transport" in r["reply"]
    r = _say_seeded(client, "ayam goreng rm8 + teh o rm2 + nasi rm3")
    assert "3" in r["reply"]
