"""Intent classification with swappable backends + deterministic rule hints (the 'hybrid' part).

Backends (INTENT_BACKEND):
  lr     TF-IDF (word + char n-grams) + Logistic Regression     (offline baseline)
  svm    TF-IDF + Linear SVM with probability calibration       (offline comparison model)
  nb     TF-IDF + Complement Naive Bayes                        (offline comparison model)
  setfit Few-shot sentence-transformer fine-tuning (multilingual MiniLM). Needs `pip install setfit datasets`
         and internet on first run to fetch the base model. This is the modern model to present.

predict_gated() = model prediction + rule hint; the chat service then applies the confidence bands
(execute / confirm / rephrase).
"""
import re
import time

import joblib
import numpy as np

from app import config
from app.nlu import advice_text, data_gen, debt, entities

_MONEY = re.compile(r"(?:rm|myr)\s*\d[\d,.]*k?|\d[\d,.]*\s*(?:ringgit|rm|bucks|hengget)\b", re.I)
_NUM = re.compile(r"\d[\d,.]*")


def normalize(text: str) -> str:
    """Lowercase, mask money and numbers so the model learns patterns, not particular amounts."""
    t = text.lower().strip()
    t = _MONEY.sub(" moneytok ", t)
    t = _NUM.sub(" numtok ", t)
    t = re.sub(r"[^\w\s%/]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


EXPENSE_VERBS = re.compile(r"\b(spent|spend|paid|pay|bought|buy|cost|belanja|bayar|beli|habis|kena|tapau|makan)\b")
INCOME_WORDS = re.compile(r"\b(received|got|earned|allowance|ptptn|biasiswa|scholarship|gaji|salary|dapat|terima|masuk|upah|transfer|bagi|elaun)\b")
LIMIT_WORDS = re.compile(r"\b(limit|had|bajet|budget|cap|max)\b")
QUESTION_WORDS = re.compile(r"\b(can i|should i|boleh|mampu|afford|how much|berapa)\b")


def rule_hint(text: str):
    """Deterministic fallback (intent, confidence) based on amount + verbs; None when no clear pattern."""
    t = text.lower()
    amt = entities.parse_amount(t)
    if amt is None:
        return None
    if QUESTION_WORDS.search(t) and re.search(r"\b(afford|mampu|can i|should i|boleh)\b", t):
        return "afford_check", 0.6
    if LIMIT_WORDS.search(t) and re.search(r"\b(set|letak|tetapkan|limit|had|cap|max)\b", t):
        return "set_limit", 0.6
    if INCOME_WORDS.search(t) and not EXPENSE_VERBS.search(t.replace("makan", "")):
        return "add_income", 0.6
    if EXPENSE_VERBS.search(t) or entities.parse_category(t):
        return "add_expense", 0.6
    return None


_BAL_STATE = re.compile(r"\b(tinggal|baki|left|remaining|have|ada|only have|balance|sisa)\b")
_PLAN_WORDS = re.compile(r"\b(budget|bajet|per day|a day|each day|daily|every day|setiap hari|sehari|harian|how much (can|should)|berapa (boleh|patut|nak)|"
                         r"macam mana|mcm mana|how (do|should|can)|last until|cukup sampai|sampai (hujung|elaun|gaji))\b")
_DONE_SPEND = re.compile(r"\b(spent|paid|bought|beli|bayar|dah beli|tadi beli|kena bayar)\b")


def plan_rule(text: str):
    """'I have RM360 left until 25/12, how should I budget food per day?' -> budget_plan (a question, never a transaction)."""
    t = text.lower()
    if entities.parse_amount(t) is None or _DONE_SPEND.search(t):
        return None
    if _BAL_STATE.search(t) and _PLAN_WORDS.search(t):
        return "budget_plan"
    return None


EXACT = {
    "undo": "undo", "padam": "undo", "batal": "undo", "delete last": "undo",
    "help": "help", "menu": "help", "tolong": "help", "bantuan": "help",
    "hi": "greet", "hello": "greet", "hai": "greet", "helo": "greet", "hey": "greet", "salam": "greet",
    "assalamualaikum": "greet",
}


def exact_command(text: str):
    """One-word commands are routed by rule: a single token gives the model too little signal."""
    return EXACT.get(re.sub(r"[^\w\s]", "", text.lower()).strip())


def _features():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion
    return FeatureUnion([
        ("w", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)),
        ("c", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True, min_df=2)),
    ])


class SklearnBackend:
    def __init__(self, kind="lr"):
        from sklearn.calibration import CalibratedClassifierCV
        from sklearn.linear_model import LogisticRegression
        from sklearn.naive_bayes import ComplementNB
        from sklearn.pipeline import Pipeline
        from sklearn.svm import LinearSVC

        self.name = kind
        clf = {
            "lr": lambda: LogisticRegression(C=20, max_iter=2000),
            "svm": lambda: CalibratedClassifierCV(LinearSVC(C=1.0), cv=3),
            "nb": lambda: ComplementNB(alpha=0.3),
        }[kind]()
        self.pipe = Pipeline([("feats", _features()), ("clf", clf)])

    def fit(self, X, y):
        self.pipe.fit([normalize(x) for x in X], y)

    def predict_proba(self, texts):
        P = self.pipe.predict_proba([normalize(t) for t in texts])
        return P, [str(c) for c in self.pipe.classes_]


class SetFitBackend:
    name = "setfit"

    def __init__(self):
        self.model = None
        self.classes = None

    def fit(self, X, y, shots_per_class=8):
        from datasets import Dataset  # type: ignore
        from setfit import SetFitModel, Trainer, TrainingArguments  # type: ignore

        self.classes = sorted(set(y))
        idx = {c: i for i, c in enumerate(self.classes)}
        rng = np.random.RandomState(0)
        keep = []
        for c in self.classes:  # few-shot: SetFit's strength is learning from a handful of examples per class
            ids = [i for i, lab in enumerate(y) if lab == c]
            rng.shuffle(ids)
            keep += ids[:shots_per_class]
        ds = Dataset.from_dict({"text": [normalize(X[i]) for i in keep], "label": [idx[y[i]] for i in keep]})
        self.model = SetFitModel.from_pretrained(config.SETFIT_BASE)
        Trainer(model=self.model, args=TrainingArguments(batch_size=16, num_epochs=1, num_iterations=3), train_dataset=ds).train()

    def save(self, folder):
        import json
        folder.mkdir(parents=True, exist_ok=True)
        self.model.save_pretrained(str(folder))
        (folder / "classes.json").write_text(json.dumps(self.classes), encoding="utf-8")

    @classmethod
    def load(cls, folder):
        import json
        from setfit import SetFitModel  # type: ignore
        b = cls()
        b.model = SetFitModel.from_pretrained(str(folder))
        b.classes = json.loads((folder / "classes.json").read_text(encoding="utf-8"))
        return b

    def predict_proba(self, texts):
        P = self.model.predict_proba([normalize(t) for t in texts])
        P = P.detach().cpu().numpy() if hasattr(P, "detach") else np.asarray(P)
        return P, self.classes


def make_backend(name):
    name = {"sklearn": "lr"}.get(name, name)
    return SetFitBackend() if name == "setfit" else SklearnBackend(name)


class IntentModel:
    def __init__(self, backend=None):
        self.backend_name = {"sklearn": "lr"}.get(backend or config.INTENT_BACKEND, backend or config.INTENT_BACKEND)
        self.backend = None

    @property
    def path(self):
        return config.MODEL_DIR / f"intent_{self.backend_name}.joblib"

    @property
    def setfit_dir(self):
        return config.MODEL_DIR / "intent_setfit"

    def train(self, X=None, y=None, save=True):
        if X is None:
            X, y = data_gen.generate()
        self.backend = make_backend(self.backend_name)
        self.backend.fit(X, y)
        if save:
            config.MODEL_DIR.mkdir(exist_ok=True)
            if self.backend_name == "setfit":
                self.backend.save(self.setfit_dir)
            else:
                joblib.dump(self.backend, self.path)
        return self

    def load_or_train(self):
        if self.backend_name == "setfit" and (self.setfit_dir / "classes.json").exists():
            try:  # saved fine-tuned model: loads in seconds, no retraining and no internet
                self.backend = SetFitBackend.load(self.setfit_dir)
                return self
            except Exception:
                pass
        if self.backend_name != "setfit" and self.path.exists():
            try:
                self.backend = joblib.load(self.path)
                return self
            except Exception:
                pass
        return self.train()

    def predict(self, text: str, topk=3):
        P, classes = self.backend.predict_proba([text])
        order = np.argsort(-P[0])[:topk]
        return [(str(classes[i]), float(P[0][i])) for i in order]

    def predict_gated(self, text: str):
        """Hybrid prediction: {intent, confidence, source ('model'|'rule'), alternatives, nlu_ms}."""
        t0 = time.perf_counter()
        ranked = self.predict(text)
        intent, conf = ranked[0]
        source = "model"
        ex = exact_command(text)
        if ex:
            return {"intent": ex, "confidence": 0.95, "source": "rule",
                    "alternatives": [(ex, 0.95)] + [(i, p) for i, p in ranked if i != ex][:2],
                    "nlu_ms": round((time.perf_counter() - t0) * 1000, 2)}
        d = debt.parse(text)
        if d:
            return {"intent": d["intent"], "confidence": 0.93, "source": "rule",
                    "alternatives": [(d["intent"], 0.93)] + [(i, p) for i, p in ranked[:2]],
                    "nlu_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if advice_text.is_off_topic(text):
            return {"intent": "out_of_scope", "confidence": 0.9, "source": "rule", "alternatives": [("out_of_scope", 0.9)] + ranked[:2],
                    "nlu_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if advice_text.is_monthly_advice(text, bool(entities.parse_category(text))):
            return {"intent": "advice", "confidence": 0.92, "source": "rule",
                    "alternatives": [("advice", 0.92)] + [(i, p) for i, p in ranked[:2]],
                    "nlu_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if plan_rule(text):
            return {"intent": "budget_plan", "confidence": 0.92, "source": "rule",
                    "alternatives": [("budget_plan", 0.92)] + [(i, p) for i, p in ranked[:2]],
                    "nlu_ms": round((time.perf_counter() - t0) * 1000, 2)}
        hint = rule_hint(text)
        if hint:
            h_intent, h_conf = hint
            # a rule rescues weak predictions and corrects clear transaction-type confusions
            if conf < config.CONF_EXECUTE and h_intent in ("add_expense", "add_income", "set_limit", "afford_check"):
                intent, conf, source = h_intent, max(conf, h_conf), "rule"
            elif intent in ("out_of_scope", "faq") and conf < 0.8:
                intent, conf, source = h_intent, h_conf, "rule"
        return {"intent": intent, "confidence": round(conf, 4), "source": source,
                "alternatives": [(i, round(p, 4)) for i, p in ranked],
                "nlu_ms": round((time.perf_counter() - t0) * 1000, 2)}


_singleton = None


def get_model():
    global _singleton
    if _singleton is None:
        _singleton = IntentModel().load_or_train()
    return _singleton


def reset_model():
    global _singleton
    _singleton = None
