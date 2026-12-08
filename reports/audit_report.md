# StudentBudget: Final System Audit Report

Date: 2026-12-08 · Method: read the code, wrote tests with hand-calculated answers, ran the real app in a browser (Playwright, 3 screen sizes), fixed, re-ran.
Result: **303 automated tests pass** (183 before the audit; 120 new audit tests in `tests/test_audit.py` and `tests/test_audit_chat.py`).

## 1. Bugs and gaps found (each one reproduced by a failing test first)

| # | Problem | Where | Root cause | Fix | Re-test |
|---|---|---|---|---|---|
| B1 | `NaN` or `Infinity` in profile amounts crashed with a server error (HTTP 500); `low_balance_threshold = inf` was stored | `routes/api.py` `put_profile` | `float("nan")` passes every `<`/`>` range check | `math.isfinite` check + upper bound | V04 pass |
| B2 | **A request that failed half-way kept the writes made before the failure** (e.g. a shared expense saved for the first friend, failed for the second, partial data committed) | `routes/api.py` `@api` wrapper | The wrapper turned the error into a 400 reply, so Flask saw "no exception" and committed | `_rollback()` in every handled-error branch | D05 fails without the fix, passes with it |
| B3 | `true` was accepted as an amount (RM1.00) | `ledger.validate_amount` | `float(True) == 1.0` | Reject booleans, lists, objects | V01/V02 pass |
| B4 | RM2.675 saved as RM2.67 (binary float rounding) | `ledger.validate_amount` | `round(float)` | `Decimal`, half-up rounding (2.68) | C09 pass |
| B5 | Income could not be edited (no endpoint, no button) | `routes/api.py`, `ledger.py`, `transactions.js` | Missing feature | `PUT /api/income/<id>` + ✏️ button, audited, owner-only | C15, A01 pass |
| B6 | Savings goals had no progress (current/target/remaining/%) | `db.py`, `routes/api.py`, `calculator.js` | Missing feature | `goals.saved` column, `GET/PUT /api/goals`, `POST /api/goals/<id>/contribute`, progress bar. Contributions do **not** touch the ledger | G01-G03 pass |
| B7 | Budget showed % only, not "remaining" | `budgets.status`, `budgets.js` | Missing field | `remaining` for each category and overall ("RM12.00 left / RM5.00 over") | C07 pass |
| B8 | No guard against double-click duplicates | `routes/api.py` `add_tx`, `ledger.find_recent_duplicate`, `transactions.js` | Missing check | Same amount+category+date+description within 60 s → 409; the form asks "Save it again?" and resends with `force` | V06 pass; browser checked |
| B9 | Searching `%` or `_` matched everything | `ledger.list_transactions` | Unescaped LIKE | `ESCAPE` | S02 pass |
| B10 | Two pending settlements could together exceed the debt | `groups.create_settlement` | Only paid settlements were subtracted | Pending ones are subtracted too | A06 pass |
| B11 | Public default `SECRET_KEY` ("dev-only-change-me") in the source | `config.py` | Fixed default | Random key generated once and kept in `instance/.secret_key` unless `SECRET_KEY` is set | S08 pass |
| B12 | Chatbot did not understand typos ("wats my balanse", "blance", "hw much can i spnd tdy") | `nlu/slang.py`, `chat.py` | Only an exact slang list | More short forms + fuzzy repair against ~30 money words (length ≥ 5, strict cut-off); keyword rules also see the repaired text | T01-T04 pass |
| B13 | "if I skip grab 2 times a week how much do I save" gave generic savings advice | `nlu/keyword_rules.py` | "if" made it hypothetical | `what_if` rule | L28 pass |

Earlier in this project (already delivered): weird Manglish routing defects (split "geng", aid request, savings projection with goal name, negative and huge amounts, "+"-separated items, "topup grab" category).

## 2. Features tested and working
Registration and login (password rules, duplicate user, throttle) · session and CSRF · profile · dashboard totals, weekly and category figures · income add/edit/delete · expense add/edit/delete/filter/search/export · budgets (total + per category, 80% and 100% warnings, correct month) · savings goals and progress · burn rate / safe daily limit / afford check / what-if · shared expenses (equal and custom split to the sen, balances, settlements, no double counting) · debts · reminders · notifications · receipts (upload checks) · chatbot with confirm-before-save · audit log · admin role separation · every page at desktop 1440, tablet 820, mobile 390 px with **no horizontal overflow and no console errors** (the only logged item is the expected 409 from the duplicate test).

## 3. Test table
| ID | Feature tested | Test input | Expected result | Actual result | Status |
|---|---|---|---|---|---|
| C01 | Totals / decimals | 3 expenses 0.10, 0.20, 0.30 | Total RM0.60 (no float noise) | As expected | Pass |
| C02 | Net balance | Opening 500 + income 300 − expense 120.55 | RM679.45; safe daily 45.30 | As expected | Pass |
| C03 | Edit/delete reflected | Edit 10→15.50, delete 20 | Spent 35.50 then 15.50; balance follows | As expected | Pass |
| C04 | Income not double counted | Add income 250, then delete | Income 250 once; 0 after delete | As expected | Pass |
| C05 | Safe daily burn rate | Balance 420.50, 15 days | RM28.03/day | As expected | Pass |
| C06 | Zero/negative balance | No data; opening 10 − 50 | Safe daily 0, no crash, status out_of_budget | As expected | Pass |
| C07 | Remaining budget + warnings | Budget 500, food 100, spend 85 then +20 | Remaining 15 → −5; warning → over; total remaining 415 | As expected | Pass |
| C08 | Budget month/year | Expense in previous month | Not counted in current period | As expected | Pass |
| C09 | Rounding | 10.005, 2.675, '12.50' | 10.01, 2.68, 12.50 (half-up) | As expected | Pass |
| C10 | Daily average | 30, 30, 60 over 3 days | RM40.00/day | As expected | Pass |
| C11 | Category breakdown | food 10.10+4.85, transport 5.05 | food 14.95, transport 5.05, total 20.00 | As expected | Pass |
| C12 | Empty month | New user / month with none | Zeros and empty lists, no error | As expected | Pass |
| C13 | Filters | category + date + min/max | Count and total match database | As expected | Pass |
| C14 | CSV export | 1 expense + 1 income | Rows match ledger | As expected | Pass |
| C15 | Edit income | PUT amount 150.25, source ptptn | Updated; dashboard follows; invalid → 400; foreign → 404 | As expected | Pass |
| G01 | Savings progress | Goal 1200/12 mo, saved 300 | 25%, remaining 900, RM100/mo | As expected | Pass |
| G02 | Savings validation | −5, 0, 600 (> target) | 400, 400, capped 100% / remaining 0 | As expected | Pass |
| G03 | Savings ≠ ledger | Contribute 40 to goal | Balance and spending unchanged | As expected | Pass |
| V01 | Expense amount validation | −5, 0, 'abc', '', null, NaN, ∞, 1e12, true, [1], {} | All 400, nothing saved | As expected | Pass |
| V02 | Income amount validation | Same 11 bad values | All 400 | As expected | Pass |
| V03 | Date and category validation | Future, 2010, 31/12/2026, 2026-02-30, bad/empty category, empty body | All 400 | As expected | Pass |
| V04 | Profile validation | NaN, ∞, text, day 31, negative allowance | 400 (was HTTP 500 for NaN) | As expected | Pass |
| V05 | Budget validation | −10, 'abc', unknown category, NaN | 400 | As expected | Pass |
| V06 | Duplicate submit | Same expense twice within 60 s | 2nd → 409; force=true allowed | As expected | Pass |
| V07 | List query params | limit=abc, offset=−5, SQL text | 200/400, never 500 | As expected | Pass |
| V08 | Password / registration | Short, digits-only, bad e-mail, bad username, duplicate | Rejected; valid accepted | As expected | Pass |
| A01 | Cross-user access | User B edits/deletes A's expense, income, goal | 404; A's data unchanged; B sees nothing | As expected | Pass |
| A02 | Authentication | 15 endpoints without login | All 401 | As expected | Pass |
| A03 | Role check | Student calls admin endpoints | 403 | As expected | Pass |
| A04 | CSRF | POST/DELETE without token | 403 | As expected | Pass |
| A05 | Group privacy | Non-member reads/adds/invites | 403 | As expected | Pass |
| A06 | Settlement limit | Pending 40 + 20 on RM50 debt | 2nd rejected; RM10 accepted | As expected | Pass |
| S01 | SQL injection | ' OR '1'='1 in q, category, login | No leak, no crash | As expected | Pass |
| S02 | LIKE wildcards | Search '%' and '_' | Matched literally | As expected | Pass |
| S03 | CSV formula injection | Description =HYPERLINK(...) | Prefixed with apostrophe | As expected | Pass |
| S04 | Secrets exposure | /api/me, /api/profile | No password/hash/chat id | As expected | Pass |
| S05 | Headers | /api/me | no-store, X-Frame-Options, CSP | As expected | Pass |
| S06 | Login throttle | 7 wrong passwords | 401 ×5 then 429 | As expected | Pass |
| S07 | Stored HTML | <img onerror> in description | JSON only; UI escapes | As expected | Pass |
| S08 | Session secret | Config | Random key, not the public default | As expected | Pass |
| D01 | Constraints / FK | Negative amount, zero, orphan user_id | IntegrityError for each; FK on; integrity ok | As expected | Pass |
| D02 | Cascade | Delete user | Their transactions and income removed | As expected | Pass |
| D03 | Audit trail | Create, update, delete | 3 log rows in order | As expected | Pass |
| D04 | Rollback (validation) | Bad custom split | No rows written | As expected | Pass |
| D05 | Rollback (mid-way error) | 2nd participant row fails | Everything rolled back | As expected | Pass |
| X01 | Chat → ledger | 'belanja rm12.50 nasi ayam' + confirm | Not saved before confirm; saved 12.50; balance 187.50 | As expected | Pass |
| X02 | Chat isolation | User B asks balance | Only B's number | As expected | Pass |
| X03 | Chat invalid amounts | rm-50, rm0, rm99999999 | All rejected | As expected | Pass |
| L01-O08 | Chatbot intents (EN/BM/mixed/slang/typo/short/out-of-domain) | 40 varied sentences incl. unseen typos | Correct intent/answer; ledger never changes | 40/40 as expected | Pass |
| E01-E08 | Entity extraction | 8 expense sentences (RM12.50, 'rm 3 50', '7 ringgit'…) | Correct amount and category | 8/8 as expected | Pass |
| X04-X06 | Context, multi-item, new-user | follow-up price, 2 items in one message, user with no data | No false expense; 2 entries; no invented figures | As expected | Pass |

## 4. Calculation rules checked
Total income, total expenses, net balance (= opening + income − expenses), remaining budget, savings progress % and remaining, daily average (= spent ÷ days), safe daily limit (= balance ÷ days to next allowance), equal split (sen-exact: RM10 ÷ 3 = 3.34 + 3.33 + 3.33). Zero and negative balance never divide by zero or go negative. RM is used consistently. Group settlements and goal savings are **not** counted as expenses or income.

## 5. Database changes
- `goals.saved REAL NOT NULL DEFAULT 0 CHECK(saved >= 0)`: added by an automatic in-place migration (`db._migrate`); existing goals start at 0 and no existing data is changed.
- No other table or column changed. Foreign keys are ON; CHECK constraints reject negative or zero amounts; deleting a user cascades to their records (tested).

## 6. Security and reliability improvements
Random session key (B11) · rollback on handled errors (B2) · NaN/Infinity/boolean rejection (B1, B3) · LIKE escaping (B9) · double-submit guard (B8). Already good and re-verified: CSRF, HttpOnly + SameSite cookies, CSP, `no-store` on API responses, SQL parameters everywhere, output escaping in the UI, CSV formula neutralising, image validation on uploads, per-user ownership in every SQL query, role checks.

## 7. Unresolved issues and limits (honest)
1. **Not verified live:** Telegram bot, receipt OCR (Tesseract not installed here), the LLM rephrase and Wikipedia fallback (no keys or network). Code paths exist and fail safely; the screens say when they are unavailable.
2. **No real student data.** The chatbot was tested with sentences we wrote (including unseen variations), not with real users.
3. Money is stored as REAL (2-decimal rounded) in personal tables; group splits use integer sen. Fine at student scale, but integer cents would be the stricter design.
4. Login throttling is in memory per process (resets on restart; per-worker if you run several).
5. SQLite = one writer at a time. OK for a class project or a few hundred users, not for large scale.
6. No password reset or e-mail verification. Account deletion is not in the UI.
7. Browser checks are a manual Playwright script (not in the repo test suite).
8. The intent classifier is still a common logistic regression plus rules; the typo repair is a small fuzzy step, not a spell-checker.

## 8. Deployment verdict
**Ready for a class demo and a small pilot, with these required steps:** run behind HTTPS with `SESSION_COOKIE_SECURE=1`; set your own `SECRET_KEY`; use a production server (waitress or gunicorn) instead of `python run.py`; back up `instance/studentbudget.db`; keep `.env` private and revoke the tokens that were shared earlier. **Not yet ready** for a public launch with strangers' real financial data until items 4-6 above are addressed.
