import html
import io
import os
import time
import streamlit as st
import security
import tick

st.set_page_config(
    page_title='Attendance Studio · Unified Multi-Batch Scanner',
    page_icon='📋',
    layout='wide',
    initial_sidebar_state='expanded',
)

# ── Custom Modern UI Styles ────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

.block-container {
    padding-top: 1.5rem;
    padding-bottom: 3rem;
    max-width: 1220px;
}

section[data-testid="stSidebar"] {
    background: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}

.hero {
    background: linear-gradient(135deg, #0F172A 0%, #1E1B4B 52%, #3730A3 100%);
    border-radius: 18px;
    padding: 1.65rem 2rem;
    margin-bottom: 1.2rem;
    color: #FFFFFF;
    box-shadow: 0 12px 30px -12px rgba(30, 27, 75, 0.35);
    border: 1px solid rgba(255, 255, 255, 0.08);
}
.hero-title {
    font-size: 1.85rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    margin: 0 0 0.3rem 0;
    color: #FFFFFF;
    line-height: 1.15;
}
.hero-sub {
    font-size: 0.95rem;
    color: rgba(226, 232, 240, 0.92);
    margin: 0 0 0.95rem 0;
}
.pill-row { display: flex; flex-wrap: wrap; gap: 0.45rem; }
.pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.75rem;
    font-weight: 600;
    padding: 0.26rem 0.68rem;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.2);
    color: #F8FAFC;
}

.stepper {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0.6rem;
    margin-bottom: 1.25rem;
}
.step {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 0.6rem 0.85rem;
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.82rem;
    font-weight: 600;
    color: #64748B;
}
.step.active { border-color: #4F46E5; background: #EEF2FF; color: #312E81; }
.step.done   { border-color: #10B981; background: #ECFDF5; color: #065F46; }
.step-num {
    width: 22px;
    height: 22px;
    border-radius: 999px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 0.72rem;
    font-weight: 700;
    background: #E2E8F0;
    color: #334155;
    flex-shrink: 0;
}
.step.active .step-num { background: #4F46E5; color: #FFFFFF; }
.step.done .step-num   { background: #10B981; color: #FFFFFF; }

.kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0.85rem;
    margin: 0.7rem 0 1.1rem 0;
}
.kpi {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    padding: 0.95rem 1.15rem;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
}
.kpi-p { border-left: 4px solid #10B981; }
.kpi-a { border-left: 4px solid #EF4444; }
.kpi-c { border-left: 4px solid #F59E0B; }
.kpi-t { border-left: 4px solid #4F46E5; }
.kpi-label {
    font-size: 0.74rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #64748B;
    margin-bottom: 0.22rem;
}
.kpi-val {
    font-size: 1.8rem;
    font-weight: 800;
    color: #0F172A;
    line-height: 1.1;
    font-variant-numeric: tabular-nums;
}

.badge {
    display: inline-block;
    padding: 0.16rem 0.52rem;
    border-radius: 999px;
    font-size: 0.71rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    vertical-align: middle;
    margin-right: 0.35rem;
}
.b-flag { background: #FEF3C7; color: #92400E; border: 1px solid #F59E0B; }
.b-both { background: #FEE2E2; color: #991B1B; border: 1px solid #EF4444; }
.b-p    { background: #D1FAE5; color: #065F46; }
.b-a    { background: #FEE2E2; color: #991B1B; }
.b-tab  { background: #EEF2FF; color: #3730A3; }
.b-file { background: #F1F5F9; color: #475569; font-weight: 500; }

.sec-title { font-size: 1.05rem; font-weight: 700; color: #0F172A; margin: 0.4rem 0 0.2rem 0; }
.sec-note  { font-size: 0.85rem; color: #64748B; margin-bottom: 0.65rem; }

.empty-card {
    background: #FFFFFF;
    border: 1px dashed #CBD5E1;
    border-radius: 14px;
    padding: 1.2rem 1.4rem;
    color: #475569;
    font-size: 0.92rem;
    margin-top: 0.5rem;
}
.sec-item {
    font-size: 0.82rem;
    color: #334155;
    padding: 0.26rem 0;
    border-bottom: 1px solid #F1F5F9;
}
.tab-chips { display: flex; flex-wrap: wrap; gap: 0.45rem; margin: 0.35rem 0 0.85rem 0; }
.tab-chip {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 999px;
    padding: 0.25rem 0.72rem;
    font-size: 0.78rem;
    font-weight: 600;
    color: #334155;
}

[data-testid="stFileUploader"] {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    padding: 0.6rem 0.9rem;
}
div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFFFF;
    border-radius: 14px;
    border-color: #E2E8F0;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
}
.stButton > button, .stDownloadButton > button {
    border-radius: 10px;
    font-weight: 600;
    padding: 0.5rem 1rem;
}

@media (max-width: 720px) {
    .stepper { grid-template-columns: repeat(2, 1fr); }
    .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    .hero { padding: 1.25rem 1.3rem; }
    .hero-title { font-size: 1.45rem; }
}
</style>
""", unsafe_allow_html=True)


def render_stepper(active_step):
    labels = ['Upload Roster', 'Scan All Pages', 'Review Flags', 'Export & Sync']
    parts = []
    for i, text in enumerate(labels, 1):
        cls = 'done' if i < active_step else 'active' if i == active_step else ''
        icon = '✓' if i < active_step else str(i)
        parts.append(f'<div class="step {cls}"><span class="step-num">{icon}</span><span>{text}</span></div>')
    st.markdown('<div class="stepper">' + ''.join(parts) + '</div>', unsafe_allow_html=True)


def render_kpis(present, absent, check, total):
    st.markdown(f"""
    <div class="kpi-grid">
      <div class="kpi kpi-p"><div class="kpi-label">Present</div><div class="kpi-val">{present}</div></div>
      <div class="kpi kpi-a"><div class="kpi-label">Absent</div><div class="kpi-val">{absent}</div></div>
      <div class="kpi kpi-c"><div class="kpi-label">Needs Review</div><div class="kpi-val">{check}</div></div>
      <div class="kpi kpi-t"><div class="kpi-label">Unique Matched</div><div class="kpi-val">{total}</div></div>
    </div>
    """, unsafe_allow_html=True)


# ── Optional Coordinator Password Gate (ATTENDANCE_PASSWORD env var) ──────────
expected_pw = security.configured_password()
if expected_pw:
    if 'auth_ok' not in st.session_state:
        st.session_state.auth_ok = False
        st.session_state.auth_fails = 0
        st.session_state.auth_lock_until = 0.0
    if not st.session_state.auth_ok:
        st.markdown('<div class="hero"><div class="hero-title">Attendance Studio</div><div class="hero-sub">Coordinator sign-in required.</div></div>', unsafe_allow_html=True)
        now = time.time()
        if now < st.session_state.auth_lock_until:
            st.error(f'Locked for {int(st.session_state.auth_lock_until - now)}s due to failed attempts.')
            st.stop()
        with st.form('login_form'):
            pw = st.text_input('Coordinator password', type='password')
            if st.form_submit_button('Sign in', type='primary'):
                if security.verify_password(pw, expected_pw):
                    st.session_state.auth_ok = True
                    st.session_state.auth_fails = 0
                    st.rerun()
                st.session_state.auth_fails += 1
                if st.session_state.auth_fails >= security.MAX_AUTH_ATTEMPTS:
                    st.session_state.auth_lock_until = time.time() + security.AUTH_LOCKOUT_SECONDS
                    st.session_state.auth_fails = 0
                    st.error('Locked for 5 minutes.')
                else:
                    st.error(f'Incorrect password ({security.MAX_AUTH_ATTEMPTS - st.session_state.auth_fails} left).')
        st.stop()


# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown('### 📋 Attendance Studio')
    st.caption('Unified cross-batch engine · 1,000+ students')
    st.divider()
    blank_as_check = st.toggle(
        'Flag blank rows (□ / □) as CHECK',
        value=False,
        help='Turn on for partially filled sheets so unmarked rows stay in review instead of defaulting to A.',
    )
    st.divider()
    st.markdown('**Security & Privacy**')
    auth_status = 'Password gate active' if expected_pw else 'Localhost-only mode'
    st.markdown(f"""
    <div class="sec-item">✅ 100% local processing</div>
    <div class="sec-item">✅ Magic-byte &amp; zip-bomb checks</div>
    <div class="sec-item">✅ CSV formula-injection safe</div>
    <div class="sec-item">✅ Owner-only audit logs (<code>0600</code>)</div>
    <div class="sec-item">✅ XSRF &amp; CORS protection</div>
    <div class="sec-item">🔒 {html.escape(auth_status)}</div>
    """, unsafe_allow_html=True)
    st.divider()
    st.caption('**Formats**: `.xlsx` roster · `.pdf` (digital & scanned, up to 120 pages), `.jpg`, `.png`, `.heic`, `.webp`, `.bmp`, `.tiff`.')
    if expected_pw and st.button('Sign out', use_container_width=True):
        st.session_state.auth_ok = False
        st.rerun()


# ── Hero Header ────────────────────────────────────────────────────────────────
st.markdown("""
<div class="hero">
  <div class="hero-title">Attendance Studio</div>
  <div class="hero-sub">Drop any mixed-batch PDF or phone photos — matches every student across all roster tabs by Roll No., ID, or Name, scales smoothly to 1,000+ students, and writes P/A to each tab's single Signature column.</div>
  <div class="pill-row">
    <span class="pill">🚀 Unified Cross-Batch Match</span>
    <span class="pill">⚡ Fast Digital PDF Engine</span>
    <span class="pill">🆔 Roll / ID &amp; Fuzzy Name</span>
    <span class="pill">📐 Any Paper Size</span>
    <span class="pill">🔒 100% Local &amp; Audited</span>
  </div>
</div>
""", unsafe_allow_html=True)


# ── Step 1: Upload Roster Workbook (indexes ALL valid tabs at once) ───────────
book = st.file_uploader('1. Roster workbook (.xlsx) — indexes all batch tabs automatically', type='xlsx')
if not book:
    render_stepper(1)
    st.markdown("""
    <div class="empty-card">
      <strong>Works with any workbook &amp; any batch layout:</strong><br/>
      1. Upload your <code>.xlsx</code> workbook above (e.g. <code>TOP Batch</code>, <code>Aspire</code>, <code>Core Aspire</code>, or any custom tab names — <code>Venue</code> tabs are skipped).<br/>
      2. Upload <strong>one combined PDF</strong> or <strong>all photos at once</strong> — mixed batches and out-of-order pages are matched automatically by Roll No. / ID / Name.<br/>
      3. Resolve any flagged rows at the top, inspect the red-circle sheet preview, search/filter any student, and export one filled workbook (or sync to Google Sheets).
    </div>
    """, unsafe_allow_html=True)
    st.stop()

try:
    book_bytes = book.getvalue()
    safe_book_name = security.validate_xlsx_bytes(book_bytes, book.name)
    available_tabs = tick.valid_tabs(io.BytesIO(book_bytes))
except ValueError as e:
    render_stepper(1)
    st.error(f'Roster rejected: {e}')
    st.stop()

if not available_tabs:
    render_stepper(1)
    st.error('No valid roster tabs found (each tab needs Roll/ID and Signature/Attendance columns; Venue tabs are skipped).')
    st.stop()

master = tick.build_master_roster(book_bytes, tabs=available_tabs)
chips_html = ''.join(
    f'<span class="tab-chip">{html.escape(t)} · {len(master["by_tab"][t])}</span>'
    for t in master['tabs']
)
st.markdown(
    f'<div class="tab-chips"><span class="tab-chip"><strong>{len(master["records"])} students indexed</strong></span>{chips_html}</div>',
    unsafe_allow_html=True,
)

# Optional printable tick-sheet generator (A3/A4/A5/Letter/Legal)
with st.expander('Optional: Print blank tick-box sheets (ArUco-marked, any paper size)', expanded=False):
    c1, c2, c3 = st.columns([1.8, 1, 1.3])
    with c1:
        p_tab = st.selectbox('Batch tab to print', master['tabs'], key='print_tab')
    with c2:
        paper = st.selectbox('Paper size', list(tick.PAPERS), index=0, key='print_paper')
    with c3:
        st.write('')
        p_students = {sl: tup for sl, tup in master['by_tab'][p_tab].items()}
        st.download_button(
            f'⬇ Download {paper} PDF',
            tick.make_pdf(p_students, p_tab, paper=paper)[0],
            f'tick_sheets_{p_tab.strip().replace(" ", "_")}_{paper}.pdf',
            use_container_width=True,
        )

# ── Step 2: Single Unified Upload for ALL Batches ─────────────────────────────
scans = st.file_uploader(
    '2. Upload attendance PDFs or photos — all batches & pages mixed together allowed (PDF, JPG, PNG, HEIC, WebP, BMP, TIFF)',
    type=tick.ACCEPTED_EXTS,
    accept_multiple_files=True,
    key='unified_scans',
)
if not scans:
    render_stepper(2)
    st.stop()

stepper_slot = st.empty()

# ── Process all uploaded files (Digital PDF fast path + Scanned image path) ───
t_start = time.time()
raw_items = []
page_previews = []
read_errors = []
warnings = []
dedup_skipped = 0
by_uid = {}  # uid -> first item (for duplicate / conflict detection)

for f in scans:
    data = f.getvalue()
    safe_name = security.sanitize_filename(f.name)
    try:
        security.validate_scan_bytes(data, safe_name)
    except ValueError as e:
        read_errors.append(str(e))
        continue

    # Fast Path A: Digital PDF with embedded vector text (1,000+ students in < 1s)
    if data[:5] == b'%PDF-':
        try:
            dig = tick.read_digital_pdf(data, safe_name, master, blank_as_check=blank_as_check)
        except ValueError as e:
            read_errors.append(f'{safe_name}: {e}')
            continue
        if dig is not None:
            dig_items, dig_previews = dig
            page_previews.extend(dig_previews)
            for idx_it, it in enumerate(dig_items):
                it['key'] = f'row_{f.file_id}_{idx_it}_{it["rec"]["uid"]}'
                raw_items.append(it)
            continue

    # Path B: Photos, HEIC, WebP, TIFF, or scanned (image-only) PDFs
    try:
        pages = tick.load_images(data, safe_name)
    except ValueError as e:
        read_errors.append(f'{safe_name}: {e}')
        continue

    for p_idx, (p_label, arr) in enumerate(pages):
        try:
            page, im, rs = tick.read_image(arr)
        except ValueError as e:
            read_errors.append(f'{p_label}: {e}')
            continue

        if blank_as_check:
            for r in rs:
                if r['why'] == 'blank':
                    r['mark'] = None

        matched_recs = None
        match_note = ''
        if page is not None:
            # ArUco sheet — ask only if multiple tabs could match, default to first tab with >= page*PER
            for t in master['tabs']:
                items_t = sorted(master['by_tab'][t].items())
                sl_slice = items_t[page * tick.PER:(page + 1) * tick.PER]
                if sl_slice:
                    matched_recs = [
                        {'uid': f'{t}::{r}', 'tab': t, 'row': r, 'col': c, 'sl': sl, 'roll': roll,
                         'roll_key': tick._norm_roll(roll), 'name': nm, 'name_key': tick._norm_name(nm)}
                        for sl, (r, c, roll, nm) in sl_slice
                    ]
                    match_note = f'{t} (ArUco p{page + 1})'
                    break
        else:
            matched_recs, match_note = tick.match_page_to_master(rs, master)

        if matched_recs is None:
            # Fallback selector letting user pick batch & starting student manually
            st.warning(f'Could not auto-match **{p_label}** by roll number — choose its batch and first student below.')
            c_t, c_s = st.columns([1, 2])
            with c_t:
                pick_tab = st.selectbox(f'Batch for {p_label}', master['tabs'], key=f'ftab_{f.file_id}_{p_idx}')
            tab_items = sorted(master['by_tab'][pick_tab].items())
            with c_s:
                pick_idx = st.selectbox(
                    f'First student on {p_label} ({len(rs)} row(s))',
                    list(range(len(tab_items))),
                    format_func=lambda i, ti=tab_items: f'{ti[i][0]} · {ti[i][1][2]} · {ti[i][1][3]}',
                    key=f'fsl_{f.file_id}_{p_idx}',
                )
            matched_recs = [
                {'uid': f'{pick_tab}::{r}', 'tab': pick_tab, 'row': r, 'col': c, 'sl': sl, 'roll': roll,
                 'roll_key': tick._norm_roll(roll), 'name': nm, 'name_key': tick._norm_name(nm)}
                for sl, (r, c, roll, nm) in tab_items[pick_idx:pick_idx + len(rs)]
            ]
            match_note = f'{pick_tab} (manual)'

        rs_use = rs[:len(matched_recs)]
        if len(rs) != len(matched_recs):
            warnings.append(f'{p_label}: detected {len(rs)} rows, matched {len(matched_recs)} roster entries ({match_note}).')
        page_previews.append((f'{p_label} · {match_note}', tick.label(im, rs_use, [rec['roll'] for rec in matched_recs])))
        for idx_r, (rec, r) in enumerate(zip(matched_recs, rs_use)):
            raw_items.append({
                'file': p_label,
                'rec': rec,
                'match_method': match_note,
                'mark': r['mark'],
                'why': r['why'],
                'p': r['p'],
                'a': r['a'],
                'size': r['size'],
                'crop': r['crop'],
                'key': f'img_{f.file_id}_{p_idx}_{idx_r}_{rec["uid"]}',
            })

# Deduplicate repeated students across uploaded pages/PDFs (flag conflicts!)
dedup_items = []
for it in raw_items:
    uid = it['rec']['uid']
    if uid in by_uid:
        prev = by_uid[uid]
        if prev['mark'] == it['mark']:
            dedup_skipped += 1
            continue
        # Conflicting duplicate mark (e.g., P on one page and A on another) -> force human review!
        prev['mark'] = None
        prev['why'] = f'conflict ({prev["why"]} vs {it["why"]} in {it["file"]})'
        continue
    by_uid[uid] = it
    dedup_items.append(it)

elapsed = time.time() - t_start

for err in read_errors:
    st.error(f'Not read: {err}')
for msg in warnings:
    st.warning(msg)
if dedup_skipped:
    st.info(f'Skipped {dedup_skipped} identical duplicate row(s) already matched on an earlier page.')

if not dedup_items:
    render_stepper(2)
    st.stop()

# Split into flagged (at very top!) vs clean
def _flag_rank(it):
    w = it['why']
    if 'conflict' in w: return 0
    if w == 'both ticked': return 1
    if w == 'unsure': return 2
    return 3

flagged_rows = sorted([it for it in dedup_items if it['mark'] is None], key=lambda it: (_flag_rank(it), it['rec']['tab'], it['rec']['sl']))
clean_rows = sorted([it for it in dedup_items if it['mark'] is not None], key=lambda it: ({'A': 0, 'P': 1}[it['mark']], it['rec']['tab'], it['rec']['sl']))

overrides = []
final_items = []

# ── Step 3A: Flagged rows ALWAYS pinned to the very top ───────────────────────
if flagged_rows:
    n_both = sum(1 for it in flagged_rows if it['why'] == 'both ticked')
    n_conf = sum(1 for it in flagged_rows if 'conflict' in it['why'])
    n_other = len(flagged_rows) - n_both - n_conf
    st.error(
        f'⚠️ Needs human review first — {len(flagged_rows)} row(s) '
        f'({n_conf} conflict · {n_both} both ticked · {n_other} unsure/blank). '
        f'Export stays locked until every flagged row is set to P or A.'
    )
    for it in flagged_rows:
        rec = it['rec']
        is_strong = it['why'] == 'both ticked' or 'conflict' in it['why']
        b_cls = 'b-both' if is_strong else 'b-flag'
        b_txt = it['why'].upper()
        with st.container(border=True):
            st.markdown(
                f'<span class="badge {b_cls}">⚠ {html.escape(b_txt)}</span>'
                f'<span class="badge b-tab">{html.escape(rec["tab"])}</span>'
                f'<strong>{rec["sl"]} · {html.escape(rec["roll"])} · {html.escape(rec["name"])}</strong> '
                f'<span class="badge b-file">{html.escape(it["file"])}</span>',
                unsafe_allow_html=True,
            )
            st.image(it['crop'], use_container_width=True)
            picked = st.selectbox(
                f'Decision for {rec["roll"]} · {rec["name"]}',
                ['P', 'A', None],
                index=2,
                format_func=lambda v: v or 'CHECK',
                key=it['key'],
            )
        final_items.append({**it, 'final': picked})
        if picked != it['mark']:
            overrides.append({'tab': rec['tab'], 'sl': rec['sl'], 'roll': rec['roll'], 'name': rec['name'], 'auto': f'CHECK ({it["why"]})', 'final': picked or 'CHECK'})
    st.divider()

# Collect clean rows immediately (keep UI fast even at 1,000+ students!)
for it in clean_rows:
    key = it['key']
    picked = st.session_state.get(key, it['mark'])
    final_items.append({**it, 'final': picked})
    if picked != it['mark']:
        rec = it['rec']
        overrides.append({'tab': rec['tab'], 'sl': rec['sl'], 'roll': rec['roll'], 'name': rec['name'], 'auto': it['mark'], 'final': picked or 'CHECK'})

# ── Live KPIs + Per-tab Breakdown ──────────────────────────────────────────────
tot_p = sum(1 for x in final_items if x['final'] == 'P')
tot_a = sum(1 for x in final_items if x['final'] == 'A')
pending_total = len(read_errors) + sum(1 for x in final_items if x['final'] is None)

with stepper_slot:
    render_stepper(3 if pending_total > 0 else 4)

st.caption(f'Processed **{len(dedup_items)} unique student(s)** across **{len(page_previews)} page(s)** in **{elapsed:.2f}s**.')
render_kpis(tot_p, tot_a, pending_total, len(final_items))

# Per-tab summary chips
tab_summaries = {}
for t in master['tabs']:
    sub = [x for x in final_items if x['rec']['tab'] == t]
    if sub:
        tab_summaries[t] = {
            'P': sum(1 for x in sub if x['final'] == 'P'),
            'A': sum(1 for x in sub if x['final'] == 'A'),
            'CHECK': sum(1 for x in sub if x['final'] is None),
        }
st.markdown(
    '<div class="tab-chips">' + ''.join(
        f'<span class="tab-chip">{html.escape(t)}: <b>{s["P"]} P</b> · <b>{s["A"]} A</b>'
        + (f' · <b>{s["CHECK"]} CHECK</b>' if s['CHECK'] else '') + '</span>'
        for t, s in tab_summaries.items()
    ) + '</div>',
    unsafe_allow_html=True,
)

# ── Full Labeled Sheet Preview (red circles & orange double rings) ─────────────
if page_previews:
    st.markdown(f'<div class="sec-title">🎯 Detected sheet preview ({len(page_previews)} page(s))</div>', unsafe_allow_html=True)
    st.markdown('<div class="sec-note">Red circles show detected P / A boxes · Orange double circles highlight flagged rows.</div>', unsafe_allow_html=True)
    show_all_pages = st.toggle(
        'Show all labeled pages together',
        value=len(page_previews) <= 10,
        key='show_all_previews',
    ) if len(page_previews) > 1 else True
    if show_all_pages:
        for fname, lbl_im in page_previews:
            with st.container(border=True):
                st.caption(fname)
                st.image(lbl_im, use_container_width=True)
    else:
        p_idx_sel = st.selectbox(
            'Select page preview',
            list(range(len(page_previews))),
            format_func=lambda i: page_previews[i][0],
            key='preview_page_sel',
        )
        with st.container(border=True):
            st.image(page_previews[p_idx_sel][1], use_container_width=True)

# ── Fast Search, Filter, Summary Table & Paginated Row Inspector (1,000+ ready) ─
if clean_rows:
    st.divider()
    st.markdown(f'<div class="sec-title">✅ Read cleanly — {len(clean_rows)} row(s)</div>', unsafe_allow_html=True)
    f1, f2, f3 = st.columns([2, 1, 1])
    with f1:
        query = st.text_input('Search by Name, Roll No. / ID, or Sl No', placeholder='e.g., 2024198375 or AYUSH', key='row_search').strip().lower()
    with f2:
        tab_filter = st.selectbox('Batch tab', ['All'] + list(tab_summaries.keys()), key='tab_filter')
    with f3:
        status_filter = st.selectbox('Status', ['All', 'Absent (A)', 'Present (P)', 'Blank', 'Overridden'], key='status_filter')

    clean_final = [x for x in final_items if x['mark'] is not None]
    filtered = []
    for x in clean_final:
        rec = x['rec']
        if tab_filter != 'All' and rec['tab'] != tab_filter: continue
        if status_filter == 'Absent (A)' and x['final'] != 'A': continue
        if status_filter == 'Present (P)' and x['final'] != 'P': continue
        if status_filter == 'Blank' and x['why'] != 'blank': continue
        if status_filter == 'Overridden' and x['final'] == x['mark']: continue
        if query:
            hay = f'{rec["sl"]} {rec["roll"]} {rec["name"]} {rec["tab"]}'.lower()
            if query not in hay: continue
        filtered.append(x)

    st.caption(f'Showing **{len(filtered)}** of {len(clean_final)} clean row(s).')
    table_rows = [
        {
            'Batch': x['rec']['tab'],
            'Sl No': x['rec']['sl'],
            'Roll No.': x['rec']['roll'],
            'Student Name': x['rec']['name'],
            'Mark': x['final'] or 'CHECK',
            'Reason': x['why'],
            'Source': x['file'],
        }
        for x in filtered
    ]
    st.dataframe(table_rows, use_container_width=True, hide_index=True, height=min(420, 42 + 35 * max(1, len(table_rows))))

    # Always-visible paper row-crop viewer with instant Absent / Present / All tabs
    def _render_row_cards(rows_list, section_key):
        if not rows_list:
            st.info('No matching rows in this view.')
            return
        per_pg = 30
        total_pgs = max(1, (len(rows_list) + per_pg - 1) // per_pg)
        card_pg = st.number_input(
            f'Page (showing {per_pg} rows/page of {len(rows_list)})',
            min_value=1, max_value=total_pgs, value=1, step=1, key=f'card_pg_{section_key}',
        ) if total_pgs > 1 else 1
        for it in rows_list[(card_pg - 1) * per_pg:card_pg * per_pg]:
            rec = it['rec']
            b_cls = 'b-a' if it['final'] == 'A' else 'b-p' if it['final'] == 'P' else 'b-flag'
            with st.container(border=True):
                st.markdown(
                    f'<span class="badge {b_cls}">{it["final"] or "CHECK"}</span>'
                    f'<span class="badge b-tab">{html.escape(rec["tab"])}</span>'
                    f'<strong>{rec["sl"]} · {html.escape(rec["roll"])} · {html.escape(rec["name"])}</strong> '
                    f'<span class="badge b-file">{html.escape(it["why"])} · {html.escape(it["file"])}</span>',
                    unsafe_allow_html=True,
                )
                st.image(it['crop'], use_container_width=True)
                st.selectbox(
                    f'Override for {rec["roll"]} · {rec["name"]}',
                    ['P', 'A', None],
                    index={'P': 0, 'A': 1, None: 2}[it['final']],
                    format_func=lambda v: v or 'CHECK',
                    key=it['key'],
                )

    with st.expander(f'Paper row view — inspect & override ({len(filtered)} matching row(s))', expanded=True):
        abs_only = [x for x in filtered if x['final'] == 'A']
        pres_only = [x for x in filtered if x['final'] == 'P']
        view_opts = [f'Absent ({len(abs_only)})', f'Present ({len(pres_only)})', f'All ({len(filtered)})']
        chosen_view = st.radio('Show paper rows', view_opts, index=2, horizontal=True, key='paper_view_radio')
        if chosen_view.startswith('Absent'):
            _render_row_cards(abs_only, 'abs')
        elif chosen_view.startswith('Present'):
            _render_row_cards(pres_only, 'pres')
        else:
            _render_row_cards(filtered, 'all')

# ── Step 4: Export & Google Sheets Sync ────────────────────────────────────────
st.divider()
st.markdown('<div class="sec-title">💾 Reconciliation Export &amp; Audit Log</div>', unsafe_allow_html=True)

with st.container(border=True):
    reviewer = st.text_input('Reviewer name (required for export & audit log)', max_chars=security.MAX_REVIEWER_LEN, placeholder='e.g., Prof. Sharma')
    clean_reviewer = security.sanitize_text(reviewer)
    sig_state = str(sorted((x['rec']['uid'], x['final']) for x in final_items))
    ok = st.checkbox('I compared the roll numbers and results with the paper sheet(s)', key=f'ok_{sig_state}')

    locked = bool(pending_total or not ok or not clean_reviewer)
    if locked:
        reasons = []
        if pending_total: reasons.append(f'resolve {pending_total} flagged item(s)')
        if not clean_reviewer: reasons.append('enter reviewer name')
        if not ok: reasons.append('confirm paper check')
        st.warning('🔒 Export locked — ' + ' · '.join(reasons) + '.')
        st.stop()

    filled_bytes = tick.export_master(io.BytesIO(book_bytes), final_items)
    col_xl, col_note = st.columns([1, 1.3])
    with col_xl:
        if st.download_button(
            '⬇ Download filled workbook (.xlsx)',
            filled_bytes,
            'attendance_filled.xlsx',
            type='primary',
            use_container_width=True,
        ):
            jp, _ = tick.save_audit_log(clean_reviewer, safe_book_name, tab_summaries, overrides, target='xlsx')
            st.success(f'Saved owner-only audit log: {os.path.basename(jp)}')
    with col_note:
        st.caption(f'Writes **{tot_p} P** and **{tot_a} A** back into each student\'s own tab & single Signature column ({len(overrides)} override(s) logged).')

# Build tab_results dict for optional Google Sheets sync
tab_results = {}
for t in tab_summaries:
    st_map = {x['rec']['sl']: (x['rec']['row'], x['rec']['col'], x['rec']['roll'], x['rec']['name']) for x in final_items if x['rec']['tab'] == t}
    fin_map = {x['rec']['sl']: x['final'] for x in final_items if x['rec']['tab'] == t and x['final'] in ('P', 'A')}
    tab_results[t] = (st_map, fin_map)

with st.expander('Optional: Update Google Sheet directly'):
    st.caption('Use a **native Google Sheet** (if it has a green `.XLSX` badge, click File → Save as Google Sheets first). Test on a copy before updating the live sheet.')
    sheet_url = st.text_input('Google Sheet URL or ID', placeholder='https://docs.google.com/spreadsheets/d/...')
    default_key = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'service_account.json')
    has_local_key = os.path.exists(default_key)
    key_upload = None
    if has_local_key:
        st.caption('Using local `service_account.json` (permissions validated).')
    else:
        key_upload = st.file_uploader('service_account.json (validated in memory only, never saved)', type='json', key='sa_key')
    if st.button('Update Google Sheet', disabled=not (sheet_url.strip() and (has_local_key or key_upload))):
        try:
            sheet_id = security.validate_sheet_id(sheet_url)
            if has_local_key:
                with open(default_key, 'rb') as kf:
                    creds = security.validate_service_account(kf.read())
            else:
                creds = security.validate_service_account(key_upload.getvalue())
            report = tick.sync_google_sheet(sheet_id, creds, tab_results)
            jp, _ = tick.save_audit_log(clean_reviewer, safe_book_name, tab_summaries, overrides, target='google_sheet')
            for t, rep in report.items():
                if 'error' in rep:
                    st.error(f'{t}: {rep["error"]}')
                else:
                    st.success(f'{t} → "{rep["sheet_tab"]}": updated {rep["updated"]} row(s), missing {rep["missing"]}')
            st.caption(f'Saved owner-only audit log: {os.path.basename(jp)}')
        except ValueError as e:
            st.error(f'Validation error: {e}')
        except Exception as e:
            st.error(f'Google Sheets update failed: {type(e).__name__}: {e}')
