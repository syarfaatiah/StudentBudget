"""Central configuration. Values come from environment variables or a .env file in the project root.

Module-level values are read at import time; tests override them before creating the app.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv():
    env = BASE_DIR / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if v and v[0] in "\"'":
            v = v.strip(v[0])
        else:
            v = v.split(" #", 1)[0].strip()   # allow trailing "# comment" on unquoted values
        os.environ.setdefault(k.strip(), v)


_load_dotenv()


def _bool(name, default="0"):
    return os.environ.get(name, default).lower() in ("1", "true", "yes", "on")


def _secret_key():
    """Session-signing key. Use SECRET_KEY from the environment; otherwise create a random one once and keep it in instance/.secret_key.
    (A fixed default in the source code would let anyone forge login cookies on a deployed copy.)"""
    k = os.environ.get("SECRET_KEY", "").strip()
    if k and k != "dev-only-change-me":
        return k
    f = BASE_DIR / "instance" / ".secret_key"
    try:
        if f.exists() and f.read_text().strip():
            return f.read_text().strip()
        import secrets as _s
        f.parent.mkdir(parents=True, exist_ok=True)
        key = _s.token_hex(32)
        f.write_text(key)
        return key
    except OSError:
        import secrets as _s
        return _s.token_hex(32)   # read-only disk: sessions reset on restart but are still unforgeable


SECRET_KEY = _secret_key()
DB_PATH = os.environ.get("DB_PATH", str(BASE_DIR / "instance" / "studentbudget.db"))
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", str(BASE_DIR / "instance" / "uploads")))
MODEL_DIR = BASE_DIR / "models"
DEMO_MODE = _bool("DEMO_MODE")            # enables sample-data endpoints
SQLITE_JOURNAL = os.environ.get("SQLITE_JOURNAL", "WAL").upper() if os.environ.get("SQLITE_JOURNAL", "WAL").upper() in ("WAL", "DELETE", "TRUNCATE") else "WAL"   # use DELETE on hosts whose disk does not support WAL (network file systems)
ML_WARMUP = _bool("ML_WARMUP", "1")      # train the small ML models in a background thread at start-up; set 0 on low-CPU hosts (e.g. free PythonAnywhere)
ENABLE_SCHEDULER = _bool("ENABLE_SCHEDULER")  # background thread for daily summaries / low-balance checks
SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE")  # set 1 when served over HTTPS

# ---- NLU ----
INTENT_BACKEND = os.environ.get("INTENT_BACKEND", "lr")  # lr | svm | nb | setfit
SETFIT_BASE = os.environ.get("SETFIT_BASE", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2")
CONF_EXECUTE = float(os.environ.get("CONF_EXECUTE", "0.55"))  # >= : act on the intent
CONF_CONFIRM = float(os.environ.get("CONF_CONFIRM", "0.30"))  # >= : ask "did you mean ...?"; below: ask to rephrase

# ---- External services (all optional) ----
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_WEBHOOK_SECRET = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
GOOGLE_MAPS_API_KEY = os.environ.get("GOOGLE_MAPS_API_KEY", "")
CAMPUS_NAME = os.environ.get("CAMPUS_NAME", "UiTM Shah Alam")
# LLM provider: "gemini" or "anthropic". Left empty, it picks whichever key is set (Gemini first).
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "claude-haiku-5-5")
LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "").strip().lower()
# RAG (retrieval-augmented generation) for knowledge questions: retrieve passages, LLM answers from them only.
RAG_TOP_K = int(os.environ.get("RAG_TOP_K", "4"))
RAG_MIN_SCORE = float(os.environ.get("RAG_MIN_SCORE", "0.08"))  # below this the question is treated as not covered
RAG_EMBED_MODEL = os.environ.get("RAG_EMBED_MODEL", "")  # optional dense retriever, e.g. paraphrase-multilingual-MiniLM-L12-v2
RAG_VECTOR_STORE = os.environ.get("RAG_VECTOR_STORE", "memory").strip().lower()  # memory | chroma (needs chromadb)
RAG_CURATED_BOOST = float(os.environ.get("RAG_CURATED_BOOST", "1.2"))  # prior for the curated student FAQ
RAG_DENSE_WEIGHT = float(os.environ.get("RAG_DENSE_WEIGHT", "0.6"))  # hybrid score = w*dense + (1-w)*sparse

# ---- Privacy ----
K_ANON_MIN = int(os.environ.get("K_ANON_MIN", "5"))  # minimum students behind any welfare statistic

CATEGORIES = ["food", "transport", "study", "utilities", "entertainment", "shopping", "health", "rent", "saving", "other"]
MAX_UPLOAD_BYTES = 6 * 1024 * 1024

# Free Wikipedia lookup for factual questions the budget engine cannot answer (no key needed).
WIKI_FALLBACK = os.environ.get("WIKI_FALLBACK", "1") != "0"
