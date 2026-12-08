"""Budget periods and the Safe Daily Burn Rate calculator.

Burn rate (spec example): balance RM420.50, 15 days to next allowance -> 420.50 / 15 = RM28.03/day.
Everything here is plain arithmetic on database values; nothing is predicted by a language model.
"""
from datetime import date, timedelta

from app.services import ledger


def get_profile(c, uid):
    return c.execute("SELECT * FROM user_profiles WHERE user_id=?", (uid,)).fetchone()


def period_bounds(today: date, start_day: int):
    """Current budget period for a custom start day (1-28). E.g. start_day=25 -> 25th to the 24th."""
    start_day = max(1, min(int(start_day), 28))
    if today.day >= start_day:
        start = today.replace(day=start_day)
    else:
        prev_last = today.replace(day=1) - timedelta(days=1)
        start = prev_last.replace(day=start_day)
    nxt = ledger.add_months(start, 1)
    return start, nxt - timedelta(days=1)


def previous_period(start: date, start_day: int):
    prev_start = ledger.add_months(start, -1).replace(day=max(1, min(start_day, 28)))
    return prev_start, start - timedelta(days=1)


def next_allowance_date(profile, today: date):
    """Explicit date set by the student if still in the future, otherwise the start of the next period."""
    nad = profile["next_allowance_date"]
    if nad:
        try:
            d = date.fromisoformat(nad)
            if d > today:
                return d
        except ValueError:
            pass
    _, end = period_bounds(today, profile["period_start_day"])
    return end + timedelta(days=1)


def burn_rate(c, uid, today: date = None, window_days: int = 14):
    today = today or date.today()
    p = get_profile(c, uid)
    balance = ledger.ledger_balance(c, uid, today)
    nxt = next_allowance_date(p, today)
    days = max((nxt - today).days, 1)
    safe = round(balance / days, 2) if balance > 0 else 0.0

    first = ledger.first_activity_date(c, uid)
    avg = None
    if first:
        span = min(window_days, (today - first).days + 1)
        series = ledger.daily_expenses(c, uid, today - timedelta(days=span - 1), today)
        avg = round(sum(series) / span, 2)
    if avg is None:
        status = "no_data"
    elif balance <= 0:
        status = "out_of_budget"
    elif avg > safe * 1.05:
        status = "over"
    elif avg < safe * 0.95:
        status = "under"
    else:
        status = "on_track"
    spent_today = ledger.daily_expenses(c, uid, today, today)[0]
    return {
        "balance": balance,
        "next_allowance_date": nxt.isoformat(),
        "days_remaining": days,
        "safe_daily_limit": safe,
        "avg_daily_spending": avg,
        "avg_window_days": min(window_days, ((today - first).days + 1)) if first else 0,
        "status": status,
        "spent_today": spent_today,
        "left_today": round(max(safe - spent_today, 0), 2),
        "difference_per_day": None if avg is None else round(avg - safe, 2),
    }


def afford(c, uid, amount: float, today: date = None):
    """Can I afford to spend `amount` today? Pure arithmetic against balance and the safe daily limit."""
    br = burn_rate(c, uid, today)
    after = round(br["balance"] - amount, 2)
    days = br["days_remaining"]
    new_daily = round(after / days, 2) if after > 0 else 0.0
    if after < 0:
        verdict = "no"
    elif br["spent_today"] + amount <= br["safe_daily_limit"] + 1e-9:
        verdict = "yes"
    else:
        verdict = "stretch"
    return {"verdict": verdict, "amount": amount, "balance_after": after, "new_safe_daily_limit": new_daily,
            "safe_daily_limit": br["safe_daily_limit"], "spent_today": br["spent_today"], "days_remaining": days}
