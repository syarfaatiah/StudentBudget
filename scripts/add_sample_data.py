"""Add FAKE (clearly flagged) spending for ONE existing account so the dashboard, advice and AI cards have something to show.
Usage:  python scripts/add_sample_data.py <username> [days]        (default 14 days)
        python scripts/add_sample_data.py <username> --remove       (deletes only the rows this script added)
Rows are marked is_sample=1. Do not use real students' accounts for this."""
import sys

import _boot  # noqa: F401
from app import db, seed_demo

args = [a for a in sys.argv[1:] if not a.startswith("--")]
if not args:
    sys.exit(__doc__)
username = args[0]
days = int(args[1]) if len(args) > 1 else 14
db.init_db()
c = db.connect()
try:
    u = c.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()
    if not u:
        sys.exit(f"No user named '{username}'. Register in the website first, then run this again.")
    if "--remove" in sys.argv:
        r = seed_demo.remove_sample_for_user(c, u["id"])
        c.commit()
        print(f"Removed {r['transactions']} sample transactions and {r['income']} sample income rows for {username}.")
    else:
        if not 7 <= days <= 90:
            sys.exit("days must be between 7 and 90.")
        r = seed_demo.add_sample_for_user(c, u["id"], days)
        c.commit()
        print(f"Added {r['transactions']} sample transactions over {days} days (RM{r['total_spent']:.2f} spent)" + (" plus one allowance income." if r["income"] else "."))
        print("Refresh the Dashboard (Ctrl+F5). Remove later with:  python scripts\\add_sample_data.py " + username + " --remove")
except RuntimeError as e:
    sys.exit(str(e))
finally:
    c.close()
