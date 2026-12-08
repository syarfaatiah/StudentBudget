"""Dashboard insights: behavioural category tags, micro-leakage, explainable spending score, runway, what-if.

Everything is rule-based and computed from the student's own ledger so each number can be explained:
  * pace ratio  = actual / (monthly budget pro-rated to the window)
  * tag         = pace ratio + pattern (weekend share, many small purchases)
  * score       = 0.4 budget adherence + 0.3 impulse control + 0.3 essentials-vs-wants
  * runway      = ledger balance / 7-day average daily spend
Budgets come from the student's category limits; categories without a limit share what is left of the
monthly basis (total limit, else allowance) by default weights.
"""
from datetime import date, timedelta

from app import config
from app.services import budgets, ledger, periods

NEEDS = {"food", "transport", "study", "utilities", "health", "rent"}
SPEND_CATS = [c for c in config.CATEGORIES if c != "saving"]
DEFAULT_W = {"food": .30, "transport": .10, "study": .08, "utilities": .06, "entertainment": .07, "shopping": .08, "health": .04, "rent": .20, "other": .07}
SMALL = 10.0                       # a "small" purchase is under RM10
LEAK_MIN = {"daily": 2, "weekly": 4, "monthly": 7}
TF_LABEL = {"daily": "Today", "weekly": "Last 7 days", "monthly": "This period"}
PHASES = {"early": ("Start of month", .05), "mid": ("Mid-month", .10), "finals": ("Tight week", .15)}
TAGS = {"flow": "Steady", "leak": "Small buys add up", "surge": "Weekend jump", "velocity": "Too fast", "buffer": "On track"}


def _clamp(x, a, b):
    return max(a, min(b, x))


def _rm(x):
    return f"RM{x:,.0f}" if abs(x) >= 100 else f"RM{x:.2f}".replace(".00", "")


# ------------------------------------------------------------------ budgets & windows
def category_budgets(c, uid, today, prof, spent_to_date, elapsed, length):
    b = budgets.get_budget(c, uid, today, create=False)
    limits, total = {}, None
    if b:
        total = b["total_limit"]
        for r in c.execute("SELECT category, limit_amount FROM budget_categories WHERE budget_id=?", (b["id"],)):
            if r["category"] in SPEND_CATS:
                limits[r["category"]] = float(r["limit_amount"])
    basis, source = None, None
    for val, name in ((total, "budget"), (prof["monthly_allowance"], "allowance")):
        if val and float(val) > 0:
            basis, source = float(val), name
            break
    if basis is None and limits:
        basis, source = sum(limits.values()), "category limits"
    if basis is None:
        basis, source = max(spent_to_date / max(elapsed, 1) * length, 1.0), "estimated from your own spending"
    out = dict(limits)
    free = [k for k in SPEND_CATS if k not in limits and DEFAULT_W.get(k)]
    rest = max(basis - sum(limits.values()), 0)
    wsum = sum(DEFAULT_W[k] for k in free) or 1
    for k in free:
        out[k] = round(rest * DEFAULT_W[k] / wsum, 2)
    return out, basis, source


def _window(tf, today, p_start, length):
    if tf == "daily":
        return today, 1, 1 / 30
    if tf == "weekly":
        return today - timedelta(days=6), 7, 7 / 30
    elapsed = (today - p_start).days + 1
    return p_start, elapsed, elapsed / length


# ------------------------------------------------------------------ stats, tags, score
def _stats(rows, cats, bud, factor, today, days):
    st = {k: {"cat": k, "A": 0.0, "txs": [], "small_n": 0, "small_sum": 0.0, "wk": 0.0, "daily": [0.0] * days} for k in cats}
    for r in rows:
        s = st.get(r["category"])
        if not s:
            continue
        d = date.fromisoformat(r["date"])
        s["A"] += r["amount"]
        if r["amount"] < SMALL:
            s["small_n"] += 1
            s["small_sum"] += r["amount"]
        if d.weekday() >= 5:
            s["wk"] += r["amount"]
        i = days - 1 - (today - d).days
        if 0 <= i < days:
            s["daily"][i] += r["amount"]
    for k, s in st.items():
        s["budget"] = bud.get(k, 0.0)
        s["T"] = s["budget"] * factor
        s["r"] = s["A"] / s["T"] if s["T"] > 0 else (2.0 if s["A"] > 0 else 0.0)
        s["wk_share"] = s["wk"] / s["A"] if s["A"] else 0.0
    return st


def leak_info(s, tf, days):
    on = s["small_n"] >= LEAK_MIN[tf] and s["A"] > 0 and s["small_sum"] / s["A"] >= .2
    return {"on": on, "count": s["small_n"], "amount": round(s["small_sum"], 2), "per_month": round(s["small_sum"] / days * 30, 2)}


def tag_for(s, tf, today, days):
    lk = leak_info(s, tf, days)
    pace = round(s["r"] * 100)
    if s["A"] == 0:
        key, why = "buffer", f"Nothing spent yet."
    elif s["r"] > 1.15:
        surge = today.weekday() >= 5 if tf == "daily" else s["wk_share"] >= .6
        if surge:
            key, why = "surge", f"{round(s['wk_share'] * 100) if tf != 'daily' else 100}% of this was spent on weekends. You are at {pace}% of your limit."
        else:
            key, why = "velocity", f"You have used {pace}% of your limit. This is going too fast."
    elif lk["on"]:
        key, why = "leak", f"{lk['count']} small buys (under RM{SMALL:.0f}) add up to {_rm(lk['amount'])}."
    elif s["r"] < .75:
        key, why = "buffer", f"You have used {pace}% of your limit. Plenty of room left."
    else:
        key, why = "flow", f"You have used {pace}% of your limit. Steady pace."
    return {"key": key, "name": TAGS[key], "why": why}, lk


def score_from(st, cuts=None):
    cuts = cuts or {}
    A = {k: s["A"] * (1 - cuts.get(k, 0)) for k, s in st.items()}
    M = {k: s["small_sum"] * (1 - cuts.get(k, 0)) for k, s in st.items()}
    total = sum(A.values())
    tb = sum(s["budget"] for s in st.values()) or 1
    over, worst = 0.0, []
    for k, s in st.items():
        if s["T"] <= 0:
            continue
        o = max(0.0, A[k] / s["T"] - 1)
        over += (s["budget"] / tb) * min(o, 1.5)
        if o > 0:
            worst.append((A[k] - s["T"], k))
    worst.sort(reverse=True)
    adherence = round(_clamp(100 - over * 130, 0, 100))
    imp = sum(M[k] if k in NEEDS else A[k] for k in st)
    imp_ratio = imp / total if total else 0.0
    impulse = round(_clamp(100 - max(0, imp_ratio - .3) * 160, 0, 100))
    wants = sum(A[k] for k in st if k not in NEEDS)
    wants_pct = wants / total if total else 0.0
    balance = round(_clamp(100 - max(0, wants_pct - .3) * 300, 0, 100))
    overall = round(adherence * .4 + impulse * .3 + balance * .3)
    return {"overall": overall, "adherence": adherence, "impulse": impulse, "balance": balance, "imp_ratio": imp_ratio, "imp_amount": imp,
            "wants_pct": wants_pct, "wants": wants, "total": total, "worst": worst, "A": A}


def score_band(n):
    return "Great" if n >= 80 else "Steady" if n >= 60 else "Needs care" if n >= 40 else "Tight"


def explain(st, sc, factor_days_label):
    out = {}
    if sc["worst"]:
        extra, k = sc["worst"][0]
        why = f"You spent {_rm(sc['A'][k])} on {k}. Your limit was {_rm(st[k]['T'])} ({_rm(extra)} over)."
        tip = f"Spend about {_rm(st[k]['budget'] / 30)}/day on {k} for the next few days."
    else:
        why = "Every category is within its limit."
        tip = "Log your spending on the same day."
    out["adherence"] = {"why": f"Are you staying within your limits? {why}", "tip": tip}
    leaks = sorted(((st[k]["small_sum"], st[k]["small_n"], k) for k in st if k in NEEDS), reverse=True)
    if leaks and leaks[0][0] > 0:
        tip = f"Many small {leaks[0][2]} buys ({leaks[0][1]} buys, {_rm(leaks[0][0])}). Buy in one go instead."
    else:
        tip = f"Wait 24 hours before buying anything over {_rm(30)}."
    out["impulse"] = {"why": f"{round(sc['imp_ratio'] * 100)}% of your spending ({_rm(sc['imp_amount'])}) was on wants or small quick buys. Under 30% is good.", "tip": tip}
    pct = round(sc["wants_pct"] * 100)
    wants_k = sorted((k for k in st if k not in NEEDS), key=lambda k: -sc["A"][k])
    excess = max(0.0, sc["wants"] - sc["total"] * .3)
    if pct > 30 and wants_k:
        tip = f"Wants are {pct}% of spending (aim for 30%). Cut {wants_k[0]} by about {_rm(excess)}."
    else:
        tip = f"Wants are {pct}% of spending. That is fine. Put spare cash into savings."
    out["balance"] = {"why": f"Needs (food, transport, study, bills, health, rent): {100 - pct}%. Wants (fun, shopping, other): {pct}%.", "tip": tip}
    return out


def advice(phase, covers, buffer):
    b = round(buffer * 100)
    if phase == "early":
        return f"Allowance just came in. Save about 10% first, then spend the rest. Keep a {b}% safety cushion."
    if phase == "mid":
        return (f"You're on track. Keep a {b}% cushion for surprise costs like printing or group meals." if covers else
                f"You're spending too fast. Cut one 'want' by 20% now. Keep a {b}% cushion.")
    return (f"Tight week. Spend on study and food first. Put off other buys until after exams. Keep a {b}% cushion." if covers else
            f"Money is tight. Pay for food, transport and study first. Pause other buys. Keep a {b}% cushion.")


# ------------------------------------------------------------------ main entry
def build(c, uid, today, tf="weekly", phase="mid", cuts=None):
    if tf not in TF_LABEL:
        raise ValueError("tf must be daily, weekly or monthly.")
    if phase not in PHASES:
        raise ValueError("phase must be early, mid or finals.")
    cuts = {k: _clamp(float(v), 0, .5) for k, v in (cuts or {}).items() if k in SPEND_CATS}
    prof = periods.get_profile(c, uid)
    p_start, p_end = periods.period_bounds(today, prof["period_start_day"])
    length, elapsed = (p_end - p_start).days + 1, (today - p_start).days + 1
    period_spent = c.execute("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? AND category!='saving'",
                             (uid, p_start.isoformat(), today.isoformat())).fetchone()["s"]
    bud, basis, source = category_budgets(c, uid, today, prof, period_spent, elapsed, length)
    w_start, days, factor = _window(tf, today, p_start, length)
    rows = [dict(r) for r in c.execute("SELECT id,date,category,amount,description,merchant FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? AND category!='saving'",
                                       (uid, w_start.isoformat(), today.isoformat()))]
    st = _stats(rows, SPEND_CATS, bud, factor, today, max(days, 7) if tf != "monthly" else days)
    mrows = rows if tf == "monthly" else [dict(r) for r in c.execute("SELECT date,category,amount FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? AND category!='saving'",
                                                                    (uid, p_start.isoformat(), today.isoformat()))]
    mst = _stats(mrows, SPEND_CATS, bud, elapsed / length, today, elapsed)
    spark_days = len(next(iter(st.values()))["daily"])
    # sparkline for daily/weekly needs the previous 7 days even when the window is 1 day
    if tf == "daily":
        wk = _stats([dict(r) for r in c.execute("SELECT date,category,amount FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? AND category!='saving'",
                                                (uid, (today - timedelta(days=6)).isoformat(), today.isoformat()))], SPEND_CATS, bud, 7 / 30, today, 7)
        for k in st:
            st[k]["daily"] = wk[k]["daily"]
    cats = []
    for k in SPEND_CATS:
        s = st[k]
        if s["A"] <= 0 and mst[k]["A"] <= 0:   # no spending in this period: keep the dashboard uncluttered
            continue
        tag, lk = tag_for(s, tf, today, days)
        samples = [dict(r) for r in c.execute("SELECT id,date,amount,description,merchant FROM transactions WHERE user_id=? AND category=? ORDER BY date DESC,id DESC LIMIT 6", (uid, k))]
        proj = mst[k]["A"] / elapsed * length
        cats.append({"category": k, "actual": round(s["A"], 2), "target": round(s["T"], 2), "ratio": round(s["r"], 2), "budget": round(s["budget"], 2),
                     "tag": tag, "leak": lk, "spark": [round(x, 2) for x in s["daily"]], "samples": samples,
                     "period_actual": round(mst[k]["A"], 2), "period_projected": round(proj, 2), "weekend_share": round(s["wk_share"], 2)})
    total_a, total_t = sum(s["A"] for s in st.values()), sum(s["T"] for s in st.values())
    sc = score_from(st)
    # runway & what-if
    balance = ledger.ledger_balance(c, uid, today)
    burn = sum(ledger.daily_expenses(c, uid, today - timedelta(days=6), today)) / 7
    nxt = periods.next_allowance_date(prof, today)
    days_left = max((nxt - today).days, 1)
    runway = balance / burn if burn > 0 else None
    covers = runway is None or runway >= days_left
    rates = {k: sum(r["amount"] for r in c.execute("SELECT amount FROM transactions WHERE user_id=? AND category=? AND date BETWEEN ? AND ?",
                                                      (uid, k, (today - timedelta(days=13)).isoformat(), today.isoformat()))) / 14 for k in SPEND_CATS}
    base_rate = sum(rates.values())
    sim_rate = sum(rates[k] * (1 - cuts.get(k, 0)) for k in SPEND_CATS)
    ss = score_from(st, cuts)
    buf = PHASES[phase][1]
    pool = max(balance, 0) * (1 - buf)
    rsum = sim_rate or 1
    split = sorted(({"category": k, "daily": round(pool * (rates[k] * (1 - cuts.get(k, 0)) / rsum) / days_left, 2)} for k in SPEND_CATS if rates[k] > 0),
                   key=lambda x: -x["daily"])
    return {
        "tf": tf, "tf_label": TF_LABEL[tf], "phase": phase, "phase_name": PHASES[phase][0],
        "period": {"start": p_start.isoformat(), "end": p_end.isoformat(), "elapsed": elapsed, "length": length, "days_left": days_left},
        "basis": {"amount": round(basis, 2), "source": source}, "estimate_note": "Limits are your monthly budget split across the days.",
        "totals": {"actual": round(total_a, 2), "target": round(total_t, 2), "ratio": round(total_a / total_t, 2) if total_t else 0},
        "categories": cats,
        "score": {"overall": sc["overall"], "band": score_band(sc["overall"]), "factors": {
            "adherence": {"label": "Staying in budget", "value": sc["adherence"], "weight": 40, **explain(st, sc, tf)["adherence"]},
            "impulse": {"label": "Avoiding impulse buys", "value": sc["impulse"], "weight": 30, **explain(st, sc, tf)["impulse"]},
            "balance": {"label": "Needs vs. wants", "value": sc["balance"], "weight": 30, **explain(st, sc, tf)["balance"]}}},
        "runway": {"balance": round(balance, 2), "burn": round(burn, 2), "days": None if runway is None else round(runway, 1), "days_left": days_left,
                   "covers": covers, "run_out_date": None if runway is None or covers else (today + timedelta(days=int(runway))).isoformat(),
                   "advice": advice(phase, covers, buf), "buffer_pct": round(buf * 100)},
        "whatif": {
            "cuts": cuts,
            "baseline": {"end_balance": round(balance - base_rate * days_left, 2), "runway": None if base_rate <= 0 else round(balance / base_rate, 1),
                         "score": sc["overall"], "weekly": round(base_rate * 7, 2)},
            "simulated": {"end_balance": round(balance - sim_rate * days_left, 2), "runway": None if sim_rate <= 0 else round(balance / sim_rate, 1),
                          "score": ss["overall"], "weekly": round(sim_rate * 7, 2), "daily": round(sim_rate, 2)},
            "split": {"daily": round(pool / days_left, 2), "weekly": round(pool / days_left * 7, 2), "buffer_pct": round(buf * 100),
                      "fits": sim_rate * days_left <= pool, "categories": split[:5]},
        },
        "has_data": bool(c.execute("SELECT 1 FROM transactions WHERE user_id=? LIMIT 1", (uid,)).fetchone()),
    }
