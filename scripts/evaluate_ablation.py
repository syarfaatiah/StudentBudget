"""Ablation + efficiency study for the intent pipeline.  Run: python scripts/evaluate_ablation.py
Held-out sets are hand-written by the team (87 formal-ish + 50 informal); they are NOT real-user logs."""
import io, json, os, random, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("TESTING", "1")
import joblib
import numpy as np
from app import config
from app.nlu import data_gen, slang
from app.nlu.intent import IntentModel
from tests.informal_gold import GOLD as INF
from tests.test_utterances import TEST

ALL = list(TEST) + list(INF)
rng = np.random.default_rng(0)


def acc(pred, gold):
    return float(np.mean([p == g for p, g in zip(pred, gold)]))


def ci(pred, gold, n=2000):
    ok = np.array([p == g for p, g in zip(pred, gold)], float)
    b = [ok[rng.integers(0, len(ok), len(ok))].mean() for _ in range(n)]
    return [round(float(np.percentile(b, 2.5)), 3), round(float(np.percentile(b, 97.5)), 3)]


def variants(m, data):
    X = [t for t, _ in data]; y = [l for _, l in data]
    N = slang.normalize
    return {
        "A. Full pipeline (normaliser + rules + model)": [m.predict_gated(N(t))["intent"] for t in X],
        "B. No slang normaliser": [m.predict_gated(t)["intent"] for t in X],
        "C. No hybrid rules (model top-1 only)": [m.predict(N(t), 1)[0][0] for t in X],
        "D. No normaliser and no rules (plain classifier)": [m.predict(t, 1)[0][0] for t in X],
    }, y


def main():
    Xs, ys = data_gen.generate()
    out = {"n_train_synthetic": len(Xs), "n_heldout_formal": len(TEST), "n_heldout_informal": len(INF)}
    m = IntentModel("lr"); m.train(Xs, ys, save=False)

    # 1. component ablation on each held-out set
    abl = {}
    for name, data in (("formal (87)", TEST), ("informal (50)", INF), ("combined (137)", ALL)):
        v, y = variants(m, data)
        for k, p in v.items():
            abl.setdefault(k, {})[name] = {"acc": round(acc(p, y), 3), "ci95": ci(p, y)}
    out["component_ablation"] = abl

    # 2. confidence-gate sweep on the combined set
    N = slang.normalize
    G = [(m.predict_gated(N(t)), l) for t, l in ALL]
    sweep = []
    for th in (0.30, 0.40, 0.55, 0.65, 0.75, 0.85):
        ex = [(g["intent"] == l) for g, l in G if g["confidence"] >= th]
        sweep.append({"execute_threshold": th, "executed": len(ex), "share_executed": round(len(ex) / len(G), 3),
                      "accuracy_when_executed": round(float(np.mean(ex)), 3) if ex else None, "wrong_actions": int(len(ex) - sum(ex))})
    out["gate_sweep"] = sweep

    # 3. training-set size
    sizes = {}
    for frac in (0.1, 0.25, 0.5, 1.0):
        accs = []
        for seed in range(5):
            r = random.Random(seed); idx = r.sample(range(len(Xs)), int(len(Xs) * frac))
            mm = IntentModel("lr"); mm.train([Xs[i] for i in idx], [ys[i] for i in idx], save=False)
            accs.append(acc([mm.predict_gated(N(t))["intent"] for t, _ in ALL], [l for _, l in ALL]))
        sizes[str(frac)] = {"n": int(len(Xs) * frac), "mean": round(float(np.mean(accs)), 3), "sd": round(float(np.std(accs)), 3)}
    out["training_size"] = sizes

    # 4. model comparison + efficiency (full pipeline, combined held-out)
    eff = {}
    for name in ("lr", "svm", "nb"):
        t0 = time.perf_counter(); mm = IntentModel(name); mm.train(Xs, ys, save=False); tr = time.perf_counter() - t0
        buf = io.BytesIO(); joblib.dump(mm.backend, buf)
        lat = []
        for t, _ in ALL * 3:
            t1 = time.perf_counter(); mm.predict_gated(N(t)); lat.append((time.perf_counter() - t1) * 1000)
        p = [mm.predict_gated(N(t))["intent"] for t, _ in ALL]
        eff[name] = {"acc": round(acc(p, [l for _, l in ALL]), 3), "ci95": ci(p, [l for _, l in ALL]), "train_s": round(tr, 2),
                     "size_kb": round(buf.tell() / 1024, 1), "p50_ms": round(float(np.percentile(lat, 50)), 2), "p95_ms": round(float(np.percentile(lat, 95)), 2)}
    out["model_comparison"] = eff
    Path("reports").mkdir(exist_ok=True)
    Path("reports/ablation.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
