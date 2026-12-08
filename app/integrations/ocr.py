"""Receipt OCR (Tesseract via pytesseract) and receipt-text parsing.

OCR engine is OPTIONAL: install the Tesseract program (Windows installer: https://github.com/UB-Mannheim/tesseract/wiki)
and `pip install pytesseract pillow`. If TESSERACT_CMD is set (e.g. C:\\Program Files\\Tesseract-OCR\\tesseract.exe) it is used.
Without an engine the app still works: the receipt page accepts pasted receipt text and runs the same parser.
"""
import os
import re
from datetime import date

from app.nlu import entities

TOTAL_KEYWORDS = re.compile(r"(grand\s*total|net\s*total|nett?\s*total|total\s*(?:amount|due|payable|rm|\(rm\))?|jumlah(?:\s*bayaran)?|amount\s*due|amt\s*due|bayaran)", re.I)
EXCLUDE_LINE = re.compile(r"(sub\s*-?\s*total|change|baki|tunai|cash|tender|rounding|gst|sst|tax|cukai|discount|diskaun|points|mata)", re.I)
MONEY = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})*[.,]\d{2}|\d+[.,]\d{2})(?!\d)")
DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b"), "dmy"),
    (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2})\b"), "dmy2"),
    (re.compile(r"\b(\d{1,2})\s*([A-Za-z]{3,9})\s*,?\s*(\d{4})\b"), "dmony"),
]
SKIP_MERCHANT_LINE = re.compile(r"(tel|phone|fax|gst|sst|tax|invoice|receipt|resit|no\.|reg|www|http|@|cashier|kasir|table|date|tarikh|time|masa)", re.I)


class OcrUnavailable(RuntimeError):
    pass


def ocr_available():
    try:
        import pytesseract  # type: ignore
        cmd = os.environ.get("TESSERACT_CMD")
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def ocr_image_file(path):
    """Return (text, engine_name). Raises OcrUnavailable when Tesseract is not installed."""
    if not ocr_available():
        raise OcrUnavailable("Tesseract OCR is not installed on this server.")
    import pytesseract  # type: ignore
    from PIL import Image, ImageOps  # type: ignore

    img = Image.open(path)
    img = ImageOps.exif_transpose(img).convert("L")
    if min(img.size) < 900:  # small phone crops OCR much better when upscaled
        f = 900 / min(img.size)
        img = img.resize((int(img.width * f), int(img.height * f)))
    img = ImageOps.autocontrast(img)
    text = pytesseract.image_to_string(img, config="--psm 6")
    return text, "tesseract"


def _num(s):
    s = s.replace(",", ".") if re.search(r",\d{2}$", s) and "." not in s else s.replace(",", "")
    return float(s)


def parse_total(text):
    """(total, how). Prefers a 'TOTAL'-style line, ignoring subtotal/change/cash lines; falls back to the largest amount."""
    best = None
    for line in text.splitlines():
        if TOTAL_KEYWORDS.search(line) and not EXCLUDE_LINE.search(line):
            amts = MONEY.findall(line)
            if amts:
                best = _num(amts[-1])
    if best is not None:
        return best, "keyword"
    amts = [_num(a) for a in MONEY.findall(text)]
    return (max(amts), "max_amount") if amts else (None, None)


def parse_date(text, today=None):
    today = today or date.today()
    for pat, kind in DATE_PATTERNS:
        for m in pat.finditer(text):
            try:
                if kind == "ymd":
                    d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                elif kind == "dmy":
                    d = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))  # Malaysian receipts are day-first
                elif kind == "dmy2":
                    d = date(2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)))
                else:
                    mon = entities.MONTHS.get(m.group(2).lower())
                    if not mon:
                        continue
                    d = date(int(m.group(3)), mon, int(m.group(1)))
            except ValueError:
                continue
            if d <= today and (today - d).days <= 366:
                return d
    return None


def parse_merchant(text):
    known = entities.parse_merchant(text)
    if known:
        return known, True
    for line in text.splitlines()[:8]:
        l = line.strip(" *-=_#")
        letters = sum(ch.isalpha() for ch in l)
        if len(l) >= 3 and letters >= 3 and letters / len(l) > 0.5 and not SKIP_MERCHANT_LINE.search(l):
            return l[:50], False
    return None, False


def parse_receipt_text(text, today=None, correction_lookup=None):
    """Extract merchant / date / total / category suggestion + a confidence score in [0, 1].

    correction_lookup(merchant) -> category|None lets the caller inject the student's remembered corrections.
    """
    total, how = parse_total(text)
    d = parse_date(text, today)
    merchant, known = parse_merchant(text)
    category, why = None, None
    if merchant and correction_lookup:
        category = correction_lookup(merchant)
        why = "your previous correction" if category else None
    if not category and merchant:
        category = entities.merchant_category(merchant)
        why = "known merchant" if category else None
    if not category:
        category = entities.parse_category(text)
        why = "keywords on the receipt" if category else None
    conf = 0.0
    conf += 0.40 if how == "keyword" else 0.20 if how == "max_amount" else 0
    conf += 0.20 if known else 0.10 if merchant else 0
    conf += 0.15 if d else 0
    conf += 0.25 if why in ("your previous correction", "known merchant") else 0.12 if category else 0
    return {"merchant": merchant, "date": d.isoformat() if d else None, "total": total, "total_method": how,
            "category": category or "other", "category_reason": why or "no clue found", "confidence": round(min(conf, 0.98), 2)}
