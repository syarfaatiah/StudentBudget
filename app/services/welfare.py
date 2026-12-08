"""Anonymised welfare analytics for the student-affairs office.

Privacy by design:
- Only students with welfare_opt_in=1 are counted.
- Every figure is an aggregate over a cohort; a group (a risk band, a category, a week) is shown ONLY when it contains
  at least K_ANON_MIN distinct students, otherwise it is reported as suppressed (complementary suppression for the
  risk bands so a hidden small band cannot be recovered by subtraction).
- No user id, name, e-mail, transaction, merchant or description ever leaves this module.
"""
from datetime import date, timedelta

from app import config
from app import db as dbm
from app.services import analytics, periods

K = lambda: config.K_ANON_MIN  # read at call time so tests can change it


def _opted_in(c):
    return [r["user_id"] for r in c.execute(
        "SELECT p.user_id FROM user_profiles p JOIN users u ON u.id=p.user_id WHERE u.role='student' AND u.is_active=1 AND p.welfare_opt_in=1")]


def exam_periods(c):
    return [dict(r) for r in c.execute("SELECT * FROM exam_periods ORDER BY start_date")]


def add_exam_period(c, admin_id, label, start, end, ip=None):
    label = (label or "").strip()
    if not label or len(label) > 60:
        raise ValueError("Label is required (max 60 characters).")
    try:
        s, e = date.fromisoformat(start), date.fromisoformat(end)
    except Exception:
        raise ValueError("Dates must be YYYY-MM-DD.")
    if e < s:
        raise ValueError("End date must be on or after start date.")
    pid = c.execute("INSERT INTO exam_periods(label,start_date,end_date,created_by) VALUES(?,?,?,?)", (label, start, end, admin_id)).lastrowid
    dbm.audit(c, admin_id, "create", "exam_period", pid, after={"label": label, "start": start, "end": end}, ip=ip)
    return pid


def delete_exam_period(c, admin_id, pid, ip=None):
    c.execute("DELETE FROM exam_periods WHERE id=?", (pid,))
    dbm.audit(c, admin_id, "delete", "exam_period", pid, ip=ip)


def overview(c, today=None):
    today = today or date.today()
    users = _opted_in(c)
    k = K()
    out = {"k": k, "opted_in": len(users), "as_of": today.isoformat()}
    if len(users) < k:
        out.update(suppressed=True, reason=f"Fewer than {k} students have opted in, so no statistics are shown to protect privacy.")
        return out
    out["suppressed"] = False

    # risk bands (rule-based forecast); students without enough data are reported separately, not guessed
    bands = {"low": 0, "medium": 0, "high": 0, "unknown": 0}
    out_of_money = 0
    for u in users:
        fc = analytics.forecast(c, u, today)
        bands[analytics.risk_level(fc)] += 1
        br = periods.burn_rate(c, u, today)
        if br["balance"] <= 0 and br["status"] != "no_data":
            out_of_money += 1
    shown, hidden = {}, []
    for b, n in bands.items():
        if n >= k:
            shown[b] = n
        else:
            hidden.append(b)
    if len(hidden) == 1 and bands[hidden[0]] > 0:   # a single hidden band could be derived from the total -> hide the next smallest too
        cand = sorted([b for b in shown if b != "unknown"], key=lambda b: shown[b])
        if cand:
            hidden.append(cand[0])
            shown.pop(cand[0])
    out["risk_bands"] = shown
    out["risk_bands_note"] = ("Bands with fewer than %d students are merged into 'suppressed'." % k) if hidden else None
    out["out_of_money"] = out_of_money if out_of_money >= k else None
    out["out_of_money_note"] = None if out_of_money >= k else f"Fewer than {k} students; not shown."

    # category share of spending (last 30 days)
    start = today - timedelta(days=29)
    rows = c.execute(
        f"SELECT category, SUM(amount) tot, COUNT(DISTINCT user_id) n FROM transactions WHERE user_id IN ({','.join('?'*len(users))}) AND date BETWEEN ? AND ? GROUP BY category",
        (*users, start.isoformat(), today.isoformat())).fetchall()
    total = sum(r["tot"] for r in rows if r["n"] >= k) or 0
    out["category_share_30d"] = [{"category": r["category"], "share_pct": round(100 * r["tot"] / total, 1), "students": r["n"]}
                                 for r in sorted(rows, key=lambda r: -r["tot"]) if r["n"] >= k and total]
    return out


def weekly_trend(c, today=None, weeks=12):
    """Average spend per active student per week (cohort-level)."""
    today = today or date.today()
    users = _opted_in(c)
    k = K()
    if len(users) < k:
        return []
    ws0 = analytics.week_start(today) - timedelta(weeks=weeks)   # complete weeks only: the current, unfinished week is left out
    out = []
    ph = ",".join("?" * len(users))
    for i in range(weeks):
        s = ws0 + timedelta(weeks=i)
        e = s + timedelta(days=6)
        r = c.execute(f"SELECT SUM(amount) tot, COUNT(DISTINCT user_id) n FROM transactions WHERE user_id IN ({ph}) AND date BETWEEN ? AND ?",
                      (*users, s.isoformat(), e.isoformat())).fetchone()
        if r["n"] and r["n"] >= k:
            out.append({"week_start": s.isoformat(), "avg_per_student": round(r["tot"] / r["n"], 2), "students": r["n"]})
        else:
            out.append({"week_start": s.isoformat(), "avg_per_student": None, "students": None})
    return out


def exam_comparison(c, today=None):
    """Average daily spend per student inside each exam period vs. the equally long period before it."""
    today = today or date.today()
    users = _opted_in(c)
    k = K()
    res = []
    if len(users) < k:
        return res
    ph = ",".join("?" * len(users))

    def avg_daily(s, e):
        days = (e - s).days + 1
        r = c.execute(f"SELECT SUM(amount) tot, COUNT(DISTINCT user_id) n FROM transactions WHERE user_id IN ({ph}) AND date BETWEEN ? AND ?",
                      (*users, s.isoformat(), e.isoformat())).fetchone()
        if not r["n"] or r["n"] < k:
            return None
        return round(r["tot"] / r["n"] / days, 2)

    for p in exam_periods(c):
        s, e = date.fromisoformat(p["start_date"]), date.fromisoformat(p["end_date"])
        if s > today:
            res.append({**p, "status": "upcoming", "during": None, "before": None, "change_pct": None})
            continue
        e_eff = min(e, today)
        length = (e_eff - s).days + 1
        before = avg_daily(s - timedelta(days=length), s - timedelta(days=1))
        during = avg_daily(s, e_eff)
        chg = round(100 * (during - before) / before, 1) if during is not None and before else None
        res.append({**p, "status": "ongoing" if e >= today else "past", "during": during, "before": before, "change_pct": chg})
    return res
