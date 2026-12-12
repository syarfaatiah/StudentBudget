"""JSON REST API. Every student endpoint is scoped to session user id (ownership is enforced in SQL, never from client input)."""
import csv
import io
import math
import re
import secrets
from datetime import date, datetime, timedelta
from functools import wraps

from flask import Blueprint, Response, current_app, g, jsonify, request, session

from app import config
from app import db as dbm
from app import security
from app.integrations import calendar_ics, maps
from app.integrations import notify as telegram
from app.security import current_user, login_required, student_required
from app.services import analytics, budgets, groups, ledger, notifications, periods, receipts
from app.services import debts as debts_svc
from app.services import telegram_bot
from app.services.chat import ChatService

bp = Blueprint("api", __name__, url_prefix="/api")
_chat = None


def chat_service():
    global _chat
    if _chat is None:
        _chat = ChatService()
    return _chat


def today():
    t = current_app.config.get("TODAY")
    return date.fromisoformat(t) if t else date.today()


def _rollback():
    db = g.get("db")
    if db is not None:
        db.rollback()


def api(fn):
    """Uniform error mapping -> JSON {error}. Validation problems are 400, missing/foreign objects 404, forbidden 403."""
    @wraps(fn)
    def w(*a, **kw):
        try:
            return fn(*a, **kw)
        except (ledger.ValidationError, groups.GroupError, receipts.ReceiptError, ValueError) as e:
            _rollback()   # the error is handled here, so Flask would otherwise COMMIT whatever was written before it
            return jsonify(error=str(e)), 400
        except LookupError as e:
            _rollback()
            return jsonify(error=str(e).strip("'\"")), 404
        except PermissionError as e:
            _rollback()
            return jsonify(error=str(e)), 403
    return w


def body():
    return request.get_json(silent=True) or {}


def me():
    return current_user()["id"]


def ip():
    return security.log_ip()


# ------------------------------------------------------------------ auth
@bp.post("/auth/register")
@api
def register():
    d = body()
    if d.get("password") != d.get("confirm", d.get("password")):
        raise ValueError("Passwords do not match.")
    if security.throttled("reg:" + (ip() or "")):
        return jsonify(error="Too many attempts. Try again later."), 429
    try:
        uid = security.create_user(g.db, d.get("username"), d.get("email"), d.get("password"), "student", d.get("display_name"), d.get("university") or config.CAMPUS_NAME)
    except ValueError:
        security.record_fail("reg:" + (ip() or ""))  # only failed sign-ups count (stops username/e-mail probing)
        raise
    session.clear()
    session["uid"] = uid
    session.permanent = True
    return jsonify(ok=True, redirect="/profile?welcome=1"), 201


@bp.post("/auth/login")
def login():
    d = body()
    ident = (d.get("username") or "").strip()
    key = f"{ident.lower()}|{ip()}"
    if security.throttled(key):
        return jsonify(error="Too many failed attempts. Please wait 10 minutes."), 429
    u = g.db.execute("SELECT * FROM users WHERE (username=? OR email=?) AND is_active=1", (ident, ident.lower())).fetchone()
    if not u or not security.verify_password(u["password_hash"], d.get("password") or ""):
        security.record_fail(key)
        dbm.audit(g.db, u["id"] if u else None, "login_failed", "user", u["id"] if u else None, ip=ip())
        return jsonify(error="Incorrect username or password."), 401
    security.clear_fails(key)
    csrf = session.get("csrf")
    session.clear()
    session["uid"] = u["id"]
    session["csrf"] = csrf or secrets.token_urlsafe(24)
    session.permanent = True
    dbm.audit(g.db, u["id"], "login", "user", u["id"], ip=ip())
    return jsonify(ok=True, role=u["role"], redirect="/admin" if u["role"] == "admin" else "/dashboard")


@bp.post("/auth/logout")
def logout():
    session.clear()
    return jsonify(ok=True)


@bp.get("/me")
@login_required
def whoami():
    u = current_user()
    p = periods.get_profile(g.db, u["id"])
    return jsonify(id=u["id"], username=u["username"], role=u["role"], display_name=p["display_name"] if p else None,
                   unread=notifications.unread_count(g.db, u["id"]), categories=config.CATEGORIES)


# ------------------------------------------------------------------ profile
PROFILE_FIELDS = ("display_name", "university", "monthly_allowance", "opening_balance", "period_start_day", "next_allowance_date",
                  "auto_confirm_high", "notify_telegram", "notify_daily_summary", "daily_summary_hour", "low_balance_threshold", "welfare_opt_in", "notify_log_reminder", "log_reminder_hour")


@bp.get("/profile")
@student_required
def get_profile():
    p = dict(periods.get_profile(g.db, me()))
    p["telegram_linked"] = bool(p.pop("telegram_chat_id"))
    p["telegram_bot_configured"] = bool(config.TELEGRAM_BOT_TOKEN)
    p["maps_configured"] = bool(config.GOOGLE_MAPS_API_KEY)
    return jsonify(p)


@bp.put("/profile")
@student_required
@api
def put_profile():
    d, p = body(), periods.get_profile(g.db, me())
    new = {}
    for k in PROFILE_FIELDS:
        new[k] = d.get(k, p[k])
    new["display_name"] = (str(new["display_name"] or "").strip() or p["display_name"])[:40]
    new["university"] = (str(new["university"] or "")[:60]) or None
    for k in ("monthly_allowance", "opening_balance", "low_balance_threshold"):
        try:
            new[k] = float(new[k] or 0)
        except (TypeError, ValueError):
            raise ValueError(f"{k.replace('_', ' ')} must be a number.")
        if not math.isfinite(new[k]):
            raise ValueError(f"{k.replace('_', ' ')} must be a number.")
    if new["monthly_allowance"] < 0 or new["low_balance_threshold"] < 0 or new["low_balance_threshold"] > 100000 or new["monthly_allowance"] > 100000 or abs(new["opening_balance"]) > 1e6:
        raise ValueError("Amounts are out of range.")
    try:
        new["period_start_day"] = int(new["period_start_day"])
        new["daily_summary_hour"] = int(new["daily_summary_hour"])
        new["log_reminder_hour"] = int(new["log_reminder_hour"])
    except (TypeError, ValueError):
        raise ValueError("Start day and summary hour must be whole numbers.")
    if not 1 <= new["period_start_day"] <= 28:
        raise ValueError("Budget period start day must be between 1 and 28.")
    if not 0 <= new["log_reminder_hour"] <= 23:
        raise ValueError("Reminder hour must be between 0 and 23.")
    if not 0 <= new["daily_summary_hour"] <= 23:
        raise ValueError("Summary hour must be between 0 and 23.")
    nad = (new["next_allowance_date"] or "").strip() or None
    if nad:
        try:
            if date.fromisoformat(nad) <= today():
                raise ValueError("Next allowance date must be in the future (or leave it empty).")
        except ValueError as e:
            raise ValueError(str(e) if "future" in str(e) else "Next allowance date must be YYYY-MM-DD.")
    new["next_allowance_date"] = nad
    for k in ("auto_confirm_high", "notify_telegram", "notify_daily_summary", "welfare_opt_in", "notify_log_reminder"):
        new[k] = 1 if new[k] in (1, True, "1", "true", "on") else 0
    sets = ", ".join(f"{k}=?" for k in PROFILE_FIELDS)
    g.db.execute(f"UPDATE user_profiles SET {sets} WHERE user_id=?", (*[new[k] for k in PROFILE_FIELDS], me()))
    dbm.audit(g.db, me(), "update", "profile", me(), before={k: p[k] for k in PROFILE_FIELDS}, after=new, ip=ip())
    return get_profile()


@bp.post("/profile/telegram-code")
@student_required
def new_telegram_code():
    code = secrets.token_hex(3).upper()
    g.db.execute("UPDATE user_profiles SET telegram_link_code=?, telegram_chat_id=NULL WHERE user_id=?", (code, me()))
    return jsonify(code=code)


@bp.post("/profile/telegram-test")
@student_required
@api
def telegram_test():
    p = periods.get_profile(g.db, me())
    if not config.TELEGRAM_BOT_TOKEN:
        raise ValueError("The Telegram bot token is not configured on the server (see README).")
    if not p["telegram_chat_id"]:
        raise ValueError("Link Telegram first: send /start YOURCODE to the bot.")
    ok, info = telegram.send_telegram(p["telegram_chat_id"], "StudentBudget test message. Notifications are working.")
    if not ok:
        raise ValueError(f"Telegram refused the message: {info}")
    return jsonify(ok=True)


# ------------------------------------------------------------------ transactions + income
@bp.get("/transactions")
@student_required
@api
def list_tx():
    a = request.args
    rows, n, total = ledger.list_transactions(g.db, me(), a.get("category") or None, a.get("from") or None, a.get("to") or None,
                                              a.get("min") or None, a.get("max") or None, (a.get("q") or "").strip()[:60] or None,
                                              a.get("limit", 50), a.get("offset", 0))
    return jsonify(items=rows, count=n, total=total)


@bp.post("/transactions")
@student_required
@api
def add_tx():
    d = body()
    if not d.get("force") and ledger.find_recent_duplicate(g.db, me(), d.get("amount"), d.get("category"), d.get("date") or today(), d.get("description")):
        return jsonify(error="Duplicate: an identical expense was saved a moment ago, so this one was not saved again.", duplicate=True), 409
    tx = ledger.add_expense(g.db, me(), d.get("amount"), d.get("category"), d.get("description"), d.get("merchant"), d.get("date"),
                            source="manual", place_id=d.get("place_id"), location_name=d.get("location_name"), ip=ip(), today=today())
    if tx["merchant"]:
        ledger.remember_category(g.db, me(), tx["merchant"], tx["category"])
    from app.services import alerts
    ba, low = alerts.after_expense(g.db, me(), tx["category"], today())
    return jsonify(transaction=tx, alerts=ba, low_balance=low), 201


@bp.put("/transactions/<int:tid>")
@student_required
@api
def edit_tx(tid):
    d = body()
    tx = ledger.update_transaction(g.db, me(), tid, d, ip=ip(), today=today())
    if tx["merchant"] and "category" in d:
        ledger.remember_category(g.db, me(), tx["merchant"], tx["category"])  # student's correction is remembered
    from app.services import alerts
    alerts.after_expense(g.db, me(), tx["category"], today())
    return jsonify(transaction=tx)


@bp.delete("/transactions/<int:tid>")
@student_required
@api
def del_tx(tid):
    ledger.delete_transaction(g.db, me(), tid, ip=ip())
    return jsonify(ok=True)


@bp.get("/income")
@student_required
def list_income():
    rows = g.db.execute("SELECT * FROM income WHERE user_id=? ORDER BY date DESC, id DESC LIMIT 100", (me(),)).fetchall()
    return jsonify(items=[dict(r) for r in rows])


@bp.post("/income")
@student_required
@api
def add_inc():
    d = body()
    return jsonify(income=ledger.add_income(g.db, me(), d.get("amount"), d.get("source") or "allowance", d.get("date"), d.get("note"), ip=ip(), today=today())), 201


@bp.put("/income/<int:iid>")
@student_required
@api
def edit_inc(iid):
    return jsonify(income=ledger.update_income(g.db, me(), iid, body(), ip=ip(), today=today()))


@bp.delete("/income/<int:iid>")
@student_required
@api
def del_inc(iid):
    ledger.delete_income(g.db, me(), iid, ip=ip())
    return jsonify(ok=True)


@bp.get("/export.csv")
@student_required
def export_csv():
    rows = g.db.execute("SELECT date, 'expense' type, category, amount, description, merchant, location_name, source FROM transactions WHERE user_id=? "
                        "UNION ALL SELECT date, 'income', source, amount, note, NULL, NULL, entry_source FROM income WHERE user_id=? ORDER BY date", (me(), me())).fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["date", "type", "category", "amount_rm", "description", "merchant", "location", "source"])
    for r in rows:
        w.writerow([("'" + str(v)) if isinstance(v, str) and v[:1] in "=+-@" else v for v in tuple(r)])  # neutralise spreadsheet formulas
    dbm.audit(g.db, me(), "export", "ledger", None, ip=ip())
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=studentbudget_export.csv"})


# ------------------------------------------------------------------ budgets / dashboard / analytics
@bp.get("/budget")
@student_required
def get_budget():
    return jsonify(budgets.status(g.db, me(), today()))


@bp.put("/budget")
@student_required
@api
def put_budget():
    d = body()
    return jsonify(budgets.set_budget(g.db, me(), d.get("total_limit"), d.get("categories") or {}, today(), ip()))


@bp.get("/burn-rate")
@student_required
def burn():
    return jsonify(periods.burn_rate(g.db, me(), today()))


@bp.get("/afford")
@student_required
@api
def afford():
    amt = ledger.validate_amount(request.args.get("amount"))
    return jsonify(periods.afford(g.db, me(), amt, today()))


@bp.post("/what-if")
@student_required
@api
def what_if():
    d = body()
    cat = ledger.validate_category(d.get("category"))
    pct = float(d["percent"]) if d.get("percent") not in (None, "") else None
    tpw = float(d["times_per_week"]) if d.get("times_per_week") not in (None, "") else None
    if pct is None and tpw is None:
        raise ValueError("Give a percentage or times per week to cut.")
    if pct is not None and not 0 < pct <= 100:
        raise ValueError("Percentage must be between 1 and 100.")
    return jsonify(analytics.what_if_category(g.db, me(), today(), cat, pct, tpw))


@bp.get("/peer")
@student_required
def peer():
    from app.services import peer as peer_svc
    c, uid, t = g.db, me(), today()
    p = periods.get_profile(c, uid)
    start, _ = periods.period_bounds(t, p["period_start_day"])
    _, _, by_cat = ledger.totals(c, uid, start, t)
    return jsonify(peer_svc.compare(by_cat) or {"rows": []})


@bp.get("/insights")
@student_required
@api
def insights():
    from app.services import insights as ins
    a = request.args
    cuts = {}
    for part in (a.get("cuts") or "").split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            try:
                cuts[k.strip()] = float(v) / 100
            except ValueError:
                raise ValueError("cuts must look like food:20,transport:10")
    return jsonify(ins.build(g.db, me(), today(), a.get("tf", "weekly"), a.get("phase", "mid"), cuts))


def _advice_payload(style):
    from app.nlu import advice_text
    from app.services import insights as ins
    if style not in ("auto", "en", "bm", "rojak"):
        raise ValueError("style must be auto, en, bm or rojak.")
    st = advice_text.recent_style(g.db, me()) if style == "auto" else style
    d = ins.build(g.db, me(), today(), "monthly", "mid")
    from app.ml import bandit
    rk = bandit.ranker(g.db, me())
    ls = advice_text.lines(d, st, rk)
    return st, d, ls, advice_text, [k for k, _ in advice_text.top_keyed(d, st, rk)] if d["has_data"] and d["totals"]["actual"] > 0 else []


@bp.get("/advice")
@student_required
@api
def advice():
    st, d, ls, at, keys = _advice_payload(request.args.get("style", "auto"))
    return jsonify(style=st, lines=[{"kind": k, "text": t} for k, t in ls], has_data=d["has_data"] and d["totals"]["actual"] > 0, action_keys=keys)


@bp.post("/advice/notify")
@student_required
@api
def advice_notify():
    st, d, ls, at, _k = _advice_payload(body().get("style", "auto"))
    if not (d["has_data"] and d["totals"]["actual"] > 0):
        raise ValueError("Log some spending first, then I can send advice.")
    created = notifications.notify(g.db, me(), "advice", at.TITLE[st], at.short(d, st), f"advice-now:{today().isoformat()}:{st}")
    return jsonify(created=bool(created), style=st)


@bp.get("/dashboard")
@student_required
def dashboard():
    c, uid, t = g.db, me(), today()
    p = periods.get_profile(c, uid)
    start, end = periods.period_bounds(t, p["period_start_day"])
    inc, spent, by_cat = ledger.totals(c, uid, start, t)
    fc = analytics.forecast(c, uid, t)
    n_tx = c.execute("SELECT COUNT(*) n FROM transactions WHERE user_id=?", (uid,)).fetchone()["n"]
    recent, _, _ = ledger.list_transactions(c, uid, limit=6)
    return jsonify(
        has_data=n_tx > 0, period={"start": start.isoformat(), "end": end.isoformat()}, income=inc, spent=spent, by_category=by_cat,
        burn=periods.burn_rate(c, uid, t), budget=budgets.status(c, uid, t), forecast=fc, risk=analytics.risk_level(fc),
        weekly=analytics.weekly_totals(c, uid, t, 8), recent=recent, unread=notifications.unread_count(c, uid),
        daily=[{"date": (t - timedelta(days=i)).isoformat(), "spent": v} for i, v in
               zip(range(29, -1, -1), ledger.daily_expenses(c, uid, t - timedelta(days=29), t))],
    )


@bp.get("/analytics")
@student_required
def analytics_view():
    c, uid, t = g.db, me(), today()
    lang = request.args.get("lang", "en")
    return jsonify(
        forecast=analytics.forecast(c, uid, t), risk=analytics.risk_level(analytics.forecast(c, uid, t)),
        trend=analytics.trend_comparison(c, uid, t), periods=analytics.period_totals(c, uid, t, 6),
        frequency=analytics.category_frequency(c, uid, t - timedelta(days=29), t),
        unusual=analytics.unusual_spending(c, uid, t), savings=analytics.saving_suggestions(c, uid, t),
        insights=analytics.coaching_insights(c, uid, t, lang),
        goals=[_goal_view(r) for r in c.execute("SELECT * FROM goals WHERE user_id=? ORDER BY id DESC", (uid,))],
    )


def _goal_view(r):
    saved, target = float(r["saved"] or 0), float(r["target"])
    return {"id": r["id"], "name": r["name"], "target": target, "months": r["months"], "saved": round(saved, 2),
            "remaining": round(max(target - saved, 0), 2), "pct": round(min(saved / target * 100, 100), 1) if target else 0,
            "monthly_needed": round(target / r["months"], 2), "created_at": r["created_at"]}


@bp.get("/goals")
@student_required
def list_goals():
    rows = g.db.execute("SELECT * FROM goals WHERE user_id=? ORDER BY id DESC", (me(),)).fetchall()
    return jsonify(items=[_goal_view(r) for r in rows])


@bp.post("/goals")
@student_required
@api
def add_goal():
    d = body()
    target = ledger.validate_amount(d.get("target"))
    try:
        months = int(d.get("months") or 0)
    except (TypeError, ValueError):
        months = 0
    name = (d.get("name") or "").strip()[:40]
    if not name or not 1 <= months <= 120:
        raise ValueError("Give a goal name and a number of months between 1 and 120.")
    gid = g.db.execute("INSERT INTO goals(user_id,name,target,months,created_at) VALUES(?,?,?,?,?)", (me(), name, target, months, dbm.now_iso())).lastrowid
    dbm.audit(g.db, me(), "create", "goal", gid, after={"name": name, "target": target, "months": months}, ip=ip())
    return jsonify(id=gid, monthly_needed=round(target / months, 2)), 201


def _own_goal(gid):
    r = g.db.execute("SELECT * FROM goals WHERE id=? AND user_id=?", (gid, me())).fetchone()
    if not r:
        raise LookupError("Goal not found.")
    return r


@bp.post("/goals/<int:gid>/contribute")
@student_required
@api
def goal_contribute(gid):
    """Add money you have set aside for this goal. It tracks progress only; it is NOT an expense and does not change your balance."""
    r = _own_goal(gid)
    amt = ledger.validate_amount(body().get("amount"))
    saved = round(float(r["saved"]) + amt, 2)
    g.db.execute("UPDATE goals SET saved=? WHERE id=? AND user_id=?", (saved, gid, me()))
    dbm.audit(g.db, me(), "update", "goal", gid, before={"saved": r["saved"]}, after={"saved": saved}, ip=ip())
    return jsonify(goal=_goal_view(_own_goal(gid)))


@bp.put("/goals/<int:gid>")
@student_required
@api
def goal_edit(gid):
    r = _own_goal(gid)
    d = body()
    saved = float(r["saved"])
    if "saved" in d:
        try:
            saved = round(float(d["saved"]), 2)
        except (TypeError, ValueError):
            raise ValueError("Saved amount must be a number.")
        if not math.isfinite(saved) or saved < 0 or saved > ledger.MAX_AMOUNT:
            raise ValueError("Saved amount must be between 0 and 1,000,000.")
    target = ledger.validate_amount(d["target"]) if "target" in d else r["target"]
    name = (str(d.get("name", r["name"])) or "").strip()[:40] or r["name"]
    months = int(d["months"]) if "months" in d else r["months"]
    if not 1 <= months <= 120:
        raise ValueError("Months must be between 1 and 120.")
    g.db.execute("UPDATE goals SET name=?,target=?,months=?,saved=? WHERE id=? AND user_id=?", (name, target, months, saved, gid, me()))
    dbm.audit(g.db, me(), "update", "goal", gid, before=dict(r), after={"name": name, "target": target, "months": months, "saved": saved}, ip=ip())
    return jsonify(goal=_goal_view(_own_goal(gid)))


@bp.delete("/goals/<int:gid>")
@student_required
@api
def del_goal(gid):
    if g.db.execute("DELETE FROM goals WHERE id=? AND user_id=?", (gid, me())).rowcount == 0:
        raise LookupError("Goal not found.")
    return jsonify(ok=True)


# ------------------------------------------------------------------ chat
@bp.post("/chat")
@student_required
@api
def chat():
    d = body()
    res = chat_service().handle(g.db, current_user(), d.get("message"), today(), d.get("lang"), "web", bool(d.get("voice")), ip())
    return jsonify(res)


@bp.post("/chat/confirm")
@student_required
@api
def chat_confirm():
    d = body()
    if d.get("decision") not in ("confirm", "cancel"):
        raise ValueError("decision must be 'confirm' or 'cancel'.")
    edits = d.get("edits") or {}
    res = chat_service().confirm_pending(g.db, current_user(), int(d.get("pending_id") or 0), d["decision"], edits, today(), ip())
    if d["decision"] == "confirm" and edits.get("category") and "items" not in edits:
        m = edits.get("merchant")
        if m:
            ledger.remember_category(g.db, me(), m, edits["category"])
    return jsonify(res)


@bp.get("/chat/history")
@student_required
def chat_history():
    rows = g.db.execute("SELECT message, response, intent, confidence, decision, created_at FROM chatbot_interactions WHERE user_id=? ORDER BY id DESC LIMIT 30", (me(),)).fetchall()
    return jsonify(items=[dict(r) for r in reversed(rows)])


# ------------------------------------------------------------------ groups
@bp.get("/groups")
@student_required
def groups_list():
    return jsonify(items=groups.list_groups(g.db, me()))


@bp.post("/groups")
@student_required
@api
def groups_create():
    return jsonify(id=groups.create_group(g.db, me(), body().get("name"), ip())), 201


@bp.post("/groups/join")
@student_required
@api
def groups_join():
    key = "join:" + str(me())
    if security.throttled(key):
        return jsonify(error="Too many wrong codes. Try again later."), 429
    try:
        gid = groups.join_by_code(g.db, me(), body().get("code"), ip())
    except groups.GroupError:
        security.record_fail(key)
        raise
    return jsonify(id=gid), 201


@bp.post("/groups/<int:gid>/code/reset")
@student_required
@api
def groups_reset_code(gid):
    return jsonify(code=groups.reset_code(g.db, me(), gid, ip()))


@bp.get("/groups/<int:gid>")
@student_required
@api
def groups_detail(gid):
    return jsonify(groups.group_detail(g.db, me(), gid))


@bp.post("/groups/<int:gid>/invite")
@student_required
@api
def groups_invite(gid):
    groups.invite(g.db, me(), gid, body().get("identifier"), ip())
    return jsonify(ok=True)


@bp.post("/groups/<int:gid>/respond")
@student_required
@api
def groups_respond(gid):
    groups.respond_invite(g.db, me(), gid, bool(body().get("accept")), ip())
    return jsonify(ok=True)


@bp.post("/groups/<int:gid>/expenses")
@student_required
@api
def groups_add_expense(gid):
    d = body()
    eid = groups.add_expense(g.db, me(), gid, d.get("amount"), d.get("description"), d.get("paid_by"), d.get("category") or "food", d.get("date"),
                             d.get("split_type") or "equal", d.get("participants"), d.get("custom_shares"), ip(), today())
    return jsonify(id=eid), 201


@bp.delete("/groups/<int:gid>/expenses/<int:eid>")
@student_required
@api
def groups_del_expense(gid, eid):
    groups.delete_expense(g.db, me(), gid, eid, ip())
    return jsonify(ok=True)


@bp.post("/groups/<int:gid>/settlements")
@student_required
@api
def groups_settle(gid):
    d = body()
    return jsonify(id=groups.create_settlement(g.db, me(), gid, d.get("from_user"), d.get("to_user"), d.get("amount"), ip())), 201


@bp.post("/settlements/<int:sid>/paid")
@student_required
@api
def settle_paid(sid):
    groups.mark_paid(g.db, me(), sid, ip())
    return jsonify(ok=True)


# ------------------------------------------------------------------ receipts
@bp.post("/receipts")
@student_required
@api
def receipt_upload():
    f = request.files.get("file")
    if not f:
        raise ValueError("Choose a receipt image first.")
    return jsonify(receipts.process_upload(g.db, me(), f, today())), 201


@bp.post("/receipts/text")
@student_required
@api
def receipt_text():
    return jsonify(receipts.process_text(g.db, me(), body().get("text"), today())), 201


@bp.get("/receipts")
@student_required
def receipt_list():
    return jsonify(items=receipts.list_receipts(g.db, me()), ocr_available=receipts.ocr.ocr_available())


@bp.post("/receipts/<int:rid>/confirm")
@student_required
@api
def receipt_confirm(rid):
    tx = receipts.confirm(g.db, me(), rid, body(), ip(), today())
    from app.services import alerts
    ba, low = alerts.after_expense(g.db, me(), tx["category"], today())
    return jsonify(transaction=tx, alerts=ba, low_balance=low)


@bp.delete("/receipts/<int:rid>")
@student_required
@api
def receipt_discard(rid):
    receipts.discard(g.db, me(), rid)
    return jsonify(ok=True)


# ------------------------------------------------------------------ debts / IOUs (separate from the ledger balance)
def _debt_json(r):
    d = dict(r)
    d["remaining"] = round(d["amount"] - d["paid"], 2)
    return d


@bp.get("/debts")
@student_required
def debts_list():
    rows = [_debt_json(r) for r in g.db.execute("SELECT * FROM debts WHERE user_id=? ORDER BY settled_at IS NOT NULL, id DESC", (me(),)).fetchall()]
    openr = [r for r in rows if not r["settled_at"]]
    return jsonify(items=rows,
                   i_owe=round(sum(r["remaining"] for r in openr if r["direction"] == "owe"), 2),
                   owed_to_me=round(sum(r["remaining"] for r in openr if r["direction"] == "owed"), 2))


@bp.post("/debts")
@student_required
@api
def debts_add():
    d = body()
    person = re.sub(r"\s+", " ", (d.get("person") or "").strip())[:40]
    if not person:
        raise ValueError("Enter who the debt is with.")
    if d.get("direction") not in ("owe", "owed"):
        raise ValueError("Choose whether you owe them or they owe you.")
    amt = ledger.validate_amount(d.get("amount"))
    rid = g.db.execute("INSERT INTO debts(user_id,person,direction,amount,created_at) VALUES(?,?,?,?,?)",
                       (me(), person, d["direction"], round(amt, 2), date.today().isoformat())).lastrowid
    return jsonify(id=rid), 201


@bp.post("/debts/<int:did>/pay")
@student_required
@api
def debts_pay(did):
    """Settle a debt (fully or partly). This moves real money, so it also writes to the ledger:
    you paid -> expense (other), they paid you -> income."""
    r = g.db.execute("SELECT * FROM debts WHERE id=? AND user_id=? AND settled_at IS NULL", (did, me())).fetchone()
    if not r:
        raise LookupError("Debt not found or already settled.")
    raw = body().get("amount")
    amount = None if raw in (None, "") else ledger.validate_amount(raw)
    pay, done, remaining = debts_svc.pay_row(g.db, me(), r, amount, today(), ip=ip())
    return jsonify(ok=True, settled=done, paid=pay, remaining=remaining, direction=r["direction"],
                   balance=ledger.ledger_balance(g.db, me(), today()))


@bp.delete("/debts/<int:did>")
@student_required
@api
def debts_del(did):
    if g.db.execute("DELETE FROM debts WHERE id=? AND user_id=?", (did, me())).rowcount == 0:
        raise LookupError("Debt not found.")
    return jsonify(ok=True)


# ------------------------------------------------------------------ notifications, reminders, places
@bp.get("/notifications")
@student_required
def notif_list():
    return jsonify(items=notifications.list_for(g.db, me()), unread=notifications.unread_count(g.db, me()))


@bp.post("/notifications/read")
@student_required
def notif_read():
    ids = [int(i) for i in (body().get("ids") or []) if str(i).isdigit()]
    notifications.mark_read(g.db, me(), ids or None)
    return jsonify(ok=True)


@bp.get("/reminders")
@student_required
def reminders_list():
    rows = g.db.execute("SELECT * FROM reminders WHERE user_id=? ORDER BY due_date", (me(),)).fetchall()
    return jsonify(items=[dict(r) for r in rows])


@bp.post("/reminders")
@student_required
@api
def reminders_add():
    d = body()
    title = (d.get("title") or "").strip()[:60]
    try:
        due = date.fromisoformat(d.get("due_date") or "")
    except ValueError:
        raise ValueError("Due date must be YYYY-MM-DD.")
    amt = ledger.validate_amount(d["amount"]) if d.get("amount") not in (None, "") else None
    if not title:
        raise ValueError("Give the reminder a title.")
    rid = g.db.execute("INSERT INTO reminders(user_id,title,due_date,amount) VALUES(?,?,?,?)", (me(), title, due.isoformat(), amt)).lastrowid
    return jsonify(id=rid), 201


@bp.delete("/reminders/<int:rid>")
@student_required
@api
def reminders_del(rid):
    if g.db.execute("DELETE FROM reminders WHERE id=? AND user_id=?", (rid, me())).rowcount == 0:
        raise LookupError("Reminder not found.")
    return jsonify(ok=True)


@bp.get("/reminders.ics")
@student_required
def reminders_ics():
    rows = g.db.execute("SELECT * FROM reminders WHERE user_id=? ORDER BY due_date", (me(),)).fetchall()
    return Response(calendar_ics.build_ics([dict(r) for r in rows]), mimetype="text/calendar", headers={"Content-Disposition": "attachment; filename=studentbudget.ics"})


@bp.get("/places/nearby")
@student_required
@api
def places_nearby():
    q = (request.args.get("q") or "").strip()[:80]
    lat = request.args.get("lat", type=float)
    lng = request.args.get("lng", type=float)
    if lat is not None and not (-90 <= lat <= 90 and -180 <= (lng if lng is not None else 0) <= 180):
        raise ValueError("Invalid coordinates.")
    if q:
        res = maps.search_places(q, lat, lng, cheap_only=request.args.get("cheap") == "1")
    else:
        budget = request.args.get("budget", type=float) or periods.burn_rate(g.db, me(), today())["safe_daily_limit"] / 2
        res = maps.find_cheap_food(budget, request.args.get("area"), lat, lng)
    res["configured"] = bool(config.GOOGLE_MAPS_API_KEY)
    return jsonify(res)


# ------------------------------------------------------------------ ML layer (see app/ml)
@bp.get("/ml/category")
@student_required
@api
def ml_category():
    from app.ml import category
    text = (request.args.get("text") or "").strip()
    if not text:
        raise ValueError("text is required.")
    sg = category.suggest(text, g.db, me())
    return jsonify(suggestion=sg)


@bp.get("/ml/forecast")
@student_required
@api
def ml_forecast():
    from app.ml import service
    return jsonify(service.forecast(g.db, me(), today()))


@bp.get("/ml/risk")
@student_required
@api
def ml_risk():
    from app.ml import risk
    return jsonify(risk.assess(g.db, me(), today()))


@bp.get("/ml/profile")
@student_required
@api
def ml_profile():
    from app.ml import profile
    return jsonify(profile.assess(g.db, me(), today(), request.args.get("lang", "en")))


@bp.get("/ml/anomalies")
@student_required
@api
def ml_anomalies():
    from app.ml import service
    return jsonify(service.anomalies(g.db, me(), today()))


@bp.post("/ml/advice_feedback")
@student_required
@api
def ml_advice_feedback():
    from app.ml import bandit
    b = body()
    key = str(b.get("key") or "")
    if not key or len(key) > 60 or "helpful" not in b:
        raise ValueError("key and helpful are required.")
    bandit.record(g.db, me(), key, bool(b["helpful"]))
    return jsonify(ok=True)


@bp.get("/ml/peer_index")
@student_required
@api
def ml_peer_index_info():
    from app.ml import peer_index
    return jsonify(peer_index.info())


@bp.post("/ml/peer_index")
@student_required
@api
def ml_peer_index():
    from app.ml import peer_index
    return jsonify(peer_index.predict(request.get_json(silent=True) or {}))


@bp.get("/ml/summary")
@student_required
@api
def ml_summary():
    from app.ml import service
    return jsonify(service.summary(g.db, me(), today(), request.args.get("lang", "en")))
