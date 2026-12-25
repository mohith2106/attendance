"""Keyboard-first Flask frontend for Lab attendance.
Calls tick.py, security.py, and reports.py unchanged.
Binds strictly to 127.0.0.1 with CSRF protection and owner-only session files.
"""

import base64
import hashlib
import io
import json
import os
import secrets
import uuid
import zipfile
import cv2
from flask import Flask, jsonify, render_template, request, send_file, session
import reports
import security
import tick

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET_KEY') or secrets.token_hex(32)
app.config['MAX_CONTENT_LENGTH'] = 60 * 1024 * 1024
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# In-memory store keyed by random server-side session token (local single-user desktop app)
STORE = {}
DEFAULT_SA_KEY = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'service_account.json')


def _get_sid():
    sid = session.get('sid')
    if not sid or sid not in STORE:
        sid = uuid.uuid4().hex
        session['sid'] = sid
        session['csrf'] = secrets.token_hex(16)
        STORE[sid] = {
            'book_bytes': None,
            'book_name': '',
            'master': None,
            'uploads': [],        # list of per-file upload dicts
            'saved_rows': None,   # list of synthesized items when resuming without photos
            'decisions': {},      # uid -> 'P'|'A' (preserved across add/remove)
            'gs_preview': None,   # (sheet_id, decisions_hash, preview_report)
        }
    return sid, STORE[sid]


def _check_csrf():
    tok = request.headers.get('X-CSRF-Token', '')
    return bool(tok and secrets.compare_digest(tok, session.get('csrf', '')))


def _img_data_url(arr, quality=84):
    if arr is None or arr.size == 0:
        return ''
    ok, buf = cv2.imencode('.jpg', cv2.cvtColor(arr, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        return ''
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.tobytes()).decode('ascii')


def _decisions_hash(items, decisions):
    pairs = sorted((it['rec']['uid'], decisions.get(it['rec']['uid'], it['final'])) for it in items)
    return hashlib.sha256(json.dumps(pairs).encode('utf-8')).hexdigest()[:16]


def _build_records_for_slice(tab, sl_slice):
    return [
        {
            'uid': f'{tab}::{r}',
            'tab': tab,
            'row': r,
            'col': c,
            'sl': sl,
            'roll': roll,
            'roll_key': tick._norm_roll(roll),
            'name': nm,
            'name_key': tick._norm_name(nm),
        }
        for sl, (r, c, roll, nm) in sl_slice
    ]


def _recompute(st):
    """Deduplicate all resolved uploads, catch conflicts, and build JSON-ready state."""
    master = st['master']
    raw = []
    previews = []
    page_status = []
    errors = []
    manual_pages = []

    for up in st['uploads']:
        uid_up = up['id']
        if not up['ok']:
            errors.append(up['message'])
            page_status.append({
                'upload_id': uid_up,
                'name': up['name'],
                'ok': False,
                'needs_manual': False,
                'message': up['message'],
            })
            continue

        # A file can contain multiple pages (e.g., multi-page PDF or TIFF)
        up_manual = [pg for pg in up['pages'] if pg.get('needs_manual')]
        if up_manual:
            for pg in up_manual:
                manual_pages.append({
                    'upload_id': uid_up,
                    'page_id': pg['page_id'],
                    'name': pg['label'],
                    'row_count': len(pg['rs']),
                    'preview_url': pg['preview_url'],
                })
                page_status.append({
                    'upload_id': uid_up,
                    'page_id': pg['page_id'],
                    'name': pg['label'],
                    'ok': False,
                    'needs_manual': True,
                    'row_count': len(pg['rs']),
                    'message': f'Could not match roll numbers automatically ({len(pg["rs"])} rows found). Pick the batch and first student below, or retake this page.',
                })
        ok_pages = [pg for pg in up['pages'] if not pg.get('needs_manual')]
        for pg in ok_pages:
            for lbl, url in pg['previews']:
                previews.append({'label': lbl, 'url': url})
            raw.extend(pg['items'])
            if not up_manual or len(ok_pages) > 0:
                page_status.append({
                    'upload_id': uid_up,
                    'page_id': pg.get('page_id', ''),
                    'name': pg['label'],
                    'ok': True,
                    'needs_manual': False,
                    'message': pg['message'],
                })

    if not raw and st.get('saved_rows'):
        raw.extend(st['saved_rows'])

    by_uid, dedup, dups = {}, [], 0
    conflict_uids = set()
    for it in raw:
        uid = it['rec']['uid']
        # Clone mutable fields so recomputing never mutates stored upload items
        cur = dict(it)
        if uid in by_uid:
            prev = by_uid[uid]
            if prev['mark'] == cur['mark']:
                dups += 1
                continue
            prev['mark'] = None
            prev['why'] = 'two pages disagree'
            conflict_uids.add(uid)
            continue
        by_uid[uid] = cur
        dedup.append(cur)

    # Clear stale decisions for newly conflicted rows so nothing is pre-selected
    for cuid in conflict_uids:
        st['decisions'].pop(cuid, None)

    items = []
    for it in dedup:
        uid = it['rec']['uid']
        if it['mark'] is None:
            final = st['decisions'].get(uid) if uid not in conflict_uids else None
        else:
            final = st['decisions'].get(uid, it['mark'])
        items.append({**it, 'final': final})

    # Also build tab roster hints for manual-match dropdowns
    manual_students = {}
    if master and manual_pages:
        for t in master['tabs']:
            ti = sorted(master['by_tab'][t].items())
            manual_students[t] = [
                {'idx': i, 'sl': sl, 'roll': roll, 'name': nm}
                for i, (sl, (_, _, roll, nm)) in enumerate(ti)
            ]

    matched_uids = {it['rec']['uid'] for it in items}
    missing = reports.unaccounted_students(master, matched_uids) if master else []

    rows_json = []
    for i, it in enumerate(items):
        rec = it['rec']
        crop = it.get('crop')
        rows_json.append({
            'id': i,
            'uid': rec['uid'],
            'tab': rec['tab'],
            'sl': rec['sl'],
            'roll': rec['roll'],
            'name': rec['name'],
            'auto': it['mark'],
            'final': it['final'],
            'why': it['why'],
            'file': it['file'],
            'group': 'check' if it['mark'] is None else ('absent' if it['mark'] == 'A' else 'present'),
            'crop': _img_data_url(crop, 82) if crop is not None else '',
            'zoom': _img_data_url(reports.zoom_checkbox_strip(crop), 84) if crop is not None else '',
        })

    return {
        'items': items,
        'errors': errors,
        'manual_pages': manual_pages,
        'payload': {
            'pages': page_status,
            'previews': previews,
            'rows': rows_json,
            'duplicate_skipped': dups,
            'missing_count': len(missing),
            'missing': [{'tab': r['tab'], 'sl': r['sl'], 'roll': r['roll'], 'name': r['name']} for r in missing[:200]],
            'has_errors': bool(errors),
            'has_manual': bool(manual_pages),
            'manual_pages': manual_pages,
            'manual_students': manual_students,
            'tabs': [
                {
                    'name': t,
                    'count': len(master['by_tab'][t]),
                    'sl_order': [
                        {'uid': f'{t}::{r}', 'sl': sl, 'row': r, 'roll': roll, 'name': nm}
                        for sl, (r, _, roll, nm) in sorted(master['by_tab'][t].items())
                    ],
                }
                for t in master['tabs']
            ] if master else [],
        },
    }


def _process_one_upload(data, safe_name, master, blank_as_check):
    """Parse one uploaded image/PDF into an upload dict without mutating global state."""
    upload_id = uuid.uuid4().hex[:12]
    try:
        security.validate_scan_bytes(data, safe_name)
    except ValueError as e:
        return {
            'id': upload_id,
            'name': safe_name,
            'ok': False,
            'message': f'Could not read ({e}). Export as JPG, PNG or PDF and try again.',
            'pages': [],
        }

    if data[:5] == b'%PDF-':
        try:
            dig = tick.read_digital_pdf(data, safe_name, master, blank_as_check=blank_as_check)
        except ValueError as e:
            return {
                'id': upload_id,
                'name': safe_name,
                'ok': False,
                'message': f'Retake or check PDF: {e}.',
                'pages': [],
            }
        if dig is not None:
            dig_items, dig_previews = dig
            return {
                'id': upload_id,
                'name': safe_name,
                'ok': True,
                'pages': [{
                    'page_id': uuid.uuid4().hex[:8],
                    'label': safe_name,
                    'needs_manual': False,
                    'message': f'Read {len(dig_items)} rows across {len(dig_previews)} page(s).',
                    'previews': [(lbl, _img_data_url(im, 80)) for lbl, im in dig_previews],
                    'items': dig_items,
                }],
            }

    try:
        pages = tick.load_images(data, safe_name)
    except ValueError as e:
        return {
            'id': upload_id,
            'name': safe_name,
            'ok': False,
            'message': f'Retake {safe_name}: {e}.',
            'pages': [],
        }

    parsed_pages = []
    for p_label, arr in pages:
        page_id = uuid.uuid4().hex[:8]
        try:
            page, im, rs = tick.read_image(arr)
        except ValueError as e:
            # Store as a failed entry so the user can remove/retake just this file
            return {
                'id': upload_id,
                'name': safe_name,
                'ok': False,
                'message': f'Retake {p_label}: {e}. Lay flat in even light with the whole table in view.',
                'pages': [],
            }
        if blank_as_check:
            for r in rs:
                if r['why'] == 'blank':
                    r['mark'] = None

        matched_recs, note = (None, '')
        if page is not None:
            for t in master['tabs']:
                items_t = sorted(master['by_tab'][t].items())
                sl_slice = items_t[page * tick.PER:(page + 1) * tick.PER]
                if sl_slice:
                    matched_recs = _build_records_for_slice(t, sl_slice)
                    note = f'{t} (page {page + 1})'
                    break
        else:
            matched_recs, note = tick.match_page_to_master(rs, master)

        if not matched_recs:
            preview_im = tick.label(im, rs, [f'#{i + 1}' for i in range(len(rs))])
            parsed_pages.append({
                'page_id': page_id,
                'label': p_label,
                'needs_manual': True,
                'im': im,
                'rs': rs,
                'preview_url': _img_data_url(preview_im, 76),
                'previews': [],
                'items': [],
                'message': f'Could not match {p_label} automatically.',
            })
            continue

        rs_use = rs[:len(matched_recs)]
        items = [
            {'file': p_label, 'rec': rec, 'mark': r['mark'], 'why': r['why'], 'crop': r['crop']}
            for rec, r in zip(matched_recs, rs_use)
        ]
        prev_url = _img_data_url(tick.label(im, rs_use, [r['roll'] for r in matched_recs]), 80)
        parsed_pages.append({
            'page_id': page_id,
            'label': p_label,
            'needs_manual': False,
            'previews': [(f'{p_label} — {note}', prev_url)],
            'items': items,
            'message': f'Read {len(rs_use)} rows ({note}).',
        })

    return {'id': upload_id, 'name': safe_name, 'ok': True, 'pages': parsed_pages}


def _has_local_sa():
    return os.path.exists(DEFAULT_SA_KEY)


def _load_sa_creds(file_storage=None):
    if file_storage is not None:
        return security.validate_service_account(file_storage.read())
    if _has_local_sa():
        with open(DEFAULT_SA_KEY, 'rb') as kf:
            return security.validate_service_account(kf.read())
    raise ValueError('Upload service_account.json first.')


@app.get('/')
def index():
    _, _ = _get_sid()
    return render_template('index.html', csrf=session['csrf'], papers=list(tick.PAPERS), has_local_key=_has_local_sa())


@app.get('/api/state')
def get_state():
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'pages': [], 'previews': [], 'rows': [], 'duplicate_skipped': 0, 'missing_count': 0, 'missing': [], 'has_errors': False, 'has_manual': False, 'manual_pages': [], 'manual_students': {}, 'tabs': []})
    return jsonify(_recompute(st)['payload'])


@app.post('/api/roster')
def upload_roster():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    f = request.files.get('roster')
    if not f:
        return jsonify({'error': 'Choose a student list (.xlsx) first.'}), 400
    data = f.read()
    try:
        safe_name = security.validate_xlsx_bytes(data, f.filename)
        tabs = tick.valid_tabs(io.BytesIO(data))
    except ValueError as e:
        return jsonify({'error': f'{e}. Upload a valid .xlsx student list.'}), 400
    if not tabs:
        return jsonify({'error': 'No batch tabs found. Each tab needs Roll (or ID) and Signature headings.'}), 400
    master = tick.build_master_roster(data, tabs=tabs)
    sanity = reports.check_workbook_sanity(data, master)
    saved = reports.list_sessions(data)
    _, st = _get_sid()
    st['book_bytes'] = data
    st['book_name'] = safe_name
    st['master'] = master
    st['uploads'] = []
    st['saved_rows'] = None
    st['decisions'] = {}
    st['gs_preview'] = None
    return jsonify({
        'workbook': safe_name,
        'total': len(master['records']),
        'tabs': [{'name': t, 'count': len(master['by_tab'][t])} for t in master['tabs']],
        'sanity': {
            'duplicate_count': len(sanity['duplicate_rolls']),
            'missing_names': len(sanity['missing_names']),
            'prefilled': len(sanity['prefilled']),
            'skipped_tabs': sanity['skipped_tabs'],
        },
        'saved_sessions': [
            {'filename': fn, 'saved_at': d.get('saved_at', ''), 'count': len(d.get('decisions', {})), 'reviewer': d.get('reviewer', '')}
            for fn, d in saved
        ],
    })


@app.get('/api/printable/<tab>')
def printable_pdf(tab):
    _, st = _get_sid()
    if not st['master'] or tab not in st['master']['by_tab']:
        return jsonify({'error': 'Upload a roster first.'}), 400
    paper = request.args.get('paper', 'A4')
    if paper not in tick.PAPERS:
        paper = 'A4'
    pdf_bytes, _ = tick.make_pdf(st['master']['by_tab'][tab], tab, paper=paper)
    safe = security.sanitize_filename(f'tick_sheets_{tab.strip()}_{paper}.pdf')
    return send_file(io.BytesIO(pdf_bytes), mimetype='application/pdf', as_attachment=True, download_name=safe)


@app.get('/api/printable-all')
def printable_all_zip():
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload a roster first.'}), 400
    paper = request.args.get('paper', 'A4')
    if paper not in tick.PAPERS:
        paper = 'A4'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for tab in st['master']['tabs']:
            pdf_bytes, _ = tick.make_pdf(st['master']['by_tab'][tab], tab, paper=paper)
            safe = security.sanitize_filename(f'tick_sheets_{tab.strip().replace(" ", "_")}_{paper}.pdf')
            zf.writestr(safe, pdf_bytes)
    buf.seek(0)
    return send_file(buf, mimetype='application/zip', as_attachment=True, download_name=f'all_tick_sheets_{paper}.zip')


@app.post('/api/scans')
def upload_scans():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload the roster workbook in Step 1 first.'}), 400
    files = request.files.getlist('scans')
    if not files:
        return jsonify({'error': 'Choose at least one photo or PDF.'}), 400
    blank_as_check = request.form.get('blank_as_check') == '1'
    append = request.form.get('append') == '1'
    defer_state = request.form.get('defer_state') == '1'
    replace_id = request.form.get('replace_id', '').strip()

    if not append and not replace_id:
        st['uploads'] = []
        st['saved_rows'] = None
        st['decisions'] = {}
    elif append:
        st['saved_rows'] = None

    added = []
    for f in files:
        data = f.read()
        safe_name = security.sanitize_filename(f.filename)
        up = _process_one_upload(data, safe_name, st['master'], blank_as_check)
        if replace_id:
            idx = next((i for i, u in enumerate(st['uploads']) if u['id'] == replace_id), None)
            if idx is not None:
                st['uploads'][idx] = up
                replace_id = ''
            else:
                st['uploads'].append(up)
        else:
            st['uploads'].append(up)
        added.append({'id': up['id'], 'name': up['name'], 'ok': up['ok']})

    st['gs_preview'] = None
    if defer_state:
        return jsonify({'added': added})
    payload = _recompute(st)['payload']
    payload['added'] = added
    return jsonify(payload)


@app.post('/api/match-page')
def match_page():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload a roster first.'}), 400
    body = request.get_json(silent=True) or {}
    upload_id = str(body.get('upload_id', ''))
    page_id = str(body.get('page_id', ''))
    tab = str(body.get('tab', ''))
    try:
        start_idx = int(body.get('start_idx', 0))
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid starting student index.'}), 400

    if tab not in st['master']['by_tab']:
        return jsonify({'error': 'Unknown batch tab.'}), 400
    up = next((u for u in st['uploads'] if u['id'] == upload_id), None)
    if not up or not up['ok']:
        return jsonify({'error': 'Page not found.'}), 404
    pg = next((p for p in up['pages'] if p.get('page_id') == page_id), None)
    if not pg or not pg.get('needs_manual'):
        return jsonify({'error': 'This page does not need manual matching.'}), 400

    tab_items = sorted(st['master']['by_tab'][tab].items())
    if start_idx < 0 or start_idx >= len(tab_items):
        return jsonify({'error': 'Starting student index is out of range.'}), 400
    rs = pg['rs']
    sl_slice = tab_items[start_idx:start_idx + len(rs)]
    matched_recs = _build_records_for_slice(tab, sl_slice)
    rs_use = rs[:len(matched_recs)]
    note = f'{tab} (selected manually)'
    pg['items'] = [
        {'file': pg['label'], 'rec': rec, 'mark': r['mark'], 'why': r['why'], 'crop': r['crop']}
        for rec, r in zip(matched_recs, rs_use)
    ]
    pg['previews'] = [(f'{pg["label"]} — {note}', _img_data_url(tick.label(pg['im'], rs_use, [r['roll'] for r in matched_recs]), 80))]
    pg['message'] = f'Read {len(rs_use)} rows ({note}).'
    pg['needs_manual'] = False
    pg.pop('im', None)
    pg.pop('rs', None)
    st['gs_preview'] = None
    return jsonify(_recompute(st)['payload'])


@app.delete('/api/scans/<upload_id>')
def delete_scan(upload_id):
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    before = len(st['uploads'])
    st['uploads'] = [u for u in st['uploads'] if u['id'] != upload_id]
    if len(st['uploads']) == before:
        return jsonify({'error': 'File not found.'}), 404
    st['gs_preview'] = None
    return jsonify(_recompute(st)['payload'])


@app.post('/api/scans/clear')
def clear_scans():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    st['uploads'] = []
    st['saved_rows'] = None
    st['decisions'] = {}
    st['gs_preview'] = None
    return jsonify(_recompute(st)['payload'])


@app.get('/api/history')
def get_history():
    """Read-only list of past saved runs from runs/ (newest first, no file paths exposed)."""
    runs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'runs')
    entries = []
    if os.path.isdir(runs_dir):
        for fn in sorted(os.listdir(runs_dir), reverse=True):
            if not fn.endswith('.json'):
                continue
            full = os.path.join(runs_dir, fn)
            if not os.path.isfile(full):
                continue
            try:
                with open(full, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                entries.append({
                    'saved_at': str(d.get('timestamp') or d.get('saved_at') or fn.replace('.json', '')),
                    'workbook': str(d.get('workbook', '')),
                    'reviewer': str(d.get('reviewer', '')),
                    'target': str(d.get('target', 'xlsx')),
                    'tabs': d.get('tabs') or d.get('summary') or {},
                    'overrides': len(d.get('overrides') or []),
                })
            except Exception:
                continue
            if len(entries) >= 50:
                break
    return jsonify({'history': entries})


@app.get('/api/sessions')
def list_saved_sessions():
    _, st = _get_sid()
    if not st['book_bytes']:
        return jsonify({'sessions': []})
    saved = reports.list_sessions(st['book_bytes'])
    return jsonify({
        'sessions': [
            {'filename': fn, 'saved_at': d.get('saved_at', ''), 'count': len(d.get('decisions', {})), 'reviewer': d.get('reviewer', '')}
            for fn, d in saved
        ]
    })


@app.post('/api/session/save')
def save_current_session():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    if not st['book_bytes']:
        return jsonify({'error': 'Upload a roster first.'}), 400
    body = request.get_json(silent=True) or {}
    reviewer = security.sanitize_text(body.get('reviewer', ''))
    decisions = body.get('decisions') or {}
    comp = _recompute(st)
    if not comp['items']:
        return jsonify({'error': 'Nothing to save yet.'}), 400
    final_items = []
    for it in comp['items']:
        uid = it['rec']['uid']
        mark = decisions.get(uid, it['final'])
        if mark in ('P', 'A'):
            st['decisions'][uid] = mark
        else:
            mark = None
        final_items.append({**it, 'final': mark})
    fn = reports.save_session(st['book_bytes'], st['book_name'], reviewer, final_items)
    saved = reports.list_sessions(st['book_bytes'])
    return jsonify({
        'saved_file': fn,
        'sessions': [
            {'filename': sfn, 'saved_at': d.get('saved_at', ''), 'count': len(d.get('decisions', {})), 'reviewer': d.get('reviewer', '')}
            for sfn, d in saved
        ],
    })


@app.post('/api/session/load')
def load_saved_session():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    if not st['book_bytes'] or not st['master']:
        return jsonify({'error': 'Upload the matching roster workbook first.'}), 400
    body = request.get_json(silent=True) or {}
    req_fn = os.path.basename(str(body.get('filename', '')))
    matches = dict(reports.list_sessions(st['book_bytes']))
    if req_fn not in matches:
        return jsonify({'error': 'Saved session not found for this workbook.'}), 404
    data_s = matches[req_fn]
    saved_map = data_s.get('decisions') or {}
    for uid, d in saved_map.items():
        if d.get('final') in ('P', 'A'):
            st['decisions'][uid] = d['final']

    if not st['uploads']:
        rec_by_uid = {rec['uid']: rec for rec in st['master']['records']}
        st['saved_rows'] = [
            {
                'file': 'saved session',
                'rec': rec_by_uid[uid],
                'mark': d.get('final') if d.get('final') in ('P', 'A') else None,
                'why': d.get('why', 'saved'),
                'crop': None,
            }
            for uid, d in saved_map.items()
            if uid in rec_by_uid
        ]
    st['gs_preview'] = None
    payload = _recompute(st)['payload']
    payload['loaded_count'] = len(saved_map)
    payload['loaded_reviewer'] = data_s.get('reviewer', '')
    return jsonify(payload)


def _validate_and_finalize(st, payload):
    if not st['book_bytes']:
        return None, (jsonify({'error': 'Upload a roster first.'}), 400)
    comp = _recompute(st)
    if not comp['items']:
        return None, (jsonify({'error': 'Nothing to export yet.'}), 400)
    reviewer = security.sanitize_text(payload.get('reviewer', ''))
    confirmed = bool(payload.get('confirmed'))
    decisions = payload.get('decisions') or {}
    if not reviewer or not confirmed:
        return None, (jsonify({'error': 'Enter your name and confirm the paper check first.'}), 400)
    if comp['errors'] or comp['manual_pages']:
        return None, (jsonify({'error': 'Fix or remove unreadable/unmatched pages before exporting.'}), 400)

    final_items, overrides = [], []
    tab_summaries = {}
    for it in comp['items']:
        uid = it['rec']['uid']
        mark = decisions.get(uid, it['final'])
        if mark not in ('P', 'A'):
            return None, (jsonify({'error': 'Some rows still need checking. Pick P or A for every row.'}), 400)
        st['decisions'][uid] = mark
        final_items.append({**it, 'final': mark})
        t = it['rec']['tab']
        tab_summaries.setdefault(t, {'P': 0, 'A': 0, 'CHECK': 0})
        tab_summaries[t][mark] += 1
        if mark != it['mark']:
            overrides.append({
                'tab': t,
                'sl': it['rec']['sl'],
                'roll': it['rec']['roll'],
                'name': it['rec']['name'],
                'auto': it['mark'] or 'CHECK',
                'final': mark,
            })
    return (comp['items'], final_items, tab_summaries, overrides, reviewer, decisions), None


def _build_tab_results(tab_summaries, final_items):
    tab_results = {}
    for t in tab_summaries:
        st_map = {x['rec']['sl']: (x['rec']['row'], x['rec']['col'], x['rec']['roll'], x['rec']['name']) for x in final_items if x['rec']['tab'] == t}
        fin_map = {x['rec']['sl']: x['final'] for x in final_items if x['rec']['tab'] == t and x['final'] in ('P', 'A')}
        tab_results[t] = (st_map, fin_map)
    return tab_results


@app.post('/api/gs/preview')
def gs_preview():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page.'}), 403
    _, st = _get_sid()
    sheet_url = request.form.get('sheet_url', '').strip()
    decisions_raw = request.form.get('decisions', '{}')
    try:
        decisions = json.loads(decisions_raw)
    except ValueError:
        decisions = {}
    payload = {
        'reviewer': request.form.get('reviewer', ''),
        'confirmed': request.form.get('confirmed') == '1',
        'decisions': decisions,
    }
    res, err = _validate_and_finalize(st, payload)
    if err:
        return err
    raw_items, final_items, tab_summaries, _, _, _ = res
    try:
        sheet_id = security.validate_sheet_id(sheet_url)
        creds = _load_sa_creds(request.files.get('service_account'))
        rep = reports.dry_run_google_sheet(sheet_url, creds, _build_tab_results(tab_summaries, final_items))
    except Exception as e:
        st['gs_preview'] = None
        return jsonify({'error': f'Preview failed ({type(e).__name__}): {e}'}), 400
    d_hash = _decisions_hash(raw_items, decisions)
    st['gs_preview'] = (sheet_id, d_hash)
    return jsonify({'preview': rep, 'sheet_id': sheet_id})


@app.post('/api/gs/sync')
def gs_sync():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page.'}), 403
    _, st = _get_sid()
    sheet_url = request.form.get('sheet_url', '').strip()
    decisions_raw = request.form.get('decisions', '{}')
    try:
        decisions = json.loads(decisions_raw)
    except ValueError:
        decisions = {}
    payload = {
        'reviewer': request.form.get('reviewer', ''),
        'confirmed': request.form.get('confirmed') == '1',
        'decisions': decisions,
    }
    res, err = _validate_and_finalize(st, payload)
    if err:
        return err
    raw_items, final_items, tab_summaries, overrides, reviewer, _ = res
    try:
        sheet_id = security.validate_sheet_id(sheet_url)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    d_hash = _decisions_hash(raw_items, decisions)
    if st.get('gs_preview') != (sheet_id, d_hash):
        return jsonify({'error': 'Run "Preview changes (dry run)" for this sheet and these decisions first.'}), 400
    try:
        creds = _load_sa_creds(request.files.get('service_account'))
        rep = tick.sync_google_sheet(sheet_id, creds, _build_tab_results(tab_summaries, final_items))
        jp, _ = tick.save_audit_log(reviewer, st['book_name'], tab_summaries, overrides, target='google_sheet')
        st['gs_preview'] = None
    except Exception as e:
        return jsonify({'error': f'Google Sheets update failed ({type(e).__name__}): {e}'}), 400
    return jsonify({'report': rep, 'audit_log': os.path.basename(jp)})


@app.post('/api/export')
def export_file():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page.'}), 403
    _, st = _get_sid()
    payload = request.get_json(silent=True) or {}
    fmt = payload.get('format', 'xlsx')
    res, err = _validate_and_finalize(st, payload)
    if err:
        return err
    _, final_items, tab_summaries, overrides, reviewer, _ = res

    if fmt == 'csv':
        data = reports.build_absentee_csv(final_items, tab_summaries)
        return send_file(io.BytesIO(data), mimetype='text/csv', as_attachment=True, download_name='absentees_summary.csv')
    if fmt == 'pdf':
        data = reports.build_summary_pdf(st['book_name'], reviewer, tab_summaries, final_items)
        return send_file(io.BytesIO(data), mimetype='application/pdf', as_attachment=True, download_name='attendance_summary.pdf')

    tick.save_audit_log(reviewer, st['book_name'], tab_summaries, overrides, target='xlsx')
    filled = tick.export_master(io.BytesIO(st['book_bytes']), final_items)
    return send_file(
        io.BytesIO(filled),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='attendance_filled.xlsx',
    )


if __name__ == '__main__':
    port = int(os.environ.get('PORT', '5050'))
    app.run(host='127.0.0.1', port=port, debug=False)
