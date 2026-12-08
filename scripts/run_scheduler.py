"""Run the scheduled jobs once (use with Windows Task Scheduler every 15-60 minutes) or loop with --loop.
Jobs are idempotent: daily summary, low-balance sweep, weekly saving idea, due reminders, then Telegram delivery."""
import sys
import time

import _boot  # noqa: F401
from app import db
from app.services import jobs

db.init_db()
while True:
    print(jobs.run_all())
    if "--loop" not in sys.argv:
        break
    time.sleep(900)
