"""Train and save the intent model. Usage: python scripts/train_intent.py [lr|svm|nb|setfit]
`setfit` downloads a sentence-transformer from Hugging Face (internet + `pip install setfit`)."""
import sys

import _boot  # noqa: F401
from app import config
from app.nlu.intent import IntentModel

name = sys.argv[1] if len(sys.argv) > 1 else config.INTENT_BACKEND
m = IntentModel(name).train()
print(f"Trained '{name}'. Saved to " + (str(m.setfit_dir) if name == "setfit" else str(m.path)))