"""Single keyboard-first Flask frontend for Lab attendance.
Calls tick.py, security.py, and reports.py unchanged.
Binds strictly to 127.0.0.1 by default. Opt-in PHONE_MODE=1 enables a private
token-protected upload-only endpoint (/phone/<token>) for local Wi-Fi photos
while blocking non-localhost access to every coordinator route.
"""

import base64
import datetime
import hashlib
import hmac
import io
import json
import os
import secrets
import socket
import uuid
import zipfile
import cv2
import numpy as np
from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, session
import qr_svg
import reports
import security
import templates_export
import tick

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('FLASK_SECRET_KEY') or secrets.token_hex(32)
app.config['MAX_CONTENT_LENGTH'] = 60 * 1024 * 1024
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
TRUST_PROXY = os.environ.get('TRUST_PROXY') == '1'
if os.environ.get('HTTPS') == '1' or TRUST_PROXY:
    app.config['SESSION_COOKIE_SECURE'] = True
if TRUST_PROXY:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SA_KEY = os.path.join(ROOT_DIR, 'service_account.json')
LOCALHOST_IPS = {'127.0.0.1', '::1', 'localhost'}

# Phone upload mode (opt-in via PHONE_MODE=1 / ./run.sh --phone)
PHONE_MODE = os.environ.get('PHONE_MODE') == '1'
PHONE_TOKEN = secrets.token_urlsafe(16)
PHONE_RECEIVED = 0
RUNTIME_PORT = int(os.environ.get('PORT', '5050'))

# Optional hosted/online login gate (set APP_PASSWORD when deploying online)
# When unset (default local Mac mode), behavior stays strictly localhost-only.
APP_AUTH_STATE = {}  # ip -> [fail_count, lock_until_ts]

# Admin auth state (optional ADMIN_PASSWORD)
ADMIN_FAILS = 0
ADMIN_LOCK_UNTIL = 0.0

# In-memory store keyed by random server-side session token + disk auto-save
STORE = {}
ACTIVE_SID = None


def _configured_app_password():
    h = os.environ.get('APP_PASSWORD_HASH', '').strip()
    if h:
        return ('hash', h)
    p = os.environ.get('APP_PASSWORD', '')
    return ('plain', p) if p else None


def _verify_configured_secret(supplied, cfg):
    if not cfg:
        return False
    mode, val = cfg
    if mode == 'hash':
        from werkzeug.security import check_password_hash
        return check_password_hash(val, str(supplied or ''))
    return security.verify_password(supplied, val)


def _active_state_dir():
    base = os.path.join(ROOT_DIR, 'runs', 'active_state')
    if _configured_app_password():
        # Per-browser-session isolation in hosted/multi-user mode
        sid = session.get('sid') or 'anon'
        bucket = hashlib.sha256(str(sid).encode('utf-8')).hexdigest()[:16]
        d = os.path.join(base, bucket)
    else:
        d = base
    os.makedirs(d, mode=0o700, exist_ok=True)
    security.secure_chmod(os.path.dirname(base), is_dir=True)
    security.secure_chmod(base, is_dir=True)
    security.secure_chmod(d, is_dir=True)
    return d


def _active_paths():
    d = _active_state_dir()
    return os.path.join(d, 'active_roster.xlsx'), os.path.join(d, 'active_state.json')


def _empty_state():
    return {
        'book_bytes': None,
        'book_name': '',
        'master': None,
        'uploads': [],
        'saved_rows': None,
        'decisions': {},
        'reviewer': '',
        'exam_date': '',
        'subject': '',
        'room': '',
        'walk_ins': '',
        'blank_as_check': False,
        'gs_preview': None,
    }


def _get_sid():
    global ACTIVE_SID
    sid = session.get('sid')
    if not sid or sid not in STORE:
        sid = uuid.uuid4().hex
        session['sid'] = sid
        session['csrf'] = secrets.token_hex(16)
        STORE[sid] = _empty_state()
    if request.remote_addr in LOCALHOST_IPS:
        ACTIVE_SID = sid
    return sid, STORE[sid]


def _check_csrf():
    tok = request.headers.get('X-CSRF-Token', '')
    return bool(tok and secrets.compare_digest(tok, session.get('csrf', '')))


def _check_phone_token(supplied):
    return bool(PHONE_MODE and supplied and hmac.compare_digest(str(supplied), PHONE_TOKEN))


def _lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('10.255.255.255', 1))
        ip = s.getsockname()[0]
    except Exception:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip


@app.before_request
def _enforce_access_control():
    """Local mode: localhost-only (plus opt-in /phone/<token>).
    Hosted mode (APP_PASSWORD set): requires sign-in with per-session isolation.
    """
    path = request.path or ''
    if path == '/healthz':
        return None
    if PHONE_MODE and (path == f'/phone/{PHONE_TOKEN}' or path == f'/api/phone/{PHONE_TOKEN}/upload'):
        return None
    if _configured_app_password():
        if path in ('/login', '/logout') or path.startswith('/static/'):
            return None
        if session.get('app_ok'):
            return None
        if path.startswith('/api/'):
            return jsonify({'error': 'Sign-in required.'}), 401
        return redirect('/login')
    if request.remote_addr in LOCALHOST_IPS:
        return None
    return jsonify({'error': 'Access restricted to localhost.'}), 403


def _img_data_url(arr, quality=84):
    if arr is None or arr.size == 0:
        return ''
    ok, buf = cv2.imencode('.jpg', cv2.cvtColor(arr, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        return ''
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.tobytes()).decode('ascii')


def _data_url_to_arr(url):
    if not url or ',' not in url:
        return None
    try:
        raw = base64.b64decode(url.split(',', 1)[1])
        arr = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if arr is None:
            return None
        return cv2.cvtColor(arr, cv2.COLOR_BGR2RGB)
    except Exception:
        return None


def _persist_active_state(st, save_roster=False):
    """Persist the active session to owner-only files under runs/active_state/."""
    if not st or not st.get('book_bytes'):
        return
    try:
        r_path, j_path = _active_paths()
        if save_roster or not os.path.exists(r_path):
            tmp_r = r_path + '.tmp'
            with open(tmp_r, 'wb') as f:
                f.write(st['book_bytes'])
            os.replace(tmp_r, r_path)
            security.secure_chmod(r_path)

        ser_uploads = []
        for up in st['uploads']:
            if not up['ok']:
                ser_uploads.append({
                    'id': up['id'], 'name': up['name'], 'ok': False,
                    'message': up.get('message', ''), 'pages': [],
                })
                continue
            ser_pages = []
            for pg in up['pages']:
                if pg.get('needs_manual'):
                    # Store lightweight preview/crops so unmatched pages survive restart
                    ser_pages.append({
                        'page_id': pg['page_id'],
                        'label': pg['label'],
                        'needs_manual': True,
                        'message': pg.get('message', ''),
                        'preview_url': pg.get('preview_url', ''),
                        'im_url': _img_data_url(pg.get('im'), 74),
                        'rs': [
                            {'mark': r['mark'], 'why': r['why'], 'crop_url': r.get('crop_url') or _img_data_url(r.get('crop'), 80),
                             'zoom_url': r.get('zoom_url') or _img_data_url(reports.zoom_checkbox_strip(r.get('crop')), 82)}
                            for r in pg.get('rs', [])
                        ],
                        'previews': [], 'items': [],
                    })
                else:
                    ser_pages.append({
                        'page_id': pg.get('page_id', ''),
                        'label': pg['label'],
                        'needs_manual': False,
                        'message': pg.get('message', ''),
                        'previews': pg.get('previews', []),
                        'items': [
                            {
                                'file': it['file'],
                                'rec': it['rec'],
                                'mark': it['mark'],
                                'why': it['why'],
                                'crop_url': it.get('crop_url', ''),
                                'zoom_url': it.get('zoom_url', ''),
                            }
                            for it in pg.get('items', [])
                        ],
                    })
            ser_uploads.append({'id': up['id'], 'name': up['name'], 'ok': True, 'pages': ser_pages})

        payload = {
            'saved_at': datetime.datetime.now().isoformat(timespec='seconds'),
            'book_name': st['book_name'],
            'reviewer': st.get('reviewer', ''),
            'exam_date': st.get('exam_date', ''),
            'subject': st.get('subject', ''),
            'room': st.get('room', ''),
            'walk_ins': st.get('walk_ins', ''),
            'blank_as_check': bool(st.get('blank_as_check')),
            'decisions': st.get('decisions', {}),
            'uploads': ser_uploads,
            'saved_rows': [
                {
                    'file': it['file'], 'rec': it['rec'], 'mark': it['mark'],
                    'why': it['why'], 'crop_url': '', 'zoom_url': '',
                }
                for it in (st.get('saved_rows') or [])
            ] or None,
        }
        tmp_j = j_path + '.tmp'
        with open(tmp_j, 'w', encoding='utf-8') as f:
            json.dump(payload, f)
        os.replace(tmp_j, j_path)
        security.secure_chmod(j_path)
    except Exception:
        pass


def _autosave_summary():
    r_path, j_path = _active_paths()
    if not (os.path.exists(r_path) and os.path.exists(j_path)):
        return None
    try:
        with open(j_path, 'r', encoding='utf-8') as f:
            d = json.load(f)
        item_count = sum(
            len(pg.get('items', []))
            for up in d.get('uploads', []) if up.get('ok')
            for pg in up.get('pages', []) if not pg.get('needs_manual')
        )
        if not item_count and d.get('saved_rows'):
            item_count = len(d['saved_rows'])
        return {
            'saved_at': str(d.get('saved_at', '')).replace('T', ' '),
            'workbook': d.get('book_name', ''),
            'upload_count': len(d.get('uploads', [])),
            'row_count': item_count,
        }
    except Exception:
        return None


def _restore_active_state(st):
    r_path, j_path = _active_paths()
    if not (os.path.exists(r_path) and os.path.exists(j_path)):
        return False
    with open(r_path, 'rb') as f:
        book_bytes = f.read()
    with open(j_path, 'r', encoding='utf-8') as f:
        d = json.load(f)
    tabs = tick.valid_tabs(io.BytesIO(book_bytes))
    if not tabs:
        return False
    master = tick.build_master_roster(book_bytes, tabs=tabs)
    uploads = []
    for up in d.get('uploads', []):
        if not up.get('ok'):
            uploads.append(up)
            continue
        pages = []
        for pg in up.get('pages', []):
            if pg.get('needs_manual'):
                pg_restored = dict(pg)
                pg_restored['im'] = _data_url_to_arr(pg.get('im_url', ''))
                pages.append(pg_restored)
            else:
                pages.append(pg)
        uploads.append({'id': up['id'], 'name': up['name'], 'ok': True, 'pages': pages})
    st['book_bytes'] = book_bytes
    st['book_name'] = d.get('book_name', 'roster.xlsx')
    st['master'] = master
    st['uploads'] = uploads
    st['saved_rows'] = d.get('saved_rows')
    st['decisions'] = d.get('decisions') or {}
    st['reviewer'] = d.get('reviewer', '')
    st['exam_date'] = d.get('exam_date', '')
    st['subject'] = d.get('subject', '')
    st['room'] = d.get('room', '')
    st['walk_ins'] = d.get('walk_ins', '')
    st['blank_as_check'] = bool(d.get('blank_as_check'))
    st['gs_preview'] = None
    return True


def _archive_active_state():
    """Save a cleared unfinished session into History (runs/archived_*.json) without affecting /admin export counts."""
    r_path, j_path = _active_paths()
    if not os.path.exists(j_path):
        return False
    try:
        with open(j_path, 'r', encoding='utf-8') as f:
            d = json.load(f)
        book_name = str(d.get('book_name') or '').strip()
        if not book_name:
            return False
        decisions = d.get('decisions') or {}
        tab_counts = {}
        seen_uids = set()
        for up in d.get('uploads', []):
            if not up.get('ok'):
                continue
            for pg in up.get('pages', []):
                if pg.get('needs_manual'):
                    continue
                for it in pg.get('items', []):
                    rec = it.get('rec') or {}
                    uid = rec.get('uid')
                    if not uid or uid in seen_uids:
                        continue
                    seen_uids.add(uid)
                    tab = rec.get('tab') or 'Sheet'
                    tab_counts.setdefault(tab, {'P': 0, 'A': 0, 'CHECK': 0})
                    mk = decisions.get(uid, it.get('mark'))
                    if mk == 'P':
                        tab_counts[tab]['P'] += 1
                    elif mk == 'A':
                        tab_counts[tab]['A'] += 1
                    else:
                        tab_counts[tab]['CHECK'] += 1
        # Also save resumable decisions snapshot if workbook + decisions exist
        if os.path.exists(r_path) and decisions:
            try:
                with open(r_path, 'rb') as rf:
                    reports.save_session(rf.read(), d.get('reviewer', ''), decisions)
            except Exception:
                pass
        runs_dir = os.path.join(ROOT_DIR, 'runs')
        os.makedirs(runs_dir, mode=0o700, exist_ok=True)
        security.secure_chmod(runs_dir, is_dir=True)
        now = datetime.datetime.now().isoformat(timespec='seconds')
        stamp = now.replace(':', '-')
        rec_out = {
            'timestamp': now,
            'workbook': book_name,
            'reviewer': str(d.get('reviewer') or ''),
            'target': 'archived',
            'tabs': tab_counts,
            'overrides': [],
            'note': 'Started over before export' if tab_counts else 'Roster only (no scans yet)',
        }
        ap = os.path.join(runs_dir, f'archived_{stamp}_{uuid.uuid4().hex[:6]}.json')
        with open(ap, 'w', encoding='utf-8') as f:
            json.dump(rec_out, f, indent=2)
        security.secure_chmod(ap)
        return True
    except Exception:
        return False


def _clear_active_state(archive=False):
    if archive:
        _archive_active_state()
    r_path, j_path = _active_paths()
    for p in (r_path, j_path):
        try:
            if os.path.exists(p):
                os.remove(p)
        except OSError:
            pass


# ── Local aggregate-only admin metrics (zero student names/rolls) ─────────────
def _metrics_path():
    d = os.path.join(ROOT_DIR, 'runs')
    os.makedirs(d, mode=0o700, exist_ok=True)
    security.secure_chmod(d, is_dir=True)
    return os.path.join(d, 'admin_metrics.json')


def _default_metrics():
    return {
        'counts': {
            'roster_uploads': 0,
            'scan_files': 0,
            'scan_errors': 0,
            'conflicts_caught': 0,
            'duplicates_caught': 0,
            'phone_uploads': 0,
            'exports_xlsx': 0,
            'exports_csv': 0,
            'exports_pdf': 0,
            'gs_syncs': 0,
            'sessions_saved': 0,
        },
        'daily_events': {},  # YYYY-MM-DD -> count
        'recent': [],        # last 60 aggregate-only events
    }


def _load_metrics():
    p = _metrics_path()
    if not os.path.exists(p):
        return _default_metrics()
    try:
        with open(p, 'r', encoding='utf-8') as f:
            d = json.load(f)
        base = _default_metrics()
        base['counts'].update(d.get('counts') or {})
        base['daily_events'] = dict(d.get('daily_events') or {})
        base['recent'] = list(d.get('recent') or [])
        return base
    except Exception:
        return _default_metrics()


def _save_metrics(m):
    p = _metrics_path()
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(m, f, indent=2)
    os.replace(tmp, p)
    security.secure_chmod(p)


def _record_event(kind, count_key=None, detail='', count_inc=1):
    try:
        m = _load_metrics()
        if count_key:
            m['counts'][count_key] = int(m['counts'].get(count_key, 0)) + int(count_inc)
        day = datetime.date.today().isoformat()
        m['daily_events'][day] = int(m['daily_events'].get(day, 0)) + 1
        m['recent'].insert(0, {
            'time': datetime.datetime.now().isoformat(timespec='seconds'),
            'event': kind,
            'detail': security.sanitize_text(detail, max_len=120),
        })
        m['recent'] = m['recent'][:60]
        _save_metrics(m)
    except Exception:
        pass


def _configured_admin_password():
    h = os.environ.get('ADMIN_PASSWORD_HASH', '').strip()
    if h:
        return ('hash', h)
    val = os.environ.get('ADMIN_PASSWORD', '').strip()
    return ('plain', val) if val else None


def _is_admin_authed():
    if not _configured_admin_password():
        return True
    return bool(session.get('admin_ok'))


def _build_admin_stats():
    """Combine aggregate metrics with historical runs/audit_*.json (no PII exposed)."""
    m = _load_metrics()
    runs_dir = os.path.join(ROOT_DIR, 'runs')
    audit_runs = []
    tot_p = tot_a = tot_overrides = tot_students = 0
    unique_reviewers = set()
    unique_workbooks = set()
    daily_runs = {}
    targets = {'xlsx': 0, 'google_sheet': 0, 'csv': m['counts']['exports_csv'], 'pdf': m['counts']['exports_pdf']}

    if os.path.isdir(runs_dir):
        for fn in sorted(os.listdir(runs_dir), reverse=True):
            if not fn.startswith('audit_') or not fn.endswith('.json'):
                continue
            try:
                with open(os.path.join(runs_dir, fn), 'r', encoding='utf-8') as f:
                    d = json.load(f)
            except Exception:
                continue
            ts = str(d.get('timestamp', ''))
            day = ts[:10]
            if len(day) == 10:
                daily_runs[day] = daily_runs.get(day, 0) + 1
            tabs = d.get('tabs') or {}
            rp = sum(int(s.get('P', 0)) for s in tabs.values())
            ra = sum(int(s.get('A', 0)) for s in tabs.values())
            ov = len(d.get('overrides') or [])
            tot_p += rp
            tot_a += ra
            tot_students += rp + ra
            tot_overrides += ov
            rev = str(d.get('reviewer', '')).strip()
            wb = str(d.get('workbook', '')).strip()
            if rev:
                unique_reviewers.add(rev.lower())
            if wb:
                unique_workbooks.add(wb.lower())
            tgt = str(d.get('target', 'xlsx'))
            targets[tgt] = targets.get(tgt, 0) + 1
            audit_runs.append({
                'timestamp': ts.replace('T', ' '),
                'workbook': wb,
                'reviewer': rev,
                'target': tgt,
                'batches': len(tabs),
                'P': rp,
                'A': ra,
                'overrides': ov,
            })

    sess_dir = os.path.join(runs_dir, 'sessions')
    saved_sessions_count = len([f for f in os.listdir(sess_dir) if f.endswith('.json')]) if os.path.isdir(sess_dir) else 0

    # Last 14 calendar days chart data
    today = datetime.date.today()
    chart_14d = []
    for i in range(13, -1, -1):
        day = (today - datetime.timedelta(days=i)).isoformat()
        chart_14d.append({
            'day': day,
            'label': (today - datetime.timedelta(days=i)).strftime('%d %b'),
            'runs': daily_runs.get(day, 0),
            'events': int(m['daily_events'].get(day, 0)),
        })

    total_exports = sum(targets.values())
    override_rate = round((tot_overrides / tot_students) * 100, 1) if tot_students else 0.0
    return {
        'password_protected': bool(_configured_admin_password()),
        'active_sessions': len(STORE),
        'has_autosave': _autosave_summary() is not None,
        'phone_mode': PHONE_MODE,
        'counts': {
            **m['counts'],
            'audit_exports': len(audit_runs),
            'total_exports': total_exports,
            'students_checked': tot_students,
            'present_total': tot_p,
            'absent_total': tot_a,
            'overrides_total': tot_overrides,
            'override_rate': override_rate,
            'unique_reviewers': len(unique_reviewers),
            'unique_workbooks': len(unique_workbooks),
            'saved_sessions': saved_sessions_count,
        },
        'targets': targets,
        'chart_14d': chart_14d,
        'audit_runs': audit_runs[:40],
        'recent_events': m['recent'][:30],
    }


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


def _image_quality_warnings(arr):
    """Non-blocking plain-language warnings for blur, glare, or heavy shadow/darkness."""
    if arr is None or arr.size == 0:
        return []
    try:
        gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY) if arr.ndim == 3 else arr
        h, w = gray.shape[:2]
        sc = min(1.0, 900.0 / max(1, max(h, w)))
        if sc < 1.0:
            gray = cv2.resize(gray, (max(1, int(w * sc)), max(1, int(h * sc))), interpolation=cv2.INTER_AREA)
        warns = []
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        if lap_var < 400.0:
            warns.append('Photo may be blurry — check marks closely or retake holding steady')
        bright_frac = float((gray >= 250).mean())
        mean_l = float(gray.mean())
        if mean_l < 110.0:
            warns.append('Photo looks dark or shadowed — use even light when possible')
        elif bright_frac > 0.72 and float(np.percentile(gray, 5)) > 110.0:
            warns.append('Strong glare or washed-out light detected — check faint ticks carefully')
        return warns
    except Exception:
        return []


def _backup_google_sheet(sheet_id, creds, tab_results):
    """Save current Google Sheet Signature column values locally before overwriting."""
    try:
        import gspread
        from google.oauth2.service_account import Credentials
        gc = gspread.authorize(Credentials.from_service_account_info(creds, scopes=['https://www.googleapis.com/auth/spreadsheets.readonly']))
        sh = gc.open_by_key(sheet_id)
        ws_map = {ws.title.strip().lower(): ws for ws in sh.worksheets()}
        snap = {'timestamp': datetime.datetime.now().isoformat(timespec='seconds'), 'sheet_id': sheet_id, 'tabs': {}}
        for tab in tab_results:
            ws = ws_map.get(tab.strip().lower())
            if ws is not None:
                snap['tabs'][tab] = ws.get_all_values()
        bdir = os.path.join(ROOT_DIR, 'runs', 'gs_backups')
        os.makedirs(bdir, mode=0o700, exist_ok=True)
        security.secure_chmod(bdir, is_dir=True)
        stamp = snap['timestamp'].replace(':', '-')
        bpath = os.path.join(bdir, f'gs_backup_{stamp}.json')
        with open(bpath, 'w', encoding='utf-8') as f:
            json.dump(snap, f)
        security.secure_chmod(bpath)
        return os.path.basename(bpath)
    except Exception:
        return None


def _encode_item(file_label, rec, mark, why, crop):
    return {
        'file': file_label,
        'rec': rec,
        'mark': mark,
        'why': why,
        'crop_url': _img_data_url(crop, 82) if crop is not None else '',
        'zoom_url': _img_data_url(reports.zoom_checkbox_strip(crop), 84) if crop is not None else '',
    }


def _recompute(st):
    """Deduplicate all resolved uploads, catch every overlap/conflict, and build JSON-ready state."""
    master = st['master']
    raw, previews, page_status, errors, manual_pages = [], [], [], [], []
    per_upload_marks = {}   # upload_id -> {'name', 'marks': {uid: set_of_marks}, 'raw_count', 'p', 'a', 'check'}
    sources_by_uid = {}     # uid -> list of {'upload_id', 'file', 'mark'}

    for up in st['uploads']:
        uid_up = up['id']
        if not up['ok']:
            errors.append(up['message'])
            page_status.append({
                'upload_id': uid_up,
                'name': up['name'],
                'ok': False,
                'needs_manual': False,
                'has_conflict': False,
                'has_duplicate': False,
                'stats': None,
                'message': up['message'],
            })
            continue

        up_stat = {'name': up['name'], 'marks': {}, 'raw_count': 0, 'p': 0, 'a': 0, 'check': 0, 'internal_dups': 0, 'internal_conflicts': 0}
        per_upload_marks[uid_up] = up_stat

        up_manual = [pg for pg in up['pages'] if pg.get('needs_manual')]
        for pg in up_manual:
            manual_pages.append({
                'upload_id': uid_up,
                'page_id': pg['page_id'],
                'name': pg['label'],
                'row_count': len(pg.get('rs', [])),
                'preview_url': pg.get('preview_url', ''),
            })
            page_status.append({
                'upload_id': uid_up,
                'page_id': pg['page_id'],
                'name': pg['label'],
                'ok': False,
                'needs_manual': True,
                'has_conflict': False,
                'has_duplicate': False,
                'stats': None,
                'message': f'Could not match roll numbers automatically ({len(pg.get("rs", []))} rows found). Pick the batch and first student below, or retake this page.',
            })
        ok_pages = [pg for pg in up['pages'] if not pg.get('needs_manual')]
        for pg in ok_pages:
            for lbl, url in pg.get('previews', []):
                previews.append({'label': lbl, 'url': url})
            pg_items = pg.get('items', [])
            for it in pg_items:
                u = it['rec']['uid']
                m = it['mark']
                up_stat['raw_count'] += 1
                if u in up_stat['marks']:
                    up_stat['internal_dups'] += 1
                up_stat['marks'].setdefault(u, set()).add(m)
                sources_by_uid.setdefault(u, []).append({'upload_id': uid_up, 'file': up['name'], 'mark': m})
                raw.append((uid_up, it))

            # Compute per-upload unique breakdown after checking internal conflicts
            up_p = up_a = up_c = up_ic = 0
            for u, mset in up_stat['marks'].items():
                if len(mset) > 1:
                    up_ic += 1
                    up_c += 1
                else:
                    only_m = next(iter(mset))
                    if only_m == 'P':
                        up_p += 1
                    elif only_m == 'A':
                        up_a += 1
                    else:
                        up_c += 1
            up_stat['p'], up_stat['a'], up_stat['check'], up_stat['internal_conflicts'] = up_p, up_a, up_c, up_ic

            parts = [f'{len(up_stat["marks"])} rows: {up_p} P, {up_a} A']
            if up_c:
                parts.append(f'{up_c} to check')
            if up_ic:
                parts.append(f'{up_ic} disagree inside this file')
            elif up_stat['internal_dups']:
                parts.append(f'{up_stat["internal_dups"]} repeated inside this file')
            blank_cnt = sum(1 for it in pg_items if it.get('why') == 'blank')
            blank_warn = ''
            if len(pg_items) >= 5 and blank_cnt == len(pg_items):
                blank_warn = f'All {blank_cnt} rows are blank — make sure you did not upload an unmarked sheet.'
            elif len(pg_items) >= 10 and blank_cnt / max(1, len(pg_items)) >= 0.85:
                blank_warn = f'{blank_cnt} of {len(pg_items)} rows are blank — double-check this is the right page.'
            q_warns = list(pg.get('quality_warnings') or [])
            if blank_warn:
                q_warns.append(blank_warn)

            page_status.append({
                'upload_id': uid_up,
                'page_id': pg.get('page_id', ''),
                'name': pg['label'],
                'ok': True,
                'needs_manual': False,
                'has_conflict': up_ic > 0,
                'has_duplicate': up_stat['internal_dups'] > 0 and up_ic == 0,
                'quality_warnings': q_warns,
                'stats': {'unique': len(up_stat['marks']), 'P': up_p, 'A': up_a, 'CHECK': up_c, 'internal_conflicts': up_ic, 'internal_dups': up_stat['internal_dups'], 'blank': blank_cnt},
                'message': ' — '.join(parts) + '.',
            })

    if not raw and st.get('saved_rows'):
        for it in st['saved_rows']:
            raw.append(('saved', it))

    # Cross-file overlap & conflict detection
    overlaps = []
    conflict_upload_ids = set()
    dup_upload_ids = set()
    up_ids = list(per_upload_marks.keys())
    for i in range(len(up_ids)):
        for j in range(i + 1, len(up_ids)):
            ua, ub = up_ids[i], up_ids[j]
            sa, sb = per_upload_marks[ua], per_upload_marks[ub]
            shared = set(sa['marks'].keys()) & set(sb['marks'].keys())
            if not shared:
                continue
            agree = disagree = 0
            for u in shared:
                ma, mb = sa['marks'][u], sb['marks'][u]
                if len(ma) == 1 and len(mb) == 1 and ma == mb:
                    agree += 1
                else:
                    disagree += 1
            overlaps.append({
                'a_id': ua, 'b_id': ub,
                'a_name': sa['name'], 'b_name': sb['name'],
                'a_p': sa['p'], 'a_a': sa['a'], 'a_check': sa['check'],
                'b_p': sb['p'], 'b_a': sb['a'], 'b_check': sb['check'],
                'shared': len(shared), 'agree': agree, 'disagree': disagree,
            })
            if disagree > 0:
                conflict_upload_ids.add(ua)
                conflict_upload_ids.add(ub)
            else:
                dup_upload_ids.add(ua)
                dup_upload_ids.add(ub)

    for ps in page_status:
        uid_up = ps['upload_id']
        if uid_up in conflict_upload_ids:
            ps['has_conflict'] = True
        elif uid_up in dup_upload_ids:
            ps['has_duplicate'] = True

    # Deduplicate rows & record every conflicting source cleanly
    by_uid, dedup, dups = {}, [], 0
    conflict_uids = set()
    for _, it in raw:
        uid = it['rec']['uid']
        cur = dict(it)
        if uid in by_uid:
            prev = by_uid[uid]
            if prev['mark'] == cur['mark']:
                dups += 1
                continue
            prev['mark'] = None
            conflict_uids.add(uid)
            continue
        by_uid[uid] = cur
        dedup.append(cur)

    # Also build exact human-readable conflict source summary per uid
    conflict_details = {}
    for uid in conflict_uids:
        seen_pair = []
        for s in sources_by_uid.get(uid, []):
            lbl = s['mark'] if s['mark'] in ('P', 'A') else 'unclear'
            pair = (s['file'], lbl)
            if pair not in seen_pair:
                seen_pair.append(pair)
        conflict_details[uid] = ' vs '.join(f'{fn}: {lb}' for fn, lb in seen_pair)
        if uid in by_uid:
            by_uid[uid]['why'] = 'two pages disagree'

    # Never pre-select anything for newly conflicted rows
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
        uid = rec['uid']
        rows_json.append({
            'id': i,
            'uid': uid,
            'tab': rec['tab'],
            'sl': rec['sl'],
            'roll': rec['roll'],
            'name': rec['name'],
            'auto': it['mark'],
            'final': it['final'],
            'why': it['why'],
            'conflict_detail': conflict_details.get(uid, ''),
            'file': it['file'],
            'group': 'check' if it['mark'] is None else ('absent' if it['mark'] == 'A' else 'present'),
            'crop': it.get('crop_url', ''),
            'zoom': it.get('zoom_url', ''),
        })

    tabs_payload = [
        {
            'name': t,
            'count': len(master['by_tab'][t]),
            'sl_order': [
                {'uid': f'{t}::{r}', 'sl': sl, 'row': r, 'roll': roll, 'name': nm}
                for sl, (r, _, roll, nm) in sorted(master['by_tab'][t].items())
            ],
        }
        for t in master['tabs']
    ] if master else []

    return {
        'items': items,
        'errors': errors,
        'manual_pages': manual_pages,
        'payload': {
            'workbook': st['book_name'],
            'reviewer': st.get('reviewer', ''),
            'exam_date': st.get('exam_date', ''),
            'subject': st.get('subject', ''),
            'room': st.get('room', ''),
            'walk_ins': st.get('walk_ins', ''),
            'blank_as_check': bool(st.get('blank_as_check')),
            'pages': page_status,
            'previews': previews,
            'rows': rows_json,
            'duplicate_skipped': dups,
            'conflict_count': len(conflict_uids),
            'overlaps': overlaps,
            'missing_count': len(missing),
            'missing': [{'tab': r['tab'], 'sl': r['sl'], 'roll': r['roll'], 'name': r['name']} for r in missing[:200]],
            'has_errors': bool(errors),
            'has_manual': bool(manual_pages),
            'manual_pages': manual_pages,
            'manual_students': manual_students,
            'tabs': tabs_payload,
            'phone_received': PHONE_RECEIVED,
        },
    }


def _process_one_upload(data, safe_name, master, blank_as_check):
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
            enc_items = [
                _encode_item(it['file'], it['rec'], it['mark'], it['why'], it.get('crop'))
                for it in dig_items
            ]
            return {
                'id': upload_id,
                'name': safe_name,
                'ok': True,
                'pages': [{
                    'page_id': uuid.uuid4().hex[:8],
                    'label': safe_name,
                    'needs_manual': False,
                    'message': f'Read {len(enc_items)} rows across {len(dig_previews)} page(s).',
                    'previews': [(lbl, _img_data_url(im, 80)) for lbl, im in dig_previews],
                    'items': enc_items,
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
            t_idx, pg_num = tick.decode_aruco_code(page)
            cand_tabs = []
            if 0 <= t_idx < len(master['tabs']):
                cand_tabs.append(master['tabs'][t_idx])
            for t in master['tabs']:
                if t not in cand_tabs:
                    cand_tabs.append(t)
            for t in cand_tabs:
                items_t = sorted(master['by_tab'][t].items())
                sl_slice = items_t[pg_num * tick.PER:(pg_num + 1) * tick.PER]
                if sl_slice:
                    matched_recs = _build_records_for_slice(t, sl_slice)
                    note = f'{t} (page {pg_num + 1})'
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
                'rs': [
                    {
                        'mark': r['mark'], 'why': r['why'],
                        'crop_url': _img_data_url(r['crop'], 82),
                        'zoom_url': _img_data_url(reports.zoom_checkbox_strip(r['crop']), 84),
                    }
                    for r in rs
                ],
                'preview_url': _img_data_url(preview_im, 76),
                'previews': [],
                'items': [],
                'message': f'Could not match {p_label} automatically.',
            })
            continue

        rs_use = rs[:len(matched_recs)]
        q_warns = _image_quality_warnings(arr) if not safe_name.lower().endswith('.pdf') else []
        items = [_encode_item(p_label, rec, r['mark'], r['why'], r['crop']) for rec, r in zip(matched_recs, rs_use)]
        prev_url = _img_data_url(tick.label(im, rs_use, [r['roll'] for r in matched_recs]), 80)
        parsed_pages.append({
            'page_id': page_id,
            'label': p_label,
            'needs_manual': False,
            'quality_warnings': q_warns,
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
        return jsonify({
            'roster_loaded': False,
            'autosave': _autosave_summary(),
            'pages': [], 'previews': [], 'rows': [], 'duplicate_skipped': 0,
            'missing_count': 0, 'missing': [], 'has_errors': False, 'has_manual': False,
            'manual_pages': [], 'manual_students': {}, 'tabs': [], 'phone_received': PHONE_RECEIVED,
        })
    payload = _recompute(st)['payload']
    payload['roster_loaded'] = True
    payload['autosave'] = None
    return jsonify(payload)


@app.post('/api/autosave/resume')
def autosave_resume():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page.'}), 403
    _, st = _get_sid()
    if not _restore_active_state(st):
        return jsonify({'error': 'No saved session found.'}), 404
    sanity = reports.check_workbook_sanity(st['book_bytes'], st['master'])
    saved = reports.list_sessions(st['book_bytes'])
    payload = _recompute(st)['payload']
    payload['roster_loaded'] = True
    payload['sanity'] = {
        'duplicate_count': len(sanity['duplicate_rolls']),
        'missing_names': len(sanity['missing_names']),
        'prefilled': len(sanity['prefilled']),
        'uncached_formulas': len(sanity.get('uncached_formulas', [])),
        'skipped_tabs': sanity['skipped_tabs'],
    }
    payload['saved_sessions'] = [
        {'filename': fn, 'saved_at': d.get('saved_at', ''), 'count': len(d.get('decisions', {})), 'reviewer': d.get('reviewer', '')}
        for fn, d in saved
    ]
    return jsonify(payload)


@app.post('/api/autosave/decisions')
def autosave_decisions():
    if not _check_csrf():
        return jsonify({'error': 'Session expired.'}), 403
    _, st = _get_sid()
    if not st['book_bytes']:
        return jsonify({'ok': False})
    body = request.get_json(silent=True) or {}
    decs = body.get('decisions')
    if isinstance(decs, dict):
        for uid, val in decs.items():
            if val in ('P', 'A'):
                st['decisions'][str(uid)] = val
            elif val is None:
                st['decisions'].pop(str(uid), None)
    if 'reviewer' in body:
        st['reviewer'] = security.sanitize_text(body.get('reviewer', ''))
    if 'exam_date' in body:
        st['exam_date'] = security.sanitize_text(body.get('exam_date', ''), max_len=40)
    if 'subject' in body:
        st['subject'] = security.sanitize_text(body.get('subject', ''), max_len=80)
    if 'room' in body:
        st['room'] = security.sanitize_text(body.get('room', ''), max_len=60)
    if 'walk_ins' in body:
        st['walk_ins'] = str(body.get('walk_ins', ''))[:1000]
    if 'blank_as_check' in body:
        st['blank_as_check'] = bool(body.get('blank_as_check'))
    _persist_active_state(st, save_roster=False)
    return jsonify({'ok': True})


@app.post('/api/autosave/clear')
def autosave_clear():
    if not _check_csrf():
        return jsonify({'error': 'Session expired.'}), 403
    _, st = _get_sid()
    archived = _archive_active_state()
    st.update(_empty_state())
    _clear_active_state(archive=False)
    return jsonify({'ok': True, 'archived': archived})


# ── Secure opt-in Phone Upload routes ─────────────────────────────────────────
@app.get('/phone/<token>')
def phone_page(token):
    if not _check_phone_token(token):
        return 'Forbidden', 403
    return render_template('phone.html', upload_url=f'/api/phone/{token}/upload')


@app.post('/api/phone/<token>/upload')
def phone_upload(token):
    global PHONE_RECEIVED
    if not _check_phone_token(token):
        return jsonify({'error': 'Invalid or expired phone link.'}), 403
    st = STORE.get(ACTIVE_SID) if ACTIVE_SID else None
    if not st or not st.get('master'):
        return jsonify({'error': 'Open Step 1 and upload a student list on your laptop first.'}), 400
    f = request.files.get('scans')
    if not f:
        return jsonify({'error': 'No photo received.'}), 400
    data = f.read()
    safe_name = security.sanitize_filename(f.filename)
    up = _process_one_upload(data, safe_name, st['master'], bool(st.get('blank_as_check')))
    st['uploads'].append(up)
    st['saved_rows'] = None
    st['gs_preview'] = None
    PHONE_RECEIVED += 1
    _persist_active_state(st, save_roster=False)
    _record_event('phone_upload', 'phone_uploads', f'Phone upload ({safe_name})')
    if up['ok']:
        msg = '; '.join(pg.get('message', 'Received') for pg in up['pages'])
        return jsonify({'ok': True, 'message': msg})
    return jsonify({'ok': False, 'message': up.get('message', 'Could not read photo.')})


@app.get('/healthz')
def healthz():
    return jsonify({'ok': True})


@app.get('/login')
def login_page():
    _, _ = _get_sid()
    if not _configured_app_password() or session.get('app_ok'):
        return redirect('/')
    return render_template('login.html', csrf=session['csrf'], error='')


@app.post('/login')
def login_submit():
    import time as _t
    _, _ = _get_sid()
    expected = _configured_app_password()
    if not expected:
        return redirect('/')
    ip = request.remote_addr or 'unknown'
    fails, lock_until = APP_AUTH_STATE.get(ip, (0, 0.0))
    now = _t.time()
    if now < lock_until:
        wait_s = int(lock_until - now)
        return render_template('login.html', csrf=session['csrf'], error=f'Too many attempts. Wait {wait_s} seconds.'), 429
    pw = request.form.get('password', '')
    if _verify_configured_secret(pw, expected):
        APP_AUTH_STATE.pop(ip, None)
        session['app_ok'] = True
        return redirect('/')
    fails += 1
    if fails >= security.MAX_AUTH_ATTEMPTS:
        APP_AUTH_STATE[ip] = (0, now + security.AUTH_LOCKOUT_SECONDS)
        return render_template('login.html', csrf=session['csrf'], error='Locked for 5 minutes after repeated failed attempts.'), 429
    APP_AUTH_STATE[ip] = (fails, 0.0)
    left = security.MAX_AUTH_ATTEMPTS - fails
    return render_template('login.html', csrf=session['csrf'], error=f'Incorrect password. {left} attempt(s) left.'), 401


@app.post('/logout')
def logout():
    session.pop('app_ok', None)
    return redirect('/login' if _configured_app_password() else '/')


@app.get('/api/phone/info')
def phone_info():
    if not PHONE_MODE:
        return jsonify({'enabled': False, 'received_count': 0})
    ip = _lan_ip()
    return jsonify({
        'enabled': True,
        'lan_ip': ip,
        'port': RUNTIME_PORT,
        'url': f'http://{ip}:{RUNTIME_PORT}/phone/{PHONE_TOKEN}',
        'received_count': PHONE_RECEIVED,
    })


@app.get('/api/phone/qr.svg')
def phone_qr_svg():
    if not PHONE_MODE:
        return jsonify({'error': 'Phone upload mode is not enabled.'}), 404
    ip = _lan_ip()
    url = f'http://{ip}:{RUNTIME_PORT}/phone/{PHONE_TOKEN}'
    svg = qr_svg.render_svg(url, box_px=210, border=4)
    return Response(svg, mimetype='image/svg+xml', headers={'Cache-Control': 'no-store'})


@app.post('/api/phone/rotate')
def phone_rotate():
    global PHONE_TOKEN
    if not _check_csrf():
        return jsonify({'error': 'Session expired.'}), 403
    PHONE_TOKEN = secrets.token_urlsafe(16)
    ip = _lan_ip()
    return jsonify({
        'enabled': PHONE_MODE,
        'url': f'http://{ip}:{RUNTIME_PORT}/phone/{PHONE_TOKEN}' if PHONE_MODE else '',
        'received_count': PHONE_RECEIVED,
    })


# ── Coordinator API routes ────────────────────────────────────────────────────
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
    _persist_active_state(st, save_roster=True)
    _record_event('roster_upload', 'roster_uploads', f'{len(master["tabs"])} batch(es), {len(master["records"])} students')
    return jsonify({
        'workbook': safe_name,
        'total': len(master['records']),
        'tabs': [{'name': t, 'count': len(master['by_tab'][t])} for t in master['tabs']],
        'sanity': {
            'duplicate_count': len(sanity['duplicate_rolls']),
            'missing_names': len(sanity['missing_names']),
            'prefilled': len(sanity['prefilled']),
            'uncached_formulas': len(sanity.get('uncached_formulas', [])),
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
        return jsonify({'error': 'Upload a student list first.'}), 400
    paper = request.args.get('paper', 'A4')
    if paper not in tick.PAPERS:
        paper = 'A4'
    if request.args.get('style') == 'aruco':
        tab_idx = st['master']['tabs'].index(tab)
        pdf_bytes, _ = tick.make_pdf(st['master']['by_tab'][tab], tab, paper=paper, tab_idx=tab_idx)
    else:
        rows = templates_export.extract_tab_rows(st['book_bytes'], tab)
        pdf_bytes, _ = templates_export.make_template_pdf(rows, paper=paper)
    safe = security.sanitize_filename(f'attendance_sheet_{tab.strip()}_{paper}.pdf')
    return send_file(io.BytesIO(pdf_bytes), mimetype='application/pdf', as_attachment=True, download_name=safe)


@app.get('/api/printable-all')
def printable_all_zip():
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload a student list first.'}), 400
    paper = request.args.get('paper', 'A4')
    if paper not in tick.PAPERS:
        paper = 'A4'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for tab in st['master']['tabs']:
            rows = templates_export.extract_tab_rows(st['book_bytes'], tab)
            pdf_bytes, _ = templates_export.make_template_pdf(rows, paper=paper)
            safe = security.sanitize_filename(f'attendance_sheet_{tab.strip().replace(" ", "_")}_{paper}.pdf')
            zf.writestr(safe, pdf_bytes)
    buf.seek(0)
    return send_file(buf, mimetype='application/zip', as_attachment=True, download_name=f'all_attendance_sheets_{paper}.zip')


@app.get('/api/printable-xlsx/<tab>')
def printable_xlsx(tab):
    _, st = _get_sid()
    if not st['master'] or tab not in st['master']['by_tab']:
        return jsonify({'error': 'Upload a student list first.'}), 400
    paper = request.args.get('paper', 'A4')
    if paper not in tick.PAPERS:
        paper = 'A4'
    xlsx_bytes = templates_export.make_template_xlsx(st['book_bytes'], [tab], paper=paper)
    safe = security.sanitize_filename(f'attendance_sheet_{tab.strip()}_{paper}.xlsx')
    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=safe,
    )


@app.get('/api/printable-xlsx-all')
def printable_xlsx_all():
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload a student list first.'}), 400
    paper = request.args.get('paper', 'A4')
    if paper not in tick.PAPERS:
        paper = 'A4'
    xlsx_bytes = templates_export.make_template_xlsx(st['book_bytes'], st['master']['tabs'], paper=paper)
    return send_file(
        io.BytesIO(xlsx_bytes),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name=f'all_attendance_sheets_{paper}.xlsx',
    )


@app.post('/api/scans')
def upload_scans():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload the student list in Step 1 first.'}), 400
    files = request.files.getlist('scans')
    if not files:
        return jsonify({'error': 'Choose at least one photo or PDF.'}), 400
    blank_as_check = request.form.get('blank_as_check') == '1'
    st['blank_as_check'] = blank_as_check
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
    _persist_active_state(st, save_roster=False)
    for a in added:
        _record_event('scan_upload', 'scan_files' if a['ok'] else 'scan_errors', f"{a['name']} ({'ok' if a['ok'] else 'error'})")
    if defer_state:
        return jsonify({'added': added})
    payload = _recompute(st)['payload']
    if payload['conflict_count']:
        _record_event('conflict_detected', 'conflicts_caught', f"{payload['conflict_count']} conflicting student(s)", payload['conflict_count'])
    if payload['duplicate_skipped']:
        _record_event('duplicate_detected', 'duplicates_caught', f"{payload['duplicate_skipped']} duplicate row(s)", payload['duplicate_skipped'])
    payload['added'] = added
    return jsonify(payload)


@app.post('/api/manual-entry')
def manual_entry():
    """Fallback when a paper photo keeps failing: enter absent IDs for a batch tab."""
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload a list in Step 1 first.'}), 400
    body = request.get_json(silent=True) or {}
    tab = str(body.get('tab', ''))
    if tab not in st['master']['by_tab']:
        return jsonify({'error': 'Choose a valid batch/group.'}), 400
    raw_ids = str(body.get('absent_ids', ''))
    tokens = [t.strip() for t in raw_ids.replace(',', '\n').replace(';', '\n').splitlines() if t.strip()]
    wanted = {tick._norm_roll(t) for t in tokens if tick._norm_roll(t)}
    tab_items = sorted(st['master']['by_tab'][tab].items())
    known = {tick._norm_roll(roll) for _, (_, _, roll, _) in tab_items}
    unknown = sorted(wanted - known)
    matched_recs = _build_records_for_slice(tab, tab_items)
    items = []
    for rec in matched_recs:
        mark = 'A' if rec['roll_key'] in wanted else 'P'
        items.append({
            'file': f'manual ({tab})',
            'rec': rec,
            'mark': mark,
            'why': 'manual entry',
            'crop_url': '',
            'zoom_url': '',
        })
    up_id = uuid.uuid4().hex[:12]
    st['uploads'].append({
        'id': up_id,
        'name': f'Manual entry — {tab}',
        'ok': True,
        'pages': [{
            'page_id': uuid.uuid4().hex[:8],
            'label': f'Manual entry — {tab}',
            'needs_manual': False,
            'quality_warnings': [],
            'previews': [],
            'items': items,
            'message': f'Entered manually ({tab}).',
        }],
    })
    st['gs_preview'] = None
    _persist_active_state(st, save_roster=False)
    _record_event('manual_entry', 'scan_files', f'{tab}: {len(items)} rows ({len(wanted & known)} A)')
    payload = _recompute(st)['payload']
    payload['unknown_ids'] = unknown
    return jsonify(payload)


@app.get('/guide')
def faculty_guide():
    return render_template('guide.html')


@app.post('/api/admin/prune')
def admin_prune():
    if not _check_csrf():
        return jsonify({'error': 'Session expired.'}), 403
    if not _is_admin_authed():
        return jsonify({'error': 'Admin sign-in required.'}), 401
    cutoff = datetime.datetime.now().timestamp() - (90 * 86400)
    runs_dir = os.path.join(ROOT_DIR, 'runs')
    removed = 0
    for sub in ('', 'sessions', 'gs_backups'):
        d = os.path.join(runs_dir, sub) if sub else runs_dir
        if not os.path.isdir(d):
            continue
        for fn in os.listdir(d):
            if fn == 'admin_metrics.json' or not fn.endswith('.json'):
                continue
            p = os.path.join(d, fn)
            if os.path.isfile(p) and os.path.getmtime(p) < cutoff:
                try:
                    os.remove(p)
                    removed += 1
                except OSError:
                    pass
    return jsonify({'removed': removed, 'stats': _build_admin_stats()})


@app.post('/api/match-page')
def match_page():
    if not _check_csrf():
        return jsonify({'error': 'Session expired. Reload the page and try again.'}), 403
    _, st = _get_sid()
    if not st['master']:
        return jsonify({'error': 'Upload a student list first.'}), 400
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
        {
            'file': pg['label'], 'rec': rec, 'mark': r['mark'], 'why': r['why'],
            'crop_url': r.get('crop_url', ''), 'zoom_url': r.get('zoom_url', ''),
        }
        for rec, r in zip(matched_recs, rs_use)
    ]
    im_arr = pg.get('im')
    if im_arr is not None:
        # Build lightweight preview with labeled row rolls
        stub_rs = [{'p': (0, 0), 'a': (0, 0), 'size': 16}] * len(rs_use)
        prev_url = _img_data_url(im_arr, 80)
        pg['previews'] = [(f'{pg["label"]} — {note}', prev_url)]
    else:
        pg['previews'] = [(f'{pg["label"]} — {note}', pg.get('preview_url', ''))]
    pg['message'] = f'Read {len(rs_use)} rows ({note}).'
    pg['needs_manual'] = False
    pg.pop('im', None)
    pg.pop('rs', None)
    st['gs_preview'] = None
    _persist_active_state(st, save_roster=False)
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
    _persist_active_state(st, save_roster=False)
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
    _persist_active_state(st, save_roster=False)
    return jsonify(_recompute(st)['payload'])


@app.get('/api/history')
def get_history():
    """Read-only list of past saved runs from runs/ (newest first, no file paths exposed)."""
    runs_dir = os.path.join(ROOT_DIR, 'runs')
    entries = []
    if os.path.isdir(runs_dir):
        for fn in sorted(os.listdir(runs_dir), reverse=True):
            if not fn.endswith('.json') or fn == 'admin_metrics.json':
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
                    'note': str(d.get('note', '')),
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
        return jsonify({'error': 'Upload a student list first.'}), 400
    body = request.get_json(silent=True) or {}
    reviewer = security.sanitize_text(body.get('reviewer', ''))
    decisions = body.get('decisions') or {}
    comp = _recompute(st)
    if not comp['items']:
        return jsonify({'error': 'Nothing to save yet.'}), 400
    st['reviewer'] = reviewer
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
    _persist_active_state(st, save_roster=False)
    _record_event('session_save', 'sessions_saved', f'{len(final_items)} rows saved')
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
        return jsonify({'error': 'Upload the matching student list first.'}), 400
    body = request.get_json(silent=True) or {}
    req_fn = os.path.basename(str(body.get('filename', '')))
    matches = dict(reports.list_sessions(st['book_bytes']))
    if req_fn not in matches:
        return jsonify({'error': 'Saved session not found for this student list.'}), 404
    data_s = matches[req_fn]
    saved_map = data_s.get('decisions') or {}
    for uid, d in saved_map.items():
        if d.get('final') in ('P', 'A'):
            st['decisions'][uid] = d['final']
    if data_s.get('reviewer'):
        st['reviewer'] = data_s['reviewer']

    if not st['uploads']:
        rec_by_uid = {rec['uid']: rec for rec in st['master']['records']}
        st['saved_rows'] = [
            {
                'file': 'saved session',
                'rec': rec_by_uid[uid],
                'mark': d.get('final') if d.get('final') in ('P', 'A') else None,
                'why': d.get('why', 'saved'),
                'crop_url': '', 'zoom_url': '',
            }
            for uid, d in saved_map.items()
            if uid in rec_by_uid
        ]
    st['gs_preview'] = None
    _persist_active_state(st, save_roster=False)
    payload = _recompute(st)['payload']
    payload['loaded_count'] = len(saved_map)
    payload['loaded_reviewer'] = data_s.get('reviewer', '')
    return jsonify(payload)


def _validate_and_finalize(st, payload):
    if not st['book_bytes']:
        return None, (jsonify({'error': 'Upload a student list first.'}), 400)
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

    st['reviewer'] = reviewer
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
                'tab': t, 'sl': it['rec']['sl'], 'roll': it['rec']['roll'],
                'name': it['rec']['name'], 'auto': it['mark'] or 'CHECK', 'final': mark,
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
    try:
        decisions = json.loads(request.form.get('decisions', '{}'))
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
    try:
        decisions = json.loads(request.form.get('decisions', '{}'))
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
        backup_file = _backup_google_sheet(sheet_id, creds, _build_tab_results(tab_summaries, final_items))
        rep = tick.sync_google_sheet(sheet_id, creds, _build_tab_results(tab_summaries, final_items))
        jp, _ = tick.save_audit_log(reviewer, st['book_name'], tab_summaries, overrides, target='google_sheet')
        st['gs_preview'] = None
        _record_event('gs_sync', 'gs_syncs', f'{len(final_items)} rows synced')
    except Exception as e:
        return jsonify({'error': f'Google Sheets update failed ({type(e).__name__}): {e}'}), 400
    return jsonify({'report': rep, 'audit_log': os.path.basename(jp), 'backup_file': backup_file})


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
    _persist_active_state(st, save_roster=False)

    if fmt == 'csv':
        _record_event('export_csv', 'exports_csv', f'{len(final_items)} rows')
        data = reports.build_absentee_csv(final_items, tab_summaries)
        return send_file(io.BytesIO(data), mimetype='text/csv', as_attachment=True, download_name='absentees_summary.csv')
    if fmt == 'pdf':
        _record_event('export_pdf', 'exports_pdf', f'{len(final_items)} rows')
        data = reports.build_summary_pdf(st['book_name'], reviewer, tab_summaries, final_items)
        return send_file(io.BytesIO(data), mimetype='application/pdf', as_attachment=True, download_name='attendance_summary.pdf')

    _record_event('export_xlsx', 'exports_xlsx', f'{len(final_items)} rows, {len(overrides)} changed')
    tick.save_audit_log(reviewer, st['book_name'], tab_summaries, overrides, target='xlsx')
    filled = tick.export_master(io.BytesIO(st['book_bytes']), final_items)
    return send_file(
        io.BytesIO(filled),
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='attendance_filled.xlsx',
    )


# ── Private Admin Stats Portal (/admin, localhost-only + optional password) ───
@app.get('/admin')
def admin_portal():
    _, _ = _get_sid()
    if not _is_admin_authed():
        return render_template('admin.html', csrf=session['csrf'], locked=True, error='', stats=None)
    return render_template('admin.html', csrf=session['csrf'], locked=False, error='', stats=_build_admin_stats())


@app.post('/admin/login')
def admin_login():
    global ADMIN_FAILS, ADMIN_LOCK_UNTIL
    import time as _t
    _, _ = _get_sid()
    expected = _configured_admin_password()
    if not expected:
        return render_template('admin.html', csrf=session['csrf'], locked=False, error='', stats=_build_admin_stats())
    now = _t.time()
    if now < ADMIN_LOCK_UNTIL:
        wait_s = int(ADMIN_LOCK_UNTIL - now)
        return render_template('admin.html', csrf=session['csrf'], locked=True, error=f'Too many failed attempts. Wait {wait_s} seconds.', stats=None), 429
    pw = request.form.get('password', '')
    if _verify_configured_secret(pw, expected):
        ADMIN_FAILS = 0
        session['admin_ok'] = True
        return render_template('admin.html', csrf=session['csrf'], locked=False, error='', stats=_build_admin_stats())
    ADMIN_FAILS += 1
    if ADMIN_FAILS >= security.MAX_AUTH_ATTEMPTS:
        ADMIN_LOCK_UNTIL = now + security.AUTH_LOCKOUT_SECONDS
        ADMIN_FAILS = 0
        return render_template('admin.html', csrf=session['csrf'], locked=True, error='Locked for 5 minutes after repeated failed attempts.', stats=None), 429
    left = security.MAX_AUTH_ATTEMPTS - ADMIN_FAILS
    return render_template('admin.html', csrf=session['csrf'], locked=True, error=f'Incorrect password. {left} attempt(s) left.', stats=None), 401


@app.post('/admin/logout')
def admin_logout():
    session.pop('admin_ok', None)
    return jsonify({'ok': True})


@app.get('/api/admin/stats')
def admin_stats_api():
    if not _is_admin_authed():
        return jsonify({'error': 'Admin sign-in required.'}), 401
    return jsonify(_build_admin_stats())


@app.post('/api/admin/reset-metrics')
def admin_reset_metrics():
    if not _check_csrf():
        return jsonify({'error': 'Session expired.'}), 403
    if not _is_admin_authed():
        return jsonify({'error': 'Admin sign-in required.'}), 401
    _save_metrics(_default_metrics())
    return jsonify(_build_admin_stats())


@app.get('/admin/export.csv')
def admin_export_csv():
    if not _is_admin_authed():
        return jsonify({'error': 'Admin sign-in required.'}), 401
    import csv as _csv
    stats = _build_admin_stats()
    out = io.StringIO()
    wr = _csv.writer(out)
    wr.writerow(['Timestamp', 'Student list', 'Reviewer', 'Target', 'Batches', 'Present', 'Absent', 'Overrides'])
    for r in stats['audit_runs']:
        wr.writerow([
            security.csv_safe(r['timestamp']),
            security.csv_safe(r['workbook']),
            security.csv_safe(r['reviewer']),
            security.csv_safe(r['target']),
            r['batches'], r['P'], r['A'], r['overrides'],
        ])
    return send_file(
        io.BytesIO(out.getvalue().encode('utf-8')),
        mimetype='text/csv',
        as_attachment=True,
        download_name='admin_usage_stats.csv',
    )


@app.after_request
def _add_security_headers(resp):
    resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
    resp.headers.setdefault('X-Frame-Options', 'DENY')
    resp.headers.setdefault('Referrer-Policy', 'same-origin')
    if (request.path or '').startswith('/api/'):
        resp.headers['Cache-Control'] = 'no-store'
    if os.environ.get('HTTPS') == '1' or TRUST_PROXY:
        resp.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
    return resp


@app.errorhandler(413)
def _err_too_large(_e):
    return jsonify({'error': 'Upload is too large (max 60 MB total per request). Upload fewer files at once.'}), 413


@app.errorhandler(404)
def _err_not_found(_e):
    if (request.path or '').startswith('/api/'):
        return jsonify({'error': 'Not found.'}), 404
    return 'Page not found.', 404


@app.errorhandler(500)
def _err_internal(_e):
    if (request.path or '').startswith('/api/'):
        return jsonify({'error': 'Something went wrong while processing that request. Try again.'}), 500
    return 'Something went wrong. Please reload and try again.', 500


if __name__ == '__main__':
    bind_host = '0.0.0.0' if PHONE_MODE else '127.0.0.1'
    if PHONE_MODE:
        print(f'Private phone upload link: http://{_lan_ip()}:{RUNTIME_PORT}/phone/{PHONE_TOKEN}', flush=True)
    app.run(host=bind_host, port=RUNTIME_PORT, debug=False)
