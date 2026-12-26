"""Helper functions for workbook checks, checkbox zoom, reports, sessions, and Sheets dry-run.
Keeps tick.py completely unchanged.
"""

import csv
import datetime
import hashlib
import io
import json
import os
import cv2
import numpy as np
import openpyxl
from PIL import Image, ImageDraw, ImageFont
import security


def workbook_hash(book_bytes):
    return hashlib.sha256(book_bytes).hexdigest()[:16]


def check_workbook_sanity(book_bytes, master):
    """Return structured sanity warnings before scanning begins."""
    wb = openpyxl.load_workbook(io.BytesIO(book_bytes), read_only=True, data_only=True)
    skipped_tabs = [t for t in wb.sheetnames if t not in master['tabs']]
    dup_rolls = {}
    seen_roll = {}
    missing_names = []
    prefilled = []

    for rec in master['records']:
        rk = rec['roll_key']
        if rk in seen_roll:
            dup_rolls.setdefault(rk, [seen_roll[rk]]).append(f"{rec['tab']} Sl {rec['sl']}")
        else:
            seen_roll[rk] = f"{rec['tab']} Sl {rec['sl']}"
        if not rec['name']:
            missing_names.append(f"{rec['tab']} Sl {rec['sl']} ({rec['roll']})")

    wb_full = openpyxl.load_workbook(io.BytesIO(book_bytes), data_only=True)
    for rec in master['records']:
        val = wb_full[rec['tab']].cell(rec['row'], rec['col']).value
        if val not in (None, ''):
            prefilled.append(f"{rec['tab']} Sl {rec['sl']} ({rec['roll']}: {val})")

    # Detect uncached Excel formula Roll No cells (data_only=True yields None, silently skipping rows)
    uncached_formulas = []
    wb_raw = openpyxl.load_workbook(io.BytesIO(book_bytes), read_only=True, data_only=False)
    for tab in master['tabs']:
        ws_raw = wb_raw[tab]
        ws_val = wb_full[tab]
        rc = None
        hdr_row = None
        for r_idx, row in enumerate(ws_raw.iter_rows(max_row=15, values_only=True), start=1):
            for c_idx, cell_v in enumerate(row, start=1):
                if cell_v and any(k in str(cell_v).lower() for k in ('roll', 'reg', 'usn', 'htno', 'student id')):
                    rc = c_idx
                    hdr_row = r_idx
                    break
            if rc:
                break
        if rc and hdr_row:
            for r_idx, row in enumerate(ws_raw.iter_rows(min_row=hdr_row + 1, values_only=True), start=hdr_row + 1):
                raw_v = row[rc - 1] if rc - 1 < len(row) else None
                if isinstance(raw_v, str) and raw_v.startswith('='):
                    if ws_val.cell(r_idx, rc).value in (None, ''):
                        uncached_formulas.append(f"{tab} row {r_idx}")

    return {
        'skipped_tabs': skipped_tabs,
        'duplicate_rolls': dup_rolls,
        'missing_names': missing_names,
        'prefilled': prefilled,
        'uncached_formulas': uncached_formulas,
    }


def unaccounted_students(master, matched_uids):
    """Return students in the roster who were NOT present in any uploaded page."""
    return [rec for rec in master['records'] if rec['uid'] not in matched_uids]


def zoom_checkbox_strip(crop):
    """Return a clean 2x-zoomed crop of the right-hand P/A checkbox area (original colours)."""
    if crop is None or crop.size == 0:
        return None
    h, w = crop.shape[:2]
    x_start = int(w * 0.72) if w > 240 else int(w * 0.55)
    strip = crop[:, x_start:]
    if strip.size == 0:
        return crop
    scale = 2.0 if strip.shape[1] < 420 else 1.5
    return cv2.resize(strip, (max(1, int(strip.shape[1] * scale)), max(1, int(strip.shape[0] * scale))), interpolation=cv2.INTER_CUBIC)


def build_absentee_csv(final_items, tab_summaries):
    """Formula-safe CSV containing per-batch totals and every Absent student."""
    out = io.StringIO()
    wr = csv.writer(out)
    wr.writerow(['Section', 'Batch', 'Sl No', 'Roll No.', 'Student Name', 'Mark', 'Reason', 'Source'])
    for tab, s in tab_summaries.items():
        wr.writerow(['SUMMARY', security.csv_safe(tab), '', '', f"Present: {s['P']} | Absent: {s['A']} | To check: {s['CHECK']}", '', '', ''])
    for x in final_items:
        if x['final'] == 'A':
            r = x['rec']
            wr.writerow([
                'ABSENT',
                security.csv_safe(r['tab']),
                r['sl'],
                security.csv_safe(r['roll']),
                security.csv_safe(r['name']),
                'A',
                security.csv_safe(x['why']),
                security.csv_safe(x['file']),
            ])
    return out.getvalue().encode('utf-8')


def build_summary_pdf(workbook_name, reviewer, tab_summaries, final_items):
    """Clean black-on-white printable PDF listing totals and every Absent student."""
    W, H = 1654, 2339  # A4 @ 200 dpi
    M = 90
    f_h1 = ImageFont.load_default(size=34)
    f_h2 = ImageFont.load_default(size=24)
    f_body = ImageFont.load_default(size=20)
    f_small = ImageFont.load_default(size=17)

    pages = []

    def new_page():
        im = Image.new('L', (W, H), 255)
        pages.append(im)
        return im, ImageDraw.Draw(im), M

    im, d, y = new_page()
    ts = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    d.text((M, y), 'Attendance Summary & Absentee List', font=f_h1, fill=0)
    y += 50
    d.text((M, y), f'Workbook: {workbook_name}   |   Reviewed by: {reviewer}   |   {ts}', font=f_small, fill=60)
    y += 38
    d.line([M, y, W - M, y], fill=0, width=2)
    y += 28

    d.text((M, y), 'Totals by batch', font=f_h2, fill=0)
    y += 38
    tot_p = tot_a = 0
    for tab, s in tab_summaries.items():
        tot_p += s['P']
        tot_a += s['A']
        d.text((M + 10, y), f'{tab}', font=f_body, fill=0)
        d.text((M + 480, y), f"Present: {s['P']}    Absent: {s['A']}    Total: {s['P'] + s['A']}", font=f_body, fill=0)
        y += 32
    y += 8
    d.line([M, y, W - M, y], fill=160, width=1)
    y += 14
    d.text((M + 10, y), f'Overall total', font=f_body, fill=0)
    d.text((M + 480, y), f'Present: {tot_p}    Absent: {tot_a}    Total: {tot_p + tot_a}', font=f_body, fill=0)
    y += 48

    abs_items = sorted([x for x in final_items if x['final'] == 'A'], key=lambda x: (x['rec']['tab'], x['rec']['sl']))
    d.text((M, y), f'Absent students ({len(abs_items)})', font=f_h2, fill=0)
    y += 40
    if not abs_items:
        d.text((M + 10, y), 'None — all matched students are marked Present.', font=f_body, fill=40)
    else:
        for x in abs_items:
            if y > H - M - 40:
                im, d, y = new_page()
                d.text((M, y), 'Absent students (continued)', font=f_h2, fill=0)
                y += 44
            r = x['rec']
            d.text((M, y), f"{r['tab']}", font=f_small, fill=60)
            d.text((M + 200, y), f"{r['sl']}", font=f_body, fill=0)
            d.text((M + 290, y), f"{r['roll']}", font=f_body, fill=0)
            d.text((M + 500, y), f"{r['name'][:46]}", font=f_body, fill=0)
            d.line([M, y + 30, W - M, y + 30], fill=210, width=1)
            y += 36

    buf = io.BytesIO()
    pages[0].save(buf, 'PDF', resolution=200, save_all=True, append_images=pages[1:])
    return buf.getvalue()


def _sessions_dir(base_dir=None):
    base = base_dir or os.path.dirname(os.path.abspath(__file__))
    d = os.path.join(base, 'runs', 'sessions')
    os.makedirs(d, mode=0o700, exist_ok=True)
    security.secure_chmod(os.path.dirname(d), is_dir=True)
    security.secure_chmod(d, is_dir=True)
    return d


def save_session(book_bytes, book_name, reviewer, final_items, base_dir=None):
    """Save current review decisions to an owner-only JSON snapshot in runs/sessions/."""
    sdir = _sessions_dir(base_dir)
    ts = datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
    safe_wb = security.sanitize_filename(book_name, 'roster.xlsx')
    fname = f'session_{ts}.json'
    path = os.path.join(sdir, fname)
    payload = {
        'saved_at': datetime.datetime.now().isoformat(timespec='seconds'),
        'workbook': safe_wb,
        'workbook_hash': workbook_hash(book_bytes),
        'reviewer': security.sanitize_text(reviewer),
        'decisions': {
            x['rec']['uid']: {
                'tab': x['rec']['tab'],
                'sl': x['rec']['sl'],
                'roll': x['rec']['roll'],
                'name': x['rec']['name'],
                'final': x['final'],
                'why': x['why'],
            }
            for x in final_items
        },
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=2)
    security.secure_chmod(path)
    return fname


def list_sessions(book_bytes, base_dir=None):
    """List saved sessions matching the current workbook hash."""
    sdir = _sessions_dir(base_dir)
    wh = workbook_hash(book_bytes)
    out = []
    for fn in sorted(os.listdir(sdir), reverse=True):
        if not fn.endswith('.json'):
            continue
        p = os.path.join(sdir, fn)
        try:
            with open(p, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if data.get('workbook_hash') == wh:
                out.append((fn, data))
        except Exception:
            continue
    return out


def dry_run_google_sheet(url_or_id, creds_info, tab_results):
    """Read-only preview showing exact cells that would be written/overwritten/missing."""
    import gspread
    from google.oauth2.service_account import Credentials
    sheet_id = security.validate_sheet_id(url_or_id)
    scopes = ['https://www.googleapis.com/auth/spreadsheets.readonly']
    creds = Credentials.from_service_account_info(creds_info, scopes=scopes)
    gc = gspread.authorize(creds)
    sh = gc.open_by_key(sheet_id)
    ws_map = {ws.title.strip().lower(): ws for ws in sh.worksheets()}
    preview = {}
    for tab, (students, final) in tab_results.items():
        ws = ws_map.get(tab.strip().lower())
        if ws is None:
            preview[tab] = {'error': f'Tab "{tab}" not found in Google Sheet'}
            continue
        vals = ws.get_all_values()
        hdr_row = roll_col = sig_col = None
        for r_idx, row in enumerate(vals[:15]):
            low = [str(v).lower() for v in row]
            rc = next((i for i, t in enumerate(low) if 'roll' in t), None)
            sc = next((i for i, t in enumerate(low) if 'signature' in t), None)
            if rc is not None and sc is not None:
                hdr_row, roll_col, sig_col = r_idx, rc, sc
                break
        if hdr_row is None:
            preview[tab] = {'error': f'No Roll/Signature columns in "{ws.title}"'}
            continue
        row_by_roll = {}
        for r_idx in range(hdr_row + 1, len(vals)):
            if roll_col < len(vals[r_idx]):
                rk = str(vals[r_idx][roll_col]).strip().removesuffix('.0')
                if rk:
                    row_by_roll[rk] = r_idx
        col_letter = openpyxl.utils.get_column_letter(sig_col + 1)
        p_cnt = a_cnt = overwrites = missing = unchanged = 0
        for sl, mark in final.items():
            if mark not in ('P', 'A'):
                continue
            roll = students[sl][2].strip().removesuffix('.0')
            r_idx = row_by_roll.get(roll)
            if r_idx is None:
                missing += 1
                continue
            old = vals[r_idx][sig_col].strip() if sig_col < len(vals[r_idx]) else ''
            if old == mark:
                unchanged += 1
            elif old != '':
                overwrites += 1
            if mark == 'P':
                p_cnt += 1
            else:
                a_cnt += 1
        preview[tab] = {
            'sheet_tab': ws.title,
            'col': col_letter,
            'P': p_cnt,
            'A': a_cnt,
            'overwrites': overwrites,
            'unchanged': unchanged,
            'missing': missing,
        }
    return preview
