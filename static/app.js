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

  // Modals (History, About & zoom lightbox)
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
      body.innerHTML = `<table class="data-tbl"><thead><tr><th>Date</th><th>Student list</th><th>Checked by</th><th>Results</th><th>Changed</th></tr></thead><tbody>` +
        list.map(h => {
          const tabsStr = Object.entries(h.tabs || {})
            .map(([t, s]) => `${t}: ${s.P ?? 0} P, ${s.A ?? 0} A`).join(' · ');
          const when = String(h.saved_at || '').replace('T', ' ');
          return `<tr><td>${esc(when)}</td><td>${esc(h.workbook)}</td><td>${esc(h.reviewer)}</td><td>${esc(tabsStr)}</td><td>${esc(h.overrides)}</td></tr>`;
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

  // Printable PDF links
  function updatePrintLink() {
    const tab = document.getElementById('print-tab').value;
    const paper = document.getElementById('print-paper').value;
    document.getElementById('print-link').href = `/api/printable/${encodeURIComponent(tab)}?paper=${encodeURIComponent(paper)}`;
    document.getElementById('print-all-link').href = `/api/printable-all?paper=${encodeURIComponent(paper)}`;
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
    state.rosterLoaded = true;
    state.rows = [];
    state.pages = [];
    state.undoStack = [];
    state.tabs = data.tabs;
    state.gsPreviewReady = false;
    setMsg(msg, `Loaded ${data.total} students from ${data.workbook}.`, 'ok');

    document.getElementById('roster-chips').innerHTML = data.tabs
      .map(t => `<span class="chip">${esc(t.name)}: ${esc(t.count)}</span>`).join('');
    document.getElementById('print-tab').innerHTML = data.tabs
      .map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('');
    document.getElementById('tab-filter').innerHTML = '<option value="">All batches</option>' +
      data.tabs.map(t => `<option value="${esc(t.name)}">${esc(t.name)}</option>`).join('');
    updatePrintLink();

    const notes = [];
    if (data.sanity.duplicate_count) notes.push(`${data.sanity.duplicate_count} duplicate roll number(s)`);
    if (data.sanity.prefilled) notes.push(`${data.sanity.prefilled} already-filled Signature cell(s)`);
    if (data.sanity.missing_names) notes.push(`${data.sanity.missing_names} row(s) missing a name`);
    if (data.sanity.skipped_tabs?.length) notes.push(`skipped tabs: ${data.sanity.skipped_tabs.join(', ')}`);
    const sb = document.getElementById('sanity-box');
    sb.hidden = notes.length === 0;
    sb.textContent = notes.length ? `Workbook check: ${notes.join(' · ')}.` : '';

    renderSavedSessions(data.saved_sessions);
    document.getElementById('roster-info').hidden = false;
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
    document.getElementById('btn-clear-scans').hidden = state.pages.length === 0;
    wrap.innerHTML = state.pages.map(p => {
      const cls = p.ok ? 'ok' : p.needs_manual ? 'warn' : 'bad';
      return `<div class="page-item ${cls}">
        <div class="page-info"><strong>${esc(p.name)}:</strong> ${esc(p.message)}</div>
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
      `<figure class="preview-fig"><figcaption class="muted">${esc(p.label)}</figcaption><img src="${esc(p.url)}" alt="${esc(p.label)}" data-zoom-title="${esc(p.label)}" /></figure>`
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
      ? `<img class="crop-main" src="${esc(r.crop)}" alt="Row ${esc(r.roll)}" /><img class="crop-zoom" src="${esc(r.zoom)}" alt="Zoomed P and A boxes for ${esc(r.roll)}" />`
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
      `<span class="muted">${chg} changed</span>`;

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
    if (lightbox.open || aboutDlg.open || historyDlg.open) return;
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
    const byTab = new Map();
    for (const r of state.rows) {
      if (!byTab.has(r.tab)) byTab.set(r.tab, []);
      if (r.final === 'A') byTab.get(r.tab).push(r);
    }
    const lines = [];
    for (const [tab, absList] of byTab.entries()) {
      absList.sort((x, y) => String(x.roll).localeCompare(String(y.roll), undefined, { numeric: true }));
      const label = dt ? `${tab} — ${dt}` : tab;
      lines.push(`${label} | Absent (${absList.length}): ${absList.length ? absList.map(x => x.roll).join(', ') : 'None'}`);
    }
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

  function renderSummary() {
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
  document.getElementById('exam-date')?.addEventListener('input', () => {
    document.getElementById('absentee-preview').textContent = buildAbsenteeMessage() || 'No absent rows.';
  });
  document.getElementById('btn-copy-absentees').addEventListener('click', () => {
    copyText(buildAbsenteeMessage(), document.getElementById('copy-msg'), 'Copied absentee list.');
  });
  document.getElementById('reviewer-name').addEventListener('input', updateDownloadState);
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
    setMsg(msg, `${lines.join(' · ')} — Saved audit log: ${data.audit_log}`, 'ok');
  });
})();
