"""Authentication helpers: password hashing, session user, RBAC decorators, CSRF, login throttling."""
import re
import secrets
import time
from functools import wraps

from flask import g, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from app import db as dbm

# pbkdf2 is available on every Python build (Windows included); scrypt depends on OpenSSL.
HASH_METHOD = "pbkdf2:sha256:600000"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")


def hash_password(pw: str) -> str:
    return generate_password_hash(pw, method=HASH_METHOD)


def verify_password(pw_hash: str, pw: str) -> bool:
    return check_password_hash(pw_hash, pw)


def validate_password(pw: str):
    if len(pw or "") < 8:
        return "Password must be at least 8 characters."
    if pw.isdigit() or pw.isalpha():
        return "Use a mix of letters and numbers."
    return None


# ---------------- login throttle (in-memory, per process) ----------------
_FAILS = {}
MAX_FAILS, WINDOW = 5, 600


def throttled(key):
    now = time.time()
    hits = [t for t in _FAILS.get(key, []) if now - t < WINDOW]
    _FAILS[key] = hits
    return len(hits) >= MAX_FAILS


def record_fail(key):
    _FAILS.setdefault(key, []).append(time.time())


def clear_fails(key):
    _FAILS.pop(key, None)


# ---------------- session / RBAC ----------------
def current_user():
    """Row of the logged-in user (or None). Cached per request."""
    if "user" in g:
        return g.user
    uid = session.get("uid")
    g.user = None
    if uid:
        u = g.db.execute("SELECT * FROM users WHERE id=? AND is_active=1", (uid,)).fetchone()
        g.user = u
    return g.user


def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not current_user():
            return jsonify(error="Please log in."), 401
        return fn(*a, **kw)
    return wrapper


def role_required(role):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            u = current_user()
            if not u:
                return jsonify(error="Please log in."), 401
            if u["role"] != role:
                return jsonify(error="You do not have permission for this action."), 403
            return fn(*a, **kw)
        return wrapper
    return deco


def student_required(fn):
    return role_required("student")(fn)


# ---------------- CSRF ----------------
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def check_csrf():
    """Called from before_request for mutating requests that carry a session cookie."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return None
    if request.path.startswith("/telegram/"):  # protected by Telegram's secret header instead
        return None
    if request.path in ("/api/auth/login", "/api/auth/register") and "uid" not in session:
        # pre-login forms still need the token we embed in the page
        pass
    tok = request.headers.get("X-CSRF-Token", "")
    if not tok or not secrets.compare_digest(tok, session.get("csrf", "")):
        return jsonify(error="Invalid or missing CSRF token. Reload the page."), 403
    return None


def log_ip():
    return request.headers.get("X-Forwarded-For", request.remote_addr)


def create_user(c, username, email, password, role="student", display_name=None, university=None):
    """Insert a user + profile. Raises ValueError with a user-friendly message on invalid input."""
    username = (username or "").strip()
    email = (email or "").strip().lower()
    if not USERNAME_RE.match(username):
        raise ValueError("Username must be 3-30 characters (letters, numbers, _ . -).")
    if not EMAIL_RE.match(email):
        raise ValueError("Please enter a valid email address.")
    err = validate_password(password)
    if err:
        raise ValueError(err)
    if c.execute("SELECT 1 FROM users WHERE username=? OR email=?", (username, email)).fetchone():
        raise ValueError("That username or email is already registered.")
    cur = c.execute(
        "INSERT INTO users(username,email,password_hash,role,created_at) VALUES(?,?,?,?,?)",
        (username, email, hash_password(password), role, dbm.now_iso()),
    )
    uid = cur.lastrowid
    c.execute(
        "INSERT INTO user_profiles(user_id, display_name, university, telegram_link_code) VALUES(?,?,?,?)",
        (uid, (display_name or username)[:40], university, secrets.token_hex(3).upper()),
    )
    dbm.audit(c, uid, "register", "user", uid, after={"username": username, "role": role})
    return uid
