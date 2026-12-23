"""Backend input validation, upload hardening, and privacy helpers for Tick-box Attendance."""

import hmac
import io
import json
import os
import re
import zipfile
from PIL import Image

MAX_IMAGE_BYTES = 20 * 1024 * 1024         # 20 MB per photo/PDF upload
MAX_XLSX_BYTES = 50 * 1024 * 1024          # 50 MB workbook limit
MAX_XLSX_UNCOMPRESSED = 200 * 1024 * 1024  # 200 MB zip-bomb cap
MAX_XLSX_ENTRIES = 1000
MAX_PDF_PAGES = 120
MAX_IMAGE_PIXELS = 45_000_000              # ~45 MP decompression-bomb guard
MAX_REVIEWER_LEN = 80
MAX_AUTH_ATTEMPTS = 5
AUTH_LOCKOUT_SECONDS = 300

Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS

_SHEET_URL_RE = re.compile(r'/spreadsheets/d/([a-zA-Z0-9_-]{20,100})')
_SHEET_ID_RE = re.compile(r'^[a-zA-Z0-9_-]{20,100}$')
_CTRL_RE = re.compile(r'[\x00-\x1f\x7f]')
_HEIF_BRANDS = {b'heic', b'heix', b'hevc', b'hevx', b'heim', b'heis', b'hevm', b'hevs', b'mif1', b'msf1'}


def sanitize_filename(name, fallback='upload'):
    """Remove path traversal segments, control chars, and cap length."""
    raw = str(name or '')
    raw = _CTRL_RE.sub('', raw).replace('\\', '/').split('/')[-1].strip()
    raw = raw.lstrip('.').strip()
    if not raw:
        raw = fallback
    return raw[:120]


def sanitize_text(value, max_len=MAX_REVIEWER_LEN):
    """Strip control characters and trim user-entered text."""
    return _CTRL_RE.sub('', str(value or '')).strip()[:max_len]


def csv_safe(value):
    """Neutralize spreadsheet formula injection when exporting CSV audit logs."""
    s = str(value if value is not None else '')
    if s and s[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + s
    return s


def secure_chmod(path, is_dir=False):
    """Restrict permissions to owner-only on POSIX systems."""
    try:
        os.chmod(path, 0o700 if is_dir else 0o600)
    except OSError:
        pass


def validate_xlsx_bytes(data, filename='roster.xlsx'):
    """Validate workbook size, ZIP signature, entry count, and zip-bomb ratio."""
    safe_name = sanitize_filename(filename, 'roster.xlsx')
    if not data:
        raise ValueError(f'{safe_name}: file is empty.')
    if len(data) > MAX_XLSX_BYTES:
        raise ValueError(f'{safe_name}: exceeds {MAX_XLSX_BYTES // (1024 * 1024)} MB limit.')
    if not data.startswith(b'PK\x03\x04'):
        raise ValueError(f'{safe_name}: not a valid .xlsx workbook.')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_XLSX_ENTRIES:
                raise ValueError(f'{safe_name}: workbook has too many internal files.')
            total = 0
            has_workbook = False
            for info in infos:
                if info.filename.startswith('/') or '..' in info.filename.split('/'):
                    raise ValueError(f'{safe_name}: unsafe archive path detected.')
                total += info.file_size
                if total > MAX_XLSX_UNCOMPRESSED:
                    raise ValueError(f'{safe_name}: expanded workbook size exceeds safety limit.')
                if info.filename == 'xl/workbook.xml':
                    has_workbook = True
            if not has_workbook:
                raise ValueError(f'{safe_name}: missing xl/workbook.xml (not a valid .xlsx file).')
    except zipfile.BadZipFile as e:
        raise ValueError(f'{safe_name}: corrupted .xlsx archive.') from e
    return safe_name


def _matches_magic(data):
    if data.startswith(b'%PDF-'):
        return 'pdf'
    if data.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    if data.startswith(b'BM'):
        return 'bmp'
    if data.startswith((b'II*\x00', b'MM\x00*')):
        return 'tiff'
    if len(data) >= 12 and data[4:8] == b'ftyp' and data[8:12] in _HEIF_BRANDS:
        return 'heif'
    return None


def validate_scan_bytes(data, filename='scan'):
    """Validate uploaded photo/PDF size and binary magic signature."""
    safe_name = sanitize_filename(filename, 'scan')
    if not data:
        raise ValueError(f'{safe_name}: file is empty.')
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f'{safe_name}: exceeds {MAX_IMAGE_BYTES // (1024 * 1024)} MB limit.')
    kind = _matches_magic(data)
    if kind is None:
        raise ValueError(f'{safe_name}: unsupported or unrecognized file signature.')
    return safe_name, kind


def validate_sheet_id(url_or_id):
    """Extract and strictly validate a Google Spreadsheet ID."""
    raw = str(url_or_id or '').strip()
    if not raw:
        raise ValueError('Google Sheet URL or ID is required.')
    m = _SHEET_URL_RE.search(raw)
    if m:
        return m.group(1)
    if _SHEET_ID_RE.match(raw):
        return raw
    raise ValueError('Invalid Google Sheet URL or ID format.')


def validate_service_account(raw_bytes):
    """Parse and validate a Google Cloud service account JSON key without leaking secrets."""
    if not raw_bytes or len(raw_bytes) > 64 * 1024:
        raise ValueError('service_account.json size is invalid.')
    try:
        info = json.loads(raw_bytes.decode('utf-8'))
    except Exception as e:
        raise ValueError('service_account.json is not valid UTF-8 JSON.') from e
    if not isinstance(info, dict) or info.get('type') != 'service_account':
        raise ValueError('JSON file must have "type": "service_account".')
    for field in ('client_email', 'private_key', 'token_uri'):
        if not isinstance(info.get(field), str) or not info[field].strip():
            raise ValueError(f'service_account.json is missing "{field}".')
    if '@' not in info['client_email']:
        raise ValueError('service_account.json client_email looks invalid.')
    if 'BEGIN PRIVATE KEY' not in info['private_key']:
        raise ValueError('service_account.json private_key format looks invalid.')
    return info


def verify_password(supplied, expected):
    """Constant-time password comparison."""
    return hmac.compare_digest(str(supplied or '').encode('utf-8'), str(expected or '').encode('utf-8'))


def configured_password():
    """Read optional coordinator password from environment variable ATTENDANCE_PASSWORD."""
    val = os.environ.get('ATTENDANCE_PASSWORD', '').strip()
    return val or None
