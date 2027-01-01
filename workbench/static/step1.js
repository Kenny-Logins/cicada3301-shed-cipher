/* LPKnife Workbench — Step 1: Rune Select (transcription selection) & Page Overlay (layer view).
   Loaded after app.js; uses its globals ($, $$, esc, api, toast, state, go, isPrime, copyText, downloadBlob). */

const IMG_W = 2400, IMG_H = 3600;
const imageForMaster = (m) => (m === 1 ? 1 : m + 1);
const masterForImage = (i) => (i === 1 ? 1 : (i >= 3 ? i - 1 : null));
const pad2 = (n) => String(n).padStart(2, '0');

TABS.push({ id: 'select', num: '07', label: 'Rune Select' });
TABS.push({ id: 'overlay', num: '08', label: 'Page Overlay' });

const _renderCurrentTabStep1 = renderCurrentTab;
renderCurrentTab = function () {
  if (state.tab === 'select') return renderSelectTab();
  if (state.tab === 'overlay') return renderOverlayTab();
  return _renderCurrentTabStep1();
};

// =========================================================================
// 07 · RUNE SELECT
// =========================================================================
const SEL_STORE = 'lpknife_rune_selection_v1';
const sel = {
  page: 65,
  layouts: {},
  items: [],        // ordered [{page, n}]
  anchor: null,     // {page, n}
  addMode: false,
  drag: null,
  rangeText: '',
  suppressClick: false,
};

function selSave() {
  try { localStorage.setItem(SEL_STORE, JSON.stringify({ page: sel.page, items: sel.items, addMode: sel.addMode })); } catch (e) { /* ignore */ }
}
function selLoad() {
  try {
    const raw = JSON.parse(localStorage.getItem(SEL_STORE) || 'null');
    if (raw && Array.isArray(raw.items)) {
      sel.items = raw.items.filter(x => Number.isInteger(x.page) && Number.isInteger(x.n));
      if (Number.isInteger(raw.page)) sel.page = raw.page;
      sel.addMode = !!raw.addMode;
    }
  } catch (e) { /* ignore */ }
}
selLoad();

async function selLayout(page) {
  if (!sel.layouts[page]) sel.layouts[page] = await api('/api/layout/' + page);
  return sel.layouts[page];
}

function selRuneMap(page) {
  const lay = sel.layouts[page];
  const map = {};
  if (!lay) return map;
  for (const ln of lay.lines) for (const it of ln.items) if (it.t === 'rune') map[it.n] = { ...it, line: ln.line, page };
  return map;
}

function selHas(page, n) { return sel.items.some(x => x.page === page && x.n === n); }
function selAdd(page, n) { if (!selHas(page, n)) sel.items.push({ page, n }); }
function selRemove(page, n) { sel.items = sel.items.filter(x => !(x.page === page && x.n === n)); }
function selRangeNs(a, b) {
  const lo = Math.min(a, b), hi = Math.max(a, b);
  const out = [];
  for (let n = lo; n <= hi; n++) out.push(n);
  return out;
}

async function renderSelectTab() {
  const view = $('#view');
  view.innerHTML = '<div class="panel"><p>Loading page layout…</p></div>';
  let lay;
  try {
    lay = await selLayout(sel.page);
    for (const p of new Set(sel.items.map(x => x.page))) await selLayout(p);
  } catch (err) {
    view.innerHTML = `<div class="panel"><p>Could not load page ${sel.page}: ${esc(err.message)}</p></div>`;
    return;
  }
  const pagesWithRunes = state.pages;
  const idx = pagesWithRunes.findIndex(p => p.page === lay.page);

  view.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Rune Select <span class="pill">from the transcription</span></h2>
        <div class="row">
          <button class="sm" id="sel-prev" ${idx <= 0 ? 'disabled' : ''}>← Prev</button>
          <select id="sel-page">
            ${pagesWithRunes.map(p => `<option value="${p.page}" ${p.page === lay.page ? 'selected' : ''}>Master ${p.page} · img ${pad2(imageForMaster(p.page))} (${p.runes} runes · ${p.status})</option>`).join('')}
          </select>
          <button class="sm" id="sel-next" ${idx < 0 || idx >= pagesWithRunes.length - 1 ? 'disabled' : ''}>Next →</button>
          <span class="pill ${lay.solved ? 'solved' : 'accent'}">${esc(lay.status)}</span>
        </div>
      </div>
      <p class="step-doc">Click a rune to select it. Click-drag across runes for a range. Shift-click extends from the last clicked rune. Ctrl/Cmd-click adds or removes single runes. Click a line label (L3) to select that whole line.
      The selection stays when you switch pages, so you can add runes from several pages. Lines are numbered as in the transcription (each line ends with “/”); rune positions count only runes, not separators, digits or marks.</p>

      <div class="row sel-tools">
        <label class="check-inline" title="When on, a plain click or drag adds to the selection instead of replacing it"><input type="checkbox" id="sel-addmode" ${sel.addMode ? 'checked' : ''}> Add mode (clicks add instead of replacing)</label>
        <button class="sm" id="sel-all-page">Select whole page</button>
        <button class="sm" id="sel-clear-page">Clear this page</button>
        <button class="sm danger" id="sel-clear">Clear all</button>
        <button class="sm" id="sel-reading-order" title="Reorder the selection by page, then position">Sort in reading order</button>
      </div>

      <div class="row sel-tools">
        <label class="field-label" for="sel-range" style="margin:0">Typed range</label>
        <input id="sel-range" type="text" value="${esc(sel.rangeText)}" placeholder="L3:5-L4:12, L8-L9, L2:4, #17-#20" style="min-width:320px;flex:1">
        <button class="sm" id="sel-range-replace">Select range</button>
        <button class="sm" id="sel-range-add">Add range</button>
        <button class="sm" id="sel-range-remove">Remove range</button>
      </div>
      <div class="step-doc">Range syntax (this page): <code>L3:5</code> = line 3, 5th rune of that line · <code>L3:5-L4:12</code> = from there through line 4, 12th rune · <code>L8-L9</code> or <code>L8</code> = whole lines · <code>#17</code> or <code>17</code> = 17th rune of the page · comma lists allowed. Prefix another page with <code>P49:</code>, e.g. <code>P49:L3:5-L3:9, P66:L1</code>. “Select range” replaces the selection on the pages it names and keeps other pages.</div>

      <div class="sel-page-box" id="sel-lines"></div>
    </div>

    <div class="panel" id="sel-readout"></div>
  `;

  renderSelLines(lay);
  renderSelReadout();

  $('#sel-prev').onclick = () => { if (idx > 0) { sel.page = pagesWithRunes[idx - 1].page; selSave(); renderSelectTab(); } };
  $('#sel-next').onclick = () => { if (idx >= 0 && idx < pagesWithRunes.length - 1) { sel.page = pagesWithRunes[idx + 1].page; selSave(); renderSelectTab(); } };
  $('#sel-page').onchange = (e) => { sel.page = Number(e.target.value); selSave(); renderSelectTab(); };
  $('#sel-addmode').onchange = (e) => { sel.addMode = e.target.checked; selSave(); };
  $('#sel-all-page').onclick = () => { for (let n = 1; n <= lay.runes; n++) selAdd(lay.page, n); selChanged(); };
  $('#sel-clear-page').onclick = () => { sel.items = sel.items.filter(x => x.page !== lay.page); selChanged(); };
  $('#sel-clear').onclick = () => { sel.items = []; sel.anchor = null; selChanged(); };
  $('#sel-reading-order').onclick = () => { sel.items.sort((a, b) => a.page - b.page || a.n - b.n); selChanged(); };
  $('#sel-range').oninput = (e) => { sel.rangeText = e.target.value; };
  $('#sel-range').onkeydown = (e) => { if (e.key === 'Enter') applyTypedRange(sel.addMode ? 'add' : 'replace'); };
  $('#sel-range-replace').onclick = () => applyTypedRange('replace');
  $('#sel-range-add').onclick = () => applyTypedRange('add');
  $('#sel-range-remove').onclick = () => applyTypedRange('remove');
  bindSelPointer();
}

function renderSelLines(lay) {
  const host = $('#sel-lines');
  if (!host) return;
  const html = lay.lines.map(ln => {
    const body = ln.items.map(it => {
      if (it.t === 'rune') {
        const on = selHas(lay.page, it.n);
        return `<span class="sel-rune${on ? ' on' : ''}" data-n="${it.n}" data-line="${ln.line}" data-k="${it.k}" title="L${ln.line}:${it.k} · page rune #${it.n} · ${esc(it.l)} · GP index ${it.i} · prime ${it.p}">${esc(it.r)}<small>${it.k}</small></span>`;
      }
      const s = it.s;
      const cls = /[&$§]/.test(s) ? 'sect' : (/\./.test(s) ? 'clause' : (/-/.test(s) ? 'word' : 'other'));
      return `<span class="sel-mark ${cls}" title="${esc(s)}">${esc(s)}</span>`;
    }).join('');
    const end = ln.slash ? '<span class="sel-mark eol">/</span>' : '';
    const tail = ln.end_marks ? ` <span class="sel-mark sect">${esc(ln.end_marks)}</span>` : '';
    return `<div class="sel-line${ln.runes ? '' : ' norunes'}"><span class="sel-lineno" data-line="${ln.line}" title="Select line ${ln.line} (Ctrl-click toggles)${ln.lpk_line != null && ln.lpk_line !== ln.line ? ` · LPKnife --lines counts this as line ${ln.lpk_line}` : ''}">L${ln.line}${ln.lpk_line != null && ln.lpk_line !== ln.line ? `<small class="sel-lpk">=${ln.lpk_line}</small>` : ''}</span><span class="sel-linebody">${body}${end}${tail}</span><span class="sel-linecount">${ln.runes}r</span></div>`;
  }).join('');
  host.innerHTML = html || '<p>This page has no lines.</p>';
}

function selChanged() {
  selSave();
  const lay = sel.layouts[sel.page];
  if (lay) {
    $$('#sel-lines .sel-rune').forEach(el => el.classList.toggle('on', selHas(lay.page, Number(el.dataset.n))));
  }
  renderSelReadout();
}

function bindSelPointer() {
  const host = $('#sel-lines');
  if (!host) return;
  host.addEventListener('mousedown', (e) => {
    const r = e.target.closest('.sel-rune');
    if (!r || e.button !== 0) return;
    e.preventDefault();
    sel.drag = { startN: Number(r.dataset.n), moved: false, toggle: e.ctrlKey || e.metaKey, base: sel.items.slice() };
  });
  host.addEventListener('mouseover', (e) => {
    if (!sel.drag) return;
    const r = e.target.closest('.sel-rune');
    if (!r) return;
    const n = Number(r.dataset.n);
    if (n === sel.drag.startN && !sel.drag.moved) return;
    sel.drag.moved = true;
    const page = sel.page;
    const range = selRangeNs(sel.drag.startN, n);
    if (sel.drag.toggle || sel.addMode) {
      sel.items = sel.drag.base.slice();
      range.forEach(x => selAdd(page, x));
    } else {
      sel.items = sel.drag.base.filter(x => x.page !== page);
      range.forEach(x => selAdd(page, x));
    }
    selChanged();
  });
  host.addEventListener('click', (e) => {
    const lnEl = e.target.closest('.sel-lineno');
    if (lnEl) {
      const line = Number(lnEl.dataset.line);
      const lay = sel.layouts[sel.page];
      const ln = lay.lines.find(x => x.line === line);
      const ns = ln ? ln.items.filter(it => it.t === 'rune').map(it => it.n) : [];
      const mod = e.ctrlKey || e.metaKey || e.shiftKey || sel.addMode;
      if (!mod) sel.items = sel.items.filter(x => x.page !== lay.page);
      const allOn = ns.length && ns.every(n => selHas(lay.page, n));
      if (allOn && (e.ctrlKey || e.metaKey)) ns.forEach(n => selRemove(lay.page, n));
      else ns.forEach(n => selAdd(lay.page, n));
      selChanged();
      return;
    }
    const r = e.target.closest('.sel-rune');
    if (!r) return;
    if (sel.suppressClick) { sel.suppressClick = false; return; }
    const page = sel.page, n = Number(r.dataset.n);
    if (e.shiftKey && sel.anchor && sel.anchor.page === page) {
      const range = selRangeNs(sel.anchor.n, n);
      if (!(e.ctrlKey || e.metaKey || sel.addMode)) sel.items = sel.items.filter(x => x.page !== page);
      range.forEach(x => selAdd(page, x));
    } else if (e.ctrlKey || e.metaKey) {
      if (selHas(page, n)) selRemove(page, n); else selAdd(page, n);
      sel.anchor = { page, n };
    } else if (sel.addMode) {
      selAdd(page, n);
      sel.anchor = { page, n };
    } else {
      sel.items = [{ page, n }];
      sel.anchor = { page, n };
    }
    selChanged();
  });
}

document.addEventListener('mouseup', () => {
  if (sel.drag) {
    if (sel.drag.moved) {
      sel.suppressClick = true;
      sel.anchor = { page: sel.page, n: sel.drag.startN };
      setTimeout(() => { sel.suppressClick = false; }, 0);
    }
    sel.drag = null;
  }
});

// ---- typed ranges ----
async function parseRangeSpec(spec, defaultPage) {
  const out = [];
  const parts = String(spec).split(/[,;]+/).map(s => s.trim()).filter(Boolean);
  if (!parts.length) throw new Error('empty range');
  for (let part of parts) {
    let page = defaultPage;
    const pm = part.match(/^P\s*(\d+)\s*:\s*(.*)$/i);
    if (pm) { page = Number(pm[1]); part = pm[2].trim(); }
    const lay = await selLayout(page).catch(() => null);
    if (!lay) throw new Error(`page ${page} has no transcription`);
    const lineRunes = {};
    for (const ln of lay.lines) lineRunes[ln.line] = ln.items.filter(it => it.t === 'rune');
    const at = (line, k) => {
      const arr = lineRunes[line];
      if (!arr) throw new Error(`page ${page} has no line ${line}`);
      if (k < 1 || k > arr.length) throw new Error(`line ${line} of page ${page} has ${arr.length} runes (asked for ${k})`);
      return arr[k - 1].n;
    };
    const wholeLine = (line) => {
      const arr = lineRunes[line];
      if (!arr) throw new Error(`page ${page} has no line ${line}`);
      return arr.map(r => r.n);
    };
    let m;
    const push = (ns) => ns.forEach(n => out.push({ page, n }));
    const span = (a, b) => { const lo = Math.min(a, b), hi = Math.max(a, b); const r = []; for (let n = lo; n <= hi; n++) r.push(n); return r; };
    if ((m = part.match(/^L\s*(\d+)\s*:\s*(\d+)\s*[-–]\s*L\s*(\d+)\s*:\s*(\d+)$/i))) {
      push(span(at(+m[1], +m[2]), at(+m[3], +m[4])));
    } else if ((m = part.match(/^L\s*(\d+)\s*:\s*(\d+)\s*[-–]\s*(\d+)$/i))) {
      push(span(at(+m[1], +m[2]), at(+m[1], +m[3])));
    } else if ((m = part.match(/^L\s*(\d+)\s*:\s*(\d+)$/i))) {
      push([at(+m[1], +m[2])]);
    } else if ((m = part.match(/^L\s*(\d+)\s*[-–]\s*L?\s*(\d+)$/i))) {
      const a = Math.min(+m[1], +m[2]), b = Math.max(+m[1], +m[2]);
      for (let l = a; l <= b; l++) push(wholeLine(l));
    } else if ((m = part.match(/^L\s*(\d+)$/i))) {
      push(wholeLine(+m[1]));
    } else if ((m = part.match(/^#?\s*(\d+)\s*[-–]\s*#?\s*(\d+)$/))) {
      const a = +m[1], b = +m[2];
      if (Math.min(a, b) < 1 || Math.max(a, b) > lay.runes) throw new Error(`page ${page} has ${lay.runes} runes`);
      push(span(a, b));
    } else if ((m = part.match(/^#?\s*(\d+)$/))) {
      const a = +m[1];
      if (a < 1 || a > lay.runes) throw new Error(`page ${page} has ${lay.runes} runes`);
      push([a]);
    } else {
      throw new Error(`cannot read "${part}"`);
    }
  }
  return out;
}

async function applyTypedRange(mode) {
  const spec = ($('#sel-range')?.value || '').trim();
  try {
    const got = await parseRangeSpec(spec, sel.page);
    if (mode === 'replace') {
      const pages = new Set(got.map(x => x.page));
      sel.items = sel.items.filter(x => !pages.has(x.page));
      got.forEach(x => selAdd(x.page, x.n));
    } else if (mode === 'add') {
      got.forEach(x => selAdd(x.page, x.n));
    } else {
      got.forEach(x => selRemove(x.page, x.n));
    }
    selChanged();
    toast(`${got.length} rune position${got.length === 1 ? '' : 's'} ${mode === 'remove' ? 'removed' : 'applied'}.`, 'ok');
  } catch (err) {
    toast('Range error: ' + err.message, 'error');
  }
}

// ---- readout ----
function selDetailed() {
  return sel.items.map(x => {
    const m = selRuneMap(x.page)[x.n];
    return m ? { ...m } : { page: x.page, n: x.n, r: '?', l: '?', i: 0, p: 0, line: '?', k: '?' };
  });
}
function selLatin(items) { return items.map(x => x.l).join(''); }

function renderSelReadout() {
  const host = $('#sel-readout');
  if (!host) return;
  const items = selDetailed();
  const count = items.length;
  const idxSum = items.reduce((a, x) => a + x.i, 0);
  const primeSum = items.reduce((a, x) => a + x.p, 0);
  const distinct = new Set(items.map(x => x.i)).size;
  const pages = [...new Set(items.map(x => x.page))];
  const runes = items.map(x => x.r).join('');
  const latinDash = items.map(x => x.l).join('-');
  const indices = items.map(x => x.i).join(' ');
  const primes = items.map(x => x.p).join(' ');
  const positions = items.map(x => `${x.page}:L${x.line}:${x.k}`).join(' ');
  host.innerHTML = `
    <div class="panel-head">
      <h2>Selection <span class="pill lead">${count} rune${count === 1 ? '' : 's'}</span> <span class="pill">${pages.length} page${pages.length === 1 ? '' : 's'}${pages.length ? ': master ' + pages.join(', ') : ''}</span></h2>
      <div class="row">
        <button class="primary sm" id="sel-use-input" ${count ? '' : 'disabled'}>Use as input</button>
        <button class="accent-btn sm" id="sel-use-key" ${count ? '' : 'disabled'}>Use as key</button>
        <button class="sm" id="sel-copy-runes" ${count ? '' : 'disabled'}>Copy runes</button>
        <button class="sm" id="sel-copy-latin" ${count ? '' : 'disabled'}>Copy Latin</button>
        <button class="sm" id="sel-copy-idx" ${count ? '' : 'disabled'}>Copy indices</button>
      </div>
    </div>
    <div class="grid-4" style="margin-bottom:12px">
      <div class="stat-card"><small>Runes</small><span class="stat-val">${count}</span></div>
      <div class="stat-card"><small>Distinct runes</small><span class="stat-val">${distinct}</span></div>
      <div class="stat-card ${isPrime(idxSum) ? 'lead' : ''}"><small>Index sum</small><span class="stat-val">${idxSum}${isPrime(idxSum) ? ' ★ prime' : ''}</span></div>
      <div class="stat-card ${isPrime(primeSum) ? 'lead' : ''}"><small>Prime sum</small><span class="stat-val">${primeSum}${isPrime(primeSum) ? ' ★ prime' : ''}</span></div>
    </div>
    <div class="sel-read-grid">
      <div><label class="field-label">Runes (selection order)</label><div class="sel-read-val runic" id="sel-out-runes">${esc(runes) || '<span class="muted">nothing selected</span>'}</div></div>
      <div><label class="field-label">Latin</label><div class="sel-read-val" id="sel-out-latin">${esc(latinDash)}</div></div>
      <div><label class="field-label">GP indices (0–28)</label><div class="sel-read-val" id="sel-out-idx">${esc(indices)}</div></div>
      <div><label class="field-label">Primes</label><div class="sel-read-val" id="sel-out-primes">${esc(primes)}</div></div>
      <div><label class="field-label">Positions (master page : line : rune in line)</label><div class="sel-read-val small" id="sel-out-pos">${esc(positions)}</div></div>
    </div>
  `;
  $('#sel-use-input').onclick = useSelectionAsInput;
  $('#sel-use-key').onclick = useSelectionAsKey;
  $('#sel-copy-runes').onclick = () => copyText(runes, 'Runes copied');
  $('#sel-copy-latin').onclick = () => copyText(selLatin(items), 'Latin copied');
  $('#sel-copy-idx').onclick = () => copyText(indices, 'Indices copied');
}

function useSelectionAsInput() {
  if (!sel.items.length) return;
  const items = selDetailed();
  state.chain.customInput = {
    items: sel.items.map(x => ({ page: x.page, n: x.n })),
    runes: items.map(x => x.r).join(''),
    latin: selLatin(items),
    pages: [...new Set(sel.items.map(x => x.page))],
  };
  go('workbench');
  toast(`Selection of ${sel.items.length} runes set as the chain input. Press Run to use it.`, 'ok');
}

function useSelectionAsKey() {
  if (!sel.items.length) return;
  const items = selDetailed();
  const latin = selLatin(items);
  const touched = [];
  for (const st of state.chain.steps) {
    st.params = st.params || {};
    if (st.step === 'vigenere' || st.step === 'beaufort') {
      st.params.key = latin;
      touched.push(st.step);
    } else if (st.step === 'stream') {
      st.params.source = 'word';
      st.params.key = latin;
      touched.push('stream (source=word)');
    } else if (st.step === 'autokey') {
      st.params.primer = latin;
      touched.push('autokey (primer)');
    }
  }
  let added = false;
  if (!touched.length) {
    state.chain.steps.push({ step: 'vigenere', enabled: true, params: { key: latin } });
    added = true;
  }
  go('workbench');
  toast(added ? `No key step in the chain, so a vigenere step with key ${latin} was added.` : `Key ${latin} put into: ${touched.join(', ')}.`, 'ok');
}

// ---- Chain Builder integration: custom input banner + payload ----
const _executeChainStep1 = executeChain;
executeChain = async function () {
  if (!state.chain.customInput) return _executeChainStep1();
  state.running = true;
  setStatus('Running LPKnife…', true);
  toast('');
  const btn = $('#btn-run-chain');
  if (btn) { btn.disabled = true; btn.textContent = '◉ Running…'; }
  try {
    const c = state.chain;
    const resp = await api('/api/run', {
      method: 'POST',
      body: JSON.stringify({
        pages: c.pages, concat: c.concat,
        letters: c.letters || null,
        input_items: c.customInput.items,
        rank: c.rank, top: c.top, skip_tried: false, log_tried: false, include_solved: Boolean(c.include_solved),
        steps: c.steps.filter(s => s.enabled).map(s => ({ step: s.step, params: s.params })),
      }),
    });
    state.runResponse = resp;
    state.selectedResultIdx = 0;
    const sm = resp.summary;
    toast(`Done in ${sm.elapsed_ms} ms — ${sm.executed} executed on the custom selection.`, 'ok');
    renderWorkbench();
  } catch (err) {
    toast('Run error: ' + err.message, 'error');
  } finally {
    state.running = false;
    setStatus('LPK Engine Ready', false);
    const b2 = $('#btn-run-chain');
    if (b2) { b2.disabled = false; b2.textContent = '▶ Run Chain / Sweep'; }
  }
};

const _renderWorkbenchStep1 = renderWorkbench;
renderWorkbench = function () {
  _renderWorkbenchStep1();
  const ci = state.chain.customInput;
  if (!ci) return;
  const anchor = $('#view .panel');
  if (!anchor) return;
  const div = document.createElement('div');
  div.className = 'panel sel-custom-banner';
  div.innerHTML = `
    <div class="panel-head">
      <h2>Custom input from Rune Select <span class="pill lead">${ci.items.length} runes</span> <span class="pill">master page${ci.pages.length === 1 ? '' : 's'} ${ci.pages.join(', ')}</span></h2>
      <div class="row">
        <button class="sm" id="ci-edit">Edit in Rune Select</button>
        <button class="sm danger" id="ci-clear">Use page input instead</button>
      </div>
    </div>
    <div class="sel-read-val runic">${esc(ci.runes)}</div>
    <div class="sel-read-val">${esc(ci.latin)}</div>
    <div class="step-doc">Runs use exactly these runes, in selection order. Original separators are kept between runes that are neighbours on the same page; a “-” is put between non-neighbours and a “&amp;” where the page changes. The Pages / Rune Slice / Lines fields above are ignored while this is set, and custom-selection runs are not written to the tried log.</div>
  `;
  anchor.parentNode.insertBefore(div, anchor);
  $('#ci-edit').onclick = () => go('select');
  $('#ci-clear').onclick = () => { state.chain.customInput = null; renderWorkbench(); };
  const term = $('#view .rail-terminal span');
  if (term) term.textContent = `INPUT · Rune Select custom selection (${ci.items.length} runes)`;
};
// =========================================================================
// 08 · PAGE OVERLAY (layer view)
// Coordinates are always full-resolution source pixels (2400x3600), even when half-size images are shown.
// Layer transform: source -> flip -> scale -> rotate about the image centre -> translate by (dx, dy).
// With rotation 0, scale 1 and no flip, a source pixel (x, y) lands at (x + dx, y + dy) of the base.
// =========================================================================
const OV_STORE = 'lpknife_overlay_presets_v1';
const OV_STATE_STORE = 'lpknife_overlay_current_v1';
const OV_BLENDS = [['normal', 'source-over'], ['multiply', 'multiply'], ['difference', 'difference'], ['screen', 'screen']];

const OV_TINT_MODES = ['none', 'ink', 'multiply'];
const OV_TINT_PALETTE = ['#c0392b', '#2471a3', '#1e8449', '#d68910', '#7d3c98', '#148f77', '#c0396b', '#1a5276'];

function ovLayer(image, extra = {}) {
  const pal = (typeof ovPalette === 'function') ? ovPalette(0) : { black: '#1b4f72', red: '#5dade2' };
  return {
    image, visible: true, locked: false, opacity: 1, rotation: 0, flipH: false, flipV: false,
    scale: 1, scaleX: 1, scaleY: 1, nonUniform: false, dx: 0, dy: 0, blend: 'normal',
    tint: '', tintMode: 'none', label: '',
    removeBg: true, useTransparent: false,
    bgThreshold: (typeof OV_BG_THRESHOLD === 'number' ? OV_BG_THRESHOLD : 188),
    bgSoftness: (typeof OV_BG_SOFTNESS === 'number' ? OV_BG_SOFTNESS : 36),
    colorMode: 'recolor', blackInk: pal.black, redInk: pal.red,
    ...extra,
  };
}

function ovEmptyFigure() {
  return {
    title: '', subtitle: '', showTitle: true, showLegend: false, legendTitle: 'Layers',
    showGuides: true, showMarkers: true, guides: [], markers: [],
  };
}

const OV_BUILTIN = [
  {
    name: 'Jon: image 66 shifted (-762, +564) onto image 49',
    builtin: true,
    note: 'image 49 (master 48) fixed; image 66 (master 65) shifted dx=-762, dy=+564, same scale, no rotation.',
    layers: [
      ovLayer(49, { opacity: 1, removeBg: false, colorMode: 'original' }),
      ovLayer(66, { opacity: 0.6, dx: -762, dy: 564, blend: 'multiply', removeBg: false, colorMode: 'original' }),
    ],
  },
];

const ov = {
  images: null,
  layers: [
    ovLayer(49, { opacity: 1, colorMode: 'original', blackInk: '#1a1a1a', redInk: '#c0392b', useTransparent: true, removeBg: false }),
    ovLayer(66, {
      opacity: 0.85, dx: -762, dy: 564, blend: 'normal',
      colorMode: 'recolor', blackInk: '#196f3d', redInk: '#7dcea0',
      useTransparent: true, removeBg: false,
    }),
  ],
  selected: 1,
  zoom: 0.2,
  panX: 0,
  panY: 0,
  half: true,
  background: 'white',
  imgs: {},        // key -> HTMLImageElement
  drag: null,
  cursor: null,    // {sx, sy} canvas CSS px
  presets: [],
  canvas: null,
  figure: ovEmptyFigure(),
  tintCache: {},
  handle: null,
};

function ovLoadPresets() {
  try { ov.presets = JSON.parse(localStorage.getItem(OV_STORE) || '[]'); } catch (e) { ov.presets = []; }
  if (!Array.isArray(ov.presets)) ov.presets = [];
}
function ovSavePresets() {
  try { localStorage.setItem(OV_STORE, JSON.stringify(ov.presets)); } catch (e) { toast('Could not save presets to localStorage.', 'error'); }
}
function ovSaveCurrent() {
  try {
    localStorage.setItem(OV_STATE_STORE, JSON.stringify({ layers: ov.layers, selected: ov.selected, half: ov.half, background: ov.background, figure: ov.figure }));
  } catch (e) { /* ignore */ }
}
function ovLoadCurrent() {
  try {
    const s = JSON.parse(localStorage.getItem(OV_STATE_STORE) || 'null');
    if (s && Array.isArray(s.layers) && s.layers.length) {
      ov.layers = s.layers.map(l => ovSanitizeLayer(l));
      ov.selected = Math.min(Math.max(0, s.selected | 0), ov.layers.length - 1);
      if (typeof s.half === 'boolean') ov.half = s.half;
      if (s.background) ov.background = s.background;
      if (s.figure) ov.figure = ovSanitizeFigure(s.figure);
    }
  } catch (e) { /* ignore */ }
}
ovLoadPresets();
ovLoadCurrent();

function ovNum(v, d) { const n = Number(v); return Number.isFinite(n) ? n : d; }
function ovHex(v, fallback = '') {
  const s = String(v || '').trim();
  const m = s.match(/^#?([0-9a-fA-F]{6})$/);
  return m ? ('#' + m[1].toLowerCase()) : fallback;
}
function ovSanitizeGuide(g) {
  g = g || {};
  return {
    axis: g.axis === 'v' ? 'v' : 'h',
    pos: ovNum(g.pos, 0),
    label: String(g.label || '').slice(0, 40),
    color: ovHex(g.color, '#3d6cb3'),
    width: Math.min(20, Math.max(0.5, ovNum(g.width, 2))),
  };
}
function ovSanitizeMarker(m) {
  m = m || {};
  return {
    x: ovNum(m.x, 0),
    y: ovNum(m.y, 0),
    color: ovHex(m.color, '#c0392b'),
    label: String(m.label || '').slice(0, 80),
    labelDx: ovNum(m.labelDx, 36),
    labelDy: ovNum(m.labelDy, -28),
    r: Math.min(80, Math.max(2, ovNum(m.r, 10))),
  };
}
function ovSanitizeFigure(f) {
  const base = ovEmptyFigure();
  if (!f || typeof f !== 'object') return base;
  return {
    title: String(f.title || '').slice(0, 160),
    subtitle: String(f.subtitle || '').slice(0, 240),
    showTitle: f.showTitle !== false,
    showLegend: !!f.showLegend,
    legendTitle: String(f.legendTitle || 'Layers').slice(0, 80),
    showGuides: f.showGuides !== false,
    showMarkers: f.showMarkers !== false,
    guides: Array.isArray(f.guides) ? f.guides.slice(0, 80).map(ovSanitizeGuide) : [],
    markers: Array.isArray(f.markers) ? f.markers.slice(0, 200).map(ovSanitizeMarker) : [],
  };
}
function ovSanitizeLayer(l) {
  l = l || {};
  const blend = OV_BLENDS.some(b => b[0] === l.blend) ? l.blend : 'normal';
  const tint = ovHex(l.tint, '');
  let tintMode = OV_TINT_MODES.includes(l.tintMode) ? l.tintMode : 'none';
  if (tintMode !== 'none' && !tint) tintMode = 'none';
  const scale = Math.max(0.01, ovNum(l.scale, 1));
  const hasXY = l.scaleX != null || l.scaleY != null;
  const nonUniform = l.nonUniform != null ? !!l.nonUniform : (hasXY && Math.abs(ovNum(l.scaleX, scale) - ovNum(l.scaleY, scale)) > 1e-9);
  const scaleX = nonUniform ? Math.max(0.01, ovNum(l.scaleX, scale)) : scale;
  const scaleY = nonUniform ? Math.max(0.01, ovNum(l.scaleY, scale)) : scale;
  const pal = (typeof ovPalette === 'function') ? ovPalette(0) : { black: '#1b4f72', red: '#5dade2' };
  const colorMode = (l.colorMode === 'recolor' || l.colorMode === 'original') ? l.colorMode : 'original';
  const dx = l.dx != null ? ovNum(l.dx, 0) : ovNum(l.x, 0);
  const dy = l.dy != null ? ovNum(l.dy, 0) : ovNum(l.y, 0);
  return {
    image: Math.min(74, Math.max(0, Math.round(ovNum(l.image, 0)))),
    visible: l.visible !== false,
    locked: !!l.locked,
    opacity: Math.min(1, Math.max(0, ovNum(l.opacity, 1))),
    rotation: ovNum(l.rotation, 0),
    flipH: !!l.flipH,
    flipV: !!l.flipV,
    scale,
    scaleX,
    scaleY,
    nonUniform,
    dx,
    dy,
    blend,
    tint,
    tintMode,
    removeBg: l.removeBg == null ? false : !!l.removeBg,
    useTransparent: !!l.useTransparent,
    bgThreshold: Math.min(255, Math.max(1, ovNum(l.bgThreshold, typeof OV_BG_THRESHOLD === 'number' ? OV_BG_THRESHOLD : 188))),
    bgSoftness: Math.min(120, Math.max(1, ovNum(l.bgSoftness, typeof OV_BG_SOFTNESS === 'number' ? OV_BG_SOFTNESS : 36))),
    colorMode,
    blackInk: ovHex(l.blackInk, colorMode === 'recolor' ? pal.black : ''),
    redInk: ovHex(l.redInk, colorMode === 'recolor' ? pal.red : ''),
    label: String(l.label || '').slice(0, 80),
  };
}

function ovImageLabel(i) {
  const info = ov.images && ov.images.images.find(x => x.image === i);
  const m = info ? info.master : masterForImage(i);
  return `img ${pad2(i)}` + (m == null ? (i === 0 ? ' (cover)' : ' (chapter title)') : ` · master ${m}`) + (info && m != null && !info.has_runes ? ' (no runes)' : '');
}

function ovImgKey(i, transparent) { return `${pad2(i)}_${ov.half ? 'half' : 'full'}_${transparent ? 't' : 'j'}`; }
function ovGetImage(i, transparent) {
  const key = ovImgKey(i, transparent);
  if (!ov.imgs[key]) {
    const img = new Image();
    img.onload = () => ovDraw();
    img.onerror = () => { img.failed = true; ovDraw(); };
    const ext = transparent ? 'png' : 'jpg';
    img.src = `/api/images/${pad2(i)}.${ext}${ov.half ? '?size=half' : ''}`;
    ov.imgs[key] = img;
  }
  return ov.imgs[key];
}

// source pixel -> world (base) pixel
function ovToWorld(l, sx, sy) {
  const cx = IMG_W / 2, cy = IMG_H / 2;
  let x = (sx - cx) * (l.flipH ? -1 : 1) * ovScaleX(l);
  let y = (sy - cy) * (l.flipV ? -1 : 1) * ovScaleY(l);
  const a = l.rotation * Math.PI / 180;
  const rx = x * Math.cos(a) - y * Math.sin(a);
  const ry = x * Math.sin(a) + y * Math.cos(a);
  return [rx + cx + l.dx, ry + cy + l.dy];
}
// world pixel -> source pixel of layer
function ovToSource(l, wx, wy) {
  const cx = IMG_W / 2, cy = IMG_H / 2;
  const x = wx - cx - l.dx, y = wy - cy - l.dy;
  const a = -l.rotation * Math.PI / 180;
  let rx = x * Math.cos(a) - y * Math.sin(a);
  let ry = x * Math.sin(a) + y * Math.cos(a);
  rx = rx / ovScaleX(l) * (l.flipH ? -1 : 1);
  ry = ry / ovScaleY(l) * (l.flipV ? -1 : 1);
  return [rx + cx, ry + cy];
}
function ovCanvasToWorld(sx, sy) { return [(sx - ov.panX) / ov.zoom, (sy - ov.panY) / ov.zoom]; }

function ovFit() {
  const c = ov.canvas;
  if (!c) return;
  const w = c.clientWidth, h = c.clientHeight;
  // bounds of all layers' corners
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const l of ov.layers) {
    for (const [x, y] of [[0, 0], [IMG_W, 0], [0, IMG_H], [IMG_W, IMG_H]]) {
      const [wx, wy] = ovToWorld(l, x, y);
      minX = Math.min(minX, wx); maxX = Math.max(maxX, wx);
      minY = Math.min(minY, wy); maxY = Math.max(maxY, wy);
    }
  }
  if (!Number.isFinite(minX)) { minX = 0; minY = 0; maxX = IMG_W; maxY = IMG_H; }
  const z = Math.min(w / (maxX - minX), h / (maxY - minY)) * 0.96;
  ov.zoom = z;
  ov.panX = (w - (maxX - minX) * z) / 2 - minX * z;
  ov.panY = (h - (maxY - minY) * z) / 2 - minY * z;
  ovDraw();
}

function ovDraw() {
  const c = ov.canvas;
  if (!c || !c.isConnected) return;
  const dpr = window.devicePixelRatio || 1;
  const w = c.clientWidth, h = c.clientHeight;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
    c.width = Math.round(w * dpr);
    c.height = Math.round(h * dpr);
  }
  const g = c.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const paperGone = ov.layers.some(l => l.visible && (l.removeBg || l.useTransparent));
  if (paperGone && ov.background === 'white') ovFillChecker(g, w, h);
  else {
    g.fillStyle = ov.background === 'black' ? '#000' : (ov.background === 'gray' ? '#808080' : '#fff');
    g.fillRect(0, 0, w, h);
  }
  g.imageSmoothingEnabled = true;
  g.imageSmoothingQuality = 'high';

  ov.layers.forEach((l, idx) => {
    if (!l.visible) return;
    const img = ovGetImage(l.image, l.useTransparent);
    const cx = IMG_W / 2, cy = IMG_H / 2;
    g.save();
    g.beginPath(); g.rect(0, 0, w, h); g.clip();
    g.translate(ov.panX, ov.panY);
    g.scale(ov.zoom, ov.zoom);
    g.translate(cx + l.dx, cy + l.dy);
    g.rotate(l.rotation * Math.PI / 180);
    g.scale((l.flipH ? -1 : 1) * ovScaleX(l), (l.flipV ? -1 : 1) * ovScaleY(l));
    g.translate(-cx, -cy);
    g.globalAlpha = l.opacity;
    g.globalCompositeOperation = (OV_BLENDS.find(b => b[0] === l.blend) || OV_BLENDS[0])[1];
    if (img.complete && img.naturalWidth) {
      const src = (typeof ovLayerDrawSource === 'function') ? ovLayerDrawSource(l, img, ovImgKey(l.image, l.useTransparent)) : img;
      const sw = src.naturalWidth || src.width, sh = src.naturalHeight || src.height;
      g.drawImage(src, 0, 0, sw, sh, 0, 0, IMG_W, IMG_H);
    }
    g.restore();
    if (idx === ov.selected && l.visible) ovDrawLayerHandles(g, l);
  });
  ovUpdateCursorReadout();
  const zi = $('#ov-zoom-label');
  if (zi) zi.textContent = `${Math.round(ov.zoom * 1000) / 10}%`;
}

function ovFillChecker(g, w, h) {
  const size = 12;
  for (let y = 0; y < h; y += size) {
    for (let x = 0; x < w; x += size) {
      g.fillStyle = ((x / size + y / size) & 1) ? '#d0d0d0' : '#f4f4f4';
      g.fillRect(x, y, size, size);
    }
  }
}

function ovHandlePoints(l) {
  const corners = [[0, 0], [IMG_W, 0], [IMG_W, IMG_H], [0, IMG_H]];
  const mids = [[IMG_W / 2, 0], [IMG_W, IMG_H / 2], [IMG_W / 2, IMG_H], [0, IMG_H / 2]];
  const toScreen = (sx, sy) => {
    const [wx, wy] = ovToWorld(l, sx, sy);
    return [wx * ov.zoom + ov.panX, wy * ov.zoom + ov.panY];
  };
  const handles = [];
  corners.forEach((p, i) => handles.push({ id: 'c' + i, kind: 'scale', ...{ x: toScreen(p[0], p[1])[0], y: toScreen(p[0], p[1])[1] } }));
  if (l.nonUniform) {
    mids.forEach((p, i) => handles.push({ id: 'e' + i, kind: i % 2 === 0 ? 'scaleY' : 'scaleX', x: toScreen(p[0], p[1])[0], y: toScreen(p[0], p[1])[1] }));
  }
  const top = toScreen(IMG_W / 2, 0);
  const centre = toScreen(IMG_W / 2, IMG_H / 2);
  const vx = top[0] - centre[0], vy = top[1] - centre[1];
  const len = Math.hypot(vx, vy) || 1;
  handles.push({ id: 'rot', kind: 'rotate', x: top[0] + vx / len * 28, y: top[1] + vy / len * 28, tx: top[0], ty: top[1] });
  return handles;
}

function ovDrawLayerHandles(g, l) {
  g.save();
  g.setTransform(window.devicePixelRatio || 1, 0, 0, window.devicePixelRatio || 1, 0, 0);
  g.strokeStyle = l.locked ? '#95a5a6' : '#2ecc71';
  g.lineWidth = 2;
  g.setLineDash([8, 6]);
  g.beginPath();
  [[0, 0], [IMG_W, 0], [IMG_W, IMG_H], [0, IMG_H]].forEach(([x, y], k) => {
    const [wx, wy] = ovToWorld(l, x, y);
    const sx = wx * ov.zoom + ov.panX, sy = wy * ov.zoom + ov.panY;
    if (k === 0) g.moveTo(sx, sy); else g.lineTo(sx, sy);
  });
  g.closePath();
  g.stroke();
  g.setLineDash([]);
  if (!l.locked) {
    const handles = ovHandlePoints(l);
    const rot = handles.find(h => h.id === 'rot');
    if (rot) {
      g.beginPath();
      g.moveTo(rot.tx, rot.ty);
      g.lineTo(rot.x, rot.y);
      g.stroke();
    }
    for (const h of handles) {
      g.beginPath();
      if (h.kind === 'rotate') g.arc(h.x, h.y, 7, 0, Math.PI * 2);
      else g.rect(h.x - 5, h.y - 5, 10, 10);
      g.fillStyle = '#ffffff';
      g.fill();
      g.stroke();
    }
  }
  g.restore();
}

function ovHitHandle(sx, sy) {
  const l = ov.layers[ov.selected];
  if (!l || !l.visible || l.locked) return null;
  for (const h of ovHandlePoints(l)) {
    if (Math.hypot(sx - h.x, sy - h.y) <= 10) return h;
  }
  return null;
}

function ovUpdateCursorReadout() {
  const el = $('#ov-cursor');
  if (!el) return;
  if (!ov.cursor) { el.textContent = 'Cursor: move over the canvas'; return; }
  const [wx, wy] = ovCanvasToWorld(ov.cursor.sx, ov.cursor.sy);
  const parts = ov.layers.map((l, i) => {
    const [sx, sy] = ovToSource(l, wx, wy);
    const inside = sx >= 0 && sy >= 0 && sx <= IMG_W && sy <= IMG_H;
    return `<span class="${i === ov.selected ? 'ov-cur-sel' : ''}${inside ? '' : ' ov-cur-out'}">L${i + 1} img ${pad2(l.image)}: ${Math.round(sx)}, ${Math.round(sy)}${inside ? '' : ' (outside)'}</span>`;
  });
  el.innerHTML = `<span>base: ${Math.round(wx)}, ${Math.round(wy)}</span>` + parts.join('');
}

function ovHitLayer(sx, sy) {
  const [wx, wy] = ovCanvasToWorld(sx, sy);
  for (let i = ov.layers.length - 1; i >= 0; i--) {
    const l = ov.layers[i];
    if (!l.visible) continue;
    const [x, y] = ovToSource(l, wx, wy);
    if (x >= 0 && y >= 0 && x <= IMG_W && y <= IMG_H) return i;
  }
  return -1;
}

async function renderOverlayTab() {
  const view = $('#view');
  if (!ov.images) {
    try { ov.images = await api('/api/images'); } catch (e) { ov.images = { images: [], half_available: false }; }
  }
  const noImages = !ov.images.images || !ov.images.images.length;
  view.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Page Overlay <span class="pill">layers · paper off · ink colours · transform handles</span></h2>
        <div class="row">
          <button class="sm" id="ov-fit">Fit</button>
          <button class="sm" id="ov-zoom-in">Zoom +</button>
          <button class="sm" id="ov-zoom-out">Zoom −</button>
          <span class="pill" id="ov-zoom-label"></span>
          <label class="check-inline"><input type="checkbox" id="ov-half" ${ov.half ? 'checked' : ''} ${ov.images.half_available ? '' : 'disabled'}> Half-size images (faster)</label>
          <label class="check-inline">Background
            <select id="ov-bg">${['white', 'gray', 'black'].map(b => `<option ${ov.background === b ? 'selected' : ''}>${b}</option>`).join('')}</select>
          </label>
        </div>
      </div>
      ${noImages ? '<p class="step-doc">No page images found. Set LPKNIFE_IMAGES to the folder with 00.jpg–74.jpg.</p>' : ''}
      <p class="step-doc">Drag the selected layer to move it (hold Shift and drag, or drag with the right/middle button, to pan the view). Corner handles scale; the round handle above the page rotates. Mouse wheel zooms at the cursor. Arrow keys nudge the selected layer by 1 px (Shift: 10 px). Offsets, cursor positions and nudges are in full-resolution source pixels (2400×3600). Rotation turns a layer about its centre; with no rotation, flip or scaling, a source pixel (x, y) lands at (x + dx, y + dy). Remove paper makes the page background clear so opacity only affects the ink. Lock a layer to keep its transform still.</p>
      <div class="ov-layout">
        <div class="ov-canvas-wrap">
          <canvas id="ov-canvas" tabindex="0"></canvas>
          <div class="ov-cursor" id="ov-cursor"></div>
        </div>
        <div class="ov-side">
          <div class="row-between"><b>Layers</b> <button class="sm" id="ov-add-layer">+ Add layer</button></div>
          <div id="ov-layers"></div>
          <div class="ov-presets">
            <b>Presets</b>
            <div class="row" style="margin-top:6px">
              <select id="ov-preset-pick" style="flex:1;min-width:140px"></select>
              <button class="sm" id="ov-preset-load">Load</button>
              <button class="sm danger" id="ov-preset-del">Delete</button>
            </div>
            <div class="row" style="margin-top:6px">
              <input type="text" id="ov-preset-name" placeholder="Preset name" style="flex:1;min-width:120px">
              <button class="sm" id="ov-preset-save">Save current</button>
            </div>
            <div class="row" style="margin-top:6px">
              <button class="sm" id="ov-preset-export">Export JSON</button>
              <label class="sm-file">Import JSON <input type="file" id="ov-preset-import" accept="application/json,.json"></label>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
  ov.canvas = $('#ov-canvas');
  renderOvLayers();
  renderOvPresetList();
  bindOvCanvas();
  $('#ov-fit').onclick = ovFit;
  $('#ov-zoom-in').onclick = () => ovZoomAt(1.25);
  $('#ov-zoom-out').onclick = () => ovZoomAt(0.8);
  $('#ov-half').onchange = (e) => { ov.half = e.target.checked; ovSaveCurrent(); ovDraw(); };
  $('#ov-bg').onchange = (e) => { ov.background = e.target.value; ovSaveCurrent(); ovDraw(); };
  $('#ov-add-layer').onclick = () => {
    const last = ov.layers[ov.layers.length - 1];
    const pal = ovPalette(ov.layers.length);
    ov.layers.push(ovLayer(last ? last.image : 49, {
      opacity: 0.7, removeBg: false, useTransparent: true, colorMode: 'recolor', blackInk: pal.black, redInk: pal.red,
    }));
    ov.selected = ov.layers.length - 1;
    ovSaveCurrent(); renderOvLayers(); ovDraw();
  };
  $('#ov-preset-load').onclick = ovPresetLoad;
  $('#ov-preset-del').onclick = ovPresetDelete;
  $('#ov-preset-save').onclick = ovPresetSave;
  $('#ov-preset-export').onclick = ovPresetExport;
  $('#ov-preset-import').onchange = ovPresetImport;
  requestAnimationFrame(() => { ovFit(); });
}

function ovZoomAt(factor, sx, sy) {
  const c = ov.canvas;
  if (!c) return;
  if (sx == null) { sx = c.clientWidth / 2; sy = c.clientHeight / 2; }
  const [wx, wy] = ovCanvasToWorld(sx, sy);
  ov.zoom = Math.min(8, Math.max(0.02, ov.zoom * factor));
  ov.panX = sx - wx * ov.zoom;
  ov.panY = sy - wy * ov.zoom;
  ovDraw();
}

function renderOvLayers() {
  const host = $('#ov-layers');
  if (!host) return;
  const imgs = (ov.images && ov.images.images) || [];
  // show top layer first
  const order = ov.layers.map((_, i) => i).reverse();
  host.innerHTML = order.map(i => {
    const l = ov.layers[i];
    return `
    <div class="ov-layer ${i === ov.selected ? 'selected' : ''}" data-layer="${i}">
      <div class="row-between">
        <label class="check-inline"><input type="radio" name="ov-sel" class="ov-select" ${i === ov.selected ? 'checked' : ''}> <b>Layer ${i + 1}</b> <small>${i === ov.layers.length - 1 ? 'top' : (i === 0 ? 'bottom' : '')}</small></label>
        <div class="row" style="gap:4px">
          <label class="check-inline"><input type="checkbox" class="ov-visible" ${l.visible ? 'checked' : ''}> show</label>
          <label class="check-inline"><input type="checkbox" class="ov-locked" ${l.locked ? 'checked' : ''}> lock</label>
          <button class="sm ov-up" title="Move up (draw later)" ${i === ov.layers.length - 1 ? 'disabled' : ''}>↑</button>
          <button class="sm ov-down" title="Move down" ${i === 0 ? 'disabled' : ''}>↓</button>
          <button class="sm ov-dup" title="Duplicate">⧉</button>
          <button class="sm danger ov-del" title="Remove" ${ov.layers.length <= 1 ? 'disabled' : ''}>✕</button>
        </div>
      </div>
      <div class="ov-grid">
        <label>Page <select class="ov-image">${imgs.map(im => `<option value="${im.image}" ${im.image === l.image ? 'selected' : ''}>${esc(ovImageLabel(im.image))}</option>`).join('')}</select></label>
        <label>Blend <select class="ov-blend">${OV_BLENDS.map(b => `<option value="${b[0]}" ${l.blend === b[0] ? 'selected' : ''}>${b[0]}</option>`).join('')}</select></label>
        <label class="ov-span check-inline"><input type="checkbox" class="ov-transparent" ${l.useTransparent ? 'checked' : ''}> Use pre-made transparent page</label>
        <label class="ov-span check-inline"><input type="checkbox" class="ov-removebg" ${l.removeBg ? 'checked' : ''} ${l.useTransparent ? 'disabled' : ''}> Remove paper (live matte; white background becomes clear)</label>
        <label class="ov-span">Paper threshold <input type="range" class="ov-bg-thr" min="120" max="250" step="1" value="${l.bgThreshold}"> <span class="ov-bg-thr-val">${Math.round(l.bgThreshold)}</span></label>
        <label class="ov-span">Edge softness <input type="range" class="ov-bg-soft" min="4" max="80" step="1" value="${l.bgSoftness}"> <span class="ov-bg-soft-val">${Math.round(l.bgSoftness)}</span></label>
        <label>Colours <select class="ov-colormode"><option value="original" ${l.colorMode !== 'recolor' ? 'selected' : ''}>original</option><option value="recolor" ${l.colorMode === 'recolor' ? 'selected' : ''}>recolour ink</option></select></label>
        <label>Black ink <input type="color" class="ov-blackink" value="${l.blackInk || ovPalette(i).black}"></label>
        <label>Red ink <input type="color" class="ov-redink" value="${l.redInk || ovPalette(i).red}"></label>
        <label>Tint <input type="color" class="ov-tint" value="${l.tint || OV_TINT_PALETTE[i % OV_TINT_PALETTE.length]}"></label>
        <label>Tint mode <select class="ov-tintmode">${OV_TINT_MODES.map(m => `<option value="${m}" ${l.tintMode === m ? 'selected' : ''}>${m === 'none' ? 'off' : m}</option>`).join('')}</select></label>
        <label class="ov-span">Legend label <input type="text" class="ov-label" maxlength="80" value="${esc(l.label || '')}" placeholder="optional, shown in the legend"></label>
        <label class="ov-span">Opacity <input type="range" class="ov-opacity" min="0" max="1" step="0.01" value="${l.opacity}"> <span class="ov-op-val">${Math.round(l.opacity * 100)}%</span></label>
        <label class="ov-span">Rotation° <input type="number" class="ov-rot" step="0.1" value="${l.rotation}">
          <span class="row" style="gap:3px;display:inline-flex">
            <button class="sm ov-rot-btn" data-d="-90">−90</button><button class="sm ov-rot-btn" data-d="90">+90</button><button class="sm ov-rot-btn" data-d="180">180</button><button class="sm ov-rot-zero">0</button>
          </span></label>
        <label class="check-inline"><input type="checkbox" class="ov-fliph" ${l.flipH ? 'checked' : ''}> Flip horizontal (mirror)</label>
        <label class="check-inline"><input type="checkbox" class="ov-flipv" ${l.flipV ? 'checked' : ''}> Flip vertical</label>
        <label class="check-inline ov-span"><input type="checkbox" class="ov-nonuniform" ${l.nonUniform ? 'checked' : ''}> Non-uniform scale</label>
        <label>Scale <input type="number" class="ov-scale" step="0.01" min="0.01" value="${l.scale}" ${l.nonUniform ? 'disabled' : ''}></label>
        <label>Scale X <input type="number" class="ov-scalex" step="0.01" min="0.01" value="${l.scaleX}" ${l.nonUniform ? '' : 'disabled'}></label>
        <label>Scale Y <input type="number" class="ov-scaley" step="0.01" min="0.01" value="${l.scaleY}" ${l.nonUniform ? '' : 'disabled'}></label>
        <label>x (dx) <input type="number" class="ov-dx" step="1" value="${l.dx}"></label>
        <label>y (dy) <input type="number" class="ov-dy" step="1" value="${l.dy}"></label>
        <button class="sm ov-reset" title="Reset rotation, flips, scale and offsets">Reset transform</button>
      </div>
    </div>`;
  }).join('');

  $$('#ov-layers .ov-layer').forEach(card => {
    const i = Number(card.dataset.layer);
    const l = ov.layers[i];
    const upd = () => { ovSaveCurrent(); ovDraw(); };
    card.querySelector('.ov-select').onchange = () => { ov.selected = i; renderOvLayers(); ovDraw(); };
    card.addEventListener('mousedown', (e) => {
      if (i !== ov.selected && !e.target.closest('button, input, select')) { ov.selected = i; renderOvLayers(); ovDraw(); }
    });
    card.querySelector('.ov-visible').onchange = (e) => { l.visible = e.target.checked; upd(); };
    card.querySelector('.ov-locked').onchange = (e) => { l.locked = e.target.checked; upd(); };
    card.querySelector('.ov-image').onchange = (e) => { l.image = Number(e.target.value); upd(); };
    card.querySelector('.ov-blend').onchange = (e) => { l.blend = e.target.value; upd(); };
    card.querySelector('.ov-transparent').onchange = (e) => {
      l.useTransparent = e.target.checked;
      if (l.useTransparent) l.removeBg = false;
      ov.tintCache = {};
      renderOvLayers();
      upd();
    };
    card.querySelector('.ov-removebg').onchange = (e) => { l.removeBg = e.target.checked; if (l.removeBg) l.useTransparent = false; ov.tintCache = {}; renderOvLayers(); upd(); };
    card.querySelector('.ov-bg-thr').oninput = (e) => { l.bgThreshold = ovNum(e.target.value, 188); card.querySelector('.ov-bg-thr-val').textContent = Math.round(l.bgThreshold); ov.tintCache = {}; upd(); };
    card.querySelector('.ov-bg-soft').oninput = (e) => { l.bgSoftness = ovNum(e.target.value, 36); card.querySelector('.ov-bg-soft-val').textContent = Math.round(l.bgSoftness); ov.tintCache = {}; upd(); };
    card.querySelector('.ov-colormode').onchange = (e) => {
      l.colorMode = e.target.value;
      if (l.colorMode === 'recolor') {
        if (!l.blackInk) l.blackInk = card.querySelector('.ov-blackink').value;
        if (!l.redInk) l.redInk = card.querySelector('.ov-redink').value;
      }
      ov.tintCache = {};
      upd();
    };
    card.querySelector('.ov-blackink').oninput = (e) => { l.blackInk = e.target.value; l.colorMode = 'recolor'; card.querySelector('.ov-colormode').value = 'recolor'; ov.tintCache = {}; upd(); };
    card.querySelector('.ov-redink').oninput = (e) => { l.redInk = e.target.value; l.colorMode = 'recolor'; card.querySelector('.ov-colormode').value = 'recolor'; ov.tintCache = {}; upd(); };
    card.querySelector('.ov-nonuniform').onchange = (e) => {
      l.nonUniform = e.target.checked;
      if (!l.nonUniform) { l.scaleX = l.scaleY = l.scale; }
      else { l.scaleX = l.scaleX || l.scale; l.scaleY = l.scaleY || l.scale; }
      renderOvLayers(); upd();
    };
    card.querySelector('.ov-tintmode').onchange = (e) => {
      l.tintMode = e.target.value;
      if (l.tintMode !== 'none' && !l.tint) l.tint = card.querySelector('.ov-tint').value;
      ov.tintCache = {};
      upd();
    };
    card.querySelector('.ov-tint').oninput = (e) => {
      l.tint = e.target.value;
      if (l.tintMode === 'none') l.tintMode = 'ink';
      card.querySelector('.ov-tintmode').value = l.tintMode;
      ov.tintCache = {};
      upd();
    };
    card.querySelector('.ov-label').onchange = (e) => { l.label = e.target.value.slice(0, 80); upd(); };
    card.querySelector('.ov-opacity').oninput = (e) => { l.opacity = Number(e.target.value); card.querySelector('.ov-op-val').textContent = Math.round(l.opacity * 100) + '%'; upd(); };
    card.querySelector('.ov-rot').onchange = (e) => { l.rotation = ovNum(e.target.value, 0); upd(); };
    card.querySelectorAll('.ov-rot-btn').forEach(b => b.onclick = () => { l.rotation = ((l.rotation + Number(b.dataset.d) + 540) % 360) - 180; renderOvLayers(); upd(); });
    card.querySelector('.ov-rot-zero').onclick = () => { l.rotation = 0; renderOvLayers(); upd(); };
    card.querySelector('.ov-fliph').onchange = (e) => { l.flipH = e.target.checked; upd(); };
    card.querySelector('.ov-flipv').onchange = (e) => { l.flipV = e.target.checked; upd(); };
    card.querySelector('.ov-scale').onchange = (e) => {
      l.scale = Math.max(0.01, ovNum(e.target.value, 1));
      if (!l.nonUniform) l.scaleX = l.scaleY = l.scale;
      upd();
    };
    card.querySelector('.ov-scalex').onchange = (e) => { l.scaleX = Math.max(0.01, ovNum(e.target.value, 1)); l.nonUniform = true; upd(); };
    card.querySelector('.ov-scaley').onchange = (e) => { l.scaleY = Math.max(0.01, ovNum(e.target.value, 1)); l.nonUniform = true; upd(); };
    card.querySelector('.ov-dx').onchange = (e) => { l.dx = ovNum(e.target.value, 0); upd(); };
    card.querySelector('.ov-dy').onchange = (e) => { l.dy = ovNum(e.target.value, 0); upd(); };
    card.querySelector('.ov-reset').onclick = () => { Object.assign(l, { rotation: 0, flipH: false, flipV: false, scale: 1, scaleX: 1, scaleY: 1, nonUniform: false, dx: 0, dy: 0 }); renderOvLayers(); upd(); };
    card.querySelector('.ov-up').onclick = () => ovMoveLayer(i, +1);
    card.querySelector('.ov-down').onclick = () => ovMoveLayer(i, -1);
    card.querySelector('.ov-dup').onclick = () => { ov.layers.splice(i + 1, 0, { ...l }); ov.selected = i + 1; ovSaveCurrent(); renderOvLayers(); ovDraw(); };
    card.querySelector('.ov-del').onclick = () => {
      if (ov.layers.length <= 1) return;
      ov.layers.splice(i, 1);
      if (ov.selected >= ov.layers.length) ov.selected = ov.layers.length - 1;
      else if (ov.selected > i) ov.selected--;
      ovSaveCurrent(); renderOvLayers(); ovDraw();
    };
  });
}

function ovMoveLayer(i, dir) {
  const j = i + dir;
  if (j < 0 || j >= ov.layers.length) return;
  [ov.layers[i], ov.layers[j]] = [ov.layers[j], ov.layers[i]];
  if (ov.selected === i) ov.selected = j; else if (ov.selected === j) ov.selected = i;
  ovSaveCurrent(); renderOvLayers(); ovDraw();
}

function bindOvCanvas() {
  const c = ov.canvas;
  if (!c) return;
  const pos = (e) => { const r = c.getBoundingClientRect(); return { sx: e.clientX - r.left, sy: e.clientY - r.top }; };
  c.addEventListener('mousedown', (e) => {
    const p = pos(e);
    c.focus();
    const pan = e.button === 1 || e.button === 2 || e.shiftKey;
    if (pan) {
      ov.drag = { mode: 'pan', x: p.sx, y: p.sy, panX: ov.panX, panY: ov.panY };
    } else if (e.button === 0) {
      const handle = ovHitHandle(p.sx, p.sy);
      const l = ov.layers[ov.selected];
      if (handle && l && !l.locked) {
        const [cx, cy] = ovToWorld(l, IMG_W / 2, IMG_H / 2);
        ov.drag = {
          mode: handle.kind, handle: handle.id, x: p.sx, y: p.sy, moved: false,
          scale: l.scale, scaleX: ovScaleX(l), scaleY: ovScaleY(l), rotation: l.rotation,
          cx, cy, startDist: Math.max(1, Math.hypot((p.sx - ov.panX) / ov.zoom - cx, (p.sy - ov.panY) / ov.zoom - cy)),
          startAng: Math.atan2((p.sy - ov.panY) / ov.zoom - cy, (p.sx - ov.panX) / ov.zoom - cx),
        };
      } else {
        ov.drag = { mode: 'layer', x: p.sx, y: p.sy, dx: l ? l.dx : 0, dy: l ? l.dy : 0, moved: false, hit: ovHitLayer(p.sx, p.sy) };
      }
    }
    e.preventDefault();
  });
  c.addEventListener('contextmenu', (e) => e.preventDefault());
  window.addEventListener('mousemove', (e) => {
    if (!c.isConnected) return;
    const p = pos(e);
    if (p.sx >= 0 && p.sy >= 0 && p.sx <= c.clientWidth && p.sy <= c.clientHeight) ov.cursor = p;
    if (ov.drag) {
      const ddx = p.sx - ov.drag.x, ddy = p.sy - ov.drag.y;
      if (ov.drag.mode === 'pan') {
        ov.panX = ov.drag.panX + ddx;
        ov.panY = ov.drag.panY + ddy;
      } else if (ov.drag.mode === 'layer') {
        const l = ov.layers[ov.selected];
        if (l && !l.locked && (Math.abs(ddx) > 1 || Math.abs(ddy) > 1)) {
          ov.drag.moved = true;
          l.dx = Math.round((ov.drag.dx + ddx / ov.zoom) * 10) / 10;
          l.dy = Math.round((ov.drag.dy + ddy / ov.zoom) * 10) / 10;
          const card = $(`#ov-layers .ov-layer[data-layer="${ov.selected}"]`);
          if (card) { card.querySelector('.ov-dx').value = l.dx; card.querySelector('.ov-dy').value = l.dy; }
        }
      } else {
        const l = ov.layers[ov.selected];
        if (l && !l.locked) {
          ov.drag.moved = true;
          const wx = (p.sx - ov.panX) / ov.zoom, wy = (p.sy - ov.panY) / ov.zoom;
          if (ov.drag.mode === 'rotate') {
            const ang = Math.atan2(wy - ov.drag.cy, wx - ov.drag.cx);
            l.rotation = Math.round((ov.drag.rotation + (ang - ov.drag.startAng) * 180 / Math.PI) * 10) / 10;
          } else {
            const dist = Math.max(1, Math.hypot(wx - ov.drag.cx, wy - ov.drag.cy));
            const factor = dist / ov.drag.startDist;
            if (ov.drag.mode === 'scaleX') {
              l.nonUniform = true;
              l.scaleX = Math.max(0.01, Math.round(ov.drag.scaleX * factor * 1000) / 1000);
            } else if (ov.drag.mode === 'scaleY') {
              l.nonUniform = true;
              l.scaleY = Math.max(0.01, Math.round(ov.drag.scaleY * factor * 1000) / 1000);
            } else {
              const next = Math.max(0.01, Math.round(ov.drag.scale * factor * 1000) / 1000);
              l.scale = next;
              if (!l.nonUniform) l.scaleX = l.scaleY = next;
              else {
                l.scaleX = Math.max(0.01, Math.round(ov.drag.scaleX * factor * 1000) / 1000);
                l.scaleY = Math.max(0.01, Math.round(ov.drag.scaleY * factor * 1000) / 1000);
              }
            }
          }
          const card = $(`#ov-layers .ov-layer[data-layer="${ov.selected}"]`);
          if (card) {
            card.querySelector('.ov-rot').value = l.rotation;
            card.querySelector('.ov-scale').value = l.scale;
            card.querySelector('.ov-scalex').value = l.scaleX;
            card.querySelector('.ov-scaley').value = l.scaleY;
          }
        }
      }
    }
    ovDraw();
  });
  window.addEventListener('mouseup', () => {
    if (!ov.drag) return;
    if (ov.drag.mode === 'layer' && !ov.drag.moved && ov.drag.hit >= 0 && ov.drag.hit !== ov.selected) {
      ov.selected = ov.drag.hit;
      renderOvLayers();
    }
    if (ov.drag.moved && ov.drag.mode !== 'pan') ovSaveCurrent();
    ov.drag = null;
    ovDraw();
  });
  c.addEventListener('mouseleave', () => { ov.cursor = null; ovUpdateCursorReadout(); });
  c.addEventListener('wheel', (e) => {
    e.preventDefault();
    const p = pos(e);
    ovZoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, p.sx, p.sy);
  }, { passive: false });
  c.addEventListener('keydown', (e) => {
    const l = ov.layers[ov.selected];
    if (!l || l.locked) return;
    const step = e.shiftKey ? 10 : 1;
    const map = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (!map[e.key]) return;
    e.preventDefault();
    l.dx += map[e.key][0];
    l.dy += map[e.key][1];
    ovSaveCurrent();
    renderOvLayers();
    ovDraw();
  });
  window.addEventListener('resize', () => { if (c.isConnected) ovDraw(); });
}

// ---- presets ----
function ovAllPresets() { return [...OV_BUILTIN, ...ov.presets]; }
function renderOvPresetList() {
  const s = $('#ov-preset-pick');
  if (!s) return;
  s.innerHTML = ovAllPresets().map((p, i) => `<option value="${i}">${esc(p.name)}${p.builtin ? ' (built-in)' : ''}</option>`).join('');
}
function ovCurrentPreset(name) {
  return { name, layers: ov.layers.map(l => ({ ...l })), figure: ovSanitizeFigure(ov.figure), background: ov.background, saved_at: new Date().toISOString(), coordinates: 'full-resolution source pixels (2400x3600)' };
}
function ovApplyPreset(p) {
  if (!p || !Array.isArray(p.layers) || !p.layers.length) throw new Error('preset has no layers');
  ov.layers = p.layers.map(ovSanitizeLayer);
  ov.selected = ov.layers.length - 1;
  ov.figure = ovSanitizeFigure(p.figure);
  if (p.background) ov.background = p.background;
  ovSaveCurrent();
  renderOvLayers();
  if (typeof ovExportRefreshFigure === 'function') ovExportRefreshFigure();
  ovFit();
}
function ovPresetLoad() {
  const i = Number($('#ov-preset-pick').value);
  try { ovApplyPreset(ovAllPresets()[i]); toast('Preset loaded.', 'ok'); } catch (e) { toast('Load failed: ' + e.message, 'error'); }
}
function ovPresetDelete() {
  const i = Number($('#ov-preset-pick').value);
  if (i < OV_BUILTIN.length) { toast('Built-in presets cannot be deleted.', 'error'); return; }
  ov.presets.splice(i - OV_BUILTIN.length, 1);
  ovSavePresets();
  renderOvPresetList();
}
function ovPresetSave() {
  const name = ($('#ov-preset-name').value || '').trim();
  if (!name) { toast('Give the preset a name.', 'error'); return; }
  const existing = ov.presets.findIndex(p => p.name === name);
  if (existing >= 0) ov.presets[existing] = ovCurrentPreset(name); else ov.presets.push(ovCurrentPreset(name));
  ovSavePresets();
  renderOvPresetList();
  toast(`Preset "${name}" saved.`, 'ok');
}
function ovPresetExport() {
  const data = { format: 'lpknife-overlay-presets', version: 2, current: ovCurrentPreset('current'), presets: ov.presets };
  downloadBlob(JSON.stringify(data, null, 2), 'lpknife_overlay_presets.json', 'application/json');
}
function ovPresetImport(e) {
  const f = e.target.files[0];
  if (!f) return;
  const rd = new FileReader();
  rd.onload = () => {
    try {
      const data = JSON.parse(rd.result);
      let list = [];
      if (Array.isArray(data)) list = data;
      else if (Array.isArray(data.presets)) list = data.presets;
      if (data && data.current && Array.isArray(data.current.layers)) ovApplyPreset(data.current);
      else if (data && Array.isArray(data.layers)) { ovApplyPreset(data); list = list.length ? list : []; }
      let added = 0;
      for (const p of list) {
        if (!p || !Array.isArray(p.layers)) continue;
        const name = String(p.name || 'imported');
        const clean = { name, layers: p.layers.map(ovSanitizeLayer), figure: ovSanitizeFigure(p.figure), background: p.background || 'white' };
        const k = ov.presets.findIndex(x => x.name === name);
        if (k >= 0) ov.presets[k] = clean; else ov.presets.push(clean);
        added++;
      }
      ovSavePresets();
      renderOvPresetList();
      toast(`Imported ${added} preset${added === 1 ? '' : 's'}.`, 'ok');
    } catch (err) {
      toast('Import failed: ' + err.message, 'error');
    }
  };
  rd.readAsText(f);
  e.target.value = '';
}

// If the page was opened directly at #select or #overlay, boot() ran before these tabs existed.
(() => {
  const h = (location.hash || '').replace(/^#/, '');
  if ((h === 'select' || h === 'overlay') && state.meta) go(h);
  else renderNav();
})();
