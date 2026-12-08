# StudentBudget – ML layer evaluation

Generated 2026-12-07 19:51

> No real-user data exists yet. *hand-written* = developer-written held-out text; *synthetic* = simulated students; *kaggle* = fictional dataset. Numbers show the methods work on those data, not field accuracy.

## 1. Learned expense categoriser (char n-gram TF-IDF + Logistic Regression)
Hand-written gold (63): rules 0.873 acc (coverage 0.937), ML 1.0, rules→ML hybrid **0.937**.
Leave-phrases-out (n=40, unseen vocabulary): ML **0.75** vs rules 0.65 (rules only recognised 0.825 of them).

The gold set was written by the same developer who wrote the training phrases, so the first block is optimistic. The leave-phrases-out block removes 25% of the training phrases and tests on them, which is the fairer estimate of generalisation.

## 2. Forecast model comparison (synthetic)
120 series; MAE of next-7-day total (RM):

| Model | MAE (RM) |
|---|---|
| mean14 | 33.65 |
| ewma | 42.1 |
| holt_damped | 48.36 |
| weekday_profile | 28.52 |
| blend | 34.1 |
| selected_by_backtest | 32.38 |

Backtest selection counts: {'mean14': 20, 'ewma': 3, 'blend': 14, 'weekday_profile': 82, 'holt_damped': 1}. Note: automatic selection (MAE 32.38) did not beat always using the weekday profile on this simulation; selection on short histories is noisy, which is why the app falls back to a blend under 28 days. Chronos: not run (optional package not installed).

Synthetic data has a weekday/weekend pattern built in for some archetypes, so a weekday-aware model can win by construction. Real data may differ; the app therefore re-selects the model from each user's own backtest.

## 3 and 5. Run-out risk (synthetic)
synthetic cohort, grouped 5-fold CV (a student never appears in both train and test). Positive rate 0.314.

| Model | AUC | Acc@0.5 | F1@0.5 |
|---|---|---|---|
| gradient_boosting | 0.983 | 0.932 | 0.891 |
| logistic_regression | 0.983 | 0.931 | 0.891 |
| naive_cover_rule | 0.926 | 0.814 | 0.58 |

Production uses logistic regression: it ties gradient boosting here, and it is simpler and explainable.

Bootstrap simulation at day 14: AUC 0.964 (n=360).

Synthetic labels come from the same generator that created the features, so scores are optimistic. Treat as a sanity check that the pipeline learns a sensible signal, not as field accuracy.

## 4. Spending profiles (K-Means, Kaggle)
k=5, silhouette by k: {'3': 0.126, '4': 0.128, '5': 0.128}, sizes [170, 223, 171, 203, 233], profiles ['High-outflow', 'Study-focused', 'Commuter', 'Shopper', 'Food-heavy'].

Silhouette below ~0.25 means weak structure: the clusters are soft. The app says 'closest profile' for that reason.

## 7. Informal / rojak intent understanding
hand-written informal set (50 sentences, developer-written)

| Setup | Informal raw | Informal + normaliser | Formal + normaliser |
|---|---|---|---|
| lr|informal_augmentation=False | 0.82 | 0.9 | 0.839 |
| svm|informal_augmentation=False | 0.84 | 0.9 | 0.828 |
| lr|informal_augmentation=True | 0.88 | 0.9 | 0.839 |
| svm|informal_augmentation=True | 0.92 | 0.9 | 0.805 |

The slang normaliser gives most of the gain. Informal augmentation is OFF by default because it did not help once the normaliser is used and slightly hurt SVM on formal sentences. Add real classmate sentences to data/collected_utterances.csv and retrain to improve further.

## 6 and 8. Advice ranking and anomaly checks
Advice ranking is a UCB bandit over thumbs up/down (tests/test_ml.py shows it re-orders after feedback; it needs real votes to mean anything). Receipt checks are rule/robust-z based; see tests/test_ml.py.


## 9. Students like you (Random Forest on a real survey + cross-conformal interval)
Data: University Students Monthly Expenses survey, 99 usable students (2022, currency not stated). The target is a relative index (1.0 = average student), so no money is shown. Gender is not an input.

Repeated 5-fold CV x10, errors in index units (0.10 = 10 percentage points of the average student's spending):

| Model | MAE (index) | R2 | Error cut vs mean baseline |
|---|---|---|---|
| mean baseline | 0.241 | -0.084 | - |
| Ridge | 0.197 (sd 0.027) | 0.153 | 18.3% |
| RandomForest | 0.136 (sd 0.024) | 0.529 | 43.6% |
| ExtraTrees | 0.122 (sd 0.03) | 0.493 | 49.4% |

Random Forest is used (best R2); Extra Trees has a slightly lower MAE, but the gap is inside one standard deviation, so the data cannot separate them. The 80% cross-conformal interval covered 87% of held-out students (target 80%, so it is slightly conservative) and is about 0.572 index units wide. That width is large because there are only ~99 students. Limits: small sample, one survey, another country, missing answers filled with the most common value. Treat it as a rough guide.
