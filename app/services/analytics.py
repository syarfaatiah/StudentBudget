"""Analytics, forecasting, anomaly detection, saving suggestions and rule-based coaching.

Every number is computed from the student's real ledger rows. Insights are only produced when there is
enough data (see MIN_* constants) and predictions are always labelled as estimates.
"""
import math
import statistics
from datetime import date, timedelta

import numpy as np

from app.services import ledger, periods

MIN_SPEND_DAYS = 3        # days with spending in the last 14 before a forecast is shown
MIN_TX_FOR_INSIGHTS = 8   # transactions in the data window before coaching insights are shown
MIN_TX_IF = 30            # transactions before Isolation Forest is used


def week_start(today: date):
    return today - timedelta(days=today.weekday())


# ---------------------------------------------------------------- forecast
def ewma(values, alpha=0.3):
    if not values:
        return 0.0
    s = values[0]
    for v in values[1:]:
        s = alpha * v + (1 - alpha) * s
    return s


def forecast(c, uid, today: date):
    """Estimated balance on the next allowance date.

    daily rate = 0.6 * EWMA(last 14 days) + 0.4 * mean(last 14 days); uncertainty band from the std-dev of daily spend.
    Returns {'enough_data': False, ...} until MIN_SPEND_DAYS days of spending exist.
    """
    p = periods.get_profile(c, uid)
    balance = ledger.ledger_balance(c, uid, today)
    nxt = periods.next_allowance_date(p, today)
    horizon = max((nxt - today).days - 1, 0)  # days still to come after today
    recent = ledger.daily_expenses(c, uid, today - timedelta(days=13), today)
    active = sum(1 for v in recent if v > 0)
    base = {"is_estimate": True, "balance": balance, "next_allowance_date": nxt.isoformat(), "horizon_days": horizon}
    if active < MIN_SPEND_DAYS:
        return {**base, "enough_data": False, "reason": f"Need spending on at least {MIN_SPEND_DAYS} days to estimate."}
    rate = 0.6 * ewma(recent) + 0.4 * (sum(recent) / len(recent))
    sd = statistics.pstdev(recent) if len(recent) > 1 else 0.0
    proj_spend = rate * horizon
    band = sd * math.sqrt(max(horizon, 1))
    end_balance = balance - proj_spend
    runway = balance / rate if rate > 0 else None
    return {
        **base, "enough_data": True,
        "daily_rate": round(rate, 2),
        "projected_spend": round(proj_spend, 2),
        "projected_balance_at_allowance": round(end_balance, 2),
        "best_case": round(balance - max(proj_spend - band, 0), 2),
        "worst_case": round(balance - (proj_spend + band), 2),
        "runway_days": None if runway is None else round(max(runway, 0), 1),
        "run_out_date": None if runway is None or runway > horizon + 1 else (today + timedelta(days=int(max(runway, 0)))).isoformat(),
    }


def risk_level(fc):
    """low / medium / high from the forecast. Rule-based so it can be explained to the user."""
    if not fc or not fc.get("enough_data"):
        return "unknown"
    end_bal = fc["projected_balance_at_allowance"]
    if fc["balance"] <= 0 or end_bal < 0:
        return "high"
    if fc.get("worst_case", 1) < 0 or end_bal < 0.15 * max(fc["balance"], 1):
        return "medium"
    return "low"


# ---------------------------------------------------------------- aggregates for charts
def weekly_totals(c, uid, today: date, n=8):
    out = []
    ws = week_start(today)
    for k in range(n - 1, -1, -1):
        s = ws - timedelta(days=7 * k)
        e = min(s + timedelta(days=6), today)
        _, spent, _ = ledger.totals(c, uid, s, e)
        out.append({"label": s.strftime("%d %b"), "start": s.isoformat(), "spent": spent})
    return out


def period_totals(c, uid, today: date, n=6):
    """Spending per budget period for the last n periods (oldest first)."""
    p = periods.get_profile(c, uid)
    start, end = periods.period_bounds(today, p["period_start_day"])
    out = []
    for _ in range(n):
        inc, spent, by_cat = ledger.totals(c, uid, start, min(end, today))
        out.append({"label": start.strftime("%b %Y"), "start": start.isoformat(), "spent": spent, "income": inc, "by_category": by_cat})
        start, end = periods.previous_period(start, p["period_start_day"])
    return list(reversed(out))


def category_frequency(c, uid, start: date, end: date):
    rows = c.execute("SELECT category, COUNT(*) n, SUM(amount) s FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? GROUP BY category ORDER BY n DESC",
                     (uid, start.isoformat(), end.isoformat())).fetchall()
    return [{"category": r["category"], "count": r["n"], "total": round(r["s"], 2)} for r in rows]


def trend_comparison(c, uid, today: date):
    """Current period so far vs the previous period over the SAME number of elapsed days (fair comparison)."""
    p = periods.get_profile(c, uid)
    start, _ = periods.period_bounds(today, p["period_start_day"])
    elapsed = (today - start).days
    pstart, _pend = periods.previous_period(start, p["period_start_day"])
    pend = pstart + timedelta(days=elapsed)
    _, cur_total, cur = ledger.totals(c, uid, start, today)
    _, prev_total, prev = ledger.totals(c, uid, pstart, pend)
    rows = []
    for cat in sorted(set(cur) | set(prev)):
        a, b = cur.get(cat, 0.0), prev.get(cat, 0.0)
        rows.append({"category": cat, "current": a, "previous": b, "change": round(a - b, 2),
                     "change_pct": round((a - b) / b * 100, 1) if b > 0 else None})
    return {"elapsed_days": elapsed + 1, "current_total": cur_total, "previous_total": prev_total,
            "change_pct": round((cur_total - prev_total) / prev_total * 100, 1) if prev_total > 0 else None,
            "categories": sorted(rows, key=lambda r: -abs(r["change"]))}


# ---------------------------------------------------------------- anomalies
def robust_z(x, history):
    med = statistics.median(history)
    mad = statistics.median([abs(h - med) for h in history])
    if mad == 0:
        mad = (sum(abs(h - med) for h in history) / len(history)) or 1e-9
    return 0.6745 * (x - med) / mad, med


def check_new_expense(c, uid, category, amount, today: date):
    """Flag one new expense that is unusually large for its category (robust z-score, last 90 days)."""
    rows = c.execute("SELECT amount FROM transactions WHERE user_id=? AND category=? AND date>=?",
                     (uid, category, (today - timedelta(days=90)).isoformat())).fetchall()
    hist = [r["amount"] for r in rows]
    if len(hist) < 6:
        return None
    z, med = robust_z(amount, hist)
    if z > 3.5 and amount > 1.5 * med:
        return {"z": round(z, 1), "usual": round(med, 2), "times": round(amount / med, 1)}
    return None


def unusual_spending(c, uid, today: date, days=120):
    """Batch anomaly view. Isolation Forest when >= MIN_TX_IF transactions, robust z-score otherwise."""
    rows = c.execute("SELECT id, date, category, amount, description, merchant FROM transactions WHERE user_id=? AND date>=? ORDER BY date",
                     (uid, (today - timedelta(days=days)).isoformat())).fetchall()
    if len(rows) < MIN_TX_FOR_INSIGHTS:
        return {"method": None, "items": [], "enough_data": False}
    if len(rows) >= MIN_TX_IF:
        from sklearn.ensemble import IsolationForest
        cats = sorted({r["category"] for r in rows})
        # key feature: how large the amount is compared with the usual amount IN ITS OWN CATEGORY (RM12 is normal for study, odd for transport)
        med = {k: float(np.median([r["amount"] for r in rows if r["category"] == k])) for k in cats}
        X = np.array([[math.log1p(r["amount"]), math.log(r["amount"] / max(med[r["category"]], 0.5)), date.fromisoformat(r["date"]).weekday()]
                      + [1.0 if r["category"] == k else 0.0 for k in cats] for r in rows])
        iso = IsolationForest(n_estimators=200, contamination=0.03, random_state=0).fit(X)
        pred, score = iso.predict(X), -iso.score_samples(X)
        items = [{"id": r["id"], "date": r["date"], "category": r["category"], "amount": r["amount"], "description": r["description"] or r["merchant"], "score": round(float(s), 3)}
                 for r, p, s in zip(rows, pred, score) if p == -1]
        return {"method": "isolation_forest", "items": sorted(items, key=lambda d: -d["score"])[:8], "enough_data": True}
    items = []
    by_cat = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r)
    for cat, rs in by_cat.items():
        if len(rs) < 4:
            continue
        hist = [r["amount"] for r in rs]
        for r in rs:
            z, med = robust_z(r["amount"], hist)
            if z > 3.5 and r["amount"] > 1.5 * med:
                items.append({"id": r["id"], "date": r["date"], "category": cat, "amount": r["amount"], "description": r["description"] or r["merchant"], "score": round(z, 2)})
    return {"method": "robust_zscore", "items": sorted(items, key=lambda d: -d["score"])[:8], "enough_data": True}


# ---------------------------------------------------------------- saving suggestions (from actual history)
SAVING_GROUPS = {
    "outside drinks": ("food", "kopi coffee teh tea bubble boba milo minum starbucks zus tealive air"),
    "e-hailing rides": ("transport", "grab bolt ride"),
    "snacks & fast food": ("food", "snack kfc mcd mcdonald burger pizza"),
}


def _matches(text, words):
    t = (text or "").lower()
    return any(w in t.replace(",", " ").split() or w in t for w in words)


def saving_suggestions(c, uid, today: date, days=30, min_count=4):
    """'If you cut X by N times per week you could save about RM Y per month' - only from real repeated purchases."""
    rows = c.execute("SELECT amount, description, merchant, category FROM transactions WHERE user_id=? AND date>=?",
                     (uid, (today - timedelta(days=days - 1)).isoformat())).fetchall()
    weeks = days / 7
    out = []
    for label, (cat, words) in SAVING_GROUPS.items():
        words = words.split()
        hits = [r["amount"] for r in rows if r["category"] == cat and _matches(f"{r['description'] or ''} {r['merchant'] or ''}", words)]
        if len(hits) < min_count:
            continue
        avg, per_week = sum(hits) / len(hits), len(hits) / weeks
        cut = min(3, max(1, int(per_week)))
        monthly = round(cut * avg * (30 / 7), 2)
        out.append({"group": label, "category": cat, "purchases": len(hits), "avg_price": round(avg, 2), "per_week": round(per_week, 1),
                    "cut_per_week": cut, "monthly_saving": monthly,
                    "text": f"If you reduce {label} by {cut} time{'s' if cut > 1 else ''} per week (you now average {per_week:.1f}/week at about RM{avg:.2f} each), you could save approximately RM{monthly:,.2f} per month."})
    return sorted(out, key=lambda d: -d["monthly_saving"])


def what_if_category(c, uid, today: date, category, percent=None, times_per_week=None):
    """Monthly saving estimate for cutting a category by a % or by N purchases/week (based on the last 30 days)."""
    rows = c.execute("SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM transactions WHERE user_id=? AND category=? AND date>=?",
                     (uid, category, (today - timedelta(days=29)).isoformat())).fetchone()
    if rows["n"] == 0:
        return None
    month_spend = rows["s"] * (30 / 30)
    avg = rows["s"] / rows["n"]
    saving = month_spend * percent / 100 if percent else avg * times_per_week * (30 / 7)
    return {"category": category, "last30_spend": round(month_spend, 2), "avg_purchase": round(avg, 2), "monthly_saving": round(saving, 2)}


# ---------------------------------------------------------------- coaching insights
NEEDS = {"food", "transport", "study", "utilities", "health", "rent"}
WANTS = {"entertainment", "shopping"}


def _money_management_insights(c, uid, today, start, bm):
    """How-to-manage-money layer: 50/30/20 check, saving rate, debt load, peer comparison.
    All numbers come from the user's own ledger; the text is templated so it is explainable."""
    from app.services import peer
    out = []
    income, spent, by_cat = ledger.totals(c, uid, start, today)
    income = income or (periods.get_profile(c, uid)["monthly_allowance"] or 0)  # fall back to the stated allowance
    if income <= 0 or spent <= 0:
        return out
    needs = sum(v for k, v in by_cat.items() if k in NEEDS)
    wants = sum(v for k, v in by_cat.items() if k in WANTS)
    saved = max(income - spent, 0) + by_cat.get("saving", 0)
    n_p, w_p, s_p = needs / income * 100, wants / income * 100, saved / income * 100
    if w_p > 30:
        out.append({"type": "rule_503020", "severity": "warn", "facts": {"wants_pct": round(w_p, 1)},
                    "text": (f"Kehendak (hiburan/membeli-belah) ialah {w_p:.0f}% pendapatan, lebih tinggi daripada panduan 30%. Cuba hadkan ke ~30%." if bm else
                             f"Wants (entertainment/shopping) are {w_p:.0f}% of your income, above the 30% guideline. Try capping them near 30%.")})
    if n_p > 60:
        out.append({"type": "rule_503020", "severity": "warn", "facts": {"needs_pct": round(n_p, 1)},
                    "text": (f"Keperluan ialah {n_p:.0f}% pendapatan (panduan pelajar ~60%). Semak langganan, makan luar dan kos tetap." if bm else
                             f"Needs take {n_p:.0f}% of your income (student guideline ~60%). Review subscriptions, eating out and fixed costs.")})
    if s_p < 10:
        out.append({"type": "saving_rate", "severity": "warn", "facts": {"saving_pct": round(s_p, 1)},
                    "text": (f"Kadar simpanan kamu {s_p:.0f}% bulan ini. Sasaran mudah: 10%, iaitu asingkan RM{income * 0.1:.0f} sebaik elaun masuk." if bm else
                             f"Your saving rate is {s_p:.0f}% this period. A simple target is 10%: set aside RM{income * 0.1:.0f} the day your allowance arrives.")})
    elif s_p >= 20:
        out.append({"type": "saving_rate", "severity": "good", "facts": {"saving_pct": round(s_p, 1)},
                    "text": (f"Bagus! Kadar simpanan {s_p:.0f}%. Pastikan dana kecemasan (belanja asas 1 bulan) ada dahulu." if bm else
                             f"Nice, you are saving {s_p:.0f}%. Make sure a one-month emergency fund comes first.")})
    try:
        owed = c.execute("SELECT COALESCE(SUM(amount-paid),0) s FROM debts WHERE user_id=? AND direction='owe' AND settled_at IS NULL", (uid,)).fetchone()["s"]
    except Exception:
        owed = 0
    if owed > 0:
        out.append({"type": "debt", "severity": "warn" if owed > 0.3 * income else "info", "facts": {"owed": round(owed, 2)},
                    "text": (f"Kamu masih berhutang RM{owed:.2f}. Bayar hutang kecil dahulu supaya beban cepat berkurang." if bm else
                             f"You still owe RM{owed:.2f}. Clear the smallest debts first so the load shrinks quickly.")})
    cmp = peer.compare(by_cat)
    if cmp and cmp["rows"]:
        r = cmp["rows"][0]
        if r["diff_pct"] >= 15:
            out.append({"type": "peer", "severity": "info", "facts": r,
                        "text": (f"{r['category']} ialah {r['you_pct']:.0f}% belanja kamu berbanding ~{r['peer_pct']:.0f}% purata data rujukan (data fiksyen, sekadar panduan)." if bm else
                                 f"{r['category']} is {r['you_pct']:.0f}% of your spending vs about {r['peer_pct']:.0f}% in the reference data (fictional, indicative only).")})
    return out


def coaching_insights(c, uid, today: date, lang="en"):
    """Rule-computed facts rendered as plain-language tips. Returns {'enough_data', 'insights': [...]}."""
    from app.services import budgets
    p = periods.get_profile(c, uid)
    start, end = periods.period_bounds(today, p["period_start_day"])
    n = c.execute("SELECT COUNT(*) n FROM transactions WHERE user_id=? AND date>=?", (uid, (today - timedelta(days=60)).isoformat())).fetchone()["n"]
    if n < MIN_TX_FOR_INSIGHTS:
        return {"enough_data": False, "insights": [], "reason": f"Log at least {MIN_TX_FOR_INSIGHTS} transactions to unlock personalised insights."}
    bm = lang == "bm"
    ins = []
    tc = trend_comparison(c, uid, today)
    if tc["elapsed_days"] >= 5:
        for r in tc["categories"][:6]:
            if r["change_pct"] is not None and r["change_pct"] >= 20 and r["change"] >= 15:
                ins.append({"type": "category_increase", "severity": "warn", "category": r["category"], "facts": r,
                            "text": (f"Perbelanjaan {r['category']} naik {r['change_pct']:.0f}% berbanding tempoh lepas (RM{r['previous']:.2f} → RM{r['current']:.2f} pada hari yang sama)." if bm else
                                     f"Your {r['category']} spending is up {r['change_pct']:.0f}% compared with last period (RM{r['previous']:.2f} → RM{r['current']:.2f} at the same point).")})
    # projected breach of a category limit if the current pace continues
    st = budgets.status(c, uid, today)
    elapsed = max((today - start).days + 1, 1)
    length = (end - start).days + 1
    if elapsed >= 5:
        for k in st["categories"]:
            projected = k["spent"] / elapsed * length
            if k["spent"] > 0 and projected > k["limit"] * 1.05 and k["pct"] < 100:
                ins.append({"type": "projected_breach", "severity": "warn", "category": k["category"], "facts": {"projected": round(projected, 2), "limit": k["limit"]},
                            "text": (f"Kamu mungkin melebihi bajet {k['category']} jika corak ini diteruskan (anggaran RM{projected:.2f} berbanding had RM{k['limit']:.2f})." if bm else
                                     f"You may exceed your {k['category']} budget if this pattern continues (estimated RM{projected:.2f} vs limit RM{k['limit']:.2f}).")})
    fc = forecast(c, uid, today)
    lvl = risk_level(fc)
    if lvl in ("medium", "high"):
        ins.append({"type": "low_runway", "severity": "danger" if lvl == "high" else "warn", "facts": {"projected": fc["projected_balance_at_allowance"]},
                    "text": (f"Anggaran baki pada tarikh elaun: RM{fc['projected_balance_at_allowance']:.2f}. Pertimbangkan mengurangkan belanja tidak penting minggu ini." if bm else
                             f"Estimated balance on your allowance date: RM{fc['projected_balance_at_allowance']:.2f}. Consider reducing unnecessary spending this week.")})
    for s in saving_suggestions(c, uid, today)[:2]:
        ins.append({"type": "saving", "severity": "info", "facts": s, "text": s["text"]})
    ins.extend(_money_management_insights(c, uid, today, start, bm))
    if not ins:
        ins.append({"type": "ok", "severity": "good", "facts": {}, "text": "Tiada isu besar buat masa ini. Teruskan catat belanja!" if bm else "No major issues right now. Keep logging your spending!"})
    return {"enough_data": True, "insights": ins}
