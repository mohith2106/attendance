"""Assessment Attendance Template PDF & Excel (.xlsx) generator.
Matches the exact 8-column printable table layout (no corner squares):
  Sl No | Roll No. | Student Name | Email ID | Batch | LAB | P (Present) | A (Absent)
43 rows per page with the title and header row repeated on every page.
Auto-fills all matching columns from the uploaded Excel workbook (blank if missing).
"""

import io
import os
import re
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.pagebreak import Break
from PIL import Image, ImageDraw, ImageFont
import tick

ROWS_PER_PAGE = 43
TEMPLATE_TITLE = 'Assessment Attendance Template'
HEADERS = ['Sl No', 'Roll No.', 'Student Name', 'Email ID', 'Batch', 'LAB', 'P (Present)', 'A (Absent)']
# Fractional column widths summing to 1.00 (matches the attached A4 PDF proportions)
COL_FRACS = [0.062, 0.158, 0.215, 0.220, 0.105, 0.070, 0.085, 0.085]
# Approximate Excel column character widths matching the same proportions for A4 portrait
XLSX_COL_WIDTHS = [7.5, 19.0, 26.5, 28.0, 13.0, 9.0, 11.5, 11.5]

_PAPER_SIZES_XLSX = {
    'A4': 9,
    'Letter': 1,
    'Legal': 5,
    'A5': 11,
    'A3': 8,
}


def _clean_val(val):
    if val is None:
        return ''
    s = str(val).strip()
    if s.endswith('.0'):
        stem = s[:-2]
        if stem.lstrip('-').isdigit():
            return stem
    return s


def _excel_safe_text(val):
    s = _clean_val(val)
    if s and s[0] in ('=', '+', '-', '@'):
        return "'" + s
    return s


def _find_col_idx(headers_low, keywords):
    for kw in keywords:
        for col_i, h in headers_low.items():
            if kw in h:
                return col_i
    return None


def _safe_sheet_name(name, used):
    cleaned = re.sub(r'[:\\/?*\[\]]+', ' ', str(name or 'Sheet')).strip() or 'Sheet'
    base = cleaned[:31]
    cand = base
    n = 2
    while cand.lower() in used:
        suffix = f' ({n})'
        cand = base[:31 - len(suffix)] + suffix
        n += 1
    used.add(cand.lower())
    return cand


def extract_tab_rows(book_bytes, tab_name):
    """Extract auto-filled row dicts for one roster tab from raw .xlsx bytes."""
    wb = openpyxl.load_workbook(io.BytesIO(book_bytes), data_only=True)
    if tab_name not in wb.sheetnames:
        return []
    ws = wb[tab_name]
    hdr_row = None
    headers_low = {}
    for row in ws.iter_rows(max_row=15):
        h = {c.column: str(c.value).strip().lower() for c in row if c.value is not None and str(c.value).strip()}
        rc = _find_col_idx(h, ('roll', 'reg', 'usn', 'htno', 'student id'))
        sc = _find_col_idx(h, ('signature', 'attendance', 'status', 'present', 'mark'))
        if rc and sc:
            hdr_row = row[0].row
            headers_low = h
            break
    if hdr_row is None:
        return []

    slc = _find_col_idx(headers_low, ('sl no', 's.no', 'sr no', 'sno', 'sl'))
    rc = _find_col_idx(headers_low, ('roll', 'reg', 'usn', 'htno', 'student id'))
    nc = _find_col_idx(headers_low, ('student name', 'name'))
    ec = _find_col_idx(headers_low, ('email', 'e-mail', 'mail'))
    bc = _find_col_idx(headers_low, ('batch', 'section', 'group'))
    lc = _find_col_idx(headers_low, ('lab', 'room', 'venue'))

    rows = []
    auto_sl = 0
    for r in range(hdr_row + 1, ws.max_row + 1):
        roll = _clean_val(ws.cell(r, rc).value) if rc else ''
        if not roll or len(tick._norm_roll(roll)) < 3:
            continue
        auto_sl += 1
        sl_raw = ws.cell(r, slc).value if slc else None
        sl = _clean_val(sl_raw) if sl_raw not in (None, '') else str(auto_sl)
        rows.append({
            'sl': sl,
            'roll': roll,
            'name': _clean_val(ws.cell(r, nc).value) if nc else '',
            'email': _clean_val(ws.cell(r, ec).value) if ec else '',
            'batch': _clean_val(ws.cell(r, bc).value) if bc else '',
            'lab': _clean_val(ws.cell(r, lc).value) if lc else '',
        })
    return rows


def _load_font(size, bold=False):
    cands = (
        [
            '/System/Library/Fonts/Supplemental/Arial Bold.ttf',
            '/System/Library/Fonts/Helvetica.ttc',
            '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
        ]
        if bold
        else [
            '/System/Library/Fonts/Supplemental/Arial.ttf',
            '/System/Library/Fonts/Helvetica.ttc',
            '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        ]
    )
    for path in cands:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                pass
    return ImageFont.load_default(size=size)


def _fit_text(draw, text, font, max_w):
    if not text:
        return ''
    if draw.textlength(text, font=font) <= max_w:
        return text
    ell = '...'
    out = text
    while out and draw.textlength(out + ell, font=font) > max_w:
        out = out[:-1]
    return (out + ell) if out else ''


def make_template_pdf(rows, paper='A4', title=TEMPLATE_TITLE):
    """Render exact 8-column Assessment Attendance Template PDF (43 rows/page, header repeated)."""
    base_w, base_h = tick.PAPERS.get('A4', (1654, 2339))
    pw, ph = tick.PAPERS.get(paper, (base_w, base_h))

    margin_x = 84
    margin_top = 84
    margin_bottom = 84
    table_w = base_w - 2 * margin_x
    col_ws = [int(round(table_w * f)) for f in COL_FRACS]
    # Ensure last column finishes flush at right edge
    col_xs = [margin_x]
    for w in col_ws:
        col_xs.append(col_xs[-1] + w)
    col_xs[-1] = margin_x + table_w

    title_h = 46
    hdr_h = 46
    body_h = (base_h - margin_top - margin_bottom - title_h - hdr_h)
    row_h = body_h / ROWS_PER_PAGE

    f_title = _load_font(22, bold=True)
    f_hdr = _load_font(19, bold=True)
    f_cell = _load_font(17, bold=False)

    n_pages = max(1, (len(rows) + ROWS_PER_PAGE - 1) // ROWS_PER_PAGE)
    pages = []

    for pg in range(n_pages):
        im = Image.new('L', (base_w, base_h), 255)
        d = ImageDraw.Draw(im)
        slice_rows = rows[pg * ROWS_PER_PAGE:(pg + 1) * ROWS_PER_PAGE]
        n_draw = ROWS_PER_PAGE

        y_top = margin_top
        y_hdr = y_top + title_h
        y_body = y_hdr + hdr_h
        y_end = int(round(y_body + n_draw * row_h))

        # Top merged title band
        d.rectangle([col_xs[0], y_top, col_xs[-1], y_hdr], fill=242, outline=0, width=2)
        tw = d.textlength(title, font=f_title)
        d.text(((col_xs[0] + col_xs[-1] - tw) / 2, y_top + (title_h - 22) / 2 - 2), title, font=f_title, fill=0)

        # Column header row (subtle light gray improves automatic table-header detection on phone photos)
        d.rectangle([col_xs[0], y_hdr, col_xs[-1], y_body], fill=228, outline=0, width=2)
        for ci, h_txt in enumerate(HEADERS):
            cx1, cx2 = col_xs[ci], col_xs[ci + 1]
            lbl = _fit_text(d, h_txt, f_hdr, cx2 - cx1 - 8)
            lw = d.textlength(lbl, font=f_hdr)
            d.text((cx1 + (cx2 - cx1 - lw) / 2, y_hdr + (hdr_h - 19) / 2 - 2), lbl, font=f_hdr, fill=0)

        # Rows + centered square checkboxes (thin crisp border matching attached PDF)
        box_sz = max(14, int(round(min(row_h * 0.44, 21))))
        for i in range(n_draw):
            ry1 = int(round(y_body + i * row_h))
            ry2 = int(round(y_body + (i + 1) * row_h))
            d.line([(col_xs[0], ry2), (col_xs[-1], ry2)], fill=0, width=2)
            cy = (ry1 + ry2) / 2
            if i < len(slice_rows):
                rec = slice_rows[i]
                vals = [rec['sl'], rec['roll'], rec['name'], rec['email'], rec['batch'], rec['lab']]
                for ci, v in enumerate(vals):
                    cx1, cx2 = col_xs[ci], col_xs[ci + 1]
                    txt = _fit_text(d, v, f_cell, cx2 - cx1 - 12)
                    if ci in (0, 4, 5):
                        vw = d.textlength(txt, font=f_cell)
                        d.text((cx1 + (cx2 - cx1 - vw) / 2, cy - 10), txt, font=f_cell, fill=0)
                    else:
                        d.text((cx1 + 8, cy - 10), txt, font=f_cell, fill=0)
            # Centered thin checkbox square in P (Present) and A (Absent)
            for ci in (6, 7):
                cx_mid = (col_xs[ci] + col_xs[ci + 1]) / 2
                bx1 = int(round(cx_mid - box_sz / 2))
                by1 = int(round(cy - box_sz / 2))
                d.rectangle([bx1, by1, bx1 + box_sz, by1 + box_sz], outline=40, width=2)

        # Vertical grid lines & crisp outer border
        for x in col_xs:
            d.line([(x, y_hdr), (x, y_end)], fill=0, width=2)
        d.rectangle([col_xs[0], y_top, col_xs[-1], y_end], outline=0, width=2)

        if (pw, ph) != (base_w, base_h):
            sc = min(pw / base_w, ph / base_h)
            nw, nh = max(1, int(round(base_w * sc))), max(1, int(round(base_h * sc)))
            sheet = Image.new('L', (pw, ph), 255)
            sheet.paste(im.resize((nw, nh), Image.Resampling.LANCZOS), ((pw - nw) // 2, (ph - nh) // 2))
            im = sheet
        pages.append(im)

    out = io.BytesIO()
    pages[0].save(out, 'PDF', resolution=200, save_all=True, append_images=pages[1:])
    return out.getvalue(), pages


def _write_template_sheet(ws, rows, paper='A4', title=TEMPLATE_TITLE):
    thin = Side(border_style='thin', color='000000')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_title = PatternFill(fill_type='solid', fgColor='F2F2F2')
    f_title = Font(name='Arial', size=11, bold=True, color='000000')
    f_hdr = Font(name='Arial', size=10, bold=True, color='000000')
    f_cell = Font(name='Arial', size=9.5, color='000000')
    f_box = Font(name='Arial', size=11, color='000000')

    al_center = Alignment(horizontal='center', vertical='center', wrap_text=False)
    al_left = Alignment(horizontal='left', vertical='center', wrap_text=False)

    # Row 1: merged title
    ws.merge_cells('A1:H1')
    c_title = ws.cell(1, 1, title)
    c_title.font = f_title
    c_title.alignment = al_center
    c_title.fill = fill_title
    for col_i in range(1, 9):
        ws.cell(1, col_i).border = border
    ws.row_dimensions[1].height = 20

    # Row 2: bold headers
    for col_i, h in enumerate(HEADERS, start=1):
        ch = ws.cell(2, col_i, h)
        ch.font = f_hdr
        ch.alignment = al_center
        ch.border = border
    ws.row_dimensions[2].height = 20

    # Column widths
    for col_i, width in enumerate(XLSX_COL_WIDTHS, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(col_i)].width = width

    # Pad final page neatly to a multiple of ROWS_PER_PAGE (matching the attached PDF)
    total_rows = max(ROWS_PER_PAGE, ((len(rows) + ROWS_PER_PAGE - 1) // ROWS_PER_PAGE) * ROWS_PER_PAGE)
    for i in range(total_rows):
        r_excel = 3 + i
        rec = rows[i] if i < len(rows) else None
        vals = [
            _excel_safe_text(rec['sl']) if rec else '',
            _excel_safe_text(rec['roll']) if rec else '',
            _excel_safe_text(rec['name']) if rec else '',
            _excel_safe_text(rec['email']) if rec else '',
            _excel_safe_text(rec['batch']) if rec else '',
            _excel_safe_text(rec['lab']) if rec else '',
            '□',
            '□',
        ]
        for col_i, val in enumerate(vals, start=1):
            cell = ws.cell(r_excel, col_i, val)
            cell.border = border
            if col_i in (7, 8):
                cell.font = f_box
                cell.alignment = al_center
            elif col_i in (1, 5, 6):
                cell.font = f_cell
                cell.alignment = al_center
                cell.number_format = '@'
            else:
                cell.font = f_cell
                cell.alignment = al_left
                cell.number_format = '@'
        ws.row_dimensions[r_excel].height = 16.5

    # Print setup: exact paper size, fit width = 1 page, repeat rows 1:2, break every 43 student rows
    ws.page_setup.paperSize = _PAPER_SIZES_XLSX.get(paper, 9)
    ws.page_setup.orientation = ws.ORIENTATION_PORTRAIT
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = '1:2'
    ws.page_margins.left = 0.35
    ws.page_margins.right = 0.35
    ws.page_margins.top = 0.35
    ws.page_margins.bottom = 0.35
    ws.page_margins.header = 0.15
    ws.page_margins.footer = 0.15
    for brk_after in range(2 + ROWS_PER_PAGE, 2 + total_rows, ROWS_PER_PAGE):
        ws.row_breaks.append(Break(id=brk_after))


def make_template_xlsx(book_bytes, tab_names, paper='A4'):
    """Build a formatted .xlsx workbook with one Assessment Attendance Template tab per batch."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used = set()
    for tab in tab_names:
        ws = wb.create_sheet(_safe_sheet_name(tab, used))
        rows = extract_tab_rows(book_bytes, tab)
        _write_template_sheet(ws, rows, paper=paper)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
