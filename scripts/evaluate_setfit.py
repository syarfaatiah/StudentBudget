"""RQ4: Logistic Regression vs SetFit on the SAME data as the ablation study.
Trains on the synthetic set (1,194 messages), tests the full pipeline on the 137 hand-written sentences.
Needs:  pip install setfit datasets   (about 1 GB download, internet required)
Run:    python scripts/evaluate_setfit.py          (writes reports/setfit_comparison.json)
Held-out sets are hand-written by the team; they are NOT real-user logs."""
import json, os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("TESTING", "1")
import joblib
import numpy as np
from app.nlu import data_gen, slang
from app.nlu.intent import IntentModel
from tests.informal_gold import GOLD as INF
from tests.test_utterances import TEST

ALL = list(TEST) + list(INF)
N = slang.normalize
rng = np.random.default_rng(0)


def acc(pred, gold):
    return float(np.mean([p == g for p, g in zip(pred, gold)]))


def ci(pred, gold, n=2000):
    ok = np.array([p == g for p, g in zip(pred, gold)], float)
    b = [ok[rng.integers(0, len(ok), len(ok))].mean() for _ in range(n)]
    return [round(float(np.percentile(b, 2.5)), 3), round(float(np.percentile(b, 97.5)), 3)]


def folder_kb(p):
    return round(sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file()) / 1024, 1)


def run(name, Xs, ys):
    t0 = time.perf_counter(); m = IntentModel(name); m.train(Xs, ys, save=False); train_s = time.perf_counter() - t0
    if name == "setfit":
        with tempfile.TemporaryDirectory() as d:
            m.backend.save(Path(d)); size = folder_kb(d)
    else:
        with tempfile.NamedTemporaryFile(suffix=".joblib", delete=False) as f:
            joblib.dump(m.backend, f.name); size = round(os.path.getsize(f.name) / 1024, 1)
    gold = [l for _, l in ALL]
    res = {}
    for label, data in (("formal (87)", TEST), ("informal (50)", INF), ("combined (137)", ALL)):
        pred = [m.predict_gated(N(t))["intent"] for t, _ in data]; g = [l for _, l in data]
        res[label] = {"acc": round(acc(pred, g), 3), "ci95": ci(pred, g)}
    lat = []
    for t, _ in ALL * 3:
        t1 = time.perf_counter(); m.predict_gated(N(t)); lat.append((time.perf_counter() - t1) * 1000)
    pred = [m.predict_gated(N(t)) for t, _ in ALL]
    ex = [(p["intent"] == l) for p, (_, l) in zip(pred, ALL) if p["confidence"] >= 0.55]
    res.update({"train_s": round(train_s, 2), "size_kb": size, "p50_ms": round(float(np.percentile(lat, 50)), 2),
                "p95_ms": round(float(np.percentile(lat, 95)), 2),
                "gate_0.55": {"executed": len(ex), "accuracy_when_executed": round(float(np.mean(ex)), 3) if ex else None,
                              "wrong_actions": int(len(ex) - sum(ex))}})
    return res


def main():
    names = sys.argv[1:] or ["lr", "setfit"]
    Xs, ys = data_gen.generate()
    out = {"n_train_synthetic": len(Xs), "n_test": len(ALL)}
    for n in names:
        try:
            out[n] = run(n, Xs, ys)
        except Exception as e:  # e.g. SetFit not installed or weights cannot be downloaded
            out[n] = {"status": f"not run: {type(e).__name__}: {e}"}
    Path("reports").mkdir(exist_ok=True)
    Path("reports/setfit_comparison.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
