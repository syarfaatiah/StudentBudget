"""Retrieval-augmented generation (RAG) for knowledge questions.

Pipeline:  question -> RETRIEVE top-k passages -> GENERATE an answer from those passages only
           -> VERIFY (citations + numbers) -> reply with sources, or None so the caller falls back.

Knowledge base (all local files, nothing personal):
  * curated student-budget FAQ and financial-aid pointers   (services/knowledge.py)
  * Kaggle Banking FAQ rows                                  (data/faq_extra.json)
  * any extra Markdown documents                             (data/knowledge/*.md)

Retrievers (RAG_EMBED_MODEL decides which one runs):
  * sparse  - word TF-IDF + character n-gram TF-IDF. Always available, no download. Character
              n-grams help with Manglish spelling ("byr", "duit", "bajet").
  * dense   - sentence embeddings (default paraphrase-multilingual-MiniLM-L12-v2, which covers Malay).
              Needs requirements-optional.txt. Vectors live in memory or in ChromaDB (RAG_VECTOR_STORE).
  * hybrid  - w*dense + (1-w)*sparse, used automatically when the dense model is available.

The user's ledger is NEVER put into the knowledge base or the prompt. Money figures about the user
are always computed by code elsewhere; RAG only answers general questions ("what is BNPL?").
"""
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from app import config
from app.integrations import llm
from app.services import knowledge

_CITE = re.compile(r"\[(\d{1,2})\]")

# A message must look like a knowledge question before it is sent to RAG, so small talk
# ("ok", "understand", "faham", "thanks") never turns into a lecture from the nearest passage.
_QWORD = re.compile(
    r"^(?:what|whats|what's|how|why|when|where|which|who|is|are|can|could|should|does|do|will|explain|define|tell me|"
    r"apa|apakah|bagaimana|macam ?mana|camne|camana|kenapa|mengapa|bila|berapa|boleh|adakah|terangkan|jelaskan|cara)\b", re.I)
_QPHRASE = re.compile(
    r"\b(?:what is|what are|meaning of|difference between|how (?:to|do|does|can)|explain|apa itu|apa maksud|maksud|"
    r"beza|perbezaan|macam ?mana|cara nak|cara untuk|vs|versus)\b", re.I)


def is_knowledge_question(text):
    t = (text or "").strip()
    if len(t.split()) < 2:              # one word ("understand", "ok", "bnpl") is never enough on its own
        return t.endswith("?") and len(t) > 3
    return t.endswith("?") or bool(_QWORD.search(t)) or bool(_QPHRASE.search(t))


@dataclass
class Passage:
    id: str
    title: str
    text: str
    source: str        # short label shown to the user, e.g. "StudentBudget FAQ"
    url: str = ""

    def as_prompt(self):
        return {"title": self.title, "text": self.text, "source": self.source}

    def label(self):
        return f"{self.source}: {self.title}" if self.title else self.source


# ------------------------------------------------------------------ corpus
def _read_markdown(path: Path):
    """data/knowledge/*.md -> passages. Optional front matter lines `title:`, `source:`, `url:`
    between --- markers. The body is split on headings / blank lines into ~700-character chunks."""
    raw = path.read_text(encoding="utf-8")
    meta = {"title": path.stem.replace("_", " ").replace("-", " ").title(), "source": "Knowledge document", "url": ""}
    if raw.startswith("---"):
        head, _, raw = raw[3:].partition("\n---")
        for line in head.splitlines():
            k, _, v = line.partition(":")
            if k.strip() in meta and v.strip():
                meta[k.strip()] = v.strip()
    chunks, cur, heading = [], "", meta["title"]
    for block in re.split(r"\n\s*\n", raw.strip()):
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            if cur:
                chunks.append((heading, cur))
                cur = ""
            heading = block.lstrip("#").strip().splitlines()[0]
            rest = "\n".join(block.splitlines()[1:]).strip()
            if not rest:
                continue
            block = rest
        if len(cur) + len(block) > 700 and cur:
            chunks.append((heading, cur))
            cur = ""
        cur = (cur + "\n" + block).strip()
    if cur:
        chunks.append((heading, cur))
    return [Passage(f"doc:{path.stem}:{i}", h, t, meta["source"], meta["url"]) for i, (h, t) in enumerate(chunks)]


def load_corpus(base_dir=None):
    base_dir = Path(base_dir or config.BASE_DIR)
    out = []
    for i, f in enumerate(knowledge.FAQ):
        # the curated "q" field is a keyword list (EN + BM), so it is kept in the text for retrieval
        out.append(Passage(f"faq:{i}", "", f"{f['a_en']} {f['a_bm']} (keywords: {f['q']})", "StudentBudget FAQ"))
    for i, a in enumerate(knowledge.AID_OPTIONS):
        out.append(Passage(f"aid:{i}", a["name"], f"{a['note_en']} {a['note_bm']}", "StudentBudget aid guide"))
    extra = knowledge.faq_index().extra
    for i, r in enumerate(extra):
        out.append(Passage(f"bank:{i}", r["q"], r["a"], "Kaggle Banking FAQ"))
    kdir = base_dir / "data" / "knowledge"
    if kdir.is_dir():
        for p in sorted(kdir.glob("*.md")):
            if p.name.lower() != "readme.md":
                out.extend(_read_markdown(p))
    return out


# ------------------------------------------------------------------ retrievers
class SparseRetriever:
    name = "sparse (TF-IDF word + char)"

    def __init__(self, passages):
        docs = [f"{p.title} {p.text}".lower() for p in passages]
        self.word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
        self.Mw = self.word.fit_transform(docs)
        self.Mc = self.char.fit_transform(docs)

    def scores(self, query):
        q = query.lower()
        sw = (self.Mw @ self.word.transform([q]).T).toarray().ravel()
        sc = (self.Mc @ self.char.transform([q]).T).toarray().ravel()
        return 0.5 * sw + 0.5 * sc


class DenseRetriever:
    """Sentence-embedding retriever. Embeddings are normalised, so the dot product is cosine similarity."""

    def __init__(self, passages, model_name=None, store=None, encoder=None):
        self.model_name = model_name or config.RAG_EMBED_MODEL
        self.name = f"dense ({self.model_name.split('/')[-1]})"
        if encoder is None:
            from sentence_transformers import SentenceTransformer   # optional dependency
            model = SentenceTransformer(self.model_name)
            encoder = lambda texts: model.encode(texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False)  # noqa: E731
        self.encode = encoder
        self.ids = [p.id for p in passages]
        texts = [f"{p.title}. {p.text}" if p.title else p.text for p in passages]
        store = (store or config.RAG_VECTOR_STORE)
        self.chroma = None
        if store == "chroma":
            self.chroma = _chroma_collection(self.model_name, self.ids, texts, self.encode)
            self.name += " + ChromaDB"
        else:
            self.M = normalize(np.asarray(self.encode(texts), dtype=np.float32))

    def scores(self, query):
        q = normalize(np.asarray(self.encode([query]), dtype=np.float32))[0]
        if self.chroma is None:
            return self.M @ q
        res = self.chroma.query(query_embeddings=[q.tolist()], n_results=min(50, len(self.ids)))
        out = np.zeros(len(self.ids), dtype=np.float32)
        pos = {pid: i for i, pid in enumerate(self.ids)}
        for pid, dist in zip(res["ids"][0], res["distances"][0]):
            out[pos[pid]] = 1.0 - float(dist)     # cosine distance -> similarity
        return out


def _chroma_collection(model_name, ids, texts, encode):
    """Persistent ChromaDB collection in instance/chroma. Rebuilt when the corpus changes."""
    import hashlib
    import chromadb                                              # optional dependency
    path = Path(config.BASE_DIR) / "instance" / "chroma"
    path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(path))
    digest = hashlib.sha1(("\n".join(ids) + "\n".join(texts) + model_name).encode("utf-8")).hexdigest()[:12]
    name = f"studentbudget_{digest}"
    existing = {c if isinstance(c, str) else c.name for c in client.list_collections()}
    if name in existing:
        return client.get_collection(name)
    for old in existing:
        if old.startswith("studentbudget_"):
            client.delete_collection(old)
    col = client.create_collection(name, metadata={"hnsw:space": "cosine"})
    vecs = normalize(np.asarray(encode(texts), dtype=np.float32))
    for i in range(0, len(ids), 500):
        col.add(ids=ids[i:i + 500], embeddings=vecs[i:i + 500].tolist(), documents=texts[i:i + 500])
    return col


class HybridRetriever:
    def __init__(self, sparse, dense, weight=None):
        self.sparse, self.dense = sparse, dense
        self.w = config.RAG_DENSE_WEIGHT if weight is None else weight
        self.name = f"hybrid ({dense.name} + TF-IDF)"

    def scores(self, query):
        return self.w * self.dense.scores(query) + (1 - self.w) * self.sparse.scores(query)


# ------------------------------------------------------------------ RAG service
class RagIndex:
    def __init__(self, passages=None, retriever=None):
        self.passages = passages if passages is not None else load_corpus()
        if retriever is None:
            retriever = SparseRetriever(self.passages)
            if config.RAG_EMBED_MODEL:
                try:
                    retriever = HybridRetriever(retriever, DenseRetriever(self.passages))
                except Exception as e:   # model not installed / no internet: keep the sparse retriever
                    print(f"[rag] dense retriever unavailable ({e.__class__.__name__}: {e}); using TF-IDF only")
        self.retriever = retriever
        # Curated student-budget passages get a small prior over the 776 general banking rows, for the same
        # reason knowledge.FaqIndex uses two tiers: banking questions otherwise crowd out the student answers.
        self.prior = np.array([1.0 if p.source == "Kaggle Banking FAQ" else config.RAG_CURATED_BOOST
                               for p in self.passages], dtype=np.float32)

    def retrieve(self, query, k=None):
        k = k or config.RAG_TOP_K
        s = self.retriever.scores(query) * self.prior
        top = np.argsort(-s)[:k]
        return [(self.passages[i], float(s[i])) for i in top]

    def answer(self, question, lang="en", k=None):
        """Grounded answer dict {reply, sources, passages} or None.
        None means: no LLM configured, nothing relevant retrieved, the model said NO_ANSWER,
        or the answer failed verification. The caller then falls back (Wikipedia / friendly reply)."""
        if not llm.available():
            return None
        hits = self.retrieve(question, k)
        if not hits or hits[0][1] < config.RAG_MIN_SCORE:
            return None
        passages = [p for p, _ in hits]
        out = llm.answer_from_passages(question, [p.as_prompt() for p in passages], lang)
        ok, cited = verify(out, passages, question)
        if not ok:
            return None
        sources = [passages[i - 1] for i in cited]
        lines = [f"[{i}] {passages[i - 1].label()}" + (f" ({passages[i - 1].url})" if passages[i - 1].url else "") for i in cited]
        reply = out.strip() + "\n\n" + ("Sumber" if lang == "bm" else "Sources") + ":\n" + "\n".join(lines)
        return {"reply": reply, "sources": [{"id": p.id, "label": p.label(), "url": p.url} for p in sources],
                "passages": [p.id for p in passages]}


def verify(text, passages, question=""):
    """Guardrails on the generated answer. Returns (ok, sorted cited passage numbers).
    Rejects: empty / NO_ANSWER, no citation, a citation to a passage that was not given,
    or any number that does not appear in the passages or the question (no invented rates or amounts)."""
    if not text or text.strip().upper().startswith(llm.NO_ANSWER):
        return False, []
    cited = sorted({int(n) for n in _CITE.findall(text)})
    if not cited or any(n < 1 or n > len(passages) for n in cited):
        return False, []
    body = _CITE.sub(" ", text)
    allowed = llm.numbers_in(" ".join(p.text + " " + p.title for p in passages)) | llm.numbers_in(question)
    if not llm.numbers_in(body) <= allowed:
        return False, []
    return True, cited


_index = None


def rag_index():
    global _index
    if _index is None:
        _index = RagIndex()
    return _index


def answer(question, lang="en"):
    """Entry point used by the chat service."""
    if not llm.available() or not is_knowledge_question(question):
        return None
    return rag_index().answer(question, lang)
