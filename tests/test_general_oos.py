import pytest

from app.nlu import advice_text, data_gen
from tests.test_chat_api import say


@pytest.mark.parametrize("q", ["digital marketing tips?", "book summary", "tips for good health", "interview tips?", "iphone tips?", "resume tips",
                               "how to stay safe online?", "time management tips", "public speaking tips"])
def test_general_topics_are_not_money_advice(client, q):
    client.register("go" + str(abs(hash(q)) % 10**6))
    r = say(client, q)
    assert r["intent"] not in ("advice", "summary", "safe_daily", "find_food"), (q, r["intent"])
    assert "Your month so far" not in r["reply"] and "Bulan ni setakat ini" not in r["reply"]


@pytest.mark.parametrize("q", ["give me tips", "money tips", "tips jimat makan", "study budget tips", "book expenses summary rm50", "how to save money?"])
def test_money_questions_stay_in_scope(q):
    assert not advice_text.is_off_topic(q)


def test_general_oos_data_is_clean():
    X, y = data_gen.general_oos()
    assert len(X) == 85 and set(y) == {"out_of_scope"}
    assert not any(advice_text._MONEYISH.search(t) for t in X)
