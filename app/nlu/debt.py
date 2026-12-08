"""Rule-based parsing of debt / IOU messages (English, BM, Manglish).

Debts never touch the ledger balance (they are promises, not cash movements), so they are handled by
deterministic rules with a fixed high confidence instead of the intent model: no retraining needed.

parse(text) -> None or {"intent", "direction", "person", "amount"}
  direction 'owe'  = the user owes the person;  'owed' = the person owes the user.
  intents: add_debt | list_debts | settle_debt | undo_debt | debt_ask (looks like a debt but is incomplete)
"""
import re

from app.nlu import entities

_STOP = {"i", "me", "my", "we", "us", "you", "saya", "aku", "kami", "kita", "awak", "dia", "dengan", "kat", "pada", "dekat", "to", "from",
         "rm", "myr", "the", "a", "an", "back", "balik", "untuk", "for", "dah", "already", "duit", "wang", "money", "sebanyak", "of",
         "hutang", "debt", "debts", "owe", "owes", "have", "ada", "dari", "lagi", "pun", "tadi", "semalam", "yesterday", "today", "hari", "ni", "pinjaman", "ptptn", "loan", "kad", "card", "bil", "bill", "yuran"}
_DEBT_WORD = re.compile(r"\b(debts?|hutang|berhutang|owe|owes|iou)\b")
_NAME = r"(?P<p>[a-z][a-z'\-]{1,19})"

_LIST = re.compile(r"^(hutang|debts?|my debts?|list (of )?debts?|debt list|senarai hutang|hutang (saya|aku)|show (my )?debts?|tunjuk hutang|semak hutang|check (my )?debts?|"
                   r"siapa (yang )?hutang (saya|aku)|siapa aku hutang|who owes me|who do i owe|siapa (yang )?berhutang)\s*\??$")
_UNDO = re.compile(r"^(padam|delete|remove|undo|batal|buang)\s+(last\s+|terakhir\s+)?(debt|hutang)(\s+terakhir)?$")
_SETTLE = r"(bayar balik|paid back|pay back|repaid|repay|settle[d]?|langsai|selesai(?:kan)?|bayar hutang|paid off|pay off)"
_THEY_PAY = re.compile(rf"\b{_NAME}\s+(dah\s+|already\s+|baru\s+)?(bayar balik|paid me back|paid me|pay me back|pay me|repaid me|repaid|langsai|bayar hutang)\b")
_OWED = [
    re.compile(rf"\b{_NAME}\s+(hutang|berhutang|owes?)\s+(me|saya|aku|kami)\b"),
    re.compile(rf"\b(lent|lend|pinjamkan|pinjam kan)\s+(?:duit\s+|money\s+)?(?:to\s+|kat\s+|kepada\s+)?{_NAME}\b"),
    re.compile(rf"\b{_NAME}\s+(pinjam|borrowed|borrow)\b.*\b(aku|saya|me|kami)\b"),
]
_OWE = [
    re.compile(rf"\b(owe|owes)\s+{_NAME}\b"),
    re.compile(rf"\b(hutang|berhutang)\s+(?:duit\s+)?(?:dengan|kat|pada|dekat|dari|ke)?\s*{_NAME}\b"),
    re.compile(rf"\bborrowed\b.*\bfrom\s+{_NAME}\b"),
    re.compile(rf"\bpinjam\s+(?:duit\s+)?(?:dengan|kat|dari|daripada|pada)\s+{_NAME}\b"),
]
_AFTER_SETTLE = re.compile(rf"{_SETTLE}\s+(?:hutang\s+|debt\s+|duit\s+|money\s+)?(?:dengan\s+|kat\s+|pada\s+|to\s+|kepada\s+)?{_NAME}\b")
_I_PAID = re.compile(rf"\b(?:i|aku|saya)\s+(?:dah\s+|already\s+)?(?:paid|bayar|pay|repaid|langsai)\s+{_NAME}\s+(?:back|balik)\b")


def _ok(name):
    return name if name and name not in _STOP and not name.startswith("rm") else None


def _person(rx, t):
    for m in rx.finditer(t):
        n = _ok(m.group("p"))
        if n:
            return n
    return None


def _title(name, text):
    m = re.search(re.escape(name), text, re.I)
    return (m.group(0) if m else name).title()


def parse(text: str):
    t = re.sub(r"[?!.,]+$", "", text.lower().strip())
    t = re.sub(r"\s+", " ", t)
    if _LIST.match(t):
        return {"intent": "list_debts"}
    if _UNDO.match(t):
        return {"intent": "undo_debt"}
    amount = entities.parse_amount(t)
    has_debt_word = bool(_DEBT_WORD.search(t))
    person, direction, intent = None, None, None
    if not re.search(r"\b(bil|bill|yuran|fee|rent|sewa)\b", t):
        m = _THEY_PAY.search(t)
        if m and _ok(m.group("p")):
            person, direction, intent = m.group("p"), "owed", "settle_debt"
        else:
            m = _I_PAID.search(t) or _AFTER_SETTLE.search(t)
            if m and _ok(m.group("p")):
                person, direction, intent = m.group("p"), "owe", "settle_debt"
    if not intent:
        p = _person_first(_OWED, t)
        if p:
            person, direction, intent = p, "owed", "add_debt"
        else:
            p = _person_first(_OWE, t)
            if p:
                person, direction, intent = p, "owe", "add_debt"
    if intent == "settle_debt":
        return {"intent": intent, "direction": direction, "person": _title(person, text), "amount": amount}
    if intent == "add_debt" and amount:
        return {"intent": intent, "direction": direction, "person": _title(person, text), "amount": amount}
    if has_debt_word and (amount or intent):
        return {"intent": "debt_ask", "direction": direction, "person": _title(person, text) if person else None, "amount": amount}
    return None


def _person_first(rxs, t):
    for rx in rxs:
        p = _person(rx, t)
        if p:
            return p
    return None
