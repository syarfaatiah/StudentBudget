"""Register the production webhook. Usage: python scripts/set_telegram_webhook.py https://your-domain/telegram/webhook
Requires TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET in .env (HTTPS only; Telegram will not call http://localhost)."""
import sys

import _boot  # noqa: F401
from app import config
from app.integrations import notify as tg

if len(sys.argv) < 2 or not config.TELEGRAM_BOT_TOKEN or not config.TELEGRAM_WEBHOOK_SECRET:
    sys.exit(__doc__)
print(tg.set_webhook(sys.argv[1], config.TELEGRAM_WEBHOOK_SECRET))
