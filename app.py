import io, json, os, streamlit as st, tick

st.set_page_config(page_title='Tick attendance', layout='wide')
st.title('Tick-box attendance')

book = st.file_uploader('Roster workbook (.xlsx)', type='xlsx')
if not book:
    st.info('Step 1: Upload your roster workbook (.xlsx) above. Once loaded, your batch tabs, printable tick sheets, and photo upload boxes will appear here.')
    st.stop()

book_bytes = book.getvalue()
available_tabs = tick.valid_tabs(io.BytesIO(book_bytes))
if not available_tabs:
    st.error('No valid roster tabs found (each batch tab needs Roll and Signature columns; Venue tabs are skipped).')
    st.stop()

selected_tabs = st.multiselect(
    'Batch tabs to process (Venue tabs skipped automatically)',
    available_tabs,
    default=available_tabs[:1],
)
if not selected_tabs:
    st.stop()

tab_results = {}   # tab -> (students, {sl: mark})
tab_summaries = {} # tab -> {'P': int, 'A': int, 'CHECK': int}
overrides = []
pending_total = 0

ui_tabs = st.tabs(selected_tabs)
for ui_tab, tab in zip(ui_tabs, selected_tabs):
    with ui_tab:
        students = tick.roster(io.BytesIO(book_bytes), tab)
        order_sl = sorted(students)
        n_pages = (len(order_sl) + tick.PER - 1) // tick.PER

        col_pdf, col_sz, col_info = st.columns([1.2, 0.8, 2])
        with col_sz:
            paper = st.selectbox('Paper size', list(tick.PAPERS), index=0, key=f'paper_{tab}')
        with col_pdf:
            st.download_button(
                f'Download printable sheets ({tab})',
                tick.make_pdf(students, tab, paper=paper)[0],
                f'tick_sheets_{tab.strip().replace(" ", "_")}_{paper}.pdf',
                key=f'pdf_{tab}',
            )
        with col_info:
            st.caption(f'{len(order_sl)} students · {n_pages} {paper} page(s) of {tick.PER} (larger tick boxes, bold grid, corner ArUco markers)')

        scans = st.file_uploader(
            f'Photos or PDFs of ticked pages for {tab} (JPG, PNG, PDF, HEIC, WebP, BMP, TIFF)',
            type=tick.ACCEPTED_EXTS,
            accept_multiple_files=True,
            key=f'scans_{tab}',
        )
        if not scans:
            tab_summaries[tab] = {'P': 0, 'A': 0, 'CHECK': 0}
            continue

        # 1. Expand every uploaded file (including multi-page PDFs & TIFFs) and read all pages first
        all_rows = []       # list of dicts with file, sl, r, key
        page_previews = []  # (label, labeled_image)
        used_sls = set()
        next_idx, pending, warnings = 0, 0, []

        expanded = []
        for f in scans:
            try:
                for p_idx, (p_label, arr) in enumerate(tick.load_images(f.getvalue(), f.name)):
                    expanded.append((f'{f.file_id}_p{p_idx}', p_label, arr))
            except ValueError as e:
                st.error(f'{f.name} — Not read: {e}.')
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

        # 2. Split into NEEDS HUMAN REVIEW (both ticked first, then unsure) vs CLEAN (Absent, then Present)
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
                badge = 'BOTH BOXES TICKED' if r['why'] == 'both ticked' else 'UNSURE MARK'
                with st.container(border=True):
                    st.markdown(f'**⚠️ {badge} · {sl} · {students[sl][2]} · {students[sl][3]}** — `{item["file"]}`')
                    st.image(r['crop'], use_container_width=True)
                    picked = st.selectbox(
                        f'Result for {sl} · {students[sl][2]}',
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

        if page_previews:
            st.subheader(f'Detected sheet preview ({len(page_previews)} page(s))')
            for fname, lbl_im in page_previews:
                st.caption(f'{fname} — red circles: P/A read · orange double circles: needs review')
                st.image(lbl_im, use_container_width=True)
            st.divider()

        if clean_rows:
            st.success(f'✅ Read cleanly — {len(clean_rows)} row(s) (Absent shown first, then Present)')
            for item in clean_rows:
                sl, r = item['sl'], item['r']
                with st.container(border=True):
                    st.markdown(f'**{sl} · {students[sl][2]} · {students[sl][3]}** — `{r["why"]}` · `{item["file"]}`')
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
            st.info(f'{tab}: Present **{vals.count("P")}** · Absent **{vals.count("A")}** · To check **{pending}**')

st.divider()
tot_p = sum(s['P'] for s in tab_summaries.values())
tot_a = sum(s['A'] for s in tab_summaries.values())
st.subheader(f'Total — Present {tot_p} · Absent {tot_a} · To check {pending_total}')

if not tab_results:
    st.stop()

reviewer = st.text_input('Reviewer name (required for export & audit log)')
sig_state = str(sorted((t, sorted(f.items(), key=str)) for t, (_, f) in tab_results.items()))
ok = st.checkbox('I compared the roll numbers and results with the paper', key=f'ok_{sig_state}')

locked = bool(pending_total or not ok or not reviewer.strip())
if locked:
    reasons = []
    if pending_total: reasons.append(f'{pending_total} item(s) still to check')
    if not reviewer.strip(): reasons.append('enter reviewer name')
    if not ok: reasons.append('confirm paper check')
    st.warning('Export locked: ' + ', '.join(reasons) + '.')
    st.stop()

filled_bytes = tick.export_multi(io.BytesIO(book_bytes), tab_results)
col_xl, col_gs = st.columns(2)
with col_xl:
    if st.download_button('Download filled workbook (.xlsx)', filled_bytes, 'attendance_filled.xlsx', type='primary'):
        jp, cp = tick.save_audit_log(reviewer.strip(), book.name, tab_summaries, overrides, target='xlsx')
        st.success(f'Audit log saved: {os.path.basename(jp)}')

with st.expander('Optional: Update Google Sheet directly'):
    st.caption('Test on a copy of the Google Sheet first. Share the sheet with the service account email as Editor.')
    sheet_url = st.text_input('Google Sheet URL or ID')
    default_key = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'service_account.json')
    has_local_key = os.path.exists(default_key)
    key_upload = None
    if has_local_key:
        st.caption(f'Using local key file: `{default_key}`')
    else:
        key_upload = st.file_uploader('service_account.json (kept in memory only)', type='json', key='sa_key')
    if st.button('Update Google Sheet', disabled=not (sheet_url.strip() and (has_local_key or key_upload))):
        try:
            creds = default_key if has_local_key else json.loads(key_upload.getvalue().decode('utf-8'))
            report = tick.sync_google_sheet(sheet_url, creds, tab_results)
            jp, _ = tick.save_audit_log(reviewer.strip(), book.name, tab_summaries, overrides, target='google_sheet')
            for t, rep in report.items():
                if 'error' in rep:
                    st.error(f'{t}: {rep["error"]}')
                else:
                    st.success(f'{t} → "{rep["sheet_tab"]}": updated {rep["updated"]} row(s), missing {rep["missing"]}')
            st.caption(f'Audit log saved: {os.path.basename(jp)}')
        except Exception as e:
            st.error(f'Google Sheets update failed: {e}')
