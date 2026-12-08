"""LLM-assisted, rule-guarded advice.

The rule engine computes every number. The LLM may only PHRASE the advice. Its output is
rejected (we fall back to the template) if it contains a number that is not in the facts we gave
it, so it cannot invent or miscalculate money. Without ANTHROPIC_API_KEY this is a no-op.
"""
import re

import requests

from app import config

_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def numbers_in(text):
    return {n.replace(",", "") for n in _NUM.findall(text)}


def phrase_advice(facts: dict, lang: str, template_text: str):
    """Return (text, used_llm). `facts` holds the already-computed numbers."""
    if not config.ANTHROPIC_API_KEY:
        return template_text, False
    allowed = numbers_in(str(facts)) | numbers_in(template_text)
    prompt = (
        "You are a friendly budgeting buddy for Malaysian university students. "
        f"Reply in {'casual Bahasa Malaysia' if lang == 'bm' else 'casual Manglish (mix of English and Malay)' if lang == 'rojak' else 'friendly English'}, "
        "max 4 short sentences, like a kind older friend giving spending advice. Keep every RM amount and number from the DRAFT exactly. "
        "Use ONLY the numbers in FACTS. Do not give investment advice.\n"
        f"FACTS: {facts}\nDRAFT: {template_text}\nRewrite the draft so it sounds like a real person talking: warm, natural, not robotic."
    )
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": config.LLM_MODEL, "max_tokens": 300, "messages": [{"role": "user", "content": prompt}]},
            timeout=8,
        )
        if not r.ok:
            return template_text, False
        text = "".join(b.get("text", "") for b in r.json().get("content", [])).strip()
        if not text or not numbers_in(text) <= allowed:
            return template_text, False
        return text, True
    except requests.RequestException:
        return template_text, False


def answer_general(text: str, lang: str):
    """Free-form answer for questions the rule engine cannot handle (any topic, casual tone).
    Needs ANTHROPIC_API_KEY. It can only talk: it has no access to the ledger and cannot save anything.
    Returns text or None (no key / network error / empty)."""
    if not config.ANTHROPIC_API_KEY:
        return None
    style = ("casual Bahasa Malaysia / Manglish, mesra macam kawan" if lang == "bm" else "friendly casual English (Manglish is fine)")
    prompt = (
        "You are StudentBudget, a friendly buddy for Malaysian university students. Answer the question in " + style + ", max 5 short sentences. "
        "Answer any topic helpfully. For money topics give general education only, no investment picks. "
        "You do NOT know the user's balance or transactions, so never state personal figures. "
        "If the user seems to want to record or change money, tell them to type it like 'spent RM8 on lunch'.\n"
        f"QUESTION: {text[:500]}"
    )
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": config.LLM_MODEL, "max_tokens": 350, "messages": [{"role": "user", "content": prompt}]},
            timeout=20,
        )
        if not r.ok:
            return None
        out = "".join(b.get("text", "") for b in r.json().get("content", [])).strip()
        return out or None
    except requests.RequestException:
        return None
