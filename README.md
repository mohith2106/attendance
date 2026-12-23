# Tick-box Attendance Scanner

Local Streamlit app that reads ticked attendance sheets (`Present (P)` / `Absent (A)` boxes) from phone photos, shows every row for quick human verification (`CHECK` → `A` → `P`), and writes `P` / `A` into the **single `Signature` column** of your Excel roster workbook (or optionally syncs to a native Google Sheet).

All image processing runs **100% locally** — no paid AI API keys, no Tesseract, no `torch` / TrOCR downloads.

## Features
- **Accepts PDFs & any phone image format**: Multi-page `.pdf` scans, iPhone `.heic`/`.heif`, `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, and single/multi-page `.tif`/`.tiff`.
- **Works with any hard-copy sheet**: A4, A5, A3, Letter, Legal, zoomed-out or tightly cropped photos, WhatsApp-compressed copies, any rotation (`0°`/`90°`/`180°`/`270°`), 3–13 columns, shaded or plain white headers, and any row count.
- **Printable sheets (optional)**: Generates crisp printable PDFs on `A4`, `Letter`, `Legal`, `A5`, or `A3` with large tick boxes, bold borders, and ArUco corner markers for automatic page detection.
- **Multi-batch workflow**: Auto-detects roster tabs (skips `Venue` tabs), handles photo uploads per batch, and exports one combined `.xlsx` workbook.
- **Safety lock & audit log**: Export stays locked until all `CHECK` rows are resolved, a reviewer name is entered, and the paper check box is ticked. Every export saves a timestamped JSON + CSV audit log under `runs/`.
- **Optional Google Sheets sync**: Update a **native Google Sheet** (use *File → Save as Google Sheets* if it has a green `.XLSX` badge) via a free Google Cloud `service_account.json`.

## Setup & Run (Mac / Linux)
Requires **Python 3.10+**.

```bash
./run.sh        # Streamlit frontend (default, http://127.0.0.1:8501)
./run_flask.sh  # Optional keyboard-first Flask frontend (P, A, arrow keys)
```

### Windows (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

## Security & Privacy
- **100% local processing** — photos and PDFs never leave your computer unless you explicitly use Google Sheets sync.
- **Upload hardening** (`security.py`): file size limits (20 MB per scan, 50 MB workbook), magic-byte verification, zip-bomb & path-traversal checks on `.xlsx`, PDF page cap (40 pages), and decompression-bomb guard on images.
- **Safe exports & logs**: CSV formula-injection neutralization, owner-only permissions (`0700`/`0600`) on `runs/`, strict Google Sheet ID & `service_account.json` schema validation, XSRF protection, and disabled telemetry (`.streamlit/config.toml`).
- **Optional coordinator password**: set `ATTENDANCE_PASSWORD` before running to enable a login gate with constant-time comparison and 5-attempt lockout:
  ```bash
  ATTENDANCE_PASSWORD="your-strong-password" ./run.sh
  ```
- Do **not** commit `service_account.json`, `.streamlit/secrets.toml`, `.env`, `runs/`, `.xlsx` rosters, or student photos. They are excluded by `.gitignore`.
