import html
import io
import os
import time
import streamlit as st
import security
import tick

st.set_page_config(
    page_title='Lab attendance',
    layout='wide',
    initial_sidebar_state='collapsed',
)

# ── Theme state (follows device by default; persists manual sun/moon choice) ──
if 'theme' not in st.session_state:
    qp_theme = st.query_params.get('theme')
    st.session_state.theme = qp_theme if qp_theme in ('light', 'dark') else 'auto'

if 'started' not in st.session_state:
    st.session_state.started = False


def _toggle_theme():
    cur = st.session_state.theme
    nxt = 'light' if cur == 'dark' else 'dark'
    st.session_state.theme = nxt
    st.query_params['theme'] = nxt


def _theme_css(mode):
    light_vars = """
      --bg: #F6F7F9;
      --surface: #FFFFFF;
      --surface-alt: #F0F2F5;
      --border: #DDE1E7;
      --border-strong: #C3C9D2;
      --text: #14161A;
      --text-2: #525866;
      --accent: #1D4ED8;
      --accent-hover: #1E40AF;
      --accent-fg: #FFFFFF;
      --accent-soft: #EFF4FF;
      --ok: #166534;
      --ok-bg: #ECFDF3;
      --ok-border: #ABEFC6;
      --bad: #991B1B;
      --bad-bg: #FEF2F2;
      --bad-border: #FECACA;
      --warn: #854D0E;
      --warn-bg: #FEFCE8;
      --warn-border: #FDE68A;
      --disabled-bg: #E5E7EB;
      --disabled-fg: #525866;
      --focus: #1D4ED8;
    """
    dark_vars = """
      --bg: #111315;
      --surface: #1A1D21;
      --surface-alt: #22262C;
      --border: #2C3138;
      --border-strong: #3F4650;
      --text: #E8EAED;
      --text-2: #A8AFB8;
      --accent: #7AA7FF;
      --accent-hover: #93B8FF;
      --accent-fg: #0B1220;
      --accent-soft: #1B2538;
      --ok: #5FD397;
      --ok-bg: #13291E;
      --ok-border: #24533B;
      --bad: #FF8585;
      --bad-bg: #2D1719;
      --bad-border: #5C282B;
      --warn: #F5C451;
      --warn-bg: #2A2312;
      --warn-border: #5B4A1E;
      --disabled-bg: #24282E;
      --disabled-fg: #9AA2AC;
      --focus: #7AA7FF;
    """
    if mode == 'dark':
        token_block = f':root {{ {dark_vars} color-scheme: dark; }}'
    elif mode == 'light':
        token_block = f':root {{ {light_vars} color-scheme: light; }}'
    else:
        token_block = (
            f':root {{ {light_vars} color-scheme: light; }}\n'
            f'@media (prefers-color-scheme: dark) {{ :root {{ {dark_vars} color-scheme: dark; }} }}'
        )

    return f"""
    <style>
    {token_block}

    html, body, .stApp, [data-testid="stAppViewContainer"] {{
        background: var(--bg) !important;
        color: var(--text) !important;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", Roboto, sans-serif;
        font-size: 16px;
    }}

    header[data-testid="stHeader"] {{
        background: transparent !important;
    }}

    section[data-testid="stSidebar"], section[data-testid="stSidebar"] > div {{
        background: var(--surface) !important;
        border-right: 1px solid var(--border);
        color: var(--text) !important;
    }}

    .block-container {{
        max-width: 1080px;
        padding-top: 1.25rem;
        padding-bottom: 3.5rem;
    }}

    p, label, li, td, th, span, div[data-testid="stMarkdownContainer"] {{
        color: var(--text);
        font-size: 16px;
        line-height: 1.5;
    }}
    div[data-testid="stCaptionContainer"], .muted {{
        color: var(--text-2) !important;
        font-size: 0.9375rem;
    }}

    /* Header bar */
    .brand-mark {{
        font-size: 1.0625rem;
        font-weight: 700;
        letter-spacing: -0.01em;
        color: var(--text);
        padding-top: 0.42rem;
    }}
    .header-rule {{
        border: 0;
        border-top: 1px solid var(--border);
        margin: 0.65rem 0 1.5rem 0;
    }}

    /* Home page */
    .home-wrap {{
        max-width: 820px;
        padding: 0.5rem 0 1rem 0;
    }}
    .home-h1 {{
        font-size: 2.25rem;
        font-weight: 700;
        letter-spacing: -0.025em;
        line-height: 1.15;
        color: var(--text);
        margin: 0 0 0.85rem 0;
    }}
    .home-desc {{
        font-size: 1.125rem;
        line-height: 1.6;
        color: var(--text-2);
        max-width: 660px;
        margin: 0 0 2rem 0;
    }}
    .sec-h {{
        font-size: 1.125rem;
        font-weight: 650;
        letter-spacing: -0.01em;
        color: var(--text);
        margin: 2.25rem 0 0.85rem 0;
    }}

    .how-grid {{
        display: grid;
        grid-template-columns: repeat(2, 1fr);
        gap: 0.85rem;
    }}
    .how-item {{
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 1rem 1.15rem;
        display: flex;
        gap: 0.85rem;
        align-items: flex-start;
        transition: border-color 140ms ease;
    }}
    .how-item:hover {{ border-color: var(--border-strong); }}
    .how-icon {{
        width: 34px;
        height: 34px;
        border: 1px solid var(--border);
        border-radius: 8px;
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
        background: var(--surface-alt);
        color: var(--accent);
    }}
    .how-title {{
        font-size: 1rem;
        font-weight: 650;
        color: var(--text);
        margin: 0 0 0.2rem 0;
    }}
    .how-text {{
        font-size: 0.95rem;
        color: var(--text-2);
        margin: 0;
        line-height: 1.45;
    }}

    /* Marks table */
    .marks-tbl {{
        width: 100%;
        border-collapse: collapse;
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 8px;
        overflow: hidden;
    }}
    .marks-tbl th, .marks-tbl td {{
        text-align: left;
        padding: 0.7rem 1rem;
        border-bottom: 1px solid var(--border);
        font-size: 1rem;
    }}
    .marks-tbl tr:last-child td {{ border-bottom: 0; }}
    .marks-tbl th {{
        background: var(--surface-alt);
        font-weight: 600;
        color: var(--text-2);
        font-size: 0.9rem;
    }}

    .good-list {{
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 0.9rem 1.25rem 0.9rem 2rem;
        margin: 0;
    }}
    .good-list li {{
        color: var(--text);
        margin: 0.45rem 0;
        font-size: 0.98rem;
    }}

    /* Stepper */
    .stepper {{
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 0.6rem;
        margin: 0 0 1.4rem 0;
    }}
    .step {{
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 0.6rem 0.85rem;
        display: flex;
        align-items: center;
        gap: 0.55rem;
        font-size: 0.9375rem;
        font-weight: 500;
        color: var(--text-2);
        transition: border-color 150ms ease, background-color 150ms ease;
    }}
    .step.active {{
        border-color: var(--accent);
        background: var(--accent-soft);
        color: var(--text);
        font-weight: 650;
    }}
    .step.done {{
        border-color: var(--ok-border);
        background: var(--ok-bg);
        color: var(--ok);
    }}
    .step-num {{
        width: 22px;
        height: 22px;
        border-radius: 999px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-size: 0.82rem;
        font-weight: 700;
        background: var(--surface-alt);
        color: var(--text-2);
        flex-shrink: 0;
    }}
    .step.active .step-num {{ background: var(--accent); color: var(--accent-fg); }}
    .step.done .step-num {{ background: var(--ok); color: var(--bg); }}

    /* Summary metrics */
    .kpi-grid {{
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 0.75rem;
        margin: 0.85rem 0 1rem 0;
    }}
    .kpi {{
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 0.9rem 1rem;
    }}
    .kpi-label {{
        font-size: 0.85rem;
        font-weight: 600;
        color: var(--text-2);
        margin-bottom: 0.25rem;
    }}
    .kpi-val {{
        font-size: 1.75rem;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
        line-height: 1.15;
    }}
    .c-ok {{ color: var(--ok); }}
    .c-bad {{ color: var(--bad); }}
    .c-warn {{ color: var(--warn); }}
    .c-text {{ color: var(--text); }}

    /* Status labels */
    .tag {{
        display: inline-block;
        padding: 0.14rem 0.52rem;
        border-radius: 8px;
        font-size: 0.8125rem;
        font-weight: 650;
        margin-right: 0.4rem;
        vertical-align: middle;
        border: 1px solid transparent;
    }}
    .t-ok {{ background: var(--ok-bg); color: var(--ok); border-color: var(--ok-border); }}
    .t-bad {{ background: var(--bad-bg); color: var(--bad); border-color: var(--bad-border); }}
    .t-warn {{ background: var(--warn-bg); color: var(--warn); border-color: var(--warn-border); }}
    .t-neutral {{ background: var(--surface-alt); color: var(--text-2); border-color: var(--border); font-weight: 500; }}

    .tab-chips {{ display: flex; flex-wrap: wrap; gap: 0.45rem; margin: 0.5rem 0 0.9rem 0; }}
    .tab-chip {{
        background: var(--surface);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 0.28rem 0.7rem;
        font-size: 0.9rem;
        color: var(--text);
        font-variant-numeric: tabular-nums;
    }}

    /* Surfaces & borders */
    div[data-testid="stVerticalBlockBorderWrapper"] {{
        background: var(--surface) !important;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
    }}
    [data-testid="stFileUploader"] {{
        background: var(--surface) !important;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
        padding: 0.6rem 0.85rem;
    }}
    [data-testid="stFileUploader"] section {{
        background: var(--surface-alt) !important;
        border-color: var(--border-strong) !important;
        border-radius: 8px !important;
    }}
    [data-testid="stExpander"] {{
        background: var(--surface) !important;
        border: 1px solid var(--border) !important;
        border-radius: 8px !important;
    }}
    [data-testid="stExpander"] summary {{
        color: var(--text) !important;
        font-weight: 600;
    }}

    /* Inputs & selects */
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div,
    div[data-baseweb="base-input"] {{
        background: var(--surface) !important;
        border-color: var(--border-strong) !important;
        border-radius: 8px !important;
        color: var(--text) !important;
    }}
    input, textarea {{
        color: var(--text) !important;
        font-size: 16px !important;
    }}

    /* Buttons */
    .stButton > button, .stDownloadButton > button {{
        border-radius: 8px !important;
        font-size: 1rem !important;
        font-weight: 600 !important;
        min-height: 44px;
        border: 1px solid var(--border-strong) !important;
        background: var(--surface) !important;
        color: var(--text) !important;
        transition: border-color 120ms ease, background-color 120ms ease;
    }}
    .stButton > button:hover:not(:disabled),
    .stDownloadButton > button:hover:not(:disabled) {{
        border-color: var(--accent) !important;
        color: var(--accent) !important;
    }}
    .stButton > button[kind="primary"],
    .stDownloadButton > button[kind="primary"] {{
        background: var(--accent) !important;
        border-color: var(--accent) !important;
        color: var(--accent-fg) !important;
    }}
    .stButton > button[kind="primary"]:hover:not(:disabled),
    .stDownloadButton > button[kind="primary"]:hover:not(:disabled) {{
        background: var(--accent-hover) !important;
        border-color: var(--accent-hover) !important;
        color: var(--accent-fg) !important;
    }}
    .stButton > button:disabled,
    .stDownloadButton > button:disabled {{
        background: var(--disabled-bg) !important;
        border-color: var(--border) !important;
        color: var(--disabled-fg) !important;
        opacity: 1 !important;
    }}
    .stButton > button:focus-visible,
    .stDownloadButton > button:focus-visible,
    input:focus-visible {{
        outline: 2px solid var(--focus) !important;
        outline-offset: 2px !important;
    }}

    /* Keep photo crops strictly in original colours (never inverted) */
    [data-testid="stImage"] img {{
        filter: none !important;
        border: 1px solid var(--border);
        border-radius: 6px;
        background: #FFFFFF;
    }}

    /* Alerts */
    div[data-testid="stAlert"] {{
        border-radius: 8px !important;
        border: 1px solid var(--border) !important;
    }}

    .roll-num {{
        font-variant-numeric: tabular-nums;
        font-weight: 650;
    }}

    @media (max-width: 720px) {{
        .home-h1 {{ font-size: 1.75rem; }}
        .how-grid {{ grid-template-columns: 1fr; }}
        .stepper {{ grid-template-columns: repeat(2, 1fr); }}
        .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }}
    }}
    </style>
    """


st.markdown(_theme_css(st.session_state.theme), unsafe_allow_html=True)

# ── Shared Home / About content (rendered both on Home page and About dialog) ─
_ICONS = {
    'print': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 6 2 18 2 18 9"/><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"/><rect x="6" y="14" width="12" height="8"/></svg>',
    'mark': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2"/><polyline points="8 12 11 15 16 9"/></svg>',
    'photo': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>',
    'check': '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><polyline points="9 15 11 17 15 13"/></svg>',
}


def _render_info_sections():
    st.markdown(f"""
    <div class="sec-h">How it works</div>
    <div class="how-grid">
      <div class="how-item">
        <div class="how-icon">{_ICONS['print']}</div>
        <div>
          <p class="how-title">1. Print</p>
          <p class="how-text">Download tick sheets made from your roster.</p>
        </div>
      </div>
      <div class="how-item">
        <div class="how-icon">{_ICONS['mark']}</div>
        <div>
          <p class="how-title">2. Mark</p>
          <p class="how-text">Tick one box for each student.</p>
        </div>
      </div>
      <div class="how-item">
        <div class="how-icon">{_ICONS['photo']}</div>
        <div>
          <p class="how-title">3. Photograph</p>
          <p class="how-text">Keep all four corner squares in view.</p>
        </div>
      </div>
      <div class="how-item">
        <div class="how-icon">{_ICONS['check']}</div>
        <div>
          <p class="how-title">4. Check and download</p>
          <p class="how-text">Fix anything flagged, then get the filled sheet.</p>
        </div>
      </div>
    </div>

    <div class="sec-h">What the marks mean</div>
    <table class="marks-tbl">
      <thead><tr><th>On paper</th><th>Entered in sheet</th></tr></thead>
      <tbody>
        <tr><td>Present ticked</td><td><span class="tag t-ok">P</span></td></tr>
        <tr><td>Absent ticked</td><td><span class="tag t-bad">A</span></td></tr>
        <tr><td>Nothing ticked</td><td><span class="tag t-bad">A</span></td></tr>
        <tr><td>Both ticked or unclear</td><td><span class="tag t-warn">You decide</span></td></tr>
      </tbody>
    </table>

    <div class="sec-h">Good to know</div>
    <ul class="good-list">
      <li>It can make mistakes, so compare the results with the paper.</li>
      <li>Use flat pages and even light.</li>
      <li>Your original workbook is not changed; you download a filled copy.</li>
      <li>Student data is processed locally on this computer (<code>127.0.0.1</code>). Photos and workbooks are not sent anywhere unless you choose to update a Google Sheet. Audit logs are saved locally in <code>runs/</code> with owner-only file permissions.</li>
    </ul>
    """, unsafe_allow_html=True)


@st.dialog('About this app', width='large')
def _open_about():
    st.markdown(
        '<p class="muted">Print a tick sheet, mark Present or Absent during the exam, then photograph each page. '
        'The app reads the ticks and fills P or A into your attendance workbook, after you check the results.</p>',
        unsafe_allow_html=True,
    )
    _render_info_sections()


# ── Header bar (always present with About link & Sun/Moon toggle) ─────────────
h_brand, h_spacer, h_about, h_theme = st.columns([3.5, 3.5, 1.3, 1.4])
with h_brand:
    st.markdown('<div class="brand-mark">Lab attendance</div>', unsafe_allow_html=True)
with h_about:
    if st.button('About', key='hdr_about', use_container_width=True):
        _open_about()
with h_theme:
    cur_t = st.session_state.theme
    toggle_label = 'Light mode' if cur_t == 'dark' else 'Dark mode'
    if st.button(toggle_label, key='hdr_theme', use_container_width=True):
        _toggle_theme()
        st.rerun()

st.markdown('<hr class="header-rule" />', unsafe_allow_html=True)


# ── Optional coordinator password gate (ATTENDANCE_PASSWORD env var) ──────────
expected_pw = security.configured_password()
if expected_pw:
    if 'auth_ok' not in st.session_state:
        st.session_state.auth_ok = False
        st.session_state.auth_fails = 0
        st.session_state.auth_lock_until = 0.0
    if not st.session_state.auth_ok:
        st.markdown('<h1 class="home-h1">Sign in</h1><p class="home-desc">Enter the coordinator password to continue.</p>', unsafe_allow_html=True)
        now = time.time()
        if now < st.session_state.auth_lock_until:
            st.error(f'Too many failed attempts. Wait {int(st.session_state.auth_lock_until - now)} seconds and try again.')
            st.stop()
        with st.form('login_form'):
            pw = st.text_input('Password', type='password')
            if st.form_submit_button('Sign in', type='primary'):
                if security.verify_password(pw, expected_pw):
                    st.session_state.auth_ok = True
                    st.session_state.auth_fails = 0
                    st.rerun()
                st.session_state.auth_fails += 1
                if st.session_state.auth_fails >= security.MAX_AUTH_ATTEMPTS:
                    st.session_state.auth_lock_until = time.time() + security.AUTH_LOCKOUT_SECONDS
                    st.session_state.auth_fails = 0
                    st.error('Locked for 5 minutes after repeated failed attempts.')
                else:
                    st.error(f'Incorrect password. {security.MAX_AUTH_ATTEMPTS - st.session_state.auth_fails} attempt(s) remaining.')
        st.stop()


# ── Home page (shown before starting the upload steps) ────────────────────────
if not st.session_state.started:
    st.markdown("""
    <div class="home-wrap">
      <h1 class="home-h1">Lab attendance, without the retyping.</h1>
      <p class="home-desc">Print a tick sheet, mark Present or Absent during the exam, then photograph each page. The app reads the ticks and fills P or A into your attendance workbook, after you check the results.</p>
    </div>
    """, unsafe_allow_html=True)
    if st.button('Start attendance', type='primary', key='start_btn'):
        st.session_state.started = True
        st.rerun()
    _render_info_sections()
    st.stop()


# ── Sidebar settings (kept quiet and collapsed by default) ────────────────────
with st.sidebar:
    st.markdown('**Settings**')
    blank_as_check = st.toggle(
        'Hold blank rows for review',
        value=False,
        help='When on, rows where neither box is ticked stay undecided instead of defaulting to A.',
    )
    if st.button('Back to home', use_container_width=True):
        st.session_state.started = False
        st.rerun()
    if expected_pw and st.button('Sign out', use_container_width=True):
        st.session_state.auth_ok = False
        st.rerun()


def render_stepper(active_step):
    labels = ['1. Roster', '2. Upload photos', '3. Review', '4. Summary']
    parts = []
    for i, text in enumerate(labels, 1):
        cls = 'done' if i < active_step else 'active' if i == active_step else ''
        num = '&#10003;' if i < active_step else str(i)
        parts.append(f'<div class="step {cls}"><span class="step-num">{num}</span><span>{text}</span></div>')
    st.markdown('<div class="stepper">' + ''.join(parts) + '</div>', unsafe_allow_html=True)


def render_kpis(present, absent, check, total):
    st.markdown(f"""
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Present</div><div class="kpi-val c-ok">{present}</div></div>
      <div class="kpi"><div class="kpi-label">Absent</div><div class="kpi-val c-bad">{absent}</div></div>
      <div class="kpi"><div class="kpi-label">To check</div><div class="kpi-val c-warn">{check}</div></div>
      <div class="kpi"><div class="kpi-label">Matched</div><div class="kpi-val c-text">{total}</div></div>
    </div>
    """, unsafe_allow_html=True)


stepper_slot = st.empty()

# ── Step 1: Upload Roster ─────────────────────────────────────────────────────
st.markdown('<div class="sec-h" style="margin-top:0.25rem;">Step 1 of 4 — Upload roster</div>', unsafe_allow_html=True)
book = st.file_uploader('Roster workbook (.xlsx)', type='xlsx')
if not book:
    with stepper_slot:
        render_stepper(1)
    st.caption('Upload your .xlsx attendance workbook. Venue tabs are skipped automatically.')
    st.stop()

try:
    book_bytes = book.getvalue()
    safe_book_name = security.validate_xlsx_bytes(book_bytes, book.name)
    available_tabs = tick.valid_tabs(io.BytesIO(book_bytes))
except ValueError as e:
    with stepper_slot:
        render_stepper(1)
    st.error(f'Could not open this workbook: {e}. Check that it is a valid .xlsx file and upload it again.')
    st.stop()

if not available_tabs:
    with stepper_slot:
        render_stepper(1)
    st.error('No roster tabs found. Make sure each batch tab has Roll (or ID) and Signature column headings, then upload again.')
    st.stop()

master = tick.build_master_roster(book_bytes, tabs=available_tabs)
chips_html = ''.join(
    f'<span class="tab-chip">{html.escape(t)}: {len(master["by_tab"][t])}</span>'
    for t in master['tabs']
)
st.markdown(
    f'<div class="tab-chips"><span class="tab-chip"><strong>{len(master["records"])} students</strong></span>{chips_html}</div>',
    unsafe_allow_html=True,
)

with st.expander('Download printable tick sheets (black on white)', expanded=False):
    c1, c2, c3 = st.columns([1.8, 1, 1.3])
    with c1:
        p_tab = st.selectbox('Batch tab', master['tabs'], key='print_tab')
    with c2:
        paper = st.selectbox('Paper size', list(tick.PAPERS), index=0, key='print_paper')
    with c3:
        st.write('')
        p_students = {sl: tup for sl, tup in master['by_tab'][p_tab].items()}
        st.download_button(
            f'Download {paper} PDF',
            tick.make_pdf(p_students, p_tab, paper=paper)[0],
            f'tick_sheets_{p_tab.strip().replace(" ", "_")}_{paper}.pdf',
            use_container_width=True,
        )

# ── Step 2: Upload photos or PDFs ─────────────────────────────────────────────
st.markdown('<div class="sec-h">Step 2 of 4 — Upload photos</div>', unsafe_allow_html=True)
scans = st.file_uploader(
    'Upload photos or PDFs of the ticked pages (JPG, PNG, PDF, HEIC, WebP, BMP, TIFF)',
    type=tick.ACCEPTED_EXTS,
    accept_multiple_files=True,
    key='unified_scans',
)
if not scans:
    with stepper_slot:
        render_stepper(2)
    st.stop()

t_start = time.time()
raw_items = []
page_previews = []
read_errors = []
warnings = []
dedup_skipped = 0
by_uid = {}

for f in scans:
    data = f.getvalue()
    safe_name = security.sanitize_filename(f.name)
    try:
        security.validate_scan_bytes(data, safe_name)
    except ValueError as e:
        read_errors.append(f'{safe_name}: {e}. Export it as JPG, PNG or PDF and upload again.')
        continue

    if data[:5] == b'%PDF-':
        try:
            dig = tick.read_digital_pdf(data, safe_name, master, blank_as_check=blank_as_check)
        except ValueError as e:
            read_errors.append(f'{safe_name}: {e}. Check the PDF file and upload again.')
            continue
        if dig is not None:
            dig_items, dig_previews = dig
            page_previews.extend(dig_previews)
            for idx_it, it in enumerate(dig_items):
                it['key'] = f'row_{f.file_id}_{idx_it}_{it["rec"]["uid"]}'
                raw_items.append(it)
            continue

    try:
        pages = tick.load_images(data, safe_name)
    except ValueError as e:
        read_errors.append(f'{safe_name}: {e}. Retake the photo or save as JPG and upload again.')
        continue

    for p_idx, (p_label, arr) in enumerate(pages):
        try:
            page, im, rs = tick.read_image(arr)
        except ValueError as e:
            read_errors.append(f'Retake {p_label}: {e}. Lay the page flat in even light with the whole table in view.')
            continue

        if blank_as_check:
            for r in rs:
                if r['why'] == 'blank':
                    r['mark'] = None

        matched_recs = None
        match_note = ''
        if page is not None:
            for t in master['tabs']:
                items_t = sorted(master['by_tab'][t].items())
                sl_slice = items_t[page * tick.PER:(page + 1) * tick.PER]
                if sl_slice:
                    matched_recs = [
                        {'uid': f'{t}::{r}', 'tab': t, 'row': r, 'col': c, 'sl': sl, 'roll': roll,
                         'roll_key': tick._norm_roll(roll), 'name': nm, 'name_key': tick._norm_name(nm)}
                        for sl, (r, c, roll, nm) in sl_slice
                    ]
                    match_note = f'{t} (page {page + 1})'
                    break
        else:
            matched_recs, match_note = tick.match_page_to_master(rs, master)

        if matched_recs is None:
            st.warning(f'Could not match {p_label} automatically by roll number. Select the batch and first student below.')
            c_t, c_s = st.columns([1, 2])
            with c_t:
                pick_tab = st.selectbox(f'Batch for {p_label}', master['tabs'], key=f'ftab_{f.file_id}_{p_idx}')
            tab_items = sorted(master['by_tab'][pick_tab].items())
            with c_s:
                pick_idx = st.selectbox(
                    f'First student on {p_label} ({len(rs)} rows)',
                    list(range(len(tab_items))),
                    format_func=lambda i, ti=tab_items: f'{ti[i][0]} · {ti[i][1][2]} · {ti[i][1][3]}',
                    key=f'fsl_{f.file_id}_{p_idx}',
                )
            matched_recs = [
                {'uid': f'{pick_tab}::{r}', 'tab': pick_tab, 'row': r, 'col': c, 'sl': sl, 'roll': roll,
                 'roll_key': tick._norm_roll(roll), 'name': nm, 'name_key': tick._norm_name(nm)}
                for sl, (r, c, roll, nm) in tab_items[pick_idx:pick_idx + len(rs)]
            ]
            match_note = f'{pick_tab} (selected manually)'

        rs_use = rs[:len(matched_recs)]
        if len(rs) != len(matched_recs):
            warnings.append(f'{p_label}: found {len(rs)} rows for {len(matched_recs)} students ({match_note}). Check every row against the paper.')
        page_previews.append((f'{p_label} — {match_note}', tick.label(im, rs_use, [rec['roll'] for rec in matched_recs])))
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

# Deduplicate repeated students and flag any conflicting marks
dedup_items = []
for it in raw_items:
    uid = it['rec']['uid']
    if uid in by_uid:
        prev = by_uid[uid]
        if prev['mark'] == it['mark']:
            dedup_skipped += 1
            continue
        prev['mark'] = None
        prev['why'] = f'conflict ({prev["why"]} vs {it["why"]} in {it["file"]})'
        continue
    by_uid[uid] = it
    dedup_items.append(it)

elapsed = time.time() - t_start

for err in read_errors:
    st.error(err)
for msg in warnings:
    st.warning(msg)
if dedup_skipped:
    st.info(f'Skipped {dedup_skipped} repeated row(s) with identical marks.')

if not dedup_items:
    with stepper_slot:
        render_stepper(2)
    st.stop()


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

# ── Step 3: Review ────────────────────────────────────────────────────────────
st.markdown('<div class="sec-h">Step 3 of 4 — Review</div>', unsafe_allow_html=True)

# 3A: Needs your check (never pre-selected)
if flagged_rows:
    st.warning(f'{len(flagged_rows)} row(s) to check. Nothing is pre-selected — pick P or A for each row below.')
    for it in flagged_rows:
        rec = it['rec']
        is_strong = it['why'] == 'both ticked' or 'conflict' in it['why']
        b_cls = 't-bad' if is_strong else 't-warn'
        with st.container(border=True):
            st.markdown(
                f'<span class="tag {b_cls}">Check: {html.escape(it["why"])}</span>'
                f'<span class="tag t-neutral">{html.escape(rec["tab"])}</span>'
                f'<span class="roll-num">{html.escape(rec["roll"])}</span> · {html.escape(rec["name"])} '
                f'<span class="tag t-neutral">{html.escape(it["file"])}</span>',
                unsafe_allow_html=True,
            )
            st.image(it['crop'], use_container_width=True)
            picked = st.radio(
                f'Mark for {rec["roll"]} ({rec["name"]})',
                ['P', 'A'],
                index=None,
                horizontal=True,
                key=it['key'],
            )
        final_items.append({**it, 'final': picked})
        if picked != it['mark']:
            overrides.append({'tab': rec['tab'], 'sl': rec['sl'], 'roll': rec['roll'], 'name': rec['name'], 'auto': f'CHECK ({it["why"]})', 'final': picked or 'CHECK'})

# Collect clean rows
for it in clean_rows:
    key = it['key']
    picked = st.session_state.get(key, it['mark'])
    final_items.append({**it, 'final': picked})
    if picked != it['mark']:
        rec = it['rec']
        overrides.append({'tab': rec['tab'], 'sl': rec['sl'], 'roll': rec['roll'], 'name': rec['name'], 'auto': it['mark'], 'final': picked or 'CHECK'})

tot_p = sum(1 for x in final_items if x['final'] == 'P')
tot_a = sum(1 for x in final_items if x['final'] == 'A')
pending_total = len(read_errors) + sum(1 for x in final_items if x['final'] is None)

with stepper_slot:
    render_stepper(3 if pending_total > 0 else 4)

st.caption(f'Read {len(dedup_items)} unique student(s) from {len(page_previews)} page(s) in {elapsed:.2f}s.')
render_kpis(tot_p, tot_a, pending_total, len(final_items))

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
        f'<span class="tab-chip">{html.escape(t)}: <strong>{s["P"]} P</strong> · <strong>{s["A"]} A</strong>'
        + (f' · <strong>{s["CHECK"]} to check</strong>' if s['CHECK'] else '') + '</span>'
        for t, s in tab_summaries.items()
    ) + '</div>',
    unsafe_allow_html=True,
)

# 3B: Detected sheet previews (red circles for P/A, orange double circles for check)
if page_previews:
    st.markdown('<div class="sec-h">Sheet preview</div>', unsafe_allow_html=True)
    st.caption('Red circles show detected P and A boxes. Orange double circles show rows to check.')
    show_all_pages = st.toggle(
        'Show all pages',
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
            'Choose a page to view',
            list(range(len(page_previews))),
            format_func=lambda i: page_previews[i][0],
            key='preview_page_sel',
        )
        with st.container(border=True):
            st.image(page_previews[p_idx_sel][1], use_container_width=True)

# 3C: Absent and Present lists (Absent open, Present collapsed by default)
if clean_rows:
    st.markdown('<div class="sec-h">Matched rows</div>', unsafe_allow_html=True)
    f1, f2 = st.columns([2, 1])
    with f1:
        query = st.text_input('Find by roll number, name, or serial number', key='row_search').strip().lower()
    with f2:
        tab_filter = st.selectbox('Batch tab', ['All'] + list(tab_summaries.keys()), key='tab_filter')

    clean_final = [x for x in final_items if x['mark'] is not None]
    filtered = []
    for x in clean_final:
        rec = x['rec']
        if tab_filter != 'All' and rec['tab'] != tab_filter: continue
        if query and query not in f'{rec["sl"]} {rec["roll"]} {rec["name"]} {rec["tab"]}'.lower(): continue
        filtered.append(x)

    abs_rows = [x for x in filtered if x['final'] == 'A']
    pres_rows = [x for x in filtered if x['final'] == 'P']

    def _render_cards(rows_list, prefix):
        if not rows_list:
            st.caption('No rows match this filter.')
            return
        per_pg = 30
        total_pgs = max(1, (len(rows_list) + per_pg - 1) // per_pg)
        card_pg = st.number_input(
            f'Page (showing {per_pg} per page, {len(rows_list)} total)',
            min_value=1, max_value=total_pgs, value=1, step=1, key=f'pg_{prefix}',
        ) if total_pgs > 1 else 1
        for it in rows_list[(card_pg - 1) * per_pg:card_pg * per_pg]:
            rec = it['rec']
            t_cls = 't-bad' if it['final'] == 'A' else 't-ok'
            t_lbl = 'Absent' if it['final'] == 'A' else 'Present'
            with st.container(border=True):
                st.markdown(
                    f'<span class="tag {t_cls}">{t_lbl}</span>'
                    f'<span class="tag t-neutral">{html.escape(rec["tab"])}</span>'
                    f'<span class="roll-num">{html.escape(rec["roll"])}</span> · {html.escape(rec["name"])} '
                    f'<span class="tag t-neutral">{html.escape(it["why"])} · {html.escape(it["file"])}</span>',
                    unsafe_allow_html=True,
                )
                st.image(it['crop'], use_container_width=True)
                st.radio(
                    f'Mark for {rec["roll"]} ({rec["name"]})',
                    ['P', 'A'],
                    index=0 if it['final'] == 'P' else 1,
                    horizontal=True,
                    key=it['key'],
                )

    with st.expander(f'Absent ({len(abs_rows)} rows)', expanded=True):
        _render_cards(abs_rows, 'abs')

    with st.expander(f'Present ({len(pres_rows)} rows)', expanded=False):
        _render_cards(pres_rows, 'pres')

    with st.expander(f'All matched rows table ({len(filtered)} rows)', expanded=False):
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

# ── Step 4: Summary & Download ────────────────────────────────────────────────
st.markdown('<div class="sec-h">Step 4 of 4 — Summary and download</div>', unsafe_allow_html=True)
with st.container(border=True):
    render_kpis(tot_p, tot_a, pending_total, len(final_items))
    reviewer = st.text_input('Your name (saved in the audit log)', max_chars=security.MAX_REVIEWER_LEN, placeholder='Example: Prof. Sharma')
    clean_reviewer = security.sanitize_text(reviewer)
    sig_state = str(sorted((x['rec']['uid'], x['final']) for x in final_items))
    ok = st.checkbox('I compared the roll numbers and results with the paper', key=f'ok_{sig_state}')

    reasons = []
    if pending_total:
        reasons.append(f'{pending_total} row(s) still to check')
    if not clean_reviewer:
        reasons.append('enter your name')
    if not ok:
        reasons.append('tick the paper check box')
    locked = bool(reasons)

    b_col, r_col = st.columns([1.2, 2])
    with b_col:
        if locked:
            st.button('Download attendance sheet', disabled=True, type='primary', use_container_width=True, key='dl_locked')
        else:
            filled_bytes = tick.export_master(io.BytesIO(book_bytes), final_items)
            if st.download_button(
                'Download attendance sheet',
                filled_bytes,
                'attendance_filled.xlsx',
                type='primary',
                use_container_width=True,
                key='dl_ready',
            ):
                jp, _ = tick.save_audit_log(clean_reviewer, safe_book_name, tab_summaries, overrides, target='xlsx')
                st.success(f'Saved audit log: {os.path.basename(jp)}')
    with r_col:
        if locked:
            st.markdown(f'<p style="padding-top:0.55rem;color:var(--warn);font-weight:500;">Disabled: {"; ".join(reasons)}.</p>', unsafe_allow_html=True)
        else:
            st.markdown(f'<p style="padding-top:0.55rem;color:var(--ok);font-weight:500;">Ready: {tot_p} present, {tot_a} absent, {len(overrides)} changed by you.</p>', unsafe_allow_html=True)

# Optional Google Sheets update (remains locked until all checks pass)
if not locked:
    tab_results = {}
    for t in tab_summaries:
        st_map = {x['rec']['sl']: (x['rec']['row'], x['rec']['col'], x['rec']['roll'], x['rec']['name']) for x in final_items if x['rec']['tab'] == t}
        fin_map = {x['rec']['sl']: x['final'] for x in final_items if x['rec']['tab'] == t and x['final'] in ('P', 'A')}
        tab_results[t] = (st_map, fin_map)

    with st.expander('Optional: update a Google Sheet directly', expanded=False):
        st.caption('Use a native Google Sheet (if it has a green .XLSX badge, choose File > Save as Google Sheets first). Test on a copy before updating the live sheet.')
        sheet_url = st.text_input('Google Sheet URL or ID', placeholder='https://docs.google.com/spreadsheets/d/...')
        default_key = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'service_account.json')
        has_local_key = os.path.exists(default_key)
        key_upload = None
        if has_local_key:
            st.caption('Using local service_account.json.')
        else:
            key_upload = st.file_uploader('service_account.json (kept in memory only, never saved)', type='json', key='sa_key')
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
                        st.success(f'{t} updated {rep["updated"]} row(s) in "{rep["sheet_tab"]}" ({rep["missing"]} missing).')
                st.caption(f'Saved audit log: {os.path.basename(jp)}')
            except ValueError as e:
                st.error(f'Check your input: {e}')
            except Exception as e:
                st.error(f'Google Sheets update failed ({type(e).__name__}): {e}')
