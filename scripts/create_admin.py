"""Create an administrator (welfare analytics only). Usage: python scripts/create_admin.py <username> <email> [password]
If no password is given you are prompted (nothing is stored in plain text)."""
import getpass
import sys

import _boot  # noqa: F401
from app import db
from app.security import create_user

if len(sys.argv) < 3:
    sys.exit(__doc__)
pw = sys.argv[3] if len(sys.argv) > 3 else getpass.getpass("Password (min 8 chars, letters+numbers): ")
db.init_db()
c = db.connect()
try:
    uid = create_user(c, sys.argv[1], sys.argv[2], pw, "admin", "Administrator")
    c.commit()
    print(f"Administrator '{sys.argv[1]}' created (id {uid}). Log in at /login.")
except ValueError as e:
    sys.exit(f"Could not create admin: {e}")
