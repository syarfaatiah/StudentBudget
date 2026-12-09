# StudentBudget (CSC649)

AI-assisted budgeting for Malaysian university students: a bilingual (English / Bahasa Melayu / Manglish) chatbot that records spending **only after the student confirms**, a *Safe Daily Burn Rate* that tells you how much you can spend today, budget alerts, receipt scanning, shared-bill splitting, Telegram notifications, Google Maps cheap-food search, and an **anonymised** welfare dashboard for student-affairs staff.

Group A4CDCS2305B · UiTM · Lecturer: Sir Zaaba bin Ahmad

---

## Quick start on Windows (Python 3.10+)

```bat
cd StudentBudget
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python scripts\init_db.py
python run.py
```

Open <http://127.0.0.1:5000>, click **Create an account**, then open **Profile** and set your monthly allowance (and opening balance). Everything below is optional.

| Optional step | Command / action |
|---|---|
| Administrator for the welfare dashboard | `python scripts\create_admin.py campus_admin admin@uni.edu.my` (prompts for a password) then log in at `/login` |
| Sample students for a demo (clearly flagged `is_sample`) | set `DEMO_MODE=1` in `.env`, then `python scripts\seed_demo.py` (log in as `demo_aiman` / `Demo1234!`). Remove with `python scripts\seed_demo.py --purge` |
| Receipt OCR | install [Tesseract for Windows](https://github.com/UB-Mannheim/tesseract/wiki); if it is not on PATH set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env`. Without it, the Receipt page offers paste-text input |
| Telegram | create a bot with @BotFather, put the token in `TELEGRAM_BOT_TOKEN`. For local testing run `python scripts\telegram_poll.py` (no public URL needed). For a server: set `TELEGRAM_WEBHOOK_SECRET` and run `python scripts\set_telegram_webhook.py https://your-domain/telegram/webhook`. Students link with the code on their Profile page (`/start CODE`) |
| Google Maps | enable *Places API (New)* in Google Cloud, put the key in `GOOGLE_MAPS_API_KEY`. Without a key the app gives a Google Maps search link and says so – it never invents places |
| Scheduled alerts (daily summary, low balance, reminders) | `ENABLE_SCHEDULER=1` runs a background thread, or run `python scripts\run_scheduler.py` from Windows Task Scheduler |
| RAG answers with sources (LLM) | get a free Gemini key at [Google AI Studio](https://aistudio.google.com/apikey) and put it in `GEMINI_API_KEY` (or use `ANTHROPIC_API_KEY`). Without a key the chatbot uses its FAQ retrieval answers |
| RAG semantic search (hybrid) | `pip install -r requirements-optional.txt`, then in `.env` set `RAG_EMBED_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (downloads about 470 MB once). Optional `RAG_VECTOR_STORE=chroma` stores the vectors in ChromaDB under `instance\chroma` |
| SetFit intent model (preferred, optional) | `pip install -r requirements-optional.txt`, `set INTENT_BACKEND=setfit`, `python scripts\train_intent.py setfit` (downloads a model once, saved to `models\intent_setfit`) |
| Production-style server | `pip install waitress` then `waitress-serve --port=8000 --call run:app` and set `SESSION_COOKIE_SECURE=1` behind HTTPS |

macOS/Linux: same steps with `python3`, `source .venv/bin/activate`, `cp`, and `/` paths.

## Pages (12)

Register/Login · Dashboard · Chatbot (confirm cards, microphone) · Transactions (add/edit/delete/filter, place picker) · Budgets · Analytics · Saving Calculator (burn rate, can-I-afford, what-if, goals, nearby cheap food) · Shared Expenses · Receipt Scanner · Notifications · Profile & Settings (Telegram link, allowance, period start day, next-allowance date, preferences) · Admin welfare analytics.

## How the AI part works (short)

1. **Hybrid confidence-gated intent-rule framework** – a classifier (Logistic Regression / calibrated SVM / Naive Bayes, or SetFit) predicts the intent with a probability; deterministic rules rescue weak predictions and handle exact commands. ≥ 0.55 act, 0.30–0.55 ask "did you mean…?", < 0.30 ask to rephrase. A planning question such as "duit tinggal 360 sampai 25/12, macam mana nak budget makan harian?" is answered with the daily budget (RM360 ÷ days) and a food range, never saved as an expense. Anything that changes money creates a **pending confirmation card** (amount, category and date editable); nothing is saved until confirmed. Voice entries always ask. **Debts / IOUs** ("aku hutang Ali RM20", "Ali hutang aku RM10", "Ali dah bayar balik RM5", "hutang" to list, "padam hutang" to undo) are recorded by deterministic rules, recording a debt moves no cash, but settling one is a real payment: it asks for confirmation and writes an expense (you paid) or income (they paid you) to the ledger; incomplete messages like "debt rm10" ask who it is with and save nothing.
2. **Entities** – amount (digits, "RM1.5k", sen, spoken numbers in English and Malay), category, merchant, date.
3. **Calculations are code, not language-model guesses** – balance, safe daily limit, affordability, splits, forecast. An optional LLM may only rephrase advice, and its reply is discarded if any number differs.
4. **RAG for knowledge questions** – when an LLM key is set, knowledge questions ("how does a demand draft work?", "apa itu BNPL") go through retrieval-augmented generation first, and the stored FAQ answer is only the fallback (`app/services/rag.py`): the top 4 passages are retrieved from the knowledge base (curated student FAQ, aid guide, 776 Kaggle Banking FAQ rows, and any Markdown file in `data/knowledge/`) with TF-IDF, or hybrid TF-IDF + multilingual sentence embeddings (`paraphrase-multilingual-MiniLM-L12-v2`, optionally stored in ChromaDB). Gemini (or Claude) writes the answer from those passages only, citing them as [1], [2]. Code then checks the answer: no citation, a citation to a passage that was not retrieved, or any number not found in the passages and the answer is thrown away. The reply lists its sources. The user's ledger is never sent to the LLM. There is no free-form, unsourced LLM answering.
5. **Analytics** – spending forecast (EWMA blend with an uncertainty band), Isolation Forest anomaly detection (≥ 30 transactions; robust z-score below that), rule-based coaching, saving suggestions from repeated purchases. Estimates are labelled *estimate*, and nothing is shown until there is enough data (≥ 3 spending days for a forecast, ≥ 8 transactions for insights).
6. **Receipt OCR** – Tesseract + image preprocessing → total/date/merchant with a confidence score; the student corrects fields before saving, and the merchant→category correction is remembered.
7. **Welfare analytics** – opt-in only, cohort ≥ 5 students, complementary suppression, no names/transactions, exam-period comparisons.

Details, diagrams, ERD and the full API list: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). Screenshots: `docs/screenshots/`.

## Tests and evaluation

```bat
python -m pytest tests -q          :: 56 tests: auth, RBAC, isolation, CSRF, ledger CRUD/filters/audit, budgets, burn-rate maths, chat gate/confirm/voice,
                                   :: groups & settlements, receipts (real Tesseract), welfare k-anonymity, Telegram, notifications, jobs
python scripts\evaluate.py         :: writes reports\evaluation.md and .json
python scripts\evaluate_rag.py     :: RAG retrieval: TF-IDF vs all-MiniLM-L6-v2 vs multilingual MiniLM vs hybrid -> reports\rag_evaluation.md
```

Results of the last run (`reports/evaluation.md` has everything, including per-intent scores and confusions):

| Measure | Result |
|---|---|
| Intent accuracy, 87 **hand-written held-out** sentences (hybrid) | LR **83.9 %**, SVM **83.9 %**, Naive Bayes 74.7 % (macro-F1 0.85 / 0.85 / 0.75) |
| Same models on template-generated data (5-fold) | 90–96 % – optimistic, reported separately |
| Confidence gate (LR) | executed 68 sentences at 94.1 % correct; 16 sent for confirmation (43.8 % would have been right → confirmation is doing its job) |
| Entity extraction, **blind** set of 30 sentences | micro-F1 **0.965** (dev set 1.0 is optimistic: the lexicon was fixed on it) |
| FAQ retrieval (30 queries) | top-1 90 %, top-3 96.7 % |
| Calculation accuracy (300 simulated scenarios, burn rate / affordability / splits) | 100 % vs an independent recomputation |
| Anomaly detection on synthetic planted outliers | Isolation Forest F1 0.58 vs robust z-score **0.78** – the simple baseline wins on this simulation |
| Forecast backtest (synthetic) | MAE RM2.82 vs naive RM2.76 – no improvement over a plain average on this data |
| End-to-end chatbot latency | p50 ≈ 1.5 ms, p95 ≈ 2.3 ms (local, LR) |

## Honest limitations

* **SetFit was run and evaluated** (few-shot: 8 examples per intent, multilingual MiniLM). On the 87-sentence hand-written set it scored best (hybrid accuracy 0.897, macro-F1 0.909 vs LR 0.839 / 0.849), but the set is small so treat the gap as indicative, not proven. The default backend stays LR (about 3 ms); SetFit is slower (about 37 ms). Train and save it once with `python scripts\train_intent.py setfit`, then set `INTENT_BACKEND=setfit` in `.env`. **GLiNER was not run.** Results: `reports/evaluation.md`.
* There is **no real-user data yet**. "Hand-written" sentences were written by the team; real accuracy will differ and should be re-measured after a pilot. Anomaly and forecast results are on simulated ledgers.
* Intent accuracy of ~84 % is why money-changing actions always ask for confirmation.
* Entity extraction is rule-based and has known gaps (e.g. "textbook", "dentist", "rm1,5k"); see the blind-set errors in the report.
* Voice input uses the browser's Web Speech API (Chrome/Edge, needs internet and microphone permission). Typing always works.
* Telegram, Google Places, LLM phrasing and RAG answers need your own keys. RAG was tested with a stubbed LLM (citation and number checks), not against the live Gemini API. Telegram delivery and Places calls could not be exercised against the live services here; Telegram handling is tested with a stub sender and Places with the key-missing fallback.
* The welfare dashboard shows **forecast-based risk bands**, not diagnoses; it is a support signal for staff, not an assessment of any student.
* SQLite and the in-process login throttle suit a single server (a campus pilot), not a large multi-server deployment.

## Folder map

```
app/            Flask package (routes/, services/, nlu/, integrations/, templates/, static/)
scripts/        init_db, seed_demo, create_admin, evaluate, train_intent, telegram_poll, run_scheduler, set_telegram_webhook, screenshots
tests/          pytest suite + hand-written test sets (utterances, entity gold/blind, FAQ gold)
data/           faq_extra.json (optional extra FAQ rows, e.g. from a Kaggle banking-FAQ dataset)
docs/           ARCHITECTURE.md, screenshots/
reports/        evaluation.md / evaluation.json
```


## Dashboard insights (new)
`GET /api/insights?tf=daily|weekly|monthly&phase=early|mid|finals&cuts=food:20,transport:10` powers the dashboard block above the charts:
Daily/Weekly/Monthly switcher, target vs actual, behavioural category tags (Steady Flow, Micro-Leak Alert, Weekend Surge, High Velocity, Healthy Buffer),
micro-leakage detector (purchases under RM10), clickable category drawer with recent chat/transaction examples and "Simulate Cut (-20%)",
explainable Spending Score (Budget Adherence 40% / Impulse Control 30% / Essentials vs Wants 30%), budget runway with semester phase advice,
and a What-if + Smart Split simulator. All numbers are rule-based from the student's own ledger (`app/services/insights.py`), tested in `tests/test_insights.py`.

## ML layer (`app/ml/`)

| # | Feature | Model | Where it shows |
|---|---|---|---|
| 1 | Auto-category | char n-gram TF-IDF + Logistic Regression, personalised from the user's own confirmed expenses (order: your corrected merchant → keyword rules → ML if ≥ 0.70) | chat expense logging, `GET /api/ml/category?text=` |
| 2 | Spending forecast | mean-14, EWMA, damped Holt, weekday profile, blend; best model picked by rolling-origin backtest on the user's own history (Chronos optional, not required) | Dashboard "AI insights", `GET /api/ml/forecast` |
| 3 | When will money run out | user-specific Monte-Carlo bootstrap of the last 28 days (P(run out), p10/p50/p90 end balance) | Dashboard, `GET /api/ml/risk` |
| 4 | Spending profile | K-Means on category shares + spend/income ratio (Kaggle student_spending.csv, k by silhouette) | Dashboard, `GET /api/ml/profile` |
| 5 | Early-warning risk | Logistic Regression trained on a **simulated** cohort | Dashboard, `GET /api/ml/risk` |
| 6 | Advice ranking | UCB bandit on 👍/👎 per advice type | Advice card, chat, weekly notification, `POST /api/ml/advice_feedback` |
| 7 | Informal / rojak | slang normaliser (`app/nlu/slang.py`), optional augmentation, classmate sentences in `data/collected_utterances.csv` | chatbot NLU |
| 8 | Receipt/expense anomalies | duplicate, unusual amount (robust z), OCR total mismatch, odd date + existing Isolation Forest | receipt scan result `warnings`, `GET /api/ml/anomalies` |
| 9 | Students like you | Random Forest on a real 2022 survey (99 students) predicting a **relative** spending index (1.0 = average student), with a cross-conformal 80% interval; Ridge and Extra Trees compared; gender not used | Dashboard > AI tab, `POST /api/ml/peer_index` |

Feature 9 shows a percentage, never money, because the survey's currency is not stated and does not match Malaysia (`data/external/university_students_monthly_expenses.csv`; source and licence still to be confirmed before citing). `python scripts/evaluate_ml.py peer` refreshes only its section.

`python scripts/evaluate_ml.py` writes `reports/ml_evaluation.md`. **Honest limits:** no real-user data exists yet. Features 4, 5 and the forecast benchmark use simulated or fictional data, so the numbers show the methods work, not field accuracy. K-Means silhouette is low (~0.13), so profiles are shown as "closest profile". To improve the intent model, add real sentences to `data/collected_utterances.csv` (columns `text,intent`) and run `python scripts/train_intent.py`.


## Real Manglish data check
See `reports/manglish_eval.md` (dataset: Malaysian Manglish NLP Dataset, MIT). 80 real non-money Manglish sentences are used as out_of_scope examples (`data/manglish_oos.csv`); re-run with `python scripts/eval_manglish.py manglish_final_train.jsonl`.
