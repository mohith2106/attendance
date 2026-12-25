# Tick-box Attendance Scanner

Local web app that reads ticked attendance sheets (`Present (P)` / `Absent (A)` boxes) from phone photos or PDFs, lets you verify flagged rows first (never pre-selecting doubtful rows), and writes `P` / `A` into the **single `Signature` column** of your Excel roster workbook (or optionally syncs to a native Google Sheet).

All image and PDF processing runs **100% locally** on `127.0.0.1` — no paid cloud APIs and no `torch` / TrOCR downloads. Plain-table photos use local Tesseract (`--psm 6`) to match roll numbers when ArUco corner markers are not present.

## Features
- **Accepts PDFs & phone image formats**: Multi-page `.pdf` scans (including vector digital PDFs), iPhone `.heic`/`.heif`, `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp`, and single/multi-page `.tif`/`.tiff`.
- **Works with any hard-copy sheet**: A3, A4, A5, Letter, Legal, zoomed-out or tightly cropped photos, WhatsApp-compressed copies, any rotation (`0°`/`90°`/`180°`/`270°`), 3–13 columns, shaded or plain white headers, and any row count.
- **Printable sheets (optional)**: Generates black-on-white printable PDFs on `A4`, `Letter`, `Legal`, `A5`, or `A3` per batch tab or all batches as a `.zip`.
- **Two frontends sharing the same backend (`tick.py`, `security.py`, `reports.py`)**:
  - **Streamlit (`./run.sh`)**: Full workflow with optional `ATTENDANCE_PASSWORD` gate.
  - **Flask (`./run_flask.sh`)**: Keyboard-first (`↑`/`↓`, `J`/`K`, `P`, `A`, `N`, `Z`), drag-and-drop, incremental add/remove/replace per photo, manual page matching, click-to-zoom lightbox, search & batch filter, bulk mark + Undo, save/resume sessions, and Google Sheets dry-run preview & sync.
- **Safety lock & audit log**: Export stays locked until all `CHECK` rows are resolved, unreadable/unmatched pages are fixed or removed, a reviewer name is entered, and the paper check box is ticked. Every export saves a timestamped JSON + CSV audit log under `runs/`.
- **Optional Google Sheets sync**: Update a **native Google Sheet** (use *File → Save as Google Sheets* if it has a green `.XLSX` badge) via a Google Cloud `service_account.json` after a read-only dry-run preview.

## Setup & Run (Mac / Linux)
Requires **Python 3.10+** (and optional Tesseract for non-ArUco roll-number matching).

```bash
./run.sh        # Streamlit frontend (http://127.0.0.1:8501+)
./run_flask.sh  # Keyboard-first Flask frontend (http://127.0.0.1:5050+)
```

### Windows (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

## Testing
```bash
python tests/smoke_test.py
```

## Security & Privacy
- **100% local processing** — photos and PDFs never leave your computer unless you explicitly use Google Sheets sync.
- **Upload hardening** (`security.py`): file size limits (20 MB per scan, 50 MB workbook), magic-byte verification, zip-bomb & path-traversal checks on `.xlsx`, PDF page cap (`120` pages), and decompression-bomb guard on images (~45 MP).
- **Safe exports & logs**: HTML escaping in the Flask UI, CSRF header check and HttpOnly/SameSite=Lax cookies, CSV formula-injection neutralization, owner-only permissions (`0700`/`0600`) on `runs/`, strict Google Sheet ID & `service_account.json` schema validation, XSRF protection, and disabled telemetry (`.streamlit/config.toml`).
- **Optional coordinator password (Streamlit)**: set `ATTENDANCE_PASSWORD` before running to enable a login gate with constant-time comparison and 5-attempt lockout:
  ```bash
  ATTENDANCE_PASSWORD="your-strong-password" ./run.sh
  ```
- Do **not** commit `service_account.json`, `.streamlit/secrets.toml`, `.env`, `runs/`, `.xlsx` rosters, or student photos. They are excluded by `.gitignore`.
