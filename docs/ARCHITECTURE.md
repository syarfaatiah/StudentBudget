# StudentBudget – architecture

## 1. System overview

```mermaid
flowchart LR
  subgraph Client["Browser (Bootstrap 5 + Chart.js, vendored)"]
    UI[12 pages] --- JS[page JS + CSRF fetch helper]
    MIC[Web Speech API<br/>voice-to-text]
  end
  subgraph Flask["Flask app (app/)"]
    PAGES[routes/pages.py] --- API[routes/api.py<br/>student REST]
    ADM[routes/admin.py<br/>welfare REST]
    SEC[security.py<br/>session, RBAC, CSRF, throttle]
    subgraph SVC["services/ (business logic - all arithmetic lives here)"]
      LEDGER[ledger] --- PERIODS[periods<br/>burn rate]
      BUD[budgets + alerts] --- ANA[analytics<br/>forecast, IF, coaching]
      CHAT[chat<br/>hybrid gate] --- GRP[groups]
      REC[receipts] --- WEL[welfare<br/>k-anonymity]
      NOTI[notifications] --- JOBS[jobs scheduler]
    end
    NLU[nlu/: intent lr/svm/nb/setfit,<br/>entities, rules]
  end
  DB[(SQLite<br/>FKs, WAL, audit_logs)]
  TG[Telegram Bot API]
  GM[Google Places API]
  OCR[Tesseract OCR]
  RAG[rag: retrieve top-4<br/>TF-IDF / MiniLM / ChromaDB<br/>+ citation & number check]
  LLM[Optional LLM: Gemini or Claude<br/>phrasing + RAG generation]
  UI --> API
  UI --> ADM
  API --> SVC --> DB
  CHAT --> NLU
  NOTI --> TG
  TG -- webhook / polling --> PAGES
  CHAT --> GM
  REC --> OCR
  CHAT --> RAG
  RAG -.optional.-> LLM
  CHAT -.optional.-> LLM
  JOBS --> NOTI
```

## 2. The hybrid confidence-gated intent-rule framework

```mermaid
flowchart TD
  A[User text / voice transcript] --> B[Normalise + EN/BM detect]
  B --> C[Exact-command rules<br/>undo, help, yes/no]
  C -->|match| H
  B --> D[Intent model<br/>LR / SVM / NB / SetFit<br/>probability]
  D --> E[Rule hints<br/>amount + verb patterns]
  E --> F{confidence}
  F -->|>= 0.55| H[Execute path]
  F -->|0.30 - 0.55| G[Ask: did you mean ...? quick buttons]
  F -->|< 0.30| R[Reject + examples]
  H --> M{changes money?}
  M -->|yes| P[Pending action card:<br/>amount, category, date editable]
  M -->|no| X[Run handler - backend math]
  P -->|confirm| X
  P -->|cancel| Z[Nothing saved]
  X --> L[chatbot_interactions + audit_logs]
```

* Entities (amount, category, merchant, date) come from rules + bilingual lexicon; spoken numbers ("lima belas ringgit") are converted.
* Missing slots (e.g. no amount) trigger a follow-up question, kept in `pending_actions` (30-minute TTL).
* All calculations (balance, safe daily limit, affordability, splits, forecast) are plain code in `services/`. An LLM, if configured, may only rephrase advice and its output is rejected if numbers differ.
* Knowledge questions use RAG (`services/rag.py`): retrieve the top 4 passages (sparse TF-IDF, or hybrid with multilingual MiniLM embeddings), the LLM answers from those passages only with [n] citations, and code rejects answers with missing/invalid citations or numbers not in the passages. Without a key, RAG is skipped and the FAQ answer is used.
* Voice input is marked `voice=true` and **always** asks for confirmation, even when the student enabled auto-confirm.

## 3. Database (SQLite, normalised)

```mermaid
erDiagram
  users ||--|| user_profiles : has
  users ||--o{ income : earns
  users ||--o{ transactions : spends
  users ||--o{ budgets : sets
  budgets ||--o{ budget_categories : limits
  users ||--o{ notifications : receives
  users ||--o{ receipt_records : scans
  users ||--o{ category_corrections : teaches
  users ||--o{ reminders : has
  users ||--o{ goals : plans
  users ||--o{ pending_actions : confirms
  users ||--o{ chatbot_interactions : logs
  users ||--o{ audit_logs : acts
  users ||--o{ group_members : joins
  shared_groups ||--o{ group_members : has
  shared_groups ||--o{ shared_expenses : contains
  shared_expenses ||--o{ expense_splits : splits
  shared_expenses ||--o{ transactions : "one share row per member"
  shared_groups ||--o{ settlements : settles
  users ||--o{ exam_periods : "admin defines"
```

Key constraints: `CHECK(amount > 0)`, foreign keys with `ON DELETE CASCADE`, unique `(user_id, dedupe_key)` on notifications (an alert fires once), and the partial unique index `uq_tx_shared(user_id, shared_expense_id)` which makes a duplicate personal row for the same group expense impossible.

## 4. Security model

| Concern | Control |
|---|---|
| Passwords | PBKDF2-SHA256, 600 000 iterations, salted (`werkzeug`); min 8 chars with letters + numbers |
| Sessions | HttpOnly, SameSite=Lax cookie; `Secure` flag via `SESSION_COOKIE_SECURE` |
| CSRF | `X-CSRF-Token` header required on every mutating `/api` call |
| Brute force | 5 failures / 10 min per username+IP → HTTP 429 |
| RBAC | `student_required` / `role_required('admin')`; admins cannot call student endpoints and students cannot call admin endpoints |
| Data isolation | every query is scoped to the session user id in SQL; foreign ids return 404 |
| Input validation | server-side (amount range, category whitelist, date not in future, split totals, upload type/size + real image check) |
| Privacy | welfare analytics only for `welfare_opt_in` students, only cohorts ≥ `K_ANON_MIN` (5), complementary suppression, no ids/transactions/text in admin responses |
| Audit | `audit_logs` for create/update/delete of transactions, income, budgets, groups, settlements, receipts, profile changes, admin views |
| CSP | `script-src 'self'` (no inline scripts), `X-Frame-Options: DENY`, `nosniff` |
| CSV export | cells starting with `= + - @` are prefixed to block formula injection |

## 5. Notifications (event-driven)

| Event | Trigger | Dedupe key |
|---|---|---|
| Budget 80 % / 100 % | right after any expense (chat, form, receipt, group) | `b80/b100:{budget}:{category|total}` |
| Low balance | after any expense, plus scheduler sweep | `low:{date}` |
| Daily summary | scheduler, at the student's chosen hour | `daily:{date}` |
| Saving reminder | scheduler, weekly, only when real repeated habits exist | `save:{monday}` |
| Group expense / invite / settlement | group actions | per object |
| Reminder due | scheduler | `rem:{id}:{date}` |

Every notification is stored (visible in the app) and then delivered to Telegram if the student linked a chat; `telegram_status` is `pending → sent | failed (retried) | skipped (no token / not linked / opted out)`.

## 6. REST API

All `/api/*` calls return JSON, need a session cookie and (when mutating) the CSRF header.

| Method | Path | Handler |
|---|---|---|
| GET | `/` | pages.index |
| GET | `/admin` | pages.admin_page |
| GET | `/analytics` | pages.analytics |
| GET | `/api/admin/chatbot-metrics` | admin_api.chatbot_metrics |
| GET | `/api/admin/evaluation` | admin_api.evaluation |
| POST | `/api/admin/exam-periods` | admin_api.add_exam |
| DELETE | `/api/admin/exam-periods/<int:pid>` | admin_api.del_exam |
| GET | `/api/admin/welfare` | admin_api.overview |
| GET | `/api/afford` | api.afford |
| GET | `/api/analytics` | api.analytics_view |
| POST | `/api/auth/login` | api.login |
| POST | `/api/auth/logout` | api.logout |
| POST | `/api/auth/register` | api.register |
| GET | `/api/budget` | api.get_budget |
| PUT | `/api/budget` | api.put_budget |
| GET | `/api/burn-rate` | api.burn |
| POST | `/api/chat` | api.chat |
| POST | `/api/chat/confirm` | api.chat_confirm |
| GET | `/api/chat/history` | api.chat_history |
| GET | `/api/dashboard` | api.dashboard |
| GET | `/api/export.csv` | api.export_csv |
| POST | `/api/goals` | api.add_goal |
| DELETE | `/api/goals/<int:gid>` | api.del_goal |
| GET | `/api/groups` | api.groups_list |
| POST | `/api/groups` | api.groups_create |
| GET | `/api/groups/<int:gid>` | api.groups_detail |
| POST | `/api/groups/<int:gid>/expenses` | api.groups_add_expense |
| DELETE | `/api/groups/<int:gid>/expenses/<int:eid>` | api.groups_del_expense |
| POST | `/api/groups/<int:gid>/invite` | api.groups_invite |
| POST | `/api/groups/<int:gid>/respond` | api.groups_respond |
| POST | `/api/groups/<int:gid>/settlements` | api.groups_settle |
| GET | `/api/income` | api.list_income |
| POST | `/api/income` | api.add_inc |
| DELETE | `/api/income/<int:iid>` | api.del_inc |
| GET | `/api/me` | api.whoami |
| GET | `/api/notifications` | api.notif_list |
| POST | `/api/notifications/read` | api.notif_read |
| GET | `/api/places/nearby` | api.places_nearby |
| GET | `/api/profile` | api.get_profile |
| PUT | `/api/profile` | api.put_profile |
| POST | `/api/profile/telegram-code` | api.new_telegram_code |
| POST | `/api/profile/telegram-test` | api.telegram_test |
| POST | `/api/receipts` | api.receipt_upload |
| GET | `/api/receipts` | api.receipt_list |
| DELETE | `/api/receipts/<int:rid>` | api.receipt_discard |
| POST | `/api/receipts/<int:rid>/confirm` | api.receipt_confirm |
| POST | `/api/receipts/text` | api.receipt_text |
| GET | `/api/reminders` | api.reminders_list |
| POST | `/api/reminders` | api.reminders_add |
| GET | `/api/reminders.ics` | api.reminders_ics |
| DELETE | `/api/reminders/<int:rid>` | api.reminders_del |
| POST | `/api/settlements/<int:sid>/paid` | api.settle_paid |
| GET | `/api/transactions` | api.list_tx |
| POST | `/api/transactions` | api.add_tx |
| PUT | `/api/transactions/<int:tid>` | api.edit_tx |
| DELETE | `/api/transactions/<int:tid>` | api.del_tx |
| POST | `/api/what-if` | api.what_if |
| GET | `/budgets` | pages.budgets |
| GET | `/calculator` | pages.calculator |
| GET | `/chat` | pages.chat |
| GET | `/dashboard` | pages.dashboard |
| GET | `/groups` | pages.groups |
| GET | `/healthz` | pages.health |
| GET | `/login` | pages.login_page |
| GET | `/notifications` | pages.notifications |
| GET | `/profile` | pages.profile |
| GET | `/receipts` | pages.receipts |
| GET | `/register` | pages.register_page |
| POST | `/telegram/webhook` | pages.telegram_webhook |
| GET | `/transactions` | pages.transactions |