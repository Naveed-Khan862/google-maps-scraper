#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Google Maps Business Scraper
Search Google Maps for businesses (e.g. construction companies in the US),
extract company names + phone numbers, remove duplicates, export CSV + PDF.

Usage:
    python google_maps_scraper.py                     (interactive mode)
    python google_maps_scraper.py --query "construction companies" --locations "New York, NY,Los Angeles, CA" --max 40
"""

import argparse
import csv
import os
import re
import sys
import time
from datetime import datetime
from urllib.parse import quote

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
os.makedirs(OUTPUT_DIR, exist_ok=True)

PHONE_RE = re.compile(r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}")
FAKE_PHONES = {"0000000000", "1234567890", "5555555555"}
ICON_RE = re.compile(r"[\ue000-\uf8ff]")


def clean_name(text):
    return ICON_RE.sub("", text).strip()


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

DEFAULT_LOCATIONS = [
    "New York, NY", "Los Angeles, CA", "Chicago, IL", "Houston, TX", "Phoenix, AZ",
    "Philadelphia, PA", "San Antonio, TX", "San Diego, CA", "Dallas, TX", "San Jose, CA",
    "Austin, TX", "Jacksonville, FL", "Fort Worth, TX", "Columbus, OH", "Charlotte, NC",
    "Indianapolis, IN", "Seattle, WA", "Denver, CO", "Boston, MA", "Nashville, TN",
    "Detroit, MI", "Portland, OR", "Las Vegas, NV", "Memphis, TN", "Louisville, KY",
    "Baltimore, MD", "Milwaukee, WI", "Albuquerque, NM", "Tucson, AZ", "Fresno, CA",
    "Sacramento, CA", "Miami, FL", "Kansas City, MO", "Atlanta, GA", "Omaha, NE",
    "New Orleans, LA", "Cleveland, OH", "Tampa, FL", "Pittsburgh, PA", "Minneapolis, MN",
]


def extract_phone(text):
    """Return first valid US phone number found in text, formatted, or None."""
    if not text:
        return None
    seen = set()
    for m in PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) == 11 and digits.startswith("1"):
            digits = digits[1:]
        if len(digits) == 10 and digits not in seen and digits not in FAKE_PHONES:
            seen.add(digits)
            return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return None


def dismiss_popups(page):
    for sel in ["button:has-text('Accept all')", "button:has-text('Reject all')",
                "[aria-label='Dismiss sign in']", "button[aria-label='Dismiss']"]:
        try:
            if page.locator(sel).first.is_visible(timeout=1200):
                page.locator(sel).first.click()
                page.wait_for_timeout(600)
        except Exception:
            pass


def scroll_feed(page, feed):
    try:
        page.mouse.move(700, 450)
        page.mouse.wheel(0, 6000)
    except Exception:
        pass
    try:
        feed.first.evaluate("""el => {
            let c = el;
            while (c && c.scrollHeight <= c.clientHeight && c.parentElement) c = c.parentElement;
            if (c) c.scrollTop = c.scrollHeight;
        }""")
    except Exception:
        pass


def click_for_phone(page, card):
    """Open a result card and read the phone number from the detail panel."""
    try:
        card.locator("a").first.click(timeout=4000)
    except Exception:
        return None
    page.wait_for_timeout(2500)
    dismiss_popups(page)
    page.wait_for_timeout(500)

    phone = None
    # 1) tel: links (most reliable)
    try:
        if page.locator("a[href^='tel:']").count() > 0:
            href = page.locator("a[href^='tel:']").first.get_attribute("href")
            phone = extract_phone(href)
    except Exception:
        phone = None
    # 2) buttons with Phone/Call aria-label
    if not phone:
        try:
            btn = page.locator("button[aria-label*='Phone' i], button[aria-label*='Call' i], [aria-label*='Phone' i]").first
            if btn.count() > 0:
                label = btn.get_attribute("aria-label") or btn.inner_text()
                phone = extract_phone(label)
        except Exception:
            phone = None
    # 3) whole details panel text
    if not phone:
        try:
            main = page.locator("div[role='main']").first
            main.wait_for(state="visible", timeout=4000)
            phone = extract_phone(main.inner_text(timeout=4000))
        except Exception:
            phone = None

    # close the details panel (Escape, then Back button as fallback)
    for _ in range(2):
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
        except Exception:
            break
    try:
        back = page.locator("button[aria-label='Back']").first
        if back.is_visible(timeout=1000):
            back.click()
            page.wait_for_timeout(500)
    except Exception:
        pass
    return phone


def scrape_location(page, query, location, max_results, deep):
    url = f"https://www.google.com/maps/search/{quote(query + ' in ' + location)}"
    print(f"[*] {location}: searching '{query}' ...")
    page.goto(url, timeout=60000, wait_until="domcontentloaded")
    dismiss_popups(page)
    page.wait_for_timeout(2500)

    feed = page.locator("div[role='feed']")
    try:
        feed.first.wait_for(state="visible", timeout=25000)
    except Exception:
        print(f"    [!] No results feed found for {location} (blocked / no results).")
        return []

    items, names_seen, stale = [], set(), 0
    while len(items) < max_results:
        before = len(items)
        page.wait_for_timeout(900)
        scroll_feed(page, feed)
        page.wait_for_timeout(1600)
        dismiss_popups(page)

        cards = feed.first.locator(":scope > div").all()
        for card in cards:
            try:
                text = card.inner_text(timeout=1500)
            except Exception:
                continue
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if not lines:
                continue
            name = clean_name(lines[0])
            if name.lower() in ("top picks", "other places", "related searches", "ads",
                                 "rating", "results", "overview", "reviews", "directions",
                                 "ratinghoursall filters", "get the most out of google maps",
                                 "you've reached the end of the list"):
                continue
            if name.lower() in names_seen:
                continue
            phone = extract_phone(text)
            if phone is None and deep:
                phone = click_for_phone(page, card)
            names_seen.add(name.lower())
            items.append({"name": name, "phone": phone, "location": location})
            print(f"    + {name}  |  {phone or 'no phone'}")
            if len(items) >= max_results:
                break

        if len(items) == before:
            stale += 1
        else:
            stale = 0
        if stale >= 6:
            print(f"    [i] No more results loading, stopping at {len(items)}.")
            break

    print(f"[=] {location}: {len(items)} companies found.")
    return items


def dedup(rows):
    seen_names, seen_phones, out = set(), set(), []
    for r in rows:
        if r["name"].lower() in seen_names:
            continue
        p = r.get("phone")
        if p and p in seen_phones:
            continue
        if p:
            seen_phones.add(p)
        seen_names.add(r["name"].lower())
        out.append(r)
    return out


def export_csv(rows, path):
    rows = [dict(r, phone=fmt_phone(r.get("phone"))) for r in rows]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["name", "phone", "location"])
        w.writeheader()
        w.writerows(rows)


def export_pdf(rows, query, path):
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 15)
    pdf.cell(0, 8, sanitize(f"Google Maps Leads: {query}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 9)
    pdf.cell(0, 5, sanitize(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}  |  Total: {len(rows)} companies"),
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    for i, r in enumerate(rows, 1):
        pdf.set_font("helvetica", "B", 10)
        pdf.cell(0, 5, sanitize(f"{i}. {r['name']}"), new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("helvetica", "", 9)
        pdf.cell(0, 5, sanitize(f"     Phone: {fmt_phone(r.get('phone'))}  |  Location: {r['location']}"),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
    pdf.output(path)


def parse_locations(raw):
    """Accept 'New York, NY; Los Angeles, CA' or newline separated lists."""
    parts = re.split(r"[;\n]", raw) if raw else []
    return [p.strip() for p in parts if p.strip()]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="Google Maps business scraper -> CSV + PDF")
    parser.add_argument("--query", default=None, help="search term; multiple ke liye ';' e.g. 'construction companies;general contractors'")
    parser.add_argument("--locations", default=None, help="separate cities/areas with ';' e.g. 'New York, NY;Brooklyn, NY'")
    parser.add_argument("--max", type=int, default=0, help="max companies per location (0 = all Google Maps shows)")
    parser.add_argument("--headed", action="store_true", help="show browser window (helps avoid blocks)")
    parser.add_argument("--no-deep", action="store_true", help="don't click into results to fetch phone")
    args = parser.parse_args()

    queries = parse_locations(args.query) if args.query else None
    locations = parse_locations(args.locations) if args.locations else None

    ans = ask("\nKya aap existing CSV file se directly WhatsApp check karna chahte hain? (y/N) > ")
    if ans in ("y", "yes"):
        path = None
        while not path:
            p = input("CSV file ka poora path do: > ").strip().strip('"')
            if os.path.isfile(p):
                path = p
            elif p and os.path.isfile(p + ".csv"):
                path = p + ".csv"
            else:
                print("[!] File nahi mili - dobara sahi path do.")
        run_whatsapp_check(path)
        return

    if not queries:
        q = input("Kya search karna hai? (e.g. construction companies)\n"
                  "Multiple categories ke liye ';' se alag karo (e.g. construction companies;general contractors) > ").strip()
        queries = parse_locations(q) or ["construction companies"]

    if not locations:
        inp = input(
            "Shehar/shaher likho, ';' se alag karo (e.g. New York, NY;Brooklyn, NY)\n"
            "Zyada results ke liye shehar ke ilaqay (neighborhoods) bhi add karo.\n"
            "Ya Enter dabao default list ke liye (40 major US cities) > ").strip()
        locations = parse_locations(inp) or DEFAULT_LOCATIONS

    max_results = args.max or 10**9  # 0 = no limit, scrape everything Google shows

    total_q = len(queries) * len(locations)
    est_min = total_q * 3
    print(f"=== Queries: {len(queries)} | Locations: {len(locations)} | Max/location: {'all' if not args.max else args.max} ===")
    if est_min > 15:
        print(f"[!] Note: approx {est_min} min lagenge. Ctrl+C dabao to rokein - ab tak ka data save ho jayega.")
    print()
    start = time.time()

    all_rows = []
    interrupted = False
    browser = None
    try:
        with sync_playwright() as p:
            browser = None
            for channel in (["chrome", "msedge"] if not args.headed else ["msedge", "chrome"]):
                try:
                    browser = p.chromium.launch(channel=channel, headless=not args.headed)
                    print(f"[i] Using browser: {channel}")
                    break
                except Exception:
                    continue
            if browser is None:
                print("[i] Installed browser nahi mila, bundled Chromium use kar rahe hain...")
                browser = p.chromium.launch(headless=not args.headed)
            ctx = browser.new_context(
                locale="en-US",
                viewport={"width": 1440, "height": 900},
                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"),
            )
            page = ctx.new_page()
            n = 0
            loc_start = time.time()
            for q in queries:
                for loc in locations:
                    n += 1
                    print(f"\n--- [{n}/{total_q}] {q} | {loc} ---")
                    try:
                        all_rows += scrape_location(page, q, loc, max_results, deep=not args.no_deep)
                    except Exception as e:
                        print(f"    [!] Error on {loc}: {e}")
                    taken = time.time() - loc_start
                    loc_start = time.time()
                    remaining_min = (total_q - n) * taken / 60
                    print(f"    [i] So far {len(all_rows)} companies | Is city mein {int(taken)}s lage | Baqi ~{int(remaining_min)} min")
    except KeyboardInterrupt:
        interrupted = True
        print("\n[!] Ctrl+C mila - ab tak ka data save ho raha hai...")
    finally:
        try:
            if browser:
                browser.close()
        except Exception:
            pass

    rows = dedup(all_rows)
    if not rows:
        print("\n[!] Koi company nahi mili. Google ne block kiya ho sakta hai.")
        print("    --headed flag ke saath chalao (browser window khulegi).")
        return
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(OUTPUT_DIR, f"results_{stamp}.csv")
    pdf_path = os.path.join(OUTPUT_DIR, f"results_{stamp}.pdf")
    export_csv(rows, csv_path)
    try:
        export_pdf(rows, "; ".join(queries), pdf_path)
    except Exception as pdf_err:
        print(f"  [!] PDF banate waqt error aya, CSV phir bhi hai: {pdf_err}")
        pdf_path = None

    with_phone = sum(1 for r in rows if r.get("phone"))
    print(f"\n=== DONE in {int(time.time() - start)}s ===")
    print(f"Total unique companies : {len(rows)}")
    print(f"With phone numbers     : {with_phone}")
    print(f"Without phone          : {len(rows) - with_phone}")
    print(f"\nFiles saved:")
    print(f"  PDF : {pdf_path}")
    print(f"  CSV : {csv_path}")

    safe_whatsapp_check(rows, csv_path, interrupted)


def ask(prompt):
    # Ctrl+C books yahan ignore hota hai (dubara dabane par bhi) - data kabhi nahi khota
    while True:
        try:
            return input(prompt).strip().lower()
        except KeyboardInterrupt:
            print()
            continue
        except EOFError:
            return ""


def safe_whatsapp_check(rows, csv_path, interrupted):
    try:
        if interrupted:
            ans = ask(f"\n[OK] Ctrl+C ke baad data save ho gaya ({len(rows)} companies).\nWhatsApp check karni hai? (Y/n) > ")
        else:
            ans = ask("\nWhatsApp check karni hai (final list mein sirf WhatsApp wale numbers ayenge)? (y/N) > ")
        if ans in ("", "y", "yes"):
            run_whatsapp_check(csv_path)
    except KeyboardInterrupt:
        print("\n[!] WhatsApp check aadha ruka - data pehle hi save ho chuka hai.")


def run_whatsapp_check(csv_path):
    if getattr(sys, "frozen", False):
        import whatsapp_checker
        sys.argv = [sys.executable, "--csv", csv_path]
        whatsapp_checker.main()
    else:
        import subprocess
        subprocess.run([sys.executable, os.path.join(BASE_DIR, "whatsapp_checker.py"), "--csv", csv_path])


if __name__ == "__main__":
    main()

