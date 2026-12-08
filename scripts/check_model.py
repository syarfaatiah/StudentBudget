"""Quick health check of the intent model the app will really use. Usage: python scripts/check_model.py [--retrain]"""
import sys

import _boot  # noqa: F401
from app import config
from app.nlu import slang
from app.nlu.intent import IntentModel

m = IntentModel(config.INTENT_BACKEND)
if "--retrain" in sys.argv:
    m.train()
    print("Retrained and saved:", m.path)
else:
    m.load_or_train()
print("backend:", m.backend_name, "| model file:", m.path, "| exists:", m.path.exists())
for t in ["baki berapa", "baki skrg berapa", "how much left", "blnja rm12 utk grab", "aku penat gila hari ni", "hi"]:
    p = m.predict_gated(slang.normalize(t))
    print(f"{t!r:28} -> {p['intent']:16} {p['confidence']:.2f} ({p['source']})")
