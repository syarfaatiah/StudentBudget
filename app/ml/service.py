"""Glue between the ML modules and the ledger (everything the dashboard card needs)."""
from datetime import timedelta

import numpy as np

from app.ml import anomaly, forecast as F, profile, risk
from app.services import analytics, ledger, periods

CATS = ["food", "transport", "study", "utilities", "entertainment", "shopping", "health", "other"]


def forecast(c, uid, today):
    p = periods.get_profile(c, uid)
    nxt = periods.next_allowance_date(p, today)
    days = max((nxt - today).days - 1, 0)
    hist_days = 56
    start = today - timedelta(days=hist_days - 1)
    total = ledger.daily_expenses(c, uid, start, today)
    active = sum(1 for v in total if v > 0)
    if active < 7:
        return {"enough_data": False, "reason": "Add spending for at least 7 days to see this."}
    name, bt = F.best_model(total)
    proj, _, _ = F.project(total, days, name)
    cats = []
    for cat in CATS:
        rows = c.execute("SELECT date, SUM(amount) s FROM transactions WHERE user_id=? AND category=? AND date BETWEEN ? AND ? GROUP BY date",
                         (uid, cat, start.isoformat(), today.isoformat())).fetchall()
        if not rows:
            continue
        m = {r["date"]: r["s"] for r in rows}
        y = [m.get((start + timedelta(days=i)).isoformat(), 0.0) for i in range(hist_days)]
        pj, _, _ = F.project(y, days, name)
        cats.append({"category": cat, "projected": round(pj, 2), "last_14d": round(sum(y[-14:]), 2)})
    cats.sort(key=lambda r: -r["projected"])
    bal = ledger.ledger_balance(c, uid, today)
    return {"enough_data": True, "horizon_days": days, "next_allowance_date": nxt.isoformat(), "model": name,
            "model_selected_by": "rolling-origin backtest on your own history" if bt else "default blend (history < 28 days)",
            "backtest_mae_rm_per_7_days": {k: round(v, 2) for k, v in bt.items()},
            "projected_spend": round(proj, 2), "balance": bal, "projected_balance_at_allowance": round(bal - proj, 2), "by_category": cats[:6],
            "chronos": "available" if F.chronos_available() else "not installed (optional)"}


def anomalies(c, uid, today):
    base = analytics.unusual_spending(c, uid, today)
    rows = c.execute("SELECT id, date, merchant, amount, category FROM transactions WHERE user_id=? AND date>=? AND merchant IS NOT NULL ORDER BY date",
                     (uid, (today - timedelta(days=60)).isoformat())).fetchall()
    seen, dups = {}, []
    for r in rows:
        k = (r["merchant"].lower(), round(r["amount"], 2))
        for pid, pdate in seen.get(k, []):
            if abs((np.datetime64(r["date"]) - np.datetime64(pdate)).astype(int)) <= 1:
                dups.append({"id": r["id"], "date": r["date"], "merchant": r["merchant"], "amount": r["amount"], "duplicate_of": pid})
        seen.setdefault(k, []).append((r["id"], r["date"]))
    return {"outliers": base, "possible_duplicates": dups[:8]}


def summary(c, uid, today, lang="en"):
    return {"risk": risk.assess(c, uid, today), "forecast": forecast(c, uid, today), "profile": profile.assess(c, uid, today, lang),
            "anomalies": anomalies(c, uid, today)}
