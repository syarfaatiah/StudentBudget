"""Debt settlement. Paying a debt really moves money, so it also writes to the ledger:
you paid someone back -> an expense (category 'other'); someone paid you back -> income.
Recording a NEW debt does not touch the ledger (no cash moved yet)."""
from app.services import alerts, ledger


def open_rows(c, uid, person=None, direction=None):
    q, a = "SELECT * FROM debts WHERE user_id=? AND settled_at IS NULL", [uid]
    if person:
        q, a = q + " AND lower(person)=lower(?)", a + [person]
    if direction:
        q, a = q + " AND direction=?", a + [direction]
    return c.execute(q + " ORDER BY id", a).fetchall()


def allocate(c, uid, person, direction, amount, today):
    """Apply a payment oldest-first. Returns (applied, remaining_for_that_person)."""
    rows = open_rows(c, uid, person, direction)
    left_total = sum(r["amount"] - r["paid"] for r in rows)
    todo = left_total if amount is None else min(float(amount), left_total)
    applied = todo
    for r in rows:
        if todo <= 1e-9:
            break
        part = min(todo, r["amount"] - r["paid"])
        newpaid = round(r["paid"] + part, 2)
        done = newpaid >= r["amount"] - 0.005
        c.execute("UPDATE debts SET paid=?, settled_at=? WHERE id=?", (newpaid, today.isoformat() if done else None, r["id"]))
        todo -= part
    return round(applied, 2), round(left_total - applied, 2)


def ledger_entry(c, uid, person, direction, amount, today, source="manual", ip=None):
    """The cash movement behind a settlement."""
    if direction == "owe":
        tx = ledger.add_expense(c, uid, amount, "other", f"Debt repayment to {person}", person, today.isoformat(), source=source, ip=ip, today=today)
        alerts.after_expense(c, uid, "other", today)
        return tx
    return ledger.add_income(c, uid, amount, source="debt repayment", date_=today.isoformat(), note=f"Repayment from {person}", entry_source=source, ip=ip, today=today)


def pay_row(c, uid, row, amount, today, ip=None, source="manual"):
    """Settle (part of) one debt row from the Debts page: updates the debt AND the ledger."""
    left = row["amount"] - row["paid"]
    pay = round(left if amount is None else min(float(amount), left), 2)
    newpaid = round(row["paid"] + pay, 2)
    done = newpaid >= row["amount"] - 0.005
    ledger_entry(c, uid, row["person"], row["direction"], pay, today, source, ip)
    c.execute("UPDATE debts SET paid=?, settled_at=? WHERE id=?", (newpaid, today.isoformat() if done else None, row["id"]))
    return pay, done, round(row["amount"] - newpaid, 2)
