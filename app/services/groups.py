"""Shared expenses: groups, invitations, equal/custom splits, balances ("who owes whom") and settlements.

Money is handled in integer sen internally so splits always add up exactly (RM90 / 3 = RM30.00; RM10 / 3 = 3.34 + 3.33 + 3.33).

No duplicate expenses: when a group expense is recorded, each participant gets ONE row in their personal ledger for
THEIR SHARE ONLY (source='group'). The full bill is never added to anyone's personal spending, and a unique
index (user_id, shared_expense_id) makes duplicates impossible. Settlement payments between friends are not
personal expenses (the share was already counted), so they only change the group balances.
"""
import secrets
from datetime import date

from app import db as dbm
from app.services import alerts, ledger, notifications


class GroupError(ValueError):
    pass


def _sen(x):
    return int(round(float(x) * 100))


def _rm(sen):
    return round(sen / 100, 2)


# ---------------------------------------------------------------- membership
def _active_members(c, group_id):
    return [r["user_id"] for r in c.execute("SELECT user_id FROM group_members WHERE group_id=? AND status='active' ORDER BY user_id", (group_id,))]


def require_member(c, uid, group_id):
    r = c.execute("SELECT 1 FROM group_members WHERE group_id=? AND user_id=? AND status='active'", (group_id, uid)).fetchone()
    if not r:
        raise PermissionError("You are not a member of this group.")


def _name(c, uid):
    r = c.execute("SELECT display_name FROM user_profiles WHERE user_id=?", (uid,)).fetchone()
    return r["display_name"] if r else f"user {uid}"


_CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O/1/I so a code is easy to read out


def _new_code(c):
    for _ in range(20):
        code = "".join(secrets.choice(_CODE_CHARS) for _ in range(8))
        if not c.execute("SELECT 1 FROM shared_groups WHERE invite_code=?", (code,)).fetchone():
            return code
    raise GroupError("Could not create a code. Try again.")


def ensure_code(c, group_id):
    r = c.execute("SELECT invite_code FROM shared_groups WHERE id=?", (group_id,)).fetchone()
    if r and not r["invite_code"]:
        code = _new_code(c)
        c.execute("UPDATE shared_groups SET invite_code=? WHERE id=?", (code, group_id))
        return code
    return r["invite_code"] if r else None


def reset_code(c, uid, group_id, ip=None):
    g = c.execute("SELECT created_by FROM shared_groups WHERE id=?", (group_id,)).fetchone()
    require_member(c, uid, group_id)
    if g["created_by"] != uid:
        raise PermissionError("Only the group owner can change the code.")
    code = _new_code(c)
    c.execute("UPDATE shared_groups SET invite_code=? WHERE id=?", (code, group_id))
    dbm.audit(c, uid, "reset_code", "group", group_id, ip=ip)
    return code


def join_by_code(c, uid, code, ip=None):
    code = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    if len(code) != 8:
        raise GroupError("That code is not valid.")
    g = c.execute("SELECT id, name FROM shared_groups WHERE invite_code=?", (code,)).fetchone()
    if not g:
        raise GroupError("That code is not valid.")
    m = c.execute("SELECT id, status FROM group_members WHERE group_id=? AND user_id=?", (g["id"], uid)).fetchone()
    if m and m["status"] == "active":
        raise GroupError("You are already in this group.")
    if m:
        c.execute("UPDATE group_members SET status='active', joined_at=? WHERE id=?", (dbm.now_iso(), m["id"]))
    else:
        c.execute("INSERT INTO group_members(group_id,user_id,status,invited_by,joined_at) VALUES(?,?,'active',NULL,?)", (g["id"], uid, dbm.now_iso()))
    dbm.audit(c, uid, "join_by_code", "group", g["id"], ip=ip)
    return g["id"]


def create_group(c, uid, name, ip=None):
    name = (name or "").strip()
    if not 2 <= len(name) <= 60:
        raise GroupError("Group name must be 2-60 characters.")
    gid = c.execute("INSERT INTO shared_groups(name,created_by,created_at,invite_code) VALUES(?,?,?,?)", (name, uid, dbm.now_iso(), _new_code(c))).lastrowid
    c.execute("INSERT INTO group_members(group_id,user_id,status,invited_by,joined_at) VALUES(?,?,'active',?,?)", (gid, uid, uid, dbm.now_iso()))
    dbm.audit(c, uid, "create", "group", gid, after={"name": name}, ip=ip)
    return gid


def invite(c, uid, group_id, identifier, ip=None):
    require_member(c, uid, group_id)
    ident = (identifier or "").strip()
    target = c.execute("SELECT id FROM users WHERE (username=? OR email=?) AND role='student' AND is_active=1", (ident, ident.lower())).fetchone()
    if not target:
        raise GroupError("No registered student with that username or email.")
    if target["id"] == uid:
        raise GroupError("You are already in this group.")
    if c.execute("SELECT 1 FROM group_members WHERE group_id=? AND user_id=?", (group_id, target["id"])).fetchone():
        raise GroupError("That student is already invited or a member.")
    c.execute("INSERT INTO group_members(group_id,user_id,status,invited_by) VALUES(?,?,'invited',?)", (group_id, target["id"], uid))
    gname = c.execute("SELECT name FROM shared_groups WHERE id=?", (group_id,)).fetchone()["name"]
    notifications.notify(c, target["id"], "group_invite", f"Invitation to '{gname}'", f"{_name(c, uid)} invited you to the shared group '{gname}'. Open Shared Expenses to accept.", f"invite:{group_id}:{target['id']}")
    dbm.audit(c, uid, "invite", "group", group_id, after={"user": target["id"]}, ip=ip)


def respond_invite(c, uid, group_id, accept, ip=None):
    r = c.execute("SELECT id FROM group_members WHERE group_id=? AND user_id=? AND status='invited'", (group_id, uid)).fetchone()
    if not r:
        raise LookupError("No pending invitation.")
    if accept:
        c.execute("UPDATE group_members SET status='active', joined_at=? WHERE id=?", (dbm.now_iso(), r["id"]))
    else:
        c.execute("DELETE FROM group_members WHERE id=?", (r["id"],))
    dbm.audit(c, uid, "accept_invite" if accept else "decline_invite", "group", group_id, ip=ip)


# ---------------------------------------------------------------- balances
def balances(c, group_id):
    """net[user] in sen: >0 is owed money, <0 owes money. Only PAID settlements count."""
    members = _active_members(c, group_id)
    net = {m: 0 for m in members}
    for r in c.execute("SELECT paid_by, amount FROM shared_expenses WHERE group_id=?", (group_id,)):
        net[r["paid_by"]] = net.get(r["paid_by"], 0) + _sen(r["amount"])
    for r in c.execute("SELECT s.user_id, s.share_amount FROM expense_splits s JOIN shared_expenses e ON e.id=s.shared_expense_id WHERE e.group_id=?", (group_id,)):
        net[r["user_id"]] = net.get(r["user_id"], 0) - _sen(r["share_amount"])
    for r in c.execute("SELECT from_user, to_user, amount FROM settlements WHERE group_id=? AND status='paid'", (group_id,)):
        net[r["from_user"]] = net.get(r["from_user"], 0) + _sen(r["amount"])
        net[r["to_user"]] = net.get(r["to_user"], 0) - _sen(r["amount"])
    return net


def suggest_settlements(net):
    """Greedy minimal list of payments that clears all balances."""
    debtors = sorted([[u, -v] for u, v in net.items() if v < 0], key=lambda x: -x[1])
    creditors = sorted([[u, v] for u, v in net.items() if v > 0], key=lambda x: -x[1])
    out, i, j = [], 0, 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i][1], creditors[j][1])
        if pay > 0:
            out.append({"from_user": debtors[i][0], "to_user": creditors[j][0], "amount": _rm(pay)})
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return out


# ---------------------------------------------------------------- expenses
def split_equal(amount_sen, participants):
    n = len(participants)
    base, rem = divmod(amount_sen, n)
    return {u: base + (1 if i < rem else 0) for i, u in enumerate(participants)}


def add_expense(c, uid, group_id, amount, description, paid_by=None, category="food", date_=None, split_type="equal",
                participants=None, custom_shares=None, ip=None, today=None):
    require_member(c, uid, group_id)
    today = today or date.today()
    amount = ledger.validate_amount(amount)
    category = ledger.validate_category(category)
    d = ledger.validate_date(date_ or today, today)
    description = (description or "").strip()
    if not description:
        raise GroupError("Please describe the expense.")
    members = _active_members(c, group_id)
    paid_by = int(paid_by or uid)
    if paid_by not in members:
        raise GroupError("The payer must be an active member of the group.")
    total = _sen(amount)
    if split_type == "equal":
        parts = [int(p) for p in (participants or members)]
        if not parts or any(p not in members for p in parts) or len(set(parts)) != len(parts):
            raise GroupError("Participants must be distinct active members.")
        shares = split_equal(total, parts)
    elif split_type == "custom":
        if not custom_shares:
            raise GroupError("Provide an amount for each participant.")
        shares = {}
        for k, v in custom_shares.items():
            k = int(k)
            if k not in members:
                raise GroupError("Participants must be active members of the group.")
            s = _sen(ledger.validate_amount(v)) if float(v) > 0 else 0
            shares[k] = s
        if sum(shares.values()) != total:
            raise GroupError(f"Custom amounts add up to RM{_rm(sum(shares.values())):.2f} but the bill is RM{amount:.2f}.")
    else:
        raise GroupError("Split type must be 'equal' or 'custom'.")
    eid = c.execute(
        "INSERT INTO shared_expenses(group_id,paid_by,amount,description,category,date,split_type,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (group_id, paid_by, amount, description[:100], category, d.isoformat(), split_type, uid, dbm.now_iso())).lastrowid
    gname = c.execute("SELECT name FROM shared_groups WHERE id=?", (group_id,)).fetchone()["name"]
    for u, s in shares.items():
        c.execute("INSERT INTO expense_splits(shared_expense_id,user_id,share_amount) VALUES(?,?,?)", (eid, u, _rm(s)))
        if s > 0:  # one personal-ledger row per participant: their share only
            ledger.add_expense(c, u, _rm(s), category, f"{description} (share)", None, d, source="group", ip=ip, shared_expense_id=eid, today=today)
            alerts.after_expense(c, u, category, today)
            if u != uid:
                notifications.notify(c, u, "group_expense", f"New shared expense in '{gname}'",
                                     f"{_name(c, uid)} added '{description}' (RM{amount:.2f}). Your share is RM{_rm(s):.2f}.", f"gexp:{eid}:{u}")
    dbm.audit(c, uid, "create", "shared_expense", eid, after={"group": group_id, "amount": amount, "paid_by": paid_by, "shares": {str(k): _rm(v) for k, v in shares.items()}}, ip=ip)
    return eid


def delete_expense(c, uid, group_id, expense_id, ip=None):
    require_member(c, uid, group_id)
    e = c.execute("SELECT * FROM shared_expenses WHERE id=? AND group_id=?", (expense_id, group_id)).fetchone()
    if not e:
        raise LookupError("Expense not found.")
    if uid not in (e["created_by"], e["paid_by"]):
        raise PermissionError("Only the person who added or paid for this expense can delete it.")
    c.execute("DELETE FROM shared_expenses WHERE id=?", (expense_id,))  # cascades to splits AND the personal ledger rows
    dbm.audit(c, uid, "delete", "shared_expense", expense_id, before=dict(e), ip=ip)


# ---------------------------------------------------------------- settlements
def create_settlement(c, uid, group_id, from_user, to_user, amount, ip=None):
    """Debtor records 'I paid' (status pending, receiver confirms). The receiver may also record it as already paid."""
    require_member(c, uid, group_id)
    members = _active_members(c, group_id)
    from_user, to_user = int(from_user), int(to_user)
    if from_user == to_user or from_user not in members or to_user not in members:
        raise GroupError("Settlement must be between two different active members.")
    if uid not in (from_user, to_user):
        raise PermissionError("You can only record settlements you are part of.")
    amount = ledger.validate_amount(amount)
    owed = -balances(c, group_id).get(from_user, 0)
    owed -= sum(_sen(r["amount"]) for r in c.execute("SELECT amount FROM settlements WHERE group_id=? AND from_user=? AND to_user=? AND status='pending'", (group_id, from_user, to_user)))
    if _sen(amount) > owed:
        raise GroupError(f"That is more than the outstanding amount (RM{_rm(max(owed, 0)):.2f}).")
    paid_now = uid == to_user
    sid = c.execute("INSERT INTO settlements(group_id,from_user,to_user,amount,status,created_at,paid_at) VALUES(?,?,?,?,?,?,?)",
                    (group_id, from_user, to_user, amount, "paid" if paid_now else "pending", dbm.now_iso(), dbm.now_iso() if paid_now else None)).lastrowid
    if not paid_now:
        notifications.notify(c, to_user, "settlement", "Payment to confirm", f"{_name(c, from_user)} says they paid you RM{amount:.2f}. Please confirm in Shared Expenses.", f"settle:{sid}")
    dbm.audit(c, uid, "create", "settlement", sid, after={"group": group_id, "from": from_user, "to": to_user, "amount": amount, "paid": paid_now}, ip=ip)
    return sid


def mark_paid(c, uid, settlement_id, ip=None):
    s = c.execute("SELECT * FROM settlements WHERE id=?", (settlement_id,)).fetchone()
    if not s:
        raise LookupError("Settlement not found.")
    require_member(c, uid, s["group_id"])
    if uid != s["to_user"]:
        raise PermissionError("Only the person who received the money can confirm it.")
    if s["status"] == "paid":
        raise GroupError("Already marked as paid.")
    c.execute("UPDATE settlements SET status='paid', paid_at=? WHERE id=?", (dbm.now_iso(), settlement_id))
    notifications.notify(c, s["from_user"], "settlement", "Payment confirmed", f"{_name(c, uid)} confirmed your RM{s['amount']:.2f} payment.", f"settled:{settlement_id}")
    dbm.audit(c, uid, "mark_paid", "settlement", settlement_id, before=dict(s), ip=ip)


# ---------------------------------------------------------------- views
def list_groups(c, uid):
    rows = c.execute("SELECT g.id, g.name, m.status FROM group_members m JOIN shared_groups g ON g.id=m.group_id WHERE m.user_id=? ORDER BY g.id DESC", (uid,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        if r["status"] == "active":
            d["my_balance"] = _rm(balances(c, r["id"]).get(uid, 0))
            d["members"] = len(_active_members(c, r["id"]))
        else:
            inv = c.execute("SELECT invited_by FROM group_members WHERE group_id=? AND user_id=?", (r["id"], uid)).fetchone()
            d["invited_by"] = _name(c, inv["invited_by"]) if inv and inv["invited_by"] else None
        out.append(d)
    return out


def group_detail(c, uid, group_id):
    require_member(c, uid, group_id)
    ensure_code(c, group_id)
    g = c.execute("SELECT * FROM shared_groups WHERE id=?", (group_id,)).fetchone()
    members = _active_members(c, group_id)
    names = {m: _name(c, m) for m in members}
    net = balances(c, group_id)
    expenses = []
    for e in c.execute("SELECT * FROM shared_expenses WHERE group_id=? ORDER BY date DESC, id DESC", (group_id,)).fetchall():
        splits = c.execute("SELECT user_id, share_amount FROM expense_splits WHERE shared_expense_id=?", (e["id"],)).fetchall()
        expenses.append({**dict(e), "paid_by_name": names.get(e["paid_by"], _name(c, e["paid_by"])),
                         "splits": [{"user_id": s["user_id"], "name": names.get(s["user_id"], _name(c, s["user_id"])), "share": s["share_amount"]} for s in splits],
                         "can_delete": uid in (e["created_by"], e["paid_by"])})
    settles = [dict(s) | {"from_name": _name(c, s["from_user"]), "to_name": _name(c, s["to_user"]), "can_confirm": s["status"] == "pending" and s["to_user"] == uid}
               for s in c.execute("SELECT * FROM settlements WHERE group_id=? ORDER BY id DESC", (group_id,)).fetchall()]
    sugg = [dict(s) | {"from_name": names[s["from_user"]], "to_name": names[s["to_user"]]} for s in suggest_settlements(net)]
    pending = [m["user_id"] for m in c.execute("SELECT user_id FROM group_members WHERE group_id=? AND status='invited'", (group_id,))]
    return {"group": dict(g), "me": uid, "is_owner": g["created_by"] == uid, "members": [{"user_id": m, "name": names[m], "balance": _rm(net.get(m, 0))} for m in members],
            "invited": [_name(c, p) for p in pending], "expenses": expenses, "settlements": settles, "suggested": sugg}
