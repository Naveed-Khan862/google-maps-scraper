# Google Maps Scraper

A Windows desktop tool that extracts business leads from Google Maps and filters them by WhatsApp availability.

## What it does

**`google_maps_scraper.py`** — searches Google Maps for businesses (`"construction companies"`, `"plumbers"`, ...) across your chosen cities, extracts company name + phone number, and exports a CSV/PDF report.

**`whatsapp_checker.py`** — takes a scraped result file, checks each phone number against WhatsApp Web, and exports only the contacts that have WhatsApp.

## Setup (Windows)

```bat
setup.bat
```

or manually:

```bash
pip install -r requirements.txt
```

> Uses your installed Chrome/Edge — no extra browser download needed. Requires Python 3.10+.

## Usage

```bat
run.bat
```

or directly:

```bash
python google_maps_scraper.py --query "solar companies" --locations "Karachi, Lahore" --max 50
python whatsapp_checker.py
```

Full options: `python google_maps_scraper.py --help`

**First run of the WhatsApp checker:** it opens WhatsApp Web in a persistent browser profile and you must scan the QR code once. The session is reused for later runs.

## Output

- `output/results_<timestamp>.csv` — scraped leads
- FINAL CSV/PDF — confirmed WhatsApp contacts, saved with a name you choose

## Disclaimer

Automating Google Maps and WhatsApp Web may violate their Terms of Service. Use responsibly — for your own outreach campaigns only, and respect local privacy laws (e.g., GDPR) when contacting businesses. This tool's source is published for educational purposes.

## License

MIT