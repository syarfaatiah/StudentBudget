"""Compare RAG retrievers on the hand-written FAQ gold set. Writes reports/rag_evaluation.md and .json.

    python scripts/evaluate_rag.py

Retrievers compared (each searches the full RAG corpus: curated FAQ + aid guide + 776 Kaggle banking rows):
  1. TF-IDF word + char n-grams (sparse, always available)
  2. Dense: all-MiniLM-L6-v2 (English-only Sentence Transformers model, the common tutorial default)
  3. Dense: paraphrase-multilingual-MiniLM-L12-v2 (50+ languages including Malay)
  4. Hybrid: best dense model + TF-IDF

Rows 2-4 need `pip install -r requirements-optional.txt` and a one-time model download (internet).
If that is missing they are marked 'not run'.

HONESTY NOTES (also written into the report):
* The gold set is 30 queries written by the team (15 EN, 15 BM), not real user logs.
* The curated-source boost (RAG_CURATED_BOOST) and hybrid weight were chosen while looking at this
  same set, so treat the numbers as indicative, not as a held-out result.
* This measures retrieval only (is the right passage in the top k given to the LLM?). Answer quality
  also depends on the LLM; the citation/number guardrails are unit-tested in tests/test_rag.py.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DB_PATH", str(Path(tempfile.mkdtemp(prefix="sbrag_")) / "eval.db"))

import numpy as np  # noqa: E402

from app import config  # noqa: E402
from app.services import rag  # noqa: E402
from tests.faq_gold import GOLD  # noqa: E402

OUT = ROOT / "reports"
OUT.mkdir(exist_ok=True)
MODELS = ["sentence-transformers/all-MiniLM-L6-v2", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"]
KS = (1, 3, 4)


def evaluate(index):
    """Recall@k overall and split by language. GOLD alternates EN, BM."""
    res = {"all": {k: 0 for k in KS}, "en": {k: 0 for k in KS}, "bm": {k: 0 for k in KS}}
    t0 = time.perf_counter()
    for n, (q, g) in enumerate(GOLD):
        ids = [p.id for p, _ in index.retrieve(q, max(KS))]
        lang = "en" if n % 2 == 0 else "bm"
        for k in KS:
            hit = f"faq:{g}" in ids[:k]
            res["all"][k] += hit
            res[lang][k] += hit
    ms = (time.perf_counter() - t0) * 1000 / len(GOLD)
    sizes = {"all": len(GOLD), "en": (len(GOLD) + 1) // 2, "bm": len(GOLD) // 2}
    out = {grp: {f"R@{k}": round(v / sizes[grp], 3) for k, v in d.items()} for grp, d in res.items()}
    out["ms_per_query"] = round(ms, 1)
    return out


def main():
    passages = rag.load_corpus()
    sparse = rag.SparseRetriever(passages)
    rows = [("TF-IDF word + char (sparse)", evaluate(rag.RagIndex(passages, sparse)))]
    dense_ok = {}
    for m in MODELS:
        label = f"Dense: {m.split('/')[-1]}"
        try:
            t0 = time.perf_counter()
            d = rag.DenseRetriever(passages, model_name=m, store="memory")
            print(f"{label}: encoded {len(passages)} passages in {time.perf_counter() - t0:.1f}s")
            dense_ok[m] = d
            rows.append((label, evaluate(rag.RagIndex(passages, d))))
        except Exception as e:
            print(f"{label}: not run ({e.__class__.__name__}: {e})")
            rows.append((label, None))
    if dense_ok:
        best = max(dense_ok, key=lambda m: next(r for lbl, r in rows if r and lbl.endswith(m.split('/')[-1]))["all"]["R@4"])
        hy = rag.HybridRetriever(sparse, dense_ok[best])
        rows.append((f"Hybrid: {best.split('/')[-1]} + TF-IDF (w={hy.w})", evaluate(rag.RagIndex(passages, hy))))
    else:
        rows.append(("Hybrid: dense + TF-IDF", None))

    data = {"corpus_passages": len(passages), "gold_queries": len(GOLD), "top_k_used_by_rag": config.RAG_TOP_K,
            "curated_boost": config.RAG_CURATED_BOOST, "results": {lbl: r for lbl, r in rows}}
    (OUT / "rag_evaluation.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

    lines = ["# RAG retrieval evaluation", "",
             f"Corpus: {len(passages)} passages (curated student FAQ, aid guide, Kaggle Banking FAQ, data/knowledge/*.md). "
             f"Gold set: {len(GOLD)} hand-written queries (15 English, 15 Malay). The RAG step passes the top {config.RAG_TOP_K} passages to the LLM, so R@4 is the key number.", "",
             "| Retriever | R@1 | R@3 | R@4 | EN R@4 | BM R@4 | ms/query |", "|---|---|---|---|---|---|---|"]
    for lbl, r in rows:
        if r is None:
            lines.append(f"| {lbl} | not run | | | | | |")
        else:
            a = r["all"]
            lines.append(f"| {lbl} | {a['R@1']:.2f} | {a['R@3']:.2f} | {a['R@4']:.2f} | {r['en']['R@4']:.2f} | {r['bm']['R@4']:.2f} | {r['ms_per_query']} |")
    lines += ["", "**Honest limits**", "",
              "* The 30 queries were written by the team, not collected from real users.",
              f"* The curated-source boost ({config.RAG_CURATED_BOOST}) and hybrid weight ({config.RAG_DENSE_WEIGHT}) were set while looking at this set, so these are indicative numbers, not a held-out result.",
              "* Retrieval only. Generated answers are additionally checked by code: every answer must cite a retrieved passage, and any number not found in the passages makes the answer rejected (tests/test_rag.py).",
              "* 'not run' = the Sentence Transformers model could not be loaded (install requirements-optional.txt and run once with internet)."]
    (OUT / "rag_evaluation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    np.random.seed(0)
    main()
