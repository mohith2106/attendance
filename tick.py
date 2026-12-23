import io, json, csv, os, datetime, cv2, numpy as np, openpyxl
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

def make_pdf(students, title, paper='A4'):
    """Printable sheet (30 students/page) scaled cleanly onto any paper size (A3/A4/A5/Letter/Legal)."""
    pw, ph = PAPERS.get(paper, (W, H))
    sls = sorted(students); pages = []
    font_h = ImageFont.load_default(size=28)
    font = ImageFont.load_default(size=23)
    font_s = ImageFont.load_default(size=19)
    n_pages = max(1, (len(sls)+PER-1)//PER)
    for pg in range(n_pages):
        im = Image.new('L', (W, H), 255); d = ImageDraw.Draw(im)
        for c, xy in enumerate(CORNERS):
            im.paste(Image.fromarray(cv2.aruco.generateImageMarker(D, pg*4+c, MARKER)), xy)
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
    means = [float(g[ys[i]:ys[i + 1], x1:x2].mean()) for i in range(n_chk)]
    body_med = float(np.median([g[ys[i]:ys[i + 1], x1:x2].mean() for i in range(min(len(ys) - 1, max(3, n_chk)), len(ys) - 1)])) if len(ys) > 4 else max(means)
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
    CW, CH = 180, 72
    def ink_frac(x1, x2, yl1, yr1, yl2, yr2):
        src = np.float32([[x1, yl1], [x2, yr1], [x2, yr2], [x1, yl2]])
        dst = np.float32([[0, 0], [CW - 1, 0], [CW - 1, CH - 1], [0, CH - 1]])
        patch = cv2.warpPerspective(g, cv2.getPerspectiveTransform(src, dst), (CW, CH))
        inner = patch[8:CH - 8, 12:CW - 12]
        paper = np.percentile(inner, 85)
        return float((paper - inner.astype(np.float32) > 45).mean())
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
        return _read_table(im)
    src = np.concatenate([found[ids.index((ids[0]//4)*4+c)][0] for c in range(4)])
    dst = np.float32([(x+dx, y+dy) for x, y in CORNERS for dx, dy in ((0,0), (MARKER-1,0), (MARKER-1,MARKER-1), (0,MARKER-1))])
    M = cv2.findHomography(src, dst)[0]
    im = cv2.warpPerspective(im, M, (W, H), borderValue=(255,255,255))
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    tpl = np.full((BOX+11, BOX+11), 255, np.uint8); cv2.rectangle(tpl, (4,4), (BOX+4, BOX+4), 0, 4)
    out = []
    for i in range(PER):
        y = TOP+i*STEP; state, pts = [], []
        for x in (PX, AX):
            # find the printed box near its expected place (allows slightly curved paper)
            win = g[y-BOX//2-22:y+BOX//2+23, x-22:x+BOX+23]
            res = cv2.matchTemplate(win, tpl, cv2.TM_CCOEFF_NORMED)
            _, score, _, (mx, my) = cv2.minMaxLoc(res)
            if score < .25: state.append(1); pts.append((x+BOX/2, y)); continue
            bx, by = x-22+mx+4, y-BOX//2-22+my+4
            paper = np.percentile(win, 85)
            inner = (paper - g[by+7:by+BOX-6, bx+7:bx+BOX-6].astype(int) > 50).mean()
            state.append(2 if inner > .06 else 1 if inner > .015 else 0); pts.append((bx+BOX/2, by+BOX/2))
        mark = None if 1 in state or state == [2,2] else 'P' if state[0] == 2 else 'A'
        why = 'unsure' if 1 in state else 'both ticked' if state == [2,2] else 'blank' if state == [0,0] else 'ticked'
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

def roster(src, tab):
    ws = openpyxl.load_workbook(src)[tab]
    for row in ws.iter_rows(max_row=15):
        h = {str(c.value).lower(): c.column for c in row if c.value}
        col = lambda k: next((v for t, v in h.items() if k in t), None)
        if col('roll') and col('signature'): break
    else: raise ValueError('No Roll and Signature headings in this tab')
    out = {}
    for r in range(row[0].row+1, ws.max_row+1):
        sl, roll = ws.cell(r, 1).value, ws.cell(r, col('roll')).value
        if roll and isinstance(sl, (int, float)):
            out[int(sl)] = (r, col('signature'), str(roll).removesuffix('.0'), ws.cell(r, col('name')).value)
    return out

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

def valid_tabs(src):
    """Return workbook tab names that look like student rosters (Roll + Signature columns, skipping Venue)."""
    wb = openpyxl.load_workbook(src, read_only=True)
    ok = []
    for name in wb.sheetnames:
        if 'venue' in name.lower(): continue
        ws = wb[name]
        for row in ws.iter_rows(max_row=15, values_only=True):
            low = [str(v).lower() for v in row if v]
            if any('roll' in t for t in low) and any('signature' in t for t in low):
                ok.append(name); break
    return ok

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
