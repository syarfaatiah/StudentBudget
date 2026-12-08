"""HTML pages (server-rendered shells; data comes from the JSON API) + Telegram webhook."""
import secrets

from flask import Blueprint, g, jsonify, redirect, render_template, request, url_for

from app import config
from app import security
from app.services import telegram_bot

bp = Blueprint("pages", __name__)

STUDENT_PAGES = {
    "dashboard": "Dashboard", "chat": "Chat", "transactions": "Transactions", "budgets": "Budgets", "analytics": "Analytics",
    "calculator": "Savings Calculator", "groups": "Shared Expenses", "debts": "Debts", "receipts": "Receipts", "notifications": "Notifications", "profile": "Profile",
}


def render_error(code, msg):
    return render_template("error.html", code=code, msg=msg, user=security.current_user(), title=str(code), pages=STUDENT_PAGES, page=None), code


def _page(name, title):
    u = security.current_user()
    if not u:
        return redirect(url_for("pages.login_page"))
    if u["role"] == "admin":
        return redirect("/admin")
    return render_template(f"{name}.html", title=title, user=u, page=name, pages=STUDENT_PAGES)


for _n, _t in STUDENT_PAGES.items():
    bp.add_url_rule(f"/{_n}", _n, (lambda n, t: lambda: _page(n, t))(_n, _t))


@bp.get("/")
def index():
    u = security.current_user()
    if u:
        return redirect("/admin" if u["role"] == "admin" else "/dashboard")
    return redirect("/login")


@bp.get("/login")
def login_page():
    return render_template("login.html", title="Log in", user=None, mode="login")


@bp.get("/register")
def register_page():
    return render_template("login.html", title="Create account", user=None, mode="register", campus=config.CAMPUS_NAME)


@bp.get("/admin")
def admin_page():
    u = security.current_user()
    if not u:
        return redirect("/login")
    if u["role"] != "admin":
        return render_error(403, "This area is for authorised administrators only.")
    return render_template("admin.html", title="Welfare analytics", user=u, k=config.K_ANON_MIN)


@bp.get("/healthz")
def health():
    return jsonify(ok=True)


@bp.post("/telegram/webhook")
def telegram_webhook():
    if not config.TELEGRAM_BOT_TOKEN:
        return jsonify(error="Telegram is not configured."), 404
    secret = config.TELEGRAM_WEBHOOK_SECRET
    if not secret or not secrets.compare_digest(request.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), secret):
        return jsonify(error="Forbidden."), 403
    try:
        telegram_bot.handle_update(g.db, request.get_json(silent=True) or {})
    except Exception as e:  # never make Telegram retry forever
        print("[telegram]", e)
    return jsonify(ok=True)
