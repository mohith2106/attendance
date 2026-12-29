(() => {
  const CSRF = document.querySelector('meta[name="csrf-token"]').content;
  const infoTpl = document.getElementById('info-tpl').content;
  document.getElementById('home-info-slot').appendChild(infoTpl.cloneNode(true));
  document.getElementById('about-info-slot').appendChild(infoTpl.cloneNode(true));

  const SUN_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><line x1="12" y1="2" x2="12" y2="5"/><line x1="12" y1="19" x2="12" y2="22"/><line x1="2" y1="12" x2="5" y2="12"/><line x1="19" y1="12" x2="22" y2="12"/><line x1="4.9" y1="4.9" x2="7" y2="7"/><line x1="17" y1="17" x2="19.1" y2="19.1"/><line x1="4.9" y1="19.1" x2="7" y2="17"/><line x1="17" y1="7" x2="19.1" y2="4.9"/></svg>';
  const MOON_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';

  // Safe HTML escaping for all dynamic strings
  function esc(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // Theme (follows device by default; persists manual toggle)
  const themeBtn = document.getElementById('btn-theme');
  const themeIcon = document.getElementById('theme-icon');
  const themeLabel = document.getElementById('theme-label');
  const mqDark = window.matchMedia('(prefers-color-scheme: dark)');

  function currentIsDark() {
    const attr = document.documentElement.getAttribute('data-theme');
    return attr === 'dark' || (!attr && mqDark.matches);
  }
  function applyTheme(t) {
    if (t === 'dark' || t === 'light') {
      document.documentElement.setAttribute('data-theme', t);
      localStorage.setItem('la_theme', t);
    } else {
      document.documentElement.removeAttribute('data-theme');
    }
    const dk = currentIsDark();
    themeIcon.innerHTML = dk ? SUN_SVG : MOON_SVG;
    themeLabel.textContent = dk ? 'Light' : 'Dark';
  }
  applyTheme(localStorage.getItem('la_theme') || '');
  mqDark.addEventListener('change', () => {
    if (!document.documentElement.getAttribute('data-theme')) applyTheme('');
  });
  themeBtn.addEventListener('click', () => applyTheme(currentIsDark() ? 'light' : 'dark'));

  // Modals (Phone upload, History, About & zoom lightbox)
  const phoneDlg = document.getElementById('phone-dialog');
  let phonePollTimer = null;
  let lastPhoneCount = 0;
  document.getElementById('btn-phone-upload').addEventListener('click', openPhoneDialog);
  document.getElementById('btn-close-phone').addEventListener('click', closePhoneDialog);
  phoneDlg.addEventListener('close', () => {
    if (phonePollTimer) { clearInterval(phonePollTimer); phonePollTimer = null; }
  });

  const historyDlg = document.getElementById('history-dialog');
  document.getElementById('btn-history').addEventListener('click', openHistory);
  document.getElementById('btn-close-history').addEventListener('click', () => historyDlg.close());

  const aboutDlg = document.getElementById('about-dialog');
  document.getElementById('btn-about').addEventListener('click', () => aboutDlg.showModal());
  document.getElementById('btn-close-about').addEventListener('click', () => aboutDlg.close());

  const lightbox = document.getElementById('lightbox');
  const lightboxImg = document.getElementById('lightbox-img');
  const lightboxTitle = document.getElementById('lightbox-title');
  function openLightbox(src, title) {
    if (!src) return;
    lightboxImg.src = src;
    lightboxTitle.textContent = title || 'Preview';
    lightbox.showModal();
  }
  document.getElementById('btn-close-lightbox').addEventListener('click', () => lightbox.close());
  lightbox.addEventListener('click', e => {
    if (e.target === lightbox) lightbox.close();
  });

  async function openHistory() {
    const body = document.getElementById('history-body');
    body.innerHTML = '<p class="muted">Loading history...</p>';
    historyDlg.showModal();
    try {
      const res = await fetch('/api/history');
      const data = await res.json();
      const list = data.history || [];
      if (!list.length) {
        body.innerHTML = '<p class="muted">No saved history yet. Downloaded attendance sheets appear here.</p>';
        return;
      }
      body.innerHTML = `<table class="data-tbl"><thead><tr><th>Date</th><th>Student list</th><th>Checked by</th><th>Status / Results</th><th>Changed</th></tr></thead><tbody>` +
        list.map(h => {
          const tabEntries = Object.entries(h.tabs || {});
          const tabsStr = tabEntries.length
            ? tabEntries.map(([t, s]) => `${t}: ${s.P ?? 0} P, ${s.A ?? 0} A${s.CHECK ? `, ${s.CHECK} check` : ''}`).join(' · ')
            : (h.target === 'archived' ? (h.note || 'Archived (no scans)') : '—');
          const statusPrefix = h.target === 'archived' ? 'Archived · ' : '';
          const when = String(h.saved_at || '').replace('T', ' ');
          const rev = h.reviewer || (h.target === 'archived' ? '—' : '');
          return `<tr><td>${esc(when)}</td><td>${esc(h.workbook)}</td><td>${esc(rev)}</td><td>${esc(statusPrefix + tabsStr)}</td><td>${esc(h.overrides)}</td></tr>`;
        }).join('') + `</tbody></table>`;
    } catch {
      body.innerHTML = '<p class="msg-err">Could not load history.</p>';
    }
  }

  // Default exam date (e.g., 25 Dec 2026)
  const dateInput = document.getElementById('exam-date');
  if (dateInput && !dateInput.value) {
    dateInput.value = new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  }

  async function copyText(text, statusEl, okMsg) {
    try {
      await navigator.clipboard.writeText(text);
      if (statusEl) { statusEl.className = 'msg-ok'; statusEl.textContent = okMsg; }
    } catch {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
      if (statusEl) { statusEl.className = 'msg-ok'; statusEl.textContent = okMsg; }
    }
  }

  // Auto-save active session (debounced so keypresses stay instant)
  let autosaveTimer = null;
  let autosaveLabel = '';
  function scheduleAutosave(changedUids = null) {
    if (!state.rosterLoaded) return;
    if (autosaveTimer) clearTimeout(autosaveTimer);
    autosaveTimer = setTimeout(async () => {
      const decisions = {};
      if (changedUids) {
        for (const r of state.rows) if (changedUids.has(r.uid)) decisions[r.uid] = r.final;
      } else {
        for (const r of state.rows) decisions[r.uid] = r.final;
      }
      try {
        const res = await fetch('/api/autosave/decisions', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
          body: JSON.stringify({
            decisions,
            reviewer: document.getElementById('reviewer-name').value.trim(),
            exam_date: document.getElementById('exam-date').value.trim(),
            subject: document.getElementById('session-subject').value.trim(),
            room: document.getElementById('session-room').value.trim(),
            walk_ins: document.getElementById('walk-ins').value.trim(),
            blank_as_check: document.getElementById('blank-check').checked,
          }),
        });
        if (res.ok) {
          autosaveLabel = 'Auto-saved';
          const el = document.getElementById('autosave-ind');
          if (el) el.textContent = autosaveLabel;
        }
      } catch {}
    }, 250);
  }

  function applyRosterMeta(data) {
    state.rosterLoaded = true;
    state.tabs = data.tabs || [];
    const ab = document.getElementById('autosave-banner');
    if (ab) ab.hidden = true;
    document.getElementById('roster-chips').innerHTML = state.tabs
      .map(t => `<span class="chip">${esc(t.name)}: ${esc(t.count)}</span>`).join('');
    document.getElementById('print-tab').innerHTML = state.tabs
      .map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('');
    document.getElementById('me-tab').innerHTML = state.tabs
      .map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('');
    document.getElementById('tab-filter').innerHTML = '<option value="">All batches</option>' +
      state.tabs.map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('');
    updatePrintLink();
    const s = data.sanity || {};
    const notes = [];
    if (s.duplicate_count) notes.push(`${s.duplicate_count} duplicate roll number(s)`);
    if (s.prefilled) notes.push(`${s.prefilled} already-filled Signature cell(s)`);
    if (s.missing_names) notes.push(`${s.missing_names} row(s) missing a name`);
    if (s.uncached_formulas) notes.push(`${s.uncached_formulas} row(s) with uncalculated Roll No formulas (open and re-save in Excel first)`);
    if (s.skipped_tabs?.length) notes.push(`skipped tabs: ${s.skipped_tabs.join(', ')}`);
    const sb = document.getElementById('sanity-box');
    sb.hidden = notes.length === 0;
    sb.textContent = notes.length ? `Workbook check: ${notes.join(' · ')}.` : '';
    renderSavedSessions(data.saved_sessions);
    document.getElementById('roster-info').hidden = false;
  }

  async function checkAutosaveOnLoad() {
    const banner = document.getElementById('autosave-banner');
    const txt = document.getElementById('autosave-text');
    try {
      const res = await fetch('/api/state');
      const data = await res.json();
      if (data.autosave && data.autosave.workbook) {
        const a = data.autosave;
        const detail = a.row_count > 0
          ? `${a.row_count} scanned row${a.row_count === 1 ? '' : 's'}`
          : 'roster only (no scans yet)';
        txt.innerHTML = `<strong>Unfinished session:</strong> ${esc(a.workbook)} &middot; ${esc(detail)} &middot; saved ${esc(a.saved_at)}`;
        banner.hidden = false;
      } else {
        txt.textContent = '';
        banner.hidden = true;
      }
      lastPhoneCount = data.phone_received || 0;
    } catch {
      txt.textContent = '';
      banner.hidden = true;
    }
  }
  checkAutosaveOnLoad();

  const btnResume = document.getElementById('btn-autosave-resume');
  const btnClear = document.getElementById('btn-autosave-clear');

  btnResume.addEventListener('click', async () => {
    btnResume.disabled = true;
    btnClear.disabled = true;
    try {
      const res = await fetch('/api/autosave/resume', { method: 'POST', headers: { 'X-CSRF-Token': CSRF } });
      const data = await res.json();
      document.getElementById('autosave-text').textContent = '';
      document.getElementById('autosave-banner').hidden = true;
      if (!res.ok) {
        setMsg(document.getElementById('roster-msg'), data.error || 'No previous session found.', 'warn');
        showStep(1);
        return;
      }
      applyRosterMeta(data);
      if (data.reviewer) document.getElementById('reviewer-name').value = data.reviewer;
      if (data.exam_date) document.getElementById('exam-date').value = data.exam_date;
      if (data.subject) document.getElementById('session-subject').value = data.subject;
      if (data.room) document.getElementById('session-room').value = data.room;
      if (data.walk_ins) document.getElementById('walk-ins').value = data.walk_ins;
      document.getElementById('blank-check').checked = Boolean(data.blank_as_check);
      setMsg(document.getElementById('roster-msg'), `Resumed · ${data.workbook}`, 'ok');
      applyServerPayload(data);
      if (state.rows.length) showStep(3);
      else showStep(2);
    } finally {
      btnResume.disabled = false;
      btnClear.disabled = false;
    }
  });

  btnClear.addEventListener('click', async () => {
    btnResume.disabled = true;
    btnClear.disabled = true;
    try {
      const res = await fetch('/api/autosave/clear', { method: 'POST', headers: { 'X-CSRF-Token': CSRF } });
      const data = await res.json().catch(() => ({}));
      document.getElementById('autosave-text').textContent = '';
      document.getElementById('autosave-banner').hidden = true;
      state.rosterLoaded = false;
      state.rows = [];
      state.pages = [];
      state.tabs = [];
      state.undoStack = [];
      state.overlaps = [];
      state.conflictCount = 0;
      document.getElementById('roster-info').hidden = true;
      document.getElementById('scans-msg').textContent = '';
      document.getElementById('overlap-alert').hidden = true;
      document.getElementById('page-status').innerHTML = '';
      document.getElementById('manual-match-list').innerHTML = '';
      document.getElementById('btn-clear-scans').hidden = true;
      document.getElementById('to-step-3').disabled = true;
      setMsg(
        document.getElementById('roster-msg'),
        data.archived ? 'Previous session moved to History. Ready for a new list.' : 'Ready for a new list.',
        'ok'
      );
      showStep(1);
    } finally {
      btnResume.disabled = false;
      btnClear.disabled = false;
    }
  });

  // Phone upload dialog (opt-in via ./run.sh --phone)
  async function renderPhoneDialog() {
    const body = document.getElementById('phone-body');
    const res = await fetch('/api/phone/info');
    const info = await res.json();
    if (!info.enabled) {
      const cmd = './run.sh --phone';
      body.innerHTML = `<p>By default this app stays strictly on this Mac (<code>127.0.0.1</code>) for privacy.</p>
        <p class="muted">To snap photos straight from your phone over Wi-Fi, stop the current server (<code>Ctrl+C</code>) and start it with:</p>
        <pre class="copy-preview">${esc(cmd)}</pre>
        <div class="inline-row"><button type="button" class="btn-primary btn-sm" id="btn-copy-phone-cmd">Copy command</button><span id="phone-cmd-msg" class="muted"></span></div>
        <p class="muted" style="margin-top:12px;">Phone mode uses a private upload-only token link. Your phone never sees student names, roll numbers, or results.</p>`;
      body.querySelector('#btn-copy-phone-cmd').addEventListener('click', () =>
        copyText(cmd, body.querySelector('#phone-cmd-msg'), 'Copied.'));
      return;
    }
    lastPhoneCount = info.received_count || 0;
    const qrSrc = `/api/phone/qr.svg?t=${Date.now()}`;
    body.innerHTML = `<p>Scan this QR code with your phone camera (same Wi-Fi network) or open the link below. It is upload-only and never shows student data.</p>
      <div style="display:flex;gap:18px;align-items:center;flex-wrap:wrap;margin:12px 0;">
        <div style="background:#FFFFFF;padding:10px;border-radius:10px;border:1px solid var(--border);display:inline-flex;">
          <img src="${qrSrc}" alt="Phone upload QR code" width="180" height="180" style="display:block;" />
        </div>
        <div style="flex:1;min-width:210px;">
          <pre class="copy-preview" style="margin-top:0;">${esc(info.url)}</pre>
          <div class="inline-row">
            <button type="button" class="btn-primary btn-sm" id="btn-copy-phone-url">Copy link</button>
            <button type="button" class="btn-secondary btn-sm" id="btn-rotate-phone">New link (revoke old)</button>
            <span id="phone-url-msg" class="muted"></span>
          </div>
          <p class="muted" id="phone-rx-count" style="margin-top:10px;">Photos received from phone: ${esc(info.received_count || 0)}</p>
        </div>
      </div>`;
    body.querySelector('#btn-copy-phone-url').addEventListener('click', () =>
      copyText(info.url, body.querySelector('#phone-url-msg'), 'Copied.'));
    body.querySelector('#btn-rotate-phone').addEventListener('click', async () => {
      const rr = await fetch('/api/phone/rotate', { method: 'POST', headers: { 'X-CSRF-Token': CSRF } });
      if (rr.ok) renderPhoneDialog();
    });
    if (phonePollTimer) clearInterval(phonePollTimer);
    phonePollTimer = setInterval(async () => {
      if (!phoneDlg.open) return;
      try {
        const pr = await fetch('/api/phone/info');
        const pi = await pr.json();
        const cntEl = document.getElementById('phone-rx-count');
        if (cntEl) cntEl.textContent = `Photos received from phone: ${pi.received_count || 0}`;
        if ((pi.received_count || 0) > lastPhoneCount) {
          lastPhoneCount = pi.received_count || 0;
          const sr = await fetch('/api/state');
          if (sr.ok) applyServerPayload(await sr.json());
        }
      } catch {}
    }, 2500);
  }
  function openPhoneDialog() {
    phoneDlg.showModal();
    renderPhoneDialog();
  }
  function closePhoneDialog() {
    phoneDlg.close();
  }

  // App state
  const state = {
    step: 0,
    rosterLoaded: false,
    rows: [],
    tabs: [],
    pages: [],
    manualPages: [],
    manualStudents: {},
    activeId: null,
    hasErrors: false,
    hasManual: false,
    conflictCount: 0,
    overlaps: [],
    undoStack: [],
    rowNodes: new Map(),
    replaceUploadId: '',
    gsPreviewReady: false,
    hasLocalKey: document.getElementById('gs-details').dataset.localKey === '1',
  };

  function setMsg(el, text, kind = '') {
    el.className = kind ? `msg-slot msg-${kind}` : 'msg-slot muted';
    el.textContent = text;
  }

  function showStep(n) {
    if (n > 1 && !state.rosterLoaded) return;
    if (n === 3 && !state.rows.length) return;
    if (n === 4 && (state.hasErrors || state.hasManual || state.rows.some(r => r.final === null))) return;
    state.step = n;
    document.getElementById('view-home').hidden = n !== 0;
    document.getElementById('view-app').hidden = n === 0;
    for (let i = 1; i <= 4; i++) {
      document.getElementById(`step-${i}`).hidden = i !== n;
      const el = document.querySelector(`.step[data-step="${i}"]`);
      el.classList.toggle('active', i === n);
      el.classList.toggle('done', i < n);
      const canClick = i === 1 || (i === 2 && state.rosterLoaded) || (i === 3 && state.rows.length > 0) ||
        (i === 4 && state.rows.length > 0 && !state.hasErrors && !state.hasManual && !state.rows.some(r => r.final === null));
      el.disabled = !canClick;
    }
    if (n === 4) renderSummary();
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  document.querySelectorAll('.step').forEach(btn => {
    btn.addEventListener('click', () => showStep(Number(btn.dataset.step)));
  });
  document.getElementById('btn-start').addEventListener('click', () => showStep(1));
  document.getElementById('btn-how')?.addEventListener('click', e => {
    e.preventDefault();
    document.getElementById('home-info-slot')?.scrollIntoView({ behavior: 'smooth' });
  });

  // Subtle cursor-tracked 3D tilt for the hero stacked-sheet graphic
  const heroStage = document.getElementById('hero-stage');
  if (heroStage && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    heroStage.addEventListener('pointermove', e => {
      const r = heroStage.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width - 0.5;
      const py = (e.clientY - r.top) / r.height - 0.5;
      heroStage.style.transform = `perspective(1100px) rotateY(${(px * 8).toFixed(2)}deg) rotateX(${(-py * 8).toFixed(2)}deg)`;
    });
    heroStage.addEventListener('pointerleave', () => {
      heroStage.style.transform = '';
    });
  }
  document.getElementById('nav-home').addEventListener('click', e => { e.preventDefault(); showStep(0); });
  document.getElementById('back-to-1').addEventListener('click', () => showStep(1));
  document.getElementById('back-to-2').addEventListener('click', () => showStep(2));
  document.getElementById('back-to-3').addEventListener('click', () => showStep(3));
  document.getElementById('to-step-2').addEventListener('click', () => showStep(2));
  document.getElementById('to-step-3').addEventListener('click', () => showStep(3));
  document.getElementById('to-step-4').addEventListener('click', () => showStep(4));

  // Drag & drop helper
  function wireDropzone(zoneEl, inputEl, onFiles) {
    zoneEl.addEventListener('dragover', e => {
      e.preventDefault();
      zoneEl.classList.add('drag-over');
    });
    zoneEl.addEventListener('dragleave', () => zoneEl.classList.remove('drag-over'));
    zoneEl.addEventListener('drop', e => {
      e.preventDefault();
      zoneEl.classList.remove('drag-over');
      if (e.dataTransfer?.files?.length) onFiles(Array.from(e.dataTransfer.files));
    });
    inputEl.addEventListener('change', () => {
      if (inputEl.files?.length) onFiles(Array.from(inputEl.files));
      inputEl.value = '';
    });
  }

  // Printable PDF & Excel template links
  function updatePrintLink() {
    const tab = document.getElementById('print-tab').value;
    const paper = document.getElementById('print-paper').value;
    document.getElementById('print-link').href = `/api/printable/${encodeURIComponent(tab)}?paper=${encodeURIComponent(paper)}`;
    document.getElementById('print-xlsx-link').href = `/api/printable-xlsx/${encodeURIComponent(tab)}?paper=${encodeURIComponent(paper)}`;
    document.getElementById('print-all-link').href = `/api/printable-all?paper=${encodeURIComponent(paper)}`;
    document.getElementById('print-xlsx-all-link').href = `/api/printable-xlsx-all?paper=${encodeURIComponent(paper)}`;
  }
  document.getElementById('print-tab').addEventListener('change', updatePrintLink);
  document.getElementById('print-paper').addEventListener('change', updatePrintLink);

  function renderSavedSessions(sessions) {
    const box = document.getElementById('saved-sessions-box');
    const sel = document.getElementById('session-select');
    if (!sessions || !sessions.length) {
      box.hidden = true;
      sel.innerHTML = '';
      return;
    }
    box.hidden = false;
    sel.innerHTML = sessions.map(s =>
      `<option value="${esc(s.filename)}">${esc(s.saved_at || s.filename)} — ${esc(s.count)} rows${s.reviewer ? ` (${esc(s.reviewer)})` : ''}</option>`
    ).join('');
  }

  // Step 1: Upload roster
  async function handleRosterFile(files) {
    const f = files[0];
    if (!f) return;
    const msg = document.getElementById('roster-msg');
    setMsg(msg, 'Reading workbook...');
    const fd = new FormData();
    fd.append('roster', f);
    let res, data;
    try {
      res = await fetch('/api/roster', { method: 'POST', headers: { 'X-CSRF-Token': CSRF }, body: fd });
      data = await res.json();
    } catch {
      setMsg(msg, 'Could not reach the local server. Check that the app is still running.', 'err');
      return;
    }
    if (!res.ok) {
      setMsg(msg, data.error || 'Could not read workbook.', 'err');
      return;
    }
    state.rows = [];
    state.pages = [];
    state.undoStack = [];
    state.gsPreviewReady = false;
    document.getElementById('autosave-text').textContent = '';
    document.getElementById('autosave-banner').hidden = true;
    const nGroups = (data.tabs || []).length;
    setMsg(msg, `Roster ready · ${data.total} students · ${nGroups} group${nGroups === 1 ? '' : 's'}`, 'ok');
    applyRosterMeta(data);
    document.getElementById('page-status').innerHTML = '';
    document.getElementById('manual-match-list').innerHTML = '';
    document.getElementById('btn-clear-scans').hidden = true;
    document.getElementById('to-step-3').disabled = true;
    showStep(1);
  }
  wireDropzone(document.getElementById('roster-drop'), document.getElementById('roster-input'), handleRosterFile);

  document.getElementById('btn-load-session').addEventListener('click', async () => {
    const fn = document.getElementById('session-select').value;
    const smsg = document.getElementById('session-msg');
    if (!fn) return;
    setMsg(smsg, 'Loading saved session...');
    const res = await fetch('/api/session/load', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: JSON.stringify({ filename: fn }),
    });
    const data = await res.json();
    if (!res.ok) {
      setMsg(smsg, data.error || 'Could not load session.', 'err');
      return;
    }
    if (data.loaded_reviewer && !document.getElementById('reviewer-name').value.trim()) {
      document.getElementById('reviewer-name').value = data.loaded_reviewer;
    }
    applyServerPayload(data);
    setMsg(smsg, `Loaded ${data.loaded_count} saved decision(s).`, 'ok');
    if (state.rows.length) showStep(3);
  });

  // Step 2: Upload scans one-by-one for real progress + incremental add/remove/replace
  async function handleScanFiles(files, replaceId = '') {
    if (!files.length) return;
    const msg = document.getElementById('scans-msg');
    const progWrap = document.getElementById('read-progress');
    const progText = document.getElementById('read-progress-text');
    const progFill = document.getElementById('read-progress-fill');
    const blankCheck = document.getElementById('blank-check').checked;

    progWrap.hidden = false;
    setMsg(msg, '');
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      progText.textContent = `Reading ${i + 1} of ${files.length}: ${f.name}...`;
      progFill.style.width = `${Math.round(((i) / files.length) * 100)}%`;
      const fd = new FormData();
      fd.append('scans', f);
      fd.append('append', '1');
      fd.append('defer_state', i < files.length - 1 ? '1' : '0');
      if (replaceId && i === 0) fd.append('replace_id', replaceId);
      if (blankCheck) fd.append('blank_as_check', '1');
      let res, data;
      try {
        res = await fetch('/api/scans', { method: 'POST', headers: { 'X-CSRF-Token': CSRF }, body: fd });
        data = await res.json();
      } catch {
        setMsg(msg, `Lost connection while reading ${f.name}.`, 'err');
        progWrap.hidden = true;
        return;
      }
      if (!res.ok) {
        setMsg(msg, data.error || `Could not read ${f.name}.`, 'err');
        progWrap.hidden = true;
        return;
      }
      if (i === files.length - 1) applyServerPayload(data);
    }
    progFill.style.width = '100%';
    progText.textContent = `Done reading ${files.length} file(s).`;
    setTimeout(() => { progWrap.hidden = true; }, 600);

    if (state.hasErrors || state.hasManual) {
      setMsg(msg, 'Some pages need your attention below before moving to Summary.', 'err');
    } else if (state.conflictCount > 0) {
      setMsg(msg, `Conflict found: ${state.conflictCount} student(s) have different marks across files. Remove the wrong file below, or check them in Step 3.`, 'err');
    } else if (state.overlaps.length > 0) {
      setMsg(msg, 'Duplicate copy detected below. Remove one copy before continuing.', 'warn');
    } else if (state.rows.length) {
      setMsg(msg, `Read ${state.rows.length} unique student row(s).`, 'ok');
    } else {
      setMsg(msg, 'No rows were read. Check the messages below and retake those pages.', 'err');
    }
  }

  wireDropzone(document.getElementById('scans-drop'), document.getElementById('scans-input'), files => handleScanFiles(files));
  document.getElementById('replace-input').addEventListener('change', e => {
    const f = e.target.files[0];
    const rid = state.replaceUploadId;
    state.replaceUploadId = '';
    e.target.value = '';
    if (f && rid) handleScanFiles([f], rid);
  });

  document.getElementById('btn-clear-scans').addEventListener('click', async () => {
    const res = await fetch('/api/scans/clear', { method: 'POST', headers: { 'X-CSRF-Token': CSRF } });
    const data = await res.json();
    if (res.ok) {
      state.undoStack = [];
      applyServerPayload(data);
      setMsg(document.getElementById('scans-msg'), 'Cleared all uploaded photos.');
    }
  });

  function renderPageStatus() {
    const wrap = document.getElementById('page-status');
    const ovBox = document.getElementById('overlap-alert');
    document.getElementById('btn-clear-scans').hidden = state.pages.length === 0;

    // Show unmistakable overlap / conflict warning right above file cards
    const ovLines = [];
    for (const ov of (state.overlaps || [])) {
      if (ov.disagree > 0) {
        ovLines.push(
          `<div><strong>Conflict between files:</strong> ${esc(ov.a_name)} (${esc(ov.a_p)} P, ${esc(ov.a_a)} A) and ` +
          `${esc(ov.b_name)} (${esc(ov.b_p)} P, ${esc(ov.b_a)} A) share ${esc(ov.shared)} student(s) — ` +
          `<strong>${esc(ov.disagree)} disagree</strong> (${esc(ov.agree)} agree). Remove the wrong file below, or check every flagged row in Step 3.</div>`
        );
      } else {
        ovLines.push(
          `<div><strong>Duplicate file:</strong> ${esc(ov.a_name)} and ${esc(ov.b_name)} have the exact same ` +
          `${esc(ov.shared)} student(s) and marks (${esc(ov.a_p)} P, ${esc(ov.a_a)} A). Remove one copy.</div>`
        );
      }
    }
    for (const p of state.pages) {
      if (p.stats?.internal_conflicts > 0) {
        ovLines.push(
          `<div><strong>Conflict inside ${esc(p.name)}:</strong> ${esc(p.stats.internal_conflicts)} student(s) appear twice with different marks. Check every flagged row in Step 3.</div>`
        );
      }
    }
    ovBox.hidden = ovLines.length === 0;
    ovBox.innerHTML = ovLines.join('');

    wrap.innerHTML = state.pages.map(p => {
      const qWarns = p.quality_warnings || [];
      const cls = !p.ok ? (p.needs_manual ? 'warn' : 'bad') : p.has_conflict ? 'bad' : (p.has_duplicate || qWarns.length) ? 'warn' : 'ok';
      const badge = p.has_conflict
        ? '<span class="tag t-bad" style="margin-right:6px;">Conflict</span>'
        : p.has_duplicate
          ? '<span class="tag t-warn" style="margin-right:6px;">Duplicate</span>'
          : qWarns.length
            ? '<span class="tag t-warn" style="margin-right:6px;">Check photo</span>'
            : '';
      const qwHtml = qWarns.map(w => `<div class="meta c-warn" style="margin-top:3px;">${esc(w)}</div>`).join('');
      return `<div class="page-item ${cls}">
        <div class="page-info">${badge}<strong>${esc(p.name)}:</strong> ${esc(p.message)}${qwHtml}</div>
        <div class="page-actions">
          <button type="button" class="btn-secondary btn-sm" data-replace="${esc(p.upload_id)}">Replace</button>
          <button type="button" class="btn-secondary btn-sm btn-danger" data-remove="${esc(p.upload_id)}">Remove</button>
        </div>
      </div>`;
    }).join('');

    wrap.querySelectorAll('[data-replace]').forEach(b => {
      b.addEventListener('click', () => {
        state.replaceUploadId = b.dataset.replace;
        document.getElementById('replace-input').click();
      });
    });
    wrap.querySelectorAll('[data-remove]').forEach(b => {
      b.addEventListener('click', async () => {
        const res = await fetch(`/api/scans/${encodeURIComponent(b.dataset.remove)}`, {
          method: 'DELETE', headers: { 'X-CSRF-Token': CSRF },
        });
        const data = await res.json();
        if (res.ok) applyServerPayload(data);
      });
    });

    // Manual match fallback cards
    const mm = document.getElementById('manual-match-list');
    mm.innerHTML = state.manualPages.map(mp => {
      const tabOpts = state.tabs.map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('');
      return `<div class="manual-card" data-up="${esc(mp.upload_id)}" data-pg="${esc(mp.page_id)}">
        <div><strong>Match manually: ${esc(mp.name)}</strong> (${esc(mp.row_count)} rows detected)</div>
        <div class="inline-row">
          <select class="sel mm-tab" aria-label="Batch tab">${tabOpts}</select>
          <select class="sel mm-start" aria-label="First student on page"></select>
          <button type="button" class="btn-primary btn-sm mm-go">Match page</button>
        </div>
        ${mp.preview_url ? `<img src="${esc(mp.preview_url)}" alt="Unmatched page ${esc(mp.name)}" data-zoom-title="${esc(mp.name)}" />` : ''}
      </div>`;
    }).join('');

    mm.querySelectorAll('.manual-card').forEach(card => {
      const tabSel = card.querySelector('.mm-tab');
      const startSel = card.querySelector('.mm-start');
      function fillStudents() {
        const list = state.manualStudents[tabSel.value] || [];
        startSel.innerHTML = list.map(s => `<option value="${esc(s.idx)}">${esc(s.sl)} · ${esc(s.roll)} · ${esc(s.name)}</option>`).join('');
      }
      fillStudents();
      tabSel.addEventListener('change', fillStudents);
      card.querySelector('img')?.addEventListener('click', ev => openLightbox(ev.target.src, ev.target.dataset.zoomTitle));
      card.querySelector('.mm-go').addEventListener('click', async () => {
        const res = await fetch('/api/match-page', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
          body: JSON.stringify({
            upload_id: card.dataset.up,
            page_id: card.dataset.pg,
            tab: tabSel.value,
            start_idx: Number(startSel.value),
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          setMsg(document.getElementById('scans-msg'), data.error || 'Manual match failed.', 'err');
          return;
        }
        applyServerPayload(data);
        setMsg(document.getElementById('scans-msg'), 'Matched page successfully.', 'ok');
      });
    });
  }

  function applyServerPayload(data) {
    state.rows = data.rows || [];
    state.pages = data.pages || [];
    state.manualPages = data.manual_pages || [];
    state.manualStudents = data.manual_students || {};
    state.hasErrors = Boolean(data.has_errors);
    state.hasManual = Boolean(data.has_manual);
    state.conflictCount = Number(data.conflict_count || 0);
    state.overlaps = data.overlaps || [];
    state.gsPreviewReady = false;
    document.getElementById('btn-gs-sync').disabled = true;
    if (data.tabs?.length) state.tabs = data.tabs;

    if (!state.rows.some(r => r.id === state.activeId)) {
      const firstNull = state.rows.find(r => r.final === null);
      state.activeId = firstNull ? firstNull.id : (state.rows[0]?.id ?? null);
    }

    renderPageStatus();
    document.getElementById('to-step-3').disabled = state.rows.length === 0;

    // Sheet previews (click to zoom)
    const prevWrap = document.getElementById('preview-list');
    prevWrap.innerHTML = (data.previews || []).map(p =>
      `<figure class="preview-fig"><figcaption class="muted">${esc(p.label)}</figcaption><img src="${esc(p.url)}" alt="${esc(p.label)}" data-zoom-title="${esc(p.label)}" loading="lazy" decoding="async" /></figure>`
    ).join('');
    prevWrap.querySelectorAll('img').forEach(img => {
      img.addEventListener('click', () => openLightbox(img.src, img.dataset.zoomTitle));
    });

    // Missing students
    const md = document.getElementById('missing-details');
    md.hidden = !data.missing_count;
    document.getElementById('missing-sum').textContent = `Not in uploaded photos (${data.missing_count} students)`;
    document.getElementById('missing-list').innerHTML = (data.missing || []).length
      ? `<table class="data-tbl"><thead><tr><th>Batch</th><th>Sl No</th><th>Roll No.</th><th>Name</th></tr></thead><tbody>` +
        data.missing.map(m => `<tr><td>${esc(m.tab)}</td><td>${esc(m.sl)}</td><td>${esc(m.roll)}</td><td>${esc(m.name)}</td></tr>`).join('') +
        `</tbody></table>`
      : '';

    const alertEl = document.getElementById('review-alert');
    const notes = [];
    if (state.conflictCount > 0) {
      notes.push(`${state.conflictCount} student(s) have conflicting marks across pages/files — nothing is pre-selected for them.`);
    }
    if (data.duplicate_skipped) notes.push(`Skipped ${data.duplicate_skipped} repeated row(s) with identical marks.`);
    if (state.hasErrors) notes.push('Some uploaded pages could not be read. Fix or remove them in Step 2.');
    if (state.hasManual) notes.push('Some pages need manual matching in Step 2.');
    alertEl.hidden = notes.length === 0;
    alertEl.textContent = notes.join(' ');

    buildReviewLists();
    updateCountersAndButtons();
    if (state.step === 4 && (state.hasErrors || state.hasManual || state.rows.some(r => r.final === null))) {
      showStep(3);
    }
  }

  // Step 3: Build DOM once, update rows incrementally (zero flicker!)
  function statusTagInfo(r) {
    if (r.final === null) {
      if (r.conflict_detail) return { cls: 't-bad', text: `Conflict (${r.conflict_detail})` };
      const plainWhy = String(r.why || '').includes('conflict') ? 'two pages disagree — pick P or A' : r.why;
      return { cls: 't-warn', text: plainWhy === 'two pages disagree' ? 'Two pages disagree — pick P or A' : `Check: ${plainWhy}` };
    }
    if (r.final === 'A') return { cls: 't-bad', text: r.auto !== 'A' && r.auto !== null ? 'Absent (changed)' : 'Absent' };
    return { cls: 't-ok', text: r.auto !== 'P' && r.auto !== null ? 'Present (changed)' : 'Present' };
  }

  function createRowEl(r) {
    const el = document.createElement('div');
    el.className = 'rrow';
    el.dataset.id = String(r.id);

    const cropsHtml = r.crop
      ? `<img class="crop-main" src="${esc(r.crop)}" alt="Row ${esc(r.roll)}" loading="lazy" decoding="async" /><img class="crop-zoom" src="${esc(r.zoom)}" alt="Zoomed P and A boxes for ${esc(r.roll)}" loading="lazy" decoding="async" />`
      : `<span class="muted">From saved session (no image crop).</span>`;

    el.innerHTML = `
      <div class="roll-box"><div class="roll">${esc(r.roll)}</div><div class="meta">${esc(r.tab)} &middot; #${esc(r.sl)}</div></div>
      <div class="name-box"><div class="rname">${esc(r.name)}</div><span class="tag"></span></div>
      <div class="crops">${cropsHtml}</div>
      <div class="btn-pair">
        <button type="button" class="mark-btn" data-m="P">P</button>
        <button type="button" class="mark-btn" data-m="A">A</button>
      </div>`;

    el.addEventListener('click', ev => {
      const img = ev.target.closest('img');
      if (img) {
        ev.stopPropagation();
        openLightbox(img.src, `${r.roll} — ${r.name}`);
        return;
      }
      setActive(r.id, false);
      const b = ev.target.closest('.mark-btn');
      if (b) setMark(r.id, b.dataset.m, true);
    });
    updateRowEl(el, r);
    return el;
  }

  function updateRowEl(el, r) {
    el.classList.toggle('active', r.id === state.activeId);
    el.classList.toggle('is-check', r.final === null);
    const tag = el.querySelector('.tag');
    const ti = statusTagInfo(r);
    tag.className = `tag ${ti.cls}`;
    tag.textContent = ti.text;
    el.querySelector('[data-m="P"]').classList.toggle('sel-p', r.final === 'P');
    el.querySelector('[data-m="A"]').classList.toggle('sel-a', r.final === 'A');
  }

  function matchesFilter(r) {
    const q = document.getElementById('row-search').value.trim().toLowerCase();
    const tf = document.getElementById('tab-filter').value;
    if (tf && r.tab !== tf) return false;
    if (q && !`${r.sl} ${r.roll} ${r.name} ${r.tab}`.toLowerCase().includes(q)) return false;
    return true;
  }

  function buildReviewLists() {
    state.rowNodes.clear();
    const lCheck = document.getElementById('list-check');
    const lAbs = document.getElementById('list-absent');
    const lPres = document.getElementById('list-present');
    lCheck.innerHTML = '';
    lAbs.innerHTML = '';
    lPres.innerHTML = '';

    let cCnt = 0, aCnt = 0, pCnt = 0;
    for (const r of state.rows) {
      if (r.group !== 'check' && !matchesFilter(r)) continue;
      const node = createRowEl(r);
      state.rowNodes.set(r.id, node);
      if (r.group === 'check') { lCheck.appendChild(node); cCnt++; }
      else if (r.group === 'absent') { lAbs.appendChild(node); aCnt++; }
      else { lPres.appendChild(node); pCnt++; }
    }
    if (!cCnt) lCheck.innerHTML = '<p class="muted">No doubtful rows.</p>';
    if (!aCnt) lAbs.innerHTML = '<p class="muted">No absent rows match this filter.</p>';
    if (!pCnt) lPres.innerHTML = '<p class="muted">No present rows match this filter.</p>';
    document.getElementById('absent-head').textContent = `Absent (${aCnt} shown)`;
    document.getElementById('present-sum').textContent = `Present (${pCnt} shown)`;
  }

  function visibleIds() {
    const ids = [];
    for (const r of state.rows) {
      if (!state.rowNodes.has(r.id)) continue;
      if (r.group === 'present' && !document.getElementById('present-details').open) continue;
      ids.push(r.id);
    }
    return ids;
  }

  function setActive(id, scroll = true) {
    if (state.activeId === id) return;
    const prevId = state.activeId;
    state.activeId = id;
    if (prevId !== null && state.rowNodes.has(prevId)) {
      const pr = state.rows.find(x => x.id === prevId);
      if (pr) updateRowEl(state.rowNodes.get(prevId), pr);
    }
    if (id !== null && state.rowNodes.has(id)) {
      const cr = state.rows.find(x => x.id === id);
      const node = state.rowNodes.get(id);
      if (cr) updateRowEl(node, cr);
      if (scroll) node.scrollIntoView({ block: 'nearest' });
    }
  }

  function clearPaperConfirmIfTicked() {
    const cb = document.getElementById('paper-ok');
    if (cb.checked) {
      cb.checked = false;
      document.getElementById('confirm-reset-note').hidden = false;
    }
    state.gsPreviewReady = false;
    document.getElementById('btn-gs-sync').disabled = true;
  }

  function setMark(id, mark, advance) {
    const r = state.rows.find(x => x.id === id);
    if (!r || r.final === mark) {
      if (advance) advanceFrom(id);
      return;
    }
    state.undoStack.push([{ id: r.id, prev: r.final }]);
    r.final = mark;
    clearPaperConfirmIfTicked();
    const node = state.rowNodes.get(r.id);
    if (node) updateRowEl(node, r);
    updateCountersAndButtons();
    scheduleAutosave(new Set([r.uid]));
    if (advance) advanceFrom(id);
  }

  function advanceFrom(id) {
    const nextNull = state.rows.find(x => x.final === null);
    if (nextNull) {
      setActive(nextNull.id, true);
      return;
    }
    const ids = visibleIds();
    const pos = ids.indexOf(id);
    if (pos >= 0 && pos < ids.length - 1) setActive(ids[pos + 1], true);
  }

  function undoLast() {
    const batch = state.undoStack.pop();
    if (!batch) return;
    for (const entry of batch) {
      const r = state.rows.find(x => x.id === entry.id);
      if (!r) continue;
      r.final = entry.prev;
      const node = state.rowNodes.get(r.id);
      if (node) updateRowEl(node, r);
    }
    clearPaperConfirmIfTicked();
    updateCountersAndButtons();
    scheduleAutosave();
    setMsg(document.getElementById('review-msg'), `Undid change to ${batch.length} row(s).`, 'ok');
  }

  function updateCountersAndButtons() {
    const p = state.rows.filter(r => r.final === 'P').length;
    const a = state.rows.filter(r => r.final === 'A').length;
    const c = state.rows.filter(r => r.final === null).length;
    const chg = state.rows.filter(r => r.final !== r.auto).length;
    document.getElementById('pin-bar').innerHTML =
      `<span><strong>${state.rows.length - c}</strong> of ${state.rows.length} decided</span>` +
      `<span class="c-warn"><strong>${c}</strong> to check</span>` +
      `<span class="c-bad"><strong>${a}</strong> absent</span>` +
      `<span class="c-ok"><strong>${p}</strong> present</span>` +
      `<span class="muted">${chg} changed</span>` +
      `<span class="muted" id="autosave-ind">${esc(autosaveLabel)}</span>`;
    document.getElementById('absent-head').textContent = `Absent (${a} total)`;
    document.getElementById('present-sum').textContent = `Present (${p} total)`;

    document.getElementById('btn-undo').disabled = state.undoStack.length === 0;
    const btn = document.getElementById('to-step-4');
    const reason = document.getElementById('to-step-4-reason');
    const blocked = c > 0 || state.hasErrors || state.hasManual || !state.rows.length;
    btn.disabled = blocked;
    if (state.hasErrors) reason.textContent = 'Fix or remove unreadable pages in Step 2 first.';
    else if (state.hasManual) reason.textContent = 'Finish matching pages in Step 2 first.';
    else if (c > 0) reason.textContent = `${c} row(s) still to check.`;
    else reason.textContent = 'All rows decided.';

    document.querySelector('.step[data-step="4"]').disabled = blocked;
    updateDownloadState();
  }

  // Filters, bulk mark (never touches doubtful rows), undo, save progress
  document.getElementById('row-search').addEventListener('input', buildReviewLists);
  document.getElementById('tab-filter').addEventListener('change', buildReviewLists);
  document.getElementById('btn-undo').addEventListener('click', undoLast);

  function bulkMarkClean(mark) {
    const targets = state.rows.filter(r => r.group !== 'check' && matchesFilter(r) && r.final !== mark);
    if (!targets.length) {
      setMsg(document.getElementById('review-msg'), `No matching rows need changing to ${mark}.`);
      return;
    }
    state.undoStack.push(targets.map(r => ({ id: r.id, prev: r.final })));
    for (const r of targets) {
      r.final = mark;
      const node = state.rowNodes.get(r.id);
      if (node) updateRowEl(node, r);
    }
    clearPaperConfirmIfTicked();
    updateCountersAndButtons();
    scheduleAutosave();
    setMsg(document.getElementById('review-msg'), `Marked ${targets.length} filtered row(s) as ${mark}. Doubtful rows were left unchanged.`, 'ok');
  }
  document.getElementById('btn-bulk-p').addEventListener('click', () => bulkMarkClean('P'));
  document.getElementById('btn-bulk-a').addEventListener('click', () => bulkMarkClean('A'));

  document.getElementById('btn-save-progress').addEventListener('click', async () => {
    const rmsg = document.getElementById('review-msg');
    const decisions = currentDecisionsMap();
    const res = await fetch('/api/session/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: JSON.stringify({
        reviewer: document.getElementById('reviewer-name').value.trim(),
        decisions,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      setMsg(rmsg, data.error || 'Could not save progress.', 'err');
      return;
    }
    renderSavedSessions(data.sessions);
    setMsg(rmsg, `Saved progress: ${data.saved_file}`, 'ok');
  });

  // Keyboard navigation in Step 3
  document.addEventListener('keydown', e => {
    if (lightbox.open || aboutDlg.open || historyDlg.open || phoneDlg.open) return;
    if (state.step !== 3) return;
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
    const ids = visibleIds();
    const pos = ids.indexOf(state.activeId);
    if (e.key === 'ArrowDown' || e.key === 'j' || e.key === 'J') {
      e.preventDefault();
      if (pos < ids.length - 1) setActive(ids[pos + 1], true);
      else if (pos === -1 && ids.length) setActive(ids[0], true);
    } else if (e.key === 'ArrowUp' || e.key === 'k' || e.key === 'K') {
      e.preventDefault();
      if (pos > 0) setActive(ids[pos - 1], true);
    } else if (e.key === 'p' || e.key === 'P') {
      e.preventDefault();
      if (state.activeId !== null) setMark(state.activeId, 'P', true);
    } else if (e.key === 'a' || e.key === 'A') {
      e.preventDefault();
      if (state.activeId !== null) setMark(state.activeId, 'A', true);
    } else if (e.key === 'n' || e.key === 'N') {
      e.preventDefault();
      const nextNull = state.rows.find(x => x.final === null);
      if (nextNull) setActive(nextNull.id, true);
    } else if (e.key === 'z' || e.key === 'Z') {
      e.preventDefault();
      undoLast();
    }
  });

  // Step 4: Summary, per-batch table, overrides list, export, and Google Sheets dry-run
  function currentDecisionsMap() {
    const m = {};
    for (const r of state.rows) m[r.uid] = r.final;
    return m;
  }

  function buildAbsenteeMessage() {
    const dt = (document.getElementById('exam-date')?.value || '').trim();
    const subj = (document.getElementById('session-subject')?.value || '').trim();
    const room = (document.getElementById('session-room')?.value || '').trim();
    const walkIns = (document.getElementById('walk-ins')?.value || '').trim();
    const headerParts = [subj, room, dt].filter(Boolean);
    const byTab = new Map();
    for (const r of state.rows) {
      if (!byTab.has(r.tab)) byTab.set(r.tab, []);
      if (r.final === 'A') byTab.get(r.tab).push(r);
    }
    const lines = [];
    if (headerParts.length > 1) lines.push(headerParts.join(' · '));
    for (const [tab, absList] of byTab.entries()) {
      absList.sort((x, y) => String(x.roll).localeCompare(String(y.roll), undefined, { numeric: true }));
      const label = (headerParts.length <= 1 && dt) ? `${tab} — ${dt}` : tab;
      lines.push(`${label} | Absent (${absList.length}): ${absList.length ? absList.map(x => x.roll).join(', ') : 'None'}`);
    }
    if (walkIns) lines.push(`Walk-in / not on list: ${walkIns}`);
    return lines.join('\n');
  }

  function renderCopyControls() {
    const btnWrap = document.getElementById('copy-col-buttons');
    const noteWrap = document.getElementById('copy-col-notes');
    const rowByUid = new Map(state.rows.map(r => [r.uid, r]));
    btnWrap.innerHTML = '';
    const notes = [];

    for (const t of state.tabs) {
      const order = t.sl_order || [];
      const matchedInTab = order.filter(s => rowByUid.has(s.uid));
      if (!matchedInTab.length) continue;

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn-secondary btn-sm';
      const isFull = matchedInTab.length === order.length;
      btn.textContent = isFull
        ? `Copy ${t.name} P/A (${matchedInTab.length})`
        : `Copy ${t.name} P/A (${matchedInTab.length} of ${order.length})`;

      btn.addEventListener('click', () => {
        const vals = order
          .map(s => (rowByUid.has(s.uid) ? (rowByUid.get(s.uid).final || '') : ''))
          .join('\n');
        const trimmed = isFull
          ? vals
          : order.slice(0, order.findLastIndex(s => rowByUid.has(s.uid)) + 1)
              .map(s => (rowByUid.has(s.uid) ? (rowByUid.get(s.uid).final || '') : ''))
              .join('\n');
        copyText(trimmed, noteWrap, isFull
          ? `Copied ${matchedInTab.length} P/A values for ${t.name}. Click the first Signature cell in Google Sheets and press Cmd+V.`
          : `Copied ${t.name} (${matchedInTab.length} of ${order.length} matched; blank lines kept so rows stay aligned).`);
      });
      btnWrap.appendChild(btn);

      if (!isFull) {
        notes.push(`${t.name}: ${order.length - matchedInTab.length} student(s) not in uploaded photos (blank lines kept for alignment).`);
      }
    }
    noteWrap.className = notes.length ? 'msg-warn' : 'muted';
    noteWrap.textContent = notes.join(' ');
    document.getElementById('absentee-preview').textContent = buildAbsenteeMessage() || 'No absent rows.';
  }

  function renderSummaryVisuals(p, a, c, byTab) {
    const total = Math.max(1, p + a + c);
    const pctP = ((p / total) * 100);
    const pctA = ((a / total) * 100);
    const pctC = ((c / total) * 100);
    const circ = 2 * Math.PI * 52;
    const lenP = (pctP / 100) * circ;
    const lenA = (pctA / 100) * circ;
    const lenC = (pctC / 100) * circ;

    document.getElementById('summary-donut').innerHTML = `
      <div class="donut-box">
        <svg class="donut-svg" viewBox="0 0 132 132" aria-label="${esc(pctP.toFixed(1))}% present">
          <circle cx="66" cy="66" r="52" fill="none" stroke="var(--surface-alt)" stroke-width="14"></circle>
          ${p ? `<circle cx="66" cy="66" r="52" fill="none" stroke="var(--ok)" stroke-width="14" stroke-dasharray="${lenP.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="0"></circle>` : ''}
          ${a ? `<circle cx="66" cy="66" r="52" fill="none" stroke="var(--bad)" stroke-width="14" stroke-dasharray="${lenA.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-lenP).toFixed(2)}"></circle>` : ''}
          ${c ? `<circle cx="66" cy="66" r="52" fill="none" stroke="var(--warn)" stroke-width="14" stroke-dasharray="${lenC.toFixed(2)} ${circ.toFixed(2)}" stroke-dashoffset="${(-(lenP + lenA)).toFixed(2)}"></circle>` : ''}
        </svg>
        <div class="donut-center">
          <div class="donut-pct">${pctP.toFixed(1)}%</div>
          <div class="donut-sub">Present</div>
        </div>
      </div>
      <div class="donut-legend">
        <span><i class="lg-dot" style="background:var(--ok)"></i>${p} P</span>
        <span><i class="lg-dot" style="background:var(--bad)"></i>${a} A</span>
        ${c ? `<span><i class="lg-dot" style="background:var(--warn)"></i>${c} Check</span>` : ''}
      </div>`;

    const barsEl = document.getElementById('summary-bars');
    barsEl.innerHTML = Array.from(byTab.entries()).map(([t, s]) => {
      const bt = Math.max(1, s.P + s.A + s.C);
      const bp = (s.P / bt) * 100;
      const ba = (s.A / bt) * 100;
      const bc = (s.C / bt) * 100;
      return `<div class="bb-item">
        <div class="bb-head">
          <span class="bb-name">${esc(t)}</span>
          <span class="bb-stat">${s.P} P &middot; ${s.A} A &middot; ${bp.toFixed(0)}%</span>
        </div>
        <div class="bb-track">
          <div class="bb-seg-p" style="width:${bp.toFixed(2)}%"></div>
          <div class="bb-seg-a" style="width:${ba.toFixed(2)}%"></div>
          <div class="bb-seg-c" style="width:${bc.toFixed(2)}%"></div>
        </div>
      </div>`;
    }).join('');

    const previewRows = state.rows.slice(0, 5);
    const moreCnt = Math.max(0, state.rows.length - previewRows.length);
    document.getElementById('summary-sheet-preview').innerHTML =
      `<div class="sheet-cols" style="grid-template-columns:62px 1fr 48px;"><span>ID</span><span>Name</span><span>Status</span></div>` +
      previewRows.map(r => {
        const pillCls = r.final === 'P' ? 'p' : r.final === 'A' ? 'a' : 'w';
        const pillTxt = r.final === 'P' ? 'P' : r.final === 'A' ? 'A' : 'Check';
        return `<div class="mini-sheet-row">
          <span class="mini-sheet-roll">${esc(r.roll)}</span>
          <span class="mini-sheet-name">${esc(r.name)}</span>
          <em class="pill ${pillCls}">${pillTxt}</em>
        </div>`;
      }).join('') +
      (moreCnt ? `<div class="mini-sheet-more">+ ${moreCnt} more row(s) ready to export</div>` : '');
  }

  function renderSummary() {
    const blankAsA = state.rows.filter(r => r.why === 'blank' && r.final === 'A').length;
    const brn = document.getElementById('blank-rule-note');
    if (brn) {
      if (blankAsA > 0) {
        brn.hidden = false;
        brn.textContent = `Heads up: ${blankAsA} blank row(s) on the scanned sheets will be exported as A (Absent). If every absentee was ticked explicitly, turn on "Ask me about blank rows" in Step 2 to review them first.`;
      } else {
        brn.hidden = true;
        brn.textContent = '';
      }
    }
    const p = state.rows.filter(r => r.final === 'P').length;
    const a = state.rows.filter(r => r.final === 'A').length;
    const c = state.rows.filter(r => r.final === null).length;
    document.getElementById('summary-kpis').innerHTML =
      `<div class="kpi"><div class="muted">Present</div><div class="kpi-val c-ok">${p}</div></div>` +
      `<div class="kpi"><div class="muted">Absent</div><div class="kpi-val c-bad">${a}</div></div>` +
      `<div class="kpi"><div class="muted">To check</div><div class="kpi-val c-warn">${c}</div></div>` +
      `<div class="kpi"><div class="muted">Matched</div><div class="kpi-val">${state.rows.length}</div></div>`;

    const byTab = new Map();
    for (const r of state.rows) {
      if (!byTab.has(r.tab)) byTab.set(r.tab, { P: 0, A: 0, C: 0 });
      const s = byTab.get(r.tab);
      if (r.final === 'P') s.P++;
      else if (r.final === 'A') s.A++;
      else s.C++;
    }
    renderSummaryVisuals(p, a, c, byTab);
    document.getElementById('batch-summary-table').innerHTML =
      `<table class="data-tbl"><thead><tr><th>Batch</th><th>Present</th><th>Absent</th><th>To check</th><th>Total</th></tr></thead><tbody>` +
      Array.from(byTab.entries()).map(([t, s]) =>
        `<tr><td>${esc(t)}</td><td>${s.P}</td><td>${s.A}</td><td>${s.C}</td><td>${s.P + s.A + s.C}</td></tr>`
      ).join('') + `</tbody></table>`;

    const overrides = state.rows.filter(r => r.final !== r.auto);
    document.getElementById('overrides-sum').textContent = `Changed by you (${overrides.length})`;
    document.getElementById('overrides-list').innerHTML = overrides.length
      ? `<table class="data-tbl"><thead><tr><th>Batch</th><th>Sl</th><th>Roll No.</th><th>Name</th><th>Initial</th><th>Final</th></tr></thead><tbody>` +
        overrides.map(r => `<tr><td>${esc(r.tab)}</td><td>${esc(r.sl)}</td><td>${esc(r.roll)}</td><td>${esc(r.name)}</td><td>${esc(r.auto || 'CHECK')}</td><td>${esc(r.final || 'CHECK')}</td></tr>`).join('') +
        `</tbody></table>`
      : '<p class="muted">No rows changed from the initial reading.</p>';

    renderCopyControls();
    updateDownloadState();
  }

  function updateDownloadState() {
    const c = state.rows.filter(r => r.final === null).length;
    const name = document.getElementById('reviewer-name').value.trim();
    const ok = document.getElementById('paper-ok').checked;
    const why = [];
    if (state.hasErrors) why.push('fix unreadable pages in Step 2');
    if (state.hasManual) why.push('match unmatched pages in Step 2');
    if (c > 0) why.push(`${c} row(s) still to check`);
    if (!name) why.push('enter your name');
    if (!ok) why.push('tick the paper check box');
    const locked = why.length > 0;
    document.getElementById('dl-xlsx').disabled = locked;
    document.getElementById('simple-gs-wrap').hidden = locked;
    document.getElementById('whatsapp-wrap').hidden = locked;
    document.getElementById('gs-details').hidden = locked;
    document.getElementById('dl-reason').textContent = locked ? `Disabled: ${why.join('; ')}.` : 'Ready to download or copy.';
  }
  document.getElementById('btn-me-add')?.addEventListener('click', async () => {
    const msg = document.getElementById('me-msg');
    const tab = document.getElementById('me-tab').value;
    const absent_ids = document.getElementById('me-absent').value;
    setMsg(msg, 'Adding entries...');
    const res = await fetch('/api/manual-entry', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: JSON.stringify({ tab, absent_ids }),
    });
    const data = await res.json();
    if (!res.ok) {
      setMsg(msg, data.error || 'Could not add manual entries.', 'err');
      return;
    }
    applyServerPayload(data);
    document.getElementById('me-absent').value = '';
    if (data.unknown_ids?.length) {
      setMsg(msg, `Added ${tab}. Not found on roster: ${data.unknown_ids.join(', ')}.`, 'warn');
    } else {
      setMsg(msg, `Added manual entries for ${tab}.`, 'ok');
    }
  });

  ['session-subject', 'session-room', 'walk-ins'].forEach(id => {
    document.getElementById(id)?.addEventListener('input', () => {
      document.getElementById('absentee-preview').textContent = buildAbsenteeMessage() || 'No absent rows.';
      scheduleAutosave(new Set());
    });
  });

  document.getElementById('exam-date')?.addEventListener('input', () => {
    document.getElementById('absentee-preview').textContent = buildAbsenteeMessage() || 'No absent rows.';
    scheduleAutosave(new Set());
  });
  document.getElementById('btn-copy-absentees').addEventListener('click', () => {
    copyText(buildAbsenteeMessage(), document.getElementById('copy-msg'), 'Copied absentee list.');
  });
  document.getElementById('reviewer-name').addEventListener('input', () => {
    updateDownloadState();
    scheduleAutosave(new Set());
  });
  document.getElementById('blank-check').addEventListener('change', () => scheduleAutosave(new Set()));
  document.getElementById('paper-ok').addEventListener('change', e => {
    if (e.target.checked) document.getElementById('confirm-reset-note').hidden = true;
    updateDownloadState();
  });

  async function doExport(fmt, fname) {
    const msg = document.getElementById('export-msg');
    const res = await fetch('/api/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: JSON.stringify({
        format: fmt,
        reviewer: document.getElementById('reviewer-name').value.trim(),
        confirmed: document.getElementById('paper-ok').checked,
        decisions: currentDecisionsMap(),
      }),
    });
    if (!res.ok) {
      const err = await res.json();
      setMsg(msg, err.error || 'Export failed.', 'err');
      return;
    }
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = fname;
    a.click();
    URL.revokeObjectURL(a.href);
    setMsg(msg, `Downloaded ${fname}.`, 'ok');
  }
  document.getElementById('dl-xlsx').addEventListener('click', () => doExport('xlsx', 'attendance_filled.xlsx'));
  document.getElementById('dl-csv').addEventListener('click', () => doExport('csv', 'absentees_summary.csv'));
  document.getElementById('dl-pdf').addEventListener('click', () => doExport('pdf', 'attendance_summary.pdf'));

  // Google Sheets dry-run & sync
  function buildGsFormData() {
    const fd = new FormData();
    fd.append('sheet_url', document.getElementById('gs-url').value.trim());
    fd.append('reviewer', document.getElementById('reviewer-name').value.trim());
    fd.append('confirmed', document.getElementById('paper-ok').checked ? '1' : '0');
    fd.append('decisions', JSON.stringify(currentDecisionsMap()));
    const keyInput = document.getElementById('gs-key');
    if (keyInput && keyInput.files[0]) fd.append('service_account', keyInput.files[0]);
    return fd;
  }
  document.getElementById('gs-url').addEventListener('input', () => {
    state.gsPreviewReady = false;
    document.getElementById('btn-gs-sync').disabled = true;
  });

  document.getElementById('btn-gs-preview').addEventListener('click', async () => {
    const msg = document.getElementById('gs-msg');
    const tbl = document.getElementById('gs-preview-table');
    setMsg(msg, 'Checking Google Sheet (read-only dry run)...');
    tbl.innerHTML = '';
    const res = await fetch('/api/gs/preview', { method: 'POST', headers: { 'X-CSRF-Token': CSRF }, body: buildGsFormData() });
    const data = await res.json();
    if (!res.ok) {
      state.gsPreviewReady = false;
      document.getElementById('btn-gs-sync').disabled = true;
      setMsg(msg, data.error || 'Preview failed.', 'err');
      return;
    }
    const entries = Object.entries(data.preview || {});
    tbl.innerHTML = `<table class="data-tbl"><thead><tr><th>Batch</th><th>Sheet tab</th><th>Column</th><th>P</th><th>A</th><th>Overwrites</th><th>Unchanged</th><th>Missing</th></tr></thead><tbody>` +
      entries.map(([tab, rep]) => rep.error
        ? `<tr><td>${esc(tab)}</td><td colspan="7" class="c-bad">${esc(rep.error)}</td></tr>`
        : `<tr><td>${esc(tab)}</td><td>${esc(rep.sheet_tab)}</td><td>${esc(rep.col)}</td><td>${esc(rep.P)}</td><td>${esc(rep.A)}</td><td>${esc(rep.overwrites)}</td><td>${esc(rep.unchanged)}</td><td>${esc(rep.missing)}</td></tr>`
      ).join('') + `</tbody></table>`;
    state.gsPreviewReady = true;
    document.getElementById('btn-gs-sync').disabled = false;
    setMsg(msg, 'Dry run complete. Review the table above, then click Confirm and update.', 'ok');
  });

  document.getElementById('btn-gs-sync').addEventListener('click', async () => {
    if (!state.gsPreviewReady) return;
    const msg = document.getElementById('gs-msg');
    setMsg(msg, 'Updating Google Sheet...');
    const res = await fetch('/api/gs/sync', { method: 'POST', headers: { 'X-CSRF-Token': CSRF }, body: buildGsFormData() });
    const data = await res.json();
    if (!res.ok) {
      setMsg(msg, data.error || 'Google Sheets update failed.', 'err');
      return;
    }
    const lines = Object.entries(data.report || {}).map(([tab, rep]) =>
      rep.error ? `${tab}: ${rep.error}` : `${tab}: updated ${rep.updated} row(s) (${rep.missing} missing)`
    );
    state.gsPreviewReady = false;
    document.getElementById('btn-gs-sync').disabled = true;
    const bk = data.backup_file ? ` · Backup saved: ${data.backup_file}` : '';
    setMsg(msg, `${lines.join(' · ')} — Saved to History: ${data.audit_log}${bk}`, 'ok');
  });
})();
