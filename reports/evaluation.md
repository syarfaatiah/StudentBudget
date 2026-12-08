# StudentBudget – evaluation report

Generated 2026-12-07 14:32 · intent backend in app: `lr`

> **How to read this.** *Hand-written held-out* = sentences a human wrote independently of the training templates (not real-user logs). *Synthetic* = template-generated or simulated data. They are reported separately and never mixed. SetFit/GLiNER are only evaluated when installed and their weights can be downloaded.

## 1. Intent classification
Training: 1012 synthetic utterances, 22 intents. Test: 87 hand-written held-out sentences.

| Model | Accuracy (hand-written, model only) | Accuracy (hybrid + rules) | Macro P | Macro R | Macro F1 | Synthetic 5-fold acc | p50 / p95 latency |
|---|---|---|---|---|---|---|---|
| lr | 0.8161 | **0.8391** | 0.8644 | 0.8477 | 0.8489 | 0.9585 | 3.36 / 5.55 ms |
| svm | 0.8276 | **0.8391** | 0.8638 | 0.8432 | 0.8452 | 0.9526 | 14.37 / 17.78 ms |
| nb | 0.7241 | **0.7471** | 0.7856 | 0.7545 | 0.7467 | 0.9041 | 4.86 / 7.14 ms |
| setfit | 0.8506 | **0.8966** | 0.9315 | 0.9083 | 0.9089 | None | 37.44 / 46.23 ms |

Best on hand-written set: **setfit**.

**lr – confidence gate (hand-written set):** executed 68 (acc 0.941), asked to confirm 16 (acc 0.438), rejected 3.
Top confusions: {'add_expense -> set_limit': 1, 'add_income -> set_limit': 1, 'add_income -> add_expense': 1, 'set_limit -> add_expense': 1, 'advice -> faq': 1, 'advice -> help': 1, 'find_food -> check_balance': 1, 'aid_help -> afford_check': 1}

**svm – confidence gate (hand-written set):** executed 73 (acc 0.904), asked to confirm 13 (acc 0.538), rejected 1.
Top confusions: {'add_income -> set_limit': 1, 'add_income -> add_expense': 1, 'set_limit -> add_expense': 1, 'check_balance -> afford_check': 1, 'advice -> aid_help': 1, 'advice -> help': 1, 'find_food -> check_balance': 1, 'aid_help -> afford_check': 1}

**nb – confidence gate (hand-written set):** executed 62 (acc 0.887), asked to confirm 12 (acc 0.5), rejected 13.
Top confusions: {'afford_check -> add_expense': 2, 'add_expense -> reminder': 1, 'add_expense -> split_bill': 1, 'add_income -> forecast': 1, 'add_income -> add_expense': 1, 'set_limit -> add_expense': 1, 'check_balance -> afford_check': 1, 'summary -> find_food': 1}

**setfit – confidence gate (hand-written set):** executed 70 (acc 0.914), asked to confirm 12 (acc 0.833), rejected 5.
Top confusions: {'afford_check -> add_expense': 2, 'add_expense -> add_income': 1, 'add_income -> add_expense': 1, 'set_limit -> add_expense': 1, 'advice -> faq': 1, 'faq -> advice': 1, 'out_of_scope -> history': 1, 'out_of_scope -> help': 1}

## 2. Entity extraction
Method: regex + bilingual lexicon (rules).

**Blind set (honest estimate)** – 30 sentences · p50 0.35 ms. Written after tuning and never used for tuning. This is the honest estimate; failures are known gaps.

| Entity | Precision | Recall | F1 |
|---|---|---|---|
| amount | 0.967 | 0.967 | 0.967 |
| category | 1.0 | 0.9 | 0.947 |
| merchant | 1.0 | 1.0 | 1.0 |
| micro | 0.986 | 0.944 | 0.965 |

Errors:
- `rm120 for the new textbook` – category: predicted None, gold study
- `went to the dentist rm85` – category: predicted None, gold health
- `printed notes at the library rm2` – category: predicted None, gold study
- `belanja rm1,5k untuk laptop` – amount: predicted 1.0, gold 1500.0

**Development set (used to fix the lexicon – optimistic)** – 40 sentences · p50 0.29 ms. The lexicon was fixed using the failures on THIS set, so the score is a development score (optimistic).

| Entity | Precision | Recall | F1 |
|---|---|---|---|
| amount | 1.0 | 1.0 | 1.0 |
| category | 1.0 | 1.0 | 1.0 |
| merchant | 1.0 | 1.0 | 1.0 |
| micro | 1.0 | 1.0 | 1.0 |

GLiNER: not run (package 'gliner' not installed or weights unavailable)

## 3. Calculation accuracy (backend arithmetic)
300 simulated scenarios → burn rate 300/300, affordability 300/300, equal splits exact 300/300 (overall 1.0). Checked against an independent recomputation from raw rows (simulated ledgers). Verifies the arithmetic, not forecasting skill.

## 4. FAQ retrieval
30 hand-written queries: top-1 0.9, top-3 0.967 (TF-IDF (1-2 grams) cosine similarity).

## 5. Anomaly detection (synthetic)
synthetic ledgers with ~2% planted outliers (x5-9 amount).

| Method | Precision | Recall | F1 |
|---|---|---|---|
| Isolation Forest (production) | 0.445 | 0.825 | 0.578 |
| Robust z-score (baseline) | 0.64 | 1.0 | 0.78 |

Isolation Forest output is capped at the 8 most unusual items per user (what the UI shows), which limits recall. On this simulation the simple per-category robust z-score is BETTER, because the planted outliers are exactly what it models; Isolation Forest is kept for >=30 transactions because it can combine amount, category and weekday, but this result does not prove it is better on real data.

## 6. Spending forecast backtest (synthetic)
36 backtests · MAE of EWMA-blend daily rate **RM2.82** vs naive 14-day mean **RM2.76**. Next-14-day daily spend vs. forecast made 14/21/28 days earlier. Simulated spending is noisy and stationary, so differences are small.

## 7. End-to-end chatbot latency
87 messages through the full pipeline (NLU + DB + reply): p50 4.33 ms, p95 6.78 ms.
