"""LLM-assisted, rule-guarded advice.

The rule engine computes every number. The LLM may only PHRASE the advice. Its output is
rejected (we fall back to the template) if it contains a number that is not in the facts we gave
it, so it cannot invent or miscalculate money. Without GEMINI_API_KEY or ANTHROPIC_API_KEY this is a no-op.

For knowledge questions the LLM is the generation step of RAG (services/rag.py): it only sees
retrieved passages and must cite them. There is no free-form, unsourced answering.
"""
import re

import requests

from app import config

_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def numbers_in(text):
    return {n.replace(",", "") for n in _NUM.findall(text)}


def phrase_advice(facts: dict, lang: str, template_text: str):
    """Return (text, used_llm). `facts` holds the already-computed numbers."""
    if not available():
        return template_text, False
    allowed = numbers_in(str(facts)) | numbers_in(template_text)
    prompt = (
        "You are a friendly budgeting buddy for Malaysian university students. "
        f"Reply in {'casual Bahasa Malaysia' if lang == 'bm' else 'casual Manglish (mix of English and Malay)' if lang == 'rojak' else 'friendly English'}, "
        "max 4 short sentences, like a kind older friend giving spending advice. Keep every RM amount and number from the DRAFT exactly. "
        "Use ONLY the numbers in FACTS. Do not give investment advice.\n"
        f"FACTS: {facts}\nDRAFT: {template_text}\nRewrite the draft so it sounds like a real person talking: warm, natural, not robotic."
    )
    text = _call(prompt, max_tokens=300, timeout=8)
    if not text or not numbers_in(text) <= allowed:
        return template_text, False
    return text, True


def provider():
    """Which LLM is configured: 'gemini', 'anthropic' or None (no key = no LLM calls at all)."""
    p = config.LLM_PROVIDER
    if p == "gemini":
        return "gemini" if config.GEMINI_API_KEY else None
    if p == "anthropic":
        return "anthropic" if config.ANTHROPIC_API_KEY else None
    if config.GEMINI_API_KEY:
        return "gemini"
    if config.ANTHROPIC_API_KEY:
        return "anthropic"
    return None


def available():
    return provider() is not None


def _call(prompt: str, max_tokens: int, timeout: int):
    """One LLM call to the configured provider. Returns the reply text or None
    (no key / HTTP error / network error / empty reply)."""
    p = provider()
    try:
        if p == "gemini":
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{config.GEMINI_MODEL}:generateContent",
                headers={"x-goog-api-key": config.GEMINI_API_KEY, "content-type": "application/json"},
                # Gemini 3 models may spend tokens on internal reasoning, so leave headroom above max_tokens
                json={"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                      "generationConfig": {"maxOutputTokens": max_tokens * 4, "temperature": 0.2}},
                timeout=timeout,
            )
            if not r.ok:
                return None
            cands = r.json().get("candidates") or []
            parts = (cands[0].get("content") or {}).get("parts", []) if cands else []
            out = "".join(pt.get("text", "") for pt in parts if not pt.get("thought")).strip()
            return out or None
        if p == "anthropic":
            r = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": config.LLM_MODEL, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]},
                timeout=timeout,
            )
            if not r.ok:
                return None
            out = "".join(b.get("text", "") for b in r.json().get("content", [])).strip()
            return out or None
    except (requests.RequestException, ValueError, KeyError, IndexError):
        return None
    return None


NO_ANSWER = "NO_ANSWER"


def answer_from_passages(question: str, passages: list, lang: str):
    """Generation step of RAG. The model sees ONLY the numbered passages and must cite them as [1], [2]...
    It replies NO_ANSWER when the passages do not cover the question. The caller (services/rag.py)
    still checks the citations and numbers before showing anything. Returns text or None."""
    style = ("casual Bahasa Malaysia, mesra macam kawan" if lang == "bm"
             else "casual Manglish (mix of English and Malay)" if lang == "rojak" else "friendly, simple English")
    ctx = "\n".join(f"[{i}] ({p['source']}) {p['title']}: {p['text']}" for i, p in enumerate(passages, 1))
    prompt = (
        "You are StudentBudget, a budgeting buddy for Malaysian university students.\n"
        "Answer the QUESTION using ONLY the PASSAGES below. Rules:\n"
        "1. Every sentence that states a fact must end with the passage number it came from, like [1] or [2].\n"
        "2. Do not add facts, figures, rates, dates or eligibility rules that are not in the passages.\n"
        f"3. If the passages do not answer the question, or the message is not a question (a greeting, thanks, 'ok', "
        f"'understand', small talk), reply with exactly {NO_ANSWER} and nothing else.\n"
        "4. General education only: no investment picks. You do not know the user's balance, so never state personal figures.\n"
        f"5. Write in {style}, max 4 short sentences.\n\n"
        f"PASSAGES:\n{ctx}\n\nQUESTION: {question[:500]}"
    )
    return _call(prompt, max_tokens=350, timeout=20)
