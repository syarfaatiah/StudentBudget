"""Ledger: income + expense persistence, validation, filtering, audit logging.

ALL money arithmetic in the app flows through the deterministic functions in this package
(ledger / periods / budgets / analytics). The NLP layer only supplies *proposed* values.
"""
import calendar
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app import config
from app import db as dbm

MAX_AMOUNT = 1_000_000


class ValidationError(ValueError):
    pass


def validate_amount(x):
    """Money in, validated float out. Decimal rounding (half-up) so 2.675 -> 2.68 like a till, not 2.67 like binary floats.
    Booleans, NaN, infinity, lists and text are rejected."""
    if isinstance(x, bool) or x is None or isinstance(x, (list, dict, tuple)):
        raise ValidationError("Amount must be a number.")
    try:
        d = Decimal(str(x).strip().replace(",", ""))
    except (InvalidOperation, ValueError):
        raise ValidationError("Amount must be a number.")
    if not d.is_finite():
        raise ValidationError("Amount must be a number.")
    if d <= 0:
        raise ValidationError("Amount must be greater than 0.")
    if d > MAX_AMOUNT:
        raise ValidationError("Amount is unrealistically large.")
    v = float(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if v <= 0:
        raise ValidationError("Amount must be greater than 0.")
    return v


def validate_date(s, today=None, allow_future=False):
    today = today or date.today()
    if isinstance(s, date):
        d = s
    else:
        try:
            d = date.fromisoformat(str(s)[:10])
        except ValueError:
            raise ValidationError("Date must look like YYYY-MM-DD.")
    if d > today and not allow_future:
        raise ValidationError("Date cannot be in the future.")
    if d < today - timedelta(days=366 * 3):
        raise ValidationError("Date is too far in the past.")
    return d


def validate_category(cat):
    cat = (cat or "").strip().lower()
    if cat not in config.CATEGORIES:
        raise ValidationError(f"Category must be one of: {', '.join(config.CATEGORIES)}.")
    return cat


def _clean(s, n=120):
    s = (s or "").strip()
    return s[:n] if s else None


# ---------------------------------------------------------------- writes
def add_expense(c, uid, amount, category, description=None, merchant=None, date_=None, source="manual",
                place_id=None, location_name=None, ip=None, is_sample=0, shared_expense_id=None, today=None):
    today = today or date.today()
    amount = validate_amount(amount)
    category = validate_category(category)
    d = validate_date(date_ or today, today)
    cur = c.execute(
        "INSERT INTO transactions(user_id,amount,category,description,merchant,place_id,location_name,date,source,"
        "shared_expense_id,is_sample,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (uid, amount, category, _clean(description), _clean(merchant, 60), _clean(place_id, 200), _clean(location_name, 120),
         d.isoformat(), source, shared_expense_id, is_sample, dbm.now_iso()),
    )
    tx = dbm.row_dict(c.execute("SELECT * FROM transactions WHERE id=?", (cur.lastrowid,)).fetchone())
    dbm.audit(c, uid, "create", "transaction", tx["id"], after=tx, ip=ip)
    return tx


def add_income(c, uid, amount, source="allowance", date_=None, note=None, entry_source="manual", ip=None, is_sample=0, today=None):
    today = today or date.today()
    amount = validate_amount(amount)
    d = validate_date(date_ or today, today)
    cur = c.execute(
        "INSERT INTO income(user_id,amount,source,date,note,entry_source,is_sample,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (uid, amount, _clean(source, 40) or "allowance", d.isoformat(), _clean(note), entry_source, is_sample, dbm.now_iso()),
    )
    row = dbm.row_dict(c.execute("SELECT * FROM income WHERE id=?", (cur.lastrowid,)).fetchone())
    dbm.audit(c, uid, "create", "income", row["id"], after=row, ip=ip)
    return row


def get_transaction(c, uid, tx_id):
    """Only returns rows owned by `uid` -> prevents access to other students' records."""
    return c.execute("SELECT * FROM transactions WHERE id=? AND user_id=?", (tx_id, uid)).fetchone()


def update_transaction(c, uid, tx_id, fields, ip=None, today=None):
    row = get_transaction(c, uid, tx_id)
    if not row:
        raise LookupError("Transaction not found.")
    if row["source"] == "group":
        raise ValidationError("This entry comes from a shared group. Edit it in the group instead.")
    before = dbm.row_dict(row)
    new = {
        "amount": validate_amount(fields.get("amount", row["amount"])),
        "category": validate_category(fields.get("category", row["category"])),
        "date": validate_date(fields.get("date", row["date"]), today).isoformat(),
        "description": _clean(fields.get("description", row["description"])),
        "merchant": _clean(fields.get("merchant", row["merchant"]), 60),
        "place_id": _clean(fields.get("place_id", row["place_id"]), 200),
        "location_name": _clean(fields.get("location_name", row["location_name"]), 120),
    }
    c.execute(
        "UPDATE transactions SET amount=?,category=?,date=?,description=?,merchant=?,place_id=?,location_name=?,updated_at=? WHERE id=? AND user_id=?",
        (new["amount"], new["category"], new["date"], new["description"], new["merchant"], new["place_id"], new["location_name"],
         dbm.now_iso(), tx_id, uid),
    )
    after = dbm.row_dict(get_transaction(c, uid, tx_id))
    dbm.audit(c, uid, "update", "transaction", tx_id, before=before, after=after, ip=ip)
    return after


def delete_transaction(c, uid, tx_id, ip=None):
    row = get_transaction(c, uid, tx_id)
    if not row:
        raise LookupError("Transaction not found.")
    if row["source"] == "group":
        raise ValidationError("This entry comes from a shared group. Delete the group expense instead.")
    c.execute("DELETE FROM transactions WHERE id=? AND user_id=?", (tx_id, uid))
    dbm.audit(c, uid, "delete", "transaction", tx_id, before=dbm.row_dict(row), ip=ip)
    return dbm.row_dict(row)


def update_income(c, uid, inc_id, fields, ip=None, today=None):
    row = c.execute("SELECT * FROM income WHERE id=? AND user_id=?", (inc_id, uid)).fetchone()
    if not row:
        raise LookupError("Income entry not found.")
    before = dbm.row_dict(row)
    new = (validate_amount(fields.get("amount", row["amount"])),
           _clean(fields.get("source", row["source"]), 40) or "allowance",
           validate_date(fields.get("date", row["date"]), today).isoformat(),
           _clean(fields.get("note", row["note"])))
    c.execute("UPDATE income SET amount=?,source=?,date=? ,note=? WHERE id=? AND user_id=?", (*new, inc_id, uid))
    after = dbm.row_dict(c.execute("SELECT * FROM income WHERE id=? AND user_id=?", (inc_id, uid)).fetchone())
    dbm.audit(c, uid, "update", "income", inc_id, before=before, after=after, ip=ip)
    return after


def find_recent_duplicate(c, uid, amount, category, date_, description, seconds=60):
    """Same amount+category+date+description saved by this user in the last `seconds` (double click / double submit)."""
    cutoff = (datetime.now() - timedelta(seconds=seconds)).isoformat(timespec="seconds")
    return c.execute("SELECT id FROM transactions WHERE user_id=? AND amount=? AND category=? AND date=? AND COALESCE(description,'')=? AND created_at>=? LIMIT 1",
                     (uid, validate_amount(amount), validate_category(category), str(date_)[:10], _clean(description) or "", cutoff)).fetchone()


def delete_income(c, uid, inc_id, ip=None):
    row = c.execute("SELECT * FROM income WHERE id=? AND user_id=?", (inc_id, uid)).fetchone()
    if not row:
        raise LookupError("Income entry not found.")
    c.execute("DELETE FROM income WHERE id=? AND user_id=?", (inc_id, uid))
    dbm.audit(c, uid, "delete", "income", inc_id, before=dbm.row_dict(row), ip=ip)
    return dbm.row_dict(row)


def last_entry(c, uid):
    """Most recently created ledger entry (expense or income) for 'undo'."""
    t = c.execute("SELECT id, created_at FROM transactions WHERE user_id=? AND source<>'group' ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    i = c.execute("SELECT id, created_at FROM income WHERE user_id=? ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    if not t and not i:
        return None
    if t and (not i or t["created_at"] >= i["created_at"]):
        return "transaction", t["id"]
    return "income", i["id"]


# ---------------------------------------------------------------- reads
def list_transactions(c, uid, category=None, date_from=None, date_to=None, min_amount=None, max_amount=None,
                      q=None, limit=50, offset=0):
    where, args = ["user_id=?"], [uid]
    if category:
        where.append("category=?"); args.append(category)
    if date_from:
        where.append("date>=?"); args.append(date_from)
    if date_to:
        where.append("date<=?"); args.append(date_to)
    if min_amount not in (None, ""):
        where.append("amount>=?"); args.append(float(min_amount))
    if max_amount not in (None, ""):
        where.append("amount<=?"); args.append(float(max_amount))
    if q:
        esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")   # '%' and '_' are literal characters in a search box
        where.append("(description LIKE ? ESCAPE '\\' OR merchant LIKE ? ESCAPE '\\')"); args += [f"%{esc}%", f"%{esc}%"]
    w = " AND ".join(where)
    total = c.execute(f"SELECT COUNT(*) n, COALESCE(SUM(amount),0) s FROM transactions WHERE {w}", args).fetchone()
    limit = max(1, min(int(limit), 200))
    rows = c.execute(f"SELECT * FROM transactions WHERE {w} ORDER BY date DESC, id DESC LIMIT ? OFFSET ?", (*args, limit, max(int(offset), 0))).fetchall()
    return [dict(r) for r in rows], total["n"], round(total["s"], 2)


def totals(c, uid, start: date, end: date):
    """(income, expenses, {category: spent}) between two dates inclusive."""
    s, e = start.isoformat(), end.isoformat()
    income = c.execute("SELECT COALESCE(SUM(amount),0) s FROM income WHERE user_id=? AND date BETWEEN ? AND ?", (uid, s, e)).fetchone()["s"]
    rows = c.execute("SELECT category, SUM(amount) s FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? GROUP BY category", (uid, s, e)).fetchall()
    by_cat = {r["category"]: round(r["s"], 2) for r in rows}
    return round(income, 2), round(sum(by_cat.values()), 2), by_cat


def daily_expenses(c, uid, start: date, end: date):
    rows = c.execute("SELECT date, SUM(amount) s FROM transactions WHERE user_id=? AND date BETWEEN ? AND ? GROUP BY date",
                     (uid, start.isoformat(), end.isoformat())).fetchall()
    m = {r["date"]: r["s"] for r in rows}
    n = (end - start).days + 1
    return [round(m.get((start + timedelta(days=i)).isoformat(), 0.0), 2) for i in range(n)]


def ledger_balance(c, uid, today: date):
    """Opening balance + all income - all expenses up to `today`. The single source of truth for 'money left'."""
    opening = c.execute("SELECT opening_balance o FROM user_profiles WHERE user_id=?", (uid,)).fetchone()["o"]
    inc = c.execute("SELECT COALESCE(SUM(amount),0) s FROM income WHERE user_id=? AND date<=?", (uid, today.isoformat())).fetchone()["s"]
    exp = c.execute("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE user_id=? AND date<=?", (uid, today.isoformat())).fetchone()["s"]
    return round(opening + inc - exp, 2)


def first_activity_date(c, uid):
    r = c.execute("SELECT MIN(date) d FROM transactions WHERE user_id=?", (uid,)).fetchone()
    return date.fromisoformat(r["d"]) if r and r["d"] else None


def add_months(d: date, n: int):
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


# ---------------------------------------------------------------- remembered category corrections
def _key(merchant):
    return (merchant or "").strip().lower()[:60]


def remember_category(c, uid, merchant, category):
    """Store 'this merchant -> that category' so future receipts / chat entries are pre-categorised."""
    k = _key(merchant)
    if not k:
        return
    c.execute(
        "INSERT INTO category_corrections(user_id,key,category,times,updated_at) VALUES(?,?,?,1,?) "
        "ON CONFLICT(user_id,key) DO UPDATE SET category=excluded.category, times=times+1, updated_at=excluded.updated_at",
        (uid, k, validate_category(category), dbm.now_iso()),
    )


def recall_category(c, uid, merchant):
    k = _key(merchant)
    if not k:
        return None
    r = c.execute("SELECT category FROM category_corrections WHERE user_id=? AND key=?", (uid, k)).fetchone()
    return r["category"] if r else None


def has_records(c, uid):
    """True if the user has logged any income or spending (used to tell a new user from a broke one)."""
    return bool(c.execute("SELECT (SELECT COUNT(*) FROM income WHERE user_id=?)+(SELECT COUNT(*) FROM transactions WHERE user_id=?) n", (uid, uid)).fetchone()["n"])
