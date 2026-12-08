"""Capture screenshots of every page into docs/screenshots (needs `pip install playwright && playwright install chromium`).
Start the server first with sample data:  set DEMO_MODE=1 && python scripts/seed_demo.py && python run.py
Usage: python scripts/screenshots.py [base_url] [student_user] [admin_user] [admin_password]"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5000"
STUDENT = sys.argv[2] if len(sys.argv) > 2 else "demo_aiman"
ADMIN = sys.argv[3] if len(sys.argv) > 3 else "campus_admin"
APW = sys.argv[4] if len(sys.argv) > 4 else "Admin1234!"
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
RECEIPT = "TEALIVE SDN BHD\nDate: 05/12/2026\nBoba Milk Tea 11.90\nTOTAL RM 11.90"


def login(page, user, pw):
    page.goto(BASE + "/login")
    page.fill("input[name=username]", user)
    page.fill("input[name=password]", pw)
    page.click("button.btn-primary")
    page.wait_for_load_state("networkidle")


with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 1366, "height": 900})
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(BASE + "/register"); page.wait_for_load_state("networkidle"); page.screenshot(path=OUT / "01_register.png")
    login(page, STUDENT, "Demo1234!")
    shots = ["dashboard", "chat", "transactions", "budgets", "analytics", "calculator", "groups", "receipts", "notifications", "profile"]
    for i, name in enumerate(shots, start=2):
        page.goto(f"{BASE}/{name}"); page.wait_for_load_state("networkidle")
        if name == "chat":
            for msg in ("spent RM8 on lunch", "boleh tak aku beli rm50 hari ni"):
                page.fill("#msg", msg); page.click("#form .btn-primary"); page.wait_for_timeout(700)
        if name == "budgets":
            page.fill("#total", "450"); page.fill("[data-c=food]", "200"); page.click("#form button.btn-primary"); page.wait_for_timeout(600)
        if name == "calculator":
            page.fill("#aamt", "35"); page.click("#afford .btn-primary"); page.fill("input[name=name]", "Laptop"); page.fill("input[name=target]", "2400"); page.fill("input[name=months]", "8"); page.click("#goal .btn-primary")
            page.click("#psearch"); page.wait_for_timeout(800)
        if name == "groups":
            page.click("[data-open]"); page.wait_for_timeout(700)
        if name == "receipts":
            page.fill("#txt textarea", RECEIPT); page.click("#txt .btn-outline-primary"); page.wait_for_timeout(700)
        page.wait_for_timeout(500)
        page.screenshot(path=OUT / f"{i:02d}_{name}.png", full_page=True)
    ctx.close()
    ctx = b.new_context(viewport={"width": 1366, "height": 900})
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    login(page, ADMIN, APW); page.wait_for_timeout(1200)
    page.screenshot(path=OUT / "12_admin_welfare.png", full_page=True)
    ctx.close()
    ctx = b.new_context(viewport={"width": 390, "height": 800})
    page = ctx.new_page(); login(page, STUDENT, "Demo1234!"); page.wait_for_timeout(900)
    page.screenshot(path=OUT / "13_dashboard_mobile.png", full_page=True)
    b.close()
print("console/page errors:", errors or "none")
