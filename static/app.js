(() => {
  const CSRF = document.querySelector('meta[name="csrf-token"]').content;
  const infoTpl = document.getElementById('info-tpl').content;
  document.getElementById('home-info-slot').appendChild(infoTpl.cloneNode(true));
  document.getElementById('about-info-slot').appendChild(infoTpl.cloneNode(true));

  // Theme (follows device by default; persists manual toggle)
  const themeBtn = document.getElementById('btn-theme');
  function applyTheme(t) {
    if (t === 'dark' || t === 'light') {
      document.documentElement.setAttribute('data-theme', t);
      localStorage.setItem('la_theme', t);
    } else {
      document.documentElement.removeAttribute('data-theme');
    }
    const isDark = t === 'dark' || (!t && window.matchMedia('(prefers-color-scheme: dark)').matches);
    themeBtn.textContent = isDark ? 'Light mode' : 'Dark mode';
  }
  applyTheme(localStorage.getItem('la_theme') || '');
  themeBtn.addEventListener('click', () => {
    const curDark = document.documentElement.getAttribute('data-theme') === 'dark' ||
      (!document.documentElement.getAttribute('data-theme') && window.matchMedia('(prefers-color-scheme: dark)').matches);
    applyTheme(curDark ? 'light' : 'dark');
  });

  // About modal (never loses workflow progress)
  const aboutDlg = document.getElementById('about-dialog');
  document.getElementById('btn-about').addEventListener('click', () => aboutDlg.showModal());
  document.getElementById('btn-close-about').addEventListener('click', () => aboutDlg.close());

  let state = { step: 0, rows: [], activeId: null, hasErrors: false };

  function showStep(n) {
    state.step = n;
    document.getElementById('view-home').hidden = n !== 0;
    document.getElementById('view-app').hidden = n === 0;
    for (let i = 1; i <= 4; i++) {
      document.getElementById(`step-${i}`).hidden = i !== n;
      const el = document.querySelector(`.step[data-step="${i}"]`);
      el.classList.toggle('active', i === n);
      el.classList.toggle('done', i < n);
    }
    window.scrollTo({ top: 0, behavior: 'instant' });
  }

  document.getElementById('btn-start').addEventListener('click', () => showStep(1));
  document.getElementById('nav-home').addEventListener('click', e => { e.preventDefault(); showStep(0); });
  document.getElementById('back-to-1').addEventListener('click', () => showStep(1));
  document.getElementById('back-to-2').addEventListener('click', () => showStep(2));
  document.getElementById('back-to-3').addEventListener('click', () => showStep(3));
  document.getElementById('to-step-2').addEventListener('click', () => showStep(2));
  document.getElementById('to-step-4').addEventListener('click', () => { renderSummary(); showStep(4); });

  // Printable PDF link
  function updatePrintLink() {
    const tab = document.getElementById('print-tab').value;
    const paper = document.getElementById('print-paper').value;
    document.getElementById('print-link').href = `/api/printable/${encodeURIComponent(tab)}?paper=${encodeURIComponent(paper)}`;
  }
  document.getElementById('print-tab').addEventListener('change', updatePrintLink);
  document.getElementById('print-paper').addEventListener('change', updatePrintLink);

  // Step 1: Upload roster
  document.getElementById('roster-input').addEventListener('change', async e => {
    const f = e.target.files[0];
    if (!f) return;
    const msg = document.getElementById('roster-msg');
    msg.className = 'msg-slot muted';
    msg.textContent = 'Reading workbook...';
    const fd = new FormData();
    fd.append('roster', f);
    const res = await fetch('/api/roster', { method: 'POST', headers: { 'X-CSRF-Token': CSRF }, body: fd });
    const data = await res.json();
    if (!res.ok) {
      msg.className = 'msg-slot msg-err';
      msg.textContent = data.error || 'Could not read workbook.';
      return;
    }
    msg.className = 'msg-slot msg-ok';
    msg.textContent = `Loaded ${data.total} students from ${data.workbook}.`;
    document.getElementById('roster-chips').innerHTML = data.tabs
      .map(t => `<span class="chip">${t.name}: ${t.count}</span>`).join('');
    const sel = document.getElementById('print-tab');
    sel.innerHTML = data.tabs.map(t => `<option value="${t.name}">${t.name}</option>`).join('');
    updatePrintLink();
    const notes = [];
    if (data.sanity.duplicate_count) notes.push(`${data.sanity.duplicate_count} duplicate roll number(s)`);
    if (data.sanity.prefilled) notes.push(`${data.sanity.prefilled} already-filled Signature cell(s)`);
    if (data.sanity.missing_names) notes.push(`${data.sanity.missing_names} row(s) missing a name`);
    const sb = document.getElementById('sanity-box');
    sb.hidden = notes.length === 0;
    sb.textContent = notes.length ? `Workbook check: ${notes.join(' · ')}.` : '';
    document.getElementById('roster-info').hidden = false;
  });

  // Step 2: Upload scans
  document.getElementById('btn-read').addEventListener('click', async () => {
    const files = document.getElementById('scans-input').files;
    const msg = document.getElementById('scans-msg');
    if (!files.length) {
      msg.className = 'msg-slot msg-err';
      msg.textContent = 'Choose at least one photo or PDF first.';
      return;
    }
    msg.className = 'msg-slot muted';
    msg.textContent = 'Reading pages...';
    const fd = new FormData();
    for (const f of files) fd.append('scans', f);
    if (document.getElementById('blank-check').checked) fd.append('blank_as_check', '1');
    const res = await fetch('/api/scans', { method: 'POST', headers: { 'X-CSRF-Token': CSRF }, body: fd });
    const data = await res.json();
    if (!res.ok) {
      msg.className = 'msg-slot msg-err';
      msg.textContent = data.error || 'Could not read pages.';
      return;
    }
    state.rows = data.rows;
    state.hasErrors = data.pages.some(p => !p.ok);
    state.activeId = state.rows.length ? state.rows[0].id : null;
    document.getElementById('page-status').innerHTML = data.pages
      .map(p => `<div class="msg-slot ${p.ok ? 'msg-ok' : 'msg-err'}"><strong>${p.name}:</strong> ${p.message}</div>`).join('');
    document.getElementById('preview-list').innerHTML = data.previews
      .map(p => `<figure style="margin:10px 0;"><figcaption class="muted">${p.label}</figcaption><img src="${p.url}" alt="${p.label}" /></figure>`).join('');
    const md = document.getElementById('missing-details');
    md.hidden = !data.missing_count;
    document.getElementById('missing-sum').textContent = `Not in uploaded photos (${data.missing_count} students)`;
    document.getElementById('missing-list').textContent = data.missing.map(m => `${m.tab} #${m.sl} ${m.roll} ${m.name}`).join(' · ');
    if (state.rows.length) {
      msg.className = 'msg-slot msg-ok';
      msg.textContent = `Read ${state.rows.length} unique student row(s).`;
      renderReview();
      showStep(3);
    } else {
      msg.className = 'msg-slot msg-err';
      msg.textContent = 'No rows were read. Check the messages below and retake those pages.';
    }
  });

  // Step 3: Review (instant keyboard-first)
  function visibleIds() {
    const out = state.rows.filter(r => r.group === 'check').map(r => r.id)
      .concat(state.rows.filter(r => r.group === 'absent').map(r => r.id));
    if (document.getElementById('present-details').open) {
      out.push(...state.rows.filter(r => r.group === 'present').map(r => r.id));
    }
    return out;
  }

  function rowHtml(r) {
    const stTag = r.final === null
      ? `<span class="tag t-warn">Check: ${r.why}</span>`
      : r.final === 'A'
        ? `<span class="tag t-bad">Absent</span>`
        : `<span class="tag t-ok">Present</span>`;
    return `<div class="rrow${r.id === state.activeId ? ' active' : ''}${r.final === null ? ' is-check' : ''}" data-id="${r.id}">
      <div class="roll-box"><div class="roll">${r.roll}</div><div class="meta">${r.tab} &middot; #${r.sl}</div></div>
      <div class="name-box"><div>${r.name}</div>${stTag}</div>
      <div class="crops"><img src="${r.crop}" alt="Row ${r.roll}" /><img src="${r.zoom}" alt="Zoomed boxes ${r.roll}" /></div>
      <div class="btn-pair">
        <button type="button" class="mark-btn${r.final === 'P' ? ' sel-p' : ''}" data-m="P">P</button>
        <button type="button" class="mark-btn${r.final === 'A' ? ' sel-a' : ''}" data-m="A">A</button>
      </div>
    </div>`;
  }

  function renderReview() {
    const check = state.rows.filter(r => r.group === 'check');
    const absent = state.rows.filter(r => r.group === 'absent');
    const present = state.rows.filter(r => r.group === 'present');
    document.getElementById('list-check').innerHTML = check.length ? check.map(rowHtml).join('') : '<p class="muted">No doubtful rows.</p>';
    document.getElementById('list-absent').innerHTML = absent.map(rowHtml).join('');
    document.getElementById('list-present').innerHTML = present.map(rowHtml).join('');
    document.getElementById('present-sum').textContent = `Present (${present.length} rows)`;

    const p = state.rows.filter(r => r.final === 'P').length;
    const a = state.rows.filter(r => r.final === 'A').length;
    const c = state.rows.filter(r => r.final === null).length;
    document.getElementById('pin-bar').innerHTML =
      `<span><strong>${state.rows.length - c}</strong> of ${state.rows.length} decided</span>` +
      `<span class="t-warn" style="border:none;background:none;padding:0;">${c} to check</span>` +
      `<span class="t-bad" style="border:none;background:none;padding:0;">${a} absent</span>` +
      `<span class="t-ok" style="border:none;background:none;padding:0;">${p} present</span>`;

    const btn = document.getElementById('to-step-4');
    const reason = document.getElementById('to-step-4-reason');
    btn.disabled = c > 0 || state.hasErrors;
    reason.textContent = state.hasErrors
      ? 'Fix unreadable pages in Step 2 first.'
      : c > 0 ? `${c} row(s) still to check.` : 'All rows decided.';

    document.querySelectorAll('.rrow').forEach(el => {
      el.addEventListener('click', ev => {
        const id = Number(el.dataset.id);
        state.activeId = id;
        const b = ev.target.closest('.mark-btn');
        if (b) setMark(id, b.dataset.m, true);
        else renderReview();
      });
    });
  }

  function setMark(id, mark, advance) {
    const r = state.rows.find(x => x.id === id);
    if (!r) return;
    r.final = mark;
    if (advance) {
      const nextNull = state.rows.find(x => x.final === null);
      if (nextNull) state.activeId = nextNull.id;
      else {
        const ids = visibleIds();
        const pos = ids.indexOf(id);
        if (pos >= 0 && pos < ids.length - 1) state.activeId = ids[pos + 1];
      }
    }
    renderReview();
  }

  document.addEventListener('keydown', e => {
    if (state.step !== 3) return;
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(e.target.tagName)) return;
    const ids = visibleIds();
    const pos = ids.indexOf(state.activeId);
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (pos < ids.length - 1) state.activeId = ids[pos + 1];
      renderReview();
      document.querySelector(`.rrow[data-id="${state.activeId}"]`)?.scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (pos > 0) state.activeId = ids[pos - 1];
      renderReview();
      document.querySelector(`.rrow[data-id="${state.activeId}"]`)?.scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'p' || e.key === 'P') {
      e.preventDefault();
      setMark(state.activeId, 'P', true);
    } else if (e.key === 'a' || e.key === 'A') {
      e.preventDefault();
      setMark(state.activeId, 'A', true);
    }
  });

  // Step 4: Summary & export
  function renderSummary() {
    const p = state.rows.filter(r => r.final === 'P').length;
    const a = state.rows.filter(r => r.final === 'A').length;
    const c = state.rows.filter(r => r.final === null).length;
    document.getElementById('summary-kpis').innerHTML =
      `<div class="kpi"><div class="muted">Present</div><div class="kpi-val" style="color:var(--ok)">${p}</div></div>` +
      `<div class="kpi"><div class="muted">Absent</div><div class="kpi-val" style="color:var(--bad)">${a}</div></div>` +
      `<div class="kpi"><div class="muted">To check</div><div class="kpi-val" style="color:var(--warn)">${c}</div></div>` +
      `<div class="kpi"><div class="muted">Matched</div><div class="kpi-val">${state.rows.length}</div></div>`;
    updateDownloadState();
  }

  function updateDownloadState() {
    const c = state.rows.filter(r => r.final === null).length;
    const name = document.getElementById('reviewer-name').value.trim();
    const ok = document.getElementById('paper-ok').checked;
    const why = [];
    if (c > 0) why.push(`${c} row(s) still to check`);
    if (!name) why.push('enter your name');
    if (!ok) why.push('tick the paper check box');
    document.getElementById('dl-xlsx').disabled = why.length > 0;
    document.getElementById('extra-exports').hidden = why.length > 0;
    document.getElementById('dl-reason').textContent = why.length ? `Disabled: ${why.join('; ')}.` : 'Ready to download.';
  }
  document.getElementById('reviewer-name').addEventListener('input', updateDownloadState);
  document.getElementById('paper-ok').addEventListener('change', updateDownloadState);

  async function doExport(fmt, fname) {
    const decisions = {};
    for (const r of state.rows) decisions[r.uid] = r.final;
    const res = await fetch('/api/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': CSRF },
      body: JSON.stringify({
        format: fmt,
        reviewer: document.getElementById('reviewer-name').value.trim(),
        confirmed: document.getElementById('paper-ok').checked,
        decisions,
      }),
    });
    const msg = document.getElementById('export-msg');
    if (!res.ok) {
      const err = await res.json();
      msg.className = 'msg-slot msg-err';
      msg.textContent = err.error || 'Export failed.';
      return;
    }
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = fname;
    a.click();
    URL.revokeObjectURL(a.href);
    msg.className = 'msg-slot msg-ok';
    msg.textContent = `Downloaded ${fname}.`;
  }
  document.getElementById('dl-xlsx').addEventListener('click', () => doExport('xlsx', 'attendance_filled.xlsx'));
  document.getElementById('dl-csv').addEventListener('click', () => doExport('csv', 'absentees_summary.csv'));
  document.getElementById('dl-pdf').addEventListener('click', () => doExport('pdf', 'attendance_summary.pdf'));
})();
