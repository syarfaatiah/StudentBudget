"""Receipt scanning workflow: upload -> OCR -> parse -> student reviews/corrects -> confirm -> ledger.

Nothing is saved to the ledger until the student confirms (and may edit) the extracted fields.
"""
import uuid
from datetime import date
from pathlib import Path

from app import config
from app import db as dbm
from app.integrations import ocr
from app.services import ledger

ALLOWED_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


class ReceiptError(ValueError):
    pass


def _lookup(c, uid):
    return lambda merchant: ledger.recall_category(c, uid, merchant)


def _store(c, uid, path, engine, text, parsed, today=None):
    cur = c.execute(
        "INSERT INTO receipt_records(user_id,image_path,ocr_engine,ocr_text,merchant,receipt_date,total,category_suggested,confidence,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (uid, str(path) if path else None, engine, text, parsed["merchant"], parsed["date"], parsed["total"], parsed["category"], parsed["confidence"], dbm.now_iso()))
    rec = dbm.row_dict(c.execute("SELECT * FROM receipt_records WHERE id=?", (cur.lastrowid,)).fetchone())
    rec["category_reason"] = parsed["category_reason"]
    rec["total_method"] = parsed["total_method"]
    rec.pop("ocr_text", None)
    rec["warnings"] = _warnings(c, uid, rec, text, today)
    return rec


def _warnings(c, uid, rec, text, today):
    """ML/rule anomaly hints (duplicate, unusual amount, OCR total mismatch, odd date). Never blocks the flow."""
    try:
        from app.ml import anomaly
        d = date.fromisoformat(rec["receipt_date"]) if rec.get("receipt_date") else None
        return anomaly.check(c, uid, rec.get("merchant"), rec.get("total"), rec.get("category_suggested"), d, today or date.today(), text)
    except Exception:
        return []


def process_upload(c, uid, file_storage, today=None):
    """Validate + save the image, run OCR and parse. Returns the receipt record (dict)."""
    name = (file_storage.filename or "").lower()
    ext = Path(name).suffix
    if ext not in ALLOWED_EXT:
        raise ReceiptError("Please upload a PNG, JPG, WEBP or BMP image.")
    data = file_storage.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise ReceiptError("Image is too large (max 6 MB).")
    try:  # confirm it really is an image (not a renamed file)
        import io
        from PIL import Image
        Image.open(io.BytesIO(data)).verify()
    except Exception:
        raise ReceiptError("That file is not a valid image.")
    folder = config.UPLOAD_DIR / str(uid)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(data)
    try:
        text, engine = ocr.ocr_image_file(path)
    except ocr.OcrUnavailable:
        rec = _store(c, uid, path, "none", None, {"merchant": None, "date": None, "total": None, "category": "other", "confidence": 0.0,
                                                   "category_reason": "OCR not available", "total_method": None})
        rec["ocr_available"] = False
        return rec
    parsed = ocr.parse_receipt_text(text, today, _lookup(c, uid))
    rec = _store(c, uid, path, engine, text, parsed, today)
    rec["ocr_available"] = True
    rec["raw_text"] = text[:1500]
    return rec


def process_text(c, uid, text, today=None):
    """Fallback / local testing: parse receipt text typed or pasted by the student."""
    text = (text or "").strip()
    if len(text) < 5:
        raise ReceiptError("Paste the receipt text first.")
    parsed = ocr.parse_receipt_text(text[:5000], today, _lookup(c, uid))
    rec = _store(c, uid, None, "manual_text", text[:5000], parsed, today)
    rec["ocr_available"] = ocr.ocr_available()
    return rec


def confirm(c, uid, receipt_id, fields, ip=None, today=None):
    """Create the expense from the (possibly corrected) fields and remember the merchant -> category choice."""
    r = c.execute("SELECT * FROM receipt_records WHERE id=? AND user_id=?", (receipt_id, uid)).fetchone()
    if not r:
        raise LookupError("Receipt not found.")
    if r["status"] != "pending":
        raise ReceiptError("This receipt was already handled.")
    amount = ledger.validate_amount(fields.get("total", r["total"]))
    category = ledger.validate_category(fields.get("category", r["category_suggested"]))
    d = ledger.validate_date(fields.get("date") or r["receipt_date"] or (today or date.today()), today)
    merchant = (fields.get("merchant") or r["merchant"] or "").strip() or None
    tx = ledger.add_expense(c, uid, amount, category, f"receipt: {merchant}" if merchant else "receipt", merchant, d, source="receipt", ip=ip, today=today)
    c.execute("UPDATE receipt_records SET status='confirmed', transaction_id=?, total=?, category_suggested=?, merchant=?, receipt_date=? WHERE id=?",
              (tx["id"], amount, category, merchant, d.isoformat(), receipt_id))
    if merchant:
        ledger.remember_category(c, uid, merchant, category)  # next receipt from this merchant is pre-categorised
    dbm.audit(c, uid, "confirm", "receipt", receipt_id, after={"transaction_id": tx["id"], "category": category}, ip=ip)
    return tx


def discard(c, uid, receipt_id):
    cur = c.execute("UPDATE receipt_records SET status='discarded' WHERE id=? AND user_id=? AND status='pending'", (receipt_id, uid))
    if cur.rowcount == 0:
        raise LookupError("Receipt not found or already handled.")


def list_receipts(c, uid, limit=30):
    rows = c.execute("SELECT id,merchant,receipt_date,total,category_suggested,confidence,status,ocr_engine,transaction_id,created_at FROM receipt_records WHERE user_id=? ORDER BY id DESC LIMIT ?", (uid, limit)).fetchall()
    return [dict(r) for r in rows]
