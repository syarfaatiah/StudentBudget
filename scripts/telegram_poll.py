"""Local testing for Telegram WITHOUT a public URL: long-polls getUpdates and feeds the same handler as the webhook.
Needs TELEGRAM_BOT_TOKEN in .env. Stop with Ctrl+C. (Do not run together with a registered webhook.)"""
import time

import _boot  # noqa: F401
from app import config, db
from app.integrations import notify as tg
from app.services import telegram_bot

if not config.TELEGRAM_BOT_TOKEN:
    raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env first (create a bot with @BotFather).")
db.init_db()
tg.delete_webhook()
print("Polling Telegram... send /start YOURCODE to your bot (code is on the Profile page).")
offset = None
while True:
    try:
        ok, data = tg.get_updates(offset)
        if not ok:
            print("getUpdates failed:", data); time.sleep(5); continue
        for u in data.get("result", []) if isinstance(data, dict) else data:
            offset = u["update_id"] + 1
            c = db.connect()
            try:
                telegram_bot.handle_update(c, u)
            finally:
                c.close()
    except KeyboardInterrupt:
        break
    except Exception as e:
        print("error:", e); time.sleep(3)
