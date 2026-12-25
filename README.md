# Tickline

**Paper attendance, straight into Excel.**

Tickline turns paper tick sheets into filled Excel or Google Sheets for **classes, exams, offices, teams, workshops, and events** — zero manual retyping. Print a sheet from any `.xlsx` roster, tick Present or Absent on paper, then photograph each page. Tickline reads every mark, flags unclear or conflicting rows for human review (never pre-selecting doubtful rows), and fills `P` / `A` into the single `Signature` / `Attendance` column of your workbook.

All image and PDF processing runs **100% locally** — no paid cloud APIs and no `torch` / TrOCR downloads. Plain-table photos use local Tesseract (`--psm 6`) to match roll numbers when ArUco corner markers are not present.

## Features
- **Single streamlined app (`web.py`)**: Fast keyboard-first web app (`↑`/`↓`, `J`/`K`, `P`, `A`, `N` next check, `Z` undo), drag-and-drop uploads with live progress, single-file **Replace / Remove**, manual page matching, click-to-zoom lightbox, search & batch filter, bulk mark + Undo, and a **History** viewer in the header.
- **Auto-saved active session**: Progress, uploaded pages, and `P`/`A` decisions automatically persist locally under `runs/active_state/` (owner-only permissions) so closing or restarting the app never loses your work.
- **Dynamic batch detection**: Zero hardcoded batch names. Drop any `.xlsx` file and it automatically detects every roster tab (skipping `Venue` tabs).
- **Direct phone-to-laptop upload (opt-in)**: Run `./run.sh --phone` to open a private, token-protected upload-only page (`/phone/<token>`) over local Wi-Fi — your phone can snap photos straight into Step 2 without AirDrop, while the coordinator UI stays strictly restricted to `127.0.0.1`.
- **Easy Google Sheets & WhatsApp sharing**: One-click **Copy P/A column** per batch (paste with `Cmd+V` into Google Sheets, no Google Cloud setup), **Open sheets.new**, WhatsApp-ready **Copy absentee list**, plus `.xlsx`, `.csv`, and `.pdf` downloads.
- **Advanced optional Google Sheets sync**: Collapsed under *Advanced* in Step 4 for users who already have a `service_account.json`, with mandatory read-only dry-run preview before writing.
- **Printable sheets (optional)**: Black-on-white printable PDFs on `A4`, `Letter`, `Legal`, `A5`, or `A3` per batch or all batches as a `.zip`.

## Setup & Run (Mac / Linux)
Requires **Python 3.10+** (and optional Tesseract for non-ArUco roll-number matching).

```bash
./run.sh          # Default: local-only at http://127.0.0.1:5050+
./run.sh --phone  # Enables private Wi-Fi phone upload link for Step 2
```
*(Old `./run_flask.sh` still works and simply forwards to `./run.sh`.)*

### Windows (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python web.py
```

## Testing
```bash
python tests/smoke_test.py
```

## Security & Privacy
- **100% local processing by default (`127.0.0.1`)** — files never leave your computer unless you explicitly use Google Sheets sync.
- **Phone upload hardening (`--phone`)**: Non-localhost requests are blocked with `403` on every coordinator route. Only `/phone/<token>` and `/api/phone/<token>/upload` accept LAN connections using a constant-time 128-bit secret token, and the phone page never exposes student names, roll numbers, or results.
- **Upload & export hardening (`security.py`)**: File size limits (20 MB per scan, 50 MB workbook), magic-byte verification, zip-bomb & path-traversal checks on `.xlsx`, PDF page cap (`120` pages), decompression-bomb guard (~45 MP), HTML escaping, CSRF header checks, HttpOnly/SameSite=Lax cookies, CSV formula-injection neutralization, and owner-only permissions (`0700`/`0600`) on `runs/`.
- Do **not** commit `service_account.json`, `.env`, `runs/`, `.xlsx` rosters, or student photos. They are excluded by `.gitignore`.

## Legacy Archive
The earlier Streamlit frontend has been archived to `legacy/app_streamlit.py` (with `legacy/.streamlit/`). It is no longer maintained or started by default.
