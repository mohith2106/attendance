import io, json, csv, os, re, datetime, difflib, cv2, numpy as np, openpyxl
from PIL import Image, ImageOps, ImageDraw, ImageFont, ImageSequence
import security

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

ACCEPTED_EXTS = ['jpg', 'jpeg', 'png', 'pdf', 'heic', 'heif', 'webp', 'bmp', 'tif', 'tiff']

W, H = 1654, 2339  # A4 at 200 dpi
MARKER = 130
CORNERS = [(55, 55), (W-55-MARKER, 55), (W-55-MARKER, H-55-MARKER), (55, H-55-MARKER)]
D = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_1000)
BOX, PX, AX, TOP, STEP, PER = 46, 1255, 1445, 315, 62, 30

def load_images(data, filename=''):
    """Return list of (page_label, RGB numpy array) from PDFs, HEIC/HEIF, JPG, PNG, WebP, BMP, or TIFF."""
    name, kind = security.validate_scan_bytes(data, filename or 'upload')
    is_pdf = kind == 'pdf'
    if is_pdf:
        try:
            import pypdfium2 as pdfium
        except ImportError as e:
            raise ValueError('PDF support requires pypdfium2 (pip install pypdfium2)') from e
        try:
            doc = pdfium.PdfDocument(data)
        except Exception as e:
            raise ValueError(f'could not open PDF: {e}') from e
        pages = []
        try:
            n = len(doc)
            if n == 0:
                raise ValueError('PDF has no pages')
            if n > security.MAX_PDF_PAGES:
                raise ValueError(f'PDF has {n} pages (safety limit is {security.MAX_PDF_PAGES})')
            for i in range(n):
                pg = doc[i]
                pw, ph = pg.get_size()
                scale = min(220.0 / 72.0, 3200.0 / max(1.0, max(pw, ph)))
                arr = np.array(pg.render(scale=max(1.0, scale)).to_pil().convert('RGB'))
                pages.append((f'{name} (p{i + 1})' if n > 1 else name, arr))
        finally:
            doc.close()
        return pages
    try:
        im = Image.open(io.BytesIO(data))
    except Exception as e:
        raise ValueError(f'unsupported or unreadable file: {e}') from e
    # Only TIFF files are multi-page document scans; iPhone JPEGs embed a secondary HDR/gain-map frame in MPO.
    is_tiff = name.lower().endswith(('.tif', '.tiff')) or im.format == 'TIFF'
    if not is_tiff:
        try:
            return [(name, np.array(ImageOps.exif_transpose(im).convert('RGB')))]
        except Exception as e:
            raise ValueError(f'could not decode image: {e}') from e
    frames = []
    try:
        for i, fr in enumerate(ImageSequence.Iterator(im)):
            frames.append(np.array(ImageOps.exif_transpose(fr).convert('RGB')))
    except Exception as e:
        raise ValueError(f'could not decode image: {e}') from e
    if not frames:
        raise ValueError('file contains no readable pages')
    if len(frames) == 1:
        return [(name, frames[0])]
    return [(f'{name} (p{i + 1})', fr) for i, fr in enumerate(frames)]

def load(data):
    return load_images(data)[0][1]

PAPERS = {
    'A4': (1654, 2339),      # 210 x 297 mm @ 200 dpi
    'Letter': (1700, 2200),  # 8.5 x 11 in @ 200 dpi
    'Legal': (1700, 2800),   # 8.5 x 14 in @ 200 dpi
    'A5': (1169, 1654),      # 148 x 210 mm @ 200 dpi
    'A3': (2339, 3307),      # 297 x 420 mm @ 200 dpi
}

# DICT_4X4_1000 gives 1000 markers = 250 unique 4-corner pages.
# With stride 16: tab 0 keeps legacy IDs (0..15 pages = 480 rows),
# tabs 1..14 get distinct ID ranges (15 tabs x 16 pages = 7,200 rows max).
ARUCO_TAB_STRIDE = 16


def decode_aruco_code(code):
    """Return (tab_idx, page_idx) for an ArUco page group code."""
    c = int(code)
    return c // ARUCO_TAB_STRIDE, c % ARUCO_TAB_STRIDE


def make_pdf(students, title, paper='A4', tab_idx=0):
    """Printable sheet (30 students/page) scaled cleanly onto any paper size (A3/A4/A5/Letter/Legal).
    tab_idx=0 preserves legacy marker IDs so already-printed sheets remain 100% compatible.
    """
    pw, ph = PAPERS.get(paper, (W, H))
    sls = sorted(students); pages = []
    font_h = ImageFont.load_default(size=28)
    font = ImageFont.load_default(size=23)
    font_s = ImageFont.load_default(size=19)
    n_pages = max(1, (len(sls)+PER-1)//PER)
    t_idx = max(0, int(tab_idx or 0))
    for pg in range(n_pages):
        code = t_idx * ARUCO_TAB_STRIDE + pg
        if code * 4 + 3 >= 1000:
            code = pg
        im = Image.new('L', (W, H), 255); d = ImageDraw.Draw(im)
        for c, xy in enumerate(CORNERS):
            im.paste(Image.fromarray(cv2.aruco.generateImageMarker(D, code*4+c, MARKER)), xy)
        d.text((220, 72), f'{title}  |  Page {pg+1} of {n_pages}', font=font_h, fill=0)
        d.text((220, 114), 'Tick ONE box clearly (check or cross) per student. Leave the other box empty.', font=font_s, fill=40)
        # Shaded header row
        hy1, hy2 = TOP - 78, TOP - 31
        d.rectangle([55, hy1, W - 55, hy2], fill=225, outline=0, width=2)
        for x, t in ((66, 'Sl'), (130, 'Roll No.'), (355, 'Student Name'), (PX - 12, 'Present (P)'), (AX - 16, 'Absent (A)')):
            d.text((x, hy1 + 10), t, font=font_s, fill=0)
        rows = sls[pg*PER:(pg+1)*PER]
        end_y = TOP + (len(rows) - 1) * STEP + STEP // 2 if rows else TOP
        # Crisp black outer border and column dividers
        for i, sl in enumerate(rows):
            y = TOP + i * STEP
            for x, t in ((66, str(sl)), (130, students[sl][2]), (355, str(students[sl][3])[:44])):
                d.text((x, y - 13), t, font=font, fill=0)
            for x in (PX, AX):
                d.rectangle([x, y - BOX // 2, x + BOX, y + BOX // 2], outline=0, width=4)
            d.line([55, y + STEP // 2, W - 55, y + STEP // 2], fill=0, width=2)
        if rows:
            for vx in (55, 120, 345, PX - 30, AX - 30, W - 55):
                d.line([vx, hy1, vx, end_y], fill=0, width=2)
        if (pw, ph) != (W, H):
            sc = min(pw / W, ph / H)
            nw, nh = max(1, int(round(W * sc))), max(1, int(round(H * sc)))
            sheet = Image.new('L', (pw, ph), 255)
            sheet.paste(im.resize((nw, nh), Image.Resampling.LANCZOS), ((pw - nw) // 2, (ph - nh) // 2))
            im = sheet
        pages.append(im)
    out = io.BytesIO(); pages[0].save(out, 'PDF', resolution=200, save_all=True, append_images=pages[1:])
    return out.getvalue(), pages

def _order_quad(pts):
    pts = pts.reshape(4, 2).astype(np.float32)
    s = pts.sum(axis=1); d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]], np.float32)

def _peaks_1d(proj, min_val, min_dist):
    idx = np.where(proj > min_val)[0]
    if len(idx) == 0: return []
    return [int(g[np.argmax(proj[g])]) for g in np.split(idx, np.where(np.diff(idx) > min_dist)[0] + 1)]

def _find_table_quad(im):
    """Find outer 4-corner table border at any scale/zoom; returns None to try full image."""
    h, w = im.shape[:2]
    scale = 1400.0 / max(h, w)
    small = cv2.resize(im, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    gs = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    th = cv2.adaptiveThreshold(gs, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 12)
    th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
    cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = 0.05 * small.shape[0] * small.shape[1]  # handles zoomed-out / small slips (A5, half-page)
    for c in sorted(cnts, key=cv2.contourArea, reverse=True)[:8]:
        area = cv2.contourArea(c)
        if area < min_area: break
        hull = cv2.convexHull(c)
        peri = cv2.arcLength(hull, True)
        for eps in (0.02, 0.03, 0.04, 0.05):
            approx = cv2.approxPolyDP(hull, eps * peri, True)
            if len(approx) == 4:
                return _order_quad(approx) / scale
        # Fallback if a finger or slight crease adds an extra vertex
        rect = cv2.minAreaRect(hull)
        rw, rh = rect[1]
        if rw > 0 and rh > 0 and area / (rw * rh) > 0.78:
            return _order_quad(cv2.boxPoints(rect)) / scale
    return None

def _find_cols(g, thr=0.45):
    H, W = g.shape
    sc = 1400.0 / max(1, W)
    gs = cv2.resize(g, (1400, max(1, int(H * sc))), interpolation=cv2.INTER_AREA)
    # Narrow horizontal background + vertical opening keeps true straight borders and erases diagonal ticks
    bg = cv2.GaussianBlur(gs.astype(np.float32), (15, 1), 0)
    dark = np.clip(bg - gs.astype(np.float32), 0, 255)
    bw = cv2.morphologyEx((dark > 6).astype(np.uint8), cv2.MORPH_OPEN, np.ones((25, 1), np.uint8))
    bw = cv2.dilate(bw, np.ones((1, 5), np.uint8))
    # Try mid-band first (immune to curl/tilt), then widen if needed for short/sparse pages
    for f1, f2, t in ((0.35, 0.55, thr), (0.20, 0.80, thr), (0.20, 0.80, max(0.30, thr - 0.12))):
        y1, y2 = int(gs.shape[0] * f1), max(int(gs.shape[0] * f1) + 1, int(gs.shape[0] * f2))
        prof = cv2.GaussianBlur(bw[y1:y2, :].mean(axis=0).astype(np.float32), (5, 1), 0).ravel()
        cols = [int(round(c / sc)) for c in _peaks_1d(prof, t, max(18, int(1400 * 0.018)))]
        if not cols or cols[0] > W * 0.03: cols = [0] + cols
        if cols[-1] < W * 0.97: cols = cols + [W - 1]
        if len(cols) >= 4:
            return cols
    return cols

def _hdr_score(g):
    """Top-minus-bottom dark shaded header contrast (medianBlur erases thin 2px black grid lines)."""
    p75 = np.percentile(g, 75, axis=1).astype(np.uint8).reshape(-1, 1)
    p75 = cv2.medianBlur(p75, 11).astype(np.float32)
    p75 = cv2.GaussianBlur(p75, (1, 25), 0).ravel()
    n = len(p75)
    if n < 20: return 0.0
    return float(p75[int(n * 0.86):int(n * 0.98)].min()) - float(p75[int(n * 0.02):int(n * 0.14)].min())

def _find_grid_ys(g, x1, x2, H):
    x1, x2 = max(0, int(x1)), min(g.shape[1], int(x2))
    if x2 - x1 < 4: return []
    strip = g[:, x1:x2].astype(np.float32)
    bg = cv2.GaussianBlur(strip, (1, max(15, min(31, (H // 25) | 1))), 0)
    dark = np.clip(bg - strip, 0, 255)
    prof = cv2.GaussianBlur(np.median(dark, axis=1).astype(np.float32), (1, 3), 0).ravel()
    med = np.median(prof); mad = np.median(np.abs(prof - med)) + 1.0
    # Dynamic min_dist works from ~5-row short slips up to ~80-row dense sheets
    min_dist = max(16, int(H * 0.012))
    return _peaks_1d(prof, max(6.0, med + 4.5 * mad), min_dist)

def _trim_from_hdr(g, ys, x1, x2):
    """Anchor row lines starting at the bottom edge of the header band (shaded or first compact row)."""
    if len(ys) < 3: return ys
    x1, x2 = max(0, int(x1)), min(g.shape[1], int(x2))
    n_chk = min(5, len(ys) - 1)
    def _cell_mean(r0, r1):
        sl = g[r0:r1, x1:x2]
        return float(sl.mean()) if sl.size else 255.0
    means = [_cell_mean(ys[i], ys[i + 1]) for i in range(n_chk)]
    body_vals = [_cell_mean(ys[i], ys[i + 1]) for i in range(min(len(ys) - 1, max(3, n_chk)), len(ys) - 1)]
    body_med = float(np.median(body_vals)) if body_vals else (max(means) if means else 255.0)
    # If there is a clearly darker shaded header band, use its bottom edge
    if body_med - min(means) > 12.0:
        return ys[int(np.argmin(means)) + 1:]
    # Otherwise (plain white header), skip the first row if it exists
    return ys[1:]

def _align_ys(ys_list):
    """If any margin list has a slightly different length, align to the majority length by nearest y."""
    from collections import Counter
    target_len = Counter(len(y) for y in ys_list).most_common(1)[0][0]
    ref = next(y for y in ys_list if len(y) == target_len)
    out = []
    for ys in ys_list:
        if len(ys) == target_len:
            out.append(ys)
        elif len(ys) > target_len:
            out.append([min(ys, key=lambda v: abs(v - r)) for r in ref])
        else:
            out.append(ref)
    return out

def _pick_upright(im):
    """Choose upright rotation across 0/90/180/270 for both shaded-header and plain-white-header sheets."""
    rots = [im, cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE), cv2.rotate(im, cv2.ROTATE_180), cv2.rotate(im, cv2.ROTATE_90_COUNTERCLOCKWISE)]
    scored = []
    for r in rots:
        gr = cv2.cvtColor(r, cv2.COLOR_RGB2GRAY)
        cs = _find_cols(gr)
        # Valid column count covers simple 3-col slips (4 lines) up to wide 13-col sheets (14 lines)
        valid = 4 <= len(cs) <= 14
        scored.append((valid, _hdr_score(gr), r, gr, cs))
    max_h = max(s[1] for s in scored if s[0]) if any(s[0] for s in scored) else 0.0
    if max_h < 8.0 and any(s[0] for s in scored):
        # Plain white header: prefer valid column axis with highest width variance, then put wide columns (Name/Email) on the left and narrow P/A columns on the right
        cands = [s for s in scored if s[0]]
        best = max(cands, key=lambda s: (
            round(float(np.std(np.diff(s[4])) / (np.mean(np.diff(s[4])) + 1e-5)), 1),
            float((s[4][2] - s[4][0]) - (s[4][-1] - s[4][-3])) if len(s[4]) >= 4 else 0.0,
        ))
        _, _, im_u, g_u, cols = best
        return im_u, g_u, cols
    _, _, im_u, g_u, cols = max(scored, key=lambda t: (t[0], t[1]))
    return im_u, g_u, cols

def _read_table(im):
    """Size- and layout-invariant reader for printed attendance tables (any paper size, zoom, rotation, row count)."""
    quad = _find_table_quad(im)
    if quad is not None:
        raw_W = max(np.linalg.norm(quad[1] - quad[0]), np.linalg.norm(quad[2] - quad[3]))
        raw_H = max(np.linalg.norm(quad[3] - quad[0]), np.linalg.norm(quad[2] - quad[1]))
        # Normalize table width into a sweet spot [1600..3000] so tiny or huge photos behave identically
        norm = min(2.5, max(0.5, 2400.0 / max(1.0, max(raw_W, raw_H)))) if max(raw_W, raw_H) < 1600 or max(raw_W, raw_H) > 3200 else 1.0
        W, H = max(200, int(raw_W * norm)), max(200, int(raw_H * norm))
        M = cv2.getPerspectiveTransform(quad, np.float32([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]]))
        im = cv2.warpPerspective(im, M, (W, H), borderValue=(255, 255, 255))
    else:
        # Already tightly cropped photo: normalize width cleanly
        h, w = im.shape[:2]
        if max(h, w) < 1600 or max(h, w) > 3200:
            norm = 2400.0 / max(1.0, max(h, w))
            im = cv2.resize(im, (max(200, int(w * norm)), max(200, int(h * norm))), interpolation=cv2.INTER_CUBIC if norm > 1 else cv2.INTER_AREA)
    im, g, cols = _pick_upright(im)
    H, W = g.shape
    if len(cols) < 3:
        raise ValueError('could not detect P (Present) and A (Absent) columns')
    # Drop outer paper-margin ghost columns (dark desk edge outside the table border)
    # that lack horizontal table row lines.
    while len(cols) > 3 and cols[-1] - cols[-2] > 20 and len(_find_grid_ys(g, cols[-2] + 6, cols[-1] - 6, H)) < 3:
        cols = cols[:-1]
    while len(cols) > 3 and cols[1] - cols[0] > 20 and len(_find_grid_ys(g, cols[0] + 6, cols[1] - 6, H)) < 3:
        cols = cols[1:]
    px1, px2, ax2 = cols[-3], cols[-2], cols[-1]
    cell_w = max(20, min(px2 - px1, ax2 - px2))
    pad = max(4, min(12, cell_w // 22))
    mw = max(12, min(36, cell_w // 6))
    pl = _trim_from_hdr(g, _find_grid_ys(g, px1 + pad, px1 + pad + mw, H), px1, px2)
    pr = _trim_from_hdr(g, _find_grid_ys(g, px2 - pad - mw, px2 - pad, H), px1, px2)
    al = _trim_from_hdr(g, _find_grid_ys(g, px2 + pad, px2 + pad + mw, H), px2, ax2)
    ar = _trim_from_hdr(g, _find_grid_ys(g, ax2 - pad - mw, ax2 - pad, H), px2, ax2)
    # Handle very tight/short tables where bottom outer border touches H-1 and might be missed
    if min(len(pl), len(pr), len(al), len(ar)) < 2:
        raise ValueError('could not detect table row lines')
    pl, pr, al, ar = _align_ys([pl, pr, al, ar])
    n_rows = len(pl) - 1
    # Track row lines at every column boundary (anchored on its own narrow clean strip)
    step = float(np.median(np.diff(pl))) if n_rows >= 1 else float(H)
    def _snap_len(ys_c):
        if len(ys_c) == len(pl) - 1 and ys_c:
            return ys_c + [min(H - 1, int(round(ys_c[-1] + step)))]
        return ys_c
    col_ys = []
    for ci in range(len(cols)):
        if ci == len(cols) - 1:
            ys_c = ar
        elif ci == len(cols) - 2:
            ys_c = pr
        elif ci == len(cols) - 3:
            ys_c = pl
        else:
            x_l, x_r = cols[ci], cols[ci + 1]
            cw_i = max(16, x_r - x_l)
            p_i, m_i = max(4, min(12, cw_i // 22)), max(12, min(36, cw_i // 6))
            s1, s2 = x_l + p_i, min(x_r - p_i, x_l + p_i + m_i)
            cands = [(s1, s2, _find_grid_ys(g, s1, s2, H))]
            if ci > 0:
                px_l = cols[ci - 1]
                s1, s2 = max(px_l + p_i, x_l - p_i - m_i), x_l - p_i
                cands.append((s1, s2, _find_grid_ys(g, s1, s2, H)))
            ys_c = None
            for xl_r, xr_r, raw_c in cands:
                t = _snap_len(_trim_from_hdr(g, raw_c, xl_r, xr_r))
                if len(t) == len(pl):
                    ys_c = t; break
        col_ys.append(ys_c)
    good = [ci for ci, y in enumerate(col_ys) if y is not None]
    for ci in range(len(col_ys)):
        if col_ys[ci] is None and len(good) >= 3:
            xs_g = np.array([cols[j] for j in good], dtype=np.float32)
            col_ys[ci] = [int(round(float(np.polyval(np.polyfit(xs_g, [col_ys[j][k] for j in good], 2), cols[ci]))))
                          for k in range(len(pl))]
        elif col_ys[ci] is None:
            col_ys[ci] = pl
    # Reject any middle column line that jumps off its neighbors (prevents diagonal row-crop skew)
    for ci in range(1, len(col_ys) - 3):
        prev_y, cur_y, next_y = col_ys[ci - 1], col_ys[ci], col_ys[ci + 1]
        if any(abs(cur_y[k] - 0.5 * (prev_y[k] + next_y[k])) > step * 0.45 for k in range(len(pl))):
            t = (cols[ci] - cols[ci - 1]) / max(1.0, cols[ci + 1] - cols[ci - 1])
            col_ys[ci] = [int(round((1 - t) * prev_y[k] + t * next_y[k])) for k in range(len(pl))]
    CW, CH = 180, 72
    def ink_frac(x1, x2, yl1, yr1, yl2, yr2):
        src = np.float32([[x1, yl1], [x2, yr1], [x2, yr2], [x1, yl2]])
        dst = np.float32([[0, 0], [CW - 1, 0], [CW - 1, CH - 1], [0, CH - 1]])
        patch = cv2.warpPerspective(g, cv2.getPerspectiveTransform(src, dst), (CW, CH))
        inner = patch[8:CH - 8, 12:CW - 12]
        paper = np.percentile(inner, 85)
        dark = (paper - inner.astype(np.float32) > 45)
        # If the cell contains a small printed square checkbox (e.g. Assessment Attendance Template),
        # mask out only its thin perimeter so empty boxes read as blank while ticks inside or
        # crossing the box are still counted. Cells without printed checkboxes are unchanged.
        ih, iw = inner.shape[:2]
        cnts, _ = cv2.findContours(dark.astype(np.uint8) * 255, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in cnts:
            bx, by, bw, bh = cv2.boundingRect(cnt)
            if not (14 <= bh <= int(ih * 0.92) and 14 <= bw <= int(iw * 0.55)):
                continue
            cx_b, cy_b = bx + bw / 2.0, by + bh / 2.0
            if abs(cx_b - iw / 2.0) > iw * 0.25 or abs(cy_b - ih / 2.0) > ih * 0.25:
                continue
            # Require hollow interior check via box-shaped solidity (empty or lightly marked checkbox)
            if abs(bw - bh * 1.15) > bh * 0.85:
                continue
            keep = np.ones((ih, iw), dtype=np.uint8)
            cv2.rectangle(keep, (bx, by), (bx + bw, by + bh), 0, thickness=5)
            dark = dark & (keep == 1)
            break
        return float(dark.mean())
    min_row_h = max(14, int(step * 0.45))
    out = []
    for k in range(n_rows):
        if pl[k + 1] - pl[k] < min_row_h: continue
        p_ink = ink_frac(px1, px2, pl[k], pr[k], pl[k + 1], pr[k + 1])
        a_ink = ink_frac(px2, ax2, al[k], ar[k], al[k + 1], ar[k + 1])
        state = [2 if v >= .028 else 1 if v > .018 else 0 for v in (p_ink, a_ink)]
        mark = None if 1 in state or state == [2, 2] else 'P' if state[0] == 2 else 'A'
        why = 'unsure' if 1 in state else 'both ticked' if state == [2, 2] else 'blank' if state == [0, 0] else 'ticked'
        pc = ((px1 + px2) / 2.0, (pl[k] + pr[k] + pl[k + 1] + pr[k + 1]) / 4.0)
        ac = ((px2 + ax2) / 2.0, (al[k] + ar[k] + al[k + 1] + ar[k + 1]) / 4.0)
        row_h = max(44, int(max(c[k + 1] - c[k] for c in col_ys)))
        segs = []
        for ci in range(len(cols) - 1):
            x1, x2 = cols[ci], cols[ci + 1]
            seg_w = max(1, x2 - x1)
            yl1, yr1 = col_ys[ci][k], col_ys[ci + 1][k]
            yl2, yr2 = col_ys[ci][k + 1], col_ys[ci + 1][k + 1]
            segs.append(cv2.warpPerspective(im, cv2.getPerspectiveTransform(
                np.float32([[x1, yl1], [x2, yr1], [x2, yr2], [x1, yl2]]),
                np.float32([[0, 0], [seg_w - 1, 0], [seg_w - 1, row_h - 1], [0, row_h - 1]])),
                (seg_w, row_h), borderValue=(255, 255, 255)))
        crop = np.concatenate(segs, axis=1)
        sz = max(18, int(min(pl[k + 1] - pl[k], px2 - px1) * 0.42))
        out.append(dict(mark=mark, why=why, p=pc, a=ac, size=sz, crop=crop))
    if not out:
        raise ValueError('no student rows found in table')
    return None, im, out

def read_image(im):
    """Read one RGB image array. Returns (page index or None for plain tables, straightened image, row results)."""
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    found, ids, _ = cv2.aruco.ArucoDetector(D).detectMarkers(g)
    ids = [] if ids is None else ids.ravel().tolist()
    if len(ids) != 4 or len({i//4 for i in ids}) != 1 or {i % 4 for i in ids} != {0, 1, 2, 3}:
        uniq_ids = set(ids)
        if 2 <= len(uniq_ids) <= 3 and len({i // 4 for i in uniq_ids}) == 1:
            raise ValueError(f'Only {len(uniq_ids)} of 4 black corner squares are visible — retake flat with all four corners uncovered')
        return _read_table(im)
    src = np.concatenate([found[ids.index((ids[0]//4)*4+c)][0] for c in range(4)])
    dst = np.float32([(x+dx, y+dy) for x, y in CORNERS for dx, dy in ((0,0), (MARKER-1,0), (MARKER-1,MARKER-1), (0,MARKER-1))])
    M = cv2.findHomography(src, dst)[0]
    im = cv2.warpPerspective(im, M, (W, H), borderValue=(255,255,255))
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    tpl = np.full((BOX+11, BOX+11), 255, np.uint8); cv2.rectangle(tpl, (4,4), (BOX+4, BOX+4), 0, 4)
    out = []
    for i in range(PER):
        y = TOP+i*STEP; state, pts, reasons = [], [], set()
        for x in (PX, AX):
            # find the printed box near its expected place (allows slightly curved paper)
            win = g[y-BOX//2-22:y+BOX//2+23, x-22:x+BOX+23]
            res = cv2.matchTemplate(win, tpl, cv2.TM_CCOEFF_NORMED)
            _, score, _, (mx, my) = cv2.minMaxLoc(res)
            if score < .25: state.append(1); reasons.add('unsure'); pts.append((x+BOX/2, y)); continue
            bx, by = x-22+mx+4, y-BOX//2-22+my+4
            paper = np.percentile(win, 85)
            g7 = g[by+7:by+BOX-6, bx+7:bx+BOX-6]
            inner = (paper - g7.astype(int) > 50).mean()
            st = 2 if inner > .06 else 1 if inner > .015 else 0
            if st == 0 and g7.size:
                # Secondary safety guards (only on otherwise-blank boxes; never guess P):
                # 1) 2x2 smoothed faint-ink check (1px extra inset avoids motion-blur border bleed)
                #    catches very faint pencil & light gel pen while suppressing sensor/JPEG noise.
                g8 = g[by+8:by+BOX-7, bx+8:bx+BOX-7]
                faint = float((cv2.blur(paper - g8.astype(np.float32), (2, 2)) > 25).mean()) if g8.size else 0.0
                if faint > .02:
                    st = 1; reasons.add('faint mark')
                else:
                    # 2) Narrow outer halo strip catches strokes hugging/clipping the box border.
                    hl = g[by+5:by+BOX-5, max(0, bx-16):max(1, bx-6)]
                    hr = g[by+5:by+BOX-5, min(W-1, bx+BOX+6):min(W, bx+BOX+16)]
                    halo = max(
                        float((paper - hl.astype(np.float32) > 50).mean()) if hl.size else 0.0,
                        float((paper - hr.astype(np.float32) > 50).mean()) if hr.size else 0.0,
                    )
                    if halo > .03:
                        st = 1; reasons.add('mark near edge')
            elif st == 1:
                reasons.add('unsure')
            state.append(st); pts.append((bx+BOX/2, by+BOX/2))
        mark = None if 1 in state or state == [2,2] else 'P' if state[0] == 2 else 'A'
        if 1 in state:
            why = 'unsure' if 'unsure' in reasons else ('faint mark' if 'faint mark' in reasons else 'mark near edge')
        else:
            why = 'both ticked' if state == [2,2] else 'blank' if state == [0,0] else 'ticked'
        cy = int(pts[0][1])
        out.append(dict(mark=mark, why=why, p=pts[0], a=pts[1], size=BOX, crop=im[cy-30:cy+31, 60:AX+120]))
    return ids[0]//4, im, out

def _find_tesseract():
    import shutil
    for cand in (shutil.which('tesseract'), '/opt/homebrew/bin/tesseract', '/usr/local/bin/tesseract'):
        if cand and os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None

def match_start_sl(rs, students):
    """Auto-detect the first roster Sl No on a plain table page by reading printed digits with Tesseract.
    Returns (start_sl, matched_count) or (None, 0) if Tesseract is unavailable or no confident match is found.
    """
    tess = _find_tesseract()
    if not tess or not rs or not students:
        return None, 0
    import re, subprocess, tempfile
    order_sl = sorted(students)
    idx_by_roll = {str(students[s][2]).strip().removesuffix('.0'): i for i, s in enumerate(order_sl)}
    sl_to_idx = {s: i for i, s in enumerate(order_sl)}
    # Sample up to 6 rows spread across the page for speed and robustness
    n = len(rs)
    sample = sorted({0, min(1, n - 1), n // 4, n // 2, (3 * n) // 4, n - 1})
    votes = {}
    with tempfile.TemporaryDirectory() as td:
        for row_i in sample:
            crop = rs[row_i].get('crop')
            if crop is None or crop.size == 0: continue
            # Left 22% of any standard sheet holds Sl No and Roll No.
            h, w = crop.shape[:2]
            band = crop[:, :max(80, int(w * 0.22))]
            g = cv2.cvtColor(band, cv2.COLOR_RGB2GRAY) if band.ndim == 3 else band
            g = cv2.resize(g, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            g = cv2.copyMakeBorder(g, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=int(np.percentile(g, 90)))
            png_path = os.path.join(td, f'r{row_i}.png')
            cv2.imwrite(png_path, g)
            try:
                out = subprocess.check_output(
                    [tess, png_path, 'stdout', '--psm', '6'],
                    stderr=subprocess.DEVNULL, timeout=5,
                ).decode('utf-8', errors='ignore')
            except Exception:
                continue
            nums = re.findall(r'\d+', out)
            matched_idx = None
            for tok in nums:
                if tok in idx_by_roll:
                    matched_idx = idx_by_roll[tok]
                    break
            if matched_idx is None and nums:
                # Fallback: exact Sl No only if first token matches and is short
                if len(nums) >= 1 and nums[0].isdigit() and len(nums[0]) <= 4:
                    sv = int(nums[0])
                    if sv in sl_to_idx:
                        matched_idx = sl_to_idx[sv]
            if matched_idx is not None:
                start_idx = matched_idx - row_i
                if 0 <= start_idx < len(order_sl):
                    votes[start_idx] = votes.get(start_idx, 0) + 1
    if not votes:
        return None, 0
    best_idx, count = max(votes.items(), key=lambda kv: kv[1])
    if count >= 2 or (len(sample) == 1 and count == 1):
        return order_sl[best_idx], count
    return None, 0

def read(data):
    """Returns (page index or None for plain tables, straightened image, one result per row)."""
    return read_image(load(data))

def label(im, rs, rolls):
    im = im.copy()
    for r, roll in zip(rs, rolls):
        flagged = r['mark'] is None
        col = (255, 110, 0) if flagged else (220, 0, 0)
        thick = 4 if flagged else 2
        tag = f'{roll[-4:]} BOTH?' if r.get('why') == 'both ticked' else f'{roll[-4:]} ?' if flagged else f'{roll[-4:]} {r["mark"]}'
        x, y = int(r['p'][0]-265 if flagged else r['p'][0]-190), int(r['p'][1]+r['size']/2)
        cv2.putText(im, tag, (x, y), 0, .9, col, thick)
        for c in (r['p'], r['a']):
            cv2.circle(im, (int(c[0]), int(c[1])), int(r['size']), col, thick)
            if flagged:
                cv2.circle(im, (int(c[0]), int(c[1])), int(r['size']) + 6, col, 2)
    return im

def _norm_roll(val):
    s = str(val or '').strip()
    if s.endswith('.0') and s[:-2].isdigit():
        s = s[:-2]
    return re.sub(r'[^A-Za-z0-9]', '', s).upper()

def _norm_name(val):
    return re.sub(r'\s+', ' ', re.sub(r'[^A-Za-z0-9 ]', ' ', str(val or '').upper())).strip()

def _find_col(headers_low, keywords):
    for kw in keywords:
        idx = next((v for t, v in headers_low.items() if kw in t), None)
        if idx is not None:
            return idx
    return None

def valid_tabs(src):
    """Return workbook tab names that look like student rosters (ID/Roll + Signature/Attendance, skipping Venue)."""
    wb = openpyxl.load_workbook(src, read_only=True)
    ok = []
    for name in wb.sheetnames:
        if 'venue' in name.lower(): continue
        ws = wb[name]
        for row in ws.iter_rows(max_row=15, values_only=True):
            low = [str(v).lower() for v in row if v]
            has_id = any(k in t for t in low for k in ('roll', 'reg', 'usn', 'htno', 'student id'))
            has_out = any(k in t for t in low for k in ('signature', 'attendance', 'status', 'present'))
            if has_id and has_out:
                ok.append(name); break
    return ok

def roster(src, tab):
    ws = openpyxl.load_workbook(src)[tab]
    for row in ws.iter_rows(max_row=15):
        h = {str(c.value).lower(): c.column for c in row if c.value}
        rc = _find_col(h, ('roll', 'reg', 'usn', 'htno', 'student id'))
        sc = _find_col(h, ('signature', 'attendance', 'status', 'mark'))
        nc = _find_col(h, ('student name', 'name'))
        if rc and sc: break
    else: raise ValueError('No Roll/ID and Signature headings in this tab')
    out = {}
    for r in range(row[0].row + 1, ws.max_row + 1):
        sl_val = ws.cell(r, 1).value
        roll = ws.cell(r, rc).value
        name_val = ws.cell(r, nc).value if nc else ''
        if roll and (isinstance(sl_val, (int, float)) or str(sl_val or '').strip().isdigit()):
            sl = int(float(sl_val))
            out[sl] = (r, sc, str(roll).strip().removesuffix('.0'), str(name_val or '').strip())
    return out

def build_master_roster(src, tabs=None):
    """Build a unified O(1) index across ALL roster tabs (supports 1,000+ students seamlessly)."""
    if isinstance(src, (bytes, bytearray)):
        buf = io.BytesIO(src)
    else:
        src.seek(0)
        buf = io.BytesIO(src.read())
    tab_names = tabs if tabs is not None else valid_tabs(io.BytesIO(buf.getvalue()))
    wb = openpyxl.load_workbook(io.BytesIO(buf.getvalue()), data_only=True)
    records, by_roll, by_name, by_tab, by_len = [], {}, {}, {}, {}
    for tab in tab_names:
        ws = wb[tab]
        hdr_row = rc = sc = nc = slc = None
        for row in ws.iter_rows(max_row=15):
            h = {str(c.value).lower(): c.column for c in row if c.value}
            rc = _find_col(h, ('roll', 'reg', 'usn', 'htno', 'student id'))
            sc = _find_col(h, ('signature', 'attendance', 'status', 'mark'))
            nc = _find_col(h, ('student name', 'name'))
            slc = _find_col(h, ('sl no', 's.no', 'sr no', 'sl')) or 1
            if rc and sc:
                hdr_row = row[0].row
                break
        if hdr_row is None:
            continue
        tab_map = {}
        for r in range(hdr_row + 1, ws.max_row + 1):
            roll_raw = ws.cell(r, rc).value
            if not roll_raw:
                continue
            roll_str = str(roll_raw).strip().removesuffix('.0')
            rk = _norm_roll(roll_str)
            if len(rk) < 3:
                continue
            sl_raw = ws.cell(r, slc).value
            try:
                sl = int(float(sl_raw)) if sl_raw is not None else (r - hdr_row)
            except (ValueError, TypeError):
                sl = r - hdr_row
            name_str = str(ws.cell(r, nc).value or '').strip() if nc else ''
            nk = _norm_name(name_str)
            rec = {
                'uid': f'{tab}::{r}',
                'tab': tab,
                'row': r,
                'col': sc,
                'sl': sl,
                'roll': roll_str,
                'roll_key': rk,
                'name': name_str,
                'name_key': nk,
            }
            records.append(rec)
            by_roll[rk] = rec
            by_len.setdefault(len(rk), []).append(rk)
            if nk:
                by_name.setdefault(nk, []).append(rec)
            tab_map[sl] = (r, sc, roll_str, name_str)
        by_tab[tab] = tab_map
    return {
        'tabs': list(by_tab.keys()),
        'records': records,
        'by_roll': by_roll,
        'by_name': by_name,
        'by_len': by_len,
        'by_tab': by_tab,
    }

def match_student(master, roll='', name=''):
    """Match a student across ALL tabs by exact ID/Roll, 1-digit fuzzy ID, exact Name, or fuzzy Name."""
    rk = _norm_roll(roll)
    by_roll = master['by_roll']
    if rk and rk in by_roll:
        return by_roll[rk], 'roll exact'
    if rk and len(rk) >= 6:
        cands = master['by_len'].get(len(rk), [])
        close = [k for k in cands if sum(a != b for a, b in zip(rk, k)) == 1]
        if len(close) == 1:
            return by_roll[close[0]], 'roll fuzzy'
    nk = _norm_name(name)
    if nk:
        hits = master['by_name'].get(nk, [])
        if len(hits) == 1:
            return hits[0], 'name exact'
        if len(nk) >= 5:
            best_score, best_rec, second = 0.0, None, 0.0
            for cand_name, recs in master['by_name'].items():
                if len(recs) != 1: continue
                if abs(len(cand_name) - len(nk)) > 5: continue
                sc = difflib.SequenceMatcher(None, nk, cand_name).ratio()
                if sc > best_score:
                    second, best_score, best_rec = best_score, sc, recs[0]
                elif sc > second:
                    second = sc
            if best_score >= 0.86 and (best_score - second) >= 0.06:
                return best_rec, 'name fuzzy'
    return None, 'unmatched'

_CHECKBOX_CHARS = {'□', '☐', '◻', '▢', '▪', '▫', '☑', '☒'}

def read_digital_pdf(data, filename, master, blank_as_check=False):
    """Fast vector-text + pixel checkbox reader for digital PDFs (1,000+ students in ~1s).
    Returns (records, page_previews) or None if the PDF appears to be scanned/image-only.
    """
    safe_name, kind = security.validate_scan_bytes(data, filename or 'upload.pdf')
    if kind != 'pdf':
        return None
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(data)
    try:
        n_pages = len(doc)
        if n_pages == 0:
            raise ValueError('PDF has no pages')
        if n_pages > security.MAX_PDF_PAGES:
            raise ValueError(f'PDF has {n_pages} pages (safety limit is {security.MAX_PDF_PAGES})')
        # Quick check: does the PDF contain embedded text matching our roster?
        sample_txt = ''
        for i in range(min(3, n_pages)):
            sample_txt += ' ' + doc[i].get_textpage().get_text_range()
        if len(sample_txt.strip()) < 40:
            return None
        by_roll = master['by_roll']
        sample_tokens = re.findall(r'[A-Za-z0-9]{4,}', sample_txt.upper())
        if not any(tok in by_roll for tok in sample_tokens):
            return None

        sc = 220.0 / 72.0
        all_items, previews = [], []
        for p_idx in range(n_pages):
            pg = doc[p_idx]
            pw, ph = pg.get_size()
            page_label = f'{safe_name} (p{p_idx + 1})' if n_pages > 1 else safe_name
            tp = pg.get_textpage()
            txt = tp.get_text_range()
            # Render once per page
            render_sc = min(sc, 3000.0 / max(1.0, max(pw, ph)))
            img = np.array(pg.render(scale=render_sc).to_pil().convert('RGB'))
            gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)

            # 1. Gather checkbox charboxes (PDF coords) grouped into row pairs (P, A)
            boxes = []
            for ci, ch in enumerate(txt):
                if ch in _CHECKBOX_CHARS:
                    l, b, r, t = tp.get_charbox(ci)
                    if (r - l) > 1.0 and (t - b) > 1.0:
                        boxes.append((l, b, r, t, (l + r) * 0.5, (b + t) * 0.5))
            # Group boxes sharing the same horizontal row (within 4 pt vertically)
            boxes.sort(key=lambda b: (-b[5], b[4]))
            box_rows = []
            for bx in boxes:
                if box_rows and abs(bx[5] - box_rows[-1]['y']) <= 4.5:
                    box_rows[-1]['items'].append(bx)
                else:
                    box_rows.append({'y': bx[5], 'items': [bx]})
            for br in box_rows:
                br['items'].sort(key=lambda b: b[4])

            # 2. Match every text token/line to a student in master roster with its PDF y-coordinate
            found_rows = []
            used_uids_pg = set()
            pos = 0
            for m in re.finditer(r'[A-Za-z0-9]{4,}', txt):
                tok = m.group(0).upper()
                rec = by_roll.get(tok)
                if rec is None or rec['uid'] in used_uids_pg:
                    continue
                l, b, r, t = tp.get_charbox(m.start())
                used_uids_pg.add(rec['uid'])
                found_rows.append({'rec': rec, 'y': (b + t) * 0.5, 'method': 'roll exact'})

            # Also try line-level name matching for any box_row not matched by roll number
            if len(found_rows) < len(box_rows):
                matched_ys = [fr['y'] for fr in found_rows]
                # Walk newline-delimited lines with char offsets
                off = 0
                for line in txt.splitlines(True):
                    clean = line.strip()
                    if clean and not any(tok in by_roll for tok in re.findall(r'[A-Za-z0-9]{4,}', clean.upper())):
                        rec, meth = match_student(master, roll='', name=clean)
                        if rec is not None and rec['uid'] not in used_uids_pg:
                            ci = off + line.find(clean)
                            if 0 <= ci < len(txt):
                                l, b, r, t = tp.get_charbox(ci)
                                ym = (b + t) * 0.5
                                if all(abs(ym - my) > 5.0 for my in matched_ys):
                                    used_uids_pg.add(rec['uid'])
                                    matched_ys.append(ym)
                                    found_rows.append({'rec': rec, 'y': ym, 'method': meth})
                    off += len(line)

            if not found_rows:
                # Image-only or unrelated page: skip cleanly for caller to fall back if needed
                continue

            found_rows.sort(key=lambda fr: -fr['y'])
            # Determine median row spacing for clean crops
            ys_list = [fr['y'] for fr in found_rows]
            row_step_pt = float(np.median(np.abs(np.diff(ys_list)))) if len(ys_list) >= 2 else 16.0
            row_step_px = max(24, int(round(row_step_pt * render_sc)))

            # Build per-row result & preview overlay
            lbl_im = img.copy()
            # Table horizontal span from matched page boxes
            x_min_px = int(round(pw * 0.05 * render_sc))
            x_max_px = int(round(pw * 0.95 * render_sc))
            # Default P/A center X from median of checkbox rows if available
            pair_rows = [br for br in box_rows if len(br['items']) >= 2]
            default_px = float(np.median([br['items'][-2][4] for br in pair_rows])) if pair_rows else pw * 0.83
            default_ax = float(np.median([br['items'][-1][4] for br in pair_rows])) if pair_rows else pw * 0.89

            def _box_dark(b_tuple):
                l, b, r, t = b_tuple[:4]
                x1, x2 = int(round(l * render_sc)), int(round(r * render_sc))
                y1, y2 = int(round((ph - t) * render_sc)), int(round((ph - b) * render_sc))
                pad_x = max(1, (x2 - x1) // 6)
                pad_y = max(1, (y2 - y1) // 6)
                inner = gray[max(0, y1 + pad_y):max(1, y2 - pad_y), max(0, x1 + pad_x):max(1, x2 - pad_x)]
                if inner.size == 0:
                    return 0.0, ((x1 + x2) / 2.0, (y1 + y2) / 2.0), max(8, int((x2 - x1) * 0.9))
                return float((inner < 160).mean()), ((x1 + x2) / 2.0, (y1 + y2) / 2.0), max(10, int((x2 - x1) * 0.95))

            for fr in found_rows:
                rec = fr['rec']
                y_pt = fr['y']
                # Pick nearest checkbox pair row within 0.6 * row_step
                best_br = min(pair_rows, key=lambda br: abs(br['y'] - y_pt)) if pair_rows else None
                if best_br is not None and abs(best_br['y'] - y_pt) <= max(6.0, row_step_pt * 0.6):
                    p_box, a_box = best_br['items'][-2], best_br['items'][-1]
                    p_dark, pc, sz = _box_dark(p_box)
                    a_dark, ac, _ = _box_dark(a_box)
                else:
                    # No Unicode □ found on this row: sample around default_px, default_ax
                    yc_px = int(round((ph - y_pt) * render_sc))
                    hw = max(6, int(round(row_step_px * 0.25)))
                    px_c, ax_c = int(round(default_px * render_sc)), int(round(default_ax * render_sc))
                    p_inner = gray[max(0, yc_px - hw):yc_px + hw, max(0, px_c - hw):px_c + hw]
                    a_inner = gray[max(0, yc_px - hw):yc_px + hw, max(0, ax_c - hw):ax_c + hw]
                    p_dark = float((p_inner < 160).mean()) if p_inner.size else 0.0
                    a_dark = float((a_inner < 160).mean()) if a_inner.size else 0.0
                    pc, ac, sz = (float(px_c), float(yc_px)), (float(ax_c), float(yc_px)), hw + 4

                state = [2 if v >= 0.12 else 1 if v > 0.03 else 0 for v in (p_dark, a_dark)]
                if 1 in state:
                    mark, why = None, 'unsure'
                elif state == [2, 2]:
                    mark, why = None, 'both ticked'
                elif state == [0, 0]:
                    mark, why = (None, 'blank') if blank_as_check else ('A', 'blank')
                elif state[0] == 2:
                    mark, why = 'P', 'ticked'
                else:
                    mark, why = 'A', 'ticked'

                cy_px = int(round((pc[1] + ac[1]) * 0.5))
                half_h = max(14, int(round(row_step_px * 0.58)))
                crop = img[max(0, cy_px - half_h):min(img.shape[0], cy_px + half_h), x_min_px:x_max_px]

                # Draw circle highlight on full-page preview
                flagged = mark is None
                col = (255, 110, 0) if flagged else (220, 0, 0)
                thick = 3 if flagged else 2
                for c in (pc, ac):
                    cv2.circle(lbl_im, (int(c[0]), int(c[1])), sz, col, thick)
                    if flagged:
                        cv2.circle(lbl_im, (int(c[0]), int(c[1])), sz + 4, col, 1)
                tag = 'BOTH?' if why == 'both ticked' else '?' if flagged else mark
                cv2.putText(lbl_im, tag, (int(pc[0] - sz * 2.8), int(pc[1] + 5)), 0, 0.55, col, 2)

                all_items.append({
                    'file': page_label,
                    'rec': rec,
                    'match_method': fr['method'],
                    'mark': mark,
                    'why': why,
                    'p': pc,
                    'a': ac,
                    'size': sz,
                    'crop': crop,
                    'key': f'pdf_{p_idx}_{rec["uid"]}',
                })
            previews.append((page_label, lbl_im))

        if not all_items:
            return None
        return all_items, previews
    finally:
        doc.close()

def match_page_to_master(rs, master):
    """For scanned photos/image PDFs, identify the matching batch rows across ALL tabs via Tesseract Roll/Name OCR."""
    tess = _find_tesseract()
    if not tess or not rs or not master['records']:
        return None, None
    import subprocess, tempfile
    n = len(rs)
    sample = sorted({0, min(1, n - 1), n // 4, n // 2, (3 * n) // 4, n - 1})
    votes = {}  # (tab, start_idx_in_tab) -> count
    tab_lists = {t: sorted(m.items()) for t, m in master['by_tab'].items()}
    tab_pos = {
        t: {str(roll).strip().removesuffix('.0'): idx for idx, (_, (_, _, roll, _)) in enumerate(items)}
        for t, items in tab_lists.items()
    }
    with tempfile.TemporaryDirectory() as td:
        for row_i in sample:
            crop = rs[row_i].get('crop')
            if crop is None or crop.size == 0: continue
            h, w = crop.shape[:2]
            band = crop[:, :max(80, int(w * 0.28))]
            g = cv2.cvtColor(band, cv2.COLOR_RGB2GRAY) if band.ndim == 3 else band
            g = cv2.resize(g, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            g = cv2.copyMakeBorder(g, 16, 16, 16, 16, cv2.BORDER_CONSTANT, value=int(np.percentile(g, 90)))
            p = os.path.join(td, f'r{row_i}.png')
            cv2.imwrite(p, g)
            try:
                out = subprocess.check_output([tess, p, 'stdout', '--psm', '6'], stderr=subprocess.DEVNULL, timeout=5).decode('utf-8', errors='ignore')
            except Exception:
                continue
            tokens = re.findall(r'[A-Za-z0-9]{4,}', out.upper())
            matched = None
            for tok in tokens:
                rec = master['by_roll'].get(tok)
                if rec is not None:
                    matched = rec; break
            if matched is not None:
                t = matched['tab']
                idx_in_tab = tab_pos[t].get(matched['roll'])
                if idx_in_tab is not None:
                    s_idx = idx_in_tab - row_i
                    if 0 <= s_idx < len(tab_lists[t]):
                        votes[(t, s_idx)] = votes.get((t, s_idx), 0) + 1
    if not votes:
        return None, None
    (best_tab, best_start), count = max(votes.items(), key=lambda kv: kv[1])
    if count >= 2 or (len(sample) == 1 and count == 1):
        items = tab_lists[best_tab][best_start:best_start + n]
        recs = [
            {
                'uid': f'{best_tab}::{r}',
                'tab': best_tab,
                'row': r,
                'col': c,
                'sl': sl,
                'roll': roll,
                'roll_key': _norm_roll(roll),
                'name': nm,
                'name_key': _norm_name(nm),
            }
            for sl, (r, c, roll, nm) in items
        ]
        return recs, f'{best_tab} (auto-matched {count} roll(s))'
    return None, None

def export_master(src, items):
    """Write P/A marks for unified student items directly into each student's exact tab & single Signature column."""
    wb = openpyxl.load_workbook(src)
    for item in items:
        mark = item['final']
        rec = item['rec']
        if mark in ('P', 'A') and rec is not None:
            wb[rec['tab']].cell(rec['row'], rec['col'], mark)
    out = io.BytesIO(); wb.save(out); return out.getvalue()

def export(src, tab, students, final):
    return export_multi(src, {tab: (students, final)})

def export_multi(src, tab_results):
    """Write P/A marks for one or more batch tabs into the single Signature column of each tab."""
    wb = openpyxl.load_workbook(src)
    for tab, (students, final) in tab_results.items():
        ws = wb[tab]
        for sl, mark in final.items():
            if mark in ('P', 'A'):
                r, c = students[sl][:2]
                ws.cell(r, c, mark)
    out = io.BytesIO(); wb.save(out); return out.getvalue()

def save_audit_log(reviewer, workbook_name, tab_summaries, overrides, target='local', base_dir=None):
    """Save a timestamped JSON + append-only CSV audit log under <base_dir>/runs/ with owner-only perms."""
    base = base_dir or os.path.dirname(os.path.abspath(__file__))
    runs_dir = os.path.join(base, 'runs')
    os.makedirs(runs_dir, mode=0o700, exist_ok=True)
    security.secure_chmod(runs_dir, is_dir=True)
    safe_reviewer = security.sanitize_text(reviewer)
    safe_wb = security.sanitize_filename(workbook_name, 'roster.xlsx')
    ts = datetime.datetime.now().isoformat(timespec='seconds')
    entry = {
        'timestamp': ts,
        'reviewer': safe_reviewer,
        'workbook': safe_wb,
        'target': target,
        'tabs': tab_summaries,
        'overrides': overrides,
    }
    stamp = ts.replace(':', '-')
    json_path = os.path.join(runs_dir, f'audit_{stamp}.json')
    with open(json_path, 'w', encoding='utf-8') as f:
        json.dump(entry, f, indent=2)
    security.secure_chmod(json_path)
    csv_path = os.path.join(runs_dir, 'audit_log.csv')
    exists = os.path.exists(csv_path)
    with open(csv_path, 'a', newline='', encoding='utf-8') as f:
        wr = csv.writer(f)
        if not exists:
            wr.writerow(['timestamp', 'reviewer', 'workbook', 'target', 'tab', 'present', 'absent', 'override_count'])
        for tab, s in tab_summaries.items():
            ov_n = sum(1 for o in overrides if o.get('tab') == tab)
            wr.writerow([
                ts,
                security.csv_safe(safe_reviewer),
                security.csv_safe(safe_wb),
                security.csv_safe(target),
                security.csv_safe(tab),
                s['P'],
                s['A'],
                ov_n,
            ])
    security.secure_chmod(csv_path)
    return json_path, csv_path

def _sheet_id(url_or_id):
    return security.validate_sheet_id(url_or_id)

def sync_google_sheet(url_or_id, creds_info, tab_results):
    """Update Google Sheet tabs matched by name (stripped, case-insensitive) and rows matched by Roll No."""
    import gspread
    from google.oauth2.service_account import Credentials
    scopes = ['https://www.googleapis.com/auth/spreadsheets']
    if isinstance(creds_info, (str, os.PathLike)):
        creds = Credentials.from_service_account_file(str(creds_info), scopes=scopes)
    else:
        creds = Credentials.from_service_account_info(creds_info, scopes=scopes)
    gc = gspread.authorize(creds)
    sh = gc.open_by_key(_sheet_id(url_or_id))
    ws_map = {ws.title.strip().lower(): ws for ws in sh.worksheets()}
    report = {}
    for tab, (students, final) in tab_results.items():
        ws = ws_map.get(tab.strip().lower())
        if ws is None:
            report[tab] = {'updated': 0, 'missing': len(final), 'error': f'Tab "{tab}" not found in Google Sheet'}
            continue
        vals = ws.get_all_values()
        hdr_row = roll_col = sig_col = None
        for r_idx, row in enumerate(vals[:15]):
            low = [str(v).lower() for v in row]
            rc = next((i for i, t in enumerate(low) if 'roll' in t), None)
            sc = next((i for i, t in enumerate(low) if 'signature' in t), None)
            if rc is not None and sc is not None:
                hdr_row, roll_col, sig_col = r_idx, rc, sc; break
        if hdr_row is None:
            report[tab] = {'updated': 0, 'missing': len(final), 'error': f'No Roll/Signature columns in "{ws.title}"'}
            continue
        row_by_roll = {}
        for r_idx in range(hdr_row + 1, len(vals)):
            if roll_col < len(vals[r_idx]):
                rk = str(vals[r_idx][roll_col]).strip().removesuffix('.0')
                if rk: row_by_roll[rk] = r_idx + 1  # 1-based for Sheets
        col_letter = openpyxl.utils.get_column_letter(sig_col + 1)
        updates, missing = [], 0
        for sl, mark in final.items():
            if mark not in ('P', 'A'): continue
            roll = students[sl][2].strip().removesuffix('.0')
            row_num = row_by_roll.get(roll)
            if row_num is None:
                missing += 1; continue
            updates.append({'range': f'{col_letter}{row_num}', 'values': [[mark]]})
        if updates:
            ws.batch_update(updates, value_input_option='USER_ENTERED')
        report[tab] = {'updated': len(updates), 'missing': missing, 'sheet_tab': ws.title}
    return report
