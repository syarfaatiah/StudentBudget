# Real Manglish text: does it help the chatbot?

Source: Malaysian Manglish NLP Dataset (MIT, `vexccz/manglish-nlp-dataset`, v3.3). Script: `scripts/eval_manglish.py`.

**Why not train intents on it.** Its labels (question / statement / opinion / complaint...) are general speech acts about football, food, songs and
politics, not our budget intents (add_expense, check_balance...). Training on them as intents would be wrong. Also, 1375 of the 1381 texts in its
test file also appear in its train file, so that test file was NOT used (it would leak).

**How it is used instead.** As real out-of-domain chat. A good bot must not turn "Perak kalah final sedih gila" into a money action.
Filtering: non-augmented rows only, unique, 12-140 characters, no digits or money words -> 12,261 sentences; split 80/20 by text
(pool 9,808, held-out 2,453). Metric = share of held-out sentences routed to a money intent with confidence >= 0.55 (would run) or 0.30-0.55 (would ask "did you mean...?").

| Out-of-scope examples added | Would run a money action | Would ask "did you mean?" | Informal gold acc (50 hand-written) |
|---|---|---|---|
| none (baseline) | 6.9% | 20.5% | 0.90 |
| 100 | 1.0% | 0.5% | 0.88 |
| 300 | 0.7% | 0.0% | 0.86 |
| 600 | 0.7% | 0.0% | 0.84 |
| 1200 | 0.7% | 0.0% | 0.84 |

**Decision.** Ship 80 sentences (`data/manglish_oos.csv`). Shipped model: would-run 1.1%, would-ask 0.4%, informal gold 0.88 (one borderline phrase,
"batalkn yg last tu" (undo), dropped from confidence 0.60 to 0.56). More examples cut false triggers only a little more but cost accuracy on real
money phrases, so more is not better. Main hand-written intent set (87 sentences): 0.816 -> 0.828 model only, 0.839 -> 0.851 hybrid (+1 sentence, within noise).

**Slang.** Real posts showed words our normaliser missed: tk, mmg, leh, gi, blnja, skrg and dialect words (ambo, kamek, hang, mung, gilo, gilak, kitak). Added.

**Limits.** The sentences come from social media about general life, not students talking about money. The gold sets are small and developer-written.
No claim is made about real users; the classmate survey is still the missing real test set.
