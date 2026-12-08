"""Model & system evaluation. Writes reports/evaluation.json and reports/evaluation.md.

HONESTY NOTES (also printed in the report):
* 'hand-written held-out' = sentences written by a human independently of the training templates. They are NOT logs from
  real users (no real user data exists yet), so numbers are an optimistic-to-realistic estimate, not a field result.
* 'synthetic' = produced from templates (training distribution or simulated ledgers). Reported separately and never mixed.
* SetFit / GLiNER need a Hugging Face download; they are evaluated only if installed and downloadable, else marked 'not run'.
"""
import json
import math
import os
import random
import statistics
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", str(Path(tempfile.mkdtemp(prefix="sbeval_")) / "eval.db"))
os.environ["TELEGRAM_BOT_TOKEN"] = ""
os.environ["GOOGLE_MAPS_API_KEY"] = ""

import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, precision_recall_fscore_support  # noqa: E402
from sklearn.model_selection import StratifiedKFold  # noqa: E402

from app import config, db as dbm  # noqa: E402
from app.nlu import data_gen, entities  # noqa: E402
from app.nlu.intent import IntentModel, exact_command, make_backend  # noqa: E402
from tests.entity_blind import BLIND as ENT_BLIND  # noqa: E402
from tests.entity_gold import GOLD as ENT_GOLD  # noqa: E402
from tests.faq_gold import GOLD as FAQ_GOLD  # noqa: E402
from tests.test_utterances import TEST  # noqa: E402

TODAY = date(2026, 12, 7)
OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)


def prf(y, p, labels):
    P, R, F, S = precision_recall_fscore_support(y, p, labels=labels, zero_division=0)
    per = {l: {"precision": round(float(P[i]), 3), "recall": round(float(R[i]), 3), "f1": round(float(F[i]), 3), "support": int(S[i])} for i, l in enumerate(labels)}
    mp, mr, mf, _ = precision_recall_fscore_support(y, p, labels=labels, average="macro", zero_division=0)
    return {"accuracy": round(accuracy_score(y, p), 4), "macro_precision": round(float(mp), 4), "macro_recall": round(float(mr), 4), "macro_f1": round(float(mf), 4)}, per


def pct(a, q):
    return round(float(np.percentile(a, q)), 2)


# ------------------------------------------------------------------ 1. intent models
def eval_intents():
    Xs, ys = data_gen.generate()
    Xt = [t for t, _ in TEST]
    yt = [l for _, l in TEST]
    labels = sorted(set(ys) | set(yt))
    backends = ["lr", "svm", "nb"]
    try:
        import setfit  # noqa: F401
        backends.append("setfit")
    except Exception:
        pass
    res = {"n_train_synthetic": len(Xs), "n_test_handwritten": len(Xt), "intents": len(labels), "models": {}}
    for name in ["lr", "svm", "nb", "setfit"]:
        if name not in backends:
            res["models"][name] = {"status": "not run (package 'setfit' not installed or model download unavailable in this environment)"}
            continue
        try:
            # synthetic: 5-fold CV inside the template distribution (optimistic: templates repeat across folds)
            skf = StratifiedKFold(5, shuffle=True, random_state=0)
            Xa, ya = np.array(Xs, dtype=object), np.array(ys)
            cv_acc, cv_f1 = [], []
            if name != "setfit":
                for tr, te in skf.split(Xa, ya):
                    b = make_backend(name)
                    b.fit(list(Xa[tr]), list(ya[tr]))
                    P, C = b.predict_proba(list(Xa[te]))
                    pred = [str(C[i]) for i in P.argmax(1)]
                    cv_acc.append(accuracy_score(ya[te], pred))
                    cv_f1.append(precision_recall_fscore_support(ya[te], pred, average="macro", zero_division=0)[2])
            m = IntentModel(name)
            m.train(Xs, ys, save=False)
            top1 = [m.predict(t, 1)[0][0] for t in Xt]
            hybrid_out = [m.predict_gated(t) for t in Xt]
            hyb = [h["intent"] for h in hybrid_out]
            s_model, per = prf(yt, top1, labels)
            s_hyb, per_h = prf(yt, hyb, labels)
            lat = []
            for t in Xt * 3:
                t0 = time.perf_counter(); m.predict_gated(t); lat.append((time.perf_counter() - t0) * 1000)
            # confidence gate analysis (hybrid output)
            ex, co, rj = [], [], []
            for (t, y), h in zip(TEST, hybrid_out):
                (ex if h["confidence"] >= config.CONF_EXECUTE else co if h["confidence"] >= config.CONF_CONFIRM else rj).append(h["intent"] == y)
            cm = {}
            for y, p in zip(yt, hyb):
                if y != p:
                    cm[f"{y} -> {p}"] = cm.get(f"{y} -> {p}", 0) + 1
            res["models"][name] = {
                "handwritten_model_only": s_model, "handwritten_hybrid_with_rules": s_hyb, "handwritten_per_intent_hybrid": per_h,
                "synthetic_cv5": {"accuracy_mean": round(float(np.mean(cv_acc)), 4) if cv_acc else None, "macro_f1_mean": round(float(np.mean(cv_f1)), 4) if cv_f1 else None,
                                  "note": "template-generated data: near-duplicates across folds make this optimistic"},
                "latency_ms": {"p50": pct(lat, 50), "p95": pct(lat, 95)},
                "confidence_gate": {"executed": {"n": len(ex), "accuracy": round(sum(ex) / len(ex), 3) if ex else None},
                                    "asked_to_confirm": {"n": len(co), "accuracy": round(sum(co) / len(co), 3) if co else None},
                                    "rejected": {"n": len(rj), "accuracy": round(sum(rj) / len(rj), 3) if rj else None}},
                "top_confusions": dict(sorted(cm.items(), key=lambda kv: -kv[1])[:8]),
            }
        except Exception as e:  # e.g. SetFit weights cannot be downloaded
            res["models"][name] = {"status": f"failed: {type(e).__name__}: {str(e)[:120]}"}
    done = {k: v for k, v in res["models"].items() if "handwritten_hybrid_with_rules" in v}
    res["best_on_handwritten"] = max(done, key=lambda k: done[k]["handwritten_hybrid_with_rules"]["macro_f1"]) if done else None
    return res


# ------------------------------------------------------------------ 2. entities
def _score_entities(gold):
    stats = {k: {"tp": 0, "fp": 0, "fn": 0} for k in ("amount", "category", "merchant")}
    errors, t_lat = [], []
    for text, a, c, m in gold:
        t0 = time.perf_counter(); r = entities.extract_all(text, TODAY); t_lat.append((time.perf_counter() - t0) * 1000)
        for k, g in (("amount", a), ("category", c), ("merchant", m)):
            p = r[k]
            if p == g:
                if p is not None: stats[k]["tp"] += 1
                continue
            if p is not None: stats[k]["fp"] += 1
            if g is not None: stats[k]["fn"] += 1
            errors.append({"text": text, "slot": k, "pred": p, "gold": g})
    out = {}
    for k, s in stats.items():
        P = s["tp"] / (s["tp"] + s["fp"]) if s["tp"] + s["fp"] else 0.0
        R = s["tp"] / (s["tp"] + s["fn"]) if s["tp"] + s["fn"] else 0.0
        out[k] = {"precision": round(P, 3), "recall": round(R, 3), "f1": round(2 * P * R / (P + R), 3) if P + R else 0.0, **s}
    tp = sum(s["tp"] for s in stats.values()); fp = sum(s["fp"] for s in stats.values()); fn = sum(s["fn"] for s in stats.values())
    P, R = tp / (tp + fp), tp / (tp + fn)
    out["micro"] = {"precision": round(P, 3), "recall": round(R, 3), "f1": round(2 * P * R / (P + R), 3)}
    return {"n_sentences": len(gold), "scores": out, "latency_ms_p50": pct(t_lat, 50), "errors": errors}


def eval_entities():
    gl = entities.extract_gliner("spent RM5 on lunch")
    return {"method": "regex + bilingual lexicon (rules)",
            "development_set": {**_score_entities(ENT_GOLD), "note": "The lexicon was fixed using the failures on THIS set, so the score is a development score (optimistic)."},
            "blind_set": {**_score_entities(ENT_BLIND), "note": "Written after tuning and never used for tuning. This is the honest estimate; failures are known gaps."},
            "gliner": "not run (package 'gliner' not installed or weights unavailable)" if gl is None else "installed (comparison not automated)"}


# ------------------------------------------------------------------ 3. calculation accuracy
def fresh_db():
    path = str(Path(tempfile.mkdtemp(prefix="sbcalc_")) / "x.db")
    config.DB_PATH = path
    dbm.init_db(path)
    return dbm.connect(path)


def eval_calculations(n=300, seed=3):
    from app.security import create_user
    from app.services import groups, ledger, periods
    rnd = random.Random(seed)
    c = fresh_db()
    ok_burn = ok_afford = ok_split = 0
    for i in range(n):
        uid = create_user(c, f"calc{i}", f"calc{i}@x.my", "Passw0rd1", "student", f"c{i}")
        ob = round(rnd.uniform(-50, 800), 2)
        nxt = TODAY + timedelta(days=rnd.randint(1, 30))
        c.execute("UPDATE user_profiles SET opening_balance=?, next_allowance_date=?, monthly_allowance=400 WHERE user_id=?", (ob, nxt.isoformat(), uid))
        inc = exp = 0.0
        for _ in range(rnd.randint(0, 12)):
            a = round(rnd.uniform(1, 90), 2); exp += a
            ledger.add_expense(c, uid, a, rnd.choice(config.CATEGORIES), None, None, TODAY - timedelta(days=rnd.randint(0, 20)), today=TODAY)
        for _ in range(rnd.randint(0, 3)):
            a = round(rnd.uniform(50, 400), 2); inc += a
            ledger.add_income(c, uid, a, "allowance", TODAY - timedelta(days=rnd.randint(0, 20)), today=TODAY)
        bal = round(ob + inc - exp, 2)
        days = max((nxt - TODAY).days, 1)
        exp_safe = round(bal / days, 2) if bal > 0 else 0.0
        b = periods.burn_rate(c, uid, TODAY)
        ok_burn += int(abs(b["balance"] - bal) < 0.011 and b["days_remaining"] == days and abs(b["safe_daily_limit"] - exp_safe) < 0.011)
        amt = round(rnd.uniform(1, 200), 2)
        r = periods.afford(c, uid, amt, TODAY)
        after = round(bal - amt, 2)
        spent_today = b["spent_today"]
        verdict = "no" if after < 0 else ("yes" if spent_today + amt <= exp_safe + 1e-9 else "stretch")
        ok_afford += int(r["verdict"] == verdict and abs(r["balance_after"] - after) < 0.011)
    for _ in range(n):
        total = round(rnd.uniform(1, 500), 2); k = rnd.randint(2, 8)
        parts = groups.split_equal(int(round(total * 100)), list(range(k)))
        ok_split += int(sum(parts.values()) == int(round(total * 100)) and max(parts.values()) - min(parts.values()) <= 1)
    c.close()
    return {"scenarios": n, "burn_rate_correct": ok_burn, "affordability_correct": ok_afford, "equal_split_sums_exact": ok_split,
            "accuracy": round((ok_burn + ok_afford + ok_split) / (3 * n), 4),
            "note": "Checked against an independent recomputation from raw rows (simulated ledgers). Verifies the arithmetic, not forecasting skill."}


# ------------------------------------------------------------------ 4. FAQ retrieval
def eval_faq():
    from app.services.knowledge import faq_index
    idx = faq_index()
    top1 = top3 = 0
    from sklearn.metrics.pairwise import cosine_similarity
    for q, g in FAQ_GOLD:
        sims = cosine_similarity(idx.vec.transform([q.lower()]), idx.mat)[0]
        order = list(np.argsort(-sims))
        top1 += int(order[0] == g); top3 += int(g in order[:3])
    return {"queries": len(FAQ_GOLD), "top1_accuracy": round(top1 / len(FAQ_GOLD), 3), "top3_accuracy": round(top3 / len(FAQ_GOLD), 3), "method": "TF-IDF (1-2 grams) cosine similarity"}


# ------------------------------------------------------------------ 5. anomaly detection (synthetic, planted outliers)
def eval_anomaly(users=30, seed=5):
    from app.security import create_user
    from app.services import analytics, ledger
    rnd = random.Random(seed)
    c = fresh_db()
    tp = fp = fn = 0
    tp_z = fp_z = fn_z = 0
    for u in range(users):
        uid = create_user(c, f"an{u}", f"an{u}@x.my", "Passw0rd1", "student", f"a{u}")
        planted = set()
        rows = []
        for d in range(100):
            for _ in range(rnd.choice([1, 2, 2, 3])):
                cat = rnd.choices(["food", "transport", "study", "entertainment"], [6, 2, 1, 1])[0]
                base = {"food": 8, "transport": 10, "study": 12, "entertainment": 20}[cat]
                amt = round(max(1, rnd.lognormvariate(math.log(base), 0.3)), 2)
                out = rnd.random() < 0.02
                if out: amt = round(amt * rnd.uniform(5, 9), 2)
                t = ledger.add_expense(c, uid, amt, cat, None, None, TODAY - timedelta(days=99 - d), today=TODAY)
                rows.append((t["id"], cat, amt))
                if out: planted.add(t["id"])
        det = {i["id"] for i in analytics.unusual_spending(c, uid, TODAY, days=120)["items"]}
        tp += len(det & planted); fp += len(det - planted); fn += len(planted - det)
        by = {}
        for i, cat, a in rows: by.setdefault(cat, []).append((i, a))
        zdet = set()
        for cat, rs in by.items():
            vals = [a for _, a in rs]
            for i, a in rs:
                z, med = analytics.robust_z(a, vals)
                if z > 3.5 and a > 1.5 * med: zdet.add(i)
        tp_z += len(zdet & planted); fp_z += len(zdet - planted); fn_z += len(planted - zdet)
    f = lambda tp, fp, fn: {"precision": round(tp / (tp + fp), 3) if tp + fp else 0, "recall": round(tp / (tp + fn), 3) if tp + fn else 0,
                            "f1": round(2 * tp / (2 * tp + fp + fn), 3) if tp else 0, "tp": tp, "fp": fp, "fn": fn}
    c.close()
    return {"data": "synthetic ledgers with ~2% planted outliers (x5-9 amount)", "users": users,
            "isolation_forest_top8": f(tp, fp, fn), "robust_zscore_baseline": f(tp_z, fp_z, fn_z),
            "note": "Isolation Forest output is capped at the 8 most unusual items per user (what the UI shows), which limits recall. On this simulation the simple per-category robust z-score is BETTER, because the planted outliers are exactly what it models; Isolation Forest is kept for >=30 transactions because it can combine amount, category and weekday, but this result does not prove it is better on real data."}


# ------------------------------------------------------------------ 6. forecast backtest (synthetic demo ledgers)
def eval_forecast():
    from app import seed_demo
    from app.services import analytics, ledger
    c = fresh_db(); c.close()
    seed_demo.seed(days=90, n_students=12, today=TODAY, force=True)
    c = dbm.connect()
    uids = [r[0] for r in c.execute("SELECT id FROM users WHERE role='student'")]
    err_model, err_naive, n = [], [], 0
    for uid in uids:
        for back in (14, 21, 28):
            cut = TODAY - timedelta(days=back)
            fc = analytics.forecast(c, uid, cut)
            if not fc.get("enough_data"):
                continue
            actual = np.mean(ledger.daily_expenses(c, uid, cut + timedelta(days=1), cut + timedelta(days=14)))
            naive = np.mean(ledger.daily_expenses(c, uid, cut - timedelta(days=13), cut))
            err_model.append(abs(fc["daily_rate"] - actual)); err_naive.append(abs(naive - actual)); n += 1
    c.close()
    return {"data": "synthetic demo ledgers (seed_demo)", "backtests": n, "mae_daily_rate_ewma_blend_rm": round(float(np.mean(err_model)), 2),
            "mae_naive_14d_mean_rm": round(float(np.mean(err_naive)), 2),
            "note": "Next-14-day daily spend vs. forecast made 14/21/28 days earlier. Simulated spending is noisy and stationary, so differences are small."}


# ------------------------------------------------------------------ 7. end-to-end chat latency
def eval_chat_latency():
    from app.security import create_user
    from app.services.chat import ChatService
    c = fresh_db()
    uid = create_user(c, "lat", "lat@x.my", "Passw0rd1", "student", "L")
    c.execute("UPDATE user_profiles SET opening_balance=300, next_allowance_date=? WHERE user_id=?", ((TODAY + timedelta(days=10)).isoformat(), uid)); c.commit()
    user = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    svc = ChatService(); lat = []
    for t, _ in TEST:
        t0 = time.perf_counter(); svc.handle(c, user, t, TODAY); lat.append((time.perf_counter() - t0) * 1000)
    c.close()
    return {"n": len(lat), "p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95), "backend": config.INTENT_BACKEND}


def md(rep):
    L = ["# StudentBudget – evaluation report", "", f"Generated {rep['generated']} · intent backend in app: `{config.INTENT_BACKEND}`", "",
         "> **How to read this.** *Hand-written held-out* = sentences a human wrote independently of the training templates (not real-user logs). "
         "*Synthetic* = template-generated or simulated data. They are reported separately and never mixed. "
         "SetFit/GLiNER are only evaluated when installed and their weights can be downloaded.", ""]
    it = rep["intents"]
    L += ["## 1. Intent classification", f"Training: {it['n_train_synthetic']} synthetic utterances, {it['intents']} intents. Test: {it['n_test_handwritten']} hand-written held-out sentences.", "",
          "| Model | Accuracy (hand-written, model only) | Accuracy (hybrid + rules) | Macro P | Macro R | Macro F1 | Synthetic 5-fold acc | p50 / p95 latency |", "|---|---|---|---|---|---|---|---|"]
    for n, m in it["models"].items():
        if "handwritten_model_only" not in m:
            L.append(f"| {n} | {m['status']} | | | | | | |"); continue
        h, o = m["handwritten_hybrid_with_rules"], m["handwritten_model_only"]
        L.append(f"| {n} | {o['accuracy']} | **{h['accuracy']}** | {h['macro_precision']} | {h['macro_recall']} | {h['macro_f1']} | {m['synthetic_cv5']['accuracy_mean']} | {m['latency_ms']['p50']} / {m['latency_ms']['p95']} ms |")
    L += ["", f"Best on hand-written set: **{it['best_on_handwritten']}**.", ""]
    for n, m in it["models"].items():
        if "confidence_gate" in m:
            g = m["confidence_gate"]
            L += [f"**{n} – confidence gate (hand-written set):** executed {g['executed']['n']} (acc {g['executed']['accuracy']}), asked to confirm {g['asked_to_confirm']['n']} (acc {g['asked_to_confirm']['accuracy']}), rejected {g['rejected']['n']}.",
                  f"Top confusions: {m['top_confusions']}", ""]
    e = rep["entities"]
    L += ["## 2. Entity extraction", f"Method: {e['method']}.", ""]
    for key, title in (("blind_set", "Blind set (honest estimate)"), ("development_set", "Development set (used to fix the lexicon – optimistic)")):
        d = e[key]
        L += [f"**{title}** – {d['n_sentences']} sentences · p50 {d['latency_ms_p50']} ms. {d['note']}", "", "| Entity | Precision | Recall | F1 |", "|---|---|---|---|"]
        for k in ("amount", "category", "merchant", "micro"):
            s = d["scores"][k]; L.append(f"| {k} | {s['precision']} | {s['recall']} | {s['f1']} |")
        if d["errors"]:
            L += ["", "Errors:", *[f"- `{x['text']}` – {x['slot']}: predicted {x['pred']}, gold {x['gold']}" for x in d["errors"][:10]]]
        L.append("")
    L += [f"GLiNER: {e['gliner']}", ""]
    c = rep["calculations"]
    L += ["## 3. Calculation accuracy (backend arithmetic)", f"{c['scenarios']} simulated scenarios → burn rate {c['burn_rate_correct']}/{c['scenarios']}, affordability {c['affordability_correct']}/{c['scenarios']}, equal splits exact {c['equal_split_sums_exact']}/{c['scenarios']} (overall {c['accuracy']}). {c['note']}", ""]
    f = rep["faq"]
    L += ["## 4. FAQ retrieval", f"{f['queries']} hand-written queries: top-1 {f['top1_accuracy']}, top-3 {f['top3_accuracy']} ({f['method']}).", ""]
    a = rep["anomaly"]
    L += ["## 5. Anomaly detection (synthetic)", f"{a['data']}.", "", "| Method | Precision | Recall | F1 |", "|---|---|---|---|"]
    for k, n in (("isolation_forest_top8", "Isolation Forest (production)"), ("robust_zscore_baseline", "Robust z-score (baseline)")):
        s = a[k]; L.append(f"| {n} | {s['precision']} | {s['recall']} | {s['f1']} |")
    L += ["", a["note"], ""]
    fo = rep["forecast"]
    L += ["## 6. Spending forecast backtest (synthetic)", f"{fo['backtests']} backtests · MAE of EWMA-blend daily rate **RM{fo['mae_daily_rate_ewma_blend_rm']}** vs naive 14-day mean **RM{fo['mae_naive_14d_mean_rm']}**. {fo['note']}", ""]
    ch = rep["chat_latency"]
    L += ["## 7. End-to-end chatbot latency", f"{ch['n']} messages through the full pipeline (NLU + DB + reply): p50 {ch['p50_ms']} ms, p95 {ch['p95_ms']} ms.", ""]
    return "\n".join(L)


def main():
    from datetime import datetime
    rep = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M")}
    for name, fn in (("intents", eval_intents), ("entities", eval_entities), ("calculations", eval_calculations), ("faq", eval_faq),
                     ("anomaly", eval_anomaly), ("forecast", eval_forecast), ("chat_latency", eval_chat_latency)):
        t0 = time.time(); print(f"[{name}] ...", end=" ", flush=True)
        rep[name] = fn(); print(f"{time.time() - t0:.1f}s")
    rep["summary"] = {"best_intent_model": rep["intents"]["best_on_handwritten"],
                      "intent_models": {k: (v.get("handwritten_hybrid_with_rules") or v) for k, v in rep["intents"]["models"].items()},
                      "entity_micro_blind": rep["entities"]["blind_set"]["scores"]["micro"], "entity_micro_dev": rep["entities"]["development_set"]["scores"]["micro"], "calculation_accuracy": rep["calculations"]["accuracy"],
                      "faq_top1": rep["faq"]["top1_accuracy"], "chat_latency": rep["chat_latency"]}
    (OUT / "evaluation.json").write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    (OUT / "evaluation.md").write_text(md(rep), encoding="utf-8")
    print("Wrote reports/evaluation.md and reports/evaluation.json")


if __name__ == "__main__":
    main()
