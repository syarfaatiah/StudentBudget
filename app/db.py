"""SQLite schema, connection helpers and audit logging.

Normalised design (3NF): identity (users) / profile (user_profiles) / ledger (income, transactions) /
budgets (budgets + budget_categories) / sharing (groups ... settlements) / system (notifications,
chatbot_interactions, receipt_records, audit_logs ...). Foreign keys are enforced.
"""
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from app import config

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE CHECK(length(username) BETWEEN 3 AND 30),
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'student' CHECK(role IN ('student','admin')),
  is_active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  last_login TEXT
);

CREATE TABLE IF NOT EXISTS user_profiles(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  display_name TEXT NOT NULL,
  university TEXT,
  monthly_allowance REAL NOT NULL DEFAULT 0 CHECK(monthly_allowance >= 0),
  opening_balance REAL NOT NULL DEFAULT 0,
  period_start_day INTEGER NOT NULL DEFAULT 1 CHECK(period_start_day BETWEEN 1 AND 28),
  next_allowance_date TEXT,
  auto_confirm_high INTEGER NOT NULL DEFAULT 0,
  telegram_chat_id TEXT,
  telegram_link_code TEXT,
  notify_telegram INTEGER NOT NULL DEFAULT 1,
  notify_daily_summary INTEGER NOT NULL DEFAULT 1,
  daily_summary_hour INTEGER NOT NULL DEFAULT 20 CHECK(daily_summary_hour BETWEEN 0 AND 23),
  low_balance_threshold REAL NOT NULL DEFAULT 20 CHECK(low_balance_threshold >= 0),
  welfare_opt_in INTEGER NOT NULL DEFAULT 1,
  notify_log_reminder INTEGER NOT NULL DEFAULT 1,
  log_reminder_hour INTEGER NOT NULL DEFAULT 19 CHECK(log_reminder_hour BETWEEN 0 AND 23),
  home_lat REAL,
  home_lng REAL
);

CREATE TABLE IF NOT EXISTS income(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  amount REAL NOT NULL CHECK(amount > 0),
  source TEXT NOT NULL DEFAULT 'allowance',
  date TEXT NOT NULL,
  note TEXT,
  entry_source TEXT NOT NULL DEFAULT 'manual' CHECK(entry_source IN ('manual','chat','voice')),
  is_sample INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_income_user_date ON income(user_id, date);

CREATE TABLE IF NOT EXISTS shared_groups(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL CHECK(length(name) BETWEEN 2 AND 60),
  created_by INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  invite_code TEXT
);
CREATE TABLE IF NOT EXISTS group_members(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id INTEGER NOT NULL REFERENCES shared_groups(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status TEXT NOT NULL DEFAULT 'invited' CHECK(status IN ('invited','active')),
  invited_by INTEGER REFERENCES users(id),
  joined_at TEXT,
  UNIQUE(group_id, user_id)
);
CREATE TABLE IF NOT EXISTS shared_expenses(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id INTEGER NOT NULL REFERENCES shared_groups(id) ON DELETE CASCADE,
  paid_by INTEGER NOT NULL REFERENCES users(id),
  amount REAL NOT NULL CHECK(amount > 0),
  description TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'other',
  date TEXT NOT NULL,
  split_type TEXT NOT NULL CHECK(split_type IN ('equal','custom')),
  created_by INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS expense_splits(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shared_expense_id INTEGER NOT NULL REFERENCES shared_expenses(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id),
  share_amount REAL NOT NULL CHECK(share_amount >= 0),
  UNIQUE(shared_expense_id, user_id)
);
CREATE TABLE IF NOT EXISTS settlements(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_id INTEGER NOT NULL REFERENCES shared_groups(id) ON DELETE CASCADE,
  from_user INTEGER NOT NULL REFERENCES users(id),
  to_user INTEGER NOT NULL REFERENCES users(id),
  amount REAL NOT NULL CHECK(amount > 0),
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','paid')),
  created_at TEXT NOT NULL,
  paid_at TEXT,
  CHECK(from_user <> to_user)
);

CREATE TABLE IF NOT EXISTS transactions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  amount REAL NOT NULL CHECK(amount > 0),
  category TEXT NOT NULL,
  description TEXT,
  merchant TEXT,
  place_id TEXT,
  location_name TEXT,
  date TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'manual' CHECK(source IN ('manual','chat','voice','receipt','group')),
  shared_expense_id INTEGER REFERENCES shared_expenses(id) ON DELETE CASCADE,
  is_sample INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tx_user_date ON transactions(user_id, date);
CREATE INDEX IF NOT EXISTS idx_tx_user_cat ON transactions(user_id, category);
-- a user can have at most ONE personal ledger row per shared expense -> no accidental duplication
CREATE UNIQUE INDEX IF NOT EXISTS uq_tx_shared ON transactions(user_id, shared_expense_id) WHERE shared_expense_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS budgets(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  period_start TEXT NOT NULL,
  period_end TEXT NOT NULL,
  total_limit REAL CHECK(total_limit IS NULL OR total_limit > 0),
  created_at TEXT NOT NULL,
  UNIQUE(user_id, period_start)
);
CREATE TABLE IF NOT EXISTS budget_categories(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  budget_id INTEGER NOT NULL REFERENCES budgets(id) ON DELETE CASCADE,
  category TEXT NOT NULL,
  limit_amount REAL NOT NULL CHECK(limit_amount > 0),
  UNIQUE(budget_id, category)
);

CREATE TABLE IF NOT EXISTS pending_actions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK(kind IN ('txn','slot','intent_confirm','plan_apply')),
  payload TEXT NOT NULL,
  summary TEXT,
  status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','confirmed','cancelled','expired')),
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_pending_user ON pending_actions(user_id, status);

CREATE TABLE IF NOT EXISTS chatbot_interactions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
  channel TEXT NOT NULL DEFAULT 'web',
  message TEXT NOT NULL,
  intent TEXT,
  confidence REAL,
  decision TEXT,
  source TEXT,
  entities TEXT,
  response TEXT,
  latency_ms REAL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_user ON chatbot_interactions(user_id, id);

CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type TEXT NOT NULL,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  dedupe_key TEXT,
  telegram_status TEXT NOT NULL DEFAULT 'pending' CHECK(telegram_status IN ('pending','sent','failed','skipped')),
  created_at TEXT NOT NULL,
  read_at TEXT,
  UNIQUE(user_id, dedupe_key)
);

CREATE TABLE IF NOT EXISTS receipt_records(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  image_path TEXT,
  ocr_engine TEXT,
  ocr_text TEXT,
  merchant TEXT,
  receipt_date TEXT,
  total REAL,
  category_suggested TEXT,
  confidence REAL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','confirmed','discarded')),
  transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS category_corrections(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  category TEXT NOT NULL,
  times INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL,
  UNIQUE(user_id, key)
);

CREATE TABLE IF NOT EXISTS advice_feedback(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  arm TEXT NOT NULL,
  helpful INTEGER NOT NULL CHECK(helpful IN (0,1)),
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fb_user ON advice_feedback(user_id, arm);

CREATE TABLE IF NOT EXISTS reminders(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title TEXT NOT NULL,
  due_date TEXT NOT NULL,
  amount REAL
);
CREATE TABLE IF NOT EXISTS debts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  person TEXT NOT NULL,
  direction TEXT NOT NULL CHECK(direction IN ('owe','owed')),
  amount REAL NOT NULL CHECK(amount > 0),
  paid REAL NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  settled_at TEXT
);
CREATE INDEX IF NOT EXISTS ix_debts_user ON debts(user_id, settled_at);

CREATE TABLE IF NOT EXISTS goals(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  target REAL NOT NULL CHECK(target > 0),
  months INTEGER NOT NULL CHECK(months > 0),
  saved REAL NOT NULL DEFAULT 0 CHECK(saved >= 0),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_periods(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL,
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL,
  created_by INTEGER REFERENCES users(id),
  CHECK(end_date >= start_date)
);

CREATE TABLE IF NOT EXISTS audit_logs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER,
  action TEXT NOT NULL,
  entity TEXT NOT NULL,
  entity_id INTEGER,
  before_json TEXT,
  after_json TEXT,
  ip TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(user_id, id);
"""


def connect(path=None):
    path = path or config.DB_PATH
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(f"PRAGMA journal_mode = {getattr(config, "SQLITE_JOURNAL", "WAL")}")
    return conn


def _migrate(conn):
    """In-place upgrades for databases created by earlier versions."""
    g = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='goals'").fetchone()
    if g and "saved" not in g[0]:   # v2.2: savings progress (current savings toward the target); existing goals start at 0
        conn.execute("ALTER TABLE goals ADD COLUMN saved REAL NOT NULL DEFAULT 0 CHECK(saved >= 0)")
        conn.commit()
    up = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='user_profiles'").fetchone()
    if up and "notify_log_reminder" not in up[0]:   # v2.3: daily "did you log your money in/out?" reminder
        conn.execute("ALTER TABLE user_profiles ADD COLUMN notify_log_reminder INTEGER NOT NULL DEFAULT 1")
        conn.execute("ALTER TABLE user_profiles ADD COLUMN log_reminder_hour INTEGER NOT NULL DEFAULT 19 CHECK(log_reminder_hour BETWEEN 0 AND 23)")
        conn.commit()
    sg = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='shared_groups'").fetchone()
    if sg and "invite_code" not in sg[0]:   # v2.3: join-by-code; old groups get a code lazily when first opened
        conn.execute("ALTER TABLE shared_groups ADD COLUMN invite_code TEXT")
        conn.commit()
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='pending_actions'").fetchone()
    if row and "plan_apply" not in row[0]:   # v2.1: new pending kind -> rebuild the table with the wider CHECK (pending rows are short-lived)
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("DROP TABLE pending_actions")
        conn.commit()
        conn.execute("PRAGMA foreign_keys=ON")


def init_db(path=None):
    conn = connect(path)
    try:
        _migrate(conn)
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def audit(c, user_id, action, entity, entity_id=None, before=None, after=None, ip=None):
    """Append-only audit trail for every important financial change."""
    c.execute(
        "INSERT INTO audit_logs(user_id,action,entity,entity_id,before_json,after_json,ip,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (user_id, action, entity, entity_id,
         json.dumps(before, default=str) if before is not None else None,
         json.dumps(after, default=str) if after is not None else None, ip, now_iso()),
    )


def row_dict(r):
    return dict(r) if r is not None else None
