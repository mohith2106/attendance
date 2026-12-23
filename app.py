import html
import io
import os
import time
import streamlit as st
import security
import tick

st.set_page_config(
    page_title='Attendance Studio · Tick-Box Reconciliation',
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
    max-width: 1180px;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background: #FFFFFF;
    border-right: 1px solid #E2E8F0;
}

/* Hero Banner */
.hero {
    background: linear-gradient(135deg, #0F172A 0%, #1E1B4B 52%, #3730A3 100%);
    border-radius: 18px;
    padding: 1.75rem 2rem;
    margin-bottom: 1.25rem;
    color: #FFFFFF;
    box-shadow: 0 12px 30px -12px rgba(30, 27, 75, 0.35);
    border: 1px solid rgba(255, 255, 255, 0.08);
}
.hero-title {
    font-size: 1.85rem;
    font-weight: 800;
    letter-spacing: -0.03em;
    margin: 0 0 0.35rem 0;
    color: #FFFFFF;
    line-height: 1.15;
}
.hero-sub {
    font-size: 0.96rem;
    color: rgba(226, 232, 240, 0.9);
    margin: 0 0 1rem 0;
    font-weight: 400;
}
.pill-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
}
.pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.76rem;
    font-weight: 600;
    padding: 0.28rem 0.7rem;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.13);
    border: 1px solid rgba(255, 255, 255, 0.18);
    color: #F8FAFC;
}

/* Stepper */
.stepper {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0.65rem;
    margin-bottom: 1.35rem;
}
.step {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 0.65rem 0.85rem;
    display: flex;
    align-items: center;
    gap: 0.55rem;
    font-size: 0.82rem;
    font-weight: 600;
    color: #64748B;
}
.step.active {
    border-color: #4F46E5;
    background: #EEF2FF;
    color: #312E81;
}
.step.done {
    border-color: #10B981;
    background: #ECFDF5;
    color: #065F46;
}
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
.step.done .step-num { background: #10B981; color: #FFFFFF; }

/* KPI Cards */
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 0.85rem;
    margin: 0.75rem 0 1.25rem 0;
}
.kpi {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    padding: 1rem 1.15rem;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
}
.kpi-p { border-left: 4px solid #10B981; }
.kpi-a { border-left: 4px solid #EF4444; }
.kpi-c { border-left: 4px solid #F59E0B; }
.kpi-t { border-left: 4px solid #4F46E5; }
.kpi-label {
    font-size: 0.76rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #64748B;
    margin-bottom: 0.25rem;
}
.kpi-val {
    font-size: 1.85rem;
    font-weight: 800;
    color: #0F172A;
    line-height: 1.1;
    font-variant-numeric: tabular-nums;
}

/* Badges */
.badge {
    display: inline-block;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.02em;
    vertical-align: middle;
    margin-right: 0.35rem;
}
.b-flag { background: #FEF3C7; color: #92400E; border: 1px solid #F59E0B; }
.b-both { background: #FEE2E2; color: #991B1B; border: 1px solid #EF4444; }
.b-p    { background: #D1FAE5; color: #065F46; }
.b-a    { background: #FEE2E2; color: #991B1B; }
.b-file { background: #F1F5F9; color: #475569; font-weight: 500; }

/* Section headers */
.sec-title {
    font-size: 1.05rem;
    font-weight: 700;
    color: #0F172A;
    margin: 0.5rem 0 0.25rem 0;
}
.sec-note {
    font-size: 0.85rem;
    color: #64748B;
    margin-bottom: 0.75rem;
}

/* Empty state card */
.empty-card {
    background: #FFFFFF;
    border: 1px dashed #CBD5E1;
    border-radius: 14px;
    padding: 1.25rem 1.4rem;
    color: #475569;
    font-size: 0.92rem;
    margin-top: 0.5rem;
}

/* Sidebar security list */
.sec-item {
    font-size: 0.82rem;
    color: #334155;
    padding: 0.28rem 0;
    border-bottom: 1px solid #F1F5F9;
}

/* File Uploader polish */
[data-testid="stFileUploader"] {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    padding: 0.65rem 0.9rem;
}

/* Bordered container polish */
div[data-testid="stVerticalBlockBorderWrapper"] {
    background: #FFFFFF;
    border-radius: 14px;
    border-color: #E2E8F0;
    box-shadow: 0 2px 6px rgba(15, 23, 42, 0.03);
}

/* Buttons */
.stButton > button, .stDownloadButton > button {
    border-radius: 10px;
    font-weight: 600;
    padding: 0.5rem 1rem;
}

/* Responsive tweaks for half-screen / narrow Safari windows */
@media (max-width: 720px) {
    .stepper { grid-template-columns: repeat(2, 1fr); }
    .kpi-grid { grid-template-columns: repeat(2, 1fr); }
    .hero { padding: 1.25rem 1.35rem; }
    .hero-title { font-size: 1.45rem; }
}
</style>
""", unsafe_allow_html=True)


def render_stepper(active_step):
    """active_step in 1..4; 5 means all complete."""
    labels = ['Upload Roster', 'Scan Pages', 'Review Flags', 'Export & Sync']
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
      <div class="kpi kpi-t"><div class="kpi-label">Total Read</div><div class="kpi-val">{total}</div></div>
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
        st.markdown("""
        <div class="hero">
          <div class="hero-title">Attendance Studio</div>
          <div class="hero-sub">Coordinator sign-in required to access attendance records.</div>
        </div>
        """, unsafe_allow_html=True)
        now = time.time()
        if now < st.session_state.auth_lock_until:
            wait = int(st.session_state.auth_lock_until - now)
            st.error(f'Too many failed attempts. Please wait {wait} seconds before trying again.')
            st.stop()
        with st.form('login_form'):
            pw = st.text_input('Coordinator password', type='password')
            submitted = st.form_submit_button('Sign in', type='primary')
        if submitted:
            if security.verify_password(pw, expected_pw):
                st.session_state.auth_ok = True
                st.session_state.auth_fails = 0
                st.rerun()
            else:
                st.session_state.auth_fails += 1
                if st.session_state.auth_fails >= security.MAX_AUTH_ATTEMPTS:
                    st.session_state.auth_lock_until = time.time() + security.AUTH_LOCKOUT_SECONDS
                    st.session_state.auth_fails = 0
                    st.error('Locked for 5 minutes due to repeated failed attempts.')
                else:
                    left = security.MAX_AUTH_ATTEMPTS - st.session_state.auth_fails
                    st.error(f'Incorrect password ({left} attempt(s) remaining).')
        st.stop()


# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown('### 📋 Attendance Studio')
    st.caption('Tick-box scan & reconciliation workspace')
    st.divider()

    st.markdown('**Security & Privacy**')
    auth_status = 'Password gate active' if expected_pw else 'Local-only mode (optional PIN off)'
    st.markdown(f"""
    <div class="sec-item">✅ 100% local image processing</div>
    <div class="sec-item">✅ Magic-byte & zip-bomb checks</div>
    <div class="sec-item">✅ CSV formula-injection safe</div>
    <div class="sec-item">✅ Owner-only audit logs (<code>0600</code>)</div>
    <div class="sec-item">✅ XSRF protection enabled</div>
    <div class="sec-item">🔒 {html.escape(auth_status)}</div>
    """, unsafe_allow_html=True)

    st.divider()
    st.markdown('**Accepted Inputs**')
    st.caption('• **Roster**: `.xlsx` (max 50 MB)\n• **Scans**: `.jpg`, `.png`, `.pdf` (single or multi-page), `.heic`, `.heif`, `.webp`, `.bmp`, `.tiff` (max 20 MB each)')
    st.caption('**Paper Sizes**: A3, A4, A5, Letter, Legal, or any cropped hard copy.')

    if expected_pw and st.button('Sign out', use_container_width=True):
        st.session_state.auth_ok = False
        st.rerun()


# ── Hero Header ────────────────────────────────────────────────────────────────
st.markdown("""
<div class="hero">
  <div class="hero-title">Attendance Studio</div>
  <div class="hero-sub">Automated tick-box attendance reconciliation — reads marked hard copies, flags double-ticks first, and writes P/A back to your single Signature column.</div>
  <div class="pill-row">
    <span class="pill">🔒 100% Local &amp; Private</span>
    <span class="pill">📄 PDF · HEIC · JPG · PNG</span>
    <span class="pill">📐 Any Paper Size</span>
    <span class="pill">⚠️ Double-Tick Review Lock</span>
    <span class="pill">🛡️ Audited Export</span>
  </div>
</div>
""", unsafe_allow_html=True)

# ── Step 1: Upload Roster ──────────────────────────────────────────────────────
book = st.file_uploader('Roster workbook (.xlsx)', type='xlsx')
if not book:
    render_stepper(1)
    st.markdown("""
    <div class="empty-card">
      <strong>Get started in 3 quick steps:</strong><br/>
      1. Upload your empty roster workbook (<code>.xlsx</code>) above.<br/>
      2. Drop photos or multi-page PDFs of the ticked sheets inside each batch tab.<br/>
      3. Review any flagged rows at the top, check the red-circle sheet preview, and download your filled workbook or sync to Google Sheets.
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
    st.error('No valid roster tabs found (each batch tab needs Roll and Signature columns; Venue tabs are skipped automatically).')
    st.stop()

selected_tabs = st.multiselect(
    'Batch tabs to process (Venue tabs skipped automatically)',
    available_tabs,
    default=available_tabs[:1],
)
if not selected_tabs:
    render_stepper(1)
    st.stop()

# ── Step 2 & 3: Per-Batch Scan & Review ────────────────────────────────────────
stepper_slot = st.empty()
tab_results = {}
tab_summaries = {}
overrides = []
pending_total = 0
any_scans = False

ui_tabs = st.tabs([f'📑 {t}' for t in selected_tabs])
for ui_tab, tab in zip(ui_tabs, selected_tabs):
    with ui_tab:
        students = tick.roster(io.BytesIO(book_bytes), tab)
        order_sl = sorted(students)
        n_pages = (len(order_sl) + tick.PER - 1) // tick.PER

        with st.container(border=True):
            col_info, col_sz, col_pdf = st.columns([2.2, 0.9, 1.3])
            with col_info:
                st.markdown(f'<div class="sec-title">{html.escape(tab)}</div>', unsafe_allow_html=True)
                st.caption(f'{len(order_sl)} students · {n_pages} printable page(s) of {tick.PER} with large tick boxes, bold grid, and ArUco markers')
            with col_sz:
                paper = st.selectbox('Paper size', list(tick.PAPERS), index=0, key=f'paper_{tab}')
            with col_pdf:
                st.write('')
                st.download_button(
                    f'⬇ Printable PDF ({paper})',
                    tick.make_pdf(students, tab, paper=paper)[0],
                    f'tick_sheets_{tab.strip().replace(" ", "_")}_{paper}.pdf',
                    key=f'pdf_{tab}',
                    use_container_width=True,
                )

        scans = st.file_uploader(
            f'Photos or PDFs of ticked pages for {tab} (JPG, PNG, PDF, HEIC, WebP, BMP, TIFF)',
            type=tick.ACCEPTED_EXTS,
            accept_multiple_files=True,
            key=f'scans_{tab}',
        )
        if not scans:
            tab_summaries[tab] = {'P': 0, 'A': 0, 'CHECK': 0}
            continue

        any_scans = True
        all_rows = []
        page_previews = []
        used_sls = set()
        next_idx, pending, warnings = 0, 0, []

        expanded = []
        for f in scans:
            try:
                for p_idx, (p_label, arr) in enumerate(tick.load_images(f.getvalue(), f.name)):
                    expanded.append((f'{f.file_id}_p{p_idx}', p_label, arr))
            except ValueError as e:
                st.error(f'{security.sanitize_filename(f.name)} — Not read: {e}')
                pending += 1

        for uid, label, arr in expanded:
            try:
                page, im, rs = tick.read_image(arr)
            except ValueError as e:
                st.error(f'{label} — Not read: {e}. Retake the photo or rescan.')
                pending += 1
                continue

            if page is None:
                auto_sl, hits = tick.match_start_sl(rs, students)
                if auto_sl is not None and auto_sl in order_sl:
                    default_sl = auto_sl
                else:
                    while next_idx < len(order_sl) and order_sl[next_idx] in used_sls:
                        next_idx += 1
                    default_sl = order_sl[min(next_idx, len(order_sl) - 1)]
                hint = f' · auto-matched {hits} roll(s)' if auto_sl is not None else ''
                start_sl = st.selectbox(
                    f'First student Sl No on {label} ({len(rs)} row(s){hint})',
                    order_sl,
                    index=order_sl.index(default_sl),
                    format_func=lambda s, st_map=students: f'{s} · {st_map[s][2]} · {st_map[s][3]}',
                    key=f'start_{tab}_{uid}',
                )
                s_idx = order_sl.index(start_sl)
                sls = order_sl[s_idx:s_idx + len(rs)]
                next_idx = s_idx + len(sls)
            else:
                sls = order_sl[page * tick.PER:(page + 1) * tick.PER]
                rs = rs[:len(sls)]

            if not sls or any(s in used_sls for s in sls):
                st.error(f'{label} — Not read: wrong tab, or some students on this page were already uploaded.')
                pending += 1
                continue

            if len(rs) != len(sls):
                warnings.append(f'{label}: detected {len(rs)} rows for {len(sls)} remaining students — please verify every row.')
            rs = rs[:len(sls)]
            used_sls.update(sls)
            page_previews.append((label, tick.label(im, rs, [students[s][2] for s in sls])))
            for sl, r in zip(sls, rs):
                all_rows.append({'file': label, 'sl': sl, 'r': r, 'key': f'{tab}_{uid}_{sl}'})

        for msg in warnings:
            st.warning(msg)

        # Split into flagged (both ticked first, then unsure) and clean (Absent first, then Present)
        flagged_rows = sorted(
            [item for item in all_rows if item['r']['mark'] is None],
            key=lambda item: (0 if item['r']['why'] == 'both ticked' else 1, item['sl']),
        )
        clean_rows = sorted(
            [item for item in all_rows if item['r']['mark'] is not None],
            key=lambda item: ({'A': 0, 'P': 1}[item['r']['mark']], item['sl']),
        )

        final = {}

        if flagged_rows:
            n_both = sum(1 for item in flagged_rows if item['r']['why'] == 'both ticked')
            n_unsure = len(flagged_rows) - n_both
            st.error(
                f'⚠️ Needs human review first — {len(flagged_rows)} row(s) '
                f'({n_both} both ticked · {n_unsure} unsure). Export stays locked until you choose P or A for each.'
            )
            for item in flagged_rows:
                sl, r = item['sl'], item['r']
                is_both = r['why'] == 'both ticked'
                b_cls = 'b-both' if is_both else 'b-flag'
                b_txt = 'BOTH BOXES TICKED' if is_both else 'UNSURE MARK'
                with st.container(border=True):
                    st.markdown(
                        f'<span class="badge {b_cls}">⚠ {b_txt}</span>'
                        f'<strong>{sl} · {html.escape(str(students[sl][2]))} · {html.escape(str(students[sl][3]))}</strong> '
                        f'<span class="badge b-file">{html.escape(item["file"])}</span>',
                        unsafe_allow_html=True,
                    )
                    st.image(r['crop'], use_container_width=True)
                    picked = st.selectbox(
                        f'Decision for {sl} · {students[sl][2]}',
                        ['P', 'A', None],
                        index=2,
                        format_func=lambda v: v or 'CHECK',
                        key=item['key'],
                    )
                final[sl] = picked
                if picked != r['mark']:
                    overrides.append({
                        'tab': tab, 'sl': sl, 'roll': students[sl][2], 'name': students[sl][3],
                        'auto': f'CHECK ({r["why"]})', 'final': picked or 'CHECK',
                    })
            st.divider()

        # Full labeled page previews with red circles & orange double rings (visible by default)
        if page_previews:
            st.markdown(f'<div class="sec-title">🎯 Detected sheet preview ({len(page_previews)} page(s))</div>', unsafe_allow_html=True)
            st.markdown('<div class="sec-note">Red circles show detected P / A boxes · Orange double circles highlight rows needing human review.</div>', unsafe_allow_html=True)
            for fname, lbl_im in page_previews:
                with st.container(border=True):
                    st.caption(fname)
                    st.image(lbl_im, use_container_width=True)

        if clean_rows:
            st.markdown(f'<div class="sec-title">✅ Read cleanly — {len(clean_rows)} row(s)</div>', unsafe_allow_html=True)
            st.markdown('<div class="sec-note">Absent rows are listed first for fast double-checking, followed by Present rows.</div>', unsafe_allow_html=True)
            for item in clean_rows:
                sl, r = item['sl'], item['r']
                b_cls = 'b-a' if r['mark'] == 'A' else 'b-p'
                with st.container(border=True):
                    st.markdown(
                        f'<span class="badge {b_cls}">{r["mark"]}</span>'
                        f'<strong>{sl} · {html.escape(str(students[sl][2]))} · {html.escape(str(students[sl][3]))}</strong> '
                        f'<span class="badge b-file">{html.escape(r["why"])} · {html.escape(item["file"])}</span>',
                        unsafe_allow_html=True,
                    )
                    st.image(r['crop'], use_container_width=True)
                    picked = st.selectbox(
                        f'Result for {sl} · {students[sl][2]}',
                        ['P', 'A', None],
                        index={'P': 0, 'A': 1}[r['mark']],
                        format_func=lambda v: v or 'CHECK',
                        key=item['key'],
                    )
                final[sl] = picked
                if picked != r['mark']:
                    overrides.append({
                        'tab': tab, 'sl': sl, 'roll': students[sl][2], 'name': students[sl][3],
                        'auto': r['mark'], 'final': picked or 'CHECK',
                    })

        pending += sum(v is None for v in final.values())
        vals = list(final.values())
        tab_summaries[tab] = {'P': vals.count('P'), 'A': vals.count('A'), 'CHECK': pending}
        pending_total += pending
        if final:
            tab_results[tab] = (students, final)
            render_kpis(vals.count('P'), vals.count('A'), pending, len(vals))

# ── Summary & Export Section ───────────────────────────────────────────────────
tot_p = sum(s['P'] for s in tab_summaries.values())
tot_a = sum(s['A'] for s in tab_summaries.values())
tot_all = tot_p + tot_a + pending_total

with stepper_slot:
    if not any_scans:
        render_stepper(2)
    elif pending_total > 0:
        render_stepper(3)
    else:
        render_stepper(4)

if not tab_results:
    st.stop()

st.divider()
st.markdown('<div class="sec-title">📊 Reconciliation Summary & Export</div>', unsafe_allow_html=True)
render_kpis(tot_p, tot_a, pending_total, tot_all)

with st.container(border=True):
    reviewer = st.text_input(
        'Reviewer name (required for export & audit log)',
        max_chars=security.MAX_REVIEWER_LEN,
        placeholder='e.g., Prof. Sharma',
    )
    clean_reviewer = security.sanitize_text(reviewer)
    sig_state = str(sorted((t, sorted(f.items(), key=str)) for t, (_, f) in tab_results.items()))
    ok = st.checkbox('I compared the roll numbers and results with the paper sheet(s)', key=f'ok_{sig_state}')

    locked = bool(pending_total or not ok or not clean_reviewer)
    if locked:
        reasons = []
        if pending_total: reasons.append(f'resolve {pending_total} flagged row(s)')
        if not clean_reviewer: reasons.append('enter reviewer name')
        if not ok: reasons.append('confirm paper check')
        st.warning('🔒 Export locked — ' + ' · '.join(reasons) + '.')
        st.stop()

    filled_bytes = tick.export_multi(io.BytesIO(book_bytes), tab_results)
    col_xl, col_gs = st.columns([1, 1])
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
    with col_gs:
        st.caption(f'Ready to export **{tot_p} P**, **{tot_a} A** ({len(overrides)} manual override(s) logged).')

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
