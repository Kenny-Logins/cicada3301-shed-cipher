/* LPKnife Workbench v2 — Visual Module Chain Builder & Cicada 3301 Terminal UI (Offline-First) */
const $ = (q, el = document) => el.querySelector(q);
const $$ = (q, el = document) => [...el.querySelectorAll(q)];
const esc = (x) => String(x ?? '')
  .replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;');

const TABS = [
  { id: 'workbench', num: '01', label: 'Chain Builder' },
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
  presets: { known_solves: [], theoretical: [], comprehensive: [], leads: [], user: [] },
  presetTab: 'known_solves',
  paletteQuery: '',
  paletteGroup: 'all',
  pages: [],
  pageDetail: null,
  currentPage: 65,
  pageViewMode: 'sbs',
  resources: {},
  cliRuns: [],
  dragPayload: null,
  chain: {
    pages: '65',
    concat: false,
    runes: '',
    lines: '',
    section: '',
    letters: '',
    rank: 'quad',
    top: 50,
    skip_tried: false,
    include_solved: false,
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
  nearMissOnly: false,
  running: false,
  tried: { entries: [], stats: { total: 0, lead: 0, dead: 0, untested: 0, near_miss: 0 }, verdict: 'all', page: '', q: '', sort: 'last_tried', path: '', near_miss: false },
  db: null,
  local: { notes: [], reports: [] },
  activeReportIdx: 0,
};

function toast(msg, kind = '') {
  const el = $('#toast');
  if (!el) return;
  el.textContent = msg || '';
  el.className = kind;
}

function setStatus(text, busy = false) {
  const el = $('#server-status');
  if (!el) return;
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

function makeStepObj(name) {
  const sd = getStepDef(name);
  const params = {};
  if (sd) {
    for (const p of sd.params) {
      if (p.default !== null && p.default !== undefined && p.default !== '' && String(p.default).toLowerCase() !== 'none') {
        params[p.name] = String(p.default);
      }
    }
  }
  return { step: name, enabled: true, params };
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
  if (c.include_solved) parts.push('--include-solved');
  for (const st of c.steps) {
    if (!st.enabled) continue;
    const sd = getStepDef(st.step);
    const kvs = [];
    for (const [k, v] of Object.entries(st.params || {})) {
      if (v === '' || v === null || v === undefined) continue;
      const def = sd?.params.find(p => p.name === k)?.default;
      if (String(v) !== String(def) && !(String(v).toLowerCase() === 'none' && def == null)) {
        kvs.push(k + '=' + v);
      }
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
    if (isWord) { curLine.push(curWord); curWord = []; }
    if (isLine) { lines.push(curLine); curLine = []; }
  }
  if (curWord.length) curLine.push(curWord);
  if (curLine.length) lines.push(curLine);

  return '<div class="sbs-wrap">' + lines.map(line =>
    '<div class="sbs-line">' + line.map(word =>
      '<div class="sbs-word">' + word.map(t =>
        `<span class="sbs-tok" title="Index ${t.i} · Prime ${t.p}"><span class="r runic">${esc(t.r)}</span><span class="l">${esc(t.l)}</span><span class="p">${t.p}</span></span>`
      ).join('') + '</div>'
    ).join('') + '</div>'
  ).join('') + '</div>';
}

function renderNav() {
  $('#nav').innerHTML = TABS.map(t =>
    `<button data-tab="${t.id}" class="${state.tab === t.id ? 'active' : ''}" title="${t.label}"><b>${t.num}</b><span>${t.label}</span></button>`
  ).join('');
  $$('#nav button').forEach(btn => { btn.onclick = () => go(btn.dataset.tab); });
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
// 01 · VISUAL MODULE CHAIN BUILDER + CATEGORIZED PRESET LIBRARY
// =========================================================================
function applyPresetObject(p, autoRun = false) {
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
    const enabled = d.enabled !== false;
    const srcParams = (d.params && typeof d.params === 'object') ? d.params : (() => {
      const out = {};
      for (const [k, v] of Object.entries(d)) {
        if (!['step', 'name', 'enabled'].includes(k)) out[k] = v;
      }
      return out;
    })();
    const params = {};
    for (const [k, v] of Object.entries(srcParams)) {
      if (v !== null && v !== undefined) params[k] = String(v);
    }
    return { step: sname, enabled, params };
  });
  state.runResponse = null;
  toast(`Loaded preset "${p.name || p.id}".`, 'ok');
  renderWorkbench();
  if (autoRun) executeChain();
}

function renderPresetLibrary() {
  const pr = state.presets;
  const tabDefs = [
    ['known_solves', `Known Solves (${pr.known_solves.length})`],
    ['theoretical', `Theoretical (${pr.theoretical.length})`],
    ['comprehensive', `Comprehensive Analysis (${(pr.comprehensive || []).length})`],
    ['leads', `Tried-Log Leads (${pr.leads.length})`],
    ['user', `User Saved (${pr.user.length})`],
  ];
  const items = pr[state.presetTab] || [];

  return `
    <div class="panel">
      <div class="panel-head">
        <h2>Preset Library</h2>
        <div class="row">
          <button class="sm accent-btn" id="btn-save-user-preset">+ Save Current Chain</button>
          <a href="/api/user-presets/export" download><button class="sm">Export Saved JSON</button></a>
          <label class="sm" style="cursor:pointer;display:inline-flex;align-items:center;gap:5px;padding:5px 9px;border:1px solid var(--line);border-radius:7px;background:var(--panel-2);font-size:12px">
            Import JSON <input type="file" id="inp-import-presets" accept=".json" style="display:none">
          </label>
        </div>
      </div>

      <div class="preset-tabs">
        ${tabDefs.map(([id, lbl]) => `<button class="sm ${state.presetTab === id ? 'primary' : ''}" data-ptab="${id}">${lbl}</button>`).join('')}
      </div>

      <div class="preset-grid">
        ${items.length ? items.map((p, idx) => `
          <div class="preset-card">
            <div>
              <div class="row-between" style="gap:6px;margin-bottom:4px">
                <span class="preset-card-title">${esc(p.name)}</span>
                <span class="pill">p${esc(p.pages || '?')}</span>
              </div>
              <div class="preset-card-desc">${esc(p.description || (p.steps || []).map(s => s.step || s).join(' → ') || 'Plain runes')}</div>
            </div>
            <div class="row-between">
              <div class="row" style="gap:5px">
                <button class="sm accent-btn pr-load" data-pidx="${idx}">Load</button>
                <button class="sm primary pr-run" data-pidx="${idx}">Load &amp; Run</button>
              </div>
              ${state.presetTab === 'user' ? `
                <div class="row" style="gap:4px">
                  <button class="sm pr-rename" data-pid="${esc(p.id)}" title="Rename">✎</button>
                  <button class="sm danger pr-del" data-pid="${esc(p.id)}" title="Delete">✕</button>
                </div>
              ` : ''}
            </div>
          </div>
        `).join('') : `<p style="margin:8px 0">No presets in this section yet.${state.presetTab === 'user' ? ' Build a chain below and click "+ Save Current Chain".' : ''}</p>`}
      </div>
    </div>
  `;
}

function renderPaletteItems() {
  const q = state.paletteQuery.trim().toLowerCase();
  const grp = state.paletteGroup;
  const byGroup = {};
  for (const s of (state.meta?.steps || [])) {
    if (grp !== 'all' && s.group !== grp) continue;
    if (q && !s.name.toLowerCase().includes(q) && !s.doc.toLowerCase().includes(q) && !s.group.toLowerCase().includes(q)) continue;
    (byGroup[s.group] ||= []).push(s);
  }
  const orderedGroups = [
    ...GROUP_ORDER.filter(g => byGroup[g]),
    ...Object.keys(byGroup).filter(g => !GROUP_ORDER.includes(g)).sort(),
  ];
  if (!orderedGroups.length) return '<p style="font-size:12px;margin-top:8px">No matching modules.</p>';

  return orderedGroups.map(g => `
    <div class="pal-group-title">${esc(g)} (${byGroup[g].length})</div>
    ${byGroup[g].map(s => `
      <div class="mod-chip" draggable="true" data-mod="${esc(s.name)}" title="${esc(s.doc)}">
        <div class="mod-chip-info">
          <div class="mod-chip-name"><span class="mod-grip">⋮⋮</span>${esc(s.name)}</div>
          <div class="mod-chip-doc">${esc(s.doc)}</div>
        </div>
        <button type="button" class="mod-add-btn" data-add-mod="${esc(s.name)}" title="Add ${esc(s.name)} to chain">+</button>
      </div>
    `).join('')}
  `).join('');
}

function renderWorkbench() {
  const c = state.chain;
  const combosEst = estimateCombos();
  const allGroups = [...new Set((state.meta?.steps || []).map(s => s.group))];
  const orderedAllGroups = [
    ...GROUP_ORDER.filter(g => allGroups.includes(g)),
    ...allGroups.filter(g => !GROUP_ORDER.includes(g)).sort(),
  ];
  const trace = state.runResponse?.step_trace || null;

  $('#view').innerHTML = `
    <section class="hero">
      <div class="hero-kicker">Cicada 3301 &nbsp;·&nbsp; Liber Primus Cipher Engine &nbsp;·&nbsp; ${state.meta?.steps.length || 0} Modules Ready</div>
      <h1>LPKnife Visual Chain Builder</h1>
      <p>Drag modules from the palette onto the chain rail (or tap <b>+</b> on mobile), configure parameters or sweeps, load verified solves &amp; saved presets, and run directly against the Liber Primus transcription.</p>
    </section>

    ${renderPresetLibrary()}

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
        <h2>2. Visual Module Chain <span class="pill lead">${c.steps.filter(s => s.enabled).length} active</span> <span class="pill">${combosEst.toLocaleString()} combo${combosEst === 1 ? '' : 's'}</span></h2>
        <div class="row">
          <button class="sm danger" id="btn-clear-steps">Clear Rail</button>
        </div>
      </div>

      <div class="builder-layout">
        <div class="palette-box">
          <label class="field-label">Module Palette (drag or tap +)</label>
          <input id="pal-search" type="text" value="${esc(state.paletteQuery)}" placeholder="Search mask, stream, vigenere, prime…" style="width:100%;margin-bottom:8px">
          <select id="pal-group" style="width:100%">
            <option value="all" ${state.paletteGroup === 'all' ? 'selected' : ''}>All categories (${state.meta?.steps.length || 0})</option>
            ${orderedAllGroups.map(g => `<option value="${esc(g)}" ${state.paletteGroup === g ? 'selected' : ''}>${esc(g.toUpperCase())}</option>`).join('')}
          </select>
          <div class="palette-list" id="palette-list">
            ${renderPaletteItems()}
          </div>
        </div>

        <div class="rail-box">
          <div class="rail-terminal">
            <span>INPUT · Liber Primus Page ${esc(c.pages || '65')}${c.concat ? ' (concat)' : ''}</span>
            <span class="pill">mod 29 runes</span>
          </div>
          <div class="rail-connector">│ ▼</div>

          <div id="chain-rail">
            ${c.steps.map((st, idx) => {
              const stageTrace = trace && trace[idx + 1] ? trace[idx + 1] : null;
              return renderStepCard(st, idx, stageTrace) + '<div class="rail-connector">│ ▼</div>';
            }).join('')}
          </div>

          <div class="rail-dropzone" id="rail-dropzone">
            + Drop a module here to append to chain (or tap + in the palette)
          </div>

          <div class="rail-connector">│ ▼</div>
          <div class="rail-terminal">
            <span>OUTPUT · Quadgram Scorer · Calibration · Tried Log</span>
            <span class="pill lead">rank: ${esc(c.rank)}</span>
          </div>

          <div class="cli-box" style="margin-top:14px">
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
              <label class="check-inline" title="Also run on already-solved master pages (1-15, 72, 73). Off by default; solved pages are excluded and reported.">
                <input type="checkbox" id="chk-include-solved" ${c.include_solved ? 'checked' : ''}>
                Include solved pages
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
      </div>
    </div>

    <div id="run-output"></div>
  `;

  // Bind Preset Library events
  $$('[data-ptab]').forEach(b => b.onclick = () => { state.presetTab = b.dataset.ptab; renderWorkbench(); });
  const activePresets = state.presets[state.presetTab] || [];
  $$('.pr-load').forEach(b => b.onclick = () => applyPresetObject(activePresets[Number(b.dataset.pidx)], false));
  $$('.pr-run').forEach(b => b.onclick = () => applyPresetObject(activePresets[Number(b.dataset.pidx)], true));

  $('#btn-save-user-preset').onclick = async () => {
    const name = prompt('Name for this saved chain preset:');
    if (!name || !name.trim()) return;
    const description = prompt('Optional short description:') || '';
    try {
      const res = await api('/api/user-presets', {
        method: 'POST',
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim(),
          pages: c.pages, concat: c.concat, runes: c.runes,
          lines: c.lines, section: c.section, letters: c.letters, steps: c.steps,
        }),
      });
      state.presets.user = res.presets;
      state.presetTab = 'user';
      toast(`Saved preset "${res.preset.name}" to user_presets.json.`, 'ok');
      renderWorkbench();
    } catch (err) { toast('Save failed: ' + err.message, 'error'); }
  };

  $('#inp-import-presets').onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try {
      const parsed = JSON.parse(await f.text());
      const res = await api('/api/user-presets/import', { method: 'POST', body: JSON.stringify(parsed) });
      state.presets.user = res.presets;
      state.presetTab = 'user';
      toast(`Imported ${res.added} preset(s).`, 'ok');
      renderWorkbench();
    } catch (err) { toast('Import failed: ' + err.message, 'error'); }
  };

  $$('.pr-rename').forEach(b => b.onclick = async () => {
    const pid = b.dataset.pid;
    const cur = state.presets.user.find(x => x.id === pid);
    const nextName = prompt('Rename preset:', cur?.name || '');
    if (!nextName || !nextName.trim()) return;
    try {
      const res = await api('/api/user-presets/' + encodeURIComponent(pid), {
        method: 'PATCH',
        body: JSON.stringify({ name: nextName.trim() }),
      });
      state.presets.user = res.presets;
      toast('Preset renamed.', 'ok');
      renderWorkbench();
    } catch (err) { toast(err.message, 'error'); }
  });

  $$('.pr-del').forEach(b => b.onclick = async () => {
    const pid = b.dataset.pid;
    if (!confirm('Delete this saved preset?')) return;
    try {
      const res = await api('/api/user-presets/' + encodeURIComponent(pid), { method: 'DELETE' });
      state.presets.user = res.presets;
      toast('Preset deleted.', 'ok');
      renderWorkbench();
    } catch (err) { toast(err.message, 'error'); }
  });

  $('#inp-pages').oninput = (e) => { c.pages = e.target.value; refreshCliPreview(); };
  $('#inp-runes').oninput = (e) => { c.runes = e.target.value; refreshCliPreview(); };
  $('#inp-lines').oninput = (e) => { c.lines = e.target.value; refreshCliPreview(); };
  $('#inp-letters').oninput = (e) => { c.letters = e.target.value; refreshCliPreview(); };
  $('#chk-concat').onchange = (e) => { c.concat = e.target.checked; refreshCliPreview(); };
  $('#btn-toggle-grid').onclick = () => { c.showPageGrid = !c.showPageGrid; renderWorkbench(); };
  $$('#page-grid .pg-btn').forEach(btn => { btn.onclick = () => { c.pages = btn.dataset.pg; renderWorkbench(); }; });
  $('#btn-clear-steps').onclick = () => { c.steps = []; state.runResponse = null; renderWorkbench(); };

  const bindPalette = () => {
    $$('#palette-list .mod-chip').forEach(chip => {
      chip.ondragstart = (e) => {
        state.dragPayload = { kind: 'palette', step: chip.dataset.mod };
        e.dataTransfer.effectAllowed = 'copy';
        e.dataTransfer.setData('text/plain', JSON.stringify(state.dragPayload));
      };
    });
    $$('#palette-list .mod-add-btn').forEach(btn => {
      btn.onclick = (e) => {
        e.stopPropagation();
        c.steps.push(makeStepObj(btn.dataset.addMod));
        renderWorkbench();
      };
    });
  };
  bindPalette();
  $('#pal-search').oninput = (e) => {
    state.paletteQuery = e.target.value;
    $('#palette-list').innerHTML = renderPaletteItems();
    bindPalette();
  };
  $('#pal-group').onchange = (e) => {
    state.paletteGroup = e.target.value;
    $('#palette-list').innerHTML = renderPaletteItems();
    bindPalette();
  };

  const readDrag = (e) => {
    if (state.dragPayload) return state.dragPayload;
    try { return JSON.parse(e.dataTransfer.getData('text/plain')); } catch (_) { return null; }
  };

  const dz = $('#rail-dropzone');
  dz.ondragover = (e) => { e.preventDefault(); dz.classList.add('drop-over'); };
  dz.ondragleave = () => dz.classList.remove('drop-over');
  dz.ondrop = (e) => {
    e.preventDefault();
    dz.classList.remove('drop-over');
    const p = readDrag(e);
    state.dragPayload = null;
    if (!p) return;
    if (p.kind === 'palette' && p.step) {
      c.steps.push(makeStepObj(p.step));
      renderWorkbench();
    } else if (p.kind === 'stage' && typeof p.idx === 'number') {
      const [moved] = c.steps.splice(p.idx, 1);
      c.steps.push(moved);
      renderWorkbench();
    }
  };

  $$('#chain-rail .step-card').forEach(card => {
    const idx = Number(card.dataset.idx);
    card.ondragstart = (e) => {
      if (e.target.tagName === 'INPUT') { e.preventDefault(); return; }
      state.dragPayload = { kind: 'stage', idx };
      card.classList.add('dragging');
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', JSON.stringify(state.dragPayload));
    };
    card.ondragend = () => { card.classList.remove('dragging'); state.dragPayload = null; };
    card.ondragover = (e) => { e.preventDefault(); card.classList.add('drop-over'); };
    card.ondragleave = () => card.classList.remove('drop-over');
    card.ondrop = (e) => {
      e.preventDefault();
      card.classList.remove('drop-over');
      const p = readDrag(e);
      state.dragPayload = null;
      if (!p) return;
      if (p.kind === 'palette' && p.step) {
        c.steps.splice(idx, 0, makeStepObj(p.step));
        renderWorkbench();
      } else if (p.kind === 'stage' && typeof p.idx === 'number' && p.idx !== idx) {
        const [moved] = c.steps.splice(p.idx, 1);
        c.steps.splice(idx, 0, moved);
        renderWorkbench();
      }
    };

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
  $('#chk-include-solved').onchange = (e) => { c.include_solved = e.target.checked; refreshCliPreview(); };
  $('#chk-log-tried').onchange = (e) => { c.log_tried = e.target.checked; };
  $('#sel-rank').onchange = (e) => { c.rank = e.target.value; renderWorkbench(); };
  $('#inp-top').onchange = (e) => { c.top = Math.max(1, Math.min(200, Number(e.target.value) || 50)); };
  $('#btn-run-chain').onclick = () => executeChain();

  if (state.runResponse) renderRunOutput();
}

function refreshCliPreview() {
  const el = $('#cli-preview');
  if (el) el.textContent = buildCliPreview();
}

function renderStepCard(st, idx, stageTrace) {
  const sd = getStepDef(st.step);
  const params = sd ? sd.params : [];
  return `
    <div class="step-card ${st.enabled ? '' : 'disabled'}" draggable="true" data-idx="${idx}">
      <div class="step-card-head">
        <div class="step-title" title="Drag to reorder stage">
          <span class="mod-grip">⋮⋮</span>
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
      ${stageTrace ? `<div class="step-live-preview" title="${esc(stageTrace.text || stageTrace.error || '')}">↳ stage out (${stageTrace.length ?? '?'} ${esc(stageTrace.kind || '')}): ${esc((stageTrace.text || stageTrace.error || '').replace(/\s+/g, ' '))}</div>` : ''}
    </div>
  `;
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
        pages: c.pages, concat: c.concat,
        runes: c.runes || null, lines: c.lines || null,
        section: c.section || null, letters: c.letters || null,
        rank: c.rank, top: c.top, skip_tried: c.skip_tried, log_tried: c.log_tried, include_solved: Boolean(c.include_solved),
        steps: c.steps.filter(s => s.enabled).map(s => ({ step: s.step, params: s.params })),
      }),
    });
    state.runResponse = resp;
    state.selectedResultIdx = 0;
    updateSidebarStats(resp.tried_stats);
    api('/api/presets').then(pr => { state.presets = pr; }).catch(() => {});
    const sm = resp.summary;
    const skipNote = sm.skipped_dead ? ` · ${sm.skipped_dead} skipped (already dead)` : '';
    toast(`Done in ${sm.elapsed_ms} ms — ${sm.executed} executed${skipNote}.`, 'ok');
    renderWorkbench();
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
  const nearMisses = state.runResponse.near_misses || results.filter(r => r.near_miss);
  const shown = state.nearMissOnly ? nearMisses : results;

  host.innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <h2>3. Run Results</h2>
        <div class="row">
          <label class="check-inline"><input type="checkbox" id="flt-near-miss" ${state.nearMissOnly ? 'checked' : ''}> Near-misses only</label>
          <button class="sm" id="btn-exp-res-csv" ${results.length ? '' : 'disabled'}>Export CSV</button>
          <button class="sm" id="btn-exp-res-json" ${results.length ? '' : 'disabled'}>Export JSON</button>
        </div>
      </div>

      <div class="grid-4" style="margin-bottom:14px">
        <div class="stat-card"><small>Executed</small><span class="stat-val">${summary.executed}</span></div>
        <div class="stat-card dead"><small>Skipped (Dead)</small><span class="stat-val">${summary.skipped_dead}</span></div>
        <div class="stat-card lead"><small>Best Quad</small><span class="stat-val">${summary.best_quad != null ? Number(summary.best_quad).toFixed(4) : 'n/a'}</span></div>
        <div class="stat-card near-miss"><small>Near-misses</small><span class="stat-val">${summary.near_miss_count ?? nearMisses.length}</span></div>
      </div>

      <div role="status" style="margin-bottom:12px; color:var(--green-bright)" ${summary.notice ? '' : 'hidden'}>${esc(summary.notice || '')}${summary.message ? ' ' + esc(summary.message) : ''}</div>

      ${renderCalibrationBar(summary.best_quad)}

      ${!results.length ? `
        <p style="color:var(--green-bright)">
          ${summary.skipped_dead > 0
            ? `All ${summary.skipped_dead} planned recipe(s) were skipped because they are already logged as DEAD. Check "Override / force rerun" above to re-evaluate them.`
            : 'No outputs produced for this chain.'}
        </p>
      ` : `
        <p style="margin:0 0 10px;color:var(--muted);font-size:12px">Near-miss means garbled text whose IoC still looks English. It is a hint only; every output stays listed. ${state.nearMissOnly ? `Showing ${shown.length} near-miss output(s).` : ''}</p>
        <div class="table-wrap" style="margin-bottom:16px">
          <table>
            <thead>
              <tr>
                <th>#</th><th>Page</th><th>Hash</th><th>Quad</th><th>Words</th><th>Cribs</th><th>IoC</th><th>Flag</th><th>Verdict</th><th>Steps</th><th>Plaintext (click row for full view)</th>
              </tr>
            </thead>
            <tbody>
              ${shown.map((r, i) => `
                <tr class="clickable ${i === state.selectedResultIdx ? 'selected-row' : ''}" data-ridx="${i}">
                  <td>${i + 1}</td>
                  <td>p${esc(r.unit)}</td>
                  <td style="font-family:var(--mono);font-size:12px;color:var(--muted)">${esc(r.hash.slice(0, 10))}</td>
                  <td style="font-family:var(--mono);font-weight:700;color:${(r.scores.quad ?? -99) >= -6.2 ? 'var(--green-bright)' : 'var(--ink)'}">${r.scores.quad != null ? r.scores.quad.toFixed(4) : 'n/a'}</td>
                  <td style="font-family:var(--mono)">${r.scores.words ?? 0}</td>
                  <td style="font-family:var(--mono)">${r.scores.cribs ?? 0}</td>
                  <td style="font-family:var(--mono)">${r.scores.ioc != null ? r.scores.ioc.toFixed(3) : 'n/a'}</td>
                  <td>${r.near_miss ? `<span class="pill near-miss">NEAR-MISS ioc=${r.near_miss_info?.ioc != null ? Number(r.near_miss_info.ioc).toFixed(3) : (r.scores.ioc != null ? r.scores.ioc.toFixed(3) : 'n/a')}</span>` : ''}</td>
                  <td>
                    <select class="inline-verdict pill ${esc(r.verdict)}" data-hash="${esc(r.hash)}" data-ridx="${i}" onclick="event.stopPropagation()">
                      ${['lead', 'dead', 'untested'].map(v => `<option value="${v}" ${r.verdict === v ? 'selected' : ''}>${v.toUpperCase()}</option>`).join('')}
                    </select>
                  </td>
                  <td style="font-family:var(--mono);font-size:11.5px;max-width:240px;overflow-wrap:anywhere">${esc(r.steps.map(s => s.step + '(' + Object.entries(s).filter(([k]) => k !== 'step').map(([k, v]) => k + '=' + v).join(',') + ')').join(' → '))}</td>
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

  const flt = $('#flt-near-miss');
  if (flt) flt.onchange = () => { state.nearMissOnly = flt.checked; state.selectedResultIdx = 0; renderRunOutput(); };

  $('#btn-exp-res-csv').onclick = () => exportResultsCSV(state.nearMissOnly ? nearMisses : results);
  $('#btn-exp-res-json').onclick = () => downloadBlob(JSON.stringify(state.nearMissOnly ? nearMisses : results, null, 2), 'lpknife_results.json', 'application/json');

  $$('#run-output tbody tr').forEach(tr => {
    tr.onclick = () => {
      state.selectedResultIdx = Number(tr.dataset.ridx);
      $$('#run-output tbody tr').forEach(x => x.classList.remove('selected-row'));
      tr.classList.add('selected-row');
      renderResultInspector(shown[state.selectedResultIdx], step_trace);
    };
  });

  $$('#run-output .inline-verdict').forEach(sel => {
    sel.onchange = async (e) => {
      const h = sel.dataset.hash;
      const ridx = Number(sel.dataset.ridx);
      const verdict = e.target.value;
      try {
        const res = await api('/api/tried/' + encodeURIComponent(h), { method: 'POST', body: JSON.stringify({ verdict }) });
        shown[ridx].verdict = res.entry.verdict;
        shown[ridx].verdict_source = res.entry.verdict_source;
        sel.className = 'inline-verdict pill ' + res.entry.verdict;
        updateSidebarStats(res.stats);
        toast(`Tagged ${h.slice(0, 10)} as ${verdict.toUpperCase()}.`, 'ok');
      } catch (err) { toast('Could not update verdict: ' + err.message, 'error'); }
    };
  });

  if (shown.length) renderResultInspector(shown[state.selectedResultIdx] || shown[0], step_trace);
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
        ${r.near_miss ? `<span class="pill near-miss">NEAR-MISS ioc=${r.near_miss_info?.ioc != null ? Number(r.near_miss_info.ioc).toFixed(3) : 'n/a'} · ${esc(r.near_miss_info?.hint_kind || 'hint')}</span>` : ''}
        <span class="pill">quad ${r.scores.quad != null ? r.scores.quad.toFixed(4) : 'n/a'}</span>
        <span class="pill">qstrict ${r.scores.qstrict != null ? r.scores.qstrict.toFixed(4) : 'n/a'}</span>
        <span class="pill">ioc ${r.scores.ioc != null ? r.scores.ioc.toFixed(3) : 'n/a'}</span>
        <span class="pill">entropy ${r.scores.entropy != null ? r.scores.entropy.toFixed(2) : 'n/a'}</span>
        <span class="pill">len ${r.scores.length}</span>
        ${r.gp_sum != null ? `<span class="pill ${gpPrime ? 'lead' : ''}">GP sum ${r.gp_sum}${gpPrime ? ' (PRIME)' : ''}</span>` : ''}
      </div>

      <label class="field-label">Full Plaintext (complete raw output, word &amp; line breaks preserved)</label>
      <pre class="raw-out" id="insp-raw-text">${esc(r.text)}</pre>

      ${r.near_miss ? `<p style="margin-top:10px;font-family:var(--mono);font-size:12px"><b class="pill near-miss">NEAR-MISS</b> ${esc(r.near_miss_info?.hint || '')} <span style="color:var(--muted)">(hint only; z_random=${r.near_miss_info?.z_random != null ? Number(r.near_miss_info.z_random).toFixed(2) : 'n/a'}, z_english=${r.near_miss_info?.z_english != null ? Number(r.near_miss_info.z_english).toFixed(2) : 'n/a'})</span></p>` : ''}
      ${r.word_list?.length ? `<p style="margin-top:10px;font-family:var(--mono);font-size:12px"><b style="color:var(--green-bright)">Dictionary words:</b> ${esc(r.word_list.join(' '))}</p>` : ''}
      ${r.crib_list?.length ? `<p style="font-family:var(--mono);font-size:12px"><b style="color:var(--green-bright)">Cicada cribs:</b> ${esc(r.crib_list.join(', '))}</p>` : ''}
      ${r.magic_list?.length ? `<p style="font-family:var(--mono);font-size:12px"><b style="color:var(--ink)">File signatures:</b> ${esc(JSON.stringify(r.magic_list))}</p>` : ''}

      ${r.tokens ? `
        <div style="margin-top:14px">
          <label class="field-label">Side-by-Side Rune · Latin · Gematria Prime Value</label>
          ${renderSideBySide(r.tokens)}
        </div>
      ` : ''}

      ${stepTrace && stepTrace.length ? `
        <details style="margin-top:14px" open>
          <summary style="cursor:pointer;font:600 12px var(--mono);color:var(--green-bright);text-transform:uppercase;letter-spacing:1px">Step-by-Step Chain Trace (${stepTrace.length} stages)</summary>
          <div style="margin-top:10px">
            ${stepTrace.map(st => `
              <div class="trace-item">
                <div style="font:600 12.5px var(--mono);color:var(--ink)">
                  ${st.index}. ${esc(st.step)}
                  ${st.params ? `<span style="color:var(--muted)">(${esc(Object.entries(st.params).map(([k, v]) => k + '=' + v).join(', '))})</span>` : ''}
                  <span class="pill">${esc(st.kind || '')} · ${st.length ?? ''}</span>
                </div>
                ${st.error ? `<pre style="color:var(--ink)">${esc(st.error)}</pre>` : `<pre>${esc(st.text || '')}</pre>`}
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
        <button class="sm accent-btn" id="insp-save-note">Save Note</button>
      </div>
    </div>
  `;

  $('#insp-copy-txt').onclick = () => copyText(r.text, 'Plaintext copied');
  $('#insp-copy-cli').onclick = () => copyText(r.cli_cmd, 'CLI command copied');
  $('#insp-save-note').onclick = async () => {
    try {
      const notes = $('#insp-notes').value;
      await api('/api/tried/' + encodeURIComponent(r.hash), { method: 'POST', body: JSON.stringify({ notes }) });
      r.notes = notes;
      toast('Saved note to tried_log.json.', 'ok');
    } catch (err) { toast('Note save failed: ' + err.message, 'error'); }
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
  if (t.near_miss) qs.set('near_miss', '1');
  const data = await api('/api/tried?' + qs.toString());
  t.entries = data.entries || [];
  t.path = data.path || '';
  updateSidebarStats(data.stats);
}

async function renderTriedTab() {
  $('#view').innerHTML = '<div class="panel"><p>Loading tried-methods log…</p></div>';
  try { await loadTriedEntries(); } catch (err) { toast('Failed to load tried log: ' + err.message, 'error'); return; }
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
          <button class="sm accent-btn" id="btn-tried-refresh">↻ Refresh</button>
        </div>
      </div>

      <div class="row" style="margin-bottom:14px">
        <div class="row" style="gap:5px">
          ${['all', 'lead', 'dead', 'untested'].map(v =>
            `<button class="sm ${t.verdict === v ? 'primary' : ''}" data-fv="${v}">${v.toUpperCase()}</button>`
          ).join('')}
          <button class="sm ${t.near_miss ? 'primary' : ''}" id="flt-tried-near-miss">NEAR-MISS</button>
        </div>
        <input id="tl-page" type="text" value="${esc(t.page)}" placeholder="Page #" style="width:90px">
        <input id="tl-q" type="text" value="${esc(t.q)}" placeholder="Search hash, CLI, plaintext, notes…" style="flex:1;min-width:200px">
        <select id="tl-sort">
          <option value="last_tried" ${t.sort === 'last_tried' ? 'selected' : ''}>Sort: Last tried</option>
          <option value="best_score" ${t.sort === 'best_score' ? 'selected' : ''}>Sort: Best score</option>
          <option value="runs" ${t.sort === 'runs' ? 'selected' : ''}>Sort: Most runs</option>
        </select>
      </div>

      ${!t.entries.length ? '<p>No logged recipes match this filter yet.</p>' : `
        <div class="table-wrap">
          <table>
            <thead>
              <tr><th>Hash</th><th>Verdict</th><th>Score</th><th>Pages</th><th>Runs</th><th>Last Tried</th><th>Recipe &amp; Full Raw Plaintext</th><th>Actions</th></tr>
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
                  <td style="font-family:var(--mono);font-weight:700;color:${(e.best_score ?? -99) >= -6.2 ? 'var(--green-bright)' : 'var(--ink)'}">
                    ${e.best_score != null ? Number(e.best_score).toFixed(4) : 'n/a'}
                  </td>
                  <td style="font-family:var(--mono)">p${esc((e.recipe?.pages || []).join('+'))}</td>
                  <td style="font-family:var(--mono)">${e.runs ?? 1}</td>
                  <td style="font-family:var(--mono);font-size:11.5px;white-space:nowrap">${esc((e.last_tried || '').replace('T', ' ').slice(0, 19))}</td>
                  <td style="min-width:280px;max-width:520px">
                    <div style="font-family:var(--mono);font-size:11.5px;color:var(--green-muted);margin-bottom:4px;word-break:break-all">${esc(e.recipe_cli)}</div>
                    ${e.near_miss ? `<div style="margin-bottom:4px"><span class="pill near-miss">NEAR-MISS${e.near_miss_info?.hint_kind ? ' · ' + esc(e.near_miss_info.hint_kind) : ''}</span></div>` : ''}
                    <pre class="raw-out" style="max-height:110px;padding:7px 9px;font-size:12px">${esc(e.top_plaintext || '')}</pre>
                    <div class="row" style="margin-top:6px">
                      <input class="tl-note" data-hash="${esc(e.hash)}" type="text" value="${esc(e.notes || '')}" placeholder="Notes…" style="flex:1;padding:4px 8px;font-size:12px">
                      <button class="sm tl-save-note" data-hash="${esc(e.hash)}">Save</button>
                    </div>
                  </td>
                  <td>
                    <div style="display:flex;flex-direction:column;gap:5px">
                      <button class="sm accent-btn tl-load" data-hash="${esc(e.hash)}">Load in Builder</button>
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
  const nmBtn = $('#flt-tried-near-miss');
  if (nmBtn) nmBtn.onclick = () => { t.near_miss = !t.near_miss; renderTriedTab(); };
  $('#btn-tried-refresh').onclick = () => renderTriedTab();
  $('#tl-sort').onchange = (e) => { t.sort = e.target.value; renderTriedTab(); };
  let timer;
  const triggerSearch = () => { clearTimeout(timer); timer = setTimeout(() => renderTriedTab(), 220); };
  $('#tl-page').oninput = (e) => { t.page = e.target.value.trim(); triggerSearch(); };
  $('#tl-q').oninput = (e) => { t.q = e.target.value; triggerSearch(); };

  $$('.tl-verdict').forEach(sel => {
    sel.onchange = async (e) => {
      try {
        const res = await api('/api/tried/' + encodeURIComponent(sel.dataset.hash), { method: 'POST', body: JSON.stringify({ verdict: e.target.value }) });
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
        await api('/api/tried/' + encodeURIComponent(h), { method: 'POST', body: JSON.stringify({ notes: inp.value }) });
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
      applyPresetObject({
        name: entry.hash.slice(0, 10),
        pages: (rec.pages || [65]).join(rec.concat ? '+' : ','),
        concat: Boolean(rec.concat),
        runes: rec.runes || '', lines: rec.lines || '', section: rec.section || '', letters: rec.letters || '',
        steps: (rec.steps || []).map(s => ({ step: s.step, params: s.params || {} })),
      }, false);
      go('workbench');
    };
  });
}

// =========================================================================
// 03 · PAGE EXPLORER
// =========================================================================
async function renderPagesTab() {
  $('#view').innerHTML = '<div class="panel"><p>Loading Liber Primus page…</p></div>';
  try { state.pageDetail = await api('/api/pages/' + state.currentPage); }
  catch (err) { toast('Failed to load page: ' + err.message, 'error'); return; }
  const d = state.pageDetail;
  const gpPrime = isPrime(d.gp_sum);

  $('#view').innerHTML = `
    <div class="panel">
      <div class="panel-head">
        <div class="row">
          <button class="sm" id="pg-prev">← Prev</button>
          <select id="pg-pick">
            ${state.pages.map(p => `<option value="${p.page}" ${p.page === d.page ? 'selected' : ''}>Page ${p.page} (${p.runes} runes · ${p.status})</option>`).join('')}
          </select>
          <button class="sm" id="pg-next">Next →</button>
          <span class="pill ${d.solved ? 'solved' : 'accent'}">${esc(d.status)}</span>
          ${d.lp2_image != null ? `<span class="pill">LP2 page ${d.lp2_image}</span>` : ''}
        </div>
        <div class="row">
          <button class="sm accent-btn" id="pg-send-wb">⚡ Open in Chain Builder</button>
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
    body.innerHTML = `<pre class="raw-out runic-pre">${esc(d.raw)}</pre>`;
  } else if (state.pageViewMode === 'latin') {
    const txt = d.tokens.map(t => t.l + (t.br || '')).join('');
    body.innerHTML = `<pre class="raw-out">${esc(txt)}</pre>`;
  } else if (state.pageViewMode === 'primes') {
    const txt = d.tokens.map(t => t.p + (t.br ? (t.br.includes('\n') ? '\n' : '  |  ') : ' ')).join('');
    body.innerHTML = `<pre class="raw-out">${esc(txt)}</pre>`;
  } else if (state.pageViewMode === 'freq') {
    body.innerHTML = '<canvas id="freq-canvas" width="1100" height="220"></canvas>';
    const drawFreq = () => {
      const canvas = $('#freq-canvas'); if (!canvas) return;
      const g = canvas.getContext('2d');
      g.clearRect(0, 0, 1100, 220);
      const mx = Math.max(1, ...d.freq.map(x => x.count));
      const bw = 1080 / 29;
      d.freq.forEach((f, i) => {
        const h = (f.count / mx) * 150;
        g.fillStyle = '#2ecc71';
        g.fillRect(10 + i * bw + 4, 175 - h, bw - 8, h);
        g.fillStyle = '#4ef095';
        g.font = '16px "Noto Sans Runic", monospace';
        g.textAlign = 'center';
        g.fillText(f.r, 10 + i * bw + bw / 2, 198);
        g.fillStyle = '#8b9991';
        g.font = '10px monospace';
        g.fillText(String(f.count), 10 + i * bw + bw / 2, 169 - h);
      });
    };
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(drawFreq); else drawFreq();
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
    const f = e.target.files[0]; if (!f) return;
    const img = new Image();
    img.src = URL.createObjectURL(f);
    img.style.maxHeight = '420px'; img.style.borderRadius = '8px';
    img.onload = () => URL.revokeObjectURL(img.src);
    $('#pg-scan-box').replaceChildren(img);
  };
}

// =========================================================================
// 04 · RESULTS & CLI RUNS
// =========================================================================
async function renderResultsTab() {
  try { const r = await api('/api/runs'); state.cliRuns = r.runs || []; } catch (_) {}

  $('#view').innerHTML = `
    <div class="panel">
      <div class="panel-head"><h2>Saved CLI Runs &amp; Imported Reports</h2></div>
      <div class="grid-2">
        <div>
          <label class="field-label">Load a CLI run from lpknife/lpk_runs/</label>
          <div class="row">
            <select id="cli-run-sel" style="flex:1">
              <option value="">Select a saved CLI run (${state.cliRuns.length} found)…</option>
              ${state.cliRuns.map(x => `<option value="${esc(x.name)}">${esc(x.name)} (pages=${esc(x.pages)})</option>`).join('')}
            </select>
            <button class="sm accent-btn" id="btn-load-cli-run">Load</button>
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
    const name = $('#cli-run-sel').value; if (!name) return;
    try {
      const data = await api('/api/runs/' + encodeURIComponent(name));
      if (!data.rows.length) return toast('No rows in that run.', 'error');
      await saveLocal({ ...state.local, reports: [{ name: 'CLI: ' + data.name, rows: data.rows }, ...state.local.reports] });
      state.activeReportIdx = 0; renderResultsTab();
    } catch (err) { toast(err.message, 'error'); }
  };

  $('#rep-file').onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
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
      if (!Array.isArray(rows) || !rows.length || typeof rows[0] !== 'object') return toast('Expected a non-empty list of row objects.', 'error');
      await saveLocal({ ...state.local, reports: [{ name: f.name, rows }, ...state.local.reports] });
      state.activeReportIdx = 0; renderResultsTab();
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
      g.fillStyle = '#2ecc71';
      vals.forEach((x, i) => g.fillRect(i * 1000 / Math.max(1, vals.length), 12 + hi * unit, 850 / Math.max(1, vals.length), -x * unit));
    }

    $('#rep-table').innerHTML =
      '<thead><tr>' + keys.map(h => `<th><button class="sm rep-sort" data-col="${esc(h)}">${esc(h)}${sortCol === h ? (dir === 1 ? ' ↑' : ' ↓') : ''}</button></th>`).join('') + '</tr></thead>' +
      '<tbody>' + slice.map(r => '<tr>' + keys.map(h => `<td style="font-family:var(--mono);font-size:12px">${esc(typeof r[h] === 'object' ? JSON.stringify(r[h]) : r[h])}</td>`).join('') + '</tr>').join('') + '</tbody>';

    $$('.rep-sort').forEach(b => b.onclick = () => {
      dir = sortCol === b.dataset.col ? -dir : 1; sortCol = b.dataset.col; draw();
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
          <div class="step-card" style="cursor:pointer;margin-bottom:8px" data-nidx="${i}">
            <div class="row-between"><strong>${esc(n.title)}</strong><small style="margin:0">${esc(n.date)}</small></div>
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
      toast('Notebook restored.', 'ok'); renderNotebookTab();
    } catch (err) { toast('Invalid backup JSON: ' + err.message, 'error'); }
  };
  $$('#nb-list .step-card').forEach(c => { c.onclick = () => openNoteEditor(state.local.notes[Number(c.dataset.nidx)]); });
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
  if ($('#nf-del')) $('#nf-del').onclick = async () => { await saveLocal({ ...state.local, notes: state.local.notes.filter(x => x !== note) }); renderNotebookTab(); };
  $('#note-form').onsubmit = async (e) => {
    e.preventDefault();
    const updated = { title: $('#nf-title').value, body: $('#nf-body').value, date: new Date().toLocaleString() };
    await saveLocal({ ...state.local, notes: [updated, ...state.local.notes.filter(x => x !== note)] });
    toast('Note saved.', 'ok'); renderNotebookTab();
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
        <span class="pill lead">29 Runes · Primes 2 → 109 · Noto Sans Runic</span>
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
                <td class="runic" style="font-size:21px;color:var(--green-bright)">${a ? a.r : ''}</td>
                <td style="font-family:var(--mono);font-weight:700">${a ? a.l : ''}</td>
                <td style="font-family:var(--mono)">${a ? a.p : ''}</td>
                <td style="font-family:var(--mono)">${b ? b.i : ''}</td>
                <td class="runic" style="font-size:21px;color:var(--green-bright)">${b ? b.r : ''}</td>
                <td style="font-family:var(--mono);font-weight:700">${b ? b.l : ''}</td>
                <td style="font-family:var(--mono)">${b ? b.p : ''}</td>
              </tr>`;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>

    <div class="panel">
      <div class="panel-head"><h2>Loaded Plugins (${plugins.length}) &amp; Registered Modules (${state.meta?.steps.length || 0})</h2></div>
      <div class="row" style="margin-bottom:12px">
        ${plugins.map(p => `<span class="pill lead">${esc(p.file)}</span>`).join('') || '<p>No plugin files.</p>'}
      </div>
      <details>
        <summary style="cursor:pointer;font:600 12px var(--mono);color:var(--green-bright)">View all registered modules</summary>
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
      <div class="runic" style="font-size:22px;color:var(--green-bright);letter-spacing:3px">${esc(matched.map(x => x.r).join(''))}</div>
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
    state.presets = meta.presets || state.presets;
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
