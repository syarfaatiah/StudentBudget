"""RAG: retrieval quality, guardrails on the generated answer, provider switch and chat wiring.
No network: the LLM call is replaced with a fake, and the dense retriever uses a stub encoder."""
import hashlib

import numpy as np
import pytest

from app import config
from app.integrations import llm
from app.services import rag
from tests.faq_gold import GOLD


@pytest.fixture(scope="module")
def index():
    return rag.RagIndex()


@pytest.fixture()
def with_key(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")


# ---------------------------------------------------------------- corpus + retrieval
def test_corpus_has_all_sources(index):
    sources = {p.source for p in index.passages}
    assert {"StudentBudget FAQ", "StudentBudget aid guide", "Kaggle Banking FAQ"} <= sources
    assert len(index.passages) > 700


def test_sparse_recall_at_4_on_gold_set(index):
    hit = sum(any(p.id == f"faq:{g}" for p, _ in index.retrieve(q, 4)) for q, g in GOLD)
    assert hit / len(GOLD) >= 0.85


def test_malay_question_retrieves_curated_passage(index):
    ids = [p.id for p, _ in index.retrieve("apa itu dana kecemasan", 4)]
    assert "faq:2" in ids


def test_markdown_documents_are_chunked(tmp_path):
    kdir = tmp_path / "data" / "knowledge"
    kdir.mkdir(parents=True)
    (kdir / "aid.md").write_text("---\ntitle: Student aid\nsource: Test office\nurl: https://example.org\n---\n"
                                 "# Hardship fund\nStudents can apply with a letter.\n\n# Food bank\nOpen on Fridays.",
                                 encoding="utf-8")
    docs = [p for p in rag.load_corpus(tmp_path) if p.id.startswith("doc:")]
    assert [d.title for d in docs] == ["Hardship fund", "Food bank"]
    assert docs[0].source == "Test office" and docs[0].url == "https://example.org"


# ---------------------------------------------------------------- guardrails
def _p(text, title=""):
    return rag.Passage("x", title, text, "Test")


def test_verify_accepts_cited_answer():
    ok, cited = rag.verify("Save 10 to 20% of income [1].", [_p("A common target is 10 to 20% of income.")])
    assert ok and cited == [1]


@pytest.mark.parametrize("text", [
    "NO_ANSWER",
    "",
    "Save some money every month.",                 # no citation
    "Save 10 to 20% of income [3].",                # cites a passage that was not given
    "PTPTN interest is 1% a year [1].",             # number not in any passage
])
def test_verify_rejects(text):
    ok, _ = rag.verify(text, [_p("A common target is 10 to 20% of income.")])
    assert not ok


def test_no_llm_key_means_no_rag(monkeypatch, index):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    called = []
    monkeypatch.setattr(llm, "answer_from_passages", lambda *a: called.append(1))
    assert index.answer("what is inflation") is None and not called


def test_answer_has_sources(monkeypatch, with_key, index):
    seen = {}

    def fake(q, passages, lang):
        seen["passages"] = passages
        return "Inflation means prices rise over time, so each ringgit buys less [1]."
    monkeypatch.setattr(llm, "answer_from_passages", fake)
    res = index.answer("what is inflation")
    assert res and "Sources:" in res["reply"] and "[1]" in res["reply"]
    assert len(seen["passages"]) == config.RAG_TOP_K
    assert res["sources"][0]["id"] == res["passages"][0]


def test_invented_number_is_dropped(monkeypatch, with_key, index):
    monkeypatch.setattr(llm, "answer_from_passages", lambda *a: "Inflation in Malaysia is 7.3% [1].")
    assert index.answer("what is inflation") is None


# ---------------------------------------------------------------- dense / hybrid / ChromaDB (stub encoder)
def _stub_encoder(texts):
    """Bag of hashed words -> 64-dim vector. Deterministic, no model download."""
    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, t in enumerate(texts):
        for w in t.lower().split():
            out[i, int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1
    return out


def test_hybrid_retriever_with_stub(index):
    dense = rag.DenseRetriever(index.passages, model_name="stub", store="memory", encoder=_stub_encoder)
    hy = rag.RagIndex(index.passages, rag.HybridRetriever(rag.SparseRetriever(index.passages), dense, 0.5))
    assert "faq:7" in [p.id for p, _ in hy.retrieve("what is inflation", 4)]


def test_chroma_store_with_stub(index, monkeypatch, tmp_path):
    pytest.importorskip("chromadb")
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    small = index.passages[:40]
    mem = rag.DenseRetriever(small, model_name="stub", store="memory", encoder=_stub_encoder)
    chroma = rag.DenseRetriever(small, model_name="stub", store="chroma", encoder=_stub_encoder)
    q = "how to start saving"
    assert int(np.argmax(mem.scores(q))) == int(np.argmax(chroma.scores(q)))


# ---------------------------------------------------------------- provider switch
class _Resp:
    ok = True

    def __init__(self, data):
        self._d = data

    def json(self):
        return self._d


def test_gemini_call_parsing(monkeypatch, with_key):
    sent = {}

    def fake_post(url, headers, json, timeout):
        sent.update(url=url, headers=headers)
        return _Resp({"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}, {"text": "Hello [1]"}]}}]})
    monkeypatch.setattr(llm.requests, "post", fake_post)
    assert llm._call("hi", 50, 5) == "Hello [1]"
    assert config.GEMINI_MODEL in sent["url"] and sent["headers"]["x-goog-api-key"] == "test-key"


def test_provider_auto_detect(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "a")
    assert llm.provider() == "anthropic"
    monkeypatch.setattr(config, "GEMINI_API_KEY", "g")
    assert llm.provider() == "gemini"
    monkeypatch.setattr(config, "LLM_PROVIDER", "anthropic")
    assert llm.provider() == "anthropic"


# ---------------------------------------------------------------- chat wiring
def test_chat_uses_rag_for_uncovered_question(client, monkeypatch):
    from app.services import chat
    monkeypatch.setattr(chat.rag, "answer", lambda text, lang: {
        "reply": "A demand draft is a prepaid bank payment [1].\n\nSources:\n[1] Kaggle Banking FAQ: What is a Demand Draft?",
        "sources": [{"id": "bank:5", "label": "Kaggle Banking FAQ: What is a Demand Draft?", "url": ""}], "passages": ["bank:5"]})
    monkeypatch.setattr(chat.knowledge.faq_index(), "answer", lambda *a, **k: (None, 0.0))
    client.register("ragu1")
    r = client.post("/api/chat", {"message": "tell me about demand drafts please"}).get_json()
    assert r["source"] == "rag" and r["sources"][0]["id"] == "bank:5" and "Sources:" in r["reply"]


def test_rag_comes_before_stored_faq_when_key_set(client, monkeypatch, with_key):
    monkeypatch.setattr(llm, "answer_from_passages", lambda q, p, lang: "Inflation means prices go up over time [1].")
    client.register("ragu2")
    r = client.post("/api/chat", {"message": "what is inflation"}).get_json()
    assert r["source"] == "rag" and "Sources:" in r["reply"]


def test_faq_fallback_when_llm_has_no_answer(client, monkeypatch, with_key):
    monkeypatch.setattr(llm, "answer_from_passages", lambda q, p, lang: "NO_ANSWER")
    client.register("ragu3")
    r = client.post("/api/chat", {"message": "what is inflation"}).get_json()
    assert r["source"] == "faq_retrieval" and "Sources:" not in r["reply"]


def test_money_commands_never_go_to_rag(client, monkeypatch, with_key):
    called = []
    monkeypatch.setattr(llm, "answer_from_passages", lambda *a: called.append(1) or "x [1]")
    client.register("ragu4")
    r = client.post("/api/chat", {"message": "beli nasi lemak rm5"}).get_json()
    assert r["decision"] == "confirm" and not called


@pytest.mark.parametrize("text", ["understand", "ok", "faham", "thanks", "ok faham", "i understand now", "thank you so much"])
def test_small_talk_never_goes_to_rag(client, monkeypatch, with_key, text):
    called = []
    monkeypatch.setattr(llm, "answer_from_passages", lambda *a: called.append(1) or "Compound interest grows [1].")
    client.register("ragst" + str(abs(hash(text)) % 10000))
    r = client.post("/api/chat", {"message": text}).get_json()
    assert r["source"] != "rag" and not called


@pytest.mark.parametrize("text", ["what is compound interest", "apa itu BNPL", "compound interest?", "beza debit card dengan credit card"])
def test_questions_are_knowledge_questions(text):
    assert rag.is_knowledge_question(text)
