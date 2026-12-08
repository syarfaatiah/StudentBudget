"""Load clearly-flagged SAMPLE students for demos/testing (requires DEMO_MODE=1). `--purge` removes them again.
All sample logins use the password printed below. Never use this on a production database."""
import sys

import _boot  # noqa: F401
from app import config, db, seed_demo

db.init_db()
if "--purge" in sys.argv:
    seed_demo.purge()
    print("Sample data removed.")
else:
    if not config.DEMO_MODE:
        sys.exit("Refusing to seed: set DEMO_MODE=1 (in .env or the environment) to confirm this is a demo database.")
    names = seed_demo.seed()
    print(f"Created {len(names)} sample students (is_sample=1). Log in as e.g. {names[0] if names else 'demo_aiman'} / {seed_demo.PASSWORD}")
