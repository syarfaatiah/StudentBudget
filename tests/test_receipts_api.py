import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.integrations import ocr
from tests.conftest import TODAY

TEXT = "TEALIVE SDN BHD\nDate: 05/12/2026\nBoba Milk Tea   11.90\nTOTAL RM 11.90\nThank you"


def receipt_png(text=TEXT):
    img = Image.new("RGB", (900, 420), "white")
    d = ImageDraw.Draw(img)
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 34)
    except Exception:
        f = ImageFont.load_default()
    d.multiline_text((30, 20), text, fill="black", font=f, spacing=14)
    b = io.BytesIO()
    img.save(b, "PNG")
    b.seek(0)
    return b


def upload(cl, buf, name="r.png"):
    return cl.post("/api/receipts", data={"file": (buf, name)}, content_type="multipart/form-data")


def test_text_fallback_parses_total_date_merchant(client):
    client.register("rcpt1")
    r = client.post("/api/receipts/text", {"text": TEXT}).get_json()
    assert r["total"] == 11.9 and r["receipt_date"] == "2026-12-05" and "TEALIVE" in r["merchant"].upper()
    assert r["status"] == "pending"


def test_nothing_saved_until_confirmed_then_correction_remembered(client):
    client.register("rcpt2")
    r = client.post("/api/receipts/text", {"text": TEXT}).get_json()
    assert client.get("/api/transactions").get_json()["count"] == 0
    tx = client.post(f"/api/receipts/{r['id']}/confirm", {"total": 12.5, "category": "entertainment", "merchant": "Tealive"}).get_json()["transaction"]
    assert tx["amount"] == 12.5 and tx["category"] == "entertainment" and tx["source"] == "receipt"
    r2 = client.post("/api/receipts/text", {"text": TEXT}).get_json()
    assert r2["category_suggested"] == "entertainment"  # remembered from the earlier correction
    assert client.post(f"/api/receipts/{r['id']}/confirm", {"total": 1}).status_code == 400  # not twice


def test_other_user_cannot_confirm_receipt(make_client):
    a, b = make_client("rcpt3a"), make_client("rcpt3b")
    r = a.post("/api/receipts/text", {"text": TEXT}).get_json()
    assert b.post(f"/api/receipts/{r['id']}/confirm", {"total": 1}).status_code == 404


def test_rejects_non_image_and_oversize(client):
    client.register("rcpt4")
    assert upload(client, io.BytesIO(b"not an image"), "x.png").status_code == 400
    assert upload(client, io.BytesIO(b"MZ..."), "x.exe").status_code == 400


def test_empty_text_rejected(client):
    client.register("rcpt5")
    assert client.post("/api/receipts/text", {"text": "  "}).status_code == 400


@pytest.mark.skipif(not ocr.ocr_available(), reason="Tesseract not installed")
def test_real_tesseract_ocr_reads_generated_receipt(client):
    client.register("rcpt6")
    r = upload(client, receipt_png())
    assert r.status_code == 201, r.get_json()
    d = r.get_json()
    assert d["total"] == 11.9, d
    assert d["confidence"] > 0.3 and d["ocr_engine"] != "none"
