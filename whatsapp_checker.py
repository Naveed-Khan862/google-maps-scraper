#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WhatsApp Availability Checker
Checks which scraped phone numbers have WhatsApp registered (US numbers).
First run: browser khulega, WhatsApp Web ka QR scan karna hoga (ek baar).
Phir session yaad rahegi.

Usage:
    python whatsapp_checker.py                       (latest results CSV use karega)
    python whatsapp_checker.py --csv path/to/file.csv
"""

import argparse
import csv
import glob
import os
import re
import sys
import time
from datetime import datetime

from playwright.sync_api import sync_playwright

try:
    from fpdf import FPDF
except ImportError:
    print("[!] Missing dependency: fpdf2 -> run:  pip install -r requirements.txt")
    sys.exit(1)

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
PROFILE_DIR = os.path.join(BASE_DIR, "wa_profile")
NOT_ON_WA = "isn't on WhatsApp"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def normalize_phone(raw, cc="1"):
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith(cc):
        return digits
    if len(digits) == 10:
        return cc + digits
    return None


def fmt_phone(p):
    """Phone ko '+1' country code ke saath format karo (US numbers)."""
    p = (p or "").strip()
    if not p:
        return ""
    if p.startswith("+"):
        return p
    return "+1 " + p


def sanitize(text):
    """PDF font (latin-1) ke liye characters safe karo."""
    if not text:
        return ""
    text = str(text)
    for a, b in [("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"'),
                 ("\u2013", "-"), ("\u2014", "-"), ("\u2026", "..."), ("\u00e9", "e"),
                 ("\u00e8", "e"), ("\u00fc", "u"), ("\u00f6", "o")]:
        text = text.replace(a, b)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def latest_csv():
    files = sorted(glob.glob(os.path.join(OUTPUT_DIR, "results_*.csv")), key=os.path.getmtime, reverse=True)
    return files[0] if files else None


def wait_logged_in(page, timeout=300000):
    profile_exists = os.path.isdir(PROFILE_DIR)
    if profile_exists:
        # Profile saved hai toh pehle kafi der tak khamoshi se login verify (page slow ho sakta hai)
        try:
            page.wait_for_selector("[data-testid='chat-list']", timeout=90000)
            return True
        except Exception:
            pass
        print("\n[OK] Profile login expire ho gaya - naya QR scan chahiye.")
        print("    Phone par: WhatsApp > Linked devices > Link a device")
        print("    Browser mein dikh raha QR code scan karo...\n")
    else:
        print("\n[!] Pehli baar WhatsApp check - QR scan karna hoga!")
        print("    Phone par: WhatsApp > Linked devices > Link a device")
        print("    Browser mein dikh raha QR code scan karo...\n")
    try:
        page.wait_for_selector("[data-testid='chat-list']", timeout=timeout)
        return True
    except Exception:
        return False


def check_number(page, num):
    """Return True (WhatsApp hai), False (nahi hai), None (confirm nahi hua)."""
    try:
        page.goto(f"https://web.whatsapp.com/send?phone={num}",
                  timeout=30000, wait_until="domcontentloaded")
    except Exception:
        return None
    deadline = time.time() + 35
    while time.time() < deadline:
        try:
            body = page.inner_text("body")
        except Exception:
            body = ""
        if NOT_ON_WA in body:
            return False
        try:
            # chat ka message input khula = chat khul gayi (home page par yeh nahi hota)
            if page.locator("div[contenteditable='true'][data-tab='10']").count() > 0:
                return True
        except Exception:
            pass
        page.wait_for_timeout(1000)
    try:
        body = page.inner_text("body")
        if NOT_ON_WA in body:
            return False
    except Exception:
        pass
    return None


def ask_name():
    """Final file ka naam user se pocho (Enter = auto name)."""
    while True:
        try:
            name = input("Final file ka naam kya rakhein? (Enter = auto) > ").strip()
            return re.sub(r'[<>:"/\\|?*]+', "", name).replace(" ", "_") or None
        except KeyboardInterrupt:
            print()
            continue
        except EOFError:
            return None


def main():
    parser = argparse.ArgumentParser(description="WhatsApp number checker")
    parser.add_argument("--csv", default=None, help="results CSV path")
    parser.add_argument("--headless", action="store_true", help="browser window nahi dikhegi")
    args = parser.parse_args()

    csv_path = args.csv or latest_csv()
    if not csv_path:
        print("[!] Koi CSV nahi mili. Pehle google_maps_scraper.py chalao.")
        sys.exit(1)

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    targets = []
    for r in rows:
        num = normalize_phone(r.get("phone") or "")
        if num:
            targets.append((r, num))
        else:
            targets.append((r, None))

    print(f"[i] CSV: {csv_path}")
    print(f"[i] Total rows: {len(rows)} | Numbers to check: {sum(1 for _, n in targets if n)}")

    results = []
    profile_exists = os.path.isdir(PROFILE_DIR)
    if profile_exists:
        print("[i] WhatsApp profile mili - direct check hoga, koi QR scan nahi.")
    else:
        args.headless = False  # QR scan ke liye browser window zaroori hai
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            PROFILE_DIR, channel="chrome",
            headless=args.headless, viewport={"width": 1280, "height": 800},
            locale="en-US",
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://web.whatsapp.com", timeout=45000, wait_until="domcontentloaded")

        if not wait_logged_in(page):
            print("[!] Login timeout. Dobara chalao aur QR scan karo.")
            context.close()
            sys.exit(1)
        print("[OK] Logged in. Numbers check ho rahe hain...\n")

        yes = no = unknown = 0
        for i, (row, num) in enumerate(targets, 1):
            if not num:
                results.append({"name": row["name"], "phone": fmt_phone(row.get("phone", "")), "location": row.get("location", ""), "whatsapp": "no-number"})
                continue
            status = check_number(page, num)
            label = "YES" if status else ("NO" if status is False else "?")
            if status is True:
                yes += 1
                wa = "yes"
            elif status is False:
                no += 1
                wa = "no"
            else:
                unknown += 1
                wa = "unknown"
            results.append({"name": row["name"], "phone": fmt_phone(row.get("phone", "")), "location": row.get("location", ""), "whatsapp": wa})
            print(f"  [{i}/{len(targets)}] {label}  {row.get('phone','')}  {row['name'][:40]}")
            time.sleep(2.5 + (i % 3) * 0.5)

        context.close()

    wa_rows = [r for r in results if r["whatsapp"] == "yes"]

    if wa_rows:
        name = ask_name() or f"FINAL_WhatsApp_Numbers_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        csv_path = os.path.join(OUTPUT_DIR, f"{name}.csv")
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=["name", "phone", "location", "whatsapp"])
            w.writeheader()
            w.writerows(wa_rows)

        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("helvetica", "B", 15)
        pdf.cell(0, 8, "Companies with WhatsApp", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 9)
        pdf.cell(0, 5, sanitize(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  Total with WhatsApp: {len(wa_rows)}"),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.ln(4)
        for i, r in enumerate(wa_rows, 1):
            pdf.set_font("helvetica", "B", 10)
            pdf.cell(0, 5, sanitize(f"{i}. {r['name']}"), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("helvetica", "", 9)
            pdf.cell(0, 5, sanitize(f"     Phone: {r['phone']}  |  Location: {r['location']}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        pdf_path = os.path.join(OUTPUT_DIR, f"{name}.pdf")
        pdf.output(pdf_path)
    else:
        csv_path = None
        pdf_path = None

    print(f"\n=== DONE ===")
    print(f"With WhatsApp   : {yes}")
    print(f"Without WhatsApp: {no}")
    print(f"Unknown         : {unknown}")
    print(f"\nFINAL file (sirf WhatsApp wale numbers):")
    if pdf_path:
        print(f"  PDF : {pdf_path}")
    if csv_path:
        print(f"  CSV : {csv_path}")
    if not wa_rows:
        print("  (Koi number WhatsApp par nahi mila)")


if __name__ == "__main__":
    main()

