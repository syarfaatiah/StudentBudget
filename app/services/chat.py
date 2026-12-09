"""Chatbot service: the Hybrid Confidence-Gated Intent-Rule Framework.

 message
   -> (1) resolve an open pending action (slot question / yes-no / transaction confirmation)
   -> (2) NLU: intent + confidence (model, rescued by rule hints)            [app.nlu.intent]
   -> (3) confidence gate:  >= CONF_EXECUTE act | >= CONF_CONFIRM ask "did you mean ...?" | else ask to rephrase
   -> (4) slot extraction + validation (amount / category / date / merchant); ask for what is missing
   -> (5) money-changing intents create a TRANSACTION SUMMARY that the user must confirm or cancel
   -> (6) deterministic services (ledger / budgets / periods / analytics) do ALL arithmetic and DB writes
   -> (7) every interaction is stored in chatbot_interactions and every ledger change in audit_logs

The language model never computes money: it only classifies the message; replies are rendered from database values.
"""
import json
import re
import time
from datetime import date, datetime, timedelta

from app import config
from app import db as dbm
from app.integrations import llm, maps, wiki
from app.nlu import advice_text
from app.nlu import debt as debt_nlu
from app.nlu import entities, keyword_rules, slang
from app.nlu.intent import get_model
from app.services import alerts, analytics, budgets, companion, insights, knowledge, ledger, periods, rag
from app.services import debts as debts_svc

BM_MARKERS = set(
    "aku saya nak tak tadi semalam berapa baki belanja bayar beli duit boleh dah lagi kat untuk esok bulan minggu "
    "kawan tolong ingatkan simpan bajet had hari cukup tinggal habis macam mana apa kenapa bagi dapat terima masuk "
    "kurangkan jimat boros ramal kalau kita seorang orang sebulan elaun seterusnya sampai mampu perbelanjaan tunjuk senarai "
    "sedih penat letih gembira marah risau bosan runsing seronok takut rindu stres tertekan tension gila sangat sikit banyak mahal murah "
    "makan minum pergi balik jom lepas pasal rasa nasib hadiah bercuti cuti sekarang skrg siapa kau awak kamu salam assalamualaikum terima kasih khabar lawak sikit".split()
)
YES = {"y", "yes", "ya", "yep", "yup", "ok", "okay", "boleh", "betul", "sure", "yeah", "yea", "jom", "haah", "ye", "confirm", "simpan"}
NO = {"n", "no", "tak", "tidak", "nope", "x", "batal", "cancel", "taknak", "jangan"}
PENDING_TTL_MIN = 30
AUTO_CONFIRM_MAX = 100.0   # RM; above this a card is always shown, even with auto-confirm on

INTENT_LABEL = {
    "add_expense": ("log an expense", "catat perbelanjaan"), "add_income": ("log income", "catat pendapatan"),
    "set_limit": ("set a budget limit", "tetapkan had bajet"), "check_balance": ("check your balance", "semak baki"),
    "history": ("show your recent transactions", "tunjuk transaksi terbaru"), "summary": ("show a spending summary", "tunjuk ringkasan belanja"),
    "advice": ("give saving tips", "bagi tips jimat"), "monthly_advice": ("review your month and give advice", "semak bulan ni dan bagi nasihat"), "forecast": ("estimate your balance at the next allowance", "anggar baki pada elaun seterusnya"),
    "afford_check": ("check if you can afford that", "semak sama ada kamu mampu"), "safe_daily": ("show your safe daily spending limit", "tunjuk had belanja harian selamat"),
    "reduce_spending": ("help you reduce spending", "bantu kurangkan perbelanjaan"), "set_goal": ("set a saving goal", "tetapkan matlamat simpanan"),
    "what_if": ("run a what-if simulation", "jalankan simulasi 'kalau'"), "split_bill": ("split a bill", "bahagi bil"),
    "find_food": ("find cheap food nearby", "cari makan murah berdekatan"), "aid_help": ("find financial support", "cari bantuan kewangan"),
    "reminder": ("set a payment reminder", "set peringatan bayaran"), "undo": ("undo your last entry", "padam entri terakhir"),
    "faq": ("answer a money question", "jawab soalan kewangan"),
    "budget_plan": ("plan a daily budget", "rancang bajet harian"),
}

TIPS = {
    "food": ("Cook or tapau a few meals a week and share big meals with friends; food is usually where most can be saved.",
             "Masak atau tapau beberapa kali seminggu dan kongsi lauk dengan kawan; makanan biasanya paling banyak boleh dijimat."),
    "transport": ("Try carpooling, the campus bus or a monthly pass instead of e-hailing every day.", "Cuba carpool, bas kampus atau pas bulanan berbanding e-hailing setiap hari."),
    "entertainment": ("Pick one paid entertainment per month and swap the rest for free campus events.", "Pilih satu hiburan berbayar sebulan dan ganti yang lain dengan program percuma kampus."),
    "shopping": ("Use a 24-hour rule before buying non-essentials and remove saved cards from shopping apps.", "Guna peraturan 24 jam sebelum beli barang tak perlu dan buang kad tersimpan dalam aplikasi."),
    "utilities": ("Compare prepaid plans and share a wifi plan with housemates.", "Banding pelan prepaid dan kongsi wifi dengan rakan serumah."),
    "study": ("Buy second-hand books, share printing costs and use library or e-copies.", "Beli buku terpakai, kongsi kos cetakan dan guna perpustakaan atau e-book."),
    "health": ("Use the campus clinic before private clinics where possible.", "Guna klinik kampus dahulu sebelum klinik swasta."),
    "rent": ("Talk to housemates about splitting utilities fairly or look for cheaper rooms next semester.", "Bincang dengan rakan serumah untuk bahagi bil dengan adil atau cari bilik lebih murah semester depan."),
    "other": ("Review 'other' spending; vague categories hide leaks.", "Semak belanja 'other'; kategori tak jelas sembunyikan kebocoran."),
}


def rm(x):
    return f"-RM{-x:,.2f}" if x < 0 else f"RM{x:,.2f}"


def detect_lang(text):
    return "bm" if set(re.findall(r"[a-z]+", text.lower())) & BM_MARKERS else "en"


def sticky_lang(c, user, text):
    """Reply language that stays consistent: clear Malay or English wins; a short ambiguous message ('ok', 'stress') keeps the language the student has been using."""
    toks = set(re.findall(r"[a-z]+", text.lower()))
    if toks & BM_MARKERS:
        return "bm"
    if (toks & advice_text.EN_MARKERS) or (toks & {"transactions", "transaction", "last", "spend", "balance", "money", "today", "budget", "how", "what", "much", "left", "can", "my", "history", "summary", "advice", "forecast"}) or len(toks) >= 4:
        return "en"
    try:
        rows = [r["message"] for r in c.execute("SELECT message FROM chatbot_interactions WHERE user_id=? ORDER BY id DESC LIMIT 2", (user["id"],))]
    except Exception:
        rows = []
    return "bm" if any(set(re.findall(r"[a-z]+", m.lower())) & BM_MARKERS for m in rows) else "en"


def L(lang, en, bm):
    return bm if lang == "bm" else en


def _reply(text, intent, conf=1.0, decision="execute", source="engine", refresh=False, quick=None, **extra):
    d = {"reply": text, "intent": intent, "confidence": conf, "decision": decision, "source": source, "refresh": refresh, "quick": quick or []}
    d.update(extra)
    return d


class ChatService:
    def __init__(self, intent_model=None):
        self.model = intent_model or get_model()

    # ============================================================ public API
    def handle(self, c, user, text, today=None, lang=None, channel="web", voice=False, ip=None):
        t0 = time.perf_counter()
        today = today or date.today()
        text = (text or "").strip()[:500]
        lang = lang or sticky_lang(c, user, text)
        ctx = {"channel": channel, "voice": voice, "ip": ip}
        if not text:
            res = _reply(L(lang, "Type something like 'spent RM8 on lunch'.", "Taip contohnya 'belanja RM8 makan tengah hari'."), "empty", decision="reject")
        else:
            res = self._resolve_pending(c, user, text, today, lang, ctx) or self._dispatch(c, user, text, today, lang, ctx)
        res["lang"] = lang
        if res.get("intent") in ("monthly_advice", "companion_purchase", "companion_savings") and text:
            res["reply"], _ = llm.phrase_advice({"question": text[:200]}, res.get("style") or advice_text.detect_style(text, lang), res["reply"])
        res["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        c.execute(
            "INSERT INTO chatbot_interactions(user_id,channel,message,intent,confidence,decision,source,entities,response,latency_ms,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (user["id"], channel + ("/voice" if voice else ""), text, res["intent"], res["confidence"], res["decision"], res["source"],
             json.dumps(res.get("entities") or {}, default=str), res["reply"], res["latency_ms"], dbm.now_iso()),
        )
        return res

    def confirm_pending(self, c, user, pending_id, decision, edits=None, today=None, ip=None):
        """Button-driven confirm/cancel for a pending transaction summary (also usable for slot/intent prompts)."""
        today = today or date.today()
        p = self._get_pending(c, user["id"], pending_id)
        if not p:
            raise LookupError("That confirmation has expired or was already handled.")
        lang = "en"
        if decision == "cancel":
            self._close(c, p["id"], "cancelled")
            return _reply(L(lang, "Cancelled. Nothing was saved.", "Dibatalkan. Tiada apa disimpan."), "cancel", decision="cancel", refresh=False)
        if "items" in p["payload"]:
            items = p["payload"]["items"]
            for it, ed in zip(items, (edits or {}).get("items") or []):  # per-row edits from the card
                for k in ("amount", "category", "date"):
                    if ed.get(k) not in (None, ""):
                        it[k] = ed[k]
            self._close(c, p["id"], "confirmed")
            return self._commit_many(c, user, items, today, lang, {"ip": ip})
        if p["kind"] != "txn":
            raise ValueError("Nothing to confirm for this prompt.")
        payload = p["payload"]
        for k in ("amount", "category", "merchant", "date", "description"):
            if edits and edits.get(k) not in (None, ""):
                payload[k] = edits[k]
        self._close(c, p["id"], "confirmed")
        return self._commit_txn(c, user, payload, today, lang, {"ip": ip, "voice": payload.get("source") == "voice"})

    def _commit_many(self, c, user, items, today, lang, ctx):
        msgs, last = [], None
        for it in items:
            last = self._commit_txn(c, user, it, today, lang, ctx)
            msgs.append(last["reply"].split("\n")[0])
        rest = last["reply"].split("\n")[1:]
        last["reply"] = "\n".join(msgs + rest)
        return last

    # ============================================================ pending-action store
    def _open_pending(self, c, uid):
        c.execute("UPDATE pending_actions SET status='expired' WHERE user_id=? AND status='open' AND expires_at<?", (uid, dbm.now_iso()))
        r = c.execute("SELECT * FROM pending_actions WHERE user_id=? AND status='open' ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
        return self._row(r)

    def _get_pending(self, c, uid, pid):
        r = c.execute("SELECT * FROM pending_actions WHERE id=? AND user_id=? AND status='open' AND expires_at>=?", (pid, uid, dbm.now_iso())).fetchone()
        return self._row(r)

    @staticmethod
    def _row(r):
        if not r:
            return None
        d = dict(r)
        d["payload"] = json.loads(d["payload"])
        return d

    def _new_pending(self, c, uid, kind, payload, summary=None):
        c.execute("UPDATE pending_actions SET status='cancelled' WHERE user_id=? AND status='open'", (uid,))
        exp = (datetime.now() + timedelta(minutes=PENDING_TTL_MIN)).isoformat(timespec="seconds")
        cur = c.execute("INSERT INTO pending_actions(user_id,kind,payload,summary,created_at,expires_at) VALUES(?,?,?,?,?,?)",
                        (uid, kind, json.dumps(payload, default=str), summary, dbm.now_iso(), exp))
        return cur.lastrowid

    @staticmethod
    def _close(c, pid, status):
        c.execute("UPDATE pending_actions SET status=? WHERE id=?", (status, pid))

    # ============================================================ step 1: pending
    def _resolve_pending(self, c, user, text, today, lang, ctx):
        uid = user["id"]
        p = self._open_pending(c, uid)
        if not p:
            return None
        low = text.lower().strip(" .!?")
        words = low.split()
        is_yes = low in YES or (words and words[0] in YES and len(words) <= 3)
        is_no = low in NO or (words and words[0] in NO and len(words) <= 3)
        kind, payload = p["kind"], p["payload"]
        if kind == "txn":
            if is_yes:
                self._close(c, p["id"], "confirmed")
                if "items" in payload:
                    return self._commit_many(c, user, payload["items"], today, lang, ctx)
                return self._commit_txn(c, user, payload, today, lang, ctx)
            if is_no:
                self._close(c, p["id"], "cancelled")
                return _reply(L(lang, "Cancelled. Nothing was saved.", "Dibatalkan. Tiada apa disimpan."), "cancel", decision="cancel", source="confirmation")
            self._close(c, p["id"], "cancelled")  # user moved on to something else
            return None
        if kind == "plan_apply":
            self._close(c, p["id"], "confirmed" if is_yes else "cancelled")
            if is_yes:
                return self._apply_plan(c, user, payload, today, lang, ctx)
            if is_no:
                return _reply(L(lang, "Okay, I left your balance and dates unchanged.", "Okay, baki dan tarikh tidak diubah."), "cancel", decision="cancel", source="confirmation")
            return None
        if kind == "intent_confirm":
            if is_yes:
                self._close(c, p["id"], "confirmed")
                return self._run_intent(c, user, payload["text"], payload["intent"], today, lang, 1.0, "confirmed", ctx)
            self._close(c, p["id"], "cancelled")
            if is_no:
                return _reply(L(lang, "No problem. Could you rephrase what you'd like to do?", "Takpe. Boleh cuba ayat lain?"), "cancel", decision="reject", source="confirmation")
            return None
        if kind == "slot":
            slots, missing = payload["slots"], payload["missing"]
            if is_no:
                self._close(c, p["id"], "cancelled")
                return _reply(L(lang, "Okay, cancelled.", "Okay, dibatalkan."), "cancel", decision="cancel")
            filled = False
            if missing == "amount":
                a = entities.parse_amount(text)
                if a is not None and len(words) <= 5:
                    slots["amount"], filled = a, True
            elif missing == "category":
                cat = low if low in config.CATEGORIES else entities.parse_category(text)
                if cat and len(words) <= 5:
                    slots["category"], filled = cat, True
            elif missing == "date":
                d = entities.parse_future_date(text, today)
                if d and len(words) <= 6:
                    slots["date"], filled = d.isoformat(), True
            self._close(c, p["id"], "confirmed" if filled else "cancelled")
            if filled:
                return self._continue_slots(c, user, payload["intent"], slots, today, lang, ctx, payload.get("conf", 1.0))
        return None

    # ============================================================ steps 2-3: NLU + gate
    def _dispatch(self, c, user, text, today, lang, ctx):
        nlu = self.model.predict_gated(slang.normalize(text))
        intent, conf = nlu["intent"], nlu["confidence"]
        ents = entities.extract_all(text, today)
        meta = {"alternatives": nlu["alternatives"], "nlu_ms": nlu["nlu_ms"], "entities": ents, "nlu_source": nlu["source"]}
        routed = self._followup(c, user, text, today, lang, conf)
        kw = None if routed else (keyword_rules.route(text) or keyword_rules.route(slang.normalize(text)))   # raw words first, then typo/short-form repaired
        if not routed and kw not in ("aid_help", "save_projection", "split_bill", "bad_amount", "undo", "find_food", "what_if"):
            routed = self._plan_route(c, user, text, nlu, today, lang, conf)
            if routed:
                kw = None
        if kw == "bad_amount":
            routed = _reply(L(lang, "I can't use a negative amount. Give a positive amount, e.g. 'spent RM5 on lunch'.", "Saya tak boleh guna jumlah negatif. Bagi jumlah positif, cth 'belanja RM5 makan'."), "add_expense", 1.0, decision="reject", source="rule")
        elif kw == "junk":
            routed = _reply(L(lang, "I didn't get that. Try 'balance', 'spent RM8 on lunch' or 'help'.", "Saya tak faham. Cuba 'baki', 'belanja RM8 makan' atau 'help'."), "out_of_scope", 1.0, decision="reject", source="rule")
        elif kw:
            routed = self._run_intent(c, user, text, kw, today, lang, 1.0, "keyword_rule", ctx)
        multi = None if routed else self._try_multi(c, user, re.sub(r"\s\+\s", " dan ", text), intent, conf, today, lang, ctx)
        if routed:
            res = routed
        elif multi:
            res = multi
        elif self._companion_first(text, nlu):
            res = self._open_domain(c, user, text, today, lang, conf, nlu["source"])
        elif conf < config.CONF_EXECUTE and self._looks_like_expense(text, intent):
            # informal phrasing the model is unsure about ("mekap foundation rm 40"): an amount + a known
            # category/merchant and no question is almost always an expense; the confirm step still protects the ledger.
            res = self._run_intent(c, user, text, "add_expense", today, lang, 0.8, "rule_fallback", ctx)
        elif conf >= config.CONF_EXECUTE:
            res = self._run_intent(c, user, text, intent, today, lang, conf, nlu["source"], ctx)
        elif conf >= config.CONF_CONFIRM and intent in INTENT_LABEL:
            label = INTENT_LABEL[intent][1 if lang == "bm" else 0]
            self._new_pending(c, user["id"], "intent_confirm", {"intent": intent, "text": text})
            res = _reply(L(lang, f"I'm not fully sure. Do you want me to {label}? (yes/no)", f"Saya kurang pasti. Awak nak saya {label}? (ya/tak)"),
                         "confirm", conf, decision="confirm", source=nlu["source"], quick=["yes", "no"] if lang == "en" else ["ya", "tak"])
            res["intent_guess"] = intent
        else:
            res = self._open_domain(c, user, text, today, lang, conf, nlu["source"])
        for k, v in meta.items():
            res.setdefault(k, v)
        return res

    def _followup(self, c, user, text, today, lang, conf):
        """Short-term memory: if my last reply asked 'how much is it?', the next message with a price is the answer
        ('saya nak beg rm150' after 'saya nak self reward boleh tak') and must not be logged as an expense."""
        last = c.execute("SELECT intent, entities FROM chatbot_interactions WHERE user_id=? ORDER BY id DESC LIMIT 1", (user["id"],)).fetchone()
        if not last or last["intent"] != "companion_purchase":
            return None
        try:
            prev_cost = json.loads(last["entities"] or "{}").get("cost")
        except ValueError:
            prev_cost = None
        asked_price = prev_cost is None
        low = text.lower().strip(" .!?")
        words = low.split()
        if prev_cost and prev_cost > 0 and words and len(words) <= 3 and (low in YES or words[0] in YES or low in NO or words[0] in NO):
            if low in YES or words[0] in YES:
                mo = 1 if prev_cost <= 500 else 2 if prev_cost <= 1500 else 3
                c.execute("INSERT INTO goals(user_id,name,target,months,created_at) VALUES(?,?,?,?,?)", (user["id"], "Planned purchase", prev_cost, mo, dbm.now_iso()))
                dbm.audit(c, user["id"], "create", "goal", None, after={"name": "Planned purchase", "target": prev_cost, "months": mo}, ip=None)
                return _reply(L(lang, f"🎯 Done. Goal set: {rm(prev_cost)} in {mo} month(s), about {rm(prev_cost / (mo * 4))} a week.",
                                f"🎯 Siap. Matlamat disimpan: {rm(prev_cost)} dalam {mo} bulan, sekitar {rm(prev_cost / (mo * 4))} seminggu."),
                              "set_goal", conf, decision="execute", source="companion")
            return _reply(L(lang, "Okay, no goal set.", "Okay, tak jadi."), "cancel", conf, decision="cancel", source="companion")
        cost = entities.parse_amount(text)
        if not asked_price or cost is None or companion._PAST.search(text):
            return None
        style = advice_text.detect_style(text, lang)
        prev_msg = c.execute("SELECT message FROM chatbot_interactions WHERE user_id=? ORDER BY id DESC LIMIT 1", (user["id"],)).fetchone()
        if prev_msg and not re.search(r"[a-z]", text.lower()):
            style = advice_text.detect_style(prev_msg["message"], lang)
        f = a = None
        if ledger.has_records(c, user["id"]):
            f = periods.burn_rate(c, user["id"], today)
            a = periods.afford(c, user["id"], cost, today)
        reply, quick = companion.purchase_reply(cost, f, style, a)
        return _reply(reply, "companion_purchase", conf, decision="execute", source="companion", quick=quick, entities={"cost": cost})

    def _plan_route(self, c, user, text, nlu, today, lang, conf):
        """Questions, plans and hypotheticals ('nak beli makeup rm400, apa pendapat awak', 'kena simpan berapa') must never be
        logged as spending. They get an opinion / savings plan from real ledger figures."""
        if nlu["source"] == "rule" and nlu["intent"] not in ("add_expense", "add_income"):
            # the amount+'boleh' rule guesses afford_check; a wish ('nak beli beg rm150 boleh tak') still gets the companion answer
            if not (nlu["intent"] == "afford_check" and companion.is_hypothetical(text) and companion.future_purchase(text)
                    and re.search(r"\b(nak|want|mahu|planning|plan)\b", text.lower())):
                return None
        style = advice_text.detect_style(text, lang)
        if not companion.is_hypothetical(text):
            return None
        sq = companion.savings_question(text, today)
        if sq:
            allowance = float(periods.get_profile(c, user["id"])["monthly_allowance"] or 0) or None
            reply, quick = companion.savings_reply(sq, style, allowance)
            return _reply(reply, "companion_savings", conf, decision="execute", source="companion", quick=quick)
        fp = companion.future_purchase(text)
        if fp:
            f = a = None
            if fp["cost"] is not None and ledger.has_records(c, user["id"]):
                f = periods.burn_rate(c, user["id"], today)
                a = periods.afford(c, user["id"], fp["cost"], today)
            reply, quick = companion.purchase_reply(fp["cost"], f, style, a)
            return _reply(reply, "companion_purchase", conf, decision="execute", source="companion", quick=quick, entities={"cost": fp["cost"]})
        if nlu["intent"] in ("add_expense", "add_income") and entities.parse_amount(text) is None:
            return None
        if nlu["intent"] in ("add_expense", "add_income") and nlu["source"] != "rule":
            # an amount with a question/condition and no past-tense cue is a question, not a record
            return self._open_domain(c, user, text, today, lang, conf, nlu["source"])
        return None

    _MONEYQ = re.compile(r"\b(?:baki|balance|berapa|how much|left|afford|mampu|budget|bajet|limit|had|belanja|spent|spend|hutang|debt|elaun|allowance)\b", re.I)

    def _companion_first(self, text, nlu):
        """Feelings, plans, small talk and maths are answered by the companion BEFORE a shaky model guess can
        turn them into a money action. Exact rule commands (greet, help, debts...) and money questions keep priority."""
        if companion.is_crisis(text) or companion.safe_calc(text) is not None or companion.calc_problem(text):
            return True
        pc = companion.plan_check(text)
        if pc and (pc["total"] or nlu["source"] != "rule"):
            return True
        if nlu["source"] == "rule" or entities.parse_amount(text) is not None or self._MONEYQ.search(text):
            return False
        return companion.matches(text) and (nlu["confidence"] < 0.85 or nlu["intent"] in ("summary", "unknown", "out_of_scope", "faq"))

    def _open_domain(self, c, user, text, today, lang, conf, source):
        """Anything the budget engine does not own: FAQ -> small talk / feelings / plans (with real figures)
        -> RAG (retrieved passages + LLM, if key) -> Wikipedia (facts) -> friendly fallback. Never a bare 'I don't understand'."""
        style = advice_text.detect_style(text, lang)
        if companion.is_crisis(text):
            return _reply(companion.respond(text, style)[0], "companion_crisis", 1.0, decision="execute", source="companion")
        if companion.safe_calc(text) is not None or companion.calc_problem(text):
            r = companion.respond(text, style)
            return _reply(r[0], "companion_calc", 1.0, decision="execute", source="companion")
        personal = companion.matches(text) and not companion.THANS_OR_BYE(text)
        knowledge_q = not (personal or advice_text.is_off_topic(text))
        rag_tried = False
        if knowledge_q and llm.available():   # with an LLM key, a grounded RAG answer comes before the stored FAQ text
            rag_tried = True
            rag_res = rag.answer(text, lang)
            if rag_res:
                return _reply(rag_res["reply"], "knowledge_answer", conf, decision="execute", source="rag", sources=rag_res["sources"])
        ans, _ = knowledge.faq_index().answer(text, lang, strict=True) if knowledge_q else (None, 0)
        if ans:
            return _reply(ans, "faq", conf, decision="execute", source="faq_retrieval")
        facts = None
        try:
            if companion.wants_treat(text) or companion.wants_gift(text) or companion.mood_of(text):
                facts = periods.burn_rate(c, user["id"], today)
                if facts and facts.get("balance", 0) == 0 and not ledger.has_records(c, user["id"]):
                    facts = None
        except Exception:
            facts = None
        plan = companion.plan_check(text)
        if plan and plan["total"]:
            reply, kind, quick = companion.plan_reply(plan, style)
            return _reply(reply, "companion_plan", conf, decision="execute", source="companion", quick=quick, entities={"cost": plan["cost"], "total": plan["total"]})
        if plan:   # only a cost: check it against the real ledger
            res = self._h_afford_check(c, user, f"rm{plan['cost']:.0f}", today, lang, {}, conf)
            res["intent"], res["source"] = "companion_plan", "companion"
            return res
        r = companion.respond(text, style, facts)
        if r:
            reply, kind, quick = r
            return _reply(reply, "companion_" + kind, conf, decision="execute", source="companion", quick=quick or self._menu(lang))
        rag_res = None if rag_tried else rag.answer(text, lang)   # grounded: retrieved passages -> LLM -> citation/number check
        if rag_res:
            return _reply(rag_res["reply"], "knowledge_answer", conf, decision="execute", source="rag",
                          sources=rag_res["sources"])
        w = wiki.answer(text, lang)
        if w:
            return _reply(w, "general_answer", conf, decision="execute", source="wikipedia")
        if companion.money_topic(text):   # any money-related question we could not place: give real advice, never a shrug
            if ledger.has_records(c, user["id"]):
                return self._h_monthly_advice(c, user, text, today, lang, {}, conf)
            ans2, _ = knowledge.faq_index().answer("how to budget 50/30/20 rule", lang)
            if ans2:
                return _reply(ans2, "faq", conf, decision="execute", source="faq_retrieval", quick=self._menu(lang))
        import random
        en = ["Hmm, I'm not sure about that one 🤔 But I can help with your money: spending, balance, budgets or advice. What do you want to check?",
              "I don't have a good answer for that, sorry 🙈 Ask me about your spending, balance or saving plans and I'm all in!",
              "That one's a bit outside my area 😅 I'm best with money questions. Want me to check your balance or give some advice?"]
        bm = ["Hmm, saya tak pasti pasal yang tu 🤔 Tapi saya boleh bantu pasal duit: belanja, baki, bajet atau nasihat. Nak semak apa?",
              "Maaf, saya belum ada jawapan yang bagus untuk tu 🙈 Tanya pasal belanja, baki atau pelan simpanan, saya sedia membantu!",
              "Yang ni agak di luar bidang saya 😅 Saya paling pandai soalan duit. Nak saya semak baki atau bagi nasihat?"]
        return _reply(L(lang, random.choice(en), random.choice(bm)),
                      "unknown", conf, decision="reject", source=source, quick=self._menu(lang))

    def _rephrase(self, text, lang, conf, source):  # kept for callers without DB context
        ans, _ = knowledge.faq_index().answer(text, lang)
        return _reply(ans, "faq", conf, decision="execute", source="faq_retrieval") if ans else _reply(
            L(lang, "I couldn't understand that.", "Saya tak faham."), "unknown", conf, decision="reject", source=source, quick=self._menu(lang))

    # ---------------------------------------------------------------- informal / multi-item expenses
    _SPLIT = re.compile(r"\s*(?:,|;|\blepas\s*tu\b|\blepastu\b|\bpastu\b|\bkemudian\b|\bthen\b|\band then\b|\bdan\b|\bdgn\b|\band\b)\s*", re.I)
    _Q = re.compile(r"\?|\b(?:how|what|why|can i|boleh|berapa|apa|kenapa|macam mana|camna)\b", re.I)

    @classmethod
    def _looks_like_expense(cls, text, intent):
        if intent in ("add_income", "add_debt", "settle_debt", "list_debts", "undo_debt", "debt_ask", "split_bill", "set_limit", "set_goal", "afford_check", "what_if"):
            return False
        if cls._Q.search(text):
            return False
        return entities.parse_amount(text) is not None and bool(entities.parse_category(text) or entities.parse_merchant(text))

    def _try_multi(self, c, user, text, intent, conf, today, lang, ctx):
        """'grab rm8 lepastu tapau nasi lemak rm12' -> two expenses, one confirmation."""
        if intent not in ("add_expense", "unknown", "out_of_scope") and conf >= config.CONF_EXECUTE:
            return None
        if len(re.findall(r"(?:rm|myr)\s*\d|\d\s*(?:ringgit|rm)\b", text, re.I)) < 2 or self._Q.search(text):
            return None
        if re.search(r"%|\b(?:target|sasaran|bajet|budget|vs|versus|score|skor|average|purata|balance|baki|jumlah|total)\b", text, re.I):
            return None   # a report or comparison (e.g. pasted advice), not a list of purchases
        parts = [p.strip(" -.") for p in self._SPLIT.split(text) if p and p.strip(" -.")]
        items, carry = [], ""
        for part in parts:  # glue amount-less fragments onto the next piece ("nasi lemak dan teh rm10")
            piece = (carry + " " + part).strip()
            if entities.parse_amount(piece) is None:
                carry = piece
                continue
            carry = ""
            cat = entities.parse_category(piece)
            merchant = entities.parse_merchant(piece)
            if not (cat or merchant):
                return None   # every piece must name what was bought; never guess "other" for a whole message
            items.append({"kind": "expense", "amount": entities.parse_amount(piece), "category": cat or "other", "merchant": merchant,
                          "date": entities.parse_date(piece, today).isoformat(), "description": piece[:80], "source": "voice" if ctx.get("voice") else "chat"})
        if len(items) < 2 or carry:
            return None
        try:
            for it in items:
                ledger.validate_amount(it["amount"]); ledger.validate_date(it["date"], today); ledger.validate_category(it["category"])
        except ledger.ValidationError:
            return None
        summary = "\n".join(f"{i + 1}. {self._summary_text(it, lang)}" for i, it in enumerate(items))
        pid = self._new_pending(c, user["id"], "txn", {"items": items}, summary)  # kind stays "txn": the table has a CHECK on kind
        return _reply(L(lang, f"I found {len(items)} expenses:\n{summary}\nSave all? (yes/no)", f"Saya jumpa {len(items)} belanja:\n{summary}\nSimpan semua? (ya/tak)"),
                      "add_expense", 0.9, decision="confirm", source="rule_multi", quick=["yes", "no"] if lang == "en" else ["ya", "tak"],
                      confirmation={"pending_id": pid, "summary": summary, "txn": items[0], "txns": items})

    @staticmethod
    def _menu(lang):
        return ["How much is left?", "Safe daily limit", "Can I afford RM20 today?", "Saving tips"] if lang == "en" else \
               ["Baki berapa?", "Had belanja harian", "Boleh belanja RM20 hari ni?", "Tips jimat"]

    def _run_intent(self, c, user, text, intent, today, lang, conf=1.0, source="engine", ctx=None):
        h = getattr(self, f"_h_{intent}", None)
        if h is None:
            return self._open_domain(c, user, text, today, lang, conf, source)
        res = h(c, user, text, today, lang, ctx or {}, conf)
        res["intent"], res["confidence"] = intent, conf
        res.setdefault("decision", "execute")
        res.setdefault("source", source)
        return res

    # ============================================================ slot filling
    def _ask(self, c, user, intent, slots, missing, question, conf=1.0, quick=None):
        self._new_pending(c, user["id"], "slot", {"intent": intent, "slots": slots, "missing": missing, "conf": conf})
        return _reply(question, intent, conf, decision="clarify", source="slot_filling", quick=quick or [], entities=slots)

    def _continue_slots(self, c, user, intent, slots, today, lang, ctx, conf=1.0):
        if intent in ("add_expense", "add_income"):
            return self._finish_txn(c, user, intent, slots, today, lang, ctx, conf)
        if intent == "set_limit":
            return self._finish_limit(c, user, slots, today, lang, ctx)
        if intent == "reminder":
            return self._finish_reminder(c, user, slots, today, lang)
        return _reply("OK", intent)

    # ============================================================ transactions (propose -> confirm -> commit)
    def _h_add_expense(self, c, user, text, today, lang, ctx, conf):
        merchant = entities.parse_merchant(text)
        remembered = ledger.recall_category(c, user["id"], merchant) if merchant else None  # the student's own past corrections win
        cat = remembered or entities.parse_category(text)
        if not cat:   # learned fallback (char n-gram model, personalised); only used when confident
            from app.ml import category as ml_cat
            sg = ml_cat.suggest(text, c, user["id"])
            cat = sg["category"] if sg else None
        slots = {"amount": entities.parse_amount(text), "category": cat, "merchant": merchant,
                 "date": entities.parse_date(text, today).isoformat(), "description": text[:80]}
        if slots["amount"] and slots["amount"] > 100000:
            return _reply(L(lang, f"{rm(slots['amount'])} looks too big for one expense. Check the amount and try again.", f"{rm(slots['amount'])} nampak terlalu besar untuk satu belanja. Semak jumlah dan cuba lagi."), "add_expense", conf, decision="reject", source="rule")
        return self._finish_txn(c, user, "add_expense", slots, today, lang, ctx, conf)

    def _h_add_income(self, c, user, text, today, lang, ctx, conf):
        slots = {"amount": entities.parse_amount(text), "category": "income", "merchant": None,
                 "date": entities.parse_date(text, today).isoformat(), "description": text[:80]}
        return self._finish_txn(c, user, "add_income", slots, today, lang, ctx, conf)

    def _finish_txn(self, c, user, intent, slots, today, lang, ctx, conf=1.0, debt=None):
        if slots.get("amount") is None:
            return self._ask(c, user, intent, slots, "amount", L(lang, "How much was it? (e.g. RM12.50)", "Berapa jumlahnya? (cth RM12.50)"), conf)
        if intent == "add_expense" and not slots.get("category"):
            return self._ask(c, user, intent, slots, "category",
                             L(lang, "Which category? (food, transport, study, utilities, entertainment, shopping, health, rent, other)",
                               "Kategori apa? (food, transport, study, utilities, entertainment, shopping, health, rent, other)"),
                             conf, quick=["food", "transport", "study", "entertainment", "other"])
        kind = "expense" if intent == "add_expense" else "income"
        payload = {"kind": kind, "amount": slots["amount"], "category": slots.get("category") or "income", "merchant": slots.get("merchant"),
                   "date": slots.get("date") or today.isoformat(), "description": slots.get("description"),
                   "source": "voice" if ctx.get("voice") else "chat"}
        if debt:
            payload["debt"] = debt
        try:  # server-side validation BEFORE showing the summary
            ledger.validate_amount(payload["amount"])
            ledger.validate_date(payload["date"], today)
            if kind == "expense":
                ledger.validate_category(payload["category"])
        except ledger.ValidationError as e:
            return _reply(L(lang, f"I can't save that: {e}", f"Saya tak boleh simpan: {e}"), intent, conf, decision="reject", source="validation")
        prof = periods.get_profile(c, user["id"])
        if prof["auto_confirm_high"] and conf >= 0.85 and not ctx.get("voice") and float(payload["amount"]) <= AUTO_CONFIRM_MAX:  # large amounts always ask
            return self._commit_txn(c, user, payload, today, lang, ctx)
        summary = self._summary_text(payload, lang)
        pid = self._new_pending(c, user["id"], "txn", payload, summary)
        return _reply(L(lang, f"Please confirm:\n{summary}\nSave this? (yes/no)", f"Sila sahkan:\n{summary}\nSimpan? (ya/tak)"), intent, conf,
                      decision="confirm", source="confirmation", quick=["yes", "no"] if lang == "en" else ["ya", "tak"],
                      confirmation={"pending_id": pid, "summary": summary, "txn": payload}, entities=slots)

    @staticmethod
    def _summary_text(p, lang="en"):
        kind = L(lang, "Expense", "Belanja") if p["kind"] == "expense" else L(lang, "Income", "Pendapatan")
        bits = [f"{kind} {rm(float(p['amount']))}"]
        if p["kind"] == "expense":
            bits.append(p["category"])
        if p.get("merchant"):
            bits.append(p["merchant"])
        bits.append(str(p["date"]))
        if p.get("debt"):
            bits.append(L(lang, "debt repayment", "bayar hutang"))
        return " · ".join(bits)

    def _commit_txn(self, c, user, p, today, lang, ctx):
        """Deterministic write + budget alerts + anomaly check. All numbers come from the DB afterwards."""
        uid, ip = user["id"], ctx.get("ip")
        src = p.get("source", "chat")
        try:
            if p["kind"] == "income":
                ledger.add_income(c, uid, p["amount"], source="debt repayment" if p.get("debt") else "allowance", date_=p["date"], note=p.get("description"), entry_source=src, ip=ip, today=today)
                bal = ledger.ledger_balance(c, uid, today)
                msg = L(lang, f"✅ Saved income {rm(float(p['amount']))}. Balance: {rm(bal)}.", f"✅ Pendapatan {rm(float(p['amount']))} disimpan. Baki: {rm(bal)}.")
                if p.get("debt"):
                    msg += " " + self._apply_debt(c, uid, p, today, lang)
                return _reply(msg, "add_income", decision="execute", source="rule_engine", refresh=True)
            anomaly = None if p.get("debt") else analytics.check_new_expense(c, uid, p["category"], float(p["amount"]), today)
            tx = ledger.add_expense(c, uid, p["amount"], p["category"], p.get("description"), p.get("merchant"), p["date"], source=src, ip=ip, today=today)
        except ledger.ValidationError as e:
            return _reply(L(lang, f"I can't save that: {e}", f"Saya tak boleh simpan: {e}"), "add_expense", decision="reject", source="validation")
        bal = ledger.ledger_balance(c, uid, today)
        lines = [L(lang, f"✅ Saved {rm(tx['amount'])} for {tx['category']}. Balance: {rm(bal)}.", f"✅ {rm(tx['amount'])} untuk {tx['category']} disimpan. Baki: {rm(bal)}.")]
        if p.get("debt"):
            lines.append(self._apply_debt(c, uid, p, today, lang))
        budget_alerts, low = alerts.after_expense(c, uid, tx["category"], today)
        for a in budget_alerts:
            lines.append(("🚨 " if a["level"] >= 100 else "⚠️ ") + a["message"])
        if low:
            lines.append("⚠️ " + low["body"])
        if anomaly:
            lines.append(L(lang, f"🔍 That's {anomaly['times']}× your usual {tx['category']} spend (usually ~{rm(anomaly['usual'])}).",
                           f"🔍 Ni {anomaly['times']}× kebiasaan belanja {tx['category']} kamu (biasa ~{rm(anomaly['usual'])})."))
        br = periods.burn_rate(c, uid, today)
        if br["balance"] > 0:
            lines.append(L(lang, f"Safe daily limit now: {rm(br['safe_daily_limit'])} ({br['days_remaining']} days to next allowance).",
                           f"Had harian selamat sekarang: {rm(br['safe_daily_limit'])} ({br['days_remaining']} hari ke elaun seterusnya)."))
        return _reply("\n".join(lines), "add_expense", decision="execute", source="rule_engine", refresh=True, quick=["Undo", self._menu(lang)[0]])

    def _apply_debt(self, c, uid, p, today, lang):
        d = p["debt"]
        applied, remain = debts_svc.allocate(c, uid, d["person"], d["direction"], float(p["amount"]), today)
        tail = L(lang, "all settled ✅", "langsai ✅") if remain <= 0.005 else L(lang, f"{rm(remain)} still open with {d['person']}", f"baki {rm(remain)} dengan {d['person']}")
        return L(lang, f"Debt updated: {tail}.", f"Hutang dikemas kini: {tail}.")

    # ============================================================ budget planning (a question, never writes a transaction)
    _BAL_RE = re.compile(r"(?:tinggal|baki|left|remaining|have|ada|sisa|balance)\D{0,18}?(?:rm|myr)?\s*(\d[\d,]*(?:\.\d{1,2})?)|(?:rm|myr)?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(?:ringgit|rm)?\s*(?:left|lagi|tinggal|remaining)", re.I)

    def _h_budget_plan(self, c, user, text, today, lang, ctx, conf):
        uid = user["id"]
        m = self._BAL_RE.search(text)
        balance = float((m.group(1) or m.group(2)).replace(",", "")) if m else entities.parse_amount(text)
        nxt = entities.parse_future_date(text, today)
        prof = periods.get_profile(c, uid)
        if nxt is None:
            nxt = periods.next_allowance_date(prof, today)
            date_note = L(lang, " (I used your saved next-allowance date; tell me a date like '25/12' to change it)", " (guna tarikh elaun yang disimpan; sebut tarikh cth '25/12' untuk tukar)")
        else:
            date_note = ""
        days = (nxt - today).days
        if balance is None or balance <= 0:
            return _reply(L(lang, "Tell me how much you have left, e.g. 'I have RM360 left until 25/12'.", "Beritahu berapa baki duit, cth 'duit tinggal RM360 sampai 25/12'."), "budget_plan", decision="clarify")
        if days < 1:
            return _reply(L(lang, "That date is today or in the past. Which day will your next allowance arrive?", "Tarikh itu hari ini atau sudah lepas. Bila elaun seterusnya masuk?"), "budget_plan", decision="clarify")
        daily = balance / days
        low = text.lower()
        focus = "transport" if re.search(r"\b(transport|grab|bas|bus|petrol|minyak)\b", low) else \
                "food" if re.search(r"\b(makan|food|makanan|lunch|dinner|meal|sarapan)\b", low) else None
        lines = [L(lang, f"📅 {rm(balance)} until {nxt.strftime('%d %b')} = {days} days → about {rm(daily)} per day in total{date_note}.",
                   f"📅 {rm(balance)} sampai {nxt.strftime('%d %b')} = {days} hari → lebih kurang {rm(daily)} sehari secara keseluruhan{date_note}.")]
        if focus:
            share = 0.70 if focus == "food" else 0.20
            _, spent30, by_cat = ledger.totals(c, uid, today - timedelta(days=29), today)
            if spent30 > 0 and sum(1 for _ in by_cat) >= 1 and c.execute("SELECT COUNT(*) n FROM transactions WHERE user_id=? AND date>=?", (uid, (today - timedelta(days=29)).isoformat())).fetchone()["n"] >= 10:
                share = min(max(by_cat.get(focus, 0) / spent30, 0.4), 0.85)
                basis = L(lang, "your own last-30-day mix", "campuran belanja 30 hari kamu")
            else:
                basis = L(lang, "a typical student mix (about 60-75% on food)" if focus == "food" else "a typical student mix", "campuran pelajar biasa (kira-kira 60-75% untuk makan)" if focus == "food" else "campuran pelajar biasa")
            rec, lo, hi = daily * share, daily * max(share - 0.1, 0.3), daily * min(share + 0.05, 0.9)
            name = L(lang, focus, "makan" if focus == "food" else focus)
            lines.append(L(lang, f"🍽️ For {name}: about {rm(rec)}/day (range {rm(lo)}–{rm(hi)}), leaving roughly {rm(daily - rec)}/day for everything else. Based on {basis}; this is an estimate.",
                           f"🍽️ Untuk {name}: lebih kurang {rm(rec)}/hari (julat {rm(lo)}–{rm(hi)}), baki lebih kurang {rm(daily - rec)}/hari untuk perkara lain. Berdasarkan {basis}; ini anggaran."))
        lines.append(L(lang, "Nothing was saved. Want me to set RM%.2f as your balance and %s as your next allowance date, so the dashboard and alerts use them? (yes/no)" % (balance, nxt.strftime("%d %b")),
                       "Tiada apa disimpan. Nak saya set baki RM%.2f dan tarikh elaun %s supaya papan pemuka dan amaran guna maklumat ini? (ya/tak)" % (balance, nxt.strftime("%d %b"))))
        self._new_pending(c, uid, "plan_apply", {"balance": balance, "next_allowance_date": nxt.isoformat()})
        return _reply("\n".join(lines), "budget_plan", conf, quick=["yes", "no"] if lang == "en" else ["ya", "tak"],
                      plan={"balance": round(balance, 2), "days": days, "daily_total": round(daily, 2), "next_allowance_date": nxt.isoformat()})

    def _apply_plan(self, c, user, payload, today, lang, ctx):
        uid = user["id"]
        before = dict(periods.get_profile(c, uid))
        current = ledger.ledger_balance(c, uid, today)
        new_open = round(before["opening_balance"] + (payload["balance"] - current), 2)   # adjust the starting point so the ledger balance equals what the student said
        c.execute("UPDATE user_profiles SET opening_balance=?, next_allowance_date=? WHERE user_id=?", (new_open, payload["next_allowance_date"], uid))
        dbm.audit(c, uid, "update", "profile", uid, before={"opening_balance": before["opening_balance"], "next_allowance_date": before["next_allowance_date"]},
                  after={"opening_balance": new_open, "next_allowance_date": payload["next_allowance_date"]}, ip=ctx.get("ip"))
        br = periods.burn_rate(c, uid, today)
        return _reply(L(lang, f"✅ Updated. Balance {rm(br['balance'])}, next allowance {br['next_allowance_date']}, safe limit {rm(br['safe_daily_limit'])}/day.",
                        f"✅ Dikemas kini. Baki {rm(br['balance'])}, elaun seterusnya {br['next_allowance_date']}, had selamat {rm(br['safe_daily_limit'])}/hari."),
                      "budget_plan", decision="execute", source="confirmation", refresh=True)

    def _h_undo(self, c, user, text, today, lang, ctx, conf):
        last = ledger.last_entry(c, user["id"])
        if not last:
            return _reply(L(lang, "Nothing to undo.", "Tiada apa untuk dipadam."), "undo")
        kind, rid = last
        row = ledger.delete_transaction(c, user["id"], rid, ctx.get("ip")) if kind == "transaction" else ledger.delete_income(c, user["id"], rid, ctx.get("ip"))
        label = row.get("category", "income")
        return _reply(L(lang, f"↩️ Removed {kind} {rm(row['amount'])} ({label}).", f"↩️ {kind} {rm(row['amount'])} ({label}) dipadam."), "undo", refresh=True)

    # ============================================================ budgets / balance / burn rate
    def _h_set_limit(self, c, user, text, today, lang, ctx, conf):
        cat = entities.parse_category(text)
        return self._finish_limit(c, user, {"amount": entities.parse_amount(text), "category": cat or "total"}, today, lang, ctx)

    def _finish_limit(self, c, user, slots, today, lang, ctx):
        if slots.get("amount") is None:
            return self._ask(c, user, "set_limit", slots, "amount", L(lang, "What limit amount? (e.g. RM300)", "Had berapa? (cth RM300)"))
        try:
            budgets.set_single_limit(c, user["id"], slots["category"], slots["amount"], today, ctx.get("ip"))
        except ledger.ValidationError as e:
            return _reply(str(e), "set_limit", decision="reject", source="validation")
        name = L(lang, "overall budget", "bajet keseluruhan") if slots["category"] == "total" else L(lang, f"{slots['category']} budget", f"bajet {slots['category']}")
        return _reply(L(lang, f"🎯 Your {name} is now {rm(slots['amount'])}. I'll warn you at 80% and 100%.", f"🎯 {name} sekarang {rm(slots['amount'])}. Saya akan beri amaran pada 80% dan 100%."),
                      "set_limit", refresh=True)

    def _h_check_balance(self, c, user, text, today, lang, ctx, conf):
        uid = user["id"]
        st = budgets.status(c, uid, today)
        cat = entities.parse_category(text)
        if cat:
            k = next((x for x in st["categories"] if x["category"] == cat), None)
            if k:
                left = k["limit"] - k["spent"]
                return _reply(L(lang, f"{cat.title()}: {rm(k['spent'])} of {rm(k['limit'])} used → {rm(left)} left." if left >= 0 else f"{cat.title()}: over the budget by {rm(-left)} ({rm(k['spent'])} of {rm(k['limit'])}).",
                                f"{cat.title()}: {rm(k['spent'])} daripada {rm(k['limit'])} → baki {rm(left)}." if left >= 0 else f"{cat.title()}: melebihi bajet sebanyak {rm(-left)}."), "check_balance")
        bal = ledger.ledger_balance(c, uid, today)
        n = c.execute("SELECT (SELECT COUNT(*) FROM income WHERE user_id=?)+(SELECT COUNT(*) FROM transactions WHERE user_id=?) n", (uid, uid)).fetchone()["n"]
        if n == 0 and bal == 0:
            return _reply(L(lang, "No records yet. Add your allowance first, e.g. 'received RM500 allowance'.", "Belum ada rekod. Tambah elaun dulu, cth 'dapat RM500 elaun'."), "check_balance")
        br = periods.burn_rate(c, uid, today)
        parts = [L(lang, f"💰 Balance: {rm(bal)}. This period: income {rm(st['income'])}, spent {rm(st['spent'])}.", f"💰 Baki: {rm(bal)}. Tempoh ini: pendapatan {rm(st['income'])}, belanja {rm(st['spent'])}.")]
        if bal > 0:
            parts.append(L(lang, f"About {rm(br['safe_daily_limit'])}/day for the next {br['days_remaining']} days until your allowance.", f"Lebih kurang {rm(br['safe_daily_limit'])}/hari untuk {br['days_remaining']} hari lagi sehingga elaun."))
        else:
            parts.append(L(lang, "You're out of money for now. Ask me about support options if you need.", "Duit dah habis buat masa ni. Tanya saya pilihan bantuan jika perlu."))
        if st["total_limit"]:
            parts.append(L(lang, f"Budget used: {st['utilisation_pct']}% of {rm(st['total_limit'])}.", f"Bajet digunakan: {st['utilisation_pct']}% daripada {rm(st['total_limit'])}."))
        return _reply("\n".join(parts), "check_balance")

    def _h_safe_daily(self, c, user, text, today, lang, ctx, conf):
        br = periods.burn_rate(c, user["id"], today)
        if br["balance"] <= 0:
            return _reply(L(lang, f"Your balance is {rm(br['balance'])}, so there is no safe daily amount right now. {br['days_remaining']} days until your next allowance ({br['next_allowance_date']}).",
                            f"Baki kamu {rm(br['balance'])}, jadi tiada had harian selamat sekarang. {br['days_remaining']} hari lagi ke elaun ({br['next_allowance_date']})."), "safe_daily")
        lines = [L(lang, f"📅 {rm(br['balance'])} ÷ {br['days_remaining']} days (next allowance {br['next_allowance_date']}) = safe daily limit {rm(br['safe_daily_limit'])}.",
                   f"📅 {rm(br['balance'])} ÷ {br['days_remaining']} hari (elaun seterusnya {br['next_allowance_date']}) = had harian selamat {rm(br['safe_daily_limit'])}.")]
        if br["avg_daily_spending"] is not None:
            word = {"over": L(lang, "ABOVE", "MELEBIHI"), "under": L(lang, "below", "bawah"), "on_track": L(lang, "right on", "tepat pada")}.get(br["status"], "")
            lines.append(L(lang, f"Your recent average is {rm(br['avg_daily_spending'])}/day ({br['avg_window_days']} days), which is {word} the safe limit.",
                           f"Purata terkini kamu {rm(br['avg_daily_spending'])}/hari ({br['avg_window_days']} hari), {word} had selamat."))
        lines.append(L(lang, f"Left to spend today: {rm(br['left_today'])}.", f"Baki boleh dibelanja hari ini: {rm(br['left_today'])}."))
        return _reply("\n".join(lines), "safe_daily")

    def _h_afford_check(self, c, user, text, today, lang, ctx, conf):
        amount = entities.parse_amount(text)
        if amount is None:
            return self._ask(c, user, "afford_check", {}, "amount", L(lang, "How much would you like to spend?", "Berapa yang kamu nak belanja?"), conf)
        a = periods.afford(c, user["id"], amount, today)
        if a["verdict"] == "no":
            msg = L(lang, f"❌ Not really: spending {rm(amount)} would leave you with {rm(a['balance_after'])}.", f"❌ Tak mampu: belanja {rm(amount)} akan tinggal {rm(a['balance_after'])}.")
        elif a["verdict"] == "yes":
            msg = L(lang, f"✅ Yes. {rm(amount)} fits today's safe limit ({rm(a['safe_daily_limit'])}; spent so far {rm(a['spent_today'])}). You'd still have {rm(a['balance_after'])}.",
                    f"✅ Boleh. {rm(amount)} muat dalam had selamat hari ni ({rm(a['safe_daily_limit'])}; dah belanja {rm(a['spent_today'])}). Baki {rm(a['balance_after'])}.")
        else:
            msg = L(lang, f"⚠️ You can afford it, but it's above today's safe limit of {rm(a['safe_daily_limit'])}. Afterwards your safe daily limit drops to {rm(a['new_safe_daily_limit'])} for {a['days_remaining']} days.",
                    f"⚠️ Mampu, tapi melebihi had selamat hari ni {rm(a['safe_daily_limit'])}. Selepas itu had harian jadi {rm(a['new_safe_daily_limit'])} untuk {a['days_remaining']} hari.")
        return _reply(msg, "afford_check", entities={"amount": amount})

    # ============================================================ history / summary / forecast / advice
    def _h_history(self, c, user, text, today, lang, ctx, conf):
        cat = entities.parse_category(text)
        period = entities.parse_period(text)
        low = text.lower()
        d_from = d_to = None
        if re.search(r"\b(yesterday|semalam)\b", low):
            d_from = d_to = (today - timedelta(days=1)).isoformat()
        elif period == "week":
            d_from = analytics.week_start(today).isoformat()
        mn = re.search(r"\b(?:last|latest|recent|terakhir|terbaru)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:last|latest|terakhir|terbaru)\b", low)
        lim = min(int(next(g for g in mn.groups() if g)), 20) if mn else 8
        rows, n, total = ledger.list_transactions(c, user["id"], category=cat, date_from=d_from, date_to=d_to, limit=lim)
        if not rows:
            return _reply(L(lang, "No matching transactions found.", "Tiada transaksi dijumpai."), "history")
        lines = [L(lang, f"🧾 Latest {len(rows)} of {n} matching transactions (total {rm(total)}):", f"🧾 {len(rows)} terbaru daripada {n} transaksi (jumlah {rm(total)}):")]
        lines += [f"• {r['date']} · {r['category']} · {(r['merchant'] or r['description'] or '')[:28]} · {rm(r['amount'])}" for r in rows]
        return _reply("\n".join(lines), "history", items=rows)

    def _h_summary(self, c, user, text, today, lang, ctx, conf):
        period = entities.parse_period(text)
        p = periods.get_profile(c, user["id"])
        if period == "week":
            start, label = analytics.week_start(today), L(lang, "this week", "minggu ni")
        elif period == "today":
            start, label = today, L(lang, "today", "hari ini")
        else:
            start, label = periods.period_bounds(today, p["period_start_day"])[0], L(lang, "this period", "tempoh ni")
        income, spent, by_cat = ledger.totals(c, user["id"], start, today)
        if not by_cat:
            return _reply(L(lang, f"No expenses recorded {label}.", f"Tiada belanja direkodkan {label}."), "summary")
        cat = entities.parse_category(text)
        if cat:
            v = by_cat.get(cat, 0.0)
            share = f" ({v / spent * 100:.0f}% of your spending)" if spent else ""
            share_bm = f" ({v / spent * 100:.0f}% daripada belanja awak)" if spent else ""
            return _reply(L(lang, f"📊 {cat.title()} {label}: {rm(v)}{share}. Total spending: {rm(spent)}.",
                            f"📊 {cat.title()} {label}: {rm(v)}{share_bm}. Jumlah belanja: {rm(spent)}."), "summary")
        lines = [L(lang, f"📊 Spending {label}: {rm(spent)}", f"📊 Belanja {label}: {rm(spent)}")]
        lines += [f"• {k}: {rm(v)} ({v / spent * 100:.0f}%)" for k, v in sorted(by_cat.items(), key=lambda kv: -kv[1])[:6]]
        if income:
            lines.append(L(lang, f"Income {label}: {rm(income)}", f"Pendapatan {label}: {rm(income)}"))
        return _reply("\n".join(lines), "summary")

    def _h_forecast(self, c, user, text, today, lang, ctx, conf):
        fc = analytics.forecast(c, user["id"], today)
        if not fc["enough_data"]:
            return _reply(L(lang, f"I can't estimate yet: {fc['reason']} Keep logging and ask again!", f"Belum boleh anggar: perlu rekod belanja sekurang-kurangnya {analytics.MIN_SPEND_DAYS} hari. Teruskan catat!"), "forecast")
        lvl = analytics.risk_level(fc)
        icon = {"low": "🟢", "medium": "🟡", "high": "🔴"}.get(lvl, "⚪")
        lines = [L(lang, f"{icon} Estimate ({lvl} risk): at about {rm(fc['daily_rate'])}/day you'd spend roughly {rm(fc['projected_spend'])} more before your allowance on {fc['next_allowance_date']}.",
                   f"{icon} Anggaran (risiko {lvl}): dengan ~{rm(fc['daily_rate'])}/hari, kamu belanja lebih kurang {rm(fc['projected_spend'])} lagi sebelum elaun pada {fc['next_allowance_date']}."),
                 L(lang, f"Estimated balance then: {rm(fc['projected_balance_at_allowance'])} (range {rm(fc['worst_case'])} to {rm(fc['best_case'])}). This is an estimate, not a guarantee.",
                   f"Anggaran baki ketika itu: {rm(fc['projected_balance_at_allowance'])} (julat {rm(fc['worst_case'])} hingga {rm(fc['best_case'])}). Ini anggaran sahaja.")]
        if fc["run_out_date"]:
            lines.append(L(lang, f"⏳ At this pace money may run out around {fc['run_out_date']}.", f"⏳ Dengan kadar ni duit mungkin habis sekitar {fc['run_out_date']}."))
        return _reply("\n".join(lines), "forecast")

    def _h_advice(self, c, user, text, today, lang, ctx, conf):
        """Any advice request gets the full review: where the month stands + numbered actions with estimated savings."""
        res = self._h_monthly_advice(c, user, text, today, lang, ctx, conf)
        res["intent"] = "advice"
        return res

    def _h_monthly_advice(self, c, user, text, today, lang, ctx, conf):
        style = advice_text.detect_style(text, lang)
        d = insights.build(c, user["id"], today, "monthly", "mid")
        from app.ml import bandit
        return _reply(advice_text.chat_render(d, style, bandit.ranker(c, user["id"])), "monthly_advice", conf, source="insights_rules", quick=advice_text.QUICK[style], style=style)

    def _h_reduce_spending(self, c, user, text, today, lang, ctx, conf):
        cat = entities.parse_category(text)
        if not cat:
            _, _, by_cat = ledger.totals(c, user["id"], today - timedelta(days=29), today)
            cat = max(by_cat, key=by_cat.get) if by_cat else "food"
        tip = TIPS.get(cat, TIPS["other"])[1 if lang == "bm" else 0]
        lines = [L(lang, f"🎯 To reduce {cat} spending:", f"🎯 Untuk kurangkan belanja {cat}:"), f"• {tip}"]
        sug = [s for s in analytics.saving_suggestions(c, user["id"], today) if s["category"] == cat]
        for s in sug:
            lines.append(f"• {s['text']}")
        w = analytics.what_if_category(c, user["id"], today, cat, percent=20)
        if w:
            lines.append(L(lang, f"• Cutting {cat} by 20% would save about {rm(w['monthly_saving'])} a month (based on your last 30 days).", f"• Mengurangkan {cat} 20% jimat lebih kurang {rm(w['monthly_saving'])} sebulan (berdasarkan 30 hari lepas)."))
        else:
            lines.append(L(lang, f"• I need some {cat} transactions in the last 30 days to estimate savings.", f"• Saya perlukan transaksi {cat} dalam 30 hari lepas untuk anggar jimat."))
        return _reply("\n".join(lines), "reduce_spending")

    # ============================================================ goals / what-if / split
    def _h_set_goal(self, c, user, text, today, lang, ctx, conf):
        target = entities.parse_amount(text)
        if target is None or target <= 0:
            return _reply(L(lang, "How much do you want to save? e.g. 'save RM2000 for a laptop in 6 months'.", "Berapa nak simpan? cth 'simpan RM2000 untuk laptop dalam 6 bulan'."), "set_goal")
        months = entities.parse_months(text) or 6
        name = entities.parse_goal_name(text) or "goal"
        c.execute("INSERT INTO goals(user_id,name,target,months,created_at) VALUES(?,?,?,?,?)", (user["id"], name, target, months, dbm.now_iso()))
        dbm.audit(c, user["id"], "create", "goal", None, after={"name": name, "target": target, "months": months}, ip=ctx.get("ip"))
        need = target / months
        return _reply(L(lang, f"🎯 Goal '{name}': {rm(target)} in {months} months → save {rm(need)} per month.", f"🎯 Matlamat '{name}': {rm(target)} dalam {months} bulan → simpan {rm(need)} sebulan."), "set_goal")

    def _h_save_projection(self, c, user, text, today, lang, ctx, conf):
        amt = entities.parse_amount(text)
        if not amt or amt <= 0:
            return _reply(L(lang, "How much can you save each month? e.g. 'save RM200 a month, how much will I have?'", "Berapa boleh simpan sebulan? cth 'simpan RM200 sebulan dapat berapa?'"), "save_projection")
        weekly = bool(re.search(r"seminggu|a week|per week|weekly", text.lower()))
        per_month = amt * 52 / 12 if weekly else amt
        rows = [(m, per_month * m) for m in (3, 6, 12)]
        lines = [L(lang, f"💰 Saving {rm(amt)} a {'week' if weekly else 'month'}, you'd have:", f"💰 Kalau simpan {rm(amt)} {'seminggu' if weekly else 'sebulan'}, awak akan ada:")]
        lines += [L(lang, f"• {m} months: {rm(v)}", f"• {m} bulan: {rm(v)}") for m, v in rows]
        return _reply("\n".join(lines), "save_projection")

    def _h_what_if(self, c, user, text, today, lang, ctx, conf):
        cat = entities.parse_category(text) or "food"
        pct = entities.parse_percent(text)
        times = None if pct else entities.parse_times_per_week(text)
        if not pct and not times:
            return _reply(L(lang, "Tell me how: 'what if I cut food by 20%' or 'skip grab 2 times a week'.", "Bagitahu caranya: 'kalau kurangkan food 20%' atau 'skip grab 2 kali seminggu'."), "what_if")
        w = analytics.what_if_category(c, user["id"], today, cat, pct, times)
        if not w:
            return _reply(L(lang, f"I don't have {cat} spending in the last 30 days to simulate.", f"Tiada belanja {cat} dalam 30 hari lepas untuk disimulasi."), "what_if")
        how = L(lang, f"cut {cat} by {pct}%", f"kurangkan {cat} {pct}%") if pct else L(lang, f"skip {cat} {times}× a week", f"skip {cat} {times}× seminggu")
        return _reply(L(lang, f"🧮 If you {how}, you'd save about {rm(w['monthly_saving'])} per month ({rm(w['monthly_saving'] * 12)} a year). Estimate from your last 30 days.",
                        f"🧮 Kalau kamu {how}, jimat lebih kurang {rm(w['monthly_saving'])} sebulan ({rm(w['monthly_saving'] * 12)} setahun). Anggaran daripada 30 hari lepas."), "what_if")

    def _h_split_bill(self, c, user, text, today, lang, ctx, conf):
        amount, people = entities.parse_amount(text), entities.parse_people(text)
        if amount is None or not people or people < 1:
            return _reply(L(lang, "Try: 'split RM60 with 3 friends'. For ongoing shared costs use the Shared Expenses page.", "Cuba: 'split RM60 dengan 3 kawan'. Untuk kos berterusan guna halaman Shared Expenses."), "split_bill")
        each = round(amount / (people + 1), 2)
        cat = entities.parse_category(text) or "food"
        if re.search(r"\b(bil|bill)\b", text.lower()) and cat == "utilities" and not re.search(r"wifi|internet|air|elektrik|electric|water|phone|telco|sewa|rent", text.lower()):
            cat = "food"  # 'bahagi bil' = split the restaurant bill
        payload = {"kind": "expense", "amount": each, "category": cat, "merchant": None, "date": today.isoformat(), "description": f"my share of {rm(amount)} bill", "source": "chat"}
        summary = self._summary_text(payload, lang)
        pid = self._new_pending(c, user["id"], "txn", payload, summary)
        return _reply(L(lang, f"🍽️ {rm(amount)} split between you + {people} others = {rm(each)} each.\nLog your share?\n{summary}\n(yes/no)", f"🍽️ {rm(amount)} dibahagi kamu + {people} orang = {rm(each)} seorang.\nCatat bahagian kamu?\n{summary}\n(ya/tak)"),
                      "split_bill", decision="confirm", source="confirmation", quick=["yes", "no"] if lang == "en" else ["ya", "tak"],
                      confirmation={"pending_id": pid, "summary": summary, "txn": payload})

    # ============================================================ places / aid / reminders
    def _h_find_food(self, c, user, text, today, lang, ctx, conf):
        br = periods.burn_rate(c, user["id"], today)
        per_meal = round(br["safe_daily_limit"] / 3, 2) if br["balance"] > 0 else 0
        head = L(lang, f"🍜 Your safe daily limit works out to about {rm(per_meal)} per meal." if per_meal else "🍜 Your balance is tight. Go for the cheapest options (nasi campur, economy rice).",
                 f"🍜 Had harian awak lebih kurang {rm(per_meal)} sehidangan." if per_meal else "🍜 Baki ketat, pilih yang paling murah (nasi campur, nasi ekonomi).")
        head += L(lang, "\nTip: cafeteria and mamak meals are cheapest. Cook or tapau a few days a week.", "\nTip: makan di kafeteria atau mamak lebih murah. Masak atau tapau beberapa hari seminggu.")
        return _reply(head, "find_food")

    def _h_aid_help(self, c, user, text, today, lang, ctx, conf):
        opts = "\n".join(f"• {o['name']}: {o['note_bm' if lang == 'bm' else 'note_en']}" for o in knowledge.AID_OPTIONS)
        return _reply(L(lang, "I'm sorry things are tight. Here are places students can ask for support (check eligibility with each):", "Saya faham keadaan ketat. Ini tempat pelajar boleh minta bantuan (semak syarat setiap satu):")
                      + "\n" + opts + L(lang, "\nI can also work out a safe daily limit to stretch what you have: ask 'safe daily limit'.", "\nSaya juga boleh kira had harian selamat: tanya 'had belanja harian'."), "aid_help")

    def _h_reminder(self, c, user, text, today, lang, ctx, conf):
        title = re.sub(r"(?i)\b(remind me to|remind me about|remind me|set (a )?reminder( for)?|reminder|tolong ingatkan|ingatkan aku|ingatkan|jangan lupa|add reminder)\b", " ", text)
        title = re.sub(r"(?i)\b(on|pada|tomorrow|esok|lusa|next week|minggu depan|\d{1,2}\s*[a-z]{3,9}|\d{1,2}/\d{1,2}(/\d{2,4})?)\b", " ", title)
        title = re.sub(r"\s+", " ", title).strip(" .,") or "Payment reminder"
        d = entities.parse_future_date(text, today)
        slots = {"title": title[:60], "amount": entities.parse_amount(re.sub(r"\d{1,2}\s*[a-z]{3,9}", " ", text)), "date": d.isoformat() if d else ""}
        return self._finish_reminder(c, user, slots, today, lang)

    def _finish_reminder(self, c, user, slots, today, lang):
        if not slots.get("date"):
            return self._ask(c, user, "reminder", slots, "date", L(lang, "What date? (e.g. 15 Dec or tomorrow)", "Tarikh bila? (cth 15 Dis atau esok)"))
        c.execute("INSERT INTO reminders(user_id,title,due_date,amount) VALUES(?,?,?,?)", (user["id"], slots["title"], slots["date"], slots.get("amount")))
        return _reply(L(lang, f"⏰ Reminder set: {slots['title']} on {slots['date']}. Download the .ics to get a calendar alert the day before.", f"⏰ Peringatan disimpan: {slots['title']} pada {slots['date']}. Muat turun .ics untuk notifikasi kalendar."),
                      "reminder", refresh=True, link="/api/reminders.ics", link_label="Add to calendar (.ics)")

    # ============================================================ debts / IOUs (never change the ledger balance)
    def _debt_rows(self, c, uid, person=None, direction=None):
        q, a = "SELECT * FROM debts WHERE user_id=? AND settled_at IS NULL", [uid]
        if person:
            q, a = q + " AND lower(person)=lower(?)", a + [person]
        if direction:
            q, a = q + " AND direction=?", a + [direction]
        return c.execute(q + " ORDER BY id", a).fetchall()

    def _debt_totals(self, c, uid, lang):
        rows = self._debt_rows(c, uid)
        owe = sum(r["amount"] - r["paid"] for r in rows if r["direction"] == "owe")
        owed = sum(r["amount"] - r["paid"] for r in rows if r["direction"] == "owed")
        return L(lang, f"You owe {rm(owe)} in total; others owe you {rm(owed)}.", f"Jumlah hutang kamu {rm(owe)}; orang hutang kamu {rm(owed)}.")

    def _h_debt_ask(self, c, user, text, today, lang, ctx, conf):
        d = debt_nlu.parse(text) or {}
        if d.get("person") and not d.get("amount"):
            return _reply(L(lang, f"How much is it with {d['person']}? e.g. 'I owe {d['person']} RM20'.", f"Berapa hutang dengan {d['person']}? cth 'aku hutang {d['person']} RM20'."), "debt_ask", decision="clarify")
        return _reply(L(lang, "Who is it with? Say it like 'I owe Ali RM20' or 'Ali owes me RM20'. (Nothing was saved.)",
                        "Dengan siapa? Cuba macam 'aku hutang Ali RM20' atau 'Ali hutang aku RM20'. (Tiada apa disimpan.)"), "debt_ask", decision="clarify")

    def _h_add_debt(self, c, user, text, today, lang, ctx, conf):
        d = debt_nlu.parse(text)
        if not d or d.get("intent") != "add_debt":
            return self._h_debt_ask(c, user, text, today, lang, ctx, conf)
        if d["amount"] > 100000:
            return _reply(L(lang, "That amount looks too large; please check it.", "Jumlah ni nampak terlalu besar; sila semak."), "add_debt", decision="reject", source="validation")
        c.execute("INSERT INTO debts(user_id,person,direction,amount,created_at) VALUES(?,?,?,?,?)", (user["id"], d["person"], d["direction"], round(d["amount"], 2), today.isoformat()))
        if d["direction"] == "owe":
            msg = L(lang, f"📝 Noted: you owe {d['person']} {rm(d['amount'])}.", f"📝 Dicatat: kamu hutang {d['person']} {rm(d['amount'])}.")
        else:
            msg = L(lang, f"📝 Noted: {d['person']} owes you {rm(d['amount'])}.", f"📝 Dicatat: {d['person']} hutang kamu {rm(d['amount'])}.")
        note = L(lang, " Your balance changes only when it is settled. Say 'padam hutang' to undo.", " Baki berubah bila dilangsaikan. Taip 'padam hutang' untuk batal.")
        return _reply(msg + " " + self._debt_totals(c, user["id"], lang) + note, "add_debt")

    def _h_list_debts(self, c, user, text, today, lang, ctx, conf):
        rows = self._debt_rows(c, user["id"])
        if not rows:
            return _reply(L(lang, "No open debts 🎉", "Tiada hutang tertunggak 🎉"), "list_debts")
        lines = []
        for r in rows:
            left = r["amount"] - r["paid"]
            lines.append(f"• {r['person']}: " + (L(lang, f"you owe {rm(left)}", f"kamu hutang {rm(left)}") if r["direction"] == "owe" else L(lang, f"owes you {rm(left)}", f"hutang kamu {rm(left)}"))
                         + f" ({r['created_at']})")
        return _reply("\n".join(lines) + "\n" + self._debt_totals(c, user["id"], lang), "list_debts")

    def _h_settle_debt(self, c, user, text, today, lang, ctx, conf):
        d = debt_nlu.parse(text)
        if not d or d.get("intent") != "settle_debt":
            return self._h_debt_ask(c, user, text, today, lang, ctx, conf)
        rows = self._debt_rows(c, user["id"], d["person"], d["direction"])
        if not rows:
            return _reply(L(lang, f"I have no open debt recorded with {d['person']} in that direction.", f"Tiada hutang direkod dengan {d['person']} dalam arah tu."), "settle_debt", decision="reject", source="validation")
        left_total = round(sum(r["amount"] - r["paid"] for r in rows), 2)
        pay = left_total if d["amount"] is None else min(d["amount"], left_total)
        paid_out = d["direction"] == "owe"   # you paid them -> expense; they paid you -> income
        slots = {"amount": round(pay, 2), "category": "other" if paid_out else "income", "merchant": d["person"] if paid_out else None,
                 "date": today.isoformat(),
                 "description": (f"Debt repayment to {d['person']}" if paid_out else f"Repayment from {d['person']}")}
        return self._finish_txn(c, user, "add_expense" if paid_out else "add_income", slots, today, lang, ctx, conf,
                                debt={"person": d["person"], "direction": d["direction"]})

    def _h_undo_debt(self, c, user, text, today, lang, ctx, conf):
        r = c.execute("SELECT * FROM debts WHERE user_id=? ORDER BY id DESC LIMIT 1", (user["id"],)).fetchone()
        if not r:
            return _reply(L(lang, "No debt entries to remove.", "Tiada entri hutang untuk dipadam."), "undo_debt")
        c.execute("DELETE FROM debts WHERE id=?", (r["id"],))
        return _reply(L(lang, f"↩️ Removed debt entry: {r['person']} {rm(r['amount'])}.", f"↩️ Entri hutang dipadam: {r['person']} {rm(r['amount'])}."), "undo_debt")

    # ============================================================ chit-chat
    def _h_greet(self, c, user, text, today, lang, ctx, conf):
        p = periods.get_profile(c, user["id"])
        return _reply(L(lang, f"Hi {p['display_name']}! 👋 Tell me what you spent, or ask about your balance.", f"Hai {p['display_name']}! 👋 Bagitahu apa kamu belanja, atau tanya baki."), "greet", quick=self._menu(lang))

    def _h_help(self, c, user, text, today, lang, ctx, conf):
        return _reply(L(lang,
            "I can:\n• log spending/income ('I spent RM12 on nasi ayam', 'saya dapat elaun RM500')\n• show balance, history and summaries\n• tell you your safe daily limit and whether you can afford something\n• set budget limits (I warn you at 80% and 100%)\n• estimate your balance at the next allowance\n• coach you to spend less, what-if savings, goals, split bills\n• record debts ('I owe Ali RM20', 'Ali hutang aku RM10', 'hutang' to list)\n• find cheap food nearby and set reminders\nEnglish, BM and Manglish all work. You can also use the 🎤 button.",
            "Saya boleh:\n• catat belanja/pendapatan ('belanja RM12 nasi ayam', 'saya dapat elaun RM500')\n• tunjuk baki, sejarah dan ringkasan\n• beritahu had belanja harian dan sama ada kamu mampu\n• tetapkan had bajet (amaran pada 80% dan 100%)\n• anggar baki pada elaun seterusnya\n• coaching jimat, simulasi, matlamat, bahagi bil\n• catat hutang ('aku hutang Ali RM20', 'Ali hutang aku RM10', 'hutang' untuk senarai)\n• cari makan murah dan set peringatan\nEnglish, BM dan Manglish semua boleh. Boleh guna butang 🎤 juga."), "help", quick=self._menu(lang))

    def _h_faq(self, c, user, text, today, lang, ctx, conf):
        if advice_text.is_off_topic(text):
            return self._open_domain(c, user, text, today, lang, conf, "model")
        if llm.available():   # grounded RAG answer first; the stored FAQ answer is the fallback
            rag_res = rag.answer(text, lang)
            if rag_res:
                return _reply(rag_res["reply"], "faq", source="rag", sources=rag_res["sources"])
        ans, _ = knowledge.faq_index().answer(text, lang)
        if not ans:  # not a money/FAQ question after all ('what is recursion?'): friendly out-of-scope reply, not a dead end
            return self._open_domain(c, user, text, today, lang, conf, "faq")
        return _reply(ans or L(lang, "I don't have an answer for that yet. Try asking about budgeting, saving or emergency funds.", "Saya belum ada jawapan. Cuba tanya pasal bajet, simpanan atau dana kecemasan."), "faq", source="faq_retrieval")

    def _h_out_of_scope(self, c, user, text, today, lang, ctx, conf):
        return self._open_domain(c, user, text, today, lang, conf, "model")
