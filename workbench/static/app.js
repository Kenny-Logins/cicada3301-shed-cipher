/* LPKnife Workbench — Frontend Application (Offline-First, Zero Dependencies) */
const $ = (q, el = document) => el.querySelector(q);
const $$ = (q, el = document) => [...el.querySelectorAll(q)];
const esc = (x) => String(x ?? '')
  .replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;');

const TABS = [
  { id: 'workbench', num: '01', label: 'Chain Workbench' },
  { id: 'tried', num: '02', label: 'Tried Log' },
  { id: 'pages', num: '03', label: 'Page Explorer' },
  { id: 'results', num: '04', label: 'Results & Runs' },
  { id: 'notebook', num: '05', label: 'Notebook' },
  { id: 'docs', num: '06', label: 'Gematria & Docs' },
];

const GROUP_ORDER = [
  'order', 'key', 'substitution', 'primes', 'combine',
  'reading', 'representation', 'bits', 'xor', 'letters', 'text'
];

const state = {
  tab: 'workbench',
  meta: null,
  pages: [],
  pageDetail: null,
  currentPage: 65,
  pageViewMode: 'sbs',
  resources: {},
  cliRuns: [],
  chain: {
    pages: '65',
    concat: false,
    runes: '',
    lines: '',
    section: '',
    letters: '',
    rank: 'quad',
    top: 50,
    skip_tried: true,
    log_tried: true,
    showPageGrid: false,
    steps: [
      { step: 'mask', enabled: true, params: { mask: '757', phase: '10', keep: '0' } },
      { step: 'stream', enabled: true, params: { source: 'prime_minus_1', op: 'add' } },
      { step: 'group', enabled: true, params: { by: 'word' } },
    ],
  },
  runResponse: null,
  selectedResultIdx: 0,
  running: false,
  tried: { entries: [], stats: { total: 0, lead: 0, dead: 0, untested: 0 }, verdict: 'all', page: '', q: '', sort: 'last_tried', path: '' },
  db: null,
  local: { notes: [], reports: [] },
  activeReportIdx: 0,
};

function toast(msg, kind = '') {
  const el = $('#toast');
  el.textContent = msg || '';
  el.className = kind;
}

function setStatus(text, busy = false) {
  const el = $('#server-status');
  el.textContent = (busy ? '◉ ' : '● ') + text;
  el.classList.toggle('busy', busy);
}

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
  return data;
}

function isPrime(n) {
  if (n < 2 || !Number.isInteger(n)) return false;
  if (n % 2 === 0) return n === 2;
  for (let i = 3; i * i <= n; i += 2) if (n % i === 0) return false;
  return true;
}

function copyText(text, label = 'Copied') {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(() => toast(label + ' to clipboard.', 'ok'));
  } else {
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
    toast(label + ' to clipboard.', 'ok');
  }
}

function downloadBlob(content, filename, mime) {
  const blob = new Blob([content], { type: mime });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function initDB() {
  return new Promise((resolve) => {
    let done = false;
    const finish = () => { if (!done) { done = true; resolve(); } };
    setTimeout(finish, 250);
    if (!window.indexedDB) return finish();
    const req = indexedDB.open('lpknife_wb_v2', 1);
    req.onupgradeneeded = () => req.result.createObjectStore('local');
    req.onerror = finish;
    req.onblocked = finish;
    req.onsuccess = () => {
      state.db = req.result;
      try {
        const r = state.db.transaction('local').objectStore('local').get('workspace');
        r.onsuccess = () => {
          if (r.result) state.local = { notes: [], reports: [], ...r.result };
          finish();
        };
        r.onerror = finish;
      } catch (_) { finish(); }
    };
  });
}

function saveLocal(next) {
  state.local = next;
  if (!state.db) return Promise.resolve();
  return new Promise((ok, no) => {
    const tx = state.db.transaction('local', 'readwrite');
    tx.objectStore('local').put(next, 'workspace');
    tx.oncomplete = () => ok();
    tx.onabort = () => no(new Error('Failed to save browser workspace'));
  });
}

function updateSidebarStats(stats) {
  if (!stats) return;
  state.tried.stats = stats;
  $('#sb-leads').textContent = stats.lead ?? 0;
  $('#sb-dead').textContent = stats.dead ?? 0;
}

function countSpecValues(v) {
  if (v === null || v === undefined || v === '') return 1;
  const s = String(v).trim();
  if (!s) return 1;
  if (s.includes(',') && !s.includes('=')) {
    return s.split(',').filter(x => x.trim()).reduce((acc, part) => acc + countSpecValues(part), 0);
  }
  const m = s.match(/^(-?\d+)\.\.(-?\d+)(?:\/(-?\d+))?$/);
  if (m) {
    const a = parseInt(m[1], 10), b = parseInt(m[2], 10);
    const step = m[3] ? parseInt(m[3], 10) : (b >= a ? 1 : -1);
    if (step === 0) return 1;
    const n = Math.floor((b - a) / step) + 1;
    return Math.max(1, n);
  }
  return 1;
}

function estimateCombos() {
  let total = 1;
  for (const st of state.chain.steps) {
    if (!st.enabled) continue;
    for (const val of Object.values(st.params || {})) {
      total *= countSpecValues(val);
    }
  }
  return total;
}

function getStepDef(name) {
  return state.meta?.steps.find(s => s.name === name);
}

function buildCliPreview() {
  const c = state.chain;
  const parts = ['python lpknife/lpknife.py run', '--pages ' + (c.pages || '65')];
  if (c.concat) parts.push('--concat');
  if (c.runes) parts.push('--runes ' + c.runes);
  if (c.lines) parts.push('--lines ' + c.lines);
  if (c.section) parts.push('--section ' + c.section);
  if (c.letters) parts.push('--letters ' + c.letters);
  if (c.skip_tried) parts.push('--skip-tried');
  for (const st of c.steps) {
    if (!st.enabled) continue;
    const sd = getStepDef(st.step);
    const kvs = [];
    for (const [k, v] of Object.entries(st.params || {})) {
      if (v === '' || v === null || v === undefined) continue;
      const def = sd?.params.find(p => p.name === k)?.default;
      if (String(v) !== String(def)) kvs.push(k + '=' + v);
    }
    parts.push(kvs.length ? '--step "' + st.step + ':' + kvs.join(';') + '"' : '--step "' + st.step + '"');
  }
  return parts.join(' ');
}

function calPct(q) {
  if (q === null || q === undefined || Number.isNaN(Number(q))) return 0;
  const lo = -8.5, hi = -4.0;
  return Math.max(0, Math.min(100, ((Number(q) - lo) / (hi - lo)) * 100));
}

function renderCalibrationBar(bestQuad) {
  const cal = state.meta?.calibration || { solved_p72: -5.62, random_avg: -7.45 };
  const p72Pct = calPct(cal.solved_p72);
  const randPct = calPct(cal.random_avg);
  const bestPct = bestQuad !== null && bestQuad !== undefined ? calPct(bestQuad) : null;
  return `
    <div class="cal-box">
      <div class="row-between">
        <small style="margin:0">Quadgram Score Calibration (information only)</small>
        <small style="margin:0">Random avg ${cal.random_avg} &nbsp;·&nbsp; Solved p72 ${cal.solved_p72}</small>
      </div>
      <div class="cal-track">
        <div class="cal-pin rand" style="left:${randPct}%">Random (${cal.random_avg})</div>
        <div class="cal-pin p72" style="left:${p72Pct}%">Solved p72 (${cal.solved_p72})</div>
        ${bestPct !== null ? `<div class="cal-dot" style="left:${bestPct}%"></div><div class="cal-pin best" style="left:${bestPct}%">Best: ${Number(bestQuad).toFixed(4)}</div>` : ''}
      </div>
    </div>
  `;
}

function renderSideBySide(tokens) {
  if (!tokens || !tokens.length) return '<p>No rune tokens available for this stream.</p>';
  const lines = [];
  let curLine = [];
  let curWord = [];
  for (const t of tokens) {
    curWord.push(t);
    const br = t.br || '';
    const isLine = br.includes('\n');
    const isWord = isLine || br.includes(' ') || br.includes('.') || br.includes('/');
    if (isWord) {
      curLine.push(curWord);
      curWord = [];
    }
    if (isLine) {
      lines.push(curLine);
      curLine = [];
    }
  }
  if (curWord.length) curLine.push(curWord);
  if (curLine.length) lines.push(curLine);

  return '<div class="sbs-wrap">' + lines.map(line =>
    '<div class="sbs-line">' + line.map(word =>
      '<div class="sbs-word">' + word.map(t =>
        `<span class="sbs-tok" title="Index ${t.i} · Prime ${t.p}"><span class="r">${esc(t.r)}</span><span class="l">${esc(t.l)}</span><span class="p">${t.p}</span></span>`
      ).join('') + '</div>'
    ).join('') + '</div>'
  ).join('') + '</div>';
}

function renderNav() {
  $('#nav').innerHTML = TABS.map(t =>
    `<button data-tab="${t.id}" class="${state.tab === t.id ? 'active' : ''}" title="${t.label}"><b>${t.num}</b><span>${t.label}</span></button>`
  ).join('');
  $$('#nav button').forEach(btn => {
    btn.onclick = () => go(btn.dataset.tab);
  });
}

function go(tabId) {
  state.tab = tabId;
  const info = TABS.find(t => t.id === tabId) || TABS[0];
  $('#crumb').textContent = info.label;
  toast('');
  renderNav();
  renderCurrentTab();
}

function renderCurrentTab() {
  if (state.tab === 'workbench') return renderWorkbench();
  if (state.tab === 'tried') return renderTriedTab();
  if (state.tab === 'pages') return renderPagesTab();
  if (state.tab === 'results') return renderResultsTab();
  if (state.tab === 'notebook') return renderNotebookTab();
  if (state.tab === 'docs') return renderDocsTab();
}

// =========================================================================
// 01 · CHAIN WORKBENCH
// =========================================================================
function renderWorkbench() {
  const c = state.chain;
  const combosEst = estimateCombos();
  const presets = state.meta?.presets || [];

  const byGroup = {};
  for (const s of (state.meta?.steps || [])) {
    (byGroup[s.group] ||= []).push(s);
  }
  const orderedGroups = [
    ...GROUP_ORDER.filter(g => byGroup[g]),
    ...Object.keys(byGroup).filter(g => !GROUP_ORDER.includes(g)).sort(),
  ];

  $('#view').innerHTML = `
    <section class="hero">
      <div class="hero-kicker">Cicada 3301 &nbsp;·&nbsp; Liber Primus Cipher Engine &nbsp;·&nbsp; ${state.meta?.steps.length || 0} Steps Loaded</div>
      <h1>LPKnife Chain Workbench</h1>
      <p>Chain page runes through masks, filters, prime streams, substitutions, and groupings. Every run is hashed and logged so dead recipes can be skipped on future sweeps while keeping every raw output preserved.</p>
      <div class="hero-actions">
        <button class="primary" id="btn-preset-p65">▶ Load p65 Mask 757 Lead</button>
        <button class="amber-btn" id="btn-preset-sweep96">⚡ Load p65 96-Combo Mask Sweep</button>
        <button id="btn-preset-p72">✓ Load Solved p72 Calibration</button>
        <select id="preset-select" aria-label="Load preset">
          <option value="">Load any preset…</option>
          ${presets.map(p => `<option value="${esc(p.name)}">${esc(p.name)}${p.pages ? ' (p' + esc(p.pages) + ')' : ''}</option>`).join('')}
        </select>
      </div>
    </section>

    <div class="panel">
      <div class="panel-head">
        <h2>1. Input Pages &amp; Scope</h2>
        <div class="row">
          <button class="sm" id="btn-toggle-grid">${c.showPageGrid ? 'Hide' : 'Show'} Page Picker (${state.pages.length} pages)</button>
          <label class="check-inline"><input type="checkbox" id="chk-concat" ${c.concat ? 'checked' : ''}> Concat pages</label>
        </div>
      </div>

      <div class="grid-4">
        <div>
          <label class="field-label" for="inp-pages">Pages</label>
          <input id="inp-pages" type="text" value="${esc(c.pages)}" placeholder="65 | 16-71 | 61+29 | unsolved" style="width:100%">
        </div>
        <div>
          <label class="field-label" for="inp-runes">Rune Slice (optional)</label>
          <input id="inp-runes" type="text" value="${esc(c.runes)}" placeholder="e.g. 0:64" style="width:100%">
        </div>
        <div>
          <label class="field-label" for="inp-lines">Lines / Section</label>
          <input id="inp-lines" type="text" value="${esc(c.lines)}" placeholder="e.g. 1-4" style="width:100%">
        </div>
        <div>
          <label class="field-label" for="inp-letters">Letter Equivalences</label>
          <input id="inp-letters" type="text" value="${esc(c.letters)}" placeholder="gp | uv | V=U,K=C" style="width:100%">
        </div>
      </div>

      ${c.showPageGrid ? `
        <div class="page-grid" id="page-grid">
          ${state.pages.map(p => {
            const sel = String(c.pages).split(/[,+]/).map(x => x.trim()).includes(String(p.page));
            return `<button class="pg-btn ${p.solved ? 'solved' : ''} ${sel ? 'selected' : ''}" data-pg="${p.page}" title="Page ${p.page} (${p.status}) · ${p.runes} runes · GP sum ${p.gp_sum}">
              <span>p${p.page}</span><small>${p.runes}r</small>
            </button>`;
          }).join('')}
        </div>
      ` : ''}
    </div>

    <div class="panel">
      <div class="panel-head">
        <h2>2. Step Chain <span class="pill crimson">${c.steps.filter(s => s.enabled).length} active</span> <span class="pill lead">${combosEst.toLocaleString()} combo${combosEst === 1 ? '' : 's'}</span></h2>
        <div class="row">
          <select id="add-step-select" aria-label="Select step to add">
            <option value="">+ Add step to chain…</option>
            ${orderedGroups.map(g =>
              `<optgroup label="${esc(g.toUpperCase())}">${byGroup[g].map(s => `<option value="${esc(s.name)}">${esc(s.name)} — ${esc(s.doc.slice(0, 62))}</option>`).join('')}</optgroup>`
            ).join('')}
          </select>
          <button class="sm amber-btn" id="btn-add-mask">+ mask</button>
          <button class="sm amber-btn" id="btn-add-stream">+ stream</button>
          <button class="sm amber-btn" id="btn-add-group">+ group</button>
          <button class="sm danger" id="btn-clear-steps">Clear chain</button>
        </div>
      </div>

      <div id="chain-steps">
        ${c.steps.length ? c.steps.map((st, idx) => renderStepCard(st, idx)).join('') : '<p>No steps in chain — running now will score the plain input runes. Add a step above (e.g. <code>mask</code>, <code>stream</code>, <code>group</code>).</p>'}
      </div>

      <div class="cli-box" style="margin-top:12px">
        <code id="cli-preview">${esc(buildCliPreview())}</code>
        <button class="sm" id="btn-copy-cli">Copy CLI</button>
      </div>

      <div class="row-between" style="margin-top:14px; padding-top:14px; border-top:1px solid var(--line)">
        <div class="row">
          <button class="primary" id="btn-run-chain" ${state.running ? 'disabled' : ''}>
            ${state.running ? '◉ Running…' : '▶ Run Chain / Sweep'}
          </button>
          <label class="check-inline" title="Skip concrete recipes already marked DEAD in tried_log.json">
            <input type="checkbox" id="chk-skip-tried" ${c.skip_tried ? 'checked' : ''}>
            Skip tried (dead)
          </label>
          <label class="check-inline" title="Force re-running recipes previously logged as dead">
            <input type="checkbox" id="chk-override" ${!c.skip_tried ? 'checked' : ''}>
            Override / force rerun
          </label>
          <label class="check-inline" title="Persist evaluated recipes into lpknife/tried_log.json">
            <input type="checkbox" id="chk-log-tried" ${c.log_tried ? 'checked' : ''}>
            Record to Tried Log
          </label>
        </div>
        <div class="row">
          <label class="check-inline">Rank:
            <select id="sel-rank">
              ${(state.meta?.metrics || ['quad']).map(m => `<option value="${m}" ${c.rank === m ? 'selected' : ''}>${m}</option>`).join('')}
            </select>
          </label>
          <label class="check-inline">Top:
            <input id="inp-top" type="number" min="1" max="200" value="${c.top}" style="width:72px">
          </label>
        </div>
      </div>
    </div>

    <div id="run-output"></div>
  `;

  $('#btn-preset-p65').onclick = () => loadPresetIntoChain('p65_mask757_lead', true);
  $('#btn-preset-sweep96').onclick = () => loadPresetIntoChain('p65_mask_sweep_96', false);
  $('#btn-preset-p72').onclick = () => loadPresetIntoChain('p72_solved_calibration', true);
  $('#preset-select').onchange = (e) => { if (e.target.value) loadPresetIntoChain(e.target.value, false); };

  $('#inp-pages').oninput = (e) => { c.pages = e.target.value; refreshCliPreview(); };
  $('#inp-runes').oninput = (e) => { c.runes = e.target.value; refreshCliPreview(); };
  $('#inp-lines').oninput = (e) => { c.lines = e.target.value; refreshCliPreview(); };
  $('#inp-letters').oninput = (e) => { c.letters = e.target.value; refreshCliPreview(); };
  $('#chk-concat').onchange = (e) => { c.concat = e.target.checked; refreshCliPreview(); };
  $('#btn-toggle-grid').onclick = () => { c.showPageGrid = !c.showPageGrid; renderWorkbench(); };

  $$('#page-grid .pg-btn').forEach(btn => {
    btn.onclick = () => { c.pages = btn.dataset.pg; renderWorkbench(); };
  });

  const addStep = (name) => {
    if (!name) return;
    const sd = getStepDef(name);
    const params = {};
    if (sd) {
      for (const p of sd.params) {
        if (p.default !== null && p.default !== undefined && p.default !== '') {
          params[p.name] = String(p.default);
        }
      }
    }
    c.steps.push({ step: name, enabled: true, params });
    renderWorkbench();
  };
  $('#add-step-select').onchange = (e) => { addStep(e.target.value); };
  $('#btn-add-mask').onclick = () => addStep('mask');
  $('#btn-add-stream').onclick = () => addStep('stream');
  $('#btn-add-group').onclick = () => addStep('group');
  $('#btn-clear-steps').onclick = () => { c.steps = []; renderWorkbench(); };

  $$('.step-card').forEach(card => {
    const idx = Number(card.dataset.idx);
    card.querySelector('.st-enable').onchange = (e) => { c.steps[idx].enabled = e.target.checked; renderWorkbench(); };
    card.querySelector('.st-up').onclick = () => {
      if (idx > 0) { [c.steps[idx - 1], c.steps[idx]] = [c.steps[idx], c.steps[idx - 1]]; renderWorkbench(); }
    };
    card.querySelector('.st-down').onclick = () => {
      if (idx < c.steps.length - 1) { [c.steps[idx + 1], c.steps[idx]] = [c.steps[idx], c.steps[idx + 1]]; renderWorkbench(); }
    };
    card.querySelector('.st-dup').onclick = () => {
      c.steps.splice(idx + 1, 0, JSON.parse(JSON.stringify(c.steps[idx])));
      renderWorkbench();
    };
    card.querySelector('.st-del').onclick = () => { c.steps.splice(idx, 1); renderWorkbench(); };
    card.querySelectorAll('.st-param').forEach(inp => {
      inp.oninput = (e) => { c.steps[idx].params[inp.dataset.param] = e.target.value; refreshCliPreview(); };
    });
  });

  $('#btn-copy-cli').onclick = () => copyText(buildCliPreview(), 'CLI command copied');
  $('#chk-skip-tried').onchange = (e) => {
    c.skip_tried = e.target.checked;
    $('#chk-override').checked = !c.skip_tried;
    refreshCliPreview();
  };
  $('#chk-override').onchange = (e) => {
    c.skip_tried = !e.target.checked;
    $('#chk-skip-tried').checked = c.skip_tried;
    refreshCliPreview();
  };
  $('#chk-log-tried').onchange = (e) => { c.log_tried = e.target.checked; };
  $('#sel-rank').onchange = (e) => { c.rank = e.target.value; };
  $('#inp-top').onchange = (e) => { c.top = Math.max(1, Math.min(200, Number(e.target.value) || 50)); };
  $('#btn-run-chain').onclick = () => executeChain();

  if (state.runResponse) renderRunOutput();
}

function refreshCliPreview() {
  const el = $('#cli-preview');
  if (el) el.textContent = buildCliPreview();
}

function renderStepCard(st, idx) {
  const sd = getStepDef(st.step);
  const params = sd ? sd.params : [];
  return `
    <div class="step-card ${st.enabled ? '' : 'disabled'}" data-idx="${idx}">
      <div class="step-card-head">
        <div class="step-title">
          <span class="step-num">${idx + 1}</span>
          <span>${esc(st.step)}</span>
          ${sd ? `<span class="pill">${esc(sd.group)}</span>` : ''}
          ${sd?.fan ? '<span class="pill lead">fan-out</span>' : ''}
        </div>
        <div class="row">
          <label class="check-inline"><input type="checkbox" class="st-enable" ${st.enabled ? 'checked' : ''}> Active</label>
          <button class="sm st-up" title="Move up" ${idx === 0 ? 'disabled' : ''}>↑</button>
          <button class="sm st-down" title="Move down" ${idx === state.chain.steps.length - 1 ? 'disabled' : ''}>↓</button>
          <button class="sm st-dup" title="Duplicate">⧉</button>
          <button class="sm danger st-del" title="Remove">✕</button>
        </div>
      </div>
      ${sd?.doc ? `<div class="step-doc">${esc(sd.doc)}</div>` : ''}
      ${params.length ? `
        <div class="param-grid">
          ${params.map(p => {
            const val = st.params?.[p.name] ?? '';
            return `
              <div class="param-field">
                <label>${esc(p.name)} <span style="color:var(--muted);font-weight:400">(def: ${esc(p.default ?? 'none')})</span></label>
                <input class="st-param" data-param="${esc(p.name)}" type="text" value="${esc(val)}" placeholder="${esc(p.default ?? '')}">
                ${p.help ? `<span class="param-help">${esc(p.help)}</span>` : ''}
              </div>
            `;
          }).join('')}
        </div>
      ` : '<small style="margin:0">No parameters</small>'}
    </div>
  `;
}

async function loadPresetIntoChain(name, autoRun = false) {
  try {
    const p = await api('/api/preset/' + encodeURIComponent(name));
    state.chain.pages = String(p.pages ?? '65');
    state.chain.concat = Boolean(p.concat);
    state.chain.runes = p.runes || '';
    state.chain.lines = p.lines || '';
    state.chain.section = p.section || '';
    state.chain.letters = p.letters || '';
    const rawSteps = p.steps || (p.pipelines && p.pipelines[0]?.steps) || [];
    state.chain.steps = rawSteps.map(s => {
      if (typeof s === 'string') {
        const [sname, rest = ''] = s.split(':');
        const params = {};
        if (rest) {
          for (const part of rest.split(';')) {
            const eq = part.indexOf('=');
            if (eq > 0) params[part.slice(0, eq).trim()] = part.slice(eq + 1).trim();
          }
        }
        return { step: sname.trim(), enabled: true, params };
      }
      const d = { ...s };
      const sname = d.step || d.name;
      delete d.step; delete d.name;
      const params = {};
      for (const [k, v] of Object.entries(d)) params[k] = String(v);
      return { step: sname, enabled: true, params };
    });
    toast(`Loaded preset "${name}".`, 'ok');
    renderWorkbench();
    if (autoRun) executeChain();
  } catch (err) {
    toast('Preset error: ' + err.message, 'error');
  }
}

async function executeChain() {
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
        pages: c.pages,
        concat: c.concat,
        runes: c.runes || null,
        lines: c.lines || null,
        section: c.section || null,
        letters: c.letters || null,
        rank: c.rank,
        top: c.top,
        skip_tried: c.skip_tried,
        log_tried: c.log_tried,
        steps: c.steps.filter(s => s.enabled).map(s => ({ step: s.step, params: s.params })),
      }),
    });
    state.runResponse = resp;
    state.selectedResultIdx = 0;
    updateSidebarStats(resp.tried_stats);
    const sm = resp.summary;
    const skipNote = sm.skipped_dead ? ` · ${sm.skipped_dead} skipped (already dead)` : '';
    toast(`Done in ${sm.elapsed_ms} ms — ${sm.executed} executed${skipNote}.`, 'ok');
    renderRunOutput();
  } catch (err) {
    toast('Run error: ' + err.message, 'error');
  } finally {
    state.running = false;
    setStatus('LPK Engine Ready', false);
    const b2 = $('#btn-run-chain');
    if (b2) { b2.disabled = false; b2.textContent = '▶ Run Chain / Sweep'; }
  }
}

function renderRunOutput() {
  const host = $('#run-output');
  if (!host || !state.runResponse) return;
  const { summary, results, step_trace } = state.runResponse;

  host.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>3. Run Results</h2>
        <div class="row">
          <button class="sm" id="btn-exp-res-csv" ${results.length ? '' : 'disabled'}>Export CSV</button>
          <button class="sm" id="btn-exp-res-json" ${results.length ? '' : 'disabled'}>Export JSON</button>
        </div>
      </div>

      <div class="grid-4" style="margin-bottom:14px">
        <div class="stat-card"><small>Executed</small><span class="stat-val">${summary.executed}</span></div>
        <div class="stat-card dead"><small>Skipped (Dead)</small><span class="stat-val">${summary.skipped_dead}</span></div>
        <div class="stat-card lead"><small>Best Quad</small><span class="stat-val">${summary.best_quad != null ? Number(summary.best_quad).toFixed(4) : 'n/a'}</span></div>
        <div class="stat-card sage"><small>Elapsed</small><span class="stat-val">${summary.elapsed_ms} ms</span></div>
      </div>

      ${renderCalibrationBar(summary.best_quad)}

      ${!results.length ? `
        <p style="color:var(--amber-bright)">
          ${summary.skipped_dead > 0
            ? `All ${summary.skipped_dead} planned recipe(s) were skipped because they are already logged as DEAD. Check "Override / force rerun" above to re-evaluate them.`
            : 'No outputs produced for this chain.'}
        </p>
      ` : `
        <div class="table-wrap" style="margin-bottom:16px">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Page</th>
                <th>Hash</th>
                <th>Quad</th>
                <th>Words</th>
                <th>Cribs</th>
                <th>IoC</th>
                <th>Verdict</th>
                <th>Steps</th>
                <th>Plaintext (click row for full view)</th>
              </tr>
            </thead>
            <tbody>
              ${results.map((r, i) => `
                <tr class="clickable ${i === state.selectedResultIdx ? 'selected-row' : ''}" data-ridx="${i}">
                  <td>${i + 1}</td>
                  <td>p${esc(r.unit)}</td>
                  <td style="font-family:var(--mono);font-size:12px;color:var(--muted)">${esc(r.hash.slice(0, 10))}</td>
                  <td style="font-family:var(--mono);font-weight:700;color:${(r.scores.quad ?? -99) >= -6.2 ? 'var(--amber-bright)' : 'var(--ink)'}">${r.scores.quad != null ? r.scores.quad.toFixed(4) : 'n/a'}</td>
                  <td style="font-family:var(--mono)">${r.scores.words ?? 0}</td>
                  <td style="font-family:var(--mono)">${r.scores.cribs ?? 0}</td>
                  <td style="font-family:var(--mono)">${r.scores.ioc != null ? r.scores.ioc.toFixed(3) : 'n/a'}</td>
                  <td>
                    <select class="inline-verdict pill ${esc(r.verdict)}" data-hash="${esc(r.hash)}" data-ridx="${i}" onclick="event.stopPropagation()">
                      ${['lead', 'dead', 'untested'].map(v => `<option value="${v}" ${r.verdict === v ? 'selected' : ''}>${v.toUpperCase()}</option>`).join('')}
                    </select>
                  </td>
                  <td style="font-family:var(--mono);font-size:11.5px;max-width:260px;overflow-wrap:anywhere">${esc(r.steps.map(s => s.step + '(' + Object.entries(s).filter(([k]) => k !== 'step').map(([k, v]) => k + '=' + v).join(',') + ')').join(' → '))}</td>
                  <td style="font-family:var(--mono);font-size:12px;max-width:340px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(r.text.replace(/\s+/g, ' '))}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>

        <div id="result-inspector"></div>
      `}
    </div>
  `;

  $('#btn-exp-res-csv').onclick = () => exportResultsCSV(results);
  $('#btn-exp-res-json').onclick = () => downloadBlob(JSON.stringify(results, null, 2), 'lpknife_results.json', 'application/json');

  $$('#run-output tbody tr').forEach(tr => {
    tr.onclick = () => {
      state.selectedResultIdx = Number(tr.dataset.ridx);
      $$('#run-output tbody tr').forEach(x => x.classList.remove('selected-row'));
      tr.classList.add('selected-row');
      renderResultInspector(results[state.selectedResultIdx], step_trace);
    };
  });

  $$('#run-output .inline-verdict').forEach(sel => {
    sel.onchange = async (e) => {
      const h = sel.dataset.hash;
      const ridx = Number(sel.dataset.ridx);
      const verdict = e.target.value;
      try {
        const res = await api('/api/tried/' + encodeURIComponent(h), {
          method: 'POST',
          body: JSON.stringify({ verdict }),
        });
        results[ridx].verdict = res.entry.verdict;
        results[ridx].verdict_source = res.entry.verdict_source;
        sel.className = 'inline-verdict pill ' + res.entry.verdict;
        updateSidebarStats(res.stats);
        toast(`Tagged ${h.slice(0, 10)} as ${verdict.toUpperCase()}.`, 'ok');
      } catch (err) {
        toast('Could not update verdict: ' + err.message, 'error');
      }
    };
  });

  if (results.length) {
    renderResultInspector(results[state.selectedResultIdx] || results[0], step_trace);
  }
}

function renderResultInspector(r, stepTrace) {
  const host = $('#result-inspector');
  if (!host || !r) return;
  const gpPrime = r.gp_sum != null ? isPrime(r.gp_sum) : false;

  host.innerHTML = `
    <div style="border-top:1px solid var(--line); padding-top:16px">
      <div class="row-between" style="margin-bottom:10px">
        <h3>Full Raw Output Inspector · p${esc(r.unit)} · <span style="font-family:var(--mono);font-size:13px;color:var(--muted)">${esc(r.hash)}</span></h3>
        <div class="row">
          <button class="sm" id="insp-copy-txt">Copy Plaintext</button>
          <button class="sm" id="insp-copy-cli">Copy CLI</button>
        </div>
      </div>

      <div class="row" style="margin-bottom:12px">
        <span class="pill ${esc(r.verdict)}">${esc(r.verdict)} (${esc(r.verdict_source || 'auto')})</span>
        <span class="pill">quad ${r.scores.quad != null ? r.scores.quad.toFixed(4) : 'n/a'}</span>
        <span class="pill">qstrict ${r.scores.qstrict != null ? r.scores.qstrict.toFixed(4) : 'n/a'}</span>
        <span class="pill">ioc ${r.scores.ioc != null ? r.scores.ioc.toFixed(3) : 'n/a'}</span>
        <span class="pill">entropy ${r.scores.entropy != null ? r.scores.entropy.toFixed(2) : 'n/a'}</span>
        <span class="pill">len ${r.scores.length}</span>
        ${r.gp_sum != null ? `<span class="pill ${gpPrime ? 'lead' : ''}">GP sum ${r.gp_sum}${gpPrime ? ' (PRIME)' : ''}</span>` : ''}
      </div>

      <label class="field-label">Full Plaintext (complete raw output, word &amp; line breaks preserved)</label>
      <pre class="raw-out" id="insp-raw-text">${esc(r.text)}</pre>

      ${r.word_list?.length ? `<p style="margin-top:10px;font-family:var(--mono);font-size:12px"><b style="color:var(--amber)">Dictionary words:</b> ${esc(r.word_list.join(' '))}</p>` : ''}
      ${r.crib_list?.length ? `<p style="font-family:var(--mono);font-size:12px"><b style="color:var(--sage)">Cicada cribs:</b> ${esc(r.crib_list.join(', '))}</p>` : ''}
      ${r.magic_list?.length ? `<p style="font-family:var(--mono);font-size:12px"><b style="color:var(--crimson-bright)">File signatures:</b> ${esc(JSON.stringify(r.magic_list))}</p>` : ''}

      ${r.tokens ? `
        <div style="margin-top:14px">
          <label class="field-label">Side-by-Side Rune · Latin · Gematria Prime Value</label>
          ${renderSideBySide(r.tokens)}
        </div>
      ` : ''}

      ${stepTrace && stepTrace.length ? `
        <details style="margin-top:14px" open>
          <summary style="cursor:pointer;font:600 12px var(--mono);color:var(--amber);text-transform:uppercase;letter-spacing:1px">Step-by-Step Chain Trace (${stepTrace.length} stages)</summary>
          <div style="margin-top:10px">
            ${stepTrace.map(st => `
              <div class="trace-item">
                <div style="font:600 12.5px var(--mono);color:var(--ink)">
                  ${st.index}. ${esc(st.step)}
                  ${st.params ? `<span style="color:var(--muted)">(${esc(Object.entries(st.params).map(([k, v]) => k + '=' + v).join(', '))})</span>` : ''}
                  <span class="pill">${esc(st.kind || '')} · ${st.length ?? ''}</span>
                </div>
                ${st.error ? `<pre style="color:var(--crimson-bright)">${esc(st.error)}</pre>` : `<pre>${esc(st.text || '')}</pre>`}
              </div>
            `).join('')}
          </div>
        </details>
      ` : ''}

      <details style="margin-top:12px">
        <summary style="cursor:pointer;font:600 12px var(--mono);color:var(--muted);text-transform:uppercase;letter-spacing:1px">Hex &amp; Recipe CLI</summary>
        <div style="margin-top:8px">
          <div class="cli-box" style="margin-bottom:8px"><code>${esc(r.cli_cmd)}</code></div>
          <pre class="raw-out" style="max-height:140px;font-size:12px">${esc(r.hex)}</pre>
        </div>
      </details>

      <div class="row" style="margin-top:14px">
        <input type="text" id="insp-notes" value="${esc(r.notes || '')}" placeholder="Add research note for this recipe hash…" style="flex:1;min-width:220px">
        <button class="sm amber-btn" id="insp-save-note">Save Note</button>
      </div>
    </div>
  `;

  $('#insp-copy-txt').onclick = () => copyText(r.text, 'Plaintext copied');
  $('#insp-copy-cli').onclick = () => copyText(r.cli_cmd, 'CLI command copied');
  $('#insp-save-note').onclick = async () => {
    try {
      const notes = $('#insp-notes').value;
      await api('/api/tried/' + encodeURIComponent(r.hash), {
        method: 'POST',
        body: JSON.stringify({ notes }),
      });
      r.notes = notes;
      toast('Saved note to tried_log.json.', 'ok');
    } catch (err) {
      toast('Note save failed: ' + err.message, 'error');
    }
  };
}

function exportResultsCSV(results) {
  const cols = ['rank', 'page', 'hash', 'verdict', 'quad', 'qstrict', 'words', 'cribs', 'ioc', 'steps', 'text', 'cli_cmd'];
  const escCsv = (v) => '"' + String(v ?? '').replaceAll('"', '""') + '"';
  const lines = [cols.join(',')];
  results.forEach((r, i) => {
    const steps = r.steps.map(s => s.step).join(' -> ');
    lines.push([
      i + 1, r.unit, r.hash, r.verdict,
      r.scores.quad ?? '', r.scores.qstrict ?? '', r.scores.words ?? 0, r.scores.cribs ?? 0, r.scores.ioc ?? '',
      steps, r.text, r.cli_cmd
    ].map(escCsv).join(','));
  });
  downloadBlob(lines.join('\n'), 'lpknife_results.csv', 'text/csv');
}

// =========================================================================
// 02 · TRIED METHODS LOG
// =========================================================================
async function loadTriedEntries() {
  const t = state.tried;
  const qs = new URLSearchParams();
  if (t.verdict && t.verdict !== 'all') qs.set('verdict', t.verdict);
  if (t.page) qs.set('page', t.page);
  if (t.q) qs.set('q', t.q);
  if (t.sort) qs.set('sort', t.sort);
  const data = await api('/api/tried?' + qs.toString());
  t.entries = data.entries || [];
  t.path = data.path || '';
  updateSidebarStats(data.stats);
}

async function renderTriedTab() {
  $('#view').innerHTML = '<div class="panel"><p>Loading tried-methods log…</p></div>';
  try {
    await loadTriedEntries();
  } catch (err) {
    toast('Failed to load tried log: ' + err.message, 'error');
    return;
  }
  const t = state.tried;
  const st = t.stats;

  $('#view').innerHTML = `
    <div class="grid-4" style="margin-bottom:16px">
      <div class="stat-card"><small>Total Logged</small><span class="stat-val">${st.total}</span></div>
      <div class="stat-card lead"><small>Leads</small><span class="stat-val">${st.lead}</span></div>
      <div class="stat-card dead"><small>Dead (Skippable)</small><span class="stat-val">${st.dead}</span></div>
      <div class="stat-card sage"><small>Untested / Borderline</small><span class="stat-val">${st.untested}</span></div>
    </div>

    <div class="panel">
      <div class="panel-head">
        <div>
          <h2>Persistent Tried-Methods Log</h2>
          <small style="margin:2px 0 0;text-transform:none;letter-spacing:0">File: ${esc(t.path)} · Nothing is ever deleted; DEAD entries are flagged &amp; skippable with full raw outputs preserved.</small>
        </div>
        <div class="row">
          <a href="/api/tried/export?format=json" download><button class="sm">Export JSON</button></a>
          <a href="/api/tried/export?format=csv" download><button class="sm">Export CSV</button></a>
          <button class="sm amber-btn" id="btn-tried-refresh">↻ Refresh</button>
        </div>
      </div>

      <div class="row" style="margin-bottom:14px">
        <div class="row" style="gap:5px">
          ${['all', 'lead', 'dead', 'untested'].map(v =>
            `<button class="sm ${t.verdict === v ? 'primary' : ''}" data-fv="${v}">${v.toUpperCase()}</button>`
          ).join('')}
        </div>
        <input id="tl-page" type="text" value="${esc(t.page)}" placeholder="Page #" style="width:90px">
        <input id="tl-q" type="text" value="${esc(t.q)}" placeholder="Search hash, CLI, plaintext, notes…" style="flex:1;min-width:200px">
        <select id="tl-sort">
          <option value="last_tried" ${t.sort === 'last_tried' ? 'selected' : ''}>Sort: Last tried</option>
          <option value="best_score" ${t.sort === 'best_score' ? 'selected' : ''}>Sort: Best score</option>
          <option value="runs" ${t.sort === 'runs' ? 'selected' : ''}>Sort: Most runs</option>
        </select>
      </div>

      ${!t.entries.length ? '<p>No logged recipes match this filter yet. Run a chain in the Chain Workbench or via CLI.</p>' : `
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Hash</th>
                <th>Verdict</th>
                <th>Score</th>
                <th>Pages</th>
                <th>Runs</th>
                <th>Last Tried</th>
                <th>Recipe &amp; Full Raw Plaintext</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              ${t.entries.map(e => `
                <tr>
                  <td style="font-family:var(--mono);font-size:12px;color:var(--muted)">${esc(e.hash.slice(0, 12))}</td>
                  <td>
                    <select class="tl-verdict pill ${esc(e.verdict)}" data-hash="${esc(e.hash)}">
                      ${['lead', 'dead', 'untested'].map(v => `<option value="${v}" ${e.verdict === v ? 'selected' : ''}>${v.toUpperCase()}</option>`).join('')}
                    </select>
                    <small style="margin-top:3px;font-size:9.5px">${esc(e.verdict_source || 'auto')}</small>
                  </td>
                  <td style="font-family:var(--mono);font-weight:700;color:${(e.best_score ?? -99) >= -6.2 ? 'var(--amber-bright)' : 'var(--ink)'}">
                    ${e.best_score != null ? Number(e.best_score).toFixed(4) : 'n/a'}
                  </td>
                  <td style="font-family:var(--mono)">p${esc((e.recipe?.pages || []).join('+'))}</td>
                  <td style="font-family:var(--mono)">${e.runs ?? 1}</td>
                  <td style="font-family:var(--mono);font-size:11.5px;white-space:nowrap">${esc((e.last_tried || '').replace('T', ' ').slice(0, 19))}</td>
                  <td style="min-width:300px;max-width:520px">
                    <div style="font-family:var(--mono);font-size:11.5px;color:var(--amber);margin-bottom:4px;word-break:break-all">${esc(e.recipe_cli)}</div>
                    <pre class="raw-out" style="max-height:110px;padding:7px 9px;font-size:12px">${esc(e.top_plaintext || '')}</pre>
                    <div class="row" style="margin-top:6px">
                      <input class="tl-note" data-hash="${esc(e.hash)}" type="text" value="${esc(e.notes || '')}" placeholder="Notes…" style="flex:1;padding:4px 8px;font-size:12px">
                      <button class="sm tl-save-note" data-hash="${esc(e.hash)}">Save</button>
                    </div>
                  </td>
                  <td>
                    <div style="display:flex;flex-direction:column;gap:5px">
                      <button class="sm amber-btn tl-load" data-hash="${esc(e.hash)}">Load in Workbench</button>
                      <button class="sm tl-copy" data-cli="${esc(e.recipe_cli)}">Copy CLI</button>
                    </div>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      `}
    </div>
  `;

  $$('[data-fv]').forEach(b => b.onclick = () => { t.verdict = b.dataset.fv; renderTriedTab(); });
  $('#btn-tried-refresh').onclick = () => renderTriedTab();
  $('#tl-sort').onchange = (e) => { t.sort = e.target.value; renderTriedTab(); };
  let timer;
  const triggerSearch = () => { clearTimeout(timer); timer = setTimeout(() => renderTriedTab(), 220); };
  $('#tl-page').oninput = (e) => { t.page = e.target.value.trim(); triggerSearch(); };
  $('#tl-q').oninput = (e) => { t.q = e.target.value; triggerSearch(); };

  $$('.tl-verdict').forEach(sel => {
    sel.onchange = async (e) => {
      try {
        const res = await api('/api/tried/' + encodeURIComponent(sel.dataset.hash), {
          method: 'POST',
          body: JSON.stringify({ verdict: e.target.value }),
        });
        sel.className = 'tl-verdict pill ' + res.entry.verdict;
        updateSidebarStats(res.stats);
        toast(`Updated ${sel.dataset.hash.slice(0, 10)} → ${res.entry.verdict.toUpperCase()}.`, 'ok');
      } catch (err) { toast(err.message, 'error'); }
    };
  });

  $$('.tl-save-note').forEach(btn => {
    btn.onclick = async () => {
      const h = btn.dataset.hash;
      const inp = $(`.tl-note[data-hash="${h}"]`);
      try {
        await api('/api/tried/' + encodeURIComponent(h), {
          method: 'POST',
          body: JSON.stringify({ notes: inp.value }),
        });
        toast('Note saved.', 'ok');
      } catch (err) { toast(err.message, 'error'); }
    };
  });

  $$('.tl-copy').forEach(btn => { btn.onclick = () => copyText(btn.dataset.cli, 'CLI command copied'); });

  $$('.tl-load').forEach(btn => {
    btn.onclick = () => {
      const entry = t.entries.find(x => x.hash === btn.dataset.hash);
      if (!entry) return;
      const rec = entry.recipe || {};
      state.chain.pages = (rec.pages || [65]).join(rec.concat ? '+' : ',');
      state.chain.concat = Boolean(rec.concat);
      state.chain.runes = rec.runes || '';
      state.chain.lines = rec.lines || '';
      state.chain.section = rec.section || '';
      state.chain.letters = rec.letters || '';
      state.chain.steps = (rec.steps || []).map(s => ({
        step: s.step,
        enabled: true,
        params: Object.fromEntries(Object.entries(s.params || {}).map(([k, v]) => [k, v === null ? '' : String(v)])),
      }));
      go('workbench');
      toast(`Loaded recipe ${entry.hash.slice(0, 10)} into Chain Workbench.`, 'ok');
    };
  });
}

// =========================================================================
// 03 · PAGE EXPLORER
// =========================================================================
async function renderPagesTab() {
  $('#view').innerHTML = '<div class="panel"><p>Loading Liber Primus page…</p></div>';
  try {
    state.pageDetail = await api('/api/pages/' + state.currentPage);
  } catch (err) {
    toast('Failed to load page: ' + err.message, 'error');
    return;
  }
  const d = state.pageDetail;
  const gpPrime = isPrime(d.gp_sum);

  $('#view').innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <div class="row">
          <button class="sm" id="pg-prev" ${d.page <= 1 ? 'disabled' : ''}>← Prev</button>
          <select id="pg-pick">
            ${state.pages.map(p => `<option value="${p.page}" ${p.page === d.page ? 'selected' : ''}>Page ${p.page} (${p.runes} runes · ${p.status})</option>`).join('')}
          </select>
          <button class="sm" id="pg-next" ${d.page >= state.pages.length ? 'disabled' : ''}>Next →</button>
          <span class="pill ${d.solved ? 'solved' : 'crimson'}">${esc(d.status)}</span>
          ${d.lp2_image != null ? `<span class="pill">LP2 image ${d.lp2_image}</span>` : ''}
        </div>
        <div class="row">
          <button class="sm amber-btn" id="pg-send-wb">⚡ Open in Chain Workbench</button>
          <button class="sm" id="pg-new-note">+ Note on Page ${d.page}</button>
        </div>
      </div>

      <div class="grid-4" style="margin-bottom:14px">
        <div class="stat-card"><small>Runes</small><span class="stat-val">${d.runes}</span></div>
        <div class="stat-card"><small>Words</small><span class="stat-val">${d.words}</span></div>
        <div class="stat-card"><small>Lines</small><span class="stat-val">${d.lines}</span></div>
        <div class="stat-card ${gpPrime ? 'lead' : ''}"><small>GP Prime Sum</small><span class="stat-val">${d.gp_sum}${gpPrime ? ' ★' : ''}</span></div>
      </div>

      <div class="row-between" style="margin-bottom:12px">
        <div class="row" style="gap:6px">
          ${[
            ['sbs', 'Side-by-Side (Rune · Latin · Prime)'],
            ['raw', 'Raw Runes'],
            ['latin', 'Latin'],
            ['primes', 'Prime Values'],
            ['freq', 'Rune Frequency'],
          ].map(([k, lbl]) => `<button class="sm ${state.pageViewMode === k ? 'primary' : ''}" data-pvm="${k}">${lbl}</button>`).join('')}
        </div>
        <label class="check-inline">Preview local scan: <input type="file" id="pg-scan" accept="image/*" style="padding:3px 6px;font-size:12px"></label>
      </div>

      <div id="pg-scan-box" style="margin-bottom:12px"></div>
      <div id="pg-body"></div>
    </div>
  `;

  const body = $('#pg-body');
  if (state.pageViewMode === 'sbs') {
    body.innerHTML = renderSideBySide(d.tokens);
  } else if (state.pageViewMode === 'raw') {
    body.innerHTML = `<pre class="raw-out" style="font-size:21px">${esc(d.raw)}</pre>`;
  } else if (state.pageViewMode === 'latin') {
    const txt = d.tokens.map(t => t.l + (t.br || '')).join('');
    body.innerHTML = `<pre class="raw-out">${esc(txt)}</pre>`;
  } else if (state.pageViewMode === 'primes') {
    const txt = d.tokens.map(t => t.p + (t.br ? (t.br.includes('\n') ? '\n' : '  |  ') : ' ')).join('');
    body.innerHTML = `<pre class="raw-out">${esc(txt)}</pre>`;
  } else if (state.pageViewMode === 'freq') {
    body.innerHTML = '<canvas id="freq-canvas" width="1100" height="220"></canvas>';
    const canvas = $('#freq-canvas');
    const g = canvas.getContext('2d');
    const mx = Math.max(1, ...d.freq.map(x => x.count));
    const bw = 1080 / 29;
    d.freq.forEach((f, i) => {
      const h = (f.count / mx) * 155;
      g.fillStyle = '#e03c2c';
      g.fillRect(10 + i * bw + 3, 175 - h, bw - 8, h);
      g.fillStyle = '#f7be58';
      g.font = '14px monospace';
      g.textAlign = 'center';
      g.fillText(f.r, 10 + i * bw + bw / 2, 196);
      g.fillStyle = '#9a958c';
      g.font = '10px monospace';
      g.fillText(String(f.count), 10 + i * bw + bw / 2, 170 - h);
    });
  }

  const pIdx = state.pages.findIndex(x => x.page === d.page);
  $('#pg-prev').disabled = pIdx <= 0;
  $('#pg-next').disabled = pIdx < 0 || pIdx >= state.pages.length - 1;
  $('#pg-prev').onclick = () => { if (pIdx > 0) { state.currentPage = state.pages[pIdx - 1].page; renderPagesTab(); } };
  $('#pg-next').onclick = () => { if (pIdx >= 0 && pIdx < state.pages.length - 1) { state.currentPage = state.pages[pIdx + 1].page; renderPagesTab(); } };
  $('#pg-pick').onchange = (e) => { state.currentPage = Number(e.target.value); renderPagesTab(); };
  $$('[data-pvm]').forEach(b => b.onclick = () => { state.pageViewMode = b.dataset.pvm; renderPagesTab(); });
  $('#pg-send-wb').onclick = () => { state.chain.pages = String(d.page); go('workbench'); };
  $('#pg-new-note').onclick = () => { go('notebook'); openNoteEditor({}, `Page ${d.page} — `); };
  $('#pg-scan').onchange = (e) => {
    const f = e.target.files[0];
    if (!f) return;
    const img = new Image();
    img.src = URL.createObjectURL(f);
    img.style.maxHeight = '420px';
    img.style.borderRadius = '8px';
    img.onload = () => URL.revokeObjectURL(img.src);
    $('#pg-scan-box').replaceChildren(img);
  };
}

// =========================================================================
// 04 · RESULTS & CLI RUNS
// =========================================================================
async function renderResultsTab() {
  try {
    const r = await api('/api/runs');
    state.cliRuns = r.runs || [];
  } catch (_) {}

  $('#view').innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Saved CLI Runs &amp; Imported Reports</h2>
      </div>
      <div class="grid-2">
        <div>
          <label class="field-label">Load a CLI run from lpknife/lpk_runs/</label>
          <div class="row">
            <select id="cli-run-sel" style="flex:1">
              <option value="">Select a saved CLI run (${state.cliRuns.length} found)…</option>
              ${state.cliRuns.map(x => `<option value="${esc(x.name)}">${esc(x.name)} (pages=${esc(x.pages)})</option>`).join('')}
            </select>
            <button class="sm amber-btn" id="btn-load-cli-run">Load</button>
          </div>
        </div>
        <div>
          <label class="field-label">Or import a local report (.json, .jsonl, .tsv up to 5 MB)</label>
          <input type="file" id="rep-file" accept=".json,.jsonl,.tsv" style="width:100%">
        </div>
      </div>

      ${state.local.reports.length ? `
        <div class="row" style="margin-top:12px">
          <label class="check-inline">Active report:
            <select id="rep-pick">
              ${state.local.reports.map((r, i) => `<option value="${i}" ${i === state.activeReportIdx ? 'selected' : ''}>${esc(r.name)} (${r.rows.length} rows)</option>`).join('')}
            </select>
          </label>
        </div>
      ` : ''}
    </div>

    <div id="rep-output"></div>
  `;

  $('#btn-load-cli-run').onclick = async () => {
    const name = $('#cli-run-sel').value;
    if (!name) return;
    try {
      const data = await api('/api/runs/' + encodeURIComponent(name));
      if (!data.rows.length) return toast('No rows in that run.', 'error');
      await saveLocal({ ...state.local, reports: [{ name: 'CLI: ' + data.name, rows: data.rows }, ...state.local.reports] });
      state.activeReportIdx = 0;
      renderResultsTab();
    } catch (err) { toast(err.message, 'error'); }
  };

  $('#rep-file').onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    if (f.size > 5_000_000) return toast('File exceeds 5 MB limit.', 'error');
    try {
      const t = (await f.text()).trim();
      const lines = t.split(/\r?\n/);
      let rows;
      if (/\.tsv$/i.test(f.name)) {
        const keys = lines.shift().split('\t');
        rows = lines.map(l => Object.fromEntries(l.split('\t').map((x, i) => [keys[i], x])));
      } else if (/\.jsonl$/i.test(f.name)) {
        rows = lines.map(l => JSON.parse(l));
      } else {
        rows = JSON.parse(t);
      }
      if (!Array.isArray(rows) || !rows.length || typeof rows[0] !== 'object') {
        return toast('Expected a non-empty list of row objects.', 'error');
      }
      await saveLocal({ ...state.local, reports: [{ name: f.name, rows }, ...state.local.reports] });
      state.activeReportIdx = 0;
      renderResultsTab();
    } catch (err) { toast('Parse error: ' + err.message, 'error'); }
  };

  const pick = $('#rep-pick');
  if (pick) pick.onchange = (e) => { state.activeReportIdx = Number(e.target.value); renderReportTable(); };
  renderReportTable();
}

function renderReportTable() {
  const host = $('#rep-output');
  const rep = state.local.reports[state.activeReportIdx];
  if (!host || !rep) return;
  const rows = rep.rows;
  const keys = [...new Set(rows.flatMap(Object.keys))];
  const nums = keys.filter(k => rows.some(r => typeof r[k] === 'number'));

  host.innerHTML = `
    <div class="panel">
      <div class="row" style="margin-bottom:10px">
        <input id="rep-filter" type="text" placeholder="Filter rows…" style="flex:1;min-width:200px">
        ${nums.length ? `<select id="rep-metric">${nums.map(k => `<option value="${esc(k)}">${esc(k)}</option>`).join('')}</select>` : ''}
      </div>
      ${nums.length ? '<canvas id="rep-canvas" width="1000" height="190" style="margin-bottom:10px"></canvas>' : ''}
      <small id="rep-count"></small>
      <div class="table-wrap"><table id="rep-table"></table></div>
    </div>
  `;

  let sortCol = null, dir = 1;
  const draw = () => {
    const q = ($('#rep-filter').value || '').toLowerCase();
    const filtered = rows.filter(r => !q || JSON.stringify(r).toLowerCase().includes(q));
    if (sortCol) filtered.sort((a, b) => dir * String(a[sortCol] ?? '').localeCompare(String(b[sortCol] ?? ''), undefined, { numeric: true }));
    const slice = filtered.slice(0, 150);
    $('#rep-count').textContent = `Showing ${slice.length} of ${filtered.length} rows`;

    if (nums.length) {
      const k = $('#rep-metric').value;
      const c = $('#rep-canvas'), g = c.getContext('2d');
      g.clearRect(0, 0, 1000, 190);
      const vals = slice.slice(0, 100).map(r => Number(r[k]) || 0);
      const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), unit = 165 / (hi - lo || 1);
      g.fillStyle = '#e03c2c';
      vals.forEach((x, i) => g.fillRect(i * 1000 / Math.max(1, vals.length), 12 + hi * unit, 850 / Math.max(1, vals.length), -x * unit));
    }

    $('#rep-table').innerHTML =
      '<thead><tr>' + keys.map(h => `<th><button class="sm rep-sort" data-col="${esc(h)}">${esc(h)}${sortCol === h ? (dir === 1 ? ' ↑' : ' ↓') : ''}</button></th>`).join('') + '</tr></thead>' +
      '<tbody>' + slice.map(r => '<tr>' + keys.map(h => `<td style="font-family:var(--mono);font-size:12px">${esc(typeof r[h] === 'object' ? JSON.stringify(r[h]) : r[h])}</td>`).join('') + '</tr>').join('') + '</tbody>';

    $$('.rep-sort').forEach(b => b.onclick = () => {
      dir = sortCol === b.dataset.col ? -dir : 1;
      sortCol = b.dataset.col;
      draw();
    });
  };
  $('#rep-filter').oninput = draw;
  if ($('#rep-metric')) $('#rep-metric').onchange = draw;
  draw();
}

// =========================================================================
// 05 · NOTEBOOK (Browser IndexedDB + JSON Backup)
// =========================================================================
function renderNotebookTab() {
  $('#view').innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Research Notebook</h2>
        <div class="row">
          <button class="primary sm" id="nb-new">+ New Note</button>
          <button class="sm" id="nb-export">Backup JSON</button>
          <label class="sm" style="cursor:pointer;display:inline-flex;align-items:center;gap:6px;padding:5px 9px;border:1px solid var(--line);border-radius:7px;background:var(--panel-2)">
            Restore JSON <input type="file" id="nb-import" accept=".json" style="display:none">
          </label>
        </div>
      </div>
      <div id="nb-list">
        ${state.local.notes.length ? state.local.notes.map((n, i) => `
          <div class="step-card" style="cursor:pointer" data-nidx="${i}">
            <div class="row-between">
              <strong>${esc(n.title)}</strong>
              <small style="margin:0">${esc(n.date)}</small>
            </div>
            <p style="margin:6px 0 0;font-size:13px">${esc((n.body || '').slice(0, 180))}</p>
          </div>
        `).join('') : '<p>No notes yet. Click "+ New Note" or add a note from any page in Page Explorer.</p>'}
      </div>
    </div>
  `;
  $('#nb-new').onclick = () => openNoteEditor();
  $('#nb-export').onclick = () => downloadBlob(JSON.stringify(state.local, null, 2), 'lpknife_notebook_backup.json', 'application/json');
  $('#nb-import').onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try {
      const obj = JSON.parse(await f.text());
      await saveLocal({ notes: obj.notes || [], reports: obj.reports || [] });
      toast('Notebook restored.', 'ok');
      renderNotebookTab();
    } catch (err) { toast('Invalid backup JSON: ' + err.message, 'error'); }
  };
  $$('#nb-list .step-card').forEach(c => {
    c.onclick = () => openNoteEditor(state.local.notes[Number(c.dataset.nidx)]);
  });
}

function openNoteEditor(note = {}, defaultTitle = '') {
  $('#view').innerHTML = `
    <div class="panel">
      <h2>${note.title ? 'Edit Research Note' : 'New Research Note'}</h2>
      <form id="note-form">
        <label class="field-label">Title</label>
        <input id="nf-title" type="text" required value="${esc(note.title || defaultTitle)}" style="width:100%;margin-bottom:12px">
        <label class="field-label">Observations</label>
        <textarea id="nf-body" style="margin-bottom:12px">${esc(note.body || '')}</textarea>
        <div class="row">
          <button class="primary" type="submit">Save Note</button>
          <button type="button" id="nf-cancel">Cancel</button>
          ${note.title ? '<button type="button" class="danger" id="nf-del">Delete</button>' : ''}
        </div>
      </form>
    </div>
  `;
  $('#nf-cancel').onclick = () => renderNotebookTab();
  if ($('#nf-del')) {
    $('#nf-del').onclick = async () => {
      await saveLocal({ ...state.local, notes: state.local.notes.filter(x => x !== note) });
      renderNotebookTab();
    };
  }
  $('#note-form').onsubmit = async (e) => {
    e.preventDefault();
    const updated = { title: $('#nf-title').value, body: $('#nf-body').value, date: new Date().toLocaleString() };
    await saveLocal({ ...state.local, notes: [updated, ...state.local.notes.filter(x => x !== note)] });
    toast('Note saved.', 'ok');
    renderNotebookTab();
  };
}

// =========================================================================
// 06 · GEMATRIA PRIMUS, PLUGINS & DOCS
// =========================================================================
function renderDocsTab() {
  const gp = state.meta?.gp || [];
  const plugins = state.meta?.plugins || [];
  $('#view').innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>Gematria Primus Calculator &amp; Reference</h2>
        <span class="pill lead">29 Runes · Primes 2 → 109</span>
      </div>
      <div class="row" style="margin-bottom:12px">
        <input id="gp-input" type="text" placeholder="Type Latin text (e.g. DIVINITY, CICADA, PRIMES) or runes…" style="flex:1;min-width:260px">
      </div>
      <div id="gp-calc-out" style="margin-bottom:14px"></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Idx</th><th>Rune</th><th>Latin</th><th>Prime</th><th>Idx</th><th>Rune</th><th>Latin</th><th>Prime</th></tr></thead>
          <tbody>
            ${Array.from({ length: 15 }, (_, row) => {
              const a = gp[row], b = gp[row + 15];
              return `<tr>
                <td style="font-family:var(--mono)">${a ? a.i : ''}</td>
                <td style="font-family:var(--mono);font-size:18px;color:var(--amber-bright)">${a ? a.r : ''}</td>
                <td style="font-family:var(--mono);font-weight:700">${a ? a.l : ''}</td>
                <td style="font-family:var(--mono)">${a ? a.p : ''}</td>
                <td style="font-family:var(--mono)">${b ? b.i : ''}</td>
                <td style="font-family:var(--mono);font-size:18px;color:var(--amber-bright)">${b ? b.r : ''}</td>
                <td style="font-family:var(--mono);font-weight:700">${b ? b.l : ''}</td>
                <td style="font-family:var(--mono)">${b ? b.p : ''}</td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head"><h2>Loaded Plugins (${plugins.length}) &amp; Registered Steps (${state.meta?.steps.length || 0})</h2></div>
      <div class="row" style="margin-bottom:12px">
        ${plugins.map(p => `<span class="pill lead">${esc(p.file)}</span>`).join('') || '<p>No plugin files.</p>'}
      </div>
      <details>
        <summary style="cursor:pointer;font:600 12px var(--mono);color:var(--amber)">View all registered steps</summary>
        <pre class="raw-out" style="margin-top:10px">${esc((state.meta?.steps || []).map(s => s.name.padEnd(18) + ' [' + s.group + ']  ' + s.doc).join('\n'))}</pre>
      </details>
    </div>

    ${['lpknife/README.md', 'README.md', 'AGENTS.md'].map(k => `
      <details class="panel">
        <summary style="cursor:pointer;font:600 14px var(--serif);color:var(--ink)">${esc(k)}</summary>
        <pre class="raw-out" style="margin-top:12px">${esc(state.resources[k] || 'Not found.')}</pre>
      </details>
    `).join('')}
  `;

  const latMap = {};
  const runeMap = {};
  for (const g of gp) { latMap[g.l] = g; runeMap[g.r] = g; }
  latMap['V'] = latMap['U']; latMap['K'] = latMap['C']; latMap['Q'] = latMap['C']; latMap['Z'] = latMap['S'];
  const toks = Object.keys(latMap).sort((a, b) => b.length - a.length);

  $('#gp-input').oninput = (e) => {
    const raw = e.target.value;
    if (!raw.trim()) { $('#gp-calc-out').innerHTML = ''; return; }
    const matched = [];
    let i = 0;
    const up = raw.toUpperCase();
    while (i < up.length) {
      if (runeMap[raw[i]]) { matched.push(runeMap[raw[i]]); i++; continue; }
      let hit = false;
      for (const tk of toks) {
        if (up.startsWith(tk, i)) { matched.push(latMap[tk]); i += tk.length; hit = true; break; }
      }
      if (!hit) i++;
    }
    const sum = matched.reduce((a, b) => a + b.p, 0);
    const pr = isPrime(sum);
    $('#gp-calc-out').innerHTML = `
      <div class="row" style="margin-bottom:6px">
        <span class="pill">Runes: ${matched.length}</span>
        <span class="pill ${pr ? 'lead' : ''}">GP Sum: ${sum}${pr ? ' (PRIME)' : ''}</span>
        <span class="pill">mod 29: ${sum % 29}</span>
      </div>
      <div style="font-family:var(--mono);font-size:18px;color:var(--amber-bright);letter-spacing:2px">${esc(matched.map(x => x.r).join(''))}</div>
      <div style="font-family:var(--mono);font-size:12px;color:var(--muted);margin-top:4px">${matched.map(x => x.l + '(' + x.p + ')').join(' + ')} = ${sum}</div>
    `;
  };
}

// =========================================================================
// BOOTSTRAP
// =========================================================================
async function boot() {
  $('#toggle-sidebar').onclick = () => document.body.classList.toggle('compact');
  $('#crt-toggle').onchange = (e) => document.body.classList.toggle('crt', e.target.checked);

  await initDB();
  try {
    setStatus('Loading LPKnife…', true);
    const [meta, pagesRes, triedRes, resources] = await Promise.all([
      api('/api/meta'),
      api('/api/pages'),
      api('/api/tried?limit=1'),
      fetch('/resources').then(r => r.json()).catch(() => ({})),
    ]);
    state.meta = meta;
    state.pages = pagesRes.pages || [];
    state.resources = resources;
    updateSidebarStats(triedRes.stats);
    setStatus('LPK Engine Ready', false);
    const h = (location.hash || '').replace(/^#/, '');
    if (h === 'run-p65') { go('workbench'); await executeChain(); }
    else if (TABS.some(t => t.id === h)) { go(h); }
    else { go('workbench'); }
  } catch (err) {
    setStatus('Server Error', false);
    toast('Failed to initialize LPKnife Workbench: ' + err.message, 'error');
  }
}

boot();
