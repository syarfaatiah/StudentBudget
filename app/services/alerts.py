"""Event-driven alerts fired right after an expense is written (any channel: chat, form, receipt, group)."""
from datetime import date

from app.services import budgets, ledger, notifications, periods


def check_low_balance(c, uid, today=None):
    today = today or date.today()
    p = periods.get_profile(c, uid)
    br = periods.burn_rate(c, uid, today)
    bal = br["balance"]
    if bal > p["low_balance_threshold"]:
        return None
    if bal <= 0:
        title, body = "You're out of money", f"Your balance is RM{bal:,.2f} and your next allowance is in {br['days_remaining']} day(s). Ask the chatbot about support options."
    else:
        title = "Low balance"
        body = (f"Only RM{bal:,.2f} left for {br['days_remaining']} day(s) until your next allowance "
                f"(about RM{br['safe_daily_limit']:,.2f}/day).")
    notifications.notify(c, uid, "low_balance", title, body, f"low:{today.isoformat()}")
    return {"balance": bal, "title": title, "body": body}


def after_expense(c, uid, category, today=None):
    """Budget 80%/100% warnings + low-balance warning. Returns (budget_alerts, low_balance_or_None)."""
    today = today or date.today()
    return budgets.evaluate_alerts(c, uid, category, today), check_low_balance(c, uid, today)
