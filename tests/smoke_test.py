"""Automated QA & smoke tests for security, WCAG contrast, JS syntax, HTML IDs,
disk auto-save across restarts, opt-in phone upload hardening, and Flask routes.
Uses only synthetic in-memory/temp data — never reads or modifies real runs/.
"""

import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from unittest.mock import patch
import cv2
import numpy as np
import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import reports   # noqa: E402
import security  # noqa: E402
import tick      # noqa: E402
import web       # noqa: E402


def _make_synthetic_xlsx():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Batch <A>'
    ws.append(['Sl No', 'Roll No', 'Student Name', 'Signature'])
    ws.append([1, '24001', 'Alice <Test> & Co', ''])
    ws.append([2, '24002', 'Bob Example', ''])
    ws2 = wb.create_sheet('Batch B')
    ws2.append(['Sl No', 'Roll No', 'Student Name', 'Signature'])
    ws2.append([1, '24003', 'Charlie Sample', ''])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_ticked_jpg(xlsx_bytes):
    master = tick.build_master_roster(xlsx_bytes, tabs=['Batch <A>'])
    _, pages = tick.make_pdf(master['by_tab']['Batch <A>'], 'Batch <A>', paper='A4')
    arr = np.array(pages[0].convert('RGB'))
    # Row 1: P ticked; Row 2: both ticked (must stay CHECK / None)
    cv2.line(arr, (tick.PX + 8, tick.TOP + 8), (tick.PX + 38, tick.TOP - 8), (0, 0, 0), 4)
    y2 = tick.TOP + tick.STEP
    cv2.line(arr, (tick.PX + 8, y2 + 8), (tick.PX + 38, y2 - 8), (0, 0, 0), 4)
    cv2.line(arr, (tick.AX + 8, y2 + 8), (tick.AX + 38, y2 - 8), (0, 0, 0), 4)
    ok, jpg = cv2.imencode('.jpg', cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
    assert ok
    return jpg.tobytes()


def _contrast_ratio(hex1, hex2):
    def lum(h):
        h = h.lstrip('#')
        rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    l1, l2 = sorted([lum(hex1), lum(hex2)], reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_contrast():
    pairs = [
        ('light text/bg', '#14161A', '#F6F7F9'),
        ('light text2/surface', '#525866', '#FFFFFF'),
        ('light accent btn', '#FFFFFF', '#1D4ED8'),
        ('light ok btn', '#FFFFFF', '#166534'),
        ('light bad btn', '#FFFFFF', '#991B1B'),
        ('dark text/bg', '#EEF2F7', '#0D1117'),
        ('dark text2/surface', '#9AA6B6', '#151B23'),
        ('dark accent btn', '#081222', '#6EA8FE'),
        ('dark ok btn', '#081A11', '#5FD397'),
        ('dark bad btn', '#22090B', '#FF8585'),
        ('dark warn/surface', '#F5C451', '#151B23'),
    ]
    for label, fg, bg in pairs:
        ratio = _contrast_ratio(fg, bg)
        assert ratio >= 4.5, f'Low contrast {label}: {ratio:.2f}:1'
    print(f'[OK] Contrast checks passed ({len(pairs)} pairs, all >= 4.5:1)')


def test_security_helpers():
    assert security.sanitize_filename('../../etc/passwd') == 'passwd'
    assert security.csv_safe('=SUM(A1)').startswith("'")
    assert security.validate_sheet_id('https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/edit') == '1AbCdEfGhIjKlMnOpQrStUvWxYz012345'
    assert security.verify_password('secret123', 'secret123') is True
    assert security.verify_password('wrong', 'secret123') is False
    print('[OK] security.py helpers passed')


def test_static_and_js_syntax():
    css = open(os.path.join(ROOT, 'static', 'style.css'), encoding='utf-8').read()
    assert css.count('--on-ok: #081A11;') >= 2
    assert css.count('--on-bad: #22090B;') >= 2
    assert 'filter: none !important' in css
    assert '[hidden] { display: none !important; }' in css

    js_path = os.path.join(ROOT, 'static', 'app.js')
    js = open(js_path, encoding='utf-8').read()
    assert 'function esc(' in js
    for line_no, line in enumerate(js.splitlines(), 1):
        if '<' in line and '>' in line:
            for bad in ('${r.name}', '${t.name}', '${p.message}', '${r.roll}', '${r.why}', '${p.label}', '${m.name}', '${mp.name}'):
                assert bad not in line, f'Unescaped HTML interpolation on line {line_no}: {bad}'

    # Verify every static getElementById() exists in index.html or is injected in app.js
    html = open(os.path.join(ROOT, 'templates', 'index.html'), encoding='utf-8').read()
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_created_ids = set(re.findall(r'id=\\"([^\\"]+)\\"|id="([^"]+)"', js))
    known_ids = html_ids | {a or b for a, b in js_created_ids}
    referenced = set(re.findall(r"getElementById\('([^']+)'\)", js))
    missing = sorted(referenced - known_ids)
    assert not missing, f'JS references missing DOM IDs: {missing}'

    # Real JS syntax check via macOS JavaScriptCore if available
    jsc = '/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc'
    if os.path.exists(jsc):
        wrapper = 'new Function(' + repr(js) + '); print("JSC_OK");'
        with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as tf:
            tf.write(wrapper)
            tpath = tf.name
        try:
            proc = subprocess.run([jsc, tpath], capture_output=True, text=True)
            assert proc.returncode == 0 and 'JSC_OK' in proc.stdout, f'JS syntax error:\n{proc.stdout}\n{proc.stderr}'
        finally:
            os.remove(tpath)
        print('[OK] Static CSS, XSS, DOM ID cross-check & JSC JS syntax passed')
    else:
        print('[OK] Static CSS, XSS & DOM ID cross-check passed (jsc not available)')


def test_legacy_archived():
    assert not os.path.exists(os.path.join(ROOT, 'app.py')), 'Duplicate root app.py should be archived'
    assert os.path.exists(os.path.join(ROOT, 'legacy', 'app_streamlit.py'))
    print('[OK] Duplicate Streamlit frontend cleanly archived under legacy/')


def test_flask_e2e_and_autosave():
    xlsx = _make_synthetic_xlsx()
    jpg = _make_ticked_jpg(xlsx)

    with tempfile.TemporaryDirectory() as td:
        sess_dir = os.path.join(td, 'sessions')
        active_dir = os.path.join(td, 'active_state')
        os.makedirs(sess_dir, mode=0o700)
        os.makedirs(active_dir, mode=0o700)
        with patch.object(web, '_active_state_dir', return_value=active_dir), \
             patch.object(web, '_metrics_path', return_value=os.path.join(td, 'admin_metrics.json')), \
             patch.object(reports, '_sessions_dir', return_value=sess_dir), \
             patch.object(tick, 'save_audit_log', return_value=(os.path.join(td, 'a.json'), os.path.join(td, 'a.csv'))):
            client = web.app.test_client()
            r = client.get('/')
            assert r.status_code == 200
            csrf = re.search(r'name="csrf-token" content="([^"]+)"', r.get_data(as_text=True)).group(1)
            hdr = {'X-CSRF-Token': csrf}

            # CSRF enforced
            assert client.post('/api/roster').status_code == 403

            # Upload roster + printable PDF/ZIP
            r = client.post('/api/roster', headers=hdr, data={'roster': (io.BytesIO(xlsx), 'test_roster.xlsx')}, content_type='multipart/form-data')
            assert r.status_code == 200 and r.get_json()['total'] == 3
            assert client.get('/api/printable/Batch%20%3CA%3E?paper=A4').data[:5] == b'%PDF-'
            with zipfile.ZipFile(io.BytesIO(client.get('/api/printable-all?paper=A4').data)) as zf:
                assert len(zf.namelist()) == 2

            # Invalid scan fails gracefully and can be removed
            rb = client.post('/api/scans', headers=hdr, data={'scans': (io.BytesIO(b'bad'), 'blur.jpg'), 'append': '1'}, content_type='multipart/form-data').get_json()
            assert rb['has_errors'] is True
            assert client.delete(f"/api/scans/{rb['pages'][0]['upload_id']}", headers=hdr).get_json()['has_errors'] is False

            # Upload real ticked ArUco sheet -> row 1 P, row 2 CHECK (never pre-selected)
            d = client.post('/api/scans', headers=hdr, data={'scans': (io.BytesIO(jpg), 'p1.jpg'), 'append': '1'}, content_type='multipart/form-data').get_json()
            assert len(d['rows']) == 2
            by_sl = {x['sl']: x for x in d['rows']}
            assert by_sl[1]['auto'] == 'P'
            assert by_sl[2]['auto'] is None and by_sl[2]['final'] is None

            # Auto-save decision & simulate server restart (wipe web.STORE)
            assert client.post('/api/autosave/decisions', headers=hdr, json={
                'decisions': {by_sl[2]['uid']: 'A'},
                'reviewer': 'Prof. Demo',
                'exam_date': '25 Dec 2026',
            }).status_code == 200
            web.STORE.clear()

            # New browser session sees unfinished auto-save and restores everything
            c2 = web.app.test_client()
            csrf2 = re.search(r'name="csrf-token" content="([^"]+)"', c2.get('/').get_data(as_text=True)).group(1)
            hdr2 = {'X-CSRF-Token': csrf2}
            st_empty = c2.get('/api/state').get_json()
            assert st_empty['autosave'] is not None and st_empty['autosave']['row_count'] == 2
            resumed = c2.post('/api/autosave/resume', headers=hdr2).get_json()
            assert resumed['reviewer'] == 'Prof. Demo' and resumed['exam_date'] == '25 Dec 2026'
            r_by_sl = {x['sl']: x for x in resumed['rows']}
            assert r_by_sl[2]['final'] == 'A'

            # Export .xlsx / .csv / .pdf + history
            decs = {x['uid']: x['final'] for x in resumed['rows']}
            for fmt in ('xlsx', 'csv', 'pdf'):
                rx = c2.post('/api/export', headers=hdr2, json={'format': fmt, 'reviewer': 'Prof. Demo', 'confirmed': True, 'decisions': decs})
                assert rx.status_code == 200 and len(rx.data) > 100
            assert c2.get('/api/history').status_code == 200
            assert c2.post('/api/autosave/clear', headers=hdr2).status_code == 200
            assert c2.get('/api/state').get_json()['autosave'] is None

            # Test Google Sheets hash lock (without valid dry-run preview -> 400)
            rgs = c2.post('/api/gs/sync', headers=hdr2, data={'sheet_url': '1AbCdEfGhIjKlMnOpQrStUvWxYz012345', 'reviewer': 'Prof. Demo', 'confirmed': '1', 'decisions': '{}'})
            assert rgs.status_code == 400

            # Test phone mode hardening (LAN blocked from coordinator, token required for phone)
            with patch.object(web, 'PHONE_MODE', True):
                tok = web.PHONE_TOKEN
                c_lan = web.app.test_client()
                lan = {'REMOTE_ADDR': '192.168.1.50'}
                assert c_lan.get('/', environ_base=lan).status_code == 403
                assert c_lan.get('/api/history', environ_base=lan).status_code == 403
                assert c_lan.get('/phone/wrong-token', environ_base=lan).status_code == 403
                rp = c_lan.get(f'/phone/{tok}', environ_base=lan)
                assert rp.status_code == 200
                body_p = rp.get_data(as_text=True)
                assert 'Alice' not in body_p and '24001' not in body_p  # zero student data on phone page!

                # Rotate token invalidates old link immediately
                c_loc = web.app.test_client()
                csrf_l = re.search(r'name="csrf-token" content="([^"]+)"', c_loc.get('/').get_data(as_text=True)).group(1)
                c_loc.post('/api/phone/rotate', headers={'X-CSRF-Token': csrf_l})
                assert c_lan.get(f'/phone/{tok}', environ_base=lan).status_code == 403

    print('[OK] Flask E2E, auto-save restart recovery, GS lock & phone hardening passed')


def test_duplicate_50_vs_25_conflict_detection():
    """Exact reproduction: two files of the same students (50 A vs 25 A)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'TOP Batch'
    ws.append(['Sl No', 'Roll No', 'Student Name', 'Signature'])
    for i in range(1, 61):
        ws.append([i, f'24{i:03d}', f'Student {i}', ''])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx = buf.getvalue()

    def make_page(absent_set, fname):
        master = tick.build_master_roster(xlsx, tabs=['TOP Batch'])
        recs = [
            {'uid': f'TOP Batch::{r}', 'tab': 'TOP Batch', 'row': r, 'col': c, 'sl': sl, 'roll': roll, 'name': nm}
            for sl, (r, c, roll, nm) in sorted(master['by_tab']['TOP Batch'].items())
        ]
        items = [
            {'file': fname, 'rec': rec, 'mark': 'A' if rec['sl'] in absent_set else 'P',
             'why': 'absent ticked' if rec['sl'] in absent_set else 'present ticked', 'crop_url': '', 'zoom_url': ''}
            for rec in recs
        ]
        return {'id': fname, 'name': fname, 'ok': True, 'pages': [
            {'page_id': fname, 'label': fname, 'needs_manual': False, 'message': '', 'previews': [], 'items': items}
        ]}

    st = web._empty_state()
    st['book_bytes'] = xlsx
    st['book_name'] = 'test.xlsx'
    st['master'] = tick.build_master_roster(xlsx, tabs=['TOP Batch'])

    up50 = make_page(set(range(1, 51)), '50_absent.pdf')
    up25 = make_page(set(range(1, 26)), '25_absent.pdf')
    st['uploads'] = [up50, up25]
    p = web._recompute(st)['payload']

    assert p['conflict_count'] == 25, p['conflict_count']
    assert len(p['overlaps']) == 1
    ov = p['overlaps'][0]
    assert (ov['shared'], ov['agree'], ov['disagree']) == (60, 35, 25), ov
    assert (ov['a_a'], ov['a_p'], ov['b_a'], ov['b_p']) == (50, 10, 25, 35), ov
    assert all(pg['has_conflict'] is True for pg in p['pages'])

    a_cnt = sum(1 for r in p['rows'] if r['auto'] == 'A')
    p_cnt = sum(1 for r in p['rows'] if r['auto'] == 'P')
    c_cnt = sum(1 for r in p['rows'] if r['auto'] is None)
    assert (a_cnt, p_cnt, c_cnt) == (25, 10, 25), (a_cnt, p_cnt, c_cnt)
    conf_row = next(r for r in p['rows'] if r['sl'] == 30)
    assert '50_absent.pdf: A' in conf_row['conflict_detail'] and '25_absent.pdf: P' in conf_row['conflict_detail']

    # Removing wrong file restores exact 50 A, 10 P, 0 conflicts
    st['uploads'] = [up50]
    p_one = web._recompute(st)['payload']
    assert p_one['conflict_count'] == 0 and len(p_one['overlaps']) == 0
    assert sum(1 for r in p_one['rows'] if r['auto'] == 'A') == 50
    assert sum(1 for r in p_one['rows'] if r['auto'] == 'P') == 10

    # Two identical copies flagged as duplicate (not green)
    up50_dup = make_page(set(range(1, 51)), '50_absent_copy.pdf')
    st['uploads'] = [up50, up50_dup]
    p_dup = web._recompute(st)['payload']
    assert p_dup['conflict_count'] == 0 and p_dup['overlaps'][0]['disagree'] == 0
    assert all(pg['has_duplicate'] is True for pg in p_dup['pages'])
    print('[OK] 50-vs-25 conflict, exact P/A math, removal restore & duplicate detection passed')


def test_admin_portal():
    with tempfile.TemporaryDirectory() as td:
        mp = os.path.join(td, 'admin_metrics.json')
        with patch.object(web, '_metrics_path', return_value=mp):
            # Localhost without password
            c = web.app.test_client()
            r = c.get('/admin')
            assert r.status_code == 200 and 'Project stats' in r.get_data(as_text=True)
            assert c.get('/api/admin/stats').status_code == 200
            assert c.get('/admin/export.csv').status_code == 200
            # LAN always blocked even on /admin
            assert c.get('/admin', environ_base={'REMOTE_ADDR': '192.168.1.50'}).status_code == 403

            # With ADMIN_PASSWORD set -> locked until correct password
            with patch.dict(os.environ, {'ADMIN_PASSWORD': 'test-admin-pw'}):
                c2 = web.app.test_client()
                rl = c2.get('/admin')
                assert rl.status_code == 200 and 'Admin sign in' in rl.get_data(as_text=True)
                assert c2.get('/api/admin/stats').status_code == 401
                assert c2.post('/admin/login', data={'password': 'wrong'}).status_code == 401
                assert c2.post('/admin/login', data={'password': 'test-admin-pw'}).status_code == 200
                assert c2.get('/api/admin/stats').status_code == 200
                # Reset metrics enforces CSRF
                assert c2.post('/api/admin/reset-metrics').status_code == 403
                web.ADMIN_FAILS = 0
                web.ADMIN_LOCK_UNTIL = 0.0
    print('[OK] /admin portal, auth lock, CSV export & LAN block passed')


def test_new_safety_and_guide():
    # Image quality warning on dark & blurry images
    dark = np.full((200, 200, 3), 40, dtype=np.uint8)
    w_dark = web._image_quality_warnings(dark)
    assert any('blurry' in w.lower() for w in w_dark)
    assert any('dark' in w.lower() for w in w_dark)

    # Guide route + manual entry + unknown IDs + metadata autosave + prune CSRF
    xlsx = _make_synthetic_xlsx()
    with tempfile.TemporaryDirectory() as td:
        active_dir = os.path.join(td, 'active_state')
        os.makedirs(active_dir, mode=0o700)
        with patch.object(web, '_active_state_dir', return_value=active_dir), \
             patch.object(web, '_metrics_path', return_value=os.path.join(td, 'admin_metrics.json')):
            c = web.app.test_client()
            assert c.get('/guide').status_code == 200
            csrf = re.search(r'name="csrf-token" content="([^"]+)"', c.get('/').get_data(as_text=True)).group(1)
            hdr = {'X-CSRF-Token': csrf}
            assert c.post('/api/roster', headers=hdr, data={'roster': (io.BytesIO(xlsx), 'r.xlsx')}, content_type='multipart/form-data').status_code == 200
            rm = c.post('/api/manual-entry', headers=hdr, json={'tab': 'Batch <A>', 'absent_ids': '24002, 99999'})
            assert rm.status_code == 200
            dm = rm.get_json()
            assert dm['unknown_ids'] == ['99999']
            by_sl = {x['sl']: x for x in dm['rows']}
            assert by_sl[1]['auto'] == 'P' and by_sl[2]['auto'] == 'A'
            assert c.post('/api/autosave/decisions', headers=hdr, json={'subject': 'DSA Lab', 'room': 'Lab 302', 'walk_ins': '24999 Late'}).status_code == 200
            web.STORE.clear()
            c2 = web.app.test_client()
            csrf2 = re.search(r'name="csrf-token" content="([^"]+)"', c2.get('/').get_data(as_text=True)).group(1)
            resumed = c2.post('/api/autosave/resume', headers={'X-CSRF-Token': csrf2}).get_json()
            assert resumed['subject'] == 'DSA Lab' and resumed['room'] == 'Lab 302' and '24999' in resumed['walk_ins']
            assert c2.post('/api/admin/prune').status_code == 403
            assert c2.post('/api/admin/prune', headers={'X-CSRF-Token': csrf2}).status_code == 200
    print('[OK] Quality warnings, manual entry, metadata autosave, /guide & prune CSRF passed')


def test_qr_multitab_aruco_and_hosted_mode():
    import qr_svg
    # 1. Pure-Python QR code decodes cleanly via OpenCV
    for u in ('http://192.168.1.42:5050/phone/abc123XYZ_456-7890', 'https://tickline.example/' + 'x' * 95):
        mat = qr_svg.encode_matrix(u)
        b, sc = 4, 6
        img = np.full(((len(mat) + 2 * b) * sc, (len(mat) + 2 * b) * sc), 255, np.uint8)
        for r, row in enumerate(mat):
            for c, v in enumerate(row):
                if v:
                    img[(r + b) * sc:(r + b + 1) * sc, (c + b) * sc:(c + b + 1) * sc] = 0
        dec, _, _ = cv2.QRCodeDetector().detectAndDecode(img)
        assert dec == u, f'QR decode mismatch: {dec!r} != {u!r}'
    svg = qr_svg.render_svg('http://10.0.0.5:5050/phone/testtok123')
    assert svg.startswith('<svg') and svg.endswith('</svg>')

    # 2. Multi-tab ArUco IDs + backward compatibility (tab 0 keeps legacy code=0)
    students = {i: (i + 1, 'C', f'24{i:03d}', f'Person {i}') for i in range(1, 6)}
    for t_idx in (0, 1, 2):
        _, pages = tick.make_pdf(students, f'Tab {t_idx}', tab_idx=t_idx)
        rgb = np.array(pages[0].convert('RGB'))
        code, _, rs = tick.read_image(rgb)
        assert code == t_idx * tick.ARUCO_TAB_STRIDE, f'expected code {t_idx * tick.ARUCO_TAB_STRIDE}, got {code}'
        assert tick.decode_aruco_code(code) == (t_idx, 0)
        assert len(rs) == tick.PER

    # 2b. Verify /api/scans auto-routes tab 2 ArUco PDF to the exact right tab (Batch <B>)
    xlsx = _make_synthetic_xlsx()
    with tempfile.TemporaryDirectory() as td:
        active_dir = os.path.join(td, 'active_state')
        os.makedirs(active_dir, mode=0o700)
        with patch.object(web, '_active_state_dir', return_value=active_dir), \
             patch.object(web, '_metrics_path', return_value=os.path.join(td, 'admin_metrics.json')):
            c = web.app.test_client()
            csrf = re.search(r'name="csrf-token" content="([^"]+)"', c.get('/').get_data(as_text=True)).group(1)
            hdr = {'X-CSRF-Token': csrf}
            assert c.post('/api/roster', headers=hdr, data={'roster': (io.BytesIO(xlsx), 'r.xlsx')}, content_type='multipart/form-data').status_code == 200
            r_meta = c.get('/api/state').get_json()
            tabs = [t['name'] for t in r_meta['tabs']]
            if len(tabs) >= 2:
                pdf_b = c.get(f'/api/printable/{tabs[1]}?style=aruco').data
                rs_up = c.post('/api/scans', headers=hdr, data={'scans': (io.BytesIO(pdf_b), 'tab2.pdf')}, content_type='multipart/form-data')
                assert rs_up.status_code == 200
                up_data = rs_up.get_json()
                matched_tabs = {row['tab'] for row in up_data['rows']}
                assert matched_tabs == {tabs[1]}, f'Expected tab {tabs[1]}, got {matched_tabs}'

    # 3. Verify /api/phone/qr.svg in PHONE_MODE=1 and 404 when off
    with patch.object(web, 'PHONE_MODE', False):
        assert web.app.test_client().get('/api/phone/qr.svg').status_code == 404
    with patch.object(web, 'PHONE_MODE', True):
        rq = web.app.test_client().get('/api/phone/qr.svg')
        assert rq.status_code == 200 and 'svg' in rq.content_type and b'<svg' in rq.data

    # 4. Hosted mode (APP_PASSWORD): /healthz public, login gate + lockout, per-session isolation
    with tempfile.TemporaryDirectory() as td:
        with patch.dict(os.environ, {'APP_PASSWORD': 'test-deploy-password'}), \
             patch.object(web, 'ROOT_DIR', td):
            web.APP_AUTH_STATE.clear()
            c = web.app.test_client()
            assert c.get('/healthz').status_code == 200
            assert c.get('/').status_code == 302
            assert c.get('/api/state').status_code == 401
            for _ in range(4):
                assert c.post('/login', data={'password': 'wrong'}).status_code == 401
            assert c.post('/login', data={'password': 'wrong'}).status_code == 429
            web.APP_AUTH_STATE.clear()
            c1 = web.app.test_client()
            c2 = web.app.test_client()
            assert c1.post('/login', data={'password': 'test-deploy-password'}).status_code == 302
            assert c2.post('/login', data={'password': 'test-deploy-password'}).status_code == 302
            c1.get('/')
            c2.get('/')
            with web.app.test_request_context('/'):
                web.session['sid'] = 'user-one-sid'
                d1 = web._active_state_dir()
            with web.app.test_request_context('/'):
                web.session['sid'] = 'user-two-sid'
                d2 = web._active_state_dir()
            assert d1 != d2 and d1.startswith(td) and d2.startswith(td)
    print('[OK] QR decode, multi-tab ArUco IDs, /healthz, hosted login gate & session isolation passed')


def test_faint_ink_and_edge_guards():
    from PIL import ImageDraw
    stu = {i: (i + 1, 4, f'24{i:03d}', f'Person {i}') for i in range(1, 10)}
    _, pages = tick.make_pdf(stu, 'Faint Guard Test', tab_idx=0)
    im = pages[0].convert('RGB')
    d = ImageDraw.Draw(im)
    y0 = tick.TOP - tick.BOX // 2
    # Row 1: very faint pencil (gray=210) -> must flag 'faint mark', NOT blank A
    d.line([(tick.PX + 9, y0 + 24), (tick.PX + 18, y0 + 32), (tick.PX + 34, y0 + 12)], fill=(210, 210, 210), width=2)
    # Row 2: very light blue gel -> must flag 'faint mark', NOT blank A
    y1 = y0 + tick.STEP
    d.line([(tick.PX + 9, y1 + 24), (tick.PX + 18, y1 + 32), (tick.PX + 34, y1 + 12)], fill=(195, 210, 245), width=2)
    # Row 3: tick clipping left edge of P -> must flag 'mark near edge', NOT blank A
    y2 = y0 + 2 * tick.STEP
    d.line([(tick.PX - 14, y2 + 18), (tick.PX - 8, y2 + 28), (tick.PX + 4, y2 + 10)], fill=(20, 20, 20), width=3)
    # Row 4: completely blank control -> must stay A ('blank')
    _, _, rs = tick.read_image(np.array(im))
    assert rs[0]['mark'] is None and rs[0]['why'] == 'faint mark', rs[0]
    assert rs[1]['mark'] is None and rs[1]['why'] == 'faint mark', rs[1]
    assert rs[2]['mark'] is None and rs[2]['why'] == 'mark near edge', rs[2]
    assert rs[3]['mark'] == 'A' and rs[3]['why'] == 'blank', rs[3]
    # Ripped / covered ArUco corner (3 of 4 markers) must raise clear retake error (never silent fallback)
    ripped = np.array(im).copy()
    ripped[tick.H - 220:, tick.W - 220:] = (112, 84, 62)
    try:
        tick.read_image(ripped)
        raise AssertionError('Expected ValueError for 3 of 4 ArUco corners')
    except ValueError as e:
        assert '3 of 4' in str(e), str(e)
    # Uncached Excel formula Roll No must be surfaced by check_workbook_sanity()
    wb_f = openpyxl.Workbook()
    ws_f = wb_f.active; ws_f.title = 'T'
    ws_f.append(['Sl No', 'Roll No', 'Student Name', 'Attendance'])
    ws_f.append([1, '24001', 'A', ''])
    ws_f.append([2, '=24002', 'B', ''])
    bf = io.BytesIO(); wb_f.save(bf)
    m_f = tick.build_master_roster(io.BytesIO(bf.getvalue()))
    san_f = reports.check_workbook_sanity(bf.getvalue(), m_f)
    assert len(san_f['uncached_formulas']) == 1, san_f
    # Autosave clear archives unfinished session into History without touching /admin export counts
    with tempfile.TemporaryDirectory() as td:
        active_dir = os.path.join(td, 'runs', 'active_state')
        os.makedirs(active_dir, mode=0o700)
        with patch.object(web, 'ROOT_DIR', td), \
             patch.object(web, '_active_state_dir', return_value=active_dir), \
             patch.object(web, '_metrics_path', return_value=os.path.join(td, 'runs', 'admin_metrics.json')):
            # Create fake admin_metrics.json to verify /api/history excludes it
            with open(os.path.join(td, 'runs', 'admin_metrics.json'), 'w') as mf:
                mf.write('{"counts":{}}')
            ca = web.app.test_client()
            cs = re.search(r'name="csrf-token" content="([^"]+)"', ca.get('/').get_data(as_text=True)).group(1)
            ha = {'X-CSRF-Token': cs}
            assert ca.post('/api/roster', headers=ha, data={'roster': (io.BytesIO(_make_synthetic_xlsx()), 'demo.xlsx')}, content_type='multipart/form-data').status_code == 200
            clr = ca.post('/api/autosave/clear', headers=ha).get_json()
            assert clr['ok'] is True and clr['archived'] is True
            assert ca.get('/api/state').get_json()['autosave'] is None
            hist = ca.get('/api/history').get_json()['history']
            assert len(hist) == 1 and hist[0]['target'] == 'archived' and hist[0]['workbook'] == 'demo.xlsx', hist
            adm_stats = web._build_admin_stats()
            assert adm_stats['counts']['audit_exports'] == 0, adm_stats['counts']
    print('[OK] Faint pencil, light gel, clipped-edge, ripped-corner, uncached-formula & banner/archive guards passed')


def test_assessment_template_pdf_and_xlsx():
    import templates_export
    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = 'TOP Batch'
    ws.append(['Sl No', 'Roll No.', 'Student Name', 'Email ID', 'Batch', 'LAB', 'Signature'])
    for i in range(1, 61):
        ws.append([i, f'240{i:02d}', f'Student {i}', f's{i}@example.com', 'TOP', f'L{(i % 3) + 1}', ''])
    ws2 = wb.create_sheet('Group B')
    ws2.append(['Sl No', 'Roll No', 'Student Name', 'Signature'])
    ws2.append([1, '25001', 'No Extra Cols', ''])
    buf = io.BytesIO(); wb.save(buf); xlsx = buf.getvalue()

    with tempfile.TemporaryDirectory() as td:
        active_dir = os.path.join(td, 'active_state')
        os.makedirs(active_dir, mode=0o700)
        with patch.object(web, '_active_state_dir', return_value=active_dir), \
             patch.object(web, '_metrics_path', return_value=os.path.join(td, 'admin_metrics.json')):
            c = web.app.test_client()
            csrf = re.search(r'name="csrf-token" content="([^"]+)"', c.get('/').get_data(as_text=True)).group(1)
            hdr = {'X-CSRF-Token': csrf}
            assert c.post('/api/roster', headers=hdr, data={'roster': (io.BytesIO(xlsx), 'r.xlsx')}, content_type='multipart/form-data').status_code == 200
            # PDF: 60 rows -> 2 pages (43/page), header repeated, valid %PDF bytes
            rows_top = templates_export.extract_tab_rows(xlsx, 'TOP Batch')
            assert len(rows_top) == 60 and rows_top[0]['email'] == 's1@example.com' and rows_top[0]['batch'] == 'TOP' and rows_top[0]['lab'] == 'L2'
            pdf_b, pages = templates_export.make_template_pdf(rows_top, paper='A4')
            assert len(pages) == 2 and pdf_b.startswith(b'%PDF')
            assert c.get('/api/printable/TOP%20Batch?paper=A4').status_code == 200
            # All-batches PDF zip
            rz = c.get('/api/printable-all?paper=A4')
            assert rz.status_code == 200
            with zipfile.ZipFile(io.BytesIO(rz.data)) as zf:
                assert len(zf.namelist()) == 2
            # Single-batch Excel template
            rx = c.get('/api/printable-xlsx/TOP%20Batch?paper=A4')
            assert rx.status_code == 200
            wbo = openpyxl.load_workbook(io.BytesIO(rx.data))
            wso = wbo['TOP Batch']
            assert wso.cell(1, 1).value == 'Assessment Attendance Template'
            assert [wso.cell(2, ci).value for ci in range(1, 9)] == templates_export.HEADERS
            assert wso.cell(3, 4).value == 's1@example.com' and wso.cell(3, 7).value == '□' and wso.cell(3, 8).value == '□'
            assert wso.print_title_rows in ('1:2', '$1:$2'), repr(wso.print_title_rows)
            assert len(wso.row_breaks.brk) == 1 and wso.row_breaks.brk[0].id == 45
            # Multi-tab Excel template (all batches)
            rxa = c.get('/api/printable-xlsx-all?paper=A4')
            assert rxa.status_code == 200
            wba = openpyxl.load_workbook(io.BytesIO(rxa.data))
            assert wba.sheetnames == ['TOP Batch', 'Group B']
            assert wba['Group B'].cell(3, 4).value in (None, '') and wba['Group B'].cell(3, 6).value in (None, '')
    print('[OK] Assessment Attendance Template PDF (43/page, repeating header) & Excel exports passed')


def test_public_deploy_readiness():
    from werkzeug.security import generate_password_hash
    # Dockerfile must COPY every local Python module used by web.py
    df = open(os.path.join(ROOT, 'Dockerfile'), encoding='utf-8').read()
    for mod in ('web.py', 'tick.py', 'reports.py', 'security.py', 'qr_svg.py', 'templates_export.py'):
        assert mod in df, f'Dockerfile missing {mod}'
    assert 'fonts-dejavu-core' in df
    # Security headers + JSON 404/413 handlers
    c = web.app.test_client()
    r_home = c.get('/')
    assert r_home.headers.get('X-Content-Type-Options') == 'nosniff'
    assert r_home.headers.get('X-Frame-Options') == 'DENY'
    assert r_home.headers.get('Referrer-Policy') == 'same-origin'
    r_404 = c.get('/api/does-not-exist')
    assert r_404.status_code == 404 and r_404.get_json() == {'error': 'Not found.'}
    assert r_404.headers.get('Cache-Control') == 'no-store'
    with web.app.test_request_context('/api/scans'):
        r_413 = web._err_too_large(None)
        assert r_413[1] == 413 and '60 MB' in r_413[0].get_json()['error']
    # Hashed password env var (APP_PASSWORD_HASH) works with zero plaintext env
    pw_hash = generate_password_hash('strong-public-pass-99')
    with patch.dict(os.environ, {'APP_PASSWORD_HASH': pw_hash}, clear=False):
        os.environ.pop('APP_PASSWORD', None)
        web.APP_AUTH_STATE.clear()
        ch = web.app.test_client()
        assert ch.get('/').status_code == 302
        assert ch.post('/login', data={'password': 'wrong'}).status_code == 401
        assert ch.post('/login', data={'password': 'strong-public-pass-99'}).status_code == 302
        assert ch.get('/').status_code == 200
    print('[OK] Dockerfile completeness, security headers, 404/413 JSON & APP_PASSWORD_HASH passed')


if __name__ == '__main__':
    test_contrast()
    test_security_helpers()
    test_static_and_js_syntax()
    test_legacy_archived()
    test_duplicate_50_vs_25_conflict_detection()
    test_flask_e2e_and_autosave()
    test_admin_portal()
    test_new_safety_and_guide()
    test_qr_multitab_aruco_and_hosted_mode()
    test_faint_ink_and_edge_guards()
    test_assessment_template_pdf_and_xlsx()
    test_public_deploy_readiness()
    print('ALL QA & SMOKE TESTS PASSED')
