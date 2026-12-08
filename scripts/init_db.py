"""Create the SQLite database (safe to run repeatedly)."""
import _boot  # noqa: F401
from app import config, db

db.init_db()
print("Database ready:", config.DB_PATH)
