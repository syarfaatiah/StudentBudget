"""Evaluation of the ML layer (app/ml). Writes reports/ml_evaluation.json and reports/ml_evaluation.md.

HONESTY: no real user data exists yet. Three kinds of data appear and are never mixed:
  hand-written  = developer-written held-out sentences (not real logs, not template output)
  synthetic     = simulated students (app/ml/synth.py); results show the method works on that simulation only
  kaggle        = data/external/student_spending.csv (fictional dataset)
"""
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402

from app.ml import category, forecast, profile, risk, synth  # noqa: E402
from app.nlu import data_gen, entities, slang  # noqa: E402
from app.nlu.intent import IntentModel  # noqa: E402
from tests.category_gold import GOLD as CAT_GOLD  # noqa: E402
from tests.informal_gold import GOLD as INF_GOLD  # noqa: E402

OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)


def eval_category():
    rule = [entities.parse_category(x) for x, _ in CAT_GOLD]
    mdl = category.model()
    ml = [mdl.predict(x)[0] for x, _ in CAT_GOLD]
    y = [l for _, l in CAT_GOLD]
    hyb = [r if r else m for r, m in zip(rule, ml)]
    # leave-phrases-out: hide 25% of the hand-written extra phrases from training, test on them (genuinely unseen vocabulary)
    r = random.Random(5)
    held, kept = [], {}
    for cat, ph in category.EXTRA.items():
        items = ph.split("|")
        r.shuffle(items)
        k = max(1, len(items) // 4)
        held += [(p, cat) for p in items[:k]]
        kept[cat] = "|".join(items[k:])
    orig = category.EXTRA
    category.EXTRA = kept
    try:
        m2 = category.CategoryModel()
    finally:
        category.EXTRA = orig
    lp_ml = np.mean([m2.predict(p)[0] == c for p, c in held])
    lp_rule = np.mean([entities.parse_category(p) == c for p, c in held])
    lp_cov = np.mean([entities.parse_category(p) is not None for p, _ in held])
    return {"data": "hand-written (developer-written)", "n_gold": len(CAT_GOLD),
            "rules_accuracy": round(float(np.mean([a == b for a, b in zip(rule, y)])), 3), "rules_coverage": round(float(np.mean([a is not None for a in rule])), 3),
            "ml_accuracy": round(float(np.mean([a == b for a, b in zip(ml, y)])), 3), "hybrid_rules_then_ml_accuracy": round(float(np.mean([a == b for a, b in zip(hyb, y)])), 3),
            "leave_phrases_out": {"n": len(held), "ml_accuracy": round(float(lp_ml), 3), "rules_accuracy": round(float(lp_rule), 3), "rules_coverage": round(float(lp_cov), 3)},
            "note": "The gold set was written by the same developer who wrote the training phrases, so the first block is optimistic. The leave-phrases-out block removes 25% of the training phrases and tests on them, which is the fairer estimate of generalisation."}


def eval_forecast(n=120, seed=9):
    rng = np.random.default_rng(seed)
    res = {k: [] for k in forecast.MODELS}
    sel_err, sel_names = [], []
    for i in range(n):
        s = synth.student(rng, cycle=90)
        y = np.array(s["daily"], float)
        train, test = y[:70], y[70:77]
        for k, f in forecast.MODELS.items():
            res[k].append(abs(f(train, 7).sum() - test.sum()))
        name, _ = forecast.best_model(train)
        sel_names.append(name)
        sel_err.append(abs(forecast.MODELS[name](train, 7).sum() - test.sum()))
    out = {k: round(float(np.mean(v)), 2) for k, v in res.items()}
    out["selected_by_backtest"] = round(float(np.mean(sel_err)), 2)
    return {"data": "synthetic students (5 archetypes, 90 days)", "n_series": n, "mae_rm_next_7_days_total": out,
            "selection_counts": {k: sel_names.count(k) for k in set(sel_names)}, "chronos": "not run (optional package not installed)" if not forecast.chronos_available() else "available",
            "note": "Synthetic data has a weekday/weekend pattern built in for some archetypes, so a weekday-aware model can win by construction. Real data may differ; the app therefore re-selects the model from each user's own backtest."}


def eval_risk():
    X, y, groups = risk.make_training(n=1200, seed=44)
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    gkf = GroupKFold(5)
    P_gb, P_lr, P_rule, Y = [], [], [], []
    for tr, te in gkf.split(X, y, groups):
        gb = GradientBoostingClassifier(n_estimators=120, max_depth=2, learning_rate=0.08, random_state=0).fit(X[tr], y[tr])
        lr = LogisticRegression(max_iter=2000).fit(X[tr], y[tr])
        P_gb += list(gb.predict_proba(X[te])[:, 1]); P_lr += list(lr.predict_proba(X[te])[:, 1])
        P_rule += list(1 - np.minimum(X[te][:, 5], 1.0)); Y += list(y[te])  # naive rule: risk = 1 - min(cover ratio, 1)
    Y = np.array(Y)
    f = lambda P: {"auc": round(float(roc_auc_score(Y, P)), 3), "accuracy@0.5": round(float(accuracy_score(Y, np.array(P) >= 0.5)), 3), "f1@0.5": round(float(f1_score(Y, np.array(P) >= 0.5)), 3)}
    # bootstrap calibration on synthetic cycles: predicted P(run out) at day 14 vs what happened
    rng = np.random.default_rng(3)
    preds, outs = [], []
    for s in synth.cohort(400, seed=77):
        if (synth.ran_out(s) or 99) < 14:
            continue
        bal = s["opening"] - sum(s["daily"][:14])
        b = risk.bootstrap(s["daily"][:14], 0, bal, 16, n=400, seed=1)
        preds.append(b["p_run_out"]); outs.append(int(synth.ran_out(s) is not None))
    preds, outs = np.array(preds), np.array(outs)
    return {"data": "synthetic cohort, grouped 5-fold CV (a student never appears in both train and test)", "positives_rate": round(float(Y.mean()), 3),
            "gradient_boosting": f(P_gb), "logistic_regression": f(P_lr), "naive_cover_rule": f(P_rule),
            "bootstrap_day14": {"auc": round(float(roc_auc_score(outs, preds)), 3) if len(set(outs)) > 1 else None, "n": int(len(outs))},
            "note": "Synthetic labels come from the same generator that created the features, so scores are optimistic. Treat as a sanity check that the pipeline learns a sensible signal, not as field accuracy."}


def eval_profile():
    p = profile.profiler()
    return {"data": "kaggle student_spending.csv (fictional)", "chosen_k": p.k, "silhouette_by_k": p.scores, "cluster_sizes": p.sizes, "cluster_labels": [profile.NAMES[l] for l in p.labels],
            "note": "Silhouette below ~0.25 means weak structure: the clusters are soft. The app says 'closest profile' for that reason."}


def eval_anomaly():
    from app.ml import anomaly
    txt = "Total 12.50\nCash 20.00\nSubtotal 12.50"
    ok = bool(anomaly.amounts_in("TOTAL RM 45.60 ROUND 0.05")) and anomaly.amounts_in(txt) == [12.5, 20.0, 12.5]
    return {"data": "unit-level rule checks (duplicate / amount / OCR total / date) are covered by tests/test_ml.py", "amount_parser_ok": ok,
            "note": "The Isolation-Forest vs robust-z comparison is in reports/evaluation.md section 5."}


def eval_intent_informal():
    rows = {}
    for informal in (False, True):
        X, y = data_gen.generate(informal=informal)
        for name in ("lr", "svm"):
            m = IntentModel(name); m.train(X, y, save=False)
            raw = np.mean([m.predict_gated(t)["intent"] == l for t, l in INF_GOLD])
            norm = np.mean([m.predict_gated(slang.normalize(t))["intent"] == l for t, l in INF_GOLD])
            from tests.test_utterances import TEST
            formal = np.mean([m.predict_gated(slang.normalize(t))["intent"] == l for t, l in TEST])
            rows[f"{name}|informal_augmentation={informal}"] = {"n_train": len(X), "informal_gold_raw": round(float(raw), 3), "informal_gold_with_slang_normaliser": round(float(norm), 3), "formal_gold_with_normaliser": round(float(formal), 3)}
    return {"data": f"hand-written informal set ({len(INF_GOLD)} sentences, developer-written)", "results": rows,
            "decision": "The slang normaliser gives most of the gain. Informal augmentation is OFF by default because it did not help once the normaliser is used and slightly hurt SVM on formal sentences. Add real classmate sentences to data/collected_utterances.csv and retrain to improve further."}


def eval_peer():
    from app.ml import peer_index
    return peer_index.evaluate()


def md(rep):
    L = ["# StudentBudget – ML layer evaluation", "", f"Generated {rep['generated']}", "",
         "> No real-user data exists yet. *hand-written* = developer-written held-out text; *synthetic* = simulated students; *kaggle* = fictional dataset. "
         "Numbers show the methods work on those data, not field accuracy.", ""]
    c = rep["category"]; lp = c["leave_phrases_out"]
    L += ["## 1. Learned expense categoriser (char n-gram TF-IDF + Logistic Regression)", f"Hand-written gold ({c['n_gold']}): rules {c['rules_accuracy']} acc (coverage {c['rules_coverage']}), ML {c['ml_accuracy']}, rules→ML hybrid **{c['hybrid_rules_then_ml_accuracy']}**.",
          f"Leave-phrases-out (n={lp['n']}, unseen vocabulary): ML **{lp['ml_accuracy']}** vs rules {lp['rules_accuracy']} (rules only recognised {lp['rules_coverage']} of them).", "", c["note"], ""]
    f = rep["forecast"]
    L += ["## 2. Forecast model comparison (synthetic)", f"{f['n_series']} series; MAE of next-7-day total (RM):", "", "| Model | MAE (RM) |", "|---|---|"]
    for k, v in f["mae_rm_next_7_days_total"].items():
        L.append(f"| {k} | {v} |")
    L += ["", f"Backtest selection counts: {f['selection_counts']}. Note: automatic selection (MAE {f['mae_rm_next_7_days_total']['selected_by_backtest']}) did not beat always using the weekday profile on this simulation; selection on short histories is noisy, which is why the app falls back to a blend under 28 days. Chronos: {f['chronos']}.", "", f["note"], ""]
    r = rep["risk"]
    L += ["## 3 and 5. Run-out risk (synthetic)", f"{r['data']}. Positive rate {r['positives_rate']}.", "", "| Model | AUC | Acc@0.5 | F1@0.5 |", "|---|---|---|---|"]
    for k in ("gradient_boosting", "logistic_regression", "naive_cover_rule"):
        L.append(f"| {k} | {r[k]['auc']} | {r[k]['accuracy@0.5']} | {r[k]['f1@0.5']} |")
    L += ["", "Production uses logistic regression: it ties gradient boosting here, and it is simpler and explainable.", "", f"Bootstrap simulation at day 14: AUC {r['bootstrap_day14']['auc']} (n={r['bootstrap_day14']['n']}).", "", r["note"], ""]
    p = rep["profile"]
    L += ["## 4. Spending profiles (K-Means, Kaggle)", f"k={p['chosen_k']}, silhouette by k: {p['silhouette_by_k']}, sizes {p['cluster_sizes']}, profiles {p['cluster_labels']}.", "", p["note"], ""]
    i = rep["intent_informal"]
    L += ["## 7. Informal / rojak intent understanding", i["data"], "", "| Setup | Informal raw | Informal + normaliser | Formal + normaliser |", "|---|---|---|---|"]
    for k, v in i["results"].items():
        L.append(f"| {k} | {v['informal_gold_raw']} | {v['informal_gold_with_slang_normaliser']} | {v['formal_gold_with_normaliser']} |")
    L += ["", i["decision"], ""]
    L += ["## 6 and 8. Advice ranking and anomaly checks", "Advice ranking is a UCB bandit over thumbs up/down (tests/test_ml.py shows it re-orders after feedback; it needs real votes to mean anything). Receipt checks are rule/robust-z based; see tests/test_ml.py.", ""]
    pe = rep.get("peer_index")
    if pe:
        L += ["", "## 9. Students like you (Random Forest on a real survey + cross-conformal interval)",
              f"Data: University Students Monthly Expenses survey, {pe['n']} usable students (2022, currency not stated). The target is a relative index (1.0 = average student), so no money is shown. Gender is not an input.", "",
              "Repeated 5-fold CV x10, errors in index units (0.10 = 10 percentage points of the average student's spending):", "",
              "| Model | MAE (index) | R2 | Error cut vs mean baseline |", "|---|---|---|---|",
              f"| mean baseline | {pe['mean_baseline']['mae_index']} | {pe['mean_baseline']['r2']} | - |"]
        for k in ("Ridge", "RandomForest", "ExtraTrees"):
            L.append(f"| {k} | {pe[k]['mae_index']} (sd {pe[k]['mae_sd']}) | {pe[k]['r2']} | {pe[k]['error_reduction_vs_baseline_pct']}% |")
        iv = pe["interval"]
        L += ["", f"Random Forest is used (best R2); Extra Trees has a slightly lower MAE, but the gap is inside one standard deviation, so the data cannot separate them. "
              f"The 80% cross-conformal interval covered {iv['observed_coverage']:.0%} of held-out students (target 80%, so it is slightly conservative) and is about {iv['mean_width_index']} index units wide. "
              "That width is large because there are only ~99 students. Limits: small sample, one survey, another country, missing answers filled with the most common value. Treat it as a rough guide.", ""]
    return "\n".join(L)


def only_peer():
    """Refresh section 9 without re-running everything: python scripts/evaluate_ml.py peer"""
    rep = json.loads((OUT / "ml_evaluation.json").read_text(encoding="utf-8"))
    rep["peer_index"] = eval_peer()
    (OUT / "ml_evaluation.json").write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    (OUT / "ml_evaluation.md").write_text(md(rep), encoding="utf-8")
    print("Updated section 9 in reports/ml_evaluation.md")


def main():
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "peer":
        return only_peer()
    from datetime import datetime
    rep = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M")}
    for k, fn in (("category", eval_category), ("forecast", eval_forecast), ("risk", eval_risk), ("profile", eval_profile), ("anomaly", eval_anomaly), ("intent_informal", eval_intent_informal), ("peer_index", eval_peer)):
        t0 = time.time(); print(f"[{k}] ...", end=" ", flush=True); rep[k] = fn(); print(f"{time.time() - t0:.1f}s")
    (OUT / "ml_evaluation.json").write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    (OUT / "ml_evaluation.md").write_text(md(rep), encoding="utf-8")
    print("Wrote reports/ml_evaluation.md and .json")


if __name__ == "__main__":
    main()
