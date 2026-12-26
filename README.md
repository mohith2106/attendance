# Tickline

**Paper attendance, straight into Excel.**

Tickline turns paper tick sheets into filled Excel or Google Sheets for **classes, exams, offices, teams, workshops, and events** — zero manual retyping. Print a sheet from any `.xlsx` roster, tick Present or Absent on paper, then photograph each page. Tickline reads every mark, flags unclear or conflicting rows for human review (never pre-selecting doubtful rows), and fills `P` / `A` into the single `Signature` / `Attendance` column of your workbook.

All image and PDF processing runs **100% locally** — no paid cloud APIs and no `torch` / TrOCR downloads. Plain-table photos use local Tesseract (`--psm 6`) to match roll numbers when ArUco corner markers are not present.

## Features
- **Single streamlined app (`web.py`)**: Fast keyboard-first web app (`↑`/`↓`, `J`/`K`, `P`, `A`, `N` next check, `Z` undo), drag-and-drop uploads with live progress, single-file **Replace / Remove**, manual page matching, click-to-zoom lightbox, search & batch filter, bulk mark + Undo, and a **History** viewer in the header.
- **Photo quality & blank-page checks**: Non-blocking warnings for blurry, dark/shadowed, or washed-out photos, plus alerts for fully blank or unusually empty pages.
- **Manual entry fallback**: Collapsible **Enter attendance manually (if a photo fails)** in Step 2 — type only absent IDs for a group, flags unknown IDs, and flows straight into conflict detection, review, and exports.
- **Auto-saved active session**: Progress, uploaded pages, optional metadata (**Subject / Event**, **Room / Lab**, **walk-in notes**), and `P`/`A` decisions automatically persist locally under `runs/active_state/` (owner-only permissions) so closing or restarting the app never loses your work.
- **Dynamic batch detection & multi-tab ArUco sheets**: Zero hardcoded batch names. Drop any `.xlsx` file and it automatically detects every roster tab (skipping `Venue` tabs). Printable ArUco sheets encode distinct marker IDs per tab (up to 15 tabs × 16 pages = 480 rows/tab), while tab 0 keeps legacy IDs so already-printed sheets stay 100% compatible.
- **Direct phone-to-laptop upload with QR code (opt-in)**: Run `./run.sh --phone` to open a private, token-protected upload-only page (`/phone/<token>`) over local Wi-Fi with a scannable SVG QR code (zero external dependencies) in Step 2. Your phone never sees student names, roll numbers, or results.
- **Easy Google Sheets & WhatsApp sharing**: One-click **Copy P/A column** per batch (paste with `Cmd+V` into Google Sheets, no Google Cloud setup), **Open sheets.new**, WhatsApp-ready **Copy absentee list** (includes optional subject, room, date, and walk-in note), plus `.xlsx`, `.csv`, and `.pdf` downloads.
- **Advanced optional Google Sheets sync**: Collapsed under *Advanced* in Step 4 for users who already have a `service_account.json`, with mandatory dry-run preview and an automatic owner-only pre-sync backup snapshot saved to `runs/gs_backups/`.
- **Printable staff guide & admin portal**:
  - `/guide` — clean black-on-white one-page printable instructions for faculty/staff (linked in the top header).
  - `/admin` — aggregate-only usage dashboard (no student names or roll numbers), CSV stats export, and **Prune >90d logs** cleanup button. Optionally lock with `ADMIN_PASSWORD`.
- **Printable tick sheets**: Black-on-white printable PDFs on `A4`, `Letter`, `Legal`, `A5`, or `A3` per batch or all batches as a `.zip`.

## Setup & Run (Mac / Linux)
Requires **Python 3.10+** (and optional Tesseract for non-ArUco roll-number matching).

```bash
./run.sh                         # Default: local-only at http://127.0.0.1:5050+
./run.sh --phone                 # Enables private Wi-Fi phone upload link + QR code
ADMIN_PASSWORD="secret" ./run.sh # Optional password lock for /admin
```
*(Old `./run_flask.sh` still works and simply forwards to `./run.sh`.)*

### Windows (PowerShell)
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python web.py
```

## Hosting Online (Optional)
Tickline includes a production Docker pack (`Dockerfile`, `requirements-deploy.txt`, `render.yaml`, `fly.toml`, and `DEPLOY.md`) with an optional `APP_PASSWORD` login gate, rate-limiting, `ProxyFix`/HTTPS support, `/healthz`, and per-browser-session auto-save isolation. See [DEPLOY.md](DEPLOY.md).

## Testing
```bash
python tests/smoke_test.py
```

## Security & Privacy
- **100% local processing by default (`127.0.0.1`)** — files never leave your computer unless you explicitly use Google Sheets sync.
- **Phone upload hardening (`--phone`)**: Non-localhost requests are blocked with `403` on every coordinator route. Only `/phone/<token>` and `/api/phone/<token>/upload` accept LAN connections using a constant-time 128-bit secret token, and the phone page never exposes student names, roll numbers, or results.
- **Hosted mode hardening (`APP_PASSWORD`)**: Protects every route behind `/login` with 5-attempt lockout, `Secure`/`HttpOnly`/`SameSite=Lax` cookies behind HTTPS, and isolates saved session files per browser session.
- **Upload & export hardening (`security.py`)**: File size limits (20 MB per scan, 50 MB workbook), magic-byte verification, zip-bomb & path-traversal checks on `.xlsx`, PDF page cap (`120` pages), decompression-bomb guard (~45 MP), HTML escaping, CSRF header checks, CSV formula-injection neutralization, and owner-only permissions (`0700`/`0600`) on `runs/`.
- Do **not** commit `service_account.json`, `.env`, `runs/`, `.xlsx` rosters, or student photos. They are excluded by `.gitignore`.

## Legacy Archive
The earlier Streamlit frontend has been archived to `legacy/app_streamlit.py` (with `legacy/.streamlit/`). It is no longer maintained or started by default.
