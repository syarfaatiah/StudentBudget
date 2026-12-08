"""Features 3 and 5 - 'when will my money run out?' and early-warning risk.

* bootstrap(): user-specific Monte-Carlo. Re-samples the user's OWN last-28-day daily spending (weekday/weekend aware)
  to simulate the days left until the next allowance -> P(run out), run-out day, p10/p50/p90 end balance. Needs no training.
* RiskClassifier: logistic-regression classifier (it scored the same as gradient boosting in scripts/evaluate_ml.py, so the simpler, explainable one is used) trained on a SYNTHETIC cohort (app.ml.synth) to predict, from the spending
  so far in a cycle, whether the student will run out before the next allowance. Reported as an early-warning score,
  labelled synthetic: it is not validated on real students (none exist yet).
The two are shown together; if they disagree the user-specific bootstrap is the more trustworthy one."""
from datetime import timedelta

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.ml import synth

CYCLE = 30
MIN_DAYS = 7


def features(y, balance, allowance, days_left):
    y = np.asarray(y, float)
    mean = float(y.mean())
    last7 = float(y[-7:].mean())
    x = np.arange(len(y[-14:]))
    slope = float(np.polyfit(x, y[-14:], 1)[0]) if len(x) > 2 else 0.0
    wk = y[[i for i in range(len(y)) if (len(y) - 1 - i) % 7 in (0, 1)]]
    cover = min(max(balance, 0) / (mean * max(days_left, 1) + 1e-6), 5.0)
    return [balance / max(allowance, 1), mean / max(allowance / 30, 1), last7 / max(mean, 1e-6), slope / max(mean, 1e-6),
            float(y.std() / max(mean, 1e-6)), cover, days_left / CYCLE, float(wk.mean() / max(mean, 1e-6)) if len(wk) else 1.0]


def make_training(n=1500, seed=33):
    rng = np.random.default_rng(seed)
    X, y, groups = [], [], []
    for gi, s in enumerate(synth.cohort(n, seed=seed)):
        ro = synth.ran_out(s)
        label = int(ro is not None)
        for t in (7, 10, 14, 18, 21):
            if ro is not None and ro < t:
                continue
            bal = s["opening"] - sum(s["daily"][:t])
            X.append(features(s["daily"][:t], bal, s["allowance"], CYCLE - t)); y.append(label); groups.append(gi)
    return np.array(X), np.array(y), np.array(groups)


class RiskClassifier:
    def __init__(self):
        X, y, _ = make_training()
        self.clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)).fit(X, y)

    def proba(self, y, balance, allowance, days_left):
        return float(self.clf.predict_proba([features(y, balance, allowance, days_left)])[0, 1])


_CLF = None


def classifier():
    global _CLF
    if _CLF is None:
        _CLF = RiskClassifier()
    return _CLF


def bootstrap(y, start_weekday, balance, days_left, n=2000, seed=7):
    """Simulate `days_left` future days. start_weekday = weekday() of the first simulated day."""
    rng = np.random.default_rng(seed)
    y = np.asarray(y[-28:], float)
    n_hist = len(y)
    # weekday of each historical day, assuming the last element is the day before start_weekday
    hist_dow = np.array([(start_weekday - n_hist + i) % 7 for i in range(n_hist)])
    wk, we = y[hist_dow < 5], y[hist_dow >= 5]
    if len(we) < 2:
        we = y
    if len(wk) < 2:
        wk = y
    bal = np.full(n, float(balance))
    out_day = np.full(n, -1)
    for d in range(days_left):
        pool = we if (start_weekday + d) % 7 >= 5 else wk
        bal = bal - rng.choice(pool, size=n)
        newly = (bal < 0) & (out_day < 0)
        out_day[newly] = d + 1
    p_out = float((out_day >= 0).mean())
    ran = out_day[out_day >= 0]
    return {"p_run_out": round(p_out, 3), "median_run_out_day": int(np.median(ran)) if len(ran) else None,
            "end_balance_p10": round(float(np.percentile(bal, 10)), 2), "end_balance_p50": round(float(np.percentile(bal, 50)), 2),
            "end_balance_p90": round(float(np.percentile(bal, 90)), 2)}


def level(p):
    return "high" if p >= 0.6 else "medium" if p >= 0.3 else "low"


def assess(c, uid, today):
    from app.services import ledger, periods
    p = periods.get_profile(c, uid)
    nxt = periods.next_allowance_date(p, today)
    days_left = max((nxt - today).days, 1)
    y = ledger.daily_expenses(c, uid, today - timedelta(days=27), today)
    active = sum(1 for v in y if v > 0)
    bal = ledger.ledger_balance(c, uid, today)
    base = {"synthetic_model": True, "days_left": days_left, "balance": bal, "next_allowance_date": nxt.isoformat()}
    if active < MIN_DAYS:
        return {**base, "enough_data": False, "reason": f"Add spending for at least {MIN_DAYS} days to see this."}
    start_wd = (today + timedelta(days=1)).weekday()
    bs = bootstrap(y, start_wd, bal, days_left - 1 if days_left > 1 else 1)
    allowance = float(p["monthly_allowance"] or 0) or max(bal, 500)
    ml = classifier().proba(y[-21:], bal, allowance, days_left)
    run_out_date = (today + timedelta(days=bs["median_run_out_day"])).isoformat() if bs["median_run_out_day"] else None
    return {**base, "enough_data": True, "bootstrap": bs, "bootstrap_level": level(bs["p_run_out"]), "run_out_date_if_it_happens": run_out_date,
            "ml_early_warning": round(ml, 3), "ml_level": level(ml)}
