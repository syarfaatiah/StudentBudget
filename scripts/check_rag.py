"""Diagnose the RAG pipeline step by step (key, Gemini call, retrieval, generation, verification).

    python scripts\\check_rag.py "is it safe to keep money in an e-wallet"

Prints what happens at each step so you can see why a question did or did not get a RAG answer.
The API key itself is never printed.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402

from app import config  # noqa: E402
from app.integrations import llm  # noqa: E402
from app.services import rag  # noqa: E402

q = " ".join(sys.argv[1:]) or "is it safe to keep money in an e-wallet"
print(f"Question: {q}\n")

print("1) LLM settings")
print(f"   provider       : {llm.provider() or 'NONE (no key loaded, so RAG is skipped)'}")
print(f"   GEMINI_API_KEY : {'set (' + str(len(config.GEMINI_API_KEY)) + ' chars)' if config.GEMINI_API_KEY else 'EMPTY'}")
print(f"   GEMINI_MODEL   : {config.GEMINI_MODEL}")
print(f"   RAG_EMBED_MODEL: {config.RAG_EMBED_MODEL or '(empty, TF-IDF only)'}")
if not llm.available():
    print("\n   -> Put GEMINI_API_KEY=... in C:\\StudentBudget\\.env (not .env.example) and restart the app.")
    sys.exit(1)

if llm.provider() == "gemini":
    print("\n2) Direct Gemini test call")
    try:
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent",
            headers={"x-goog-api-key": config.GEMINI_API_KEY, "content-type": "application/json"},
            json={"contents": [{"role": "user", "parts": [{"text": "Reply with the word OK."}]}]}, timeout=30)
        print(f"   HTTP {r.status_code}")
        if not r.ok:
            print("   " + r.text[:600].replace("\n", "\n   "))
            if r.status_code == 404:
                print("   -> Model name not found. Try GEMINI_MODEL=gemini-3.5-flash-lite in .env")
            elif r.status_code in (400, 403):
                print("   -> Key rejected. Create a new key at https://aistudio.google.com/apikey")
            elif r.status_code == 429:
                print("   -> Free quota used up for now. Wait a minute (or until tomorrow) and try again.")
            sys.exit(1)
        print("   Gemini works.")
    except requests.RequestException as e:
        print(f"   Network error: {e}")
        sys.exit(1)

print("\n3) Retrieval (top passages)")
idx = rag.rag_index()
print(f"   retriever: {idx.retriever.name}")
hits = idx.retrieve(q)
for i, (p, s) in enumerate(hits, 1):
    print(f"   [{i}] {s:.3f}  {p.label()[:90]}")
if hits[0][1] < config.RAG_MIN_SCORE:
    print(f"   -> Top score below RAG_MIN_SCORE ({config.RAG_MIN_SCORE}); question treated as not covered.")
    sys.exit(1)

print("\n4) Generation (raw LLM output)")
out = llm.answer_from_passages(q, [p.as_prompt() for p, _ in hits], "en")
print("   " + (out or "(None: call failed or empty reply)").replace("\n", "\n   "))

print("\n5) Verification")
ok, cited = rag.verify(out, [p for p, _ in hits], q)
if ok:
    print(f"   PASSED, cites {cited}. The chatbot will show this answer with sources.")
else:
    reason = ("LLM said NO_ANSWER (passages do not cover the question)" if out and out.strip().upper().startswith("NO_ANSWER")
              else "no valid [n] citation" if out and not rag._CITE.search(out)
              else "contains a number that is not in the passages" if out else "no output")
    print(f"   REJECTED: {reason}. The chatbot falls back to its normal answer.")
