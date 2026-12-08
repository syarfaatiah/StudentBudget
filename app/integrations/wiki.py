"""Free general-knowledge fallback (Wikipedia, no API key).

Only used for question-like messages the budget engine cannot answer. It returns the first sentences of the
best matching article and names the source, so the answer is checkable. Network errors -> None."""
import re

import requests

from app import config

_QW = re.compile(r"^(?:tell me about|what is|what are|what's|who is|who was|who are|where is|when was|when is|define|explain|"
                 r"apa itu|apakah|apa tu|siapa|siapakah|di mana|dimana|bila|terangkan|ceritakan tentang|cerita pasal)\s+", re.I)
_LOOKS_Q = re.compile(r"\?|^(?:what|who|where|when|define|explain|tell me about|apa|apakah|siapa|di ?mana|bila|terangkan|ceritakan)\b", re.I)
HEADERS = {"User-Agent": "StudentBudget/1.0 (UiTM CSC649 student project)"}


def topic_of(text):
    t = re.sub(r"[?!.]+$", "", text.strip())
    t = _QW.sub("", t).strip()
    t = re.sub(r"^(?:the|a|an)\s+", "", t, flags=re.I)
    return t[:80]


def is_question(text):
    return bool(_LOOKS_Q.search(text.strip()))


def answer(text, lang="en"):
    if not getattr(config, "WIKI_FALLBACK", True) or not is_question(text):
        return None
    topic = topic_of(text)
    if len(topic) < 3:
        return None
    for wl in ([("ms" if lang == "bm" else "en")] + (["en"] if lang == "bm" else [])):
        try:
            s = requests.get(f"https://{wl}.wikipedia.org/w/api.php", headers=HEADERS, timeout=6,
                             params={"action": "opensearch", "search": topic, "limit": 1, "format": "json"})
            hits = s.json()[1] if s.ok else []
            if not hits:
                continue
            title = hits[0]
            r = requests.get(f"https://{wl}.wikipedia.org/api/rest_v1/page/summary/" + requests.utils.quote(title.replace(" ", "_")),
                             headers=HEADERS, timeout=6)
            if not r.ok:
                continue
            j = r.json()
            extract = (j.get("extract") or "").strip()
            if not extract or j.get("type") == "disambiguation":
                continue
            sents = re.split(r"(?<=[.!?])\s+", extract)
            short = " ".join(sents[:2])[:420]
            return f"{short}\n(Sumber: Wikipedia – {title})" if lang == "bm" else f"{short}\n(Source: Wikipedia – {title})"
        except (requests.RequestException, ValueError, IndexError, KeyError):
            continue
    return None
