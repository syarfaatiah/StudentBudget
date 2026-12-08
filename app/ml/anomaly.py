"""Feature 8 - receipt/expense anomaly checks that sit on top of the existing Isolation Forest.

Checks (each returns a plain-language warning, never blocks saving):
  duplicate   same merchant + same amount within 1 day (double-scan / double-entry)
  amount      far above the usual amount for that merchant or category (robust z-score on the user's own history)
  ocr_total   chosen total is smaller than another amount printed on the receipt (OCR may have picked a line item)
  date        receipt date in the future or older than 60 days"""
import re
from datetime import date, timedelta

from app.services import analytics

_AMT = re.compile(r"(?<!\d)(\d{1,5}[.,]\d{2})(?!\d)")


def amounts_in(text):
    out = []
    for m in _AMT.findall(text or ""):
        try:
            out.append(float(m.replace(",", ".")))
        except ValueError:
            pass
    return out


def check(c, uid, merchant, amount, category, d, today, ocr_text=None, exclude_id=None):
    w = []
    if amount is None:
        return w
    if merchant:
        q = "SELECT id FROM transactions WHERE user_id=? AND lower(coalesce(merchant,''))=lower(?) AND ABS(amount-?)<0.005 AND date BETWEEN ? AND ?"
        args = [uid, merchant, amount, (d - timedelta(days=1)).isoformat(), (d + timedelta(days=1)).isoformat()]
        if exclude_id:
            q += " AND id<>?"; args.append(exclude_id)
        if c.execute(q, args).fetchone():
            w.append({"type": "duplicate", "text": f"You already logged RM{amount:.2f} at {merchant} around this date. Is this a double entry?"})
    hit = analytics.check_new_expense(c, uid, category, amount, today) if category else None
    if hit:
        w.append({"type": "amount", "text": f"RM{amount:.2f} is about {hit['times']}x your usual {category} spend (RM{hit['usual']:.2f}). Please double-check."})
    if ocr_text:
        nums = amounts_in(ocr_text)
        if nums and amount + 0.005 < max(nums) * 0.999:
            w.append({"type": "ocr_total", "text": f"The receipt also shows RM{max(nums):.2f}, which is higher than the total I picked (RM{amount:.2f}). Check which one is the final total."})
    if d:
        if d > today:
            w.append({"type": "date", "text": "This receipt date is in the future."})
        elif d < today - timedelta(days=60):
            w.append({"type": "date", "text": "This receipt is more than 60 days old."})
    return w
