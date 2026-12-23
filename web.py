"""Optional keyboard-first Flask frontend for Lab attendance.
Calls tick.py, security.py, and reports.py unchanged.
Binds strictly to 127.0.0.1 with CSRF protection and owner-only session files.
"""

import base64
import io
import os
import secrets
import uuid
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
            'items': [],
            'previews': [],
            'errors': [],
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


@app.get('/')
def index():
    _, _ = _get_sid()
    return render_template('index.html', csrf=session['csrf'], papers=list(tick.PAPERS))


@app.post('/api/roster')
def upload_roster():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    f = request.files.get('roster')
    if not f:
        return jsonify({'error': 'Choose an .xlsx workbook first.'}), 400
    data = f.read()
    try:
        safe_name = security.validate_xlsx_bytes(data, f.filename)
        tabs = tick.valid_tabs(io.BytesIO(data))
    except ValueError as e:
        return jsonify({'error': f'{e}. Upload a valid .xlsx workbook.'}), 400
    if not tabs:
        return jsonify({'error': 'No roster tabs found. Each tab needs Roll (or ID) and Signature headings.'}), 400
    master = tick.build_master_roster(data, tabs=tabs)
    sanity = reports.check_workbook_sanity(data, master)
    _, st = _get_sid()
    st['book_bytes'] = data
    st['book_name'] = safe_name
    st['master'] = master
    st['items'] = []
    st['previews'] = []
    st['errors'] = []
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
    master = st['master']

    raw, previews, page_status, errors = [], [], [], []
    for f in files:
        data = f.read()
        safe_name = security.sanitize_filename(f.filename)
        try:
            security.validate_scan_bytes(data, safe_name)
        except ValueError as e:
            errors.append(f'{safe_name}: {e}.')
            page_status.append({'name': safe_name, 'ok': False, 'message': f'Could not read ({e}). Export as JPG, PNG or PDF and try again.'})
            continue

        if data[:5] == b'%PDF-':
            try:
                dig = tick.read_digital_pdf(data, safe_name, master, blank_as_check=blank_as_check)
            except ValueError as e:
                errors.append(str(e))
                page_status.append({'name': safe_name, 'ok': False, 'message': f'Retake or check PDF: {e}.'})
                continue
            if dig is not None:
                dig_items, dig_previews = dig
                for lbl, im in dig_previews:
                    previews.append({'label': lbl, 'url': _img_data_url(im, 80)})
                page_status.append({'name': safe_name, 'ok': True, 'message': f'Read {len(dig_items)} rows across {len(dig_previews)} page(s).'})
                raw.extend(dig_items)
                continue

        try:
            pages = tick.load_images(data, safe_name)
        except ValueError as e:
            errors.append(f'{safe_name}: {e}')
            page_status.append({'name': safe_name, 'ok': False, 'message': f'Retake {safe_name}: {e}.'})
            continue

        for p_label, arr in pages:
            try:
                page, im, rs = tick.read_image(arr)
            except ValueError as e:
                errors.append(f'{p_label}: {e}')
                page_status.append({'name': p_label, 'ok': False, 'message': f'Retake {p_label}: {e}. Lay flat in even light.'})
                continue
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
                        matched_recs = [
                            {'uid': f'{t}::{r}', 'tab': t, 'row': r, 'col': c, 'sl': sl, 'roll': roll, 'name': nm}
                            for sl, (r, c, roll, nm) in sl_slice
                        ]
                        note = f'{t} (page {page + 1})'
                        break
            else:
                matched_recs, note = tick.match_page_to_master(rs, master)
            if not matched_recs:
                errors.append(f'{p_label}: could not match roll numbers.')
                page_status.append({'name': p_label, 'ok': False, 'message': f'Could not match {p_label} to roster. Retake with roll numbers visible.'})
                continue
            rs_use = rs[:len(matched_recs)]
            previews.append({'label': f'{p_label} — {note}', 'url': _img_data_url(tick.label(im, rs_use, [r['roll'] for r in matched_recs]), 80)})
            page_status.append({'name': p_label, 'ok': True, 'message': f'Read {len(rs_use)} rows ({note}).'})
            for rec, r in zip(matched_recs, rs_use):
                raw.append({'file': p_label, 'rec': rec, 'mark': r['mark'], 'why': r['why'], 'crop': r['crop']})

    # Deduplicate and flag conflicts
    by_uid, dedup, dups = {}, [], 0
    for it in raw:
        uid = it['rec']['uid']
        if uid in by_uid:
            prev = by_uid[uid]
            if prev['mark'] == it['mark']:
                dups += 1
                continue
            prev['mark'] = None
            prev['why'] = f'conflict ({prev["why"]} vs {it["why"]})'
            continue
        by_uid[uid] = it
        dedup.append(it)

    st['items'] = [{**it, 'final': it['mark']} for it in dedup]
    st['previews'] = previews
    st['errors'] = errors

    matched_uids = {it['rec']['uid'] for it in dedup}
    missing = reports.unaccounted_students(master, matched_uids)

    rows_json = []
    for i, it in enumerate(st['items']):
        rec = it['rec']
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
            'crop': _img_data_url(it['crop'], 82),
            'zoom': _img_data_url(reports.zoom_checkbox_strip(it['crop']), 84),
        })

    return jsonify({
        'pages': page_status,
        'previews': previews,
        'rows': rows_json,
        'duplicate_skipped': dups,
        'missing_count': len(missing),
        'missing': [{'tab': r['tab'], 'sl': r['sl'], 'roll': r['roll'], 'name': r['name']} for r in missing[:200]],
    })


@app.post('/api/export')
def export_file():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page.'}), 403
    _, st = _get_sid()
    if not st['book_bytes'] or not st['items']:
        return jsonify({'error': 'Nothing to export yet.'}), 400
    payload = request.get_json(silent=True) or {}
    fmt = payload.get('format', 'xlsx')
    reviewer = security.sanitize_text(payload.get('reviewer', ''))
    confirmed = bool(payload.get('confirmed'))
    decisions = payload.get('decisions') or {}
    if not reviewer or not confirmed:
        return jsonify({'error': 'Enter your name and confirm the paper check first.'}), 400
    if st['errors']:
        return jsonify({'error': 'Retake or fix unreadable pages before exporting.'}), 400

    final_items, overrides = [], []
    tab_summaries = {}
    for it in st['items']:
        uid = it['rec']['uid']
        mark = decisions.get(uid, it['final'])
        if mark not in ('P', 'A'):
            return jsonify({'error': 'Some rows still need checking. Pick P or A for every row.'}), 400
        final_items.append({**it, 'final': mark})
        t = it['rec']['tab']
        tab_summaries.setdefault(t, {'P': 0, 'A': 0, 'CHECK': 0})
        tab_summaries[t][mark] += 1
        if mark != it['mark']:
            overrides.append({'tab': t, 'sl': it['rec']['sl'], 'roll': it['rec']['roll'], 'name': it['rec']['name'], 'auto': it['mark'] or 'CHECK', 'final': mark})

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
