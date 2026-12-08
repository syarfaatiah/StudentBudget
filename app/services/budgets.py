"""Budget management: one budget per user per period, per-category limits, 80% / 100% alerts."""
from datetime import date

from app import config
from app import db as dbm
from app.services import ledger, notifications, periods


def _period(c, uid, today):
    p = periods.get_profile(c, uid)
    return periods.period_bounds(today, p["period_start_day"])


def get_budget(c, uid, today=None, create=True):
    """Budget row for the current period. New periods inherit last period's limits (so students set it once)."""
    today = today or date.today()
    start, end = _period(c, uid, today)
    b = c.execute("SELECT * FROM budgets WHERE user_id=? AND period_start=?", (uid, start.isoformat())).fetchone()
    if b or not create:
        return b
    prev = c.execute("SELECT * FROM budgets WHERE user_id=? AND period_start<? ORDER BY period_start DESC LIMIT 1", (uid, start.isoformat())).fetchone()
    cur = c.execute("INSERT INTO budgets(user_id,period_start,period_end,total_limit,created_at) VALUES(?,?,?,?,?)",
                    (uid, start.isoformat(), end.isoformat(), prev["total_limit"] if prev else None, dbm.now_iso()))
    bid = cur.lastrowid
    if prev:
        c.execute("INSERT INTO budget_categories(budget_id,category,limit_amount) SELECT ?,category,limit_amount FROM budget_categories WHERE budget_id=?",
                  (bid, prev["id"]))
    return c.execute("SELECT * FROM budgets WHERE id=?", (bid,)).fetchone()


def set_budget(c, uid, total_limit, categories: dict, today=None, ip=None):
    """Replace the current period's limits. `categories` = {category: limit}. total_limit may be None."""
    today = today or date.today()
    if total_limit in ("", None):
        total = None
    else:
        total = ledger.validate_amount(total_limit)
    clean = {}
    for cat, lim in (categories or {}).items():
        if lim in ("", None, 0, "0"):
            continue
        clean[ledger.validate_category(cat)] = ledger.validate_amount(lim)
    b = get_budget(c, uid, today)
    before = status(c, uid, today)
    c.execute("UPDATE budgets SET total_limit=? WHERE id=?", (total, b["id"]))
    c.execute("DELETE FROM budget_categories WHERE budget_id=?", (b["id"],))
    for cat, lim in clean.items():
        c.execute("INSERT INTO budget_categories(budget_id,category,limit_amount) VALUES(?,?,?)", (b["id"], cat, lim))
    after = status(c, uid, today)
    dbm.audit(c, uid, "update", "budget", b["id"], before={"total": before["total_limit"], "cats": {k["category"]: k["limit"] for k in before["categories"]}},
              after={"total": total, "cats": clean}, ip=ip)
    return after


def set_single_limit(c, uid, category, amount, today=None, ip=None):
    """Used by the chatbot ('set food limit RM300'). category='total' sets the overall limit."""
    today = today or date.today()
    amount = ledger.validate_amount(amount)
    b = get_budget(c, uid, today)
    if category == "total":
        c.execute("UPDATE budgets SET total_limit=? WHERE id=?", (amount, b["id"]))
    else:
        category = ledger.validate_category(category)
        c.execute("INSERT INTO budget_categories(budget_id,category,limit_amount) VALUES(?,?,?) "
                  "ON CONFLICT(budget_id,category) DO UPDATE SET limit_amount=excluded.limit_amount", (b["id"], category, amount))
    dbm.audit(c, uid, "update", "budget", b["id"], after={category: amount}, ip=ip)
    return status(c, uid, today)


def status(c, uid, today=None):
    """Utilisation of the current period's budget (spent / limit) computed from real ledger rows."""
    today = today or date.today()
    b = get_budget(c, uid, today)
    start, end = date.fromisoformat(b["period_start"]), date.fromisoformat(b["period_end"])
    income, spent, by_cat = ledger.totals(c, uid, start, min(end, today))
    cats = []
    for r in c.execute("SELECT category, limit_amount FROM budget_categories WHERE budget_id=? ORDER BY category", (b["id"],)):
        used = by_cat.get(r["category"], 0.0)
        pct = round(used / r["limit_amount"] * 100, 1)
        cats.append({"category": r["category"], "limit": r["limit_amount"], "spent": used, "pct": pct,
                     "remaining": round(r["limit_amount"] - used, 2),
                     "state": "over" if pct >= 100 else "warning" if pct >= 80 else "ok"})
    prof = periods.get_profile(c, uid)
    basis = b["total_limit"] or prof["monthly_allowance"] or income or None
    return {
        "budget_id": b["id"], "period_start": b["period_start"], "period_end": b["period_end"],
        "total_limit": b["total_limit"], "spent": spent, "income": income,
        "remaining": round(b["total_limit"] - spent, 2) if b["total_limit"] else None,
        "utilisation_pct": round(spent / basis * 100, 1) if basis else None,
        "utilisation_basis": "budget" if b["total_limit"] else ("allowance" if prof["monthly_allowance"] else ("income" if income else None)),
        "categories": cats,
    }


def evaluate_alerts(c, uid, category, today=None):
    """After an expense: raise 80% / 100% warnings for that category and the total budget.

    Returns human-readable alert dicts for the CURRENT state (so the chat can mention them);
    persistent notifications are created once per threshold per period (dedupe key)."""
    today = today or date.today()
    st = status(c, uid, today)
    out = []
    checks = [(k["category"], k["spent"], k["limit"], k["pct"]) for k in st["categories"] if k["category"] == category]
    if st["total_limit"]:
        checks.append(("total", st["spent"], st["total_limit"], round(st["spent"] / st["total_limit"] * 100, 1)))
    for name, used, cap, pct in checks:
        label = "overall budget" if name == "total" else f"{name} budget"
        if pct >= 100:
            level, title = 100, f"Over your {label}"
        elif pct >= 80:
            level, title = 80, f"{int(pct)}% of your {label} used"
        else:
            continue
        body = f"You have used RM{used:,.2f} of RM{cap:,.2f} ({pct:.0f}%) for {label} this period."
        notifications.notify(c, uid, f"budget_{level}", title, body, f"b{level}:{st['budget_id']}:{name}")
        out.append({"category": name, "level": level, "used": used, "limit": cap, "pct": pct, "message": body, "title": title})
    return out
