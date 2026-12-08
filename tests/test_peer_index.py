import pytest

from app.ml import peer_index as p
from tests.test_chat_api import say  # noqa: F401


def test_data_loads_and_target_is_relative():
    X, y, mean = p.load()
    assert len(X) == len(y) == 99 and abs(y.mean() - 1.0) < 1e-9 and mean > 100
    assert "Gender" not in X.columns  # gender is deliberately not a model input


def test_predict_is_a_relative_index_with_interval():
    r = p.predict({"living": "hostel", "scholarship": "yes"})
    assert 0.3 < r["index"] < 2.0 and r["low"] <= r["index"] <= r["high"]
    assert r["vs_average_pct"] == round((r["index"] - 1) * 100) and "RM" not in r["text"] and "$" not in r["text"]


def test_inputs_are_validated():
    with pytest.raises(ValueError):
        p.predict({})
    with pytest.raises(ValueError):
        p.predict({"living": "castle"})
    with pytest.raises(ValueError):
        p.predict({"age": 5})


def test_conformal_quantile_is_finite_sample_corrected():
    import numpy as np
    res = np.arange(1, 100) / 100
    assert abs(p._qhat(res, 0.2) - 0.80) < 0.02


def test_api_peer_index(client):
    client.register("peer1")
    r = client.post("/api/ml/peer_index", json={"living": "Hostel", "transport": "No", "hobbies": "Yes"})
    j = r.get_json()
    assert r.status_code == 200 and "index" in j and j["n_students"] == 99
    assert client.post("/api/ml/peer_index", json={"living": "x"}).status_code == 400
    assert client.get("/api/ml/peer_index").get_json()["gender_used"] is False
