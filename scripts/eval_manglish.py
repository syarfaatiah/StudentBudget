"""Does real Manglish social-media text help the chatbot? (dataset: Malaysian Manglish NLP Dataset, MIT, vexccz/manglish-nlp-dataset)

Its labels (question/statement/opinion...) are NOT our budget intents, so we do not train on them as intents. We use the
sentences as REAL out-of-domain text: a good bot must not turn "Perak kalah final sedih gila" into a money action.
Metric: false-trigger rate = share of non-money Manglish sentences routed to a money intent with confidence >= CONF_EXECUTE
(would run) or >= CONF_CONFIRM (would ask 'did you mean...?'). Held-out split by text; the dataset's own test file is NOT used
because 1375 of its 1381 texts also appear in its train file.
Usage: python scripts/eval_manglish.py path/to/manglish_final_train.jsonl [--write-sample]
"""
import csv, json, random, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config
from app.nlu import data_gen, slang
from app.nlu.intent import IntentModel
from tests.informal_gold import GOLD

MONEY = re.compile(r"\b(?:rm|myr|ringgit|duit|wang|bayar|bayaran|belanja|beli|harga|gaji|elaun|bil|sewa|yuran|bajet|budget|simpan|jimat|hutang|loan|baki|"
                   r"topup|top-up|price|pay|paid|buy|bought|spent|spend|cost|salary|save|saving|cash|murah|mahal|bank|ptptn|allowance)\b|\d", re.I)
NONMONEY_INTENTS = {"out_of_scope", "faq", "greet", "help", "unknown"}


def load(path):
    seen, out = set(), []
    for l in open(path, encoding="utf-8"):
        r = json.loads(l)
        t = " ".join(r["text"].split())
        if r.get("is_augmented") or t.lower() in seen or not (12 <= len(t) <= 140) or MONEY.search(t):
            continue
        seen.add(t.lower()); out.append(t)
    return out


def rates(model, texts):
    run = ask = 0
    for t in texts:
        p = model.predict_gated(slang.normalize(t))
        if p["intent"] in NONMONEY_INTENTS:
            continue
        if p["confidence"] >= config.CONF_EXECUTE:
            run += 1
        elif p["confidence"] >= config.CONF_CONFIRM:
            ask += 1
    n = len(texts)
    return run / n, ask / n


def gold_acc(model):
    ok = sum(model.predict_gated(slang.normalize(t))["intent"] == y for t, y in GOLD)
    return ok / len(GOLD)


def main():
    path = sys.argv[1]
    texts = load(path)
    random.Random(7).shuffle(texts)
    cut = int(len(texts) * .8)
    train_t, held = texts[:cut], texts[cut:]
    print(f"non-money, non-augmented, unique Manglish sentences: {len(texts)}  (train pool {len(train_t)}, held-out {len(held)})")
    X, y = data_gen.generate(manglish=False)
    base = IntentModel("lr").train(X, y, save=False)
    r0, a0 = rates(base, held)
    print(f"BASELINE   would-run {r0:.1%}  would-ask {a0:.1%}  informal-gold acc {gold_acc(base):.3f}")
    res = {"n_pool": len(train_t), "held": len(held), "baseline": {"run": r0, "ask": a0, "gold": gold_acc(base)}}
    for k in (100, 300, 600, 1200):
        sample = train_t[:k]
        m = IntentModel("lr").train(X + sample, y + ["out_of_scope"] * len(sample), save=False)
        r, a = rates(m, held)
        g = gold_acc(m)
        print(f"+{k:<5} oos   would-run {r:.1%}  would-ask {a:.1%}  informal-gold acc {g:.3f}")
        res[f"oos_{k}"] = {"run": r, "ask": a, "gold": g}
    Path("reports").mkdir(exist_ok=True)
    json.dump(res, open("reports/manglish_eval.json", "w"), indent=1)
    if "--write-sample" in sys.argv:
        k = int(next((a.split("=")[1] for a in sys.argv if a.startswith("--k=")), 600))
        with open("data/manglish_oos.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(["text"]); [w.writerow([t]) for t in train_t[:k]]
        print("wrote data/manglish_oos.csv", k)


if __name__ == "__main__":
    main()
