"""Peer comparison using the Kaggle 'Student Spending Dataset'.

CAUTION: that dataset is fictional/synthetic (per its own description) and its currency is unstated.
Only *shares* (% of total spending) are compared, never amounts, and the UI labels it as indicative.
"""
import json
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "peer_benchmark.json"


def benchmark():
    if not _PATH.exists():
        return None
    return json.loads(_PATH.read_text(encoding="utf-8"))


def compare(by_cat):
    b = benchmark()
    total = sum(by_cat.values())
    if not b or total <= 0:
        return None
    rows = []
    for cat, ref in b["share_by_category"].items():
        mine = by_cat.get(cat, 0) / total
        rows.append({"category": cat, "you_pct": round(mine * 100, 1), "peer_pct": round(ref * 100, 1), "diff_pct": round((mine - ref) * 100, 1)})
    rows.sort(key=lambda r: -abs(r["diff_pct"]))
    return {"rows": rows, "source": b["source"], "note": "Shares of total spending; reference data is fictional, so treat as indicative only."}
