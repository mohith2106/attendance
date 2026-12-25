"""Automated smoke tests for security, WCAG contrast, Flask API routes, and XSS guards.
Uses only synthetic in-memory data — never reads real rosters or runs/.
"""

import io
import os
import re
import sys
import zipfile
import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import security  # noqa: E402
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
        # Light mode
        ('light text/bg', '#14161A', '#F6F7F9'),
        ('light text2/surface', '#525866', '#FFFFFF'),
        ('light accent btn', '#FFFFFF', '#1D4ED8'),
        ('light ok btn', '#FFFFFF', '#166534'),
        ('light bad btn', '#FFFFFF', '#991B1B'),
        # Dark mode (auto and manual)
        ('dark text/bg', '#E8EAED', '#111315'),
        ('dark text2/surface', '#A8AFB8', '#1A1D21'),
        ('dark accent btn', '#0B1220', '#7AA7FF'),
        ('dark ok btn', '#0B1220', '#5FD397'),
        ('dark bad btn', '#0B1220', '#FF8585'),
        ('dark warn/surface', '#F5C451', '#1A1D21'),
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


def test_static_guards():
    css = open(os.path.join(ROOT, 'static', 'style.css'), encoding='utf-8').read()
    assert '--on-ok: #0B1220;' in css and '--on-bad: #0B1220;' in css
    assert css.count('--on-ok: #0B1220;') >= 2, 'Auto dark mode must define --on-ok'
    assert 'filter: none !important' in css

    js = open(os.path.join(ROOT, 'static', 'app.js'), encoding='utf-8').read()
    assert 'function esc(' in js
    # Ensure no raw unescaped user/roster fields inside HTML tag template literals
    for line_no, line in enumerate(js.splitlines(), 1):
        if '<' in line and '>' in line:
            for bad in ('${r.name}', '${t.name}', '${p.message}', '${r.roll}', '${r.why}', '${p.label}', '${m.name}', '${mp.name}'):
                assert bad not in line, f'Unescaped HTML interpolation on line {line_no}: {bad}'
    print('[OK] Static CSS dark-mode & JS XSS escaping guards passed')


def test_flask_e2e():
    client = web.app.test_client()
    r = client.get('/')
    assert r.status_code == 200
    m = re.search(r'name="csrf-token" content="([^"]+)"', r.get_data(as_text=True))
    assert m, 'Missing CSRF meta tag'
    csrf = m.group(1)
    hdr = {'X-CSRF-Token': csrf}

    # CSRF enforced
    assert client.post('/api/roster').status_code == 403

    # Upload synthetic roster
    xlsx = _make_synthetic_xlsx()
    r = client.post('/api/roster', headers=hdr, data={'roster': (io.BytesIO(xlsx), 'test_roster.xlsx')}, content_type='multipart/form-data')
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()
    assert data['total'] == 3
    assert len(data['tabs']) == 2

    # Printable single tab & all-batches zip
    r_pdf = client.get('/api/printable/Batch%20%3CA%3E?paper=A4')
    assert r_pdf.status_code == 200 and r_pdf.data[:5] == b'%PDF-'

    r_zip = client.get('/api/printable-all?paper=A4')
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.data)) as zf:
        assert len(zf.namelist()) == 2

    # Invalid scan upload fails gracefully with removable upload_id
    r_bad = client.post('/api/scans', headers=hdr, data={'scans': (io.BytesIO(b'not an image'), 'blurry.jpg'), 'append': '1'}, content_type='multipart/form-data')
    assert r_bad.status_code == 200
    d_bad = r_bad.get_json()
    assert d_bad['has_errors'] is True
    assert len(d_bad['pages']) == 1
    up_id = d_bad['pages'][0]['upload_id']

    # Removing just that bad file clears error state cleanly
    r_del = client.delete(f'/api/scans/{up_id}', headers=hdr)
    assert r_del.status_code == 200
    assert r_del.get_json()['has_errors'] is False

    # Export stays locked with no scans
    r_exp = client.post('/api/export', headers=hdr, json={'reviewer': 'Tester', 'confirmed': True, 'decisions': {}})
    assert r_exp.status_code == 400

    # Manual-match endpoint rejects unknown page cleanly
    r_mm = client.post('/api/match-page', headers=hdr, json={'upload_id': 'nope', 'page_id': 'nope', 'tab': 'Batch B', 'start_idx': 0})
    assert r_mm.status_code == 404

    # Session list & History return valid JSON
    assert client.get('/api/sessions').status_code == 200
    r_hist = client.get('/api/history')
    assert r_hist.status_code == 200 and 'history' in r_hist.get_json()

    # Clear scans works
    r_clr = client.post('/api/scans/clear', headers=hdr)
    assert r_clr.status_code == 200
    assert 'sl_order' in r_clr.get_json()['tabs'][0]

    print('[OK] Flask E2E smoke test passed (CSRF, roster, PDF/ZIP, incremental remove, export lock)')


if __name__ == '__main__':
    test_contrast()
    test_security_helpers()
    test_static_guards()
    test_flask_e2e()
    print('ALL SMOKE TESTS PASSED')
