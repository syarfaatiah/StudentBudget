"""Import external Kaggle datasets (put the CSVs in data/external/) and evaluate honestly.

  banking_knowledge_base_1000.csv  -> data/faq_extra.json   (general finance FAQ; India-specific rows dropped)
  student_spending.csv (fictional) -> data/peer_benchmark.json (category shares, for comparison only)
"""
import json, re, sys
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "data" / "external"
INDIA = re.compile(r"Aadhaar|\bPAN\b|\bRBI\b|\bUPI\b|₹|\bRs\.?\b|lakh|crore|IFSC|SEBI|NEFT|RTGS|IMPS|\bIRDAI\b|\bNPCI\b|Jan Dhan|\bPPF\b|\bNPS\b|Atal|Mudra|Sukanya|Jeevan|Bima|Kisan|FASTag|\bGST\b", re.I)


def find(pattern):
    hits = sorted(EXT.glob(pattern))
    return hits[0] if hits else None


def import_banking():
    p = find("banking*.csv")
    if not p:
        print("banking csv not found in", EXT); return None
    kb = pd.read_csv(p).dropna(subset=["Question", "Answer"])
    kb["Question"] = kb.Question.str.strip(); kb["Answer"] = kb.Answer.str.strip()
    kb = kb.drop_duplicates("Question")
    india = kb.apply(lambda r: bool(INDIA.search(r.Question + " " + r.Answer)), axis=1)
    keep = kb[~india]
    out = [{"q": r.Question, "a": r.Answer, "section": r.Section} for r in keep.itertuples()]
    (ROOT / "data" / "faq_extra.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"banking: {len(kb)} unique rows, dropped {int(india.sum())} India-specific, kept {len(out)} -> data/faq_extra.json")
    return keep


def import_spending():
    p = find("student_spending*.csv")
    if not p:
        print("student spending csv not found"); return None
    s = pd.read_csv(p)
    cols = ["housing", "food", "transportation", "books_supplies", "entertainment", "personal_care", "technology", "health_wellness", "miscellaneous"]
    tot = s[cols].sum(axis=1)
    share = (s[cols].div(tot, axis=0)).mean().round(4).to_dict()
    mapping = {"food": "food", "transportation": "transport", "books_supplies": "study", "entertainment": "entertainment",
               "personal_care": "shopping", "technology": "shopping", "health_wellness": "health", "miscellaneous": "other", "housing": "rent"}
    mapped = {}
    for k, v in share.items(): mapped[mapping[k]] = round(mapped.get(mapping[k], 0) + v, 4)
    out = {"source": "Kaggle 'Student Spending Dataset' (fictional/synthetic per its description)", "rows": int(len(s)),
           "currency": "unstated", "share_by_category": mapped, "raw_share": share,
           "median_monthly_non_tuition_total": float(s[cols].sum(axis=1).median())}
    (ROOT / "data" / "peer_benchmark.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("spending: category shares ->", mapped)
    return s


if __name__ == "__main__":
    import_banking(); import_spending()
