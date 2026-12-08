import numpy as np

from app.ml import anomaly, bandit, category, forecast, profile, risk, synth
from tests.conftest import TODAY
from tests.test_chat_api import say
from tests.test_insights import _seed


def test_category_model_generalises_to_unseen_words_and_typos():
    m = category.model()
    assert m.predict("tapau bubur ayam pagi tadi")[0] == "food"
    assert m.predict("isi minyak motr 10")[0] == "transport"
    assert m.predict("yuran kolej kediaman")[0] == "rent"


def test_category_suggest_order_user_history_then_rules_then_ml(client, app):
    from app import db
    from app.services import ledger
    client.register("ml1")
    with app.app_context():
        c = db.connect()
        uid = c.execute("SELECT id FROM users WHERE username='ml1'").fetchone()["id"]
        ledger.remember_category(c, uid, "Pak Mat", "study")
        c.commit()
        assert category.suggest("makan kat Pak Mat", c, uid)["source"] == "user_history"
        assert category.suggest("nasi lemak", c, uid)["source"] == "rules"
        s = category.suggest("tapau bubur ayam", c, uid)
        assert s and s["source"] in ("ml", "rules") and s["category"] == "food"
        assert category.suggest("zxqv wibble", c, uid) is None   # low confidence -> no guess
        c.close()


def test_chat_uses_ml_category_when_rules_miss(client):
    client.register("ml2"); _seed(client)
    r = say(client, "tapau bubur ayam rm6")
    assert r["decision"] in ("confirm", "execute")
    assert "food" in str(r).lower()


def test_forecast_models_and_backtest():
    rng = np.random.default_rng(2)
    y = synth.student(rng, "weekend_spender", cycle=70)["daily"]
    bt = forecast.backtest(y)
    assert set(bt) == set(forecast.MODELS) and all(v >= 0 for v in bt.values())
    name, _ = forecast.best_model(y)
    assert name in forecast.MODELS
    assert forecast.best_model(y[:10])[0] == "blend"          # short history -> safe default
    assert forecast.f_weekday(y, 7).shape == (7,)


def test_bootstrap_risk_direction():
    y = [20.0] * 28
    rich = risk.bootstrap(y, 0, 1000, 10)
    poor = risk.bootstrap(y, 0, 100, 10)
    assert rich["p_run_out"] < 0.05 and poor["p_run_out"] > 0.95 and poor["median_run_out_day"] <= 6


def test_risk_classifier_orders_cases():
    clf = risk.classifier()
    safe = clf.proba([8.0] * 14, 500, 600, 16)
    danger = clf.proba([40.0] * 14, 80, 600, 16)
    assert danger > 0.8 > 0.2 > safe


def test_profile_model_and_api(client):
    p = profile.profiler()
    assert p.k in (3, 4, 5) and len(p.labels) == p.k and -1 < p.silhouette < 1
    client.register("ml3"); _seed(client)
    r = client.get("/api/ml/profile").get_json()
    assert r["enough_data"] and r["profile"] and "silhouette" in r["model"]


def test_ml_api_summary_new_user_and_seeded(client):
    client.register("ml4")
    s = client.get("/api/ml/summary").get_json()
    assert s["risk"]["enough_data"] is False and s["forecast"]["enough_data"] is False
    client.register("ml5"); _seed(client)
    s = client.get("/api/ml/summary").get_json()
    assert s["risk"]["enough_data"] and 0 <= s["risk"]["bootstrap"]["p_run_out"] <= 1 and s["risk"]["ml_level"] in ("low", "medium", "high")
    assert s["forecast"]["enough_data"] and s["forecast"]["model"] in forecast.MODELS and s["forecast"]["by_category"]
    assert "possible_duplicates" in s["anomalies"]


def test_category_api_validates(client):
    client.register("ml6")
    assert client.get("/api/ml/category").status_code == 400
    assert client.get("/api/ml/category?text=nasi lemak rm5").get_json()["suggestion"]["category"] == "food"


def test_bandit_reorders_after_feedback(client, app):
    from app import db
    client.register("ml7")
    items = [("cut:food", "A"), ("leak:transport", "B"), ("hold_daily", "C")]
    with app.app_context():
        c = db.connect()
        uid = c.execute("SELECT id FROM users WHERE username='ml7'").fetchone()["id"]
        assert [k for k, _ in bandit.rank(c, uid, items)] == [k for k, _ in items]   # no votes -> original order
        for _ in range(6):
            bandit.record(c, uid, "hold_daily", True)
            bandit.record(c, uid, "cut:food", False)
        c.commit()
        order = [k for k, _ in bandit.rank(c, uid, items)]
        assert order[0] == "hold_daily" and order[-1] == "cut:food"
        c.close()


def test_advice_feedback_endpoint_and_action_keys(client):
    client.register("ml8"); _seed(client)
    a = client.get("/api/advice?style=en").get_json()
    assert a["action_keys"] and len(a["action_keys"]) <= 3
    r = client.post("/api/ml/advice_feedback", {"key": a["action_keys"][0], "helpful": False})
    assert r.status_code == 200
    assert client.post("/api/ml/advice_feedback", {"helpful": True}).status_code == 400


def test_receipt_anomaly_checks(client, app):
    from datetime import date
    from app import db
    client.register("ml9"); _seed(client)
    client.post("/api/transactions", {"amount": 12.5, "category": "food", "date": TODAY, "description": "x", "merchant": "Kafe Ali"})
    with app.app_context():
        c = db.connect()
        uid = c.execute("SELECT id FROM users WHERE username='ml9'").fetchone()["id"]
        w = anomaly.check(c, uid, "Kafe Ali", 12.5, "food", date.fromisoformat(TODAY), date.fromisoformat(TODAY), "TOTAL 12.50\nCASH 50.00")
        types = {x["type"] for x in w}
        assert "duplicate" in types and "ocr_total" in types
        w2 = anomaly.check(c, uid, None, 400.0, "food", date(2026, 12, 30), date.fromisoformat(TODAY))
        assert {"amount", "date"} <= {x["type"] for x in w2}
        c.close()
    assert anomaly.amounts_in("Total RM 45.60 round 0.05") == [45.6, 0.05]


def test_receipt_text_endpoint_returns_warnings_list(client):
    client.register("ml10"); _seed(client)
    r = client.post("/api/receipts/text", {"text": "KAFE ALI\nDate 2026-12-07\nTOTAL RM 11.00\nCASH 50.00"})
    j = r.get_json()
    assert r.status_code in (200, 201) and isinstance(j.get("warnings"), list)


def test_sample_data_for_one_account_feeds_every_card_and_is_removable(client, app):
    import pytest
    from app import db, seed_demo
    client.register("smp1")
    with app.app_context():
        c = db.connect()
        uid = c.execute("SELECT id FROM users WHERE username='smp1'").fetchone()["id"]
        r = seed_demo.add_sample_for_user(c, uid, days=14, today=__import__("datetime").date.fromisoformat(TODAY))
        c.commit()
        assert r["transactions"] > 20 and r["income"] == 1
        with pytest.raises(RuntimeError):
            seed_demo.add_sample_for_user(c, uid, 14, __import__("datetime").date.fromisoformat(TODAY))   # no double seeding
        c.close()
    s = client.get("/api/ml/summary").get_json()
    assert s["risk"]["enough_data"] and s["forecast"]["enough_data"]
    ins = client.get("/api/insights?tf=weekly").get_json()
    assert ins["categories"] and any(c["leak"]["on"] for c in ins["categories"])
    assert client.get("/api/advice?style=en").get_json()["has_data"]
    with app.app_context():
        c = db.connect()
        rm = seed_demo.remove_sample_for_user(c, uid)
        c.commit()
        assert rm["transactions"] == r["transactions"]
        c.close()
    assert client.get("/api/transactions").get_json()["count"] == 0
