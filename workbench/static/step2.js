/* LPKnife Workbench — Step 2/3: Image Rune Selection, Fix Mode & Overlay Overlapping Runes.
   Loaded after app.js and step1.js. */

const S2 = {
  boxes: {},          // master -> /api/boxes/<master> payload
  viewMode: 'split',  // 'split' | 'image' | 'text'
  tool: 'box',        // 'box' | 'lasso' | 'fix'
  fixSub: 'assign',   // 'assign' | 'draw'
  showLabels: false,
  zoom: 1,            // 1 = fit width
  imgCache: {},       // imgNum -> HTMLImageElement
  hoverBox: null,     // { kind: 'matched'|'raw', box }
  drag: null,         // { type: 'rect'|'lasso'|'fixdraw', startX, startY, curX, curY, pts: [[x,y]...] }
  fixPending: null,   // { kind: 'matched'|'raw'|'new', n?, x, y, w, h }
  canvas: null,
  ovPairs: null,      // { layerA, layerB, masterA, masterB, mode, pairs: [{a,b,wx,wy}] }
  ovLayerA: 0,
  ovLayerB: 1,
  ovMode: 'center',   // 'center' | 'intersect'
};

async function s2GetBoxes(master, force = false) {
  if (!force && S2.boxes[master]) return S2.boxes[master];
  const d = await api('/api/boxes/' + master);
  S2.boxes[master] = d;
  return d;
}

function s2GetImage(imgNum, onLoad) {
  if (!S2.imgCache[imgNum]) {
    const img = new Image();
    img.onload = () => { if (onLoad) onLoad(); s2DrawImage(); };
    img.onerror = () => { img.failed = true; s2DrawImage(); };
    img.src = '/api/images/' + pad2(imgNum) + '.jpg?size=half';
    S2.imgCache[imgNum] = img;
  }
  return S2.imgCache[imgNum];
}

// =========================================================================
// HOOK INTO STEP 1: selChanged, renderSelectTab, renderOverlayTab, ovDraw
// =========================================================================
const _origSelChanged = selChanged;
selChanged = function () {
  _origSelChanged();
  s2DrawImage();
};

const _origRenderSelectTab = renderSelectTab;
renderSelectTab = async function () {
  await _origRenderSelectTab();
  await s2EnhanceSelectTab();
};

const _origRenderOverlayTab = renderOverlayTab;
renderOverlayTab = async function () {
  await _origRenderOverlayTab();
  s2EnhanceOverlayTab();
};

const _origOvDraw = ovDraw;
ovDraw = function () {
  _origOvDraw();
  s2DrawOverlayMatches();
};

// =========================================================================
// RUNE SELECT — IMAGE VIEW, BOX/LASSO SELECTION, FIX MODE
// =========================================================================
async function s2EnhanceSelectTab() {
  const linesHost = $('#sel-lines');
  if (!linesHost) return;
  const page = sel.page;
  let bdata = null;
  try {
    bdata = await s2GetBoxes(page);
  } catch (e) {
    // Page might not have boxes JSON
    return;
  }

  S2.fixPending = null;
  S2.hoverBox = null;
  S2.drag = null;

  const matchedPct = bdata.total_runes ? (100 * bdata.matched_runes / bdata.total_runes).toFixed(1) : '0.0';
  const unmLines = (bdata.lines || []).filter(l => l.status !== 'matched');
  const covClass = unmLines.length === 0 ? 'solved' : 'warn';

  // Insert toolbar right before #sel-lines
  const bar = document.createElement('div');
  bar.className = 's2-toolbar';
  bar.id = 's2-toolbar';
  bar.innerHTML = `
    <div class="row" style="gap:6px;flex-wrap:wrap">
      <span class="s2-lbl">View:</span>
      <button class="sm ${S2.viewMode === 'split' ? 'primary' : ''}" data-s2-view="split">Side-by-side</button>
      <button class="sm ${S2.viewMode === 'image' ? 'primary' : ''}" data-s2-view="image">Image</button>
      <button class="sm ${S2.viewMode === 'text' ? 'primary' : ''}" data-s2-view="text">Text</button>
      <span class="s2-sep"></span>
      <span class="s2-lbl">Image tool:</span>
      <button class="sm ${S2.tool === 'box' ? 'primary' : ''}" data-s2-tool="box" title="Click a rune box or drag a rectangle">Box / Click</button>
      <button class="sm ${S2.tool === 'lasso' ? 'primary' : ''}" data-s2-tool="lasso" title="Draw a freehand loop around rune centres">Lasso</button>
      <button class="sm ${S2.tool === 'fix' ? 'warn-btn' : ''}" data-s2-tool="fix" title="Correct or add rune boxes and save overrides">Fix mode</button>
      <span class="s2-sep"></span>
      <button class="sm" id="s2-zoom-fit">Fit</button>
      <button class="sm" id="s2-zoom-in">+</button>
      <button class="sm" id="s2-zoom-out">−</button>
      <label class="check-inline"><input type="checkbox" id="s2-labels" ${S2.showLabels ? 'checked' : ''}> Labels</label>
      <span class="pill ${covClass}" id="s2-cov-pill" title="Auto + manual rune box coverage on this page">Boxes: ${bdata.matched_runes}/${bdata.total_runes} (${matchedPct}%)${unmLines.length ? ' · ' + unmLines.length + ' unmatched line' + (unmLines.length > 1 ? 's' : '') : ''}${bdata.overrides_count ? ' · ' + bdata.overrides_count + ' fix' + (bdata.overrides_count > 1 ? 'es' : '') : ''}</span>
    </div>
    <div id="s2-fix-bar" class="s2-fix-bar" style="display:${S2.tool === 'fix' ? 'flex' : 'none'}">
      <button class="sm ${S2.fixSub === 'assign' ? 'primary' : ''}" id="s2-fix-assign">Click box → assign rune</button>
      <button class="sm ${S2.fixSub === 'draw' ? 'primary' : ''}" id="s2-fix-draw">Draw new box → assign rune</button>
      <button class="sm danger" id="s2-fix-notrune" disabled>Not a rune</button>
      <button class="sm" id="s2-fix-cancel" style="display:none">Cancel</button>
      <button class="sm danger" id="s2-fix-reset" title="Clear all manual overrides on this page">Reset page fixes</button>
      <span id="s2-fix-status" class="s2-fix-status">Click any green/amber box on the image, then click its rune in the text view (or “Not a rune”).</span>
    </div>
  `;

  // Create split wrapper around image pane + existing #sel-lines
  const split = document.createElement('div');
  split.className = 's2-split mode-' + S2.viewMode;
  split.id = 's2-split';

  const imgPane = document.createElement('div');
  imgPane.className = 's2-img-pane';
  imgPane.id = 's2-img-pane';
  imgPane.innerHTML = `
    <div class="s2-img-scroll" id="s2-img-scroll">
      <canvas id="s2-canvas"></canvas>
    </div>
    <div class="s2-hover-bar" id="s2-hover-bar">Hover a rune box to inspect · Drag to select</div>
  `;

  const parent = linesHost.parentNode;
  parent.insertBefore(bar, linesHost);
  parent.insertBefore(split, linesHost);
  split.appendChild(imgPane);
  split.appendChild(linesHost);

  S2.canvas = $('#s2-canvas');
  s2GetImage(bdata.image);
  s2BindToolbar();
  s2BindCanvas();
  s2BindFixTextClick();
  s2DrawImage();
}

function s2UpdateCovPill(bdata) {
  const pill = $('#s2-cov-pill');
  if (!pill || !bdata) return;
  const matchedPct = bdata.total_runes ? (100 * bdata.matched_runes / bdata.total_runes).toFixed(1) : '0.0';
  const unmLines = (bdata.lines || []).filter(l => l.status !== 'matched');
  pill.className = 'pill ' + (unmLines.length === 0 ? 'solved' : 'warn');
  pill.textContent = `Boxes: ${bdata.matched_runes}/${bdata.total_runes} (${matchedPct}%)${unmLines.length ? ' · ' + unmLines.length + ' unmatched line' + (unmLines.length > 1 ? 's' : '') : ''}${bdata.overrides_count ? ' · ' + bdata.overrides_count + ' fix' + (bdata.overrides_count > 1 ? 'es' : '') : ''}`;
}

function s2SetFixStatus(msg) {
  const el = $('#s2-fix-status');
  if (el) el.textContent = msg;
  const nr = $('#s2-fix-notrune');
  const cc = $('#s2-fix-cancel');
  if (nr) nr.disabled = !(S2.fixPending && (S2.fixPending.kind === 'matched' || S2.fixPending.kind === 'raw'));
  if (cc) cc.style.display = S2.fixPending ? '' : 'none';
}

function s2BindToolbar() {
  $$('#s2-toolbar [data-s2-view]').forEach(btn => {
    btn.onclick = () => {
      S2.viewMode = btn.dataset.s2View;
      $$('#s2-toolbar [data-s2-view]').forEach(b => b.classList.toggle('primary', b.dataset.s2View === S2.viewMode));
      const sp = $('#s2-split');
      if (sp) sp.className = 's2-split mode-' + S2.viewMode;
      s2DrawImage();
    };
  });
  $$('#s2-toolbar [data-s2-tool]').forEach(btn => {
    btn.onclick = () => {
      S2.tool = btn.dataset.s2Tool;
      S2.fixPending = null;
      $$('#s2-toolbar [data-s2-tool]').forEach(b => {
        b.classList.toggle('primary', b.dataset.s2Tool === S2.tool && S2.tool !== 'fix');
        b.classList.toggle('warn-btn', b.dataset.s2Tool === 'fix' && S2.tool === 'fix');
      });
      const fb = $('#s2-fix-bar');
      if (fb) fb.style.display = S2.tool === 'fix' ? 'flex' : 'none';
      if (S2.tool === 'fix' && S2.viewMode === 'image') {
        S2.viewMode = 'split';
        const sp = $('#s2-split');
        if (sp) sp.className = 's2-split mode-split';
      }
      s2SetFixStatus(S2.fixSub === 'draw' ? 'Drag a rectangle on the image for a missed rune, then click its rune in the text view.' : 'Click any box on the image, then click its rune in the text view (or “Not a rune”).');
      s2DrawImage();
    };
  });
  $('#s2-zoom-fit').onclick = () => { S2.zoom = 1; s2DrawImage(); };
  $('#s2-zoom-in').onclick = () => { S2.zoom = Math.min(4, +(S2.zoom * 1.3).toFixed(2)); s2DrawImage(); };
  $('#s2-zoom-out').onclick = () => { S2.zoom = Math.max(0.5, +(S2.zoom / 1.3).toFixed(2)); s2DrawImage(); };
  $('#s2-labels').onchange = (e) => { S2.showLabels = e.target.checked; s2DrawImage(); };

  $('#s2-fix-assign').onclick = () => {
    S2.fixSub = 'assign'; S2.fixPending = null;
    $('#s2-fix-assign').classList.add('primary'); $('#s2-fix-draw').classList.remove('primary');
    s2SetFixStatus('Click any box on the image, then click its rune in the text view (or “Not a rune”).');
    s2DrawImage();
  };
  $('#s2-fix-draw').onclick = () => {
    S2.fixSub = 'draw'; S2.fixPending = null;
    $('#s2-fix-draw').classList.add('primary'); $('#s2-fix-assign').classList.remove('primary');
    s2SetFixStatus('Drag a rectangle on the image for a missed rune, then click its rune in the text view.');
    s2DrawImage();
  };
  $('#s2-fix-cancel').onclick = () => {
    S2.fixPending = null;
    s2SetFixStatus('Cancelled. Pick another box or draw a new box.');
    s2DrawImage();
  };
  $('#s2-fix-notrune').onclick = async () => {
    if (!S2.fixPending) return;
    try {
      let body;
      if (S2.fixPending.kind === 'matched') {
        body = { action: 'remove_box', n: S2.fixPending.n };
      } else if (S2.fixPending.kind === 'raw') {
        body = { action: 'ignore_raw', x: S2.fixPending.x, y: S2.fixPending.y, w: S2.fixPending.w, h: S2.fixPending.h };
      } else return;
      const updated = await api('/api/boxes/' + sel.page + '/override', { method: 'POST', body: JSON.stringify(body) });
      S2.boxes[sel.page] = updated;
      S2.fixPending = null;
      s2UpdateCovPill(updated);
      s2SetFixStatus('Marked as not a rune and saved.');
      toast('Override saved');
      s2DrawImage();
    } catch (err) { toast('Save failed: ' + err.message, true); }
  };
  $('#s2-fix-reset').onclick = async () => {
    try {
      const updated = await api('/api/boxes/' + sel.page + '/override', { method: 'POST', body: JSON.stringify({ action: 'clear_page' }) });
      S2.boxes[sel.page] = updated;
      S2.fixPending = null;
      s2UpdateCovPill(updated);
      s2SetFixStatus('Cleared all manual overrides on this page.');
      toast('Page overrides cleared');
      s2DrawImage();
    } catch (err) { toast('Reset failed: ' + err.message, true); }
  };
}

function s2BindFixTextClick() {
  const host = $('#sel-lines');
  if (!host || host.dataset.s2FixBound) return;
  host.dataset.s2FixBound = '1';
  // Capture phase so Fix Mode intercepts rune clicks in the text pane before Step 1 selection
  host.addEventListener('click', async (e) => {
    if (S2.tool !== 'fix' || !S2.fixPending) return;
    const runeEl = e.target.closest('.sel-rune');
    if (!runeEl) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    const n = Number(runeEl.dataset.n);
    const p = S2.fixPending;
    try {
      const updated = await api('/api/boxes/' + sel.page + '/override', {
        method: 'POST',
        body: JSON.stringify({ action: 'set_box', n, x: p.x, y: p.y, w: p.w, h: p.h }),
      });
      S2.boxes[sel.page] = updated;
      S2.fixPending = null;
      s2UpdateCovPill(updated);
      s2SetFixStatus(`Assigned box to rune #${n} (L${runeEl.dataset.line}:${runeEl.dataset.k}) and saved.`);
      toast(`Assigned box → rune #${n}`);
      s2DrawImage();
    } catch (err) {
      toast('Save failed: ' + err.message, true);
    }
  }, true);
}

function s2CanvasScale() {
  const scroll = $('#s2-img-scroll');
  const baseW = scroll ? Math.max(320, scroll.clientWidth - 16) : 560;
  const dispW = Math.round(baseW * S2.zoom);
  const dispH = Math.round(dispW * (IMG_H / IMG_W));
  return { dispW, dispH, scale: dispW / IMG_W };
}

function s2EventToFull(e) {
  const c = S2.canvas;
  const r = c.getBoundingClientRect();
  const sx = e.clientX - r.left;
  const sy = e.clientY - r.top;
  const fx = Math.max(0, Math.min(IMG_W, sx * (IMG_W / r.width)));
  const fy = Math.max(0, Math.min(IMG_H, sy * (IMG_H / r.height)));
  return [fx, fy];
}

function s2HitTest(fx, fy, bdata) {
  if (!bdata) return null;
  for (const b of bdata.boxes) {
    if (fx >= b.x && fx <= b.x + b.w && fy >= b.y && fy <= b.y + b.h) {
      return { kind: 'matched', box: b };
    }
  }
  for (const ln of (bdata.lines || [])) {
    if (ln.status !== 'matched' && ln.raw_boxes) {
      for (const rb of ln.raw_boxes) {
        if (fx >= rb.x && fx <= rb.x + rb.w && fy >= rb.y && fy <= rb.y + rb.h) {
          return { kind: 'raw', box: rb, line: ln.line };
        }
      }
    }
  }
  return null;
}

function s2PointInPoly(x, y, poly) {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i][0], yi = poly[i][1];
    const xj = poly[j][0], yj = poly[j][1];
    const intersect = ((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / ((yj - yi) || 1e-9) + xi);
    if (intersect) inside = !inside;
  }
  return inside;
}

function s2ApplySelectionNs(ns, e) {
  const page = sel.page;
  const ctrl = e.ctrlKey || e.metaKey;
  const add = sel.addMode || e.shiftKey;
  if (!ns.length) {
    if (!add && !ctrl) { sel.items = sel.items.filter(x => x.page !== page); selChanged(); }
    return;
  }
  if (ctrl) {
    for (const n of ns) { if (selHas(page, n)) selRemove(page, n); else selAdd(page, n); }
  } else if (add) {
    for (const n of ns) selAdd(page, n);
  } else {
    sel.items = sel.items.filter(x => x.page !== page);
    for (const n of ns) selAdd(page, n);
  }
  sel.anchor = { page, n: ns[ns.length - 1] };
  selChanged();
}

function s2BindCanvas() {
  const c = S2.canvas;
  if (!c) return;

  c.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return;
    const bdata = S2.boxes[sel.page];
    if (!bdata) return;
    const [fx, fy] = s2EventToFull(e);

    if (S2.tool === 'fix') {
      if (S2.fixSub === 'draw') {
        S2.drag = { type: 'fixdraw', startX: fx, startY: fy, curX: fx, curY: fy };
      } else {
        const hit = s2HitTest(fx, fy, bdata);
        if (hit) {
          S2.fixPending = {
            kind: hit.kind,
            n: hit.kind === 'matched' ? hit.box.n : undefined,
            x: hit.box.x, y: hit.box.y, w: hit.box.w, h: hit.box.h,
          };
          const desc = hit.kind === 'matched'
            ? `Selected box currently assigned to #${hit.box.n} (${hit.box.l}). Click its true rune in the text view, or “Not a rune”.`
            : `Selected unmatched raw box on L${hit.line}. Click its rune in the text view to assign it, or “Not a rune”.`;
          s2SetFixStatus(desc);
          s2DrawImage();
        }
      }
      return;
    }

    if (S2.tool === 'lasso') {
      S2.drag = { type: 'lasso', pts: [[fx, fy]] };
    } else {
      S2.drag = { type: 'rect', startX: fx, startY: fy, curX: fx, curY: fy };
    }
    e.preventDefault();
  });

  c.addEventListener('mousemove', (e) => {
    const bdata = S2.boxes[sel.page];
    if (!bdata) return;
    const [fx, fy] = s2EventToFull(e);

    if (S2.drag) {
      if (S2.drag.type === 'lasso') {
        const last = S2.drag.pts[S2.drag.pts.length - 1];
        if (Math.hypot(fx - last[0], fy - last[1]) > 8) S2.drag.pts.push([fx, fy]);
      } else {
        S2.drag.curX = fx;
        S2.drag.curY = fy;
      }
      s2DrawImage();
      return;
    }

    const hit = s2HitTest(fx, fy, bdata);
    S2.hoverBox = hit;
    const hb = $('#s2-hover-bar');
    if (hb) {
      if (hit && hit.kind === 'matched') {
        const b = hit.box;
        hb.textContent = `L${b.line}:${b.k} · #${b.n} · ${b.r} (${b.l})${b.red ? ' · RED' : ''}${b.manual ? ' · MANUAL' : ''} · [${b.x}, ${b.y}, ${b.w}×${b.h}]`;
      } else if (hit && hit.kind === 'raw') {
        const b = hit.box;
        hb.textContent = `Unmatched raw box on L${hit.line} · [${b.x}, ${b.y}, ${b.w}×${b.h}] — use Fix mode to assign`;
      } else {
        hb.textContent = `px (${Math.round(fx)}, ${Math.round(fy)}) · ${S2.tool === 'lasso' ? 'Draw a loop to select' : (S2.tool === 'fix' ? 'Fix mode active' : 'Click or drag rectangle to select')}`;
      }
    }
    s2DrawImage();
  });

  window.addEventListener('mouseup', (e) => {
    if (!S2.drag) return;
    const d = S2.drag;
    S2.drag = null;
    const bdata = S2.boxes[sel.page];
    if (!bdata) { s2DrawImage(); return; }

    if (d.type === 'fixdraw') {
      const x = Math.round(Math.min(d.startX, d.curX));
      const y = Math.round(Math.min(d.startY, d.curY));
      const w = Math.round(Math.abs(d.curX - d.startX));
      const h = Math.round(Math.abs(d.curY - d.startY));
      if (w >= 6 && h >= 6) {
        S2.fixPending = { kind: 'new', x, y, w, h };
        s2SetFixStatus(`New box [${x}, ${y}, ${w}×${h}] ready. Now click the rune in the text view it belongs to.`);
      }
      s2DrawImage();
      return;
    }

    if (d.type === 'lasso') {
      if (d.pts.length >= 3) {
        const ns = [];
        for (const b of bdata.boxes) {
          const cx = b.x + b.w / 2, cy = b.y + b.h / 2;
          if (s2PointInPoly(cx, cy, d.pts)) ns.push(b.n);
        }
        s2ApplySelectionNs(ns, e);
      }
      s2DrawImage();
      return;
    }

    if (d.type === 'rect') {
      const dist = Math.hypot(d.curX - d.startX, d.curY - d.startY);
      if (dist < 10) {
        // Click on single box
        const hit = s2HitTest(d.startX, d.startY, bdata);
        if (hit && hit.kind === 'matched') {
          const n = hit.box.n;
          const page = sel.page;
          if (e.shiftKey && sel.anchor && sel.anchor.page === page) {
            for (const k of selRangeNs(sel.anchor.n, n)) selAdd(page, k);
            sel.anchor = { page, n };
            selChanged();
          } else if (e.ctrlKey || e.metaKey) {
            if (selHas(page, n)) selRemove(page, n); else selAdd(page, n);
            sel.anchor = { page, n };
            selChanged();
          } else if (sel.addMode) {
            selAdd(page, n);
            sel.anchor = { page, n };
            selChanged();
          } else {
            sel.items = sel.items.filter(x => x.page !== page);
            selAdd(page, n);
            sel.anchor = { page, n };
            selChanged();
          }
        }
      } else {
        const rx0 = Math.min(d.startX, d.curX), rx1 = Math.max(d.startX, d.curX);
        const ry0 = Math.min(d.startY, d.curY), ry1 = Math.max(d.startY, d.curY);
        const ns = [];
        for (const b of bdata.boxes) {
          if (b.x + b.w >= rx0 && b.x <= rx1 && b.y + b.h >= ry0 && b.y <= ry1) ns.push(b.n);
        }
        s2ApplySelectionNs(ns, e);
      }
      s2DrawImage();
    }
  });
}

function s2DrawHatch(ctx, x, y, w, h) {
  ctx.save();
  ctx.beginPath();
  ctx.rect(x, y, w, h);
  ctx.clip();
  ctx.fillStyle = 'rgba(255, 110, 30, 0.14)';
  ctx.fillRect(x, y, w, h);
  ctx.strokeStyle = 'rgba(255, 110, 30, 0.45)';
  ctx.lineWidth = 1;
  const step = 10;
  for (let d = -h; d < w + h; d += step) {
    ctx.beginPath();
    ctx.moveTo(x + d, y);
    ctx.lineTo(x + d - h, y + h);
    ctx.stroke();
  }
  ctx.restore();
  ctx.strokeStyle = 'rgba(255, 90, 20, 0.85)';
  ctx.lineWidth = 1.5;
  ctx.strokeRect(x, y, w, h);
}

function s2DrawImage() {
  const c = S2.canvas;
  if (!c || !c.isConnected || S2.viewMode === 'text') return;
  const bdata = S2.boxes[sel.page];
  if (!bdata) return;

  const { dispW, dispH, scale } = s2CanvasScale();
  const dpr = window.devicePixelRatio || 1;
  if (c.width !== Math.round(dispW * dpr) || c.height !== Math.round(dispH * dpr)) {
    c.width = Math.round(dispW * dpr);
    c.height = Math.round(dispH * dpr);
    c.style.width = dispW + 'px';
    c.style.height = dispH + 'px';
  }
  const ctx = c.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, dispW, dispH);

  const img = S2.imgCache[bdata.image];
  if (img && img.complete && img.naturalWidth) {
    ctx.drawImage(img, 0, 0, dispW, dispH);
  } else {
    ctx.fillStyle = '#222';
    ctx.fillRect(0, 0, dispW, dispH);
    ctx.fillStyle = '#aaa';
    ctx.font = '14px monospace';
    ctx.fillText('Loading page image…', 20, 36);
  }

  // 1. Unmatched line hatched regions + raw boxes
  for (const ln of (bdata.lines || [])) {
    if (ln.status !== 'matched' && ln.bbox) {
      const [bx, by, bw, bh] = ln.bbox;
      s2DrawHatch(ctx, bx * scale, by * scale, bw * scale, bh * scale);
      ctx.fillStyle = 'rgba(210, 50, 0, 0.92)';
      ctx.font = 'bold 11px monospace';
      ctx.fillText(`UNMATCHED L${ln.line} (${ln.detected}/${ln.expected})`, bx * scale + 2, Math.max(12, by * scale - 3));
      if (ln.raw_boxes) {
        ctx.save();
        ctx.setLineDash([3, 2]);
        ctx.strokeStyle = 'rgba(255, 150, 0, 0.85)';
        ctx.lineWidth = 1;
        for (const rb of ln.raw_boxes) {
          ctx.strokeRect(rb.x * scale, rb.y * scale, rb.w * scale, rb.h * scale);
        }
        ctx.restore();
      }
    }
  }

  // 2. Matched rune boxes
  const selSet = new Set(sel.items.filter(x => x.page === sel.page).map(x => x.n));
  ctx.font = 'bold 10px monospace';
  for (const b of bdata.boxes) {
    const x = b.x * scale, y = b.y * scale, w = b.w * scale, h = b.h * scale;
    const isSel = selSet.has(b.n);
    const isHover = S2.hoverBox && S2.hoverBox.kind === 'matched' && S2.hoverBox.box.n === b.n;
    if (isSel) {
      ctx.fillStyle = 'rgba(255, 200, 30, 0.35)';
      ctx.fillRect(x, y, w, h);
      ctx.strokeStyle = '#d98200';
      ctx.lineWidth = 2;
    } else if (isHover) {
      ctx.fillStyle = 'rgba(0, 180, 255, 0.22)';
      ctx.fillRect(x, y, w, h);
      ctx.strokeStyle = '#0090cc';
      ctx.lineWidth = 1.8;
    } else {
      ctx.strokeStyle = b.manual ? '#00a896' : (b.drop_cap ? 'rgba(0, 100, 255, 0.7)' : (b.red ? 'rgba(190, 0, 170, 0.65)' : 'rgba(0, 155, 70, 0.55)'));
      ctx.lineWidth = b.manual ? 1.6 : 1;
    }
    ctx.strokeRect(x, y, w, h);
    if (S2.showLabels || isSel || isHover) {
      ctx.fillStyle = isSel ? '#8a4b00' : '#0b5';
      ctx.fillText(b.l, x, Math.max(10, y - 2));
    }
  }

  // 3. Pending Fix Mode box highlight
  if (S2.fixPending) {
    const p = S2.fixPending;
    ctx.save();
    ctx.fillStyle = 'rgba(255, 0, 130, 0.24)';
    ctx.fillRect(p.x * scale, p.y * scale, p.w * scale, p.h * scale);
    ctx.strokeStyle = '#e00070';
    ctx.lineWidth = 2.5;
    ctx.strokeRect(p.x * scale, p.y * scale, p.w * scale, p.h * scale);
    ctx.restore();
  }

  // 4. Active drag shape (rectangle or lasso)
  if (S2.drag) {
    ctx.save();
    if (S2.drag.type === 'lasso' && S2.drag.pts.length > 1) {
      ctx.beginPath();
      ctx.moveTo(S2.drag.pts[0][0] * scale, S2.drag.pts[0][1] * scale);
      for (let i = 1; i < S2.drag.pts.length; i++) {
        ctx.lineTo(S2.drag.pts[i][0] * scale, S2.drag.pts[i][1] * scale);
      }
      ctx.closePath();
      ctx.fillStyle = 'rgba(0, 180, 255, 0.16)';
      ctx.fill();
      ctx.setLineDash([5, 3]);
      ctx.strokeStyle = '#00a0e0';
      ctx.lineWidth = 2;
      ctx.stroke();
    } else if (S2.drag.type === 'rect' || S2.drag.type === 'fixdraw') {
      const rx = Math.min(S2.drag.startX, S2.drag.curX) * scale;
      const ry = Math.min(S2.drag.startY, S2.drag.curY) * scale;
      const rw = Math.abs(S2.drag.curX - S2.drag.startX) * scale;
      const rh = Math.abs(S2.drag.curY - S2.drag.startY) * scale;
      ctx.fillStyle = S2.drag.type === 'fixdraw' ? 'rgba(230, 0, 110, 0.18)' : 'rgba(0, 180, 255, 0.16)';
      ctx.fillRect(rx, ry, rw, rh);
      ctx.setLineDash([5, 3]);
      ctx.strokeStyle = S2.drag.type === 'fixdraw' ? '#e00070' : '#00a0e0';
      ctx.lineWidth = 2;
      ctx.strokeRect(rx, ry, rw, rh);
    }
    ctx.restore();
  }
}

// =========================================================================
// PAGE OVERLAY — LIST OVERLAPPING RUNES
// =========================================================================
function s2EnhanceOverlayTab() {
  const layersHost = $('#ov-layers');
  if (!layersHost || $('#s2-ov-overlap')) return;

  const box = document.createElement('div');
  box.id = 's2-ov-overlap';
  box.className = 's2-ov-overlap';
  box.innerHTML = `
    <div class="row-between" style="margin-top:10px">
      <b>Overlapping Runes</b>
      <button class="sm primary" id="s2-ov-find">Find overlaps</button>
    </div>
    <div class="row" style="gap:6px;margin-top:6px;flex-wrap:wrap">
      <select id="s2-ov-la" style="flex:1;min-width:90px"></select>
      <span>↔</span>
      <select id="s2-ov-lb" style="flex:1;min-width:90px"></select>
      <select id="s2-ov-mode" title="Overlap rule">
        <option value="center" ${S2.ovMode === 'center' ? 'selected' : ''}>Centre inside box</option>
        <option value="intersect" ${S2.ovMode === 'intersect' ? 'selected' : ''}>Any box intersect</option>
      </select>
    </div>
    <div id="s2-ov-results" class="s2-ov-results"></div>
  `;
  layersHost.parentNode.insertBefore(box, layersHost.nextSibling);

  s2RefreshOvLayerSelects();
  $('#s2-ov-mode').onchange = (e) => { S2.ovMode = e.target.value; };
  $('#s2-ov-find').onclick = () => s2FindOverlaps();

  // Keep layer dropdowns in sync when layers are added/removed
  const origRenderOvLayers = renderOvLayers;
  if (!renderOvLayers._s2Wrapped) {
    renderOvLayers = function () {
      origRenderOvLayers();
      s2RefreshOvLayerSelects();
    };
    renderOvLayers._s2Wrapped = true;
  }
}

function s2RefreshOvLayerSelects() {
  const selA = $('#s2-ov-la'), selB = $('#s2-ov-lb');
  if (!selA || !selB) return;
  const opts = ov.layers.map((l, idx) => {
    const m = masterForImage(l.image);
    return `<option value="${idx}">L${idx + 1}: img ${pad2(l.image)}${m != null ? ' (m' + m + ')' : ''}</option>`;
  }).join('');
  selA.innerHTML = opts;
  selB.innerHTML = opts;
  if (S2.ovLayerA >= ov.layers.length) S2.ovLayerA = 0;
  if (S2.ovLayerB >= ov.layers.length) S2.ovLayerB = Math.min(1, Math.max(0, ov.layers.length - 1));
  selA.value = String(S2.ovLayerA);
  selB.value = String(S2.ovLayerB);
  selA.onchange = () => { S2.ovLayerA = Number(selA.value); };
  selB.onchange = () => { S2.ovLayerB = Number(selB.value); };
}

function s2WorldPoly(layer, b) {
  return [
    ovToWorld(layer, b.x, b.y),
    ovToWorld(layer, b.x + b.w, b.y),
    ovToWorld(layer, b.x + b.w, b.y + b.h),
    ovToWorld(layer, b.x, b.y + b.h),
  ];
}

function s2PolysIntersect(pa, pb) {
  // Separating-axis test on two convex quads (rotated/flipped rune boxes).
  const polys = [pa, pb];
  for (const poly of polys) {
    for (let i = 0; i < poly.length; i++) {
      const [x1, y1] = poly[i];
      const [x2, y2] = poly[(i + 1) % poly.length];
      const ax = -(y2 - y1), ay = x2 - x1;
      let minA = Infinity, maxA = -Infinity, minB = Infinity, maxB = -Infinity;
      for (const [x, y] of pa) {
        const p = x * ax + y * ay;
        if (p < minA) minA = p; if (p > maxA) maxA = p;
      }
      for (const [x, y] of pb) {
        const p = x * ax + y * ay;
        if (p < minB) minB = p; if (p > maxB) maxB = p;
      }
      if (maxA < minB || maxB < minA) return false;
    }
  }
  return true;
}

function s2OverlapBoxes(d) {
  const out = d.boxes.map(b => ({ b, raw: false }));
  for (const ln of (d.lines || [])) {
    if (ln.status === 'matched' || !ln.raw_boxes) continue;
    ln.raw_boxes.forEach((rb, i) => {
      out.push({ b: { ...rb, line: ln.line, k: i + 1, n: null, r: '?', l: 'raw', raw: true }, raw: true });
    });
  }
  return out;
}

function s2WorldAABB(layer, b) {
  const corners = [
    ovToWorld(layer, b.x, b.y),
    ovToWorld(layer, b.x + b.w, b.y),
    ovToWorld(layer, b.x, b.y + b.h),
    ovToWorld(layer, b.x + b.w, b.y + b.h),
  ];
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const [wx, wy] of corners) {
    if (wx < minX) minX = wx; if (wx > maxX) maxX = wx;
    if (wy < minY) minY = wy; if (wy > maxY) maxY = wy;
  }
  return [minX, minY, maxX, maxY];
}

async function s2FindOverlaps() {
  const resEl = $('#s2-ov-results');
  if (!resEl) return;
  const la = ov.layers[S2.ovLayerA];
  const lb = ov.layers[S2.ovLayerB];
  if (!la || !lb || S2.ovLayerA === S2.ovLayerB) {
    resEl.innerHTML = '<p class="muted">Pick two different rune-bearing layers.</p>';
    return;
  }
  const mA = masterForImage(la.image);
  const mB = masterForImage(lb.image);
  if (mA == null || mB == null) {
    resEl.innerHTML = '<p class="muted">Both layers must be rune-bearing pages.</p>';
    return;
  }
  resEl.innerHTML = '<p class="muted">Computing overlaps…</p>';
  let dA, dB;
  try {
    [dA, dB] = await Promise.all([s2GetBoxes(mA), s2GetBoxes(mB)]);
  } catch (err) {
    resEl.innerHTML = `<p class="muted">Boxes unavailable: ${esc(err.message)}</p>`;
    return;
  }

  const aList = s2OverlapBoxes(dA).map(({ b }) => ({ b, aabb: s2WorldAABB(la, b), poly: s2WorldPoly(la, b), wc: ovToWorld(la, b.x + b.w / 2, b.y + b.h / 2) }));
  const bList = s2OverlapBoxes(dB).map(({ b }) => ({ b, aabb: s2WorldAABB(lb, b), poly: s2WorldPoly(lb, b), wc: ovToWorld(lb, b.x + b.w / 2, b.y + b.h / 2) }));
  const mode = S2.ovMode;
  const pairs = [];

  for (const A of aList) {
    for (const B of bList) {
      // quick AABB reject
      if (A.aabb[2] < B.aabb[0] || A.aabb[0] > B.aabb[2] || A.aabb[3] < B.aabb[1] || A.aabb[1] > B.aabb[3]) continue;
      let hit = false;
      if (mode === 'center') {
        // B's centre inside A's source box OR A's centre inside B's source box (exact under rotation/flip/scale)
        const [bsx, bsy] = ovToSource(la, B.wc[0], B.wc[1]);
        const [asx, asy] = ovToSource(lb, A.wc[0], A.wc[1]);
        hit = (bsx >= A.b.x && bsx <= A.b.x + A.b.w && bsy >= A.b.y && bsy <= A.b.y + A.b.h) ||
              (asx >= B.b.x && asx <= B.b.x + B.b.w && asy >= B.b.y && asy <= B.b.y + B.b.h);
      } else {
        hit = s2PolysIntersect(A.poly, B.poly);
      }
      if (hit) {
        pairs.push({ a: A.b, b: B.b, wx: (A.wc[0] + B.wc[0]) / 2, wy: (A.wc[1] + B.wc[1]) / 2, aabbA: A.aabb, aabbB: B.aabb, polyA: A.poly, polyB: B.poly });
      }
    }
  }

  pairs.sort((p, q) => (Math.round(p.wy / 120) - Math.round(q.wy / 120)) || (p.wx - q.wx));
  S2.ovPairs = { layerA: S2.ovLayerA, layerB: S2.ovLayerB, masterA: mA, masterB: mB, mode, pairs };

  if (!pairs.length) {
    resEl.innerHTML = '<p class="muted">No overlapping rune boxes found at current alignment.</p>';
    ovDraw();
    return;
  }

  // Unique runes in reading order for each set
  const uniqA = [], seenA = new Set();
  const uniqB = [], seenB = new Set();
  for (const p of pairs) {
    if (p.a.n != null && !seenA.has(p.a.n)) { seenA.add(p.a.n); uniqA.push(p.a); }
    if (p.b.n != null && !seenB.has(p.b.n)) { seenB.add(p.b.n); uniqB.push(p.b); }
  }
  const rawPairs = pairs.filter(p => p.a.n == null || p.b.n == null).length;
  const latA = uniqA.map(x => x.l).join('');
  const latB = uniqB.map(x => x.l).join('');

  resEl.innerHTML = `
    <div class="s2-ov-summary">
      <b>${pairs.length} overlap pairs</b> (${uniqA.length} runes on m${mA}, ${uniqB.length} on m${mB})${rawPairs ? ` · ${rawPairs} involve an unmatched raw box` : ''}
      <div class="s2-ov-str"><span>m${mA}:</span> <code>${esc(latA)}</code></div>
      <div class="s2-ov-str"><span>m${mB}:</span> <code>${esc(latB)}</code></div>
      <div class="row" style="gap:5px;margin-top:6px;flex-wrap:wrap">
        <button class="sm" id="s2-ov-sel-a">Select m${mA} (${uniqA.length})</button>
        <button class="sm" id="s2-ov-sel-b">Select m${mB} (${uniqB.length})</button>
        <button class="sm" id="s2-ov-sel-both">Select both</button>
        <button class="sm" id="s2-ov-clear-hl">Clear highlight</button>
      </div>
    </div>
    <div class="s2-ov-list">
      ${pairs.map((p, i) => `<div class="s2-ov-row"><span>${i + 1}.</span> <span>m${mA} L${p.a.line}:${p.a.k} <b>${esc(p.a.r)}</b>(${esc(p.a.n == null ? 'unmatched raw' : p.a.l)})</span> <span>↔</span> <span>m${mB} L${p.b.line}:${p.b.k} <b>${esc(p.b.r)}</b>(${esc(p.b.n == null ? 'unmatched raw' : p.b.l)})</span></div>`).join('')}
    </div>
  `;

  $('#s2-ov-sel-a').onclick = () => {
    sel.items = uniqA.map(x => ({ page: mA, n: x.n }));
    sel.page = mA; selSave(); toast(`Selected ${uniqA.length} runes from master ${mA}`); go('select');
  };
  $('#s2-ov-sel-b').onclick = () => {
    sel.items = uniqB.map(x => ({ page: mB, n: x.n }));
    sel.page = mB; selSave(); toast(`Selected ${uniqB.length} runes from master ${mB}`); go('select');
  };
  $('#s2-ov-sel-both').onclick = () => {
    sel.items = [
      ...uniqA.map(x => ({ page: mA, n: x.n })),
      ...uniqB.map(x => ({ page: mB, n: x.n })),
    ];
    sel.page = mA; selSave(); toast(`Selected ${sel.items.length} runes from masters ${mA} & ${mB}`); go('select');
  };
  $('#s2-ov-clear-hl').onclick = () => { S2.ovPairs = null; resEl.innerHTML = ''; ovDraw(); };

  ovDraw();
}

function s2DrawOverlayMatches() {
  if (!S2.ovPairs || !S2.ovPairs.pairs.length || !ov.canvas) return;
  const ctx = ov.canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  ctx.save();
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.translate(ov.panX, ov.panY);
  ctx.scale(ov.zoom, ov.zoom);
  ctx.lineWidth = 3 / ov.zoom;
  const strokePoly = (poly, color) => {
    if (!poly || !poly.length) return;
    ctx.strokeStyle = color;
    ctx.beginPath();
    ctx.moveTo(poly[0][0], poly[0][1]);
    for (let i = 1; i < poly.length; i++) ctx.lineTo(poly[i][0], poly[i][1]);
    ctx.closePath();
    ctx.stroke();
  };
  for (const p of S2.ovPairs.pairs) {
    strokePoly(p.polyA, 'rgba(0, 210, 120, 0.9)');
    strokePoly(p.polyB, 'rgba(255, 170, 0, 0.9)');
  }
  ctx.restore();
}
