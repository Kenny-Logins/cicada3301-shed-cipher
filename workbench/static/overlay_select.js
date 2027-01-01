/* LPKnife Workbench — Page Overlay rune selection.
   Loaded after step2.js. World coordinates and layer transforms are the shared overlay ones. */

const OVS_COLORS = ['#0057ff', '#d900aa', '#7b2cbf', '#008b9a', '#e32600', '#5a4a00', '#a00050', '#003f88'];
const OVS_STORE = 'lpknife_overlay_rune_selection_v1';
const ovsLayerData = new WeakMap();
let ovsId = 0;

const OVS = {
  mode: 'move',            // 'move' (original layer dragging) | 'pan' | 'select'
  tool: 'box',             // 'box' | 'lasso'
  lassoRule: 'center',     // 'center' | 'intersect'
  active: null,            // layer object, null = all, and ovsActiveAll
  activeAll: false,
  addMode: false,
  showBoxes: true,
  drag: null,
  pointers: new Map(),
  pinch: false,
  pending: new Map(),
  failed: new Map(),
  space: false,
  ignoreLegacy: false,
  hover: '',
  structure: '',
  transform: '',
  finder: new WeakMap(),
  mapCache: new WeakMap(),
  scheduled: false,
};

function ovsLetter(i) {
  let s = '';
  for (let n = i + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + (n - 1) % 26) + s;
  return s;
}
function ovsColor(i) { return OVS_COLORS[i % OVS_COLORS.length]; }
function ovsName(l) {
  const i = ov.layers.indexOf(l);
  return 'Layer ' + ovsLetter(i) + ' (' + ovImageLabel(l.image) + ')';
}
function ovsState(l) {
  let s = ovsLayerData.get(l);
  if (!s) {
    s = { id: ++ovsId, image: l.image, ns: new Set(), range: '', textOpen: false };
    ovsLayerData.set(l, s);
  }
  if (s.image !== l.image) {
    s.image = l.image;
    s.ns.clear();
    s.range = '';
  }
  return s;
}
function ovsMaster(l) {
  if (!l) return null;
  const m = masterForImage(l.image);
  if (m == null) return null;
  if (Array.isArray(state.pages) && state.pages.length) {
    const p = state.pages.find(p => p.page === m);
    if (!p || !p.runes) return null;
  }
  return m;
}
function ovsMap(m) {
  const lay = m == null ? null : sel.layouts[m];
  if (!lay) return {};
  if (!OVS.mapCache.has(lay)) OVS.mapCache.set(lay, selRuneMap(m));
  return OVS.mapCache.get(lay);
}
function ovsItems(l) {
  const m = ovsMaster(l);
  if (m == null) return [];
  const s = ovsState(l), map = ovsMap(m);
  return [...s.ns].sort((a, b) => a - b).map(n => {
    const r = map[n];
    return r ? { ...r, layer: l } : { page: m, n, r: '?', l: '?', i: 0, p: 0, line: '?', k: '?', layer: l };
  });
}
function ovsBoxes(l) {
  const m = ovsMaster(l);
  return m != null && S2.boxes[m] ? (S2.boxes[m].boxes || []) : [];
}
function ovsTargets() {
  if (OVS.activeAll) return ov.layers.filter(l => l.visible);
  const l = OVS.active;
  return l && ov.layers.includes(l) && l.visible ? [l] : [];
}
function ovsSave() {
  try {
    localStorage.setItem(OVS_STORE, JSON.stringify({
      layers: ov.layers.map(l => ({ image: l.image, ns: [...ovsState(l).ns].sort((a, b) => a - b) })),
    }));
  } catch (e) { /* ignore */ }
}

// ---- loading ----
function ovsLoad(m, force = false) {
  if (m == null) return Promise.resolve();
  if (OVS.pending.has(m)) return OVS.pending.get(m);
  if (!force && sel.layouts[m] && S2.boxes[m]) return Promise.resolve();
  if (!force && OVS.failed.has(m)) return Promise.resolve();
  const p = Promise.all([selLayout(m), s2GetBoxes(m, force)])
    .then(() => { OVS.failed.delete(m); })
    .catch(err => { OVS.failed.set(m, err.message); })
    .finally(() => {
      OVS.pending.delete(m);
      if ($('#ovs-toolbar')) { ovsRefresh(true); ovDraw(); }
    });
  OVS.pending.set(m, p);
  return p;
}
function ovsEnsure() {
  if (!OVS.activeAll && (!OVS.active || !ov.layers.includes(OVS.active))) OVS.active = ov.layers[0] || null;
  for (const l of ov.layers) {
    ovsState(l);
    const m = ovsMaster(l);
    if (m != null && !OVS.pending.has(m) && !OVS.failed.has(m) && (!sel.layouts[m] || !S2.boxes[m])) ovsLoad(m);
  }
}

// ---- geometry in world coordinates ----
function ovsPointInPoly(p, poly) {
  if (!poly || poly.length < 3) return false;
  const [x, y] = p;
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i], [xj, yj] = poly[j];
    const dx = xj - xi, dy = yj - yi;
    const len2 = dx * dx + dy * dy;
    if (len2) {
      const t = ((x - xi) * dx + (y - yi) * dy) / len2;
      if (t >= 0 && t <= 1 && Math.hypot(x - (xi + t * dx), y - (yi + t * dy)) < 1e-7) return true;
    }
    if (((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi)) inside = !inside;
  }
  return inside;
}
function ovsSegmentsIntersect(a, b, c, d) {
  const cross = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  const on = (p, q, r) => Math.min(p[0], q[0]) - 1e-7 <= r[0] && r[0] <= Math.max(p[0], q[0]) + 1e-7 &&
    Math.min(p[1], q[1]) - 1e-7 <= r[1] && r[1] <= Math.max(p[1], q[1]) + 1e-7;
  const c1 = cross(a, b, c), c2 = cross(a, b, d), c3 = cross(c, d, a), c4 = cross(c, d, b);
  if (((c1 > 0 && c2 < 0) || (c1 < 0 && c2 > 0)) && ((c3 > 0 && c4 < 0) || (c3 < 0 && c4 > 0))) return true;
  return (Math.abs(c1) < 1e-9 && on(a, b, c)) || (Math.abs(c2) < 1e-9 && on(a, b, d)) ||
    (Math.abs(c3) < 1e-9 && on(c, d, a)) || (Math.abs(c4) < 1e-9 && on(c, d, b));
}
function ovsLassoIntersects(rune, lasso) {
  if (rune.some(p => ovsPointInPoly(p, lasso)) || lasso.some(p => ovsPointInPoly(p, rune))) return true;
  for (let i = 0; i < rune.length; i++) {
    for (let j = 0; j < lasso.length; j++) {
      if (ovsSegmentsIntersect(rune[i], rune[(i + 1) % rune.length], lasso[j], lasso[(j + 1) % lasso.length])) return true;
    }
  }
  return false;
}
function ovsRect(a, b) {
  const x0 = Math.min(a[0], b[0]), x1 = Math.max(a[0], b[0]);
  const y0 = Math.min(a[1], b[1]), y1 = Math.max(a[1], b[1]);
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
}
function ovsHits(d, l) {
  const boxes = ovsBoxes(l);
  if (d.type === 'click') {
    // A click takes the first transformed rune polygon containing the point on this layer.
    for (const b of boxes) if (ovsPointInPoly(d.start, s2WorldPoly(l, b))) return [b.n];
    return [];
  }
  const out = [];
  if (d.type === 'rect') {
    const rect = ovsRect(d.start, d.cur);
    const x0 = rect[0][0], y0 = rect[0][1], x1 = rect[2][0], y1 = rect[2][1];
    for (const b of boxes) {
      const poly = s2WorldPoly(l, b);
      const xs = poly.map(p => p[0]), ys = poly.map(p => p[1]);
      if (Math.max(...xs) < x0 || Math.min(...xs) > x1 || Math.max(...ys) < y0 || Math.min(...ys) > y1) continue;
      if (s2PolysIntersect(poly, rect)) out.push(b.n);
    }
  } else if (d.type === 'lasso' && d.pts.length >= 3) {
    for (const b of boxes) {
      if (OVS.lassoRule === 'intersect') {
        if (ovsLassoIntersects(s2WorldPoly(l, b), d.pts)) out.push(b.n);
      } else {
        const centre = ovToWorld(l, b.x + b.w / 2, b.y + b.h / 2);
        if (ovsPointInPoly(centre, d.pts)) out.push(b.n);
      }
    }
  }
  return out;
}

// ---- selection updates ----
function ovsMods(e, initial = {}) {
  return {
    toggle: !!(initial.toggle || (e && (e.ctrlKey || e.metaKey))),
    add: !!(initial.add || OVS.addMode || (e && e.shiftKey)),
  };
}
// entries: [{layer, ns:[...]}]; replace affects only the named target layers.
function ovsApply(entries, mods = {}) {
  for (const { layer, ns, image } of entries) {
    if (!ov.layers.includes(layer)) continue;
    if (image != null && image !== layer.image) continue;
    const s = ovsState(layer);
    const unique = [...new Set(ns)];
    if (mods.toggle) {
      for (const n of unique) { if (s.ns.has(n)) s.ns.delete(n); else s.ns.add(n); }
    } else if (mods.add) {
      for (const n of unique) s.ns.add(n);
    } else {
      s.ns = new Set(unique);
    }
  }
  ovsChanged();
}
function ovsChanged() {
  ovsSave();
  ovsRefresh(false);
  ovDraw();
}
function ovsClearAll() {
  for (const l of ov.layers) ovsState(l).ns.clear();
  ovsChanged();
}

async function ovsTypedRange(l, mode) {
  const m = ovsMaster(l);
  if (m == null) { toast('Range error: this layer has no runes.', 'error'); return; }
  const s = ovsState(l), image = l.image;
  try {
    const got = await parseRangeSpec(s.range, m);
    for (const x of got) {
      if (x.page !== m) throw new Error('this layer is master ' + m + '; enter master ' + x.page + ' ranges on its own layer');
    }
    if (!ov.layers.includes(l) || l.image !== image) throw new Error('the layer changed while the range was being read');
    if (mode === 'remove') {
      for (const x of got) s.ns.delete(x.n);
      ovsChanged();
    } else {
      ovsApply([{ layer: l, image, ns: got.map(x => x.n) }], { add: mode === 'add' });
    }
    toast(got.length + ' rune position' + (got.length === 1 ? '' : 's') + (mode === 'remove' ? ' removed' : ' applied') + ' on Layer ' + ovsLetter(ov.layers.indexOf(l)) + '.', 'ok');
  } catch (err) {
    toast('Range error: ' + err.message, 'error');
  }
}

// ---- overlaps for the combined interleaved view ----
function ovsTransformSig() {
  return JSON.stringify([
    ov.layers.map(l => [ovsState(l).id, l.image, l.rotation, l.flipH, l.flipV, l.scale, l.scaleX, l.scaleY, l.nonUniform, l.dx, l.dy]),
    S2.ovMode,
  ]);
}
function ovsOverlap(la, a, lb, b, mode) {
  if (mode === 'intersect') return s2PolysIntersect(s2WorldPoly(la, a), s2WorldPoly(lb, b));
  const wa = ovToWorld(la, a.x + a.w / 2, a.y + a.h / 2);
  const wb = ovToWorld(lb, b.x + b.w / 2, b.y + b.h / 2);
  const [ax, ay] = ovToSource(lb, wa[0], wa[1]);
  const [bx, by] = ovToSource(la, wb[0], wb[1]);
  return (ax >= b.x && ax <= b.x + b.w && ay >= b.y && ay <= b.y + b.h) ||
    (bx >= a.x && bx <= a.x + a.w && by >= a.y && by <= a.y + a.h);
}
function ovsSelectedPairs() {
  const per = ov.layers.map(l => {
    const s = ovsState(l);
    return ovsBoxes(l).filter(b => s.ns.has(b.n)).map(b => ({ b, aabb: s2WorldAABB(l, b), poly: s2WorldPoly(l, b) }));
  });
  const pairs = [];
  const f = S2.ovPairs;
  const binding = f ? OVS.finder.get(f) : null;
  for (let i = 0; i < ov.layers.length; i++) {
    for (let j = i + 1; j < ov.layers.length; j++) {
      if (!per[i].length || !per[j].length) continue;
      const li = ov.layers[i], lj = ov.layers[j];
      const local = [];
      const finderMatches = binding && binding.la.image === binding.imageA && binding.lb.image === binding.imageB &&
        binding.transform === ovsLayerTransform(binding.la) + '|' + ovsLayerTransform(binding.lb) &&
        ((binding.la === li && binding.lb === lj) || (binding.la === lj && binding.lb === li));
      if (finderMatches) {
        const si = ovsState(li).ns, sj = ovsState(lj).ns;
        for (const p of f.pairs) {
          if (p.a.n == null || p.b.n == null) continue;
          const bi = binding.la === li ? p.a : p.b;
          const bj = binding.la === li ? p.b : p.a;
          if (si.has(bi.n) && sj.has(bj.n)) local.push({ i, j, a: bi, b: bj, wx: p.wx, wy: p.wy });
        }
      } else {
        for (const A of per[i]) for (const B of per[j]) {
          if (A.aabb[2] < B.aabb[0] || A.aabb[0] > B.aabb[2] || A.aabb[3] < B.aabb[1] || A.aabb[1] > B.aabb[3]) continue;
          let hit;
          const mode = S2.ovMode;
          if (mode === 'intersect') hit = s2PolysIntersect(A.poly, B.poly);
          else hit = ovsOverlap(li, A.b, lj, B.b, mode);
          if (hit) {
            const wa = ovToWorld(li, A.b.x + A.b.w / 2, A.b.y + A.b.h / 2);
            const wb = ovToWorld(lj, B.b.x + B.b.w / 2, B.b.y + B.b.h / 2);
            local.push({ i, j, a: A.b, b: B.b, wx: (wa[0] + wb[0]) / 2, wy: (wa[1] + wb[1]) / 2 });
          }
        }
        local.sort((p, q) => (Math.round(p.wy / 120) - Math.round(q.wy / 120)) || (p.wx - q.wx));
      }
      pairs.push(...local);
    }
  }
  return pairs;
}
function ovsLayerTransform(l) {
  return JSON.stringify([l.image, l.rotation, l.flipH, l.flipV, l.scale, l.scaleX, l.scaleY, l.nonUniform, l.dx, l.dy]);
}

function ovsCombined(kind) {
  const per = ov.layers.map(l => ovsItems(l));
  if (kind === 'ab') return per.flat();
  if (kind === 'ba') {
    // B then A; any further layers follow in layer order.
    if (per.length < 2) return per.flat();
    return [...per[1], ...per[0], ...per.slice(2).flat()];
  }

  // Interleaved: follow the first selected layer in reading order and place its
  // overlapping partners directly after each rune. Remaining runes from other
  // layers are merged into the same sequence by their position on that layer.
  const key = (i, n) => i + ':' + n;
  const items = new Map();
  per.forEach((arr, i) => arr.forEach(x => items.set(key(i, x.n), { ...x, li: i })));
  const adj = new Map();
  const link = (a, b) => { if (!adj.has(a)) adj.set(a, []); adj.get(a).push(b); };
  for (const p of ovsSelectedPairs()) {
    const a = key(p.i, p.a.n), b = key(p.j, p.b.n);
    if (items.has(a) && items.has(b)) { link(a, b); link(b, a); }
  }
  for (const list of adj.values()) {
    list.sort((a, b) => {
      const x = items.get(a), y = items.get(b);
      return x.li - y.li || x.n - y.n;
    });
  }
  const first = per.findIndex(arr => arr.length);
  if (first < 0) return [];
  const used = new Set();
  const group = (k) => {
    const out = [], queue = [k];
    used.add(k);
    while (queue.length) {
      const cur = queue.shift();
      out.push(items.get(cur));
      for (const nb of (adj.get(cur) || [])) {
        if (!used.has(nb)) { used.add(nb); queue.push(nb); }
      }
    }
    return out;
  };

  const refIndex = first;
  const ref = ov.layers[refIndex];
  const refBoxes = ovsBoxes(ref);
  // Reference lines give a stable reading position in the reference layer's own orientation.
  const lines = new Map();
  for (const b of refBoxes) {
    if (!lines.has(b.line)) lines.set(b.line, []);
    lines.get(b.line).push(b);
  }
  const lineInfo = [...lines.entries()].map(([line, bs]) => ({
    line,
    y: bs.reduce((a, b) => a + b.y + b.h / 2, 0) / bs.length,
    bs,
  })).sort((a, b) => a.line - b.line);

  // Position expressed as a fractional reference-rune number.
  function positionOf(x) {
    if (x.li === refIndex) return x.n;
    const b = ovsBoxes(x.layer).find(b => b.n === x.n);
    if (!b || !lineInfo.length) {
      const total = (sel.layouts[x.page]?.runes || 1);
      return x.n / total * (sel.layouts[ovsMaster(ref)]?.runes || total);
    }
    const [wx, wy] = ovToWorld(x.layer, b.x + b.w / 2, b.y + b.h / 2);
    const [sx, sy] = ovToSource(ref, wx, wy);
    let best = 0;
    for (let i = 1; i < lineInfo.length; i++) {
      if (Math.abs(lineInfo[i].y - sy) < Math.abs(lineInfo[best].y - sy)) best = i;
    }
    const ln = lineInfo[best];
    if (best === 0 && sy < ln.y - 100) return ln.bs[0].n - 1;
    if (best === lineInfo.length - 1 && sy > ln.y + 100) return ln.bs[ln.bs.length - 1].n + 1;
    let prev = null;
    for (const rb of ln.bs) {
      const cx = rb.x + rb.w / 2;
      if (sx < cx) {
        if (!prev) return rb.n - 0.5;
        const px = prev.x + prev.w / 2;
        return prev.n + (rb.n - prev.n) * ((sx - px) / ((cx - px) || 1));
      }
      prev = rb;
    }
    return ln.bs[ln.bs.length - 1].n + 0.5;
  }

  const groups = [];
  for (const x of per[first]) {
    const k = key(first, x.n);
    if (used.has(k)) continue;
    groups.push({ pos: x.n, order: groups.length, items: group(k) });
  }
  for (let i = first + 1; i < per.length; i++) {
    for (const x of per[i]) {
      const k = key(i, x.n);
      if (used.has(k)) continue;
      const it = items.get(k);
      groups.push({ pos: positionOf(it), order: groups.length, items: group(k) });
    }
  }
  groups.sort((a, b) => a.pos - b.pos || a.order - b.order);
  return groups.flatMap(g => g.items);
}

// ---- actions ----
function ovsReadItems(scope) {
  if (scope === 'ab' || scope === 'ba' || scope === 'inter') return ovsCombined(scope);
  const l = ov.layers[Number(scope)];
  return l ? ovsItems(l) : [];
}
function ovsAction(scope, action) {
  const items = ovsReadItems(scope);
  if (action === 'clear') {
    if (scope === 'ab' || scope === 'ba' || scope === 'inter') ovsClearAll();
    else {
      const l = ov.layers[Number(scope)];
      if (l) ovsState(l).ns.clear();
      ovsChanged();
    }
    return;
  }
  if (!items.length) return;
  const plain = items.map(x => ({ page: x.page, n: x.n }));
  if (action === 'input' || action === 'key') {
    // Reuse Rune Select's actions without changing its own selection.
    const before = sel.items;
    try {
      sel.items = plain;
      if (action === 'input') useSelectionAsInput(); else useSelectionAsKey();
    } finally {
      sel.items = before;
    }
    return;
  }
  if (action === 'copy' || action === 'copy-runes') return copyText(items.map(x => x.r).join(''), 'Runes copied');
  if (action === 'copy-latin') return copyText(selLatin(items), 'Latin copied');
  if (action === 'copy-idx') return copyText(items.map(x => x.i).join(' '), 'Indices copied');
  if (action === 'send') {
    const seen = new Set();
    const unique = [];
    for (const x of plain) {
      const k = x.page + ':' + x.n;
      if (!seen.has(k)) { seen.add(k); unique.push(x); }
    }
    sel.items = unique;
    sel.page = unique[0].page;
    sel.anchor = { ...unique[unique.length - 1] };
    selSave();
    go('select');
    const removed = plain.length - unique.length;
    toast('Sent ' + unique.length + ' rune' + (unique.length === 1 ? '' : 's') + ' to Rune Select.' +
      (removed ? ' ' + removed + ' duplicate page position' + (removed === 1 ? '' : 's') + ' from repeated layers kept once.' : ''), 'ok');
  }
}

function ovsReadoutHTML(items, scope) {
  const count = items.length;
  if (!count) return '<p class="step-doc ovs-empty">Nothing selected.</p>';
  const idxSum = items.reduce((a, x) => a + x.i, 0);
  const primeSum = items.reduce((a, x) => a + x.p, 0);
  const distinct = new Set(items.map(x => x.i)).size;
  const pages = [...new Set(items.map(x => x.page))];
  const combined = ['ab', 'ba', 'inter'].includes(scope);
  const btn = (action, label, cls = '') => '<button class="sm ' + cls + '" data-ovs-action="' + action + '" data-ovs-scope="' + esc(scope) + '">' + label + '</button>';
  const field = (label, value, name, cls = '') =>
    '<div><label class="field-label">' + label + '</label><div class="sel-read-val ' + cls + '" data-ovs-out="' + name + '">' + (esc(value) || '') + '</div></div>';
  return '<div class="ovs-readout" data-ovs-readout="' + esc(scope) + '">' +
    '<div class="panel-head"><div class="row"><span class="pill lead">' + count + ' rune' + (count === 1 ? '' : 's') + '</span>' +
    '<span class="pill">' + pages.length + ' page' + (pages.length === 1 ? '' : 's') + ': master ' + pages.join(', ') + '</span></div>' +
    '<div class="row ovs-actions">' + btn('input', 'Use as input', 'primary') + btn('key', 'Use as key', 'accent-btn') +
    btn('copy', 'Copy') + btn('copy-latin', 'Copy Latin') + btn('copy-idx', 'Copy indices') +
    btn('send', 'Send to Rune Select', 'accent-btn') + btn('clear', combined ? 'Clear all' : 'Clear', 'danger') + '</div></div>' +
    '<div class="grid-4" style="margin-bottom:12px">' +
    '<div class="stat-card"><small>Runes</small><span class="stat-val">' + count + '</span></div>' +
    '<div class="stat-card"><small>Distinct runes</small><span class="stat-val">' + distinct + '</span></div>' +
    '<div class="stat-card ' + (isPrime(idxSum) ? 'lead' : '') + '"><small>Index sum</small><span class="stat-val">' + idxSum + (isPrime(idxSum) ? ' ★ prime' : '') + '</span></div>' +
    '<div class="stat-card ' + (isPrime(primeSum) ? 'lead' : '') + '"><small>Prime sum</small><span class="stat-val">' + primeSum + (isPrime(primeSum) ? ' ★ prime' : '') + '</span></div></div>' +
    '<div class="sel-read-grid">' +
    field('Runes (' + (combined ? 'combined order' : 'reading order') + ')', items.map(x => x.r).join(''), 'runes', 'runic') +
    field('Latin', items.map(x => x.l).join('-'), 'latin') +
    field('GP indices (0–28)', items.map(x => x.i).join(' '), 'idx') +
    field('Primes', items.map(x => x.p).join(' '), 'primes') +
    field('Positions (master page : line : rune in line' + (combined ? ') with layer' : ')'),
      items.map(x => (combined ? ovsLetter(ov.layers.indexOf(x.layer)) + '/' : '') + x.page + ':L' + x.line + ':' + x.k).join(' '), 'pos', 'small') +
    '</div></div>';
}

// ---- toolbar and panels ----
function ovsSetMode(mode, tool) {
  OVS.mode = mode;
  if (tool) OVS.tool = tool;
  OVS.drag = null;
  ovsRefreshToolbar();
  ovDraw();
}

function ovsRefreshToolbar() {
  const bar = $('#ovs-toolbar');
  if (!bar) return;
  const modeName = OVS.mode === 'select' ? OVS.tool : OVS.mode;
  $$('[data-ovs-mode]', bar).forEach(b => {
    const on = b.dataset.ovsMode === modeName;
    b.classList.toggle('primary', on);
    b.setAttribute('aria-pressed', String(on));
  });
  const pick = $('#ovs-active');
  pick.innerHTML = ov.layers.map((l, i) =>
    '<option value="' + i + '">Layer ' + ovsLetter(i) + ': ' + esc(ovImageLabel(l.image)) + (l.visible ? '' : ' (hidden)') + '</option>'
  ).join('') + '<option value="all">All visible layers</option>';
  pick.value = OVS.activeAll ? 'all' : String(Math.max(0, ov.layers.indexOf(OVS.active)));
  $('#ovs-swatches').innerHTML = ov.layers.map((l, i) =>
    '<button class="sm ovs-legend" data-ovs-pick="' + i + '" title="Select runes on ' + esc(ovsName(l)) + '"><span class="ovs-swatch" style="background:' + ovsColor(i) + '"></span>' +
    ovsLetter(i) + ': ' + ovsState(l).ns.size + '</button>').join('');
  $$('[data-ovs-pick]', bar).forEach(b => b.onclick = () => {
    OVS.active = ov.layers[Number(b.dataset.ovsPick)];
    OVS.activeAll = false;
    if (OVS.mode !== 'select') OVS.mode = 'select';
    ovsRefreshToolbar(); ovDraw();
  });
  $('#ovs-add').checked = OVS.addMode;
  $('#ovs-show').checked = OVS.showBoxes;
  $('#ovs-lasso-rule').style.display = OVS.mode === 'select' && OVS.tool === 'lasso' ? '' : 'none';
  const c = ov.canvas;
  if (c) c.style.cursor = OVS.mode === 'select' ? 'crosshair' : (OVS.mode === 'pan' ? 'grab' : '');
  const total = ov.layers.reduce((a, l) => a + ovsState(l).ns.size, 0);
  $('#ovs-count').textContent = total + ' selected ↓';

  const errors = [];
  ov.layers.forEach((l, i) => {
    const m = ovsMaster(l);
    if (m != null && OVS.failed.has(m)) errors.push('Layer ' + ovsLetter(i) + ': ' + OVS.failed.get(m));
    else if (m != null && OVS.pending.has(m)) errors.push('Layer ' + ovsLetter(i) + ': loading rune boxes…');
  });
  let help;
  if (OVS.mode === 'select') {
    help = 'Click a rune or drag a ' + (OVS.tool === 'lasso' ? 'freehand lasso' : 'rectangle') + '. Shift adds; Ctrl/Cmd toggles. A new selection replaces only the layer(s) you are selecting on. Right/middle-drag, Space-drag, or two fingers pan; two fingers also zoom.';
  } else if (OVS.mode === 'pan') {
    help = 'Drag to pan the view without moving any layer. Mouse wheel or pinch zooms.';
  } else {
    help = 'Move layer keeps the original dragging behaviour. Choose Box / Click or Lasso to select runes.';
  }
  $('#ovs-hover').textContent = OVS.hover || help;
  $('#ovs-status').textContent = errors.join(' · ');
}

function ovsTextHTML(l) {
  const m = ovsMaster(l), lay = m == null ? null : sel.layouts[m];
  if (!lay) return '';
  const s = ovsState(l);
  return lay.lines.filter(ln => ln.runes).map(ln =>
    '<div class="sel-line"><span class="sel-lineno" data-ovs-line="' + ln.line + '" title="Select line ' + ln.line + '">L' + ln.line + '</span><span class="sel-linebody">' +
    ln.items.filter(it => it.t === 'rune').map(it =>
      '<span class="sel-rune' + (s.ns.has(it.n) ? ' on' : '') + '" data-ovs-n="' + it.n + '" title="L' + ln.line + ':' + it.k + ' · #' + it.n + ' · ' + esc(it.l) + ' · GP index ' + it.i + ' · prime ' + it.p + '">' + esc(it.r) + '<small>' + it.k + '</small></span>'
    ).join('') + '</span></div>'
  ).join('');
}

function ovsStructureSig() {
  return JSON.stringify(ov.layers.map(l => {
    const s = ovsState(l), m = ovsMaster(l);
    return [s.id, l.image, l.visible, m != null && !!sel.layouts[m]];
  }));
}

function ovsBuildLayerPanels() {
  const host = $('#ovs-layers');
  if (!host) return;
  host.innerHTML = '';
  ov.layers.forEach((l, i) => {
    const s = ovsState(l), m = ovsMaster(l);
    const el = document.createElement('section');
    el.className = 'ovs-layer';
    el.dataset.ovsLayer = String(i);
    el.style.setProperty('--ovs-color', ovsColor(i));
    el.innerHTML =
      '<div class="ovs-layer-title"><span class="ovs-swatch" style="background:' + ovsColor(i) + '"></span><b>' + esc(ovsName(l)) + '</b>' +
      (l.visible ? '' : '<span class="pill">hidden</span>') + '</div>' +
      (m == null ? '<p class="step-doc">This image has no runes.</p>' :
        '<div class="row sel-tools ovs-range-row">' +
        '<label class="field-label" for="ovs-range-' + i + '" style="margin:0">Typed range · Layer ' + ovsLetter(i) + '</label>' +
        '<input id="ovs-range-' + i + '" class="ovs-range" type="text" value="' + esc(s.range) + '" placeholder="L3:5-L4:12, L8-L9, #17-#20">' +
        '<button class="sm" data-ovs-range="replace">Select range</button>' +
        '<button class="sm" data-ovs-range="add">Add range</button>' +
        '<button class="sm" data-ovs-range="remove">Remove range</button>' +
        '<button class="sm" data-ovs-range="all">Select whole layer</button></div>' +
        '<details class="ovs-text-details"' + (s.textOpen ? ' open' : '') + '><summary>Transcription · click runes to select</summary><div class="sel-page-box ovs-text"></div></details>' +
        '<div class="ovs-layer-readout"></div>');
    host.appendChild(el);
    if (m == null) return;
    const input = el.querySelector('.ovs-range');
    input.oninput = () => { s.range = input.value; };
    input.onkeydown = (e) => { if (e.key === 'Enter') { s.range = input.value; ovsTypedRange(l, OVS.addMode ? 'add' : 'replace'); } };
    $$('[data-ovs-range]', el).forEach(b => b.onclick = () => {
      if (b.dataset.ovsRange === 'all') {
        ovsApply([{ layer: l, ns: Object.keys(ovsMap(ovsMaster(l))).map(Number) }]);
      } else {
        s.range = input.value;
        ovsTypedRange(l, b.dataset.ovsRange);
      }
    });
    const details = el.querySelector('details');
    details.ontoggle = () => {
      s.textOpen = details.open;
      if (details.open) details.querySelector('.ovs-text').innerHTML = ovsTextHTML(l);
    };
    if (s.textOpen) details.querySelector('.ovs-text').innerHTML = ovsTextHTML(l);
    details.querySelector('.ovs-text').onclick = (e) => {
      const rune = e.target.closest('[data-ovs-n]');
      const line = e.target.closest('[data-ovs-line]');
      let ns = null;
      if (rune) ns = [Number(rune.dataset.ovsN)];
      else if (line) ns = Object.values(ovsMap(ovsMaster(l))).filter(x => x.line === Number(line.dataset.ovsLine)).map(x => x.n);
      if (ns) ovsApply([{ layer: l, ns }], ovsMods(e));
    };
  });
}

function ovsRefresh(forceStructure = false) {
  if (!$('#ovs-toolbar')) return;
  ovsEnsure();
  const sig = ovsStructureSig();
  if (sig !== OVS.structure || !$('#ovs-layers')?.childElementCount) {
    OVS.structure = sig;
    ovsBuildLayerPanels();
  }
  ovsRefreshToolbar();
  ov.layers.forEach((l, i) => {
    const el = $('#ovs-layers [data-ovs-layer="' + i + '"]');
    if (!el) return;
    const out = el.querySelector('.ovs-layer-readout');
    if (out) out.innerHTML = ovsReadoutHTML(ovsItems(l), String(i));
    const s = ovsState(l);
    $$('[data-ovs-n]', el).forEach(r => r.classList.toggle('on', s.ns.has(Number(r.dataset.ovsN))));
  });
  const combined = $('#ovs-combined');
  if (combined) {
    if (!ov.layers.some(l => ovsState(l).ns.size)) {
      combined.innerHTML = '<p class="step-doc ovs-empty">Select runes on any layer to see combined views.</p>';
    } else {
      const pairs = ovsSelectedPairs();
      const suffix = ov.layers.length > 2 ? ' (then further layers)' : '';
      combined.innerHTML =
        '<section class="ovs-layer ovs-combination"><div class="ovs-layer-title"><b>Interleaved overlap order</b></div>' +
        '<p class="step-doc">' + pairs.length + ' overlap pair' + (pairs.length === 1 ? '' : 's') + ' with both runes selected (' +
        (S2.ovMode === 'intersect' ? 'current finder rule: any box intersect' : 'current finder rule: centre inside box') +
        '). Overlapping runes are placed next to each other; selected runes without a selected partner remain in the sequence by position.</p>' +
        ovsReadoutHTML(ovsCombined('inter'), 'inter') +
        (pairs.length ? '<details class="ovs-pairs"><summary>Selected overlap pairs</summary><div class="sel-read-val small">' +
          pairs.map(p => esc(ovsLetter(p.i) + ':L' + p.a.line + ':' + p.a.k + ' ' + p.a.r + '(' + p.a.l + ') ↔ ' + ovsLetter(p.j) + ':L' + p.b.line + ':' + p.b.k + ' ' + p.b.r + '(' + p.b.l + ')')).join(' · ') +
          '</div></details>' : '') + '</section>' +
        '<section class="ovs-layer ovs-combination"><div class="ovs-layer-title"><b>A then B' + suffix + '</b></div>' + ovsReadoutHTML(ovsCombined('ab'), 'ab') + '</section>' +
        '<section class="ovs-layer ovs-combination"><div class="ovs-layer-title"><b>B then A' + suffix + '</b></div>' + ovsReadoutHTML(ovsCombined('ba'), 'ba') + '</section>';
    }
  }
  OVS.transform = ovsTransformSig();
}

// ---- drawing ----
function ovsDraw() {
  const c = ov.canvas;
  if (!c || !c.isConnected || !$('#ovs-toolbar')) return;
  const sig = ovsStructureSig();
  if (sig !== OVS.structure || ovsTransformSig() !== OVS.transform) {
    // Avoid rebuilding the readout inside every draw; coalesce changes.
    if (!OVS.scheduled) {
      OVS.scheduled = true;
      requestAnimationFrame(() => {
        OVS.scheduled = false;
        if ($('#ovs-toolbar')) ovsRefresh(false);
      });
    }
  }
  const g = c.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  g.save();
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.globalAlpha = 1;
  g.globalCompositeOperation = 'source-over';
  g.setLineDash([]);
  const path = (poly) => {
    g.beginPath();
    poly.forEach((p, i) => {
      const x = p[0] * ov.zoom + ov.panX, y = p[1] * ov.zoom + ov.panY;
      if (i === 0) g.moveTo(x, y); else g.lineTo(x, y);
    });
    g.closePath();
  };
  const targets = new Set(ovsTargets());
  ov.layers.forEach((l, i) => {
    if (!l.visible) return;
    const s = ovsState(l), color = ovsColor(i);
    const selected = [];
    for (const b of ovsBoxes(l)) {
      if (s.ns.has(b.n)) { selected.push(b); continue; }
      if (OVS.mode === 'select' && OVS.showBoxes && targets.has(l)) {
        path(s2WorldPoly(l, b));
        g.globalAlpha = 0.48;
        g.strokeStyle = color;
        g.lineWidth = 0.8;
        g.stroke();
        g.globalAlpha = 1;
      }
    }
    for (const b of selected) {
      const poly = s2WorldPoly(l, b);
      path(poly);
      g.globalAlpha = 0.32;
      g.fillStyle = color;
      g.fill();
      g.globalAlpha = 1;
      // Draw just outside the rune box so the overlap finder's outlines remain visible.
      const pad = (2.5 + (i % 2) * 1.5) / (ov.zoom * Math.max(ovScaleX(l), ovScaleY(l)));
      const outer = s2WorldPoly(l, { x: b.x - pad, y: b.y - pad, w: b.w + 2 * pad, h: b.h + 2 * pad });
      path(outer);
      g.strokeStyle = 'rgba(255,255,255,0.85)';
      g.lineWidth = 4;
      g.stroke();
      g.strokeStyle = color;
      g.lineWidth = 2.3;
      g.stroke();
    }
  });

  const d = OVS.drag;
  if (d && d.kind === 'select' && d.moved) {
    const pts = d.shape === 'lasso' ? d.pts : ovsRect(d.start, d.cur);
    path(pts);
    g.fillStyle = 'rgba(0,140,255,0.14)';
    g.fill();
    g.strokeStyle = '#005fcc';
    g.lineWidth = 2;
    g.setLineDash([5, 3]);
    g.stroke();
  }
  g.restore();
}

// ---- pointer, touch, pan and pinch ----
function ovsCanvasPos(e, c = ov.canvas) {
  const r = c.getBoundingClientRect();
  return [e.clientX - r.left, e.clientY - r.top];
}
function ovsWorldPos(e, c = ov.canvas) {
  const p = ovsCanvasPos(e, c);
  return ovCanvasToWorld(p[0], p[1]);
}

function ovsStartPinch() {
  const pts = [...OVS.pointers.values()];
  if (pts.length < 2) return;
  OVS.pinch = true;
  const mid = [(pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2];
  OVS.drag = {
    kind: 'pinch',
    dist: Math.max(1, Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])),
    zoom: ov.zoom,
    world: ovCanvasToWorld(mid[0], mid[1]),
  };
  // Cancel any original layer drag that may have started; never commit a selection from a pinch.
  if (ov.drag) {
    ov.drag = null;
  }
  ovDraw();
}

function ovsBindCanvas(c) {
  c.style.touchAction = 'none';
  OVS.drag = null;
  OVS.pointers.clear();
  OVS.pinch = false;

  c.addEventListener('pointerdown', (e) => {
    const touch = e.pointerType === 'touch';
    if (!touch) OVS.ignoreLegacy = false;
    if (!touch && e.pointerType !== 'pen' && OVS.mode === 'move') return;

    const p = ovsCanvasPos(e, c);
    if (touch) OVS.pointers.set(e.pointerId, p);
    if (!touch && OVS.drag && OVS.drag.id !== e.pointerId) return;

    OVS.ignoreLegacy = true;
    e.preventDefault();
    c.focus({ preventScroll: true });
    try { c.setPointerCapture(e.pointerId); } catch (err) { /* synthetic or already released */ }

    if (touch && OVS.pointers.size >= 2) {
      // If the first finger was moving a layer in the original mode, keep its movement saved.
      if (OVS.drag && OVS.drag.kind === 'layer' && OVS.drag.moved) ovSaveCurrent();
      ovsStartPinch();
      return;
    }
    if (OVS.pinch) return;

    const base = { id: e.pointerId, startScreen: p, panX: ov.panX, panY: ov.panY, moved: false };
    if (e.button === 1 || e.button === 2 || OVS.mode === 'pan' || OVS.space) {
      OVS.drag = { ...base, kind: 'pan' };
    } else if (e.button === 0 && OVS.mode === 'select') {
      const w = ovCanvasToWorld(p[0], p[1]);
      const targets = ovsTargets();
      if (!targets.length) {
        toast(!OVS.activeAll && OVS.active && !OVS.active.visible ? 'The active layer is hidden. Show it or choose another layer.' : 'No visible layer to select from.', 'error');
        return;
      }
      OVS.drag = {
        ...base, kind: 'select', shape: OVS.tool, start: w, cur: w, pts: [w],
        targets: targets.map(layer => ({ layer, image: layer.image })),
        mods: ovsMods(e), touch,
      };
    } else if (e.button === 0 && OVS.mode === 'move') {
      const idx = ov.selected, l = ov.layers[idx];
      if (l && !l.locked) OVS.drag = { ...base, kind: 'layer', layer: l, dx: l.dx, dy: l.dy, hit: ovHitLayer(p[0], p[1]) };
      else if (l && l.locked) OVS.drag = { ...base, kind: 'layer', layer: l, dx: l.dx, dy: l.dy, hit: ovHitLayer(p[0], p[1]), locked: true };
    }
    ovDraw();
  });

  // Stop the original mouse handlers only for gestures owned by this module.
  c.addEventListener('mousedown', (e) => {
    if (OVS.ignoreLegacy || OVS.mode !== 'move') {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  }, true);

  window.addEventListener('pointermove', (e) => {
    if (!c.isConnected) return;
    const p = ovsCanvasPos(e, c);
    if (OVS.pointers.has(e.pointerId)) OVS.pointers.set(e.pointerId, p);
    const d = OVS.drag;

    if (d && d.kind === 'pinch') {
      const pts = [...OVS.pointers.values()];
      if (pts.length >= 2) {
        const mid = [(pts[0][0] + pts[1][0]) / 2, (pts[0][1] + pts[1][1]) / 2];
        const dist = Math.max(1, Math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]));
        ov.zoom = Math.min(8, Math.max(0.02, d.zoom * dist / d.dist));
        ov.panX = mid[0] - d.world[0] * ov.zoom;
        ov.panY = mid[1] - d.world[1] * ov.zoom;
        ovDraw();
      }
      e.preventDefault();
      return;
    }

    if (d && d.id === e.pointerId) {
      e.preventDefault();
      const dx = p[0] - d.startScreen[0], dy = p[1] - d.startScreen[1];
      if (d.kind === 'pan') {
        ov.panX = d.panX + dx;
        ov.panY = d.panY + dy;
      } else if (d.kind === 'layer') {
        if (!d.locked && !d.layer.locked && (Math.abs(dx) > 1 || Math.abs(dy) > 1)) {
          d.moved = true;
          d.layer.dx = Math.round((d.dx + dx / ov.zoom) * 10) / 10;
          d.layer.dy = Math.round((d.dy + dy / ov.zoom) * 10) / 10;
          const idx = ov.layers.indexOf(d.layer);
          const card = $('#ov-layers .ov-layer[data-layer="' + idx + '"]');
          if (card) { card.querySelector('.ov-dx').value = d.layer.dx; card.querySelector('.ov-dy').value = d.layer.dy; }
        }
      } else if (d.kind === 'select') {
        const events = typeof e.getCoalescedEvents === 'function' ? e.getCoalescedEvents() : [];
        const samples = events.length ? events : [e];
        for (const sample of samples) {
          const sp = ovsCanvasPos(sample, c);
          if (Math.hypot(sp[0] - d.startScreen[0], sp[1] - d.startScreen[1]) >= (d.touch ? 6 : 4)) d.moved = true;
          d.cur = ovCanvasToWorld(sp[0], sp[1]);
          if (d.shape === 'lasso') {
            const last = d.pts[d.pts.length - 1];
            if (Math.hypot((d.cur[0] - last[0]) * ov.zoom, (d.cur[1] - last[1]) * ov.zoom) >= 2) d.pts.push(d.cur);
          }
        }
      }
      ov.cursor = { sx: p[0], sy: p[1] };
      ovDraw();
      return;
    }

    if (!OVS.drag && OVS.mode === 'select' && e.pointerType !== 'touch' &&
        p[0] >= 0 && p[1] >= 0 && p[0] <= c.clientWidth && p[1] <= c.clientHeight) {
      const w = ovCanvasToWorld(p[0], p[1]);
      const found = [];
      for (const l of ovsTargets()) {
        const ns = ovsHits({ type: 'click', start: w }, l);
        if (ns.length) {
          const r = ovsMap(ovsMaster(l))[ns[0]];
          if (r) found.push('Layer ' + ovsLetter(ov.layers.indexOf(l)) + ' L' + r.line + ':' + r.k + ' · #' + r.n + ' · ' + r.r + ' (' + r.l + ') · index ' + r.i + ' · prime ' + r.p);
        }
      }
      const hover = found.join(' | ');
      if (hover !== OVS.hover) {
        OVS.hover = hover;
        const h = $('#ovs-hover');
        if (h) {
          if (hover) h.textContent = hover;
          else h.textContent = 'Click a rune or drag a ' + (OVS.tool === 'lasso' ? 'freehand lasso' : 'rectangle') + '. Shift adds; Ctrl/Cmd toggles. Right/middle-drag or Space-drag pans.';
        }
      }
    }
  }, { passive: false });

  const finish = (e, cancel) => {
    if (!c.isConnected) return;
    const wasTracked = OVS.pointers.delete(e.pointerId);
    if (OVS.pinch) {
      if (OVS.pointers.size < 2) OVS.drag = null;
      if (!OVS.pointers.size) OVS.pinch = false;
      ovDraw();
      return;
    }
    const d = OVS.drag;
    if (!d || d.id !== e.pointerId) {
      if (wasTracked && !OVS.pointers.size) OVS.drag = null;
      return;
    }
    OVS.drag = null;
    try { if (c.hasPointerCapture(e.pointerId)) c.releasePointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    if (d.kind === 'layer') {
      if (d.moved) ovSaveCurrent();
      else if (!cancel && d.hit >= 0 && d.hit !== ov.selected) { ov.selected = d.hit; renderOvLayers(); }
    } else if (d.kind === 'select' && !cancel) {
      const end = ovsCanvasPos(e, c);
      if (Math.hypot(end[0] - d.startScreen[0], end[1] - d.startScreen[1]) >= (d.touch ? 6 : 4)) d.moved = true;
      d.cur = ovCanvasToWorld(end[0], end[1]);
      let gesture;
      if (!d.moved) gesture = { type: 'click', start: d.start };
      else if (d.shape === 'lasso') {
        const pts = d.pts.slice();
        const last = pts[pts.length - 1];
        if (last[0] !== d.cur[0] || last[1] !== d.cur[1]) pts.push(d.cur);
        gesture = { type: 'lasso', pts };
      } else gesture = { type: 'rect', start: d.start, cur: d.cur };

      const entries = d.targets.filter(t => ov.layers.includes(t.layer) && t.layer.image === t.image && t.layer.visible)
        .map(t => ({ layer: t.layer, image: t.image, ns: ovsHits(gesture, t.layer) }));
      const any = entries.some(t => t.ns.length);
      if (gesture.type === 'click' && !any) {
        // Like Rune Select, a click on empty space leaves the selection alone.
      } else if (gesture.type === 'lasso' && gesture.pts.length < 3) {
        // Not a closed area.
      } else {
        ovsApply(entries, ovsMods(e, d.mods));
      }
    }
    ovDraw();
  };
  window.addEventListener('pointerup', (e) => finish(e, false));
  window.addEventListener('pointercancel', (e) => finish(e, true));
  c.addEventListener('pointerleave', () => { OVS.hover = ''; });
}

// Space temporarily pans while choosing runes; Escape cancels a drawing gesture.
document.addEventListener('keydown', (e) => {
  if (state.tab !== 'overlay' || !$('#ovs-toolbar')) return;
  const typing = e.target && e.target.closest && e.target.closest('input, textarea, select, button, [contenteditable="true"], summary');
  if (e.key === 'Escape' && OVS.drag) {
    OVS.drag = null;
    ovDraw();
  }
  if (e.code === 'Space' && !typing && OVS.mode === 'select') {
    OVS.space = true;
    e.preventDefault();
  }
});
document.addEventListener('keyup', (e) => { if (e.code === 'Space') OVS.space = false; });
window.addEventListener('blur', () => { OVS.space = false; });

// ---- overlap list ----
const _ovsOriginalFind = s2FindOverlaps;
s2FindOverlaps = async function () {
  const la = ov.layers[S2.ovLayerA], lb = ov.layers[S2.ovLayerB];
  const result = await _ovsOriginalFind();
  const f = S2.ovPairs;
  if (f && !OVS.finder.has(f)) {
    // The finder stores the indices it actually used; bind those to the layer objects.
    const a = ov.layers[f.layerA] || la, b = ov.layers[f.layerB] || lb;
    if (a && b && masterForImage(a.image) === f.masterA && masterForImage(b.image) === f.masterB) {
      // Preserve geometry recorded by the existing finder so stale results are detected.
      OVS.finder.set(f, {
        la: a, lb: b, imageA: a.image, imageB: b.image,
        transform: ovsFinderMatchesGeometry(a, b, f) ? ovsLayerTransform(a) + '|' + ovsLayerTransform(b) : 'stale',
      });
    }
  }
  if ($('#s2-ov-results')) {
    $$('#s2-ov-results .s2-ov-row').forEach((row, i) => {
      row.dataset.ovsPair = String(i);
      row.tabIndex = 0;
      row.setAttribute('role', 'button');
      row.title = 'Select this overlap pair (Shift adds; Ctrl/Cmd toggles)';
    });
  }
  if ($('#ovs-toolbar')) ovsRefresh(false);
  return result;
};
function ovsFinderMatchesGeometry(a, b, f) {
  const same = (p, q) => p && q && p.every((v, i) => Math.abs(v[0] - q[i][0]) < 1e-6 && Math.abs(v[1] - q[i][1]) < 1e-6);
  return f.pairs.every(p => same(p.polyA, s2WorldPoly(a, p.a)) && same(p.polyB, s2WorldPoly(b, p.b)));
}
function ovsSelectPair(i, e) {
  const f = S2.ovPairs;
  if (!f || !f.pairs[i]) return;
  const binding = OVS.finder.get(f);
  if (!binding) return;
  const { la, lb } = binding;
  if (!ov.layers.includes(la) || !ov.layers.includes(lb) || la.image !== binding.imageA || lb.image !== binding.imageB) {
    toast('The layers changed. Run Find overlaps again.', 'error');
    return;
  }
  const p = f.pairs[i];
  const mods = ovsMods(e);
  const picked = new Map();
  for (const [layer, b] of [[la, p.a], [lb, p.b]]) {
    if (b.n == null) continue;
    if (!picked.has(layer)) picked.set(layer, []);
    picked.get(layer).push(b.n);
  }
  const entries = [];
  // Plain click selects just this pair across the overlay.
  const layers = (mods.add || mods.toggle) ? [...picked.keys()] : ov.layers;
  for (const layer of layers) entries.push({ layer, ns: picked.get(layer) || [] });
  ovsApply(entries, mods);
  if (p.a.n == null || p.b.n == null) toast('This pair includes an unmatched raw box; only its matched rune(s) were selected.');
}

// ---- mount ----
async function ovsEnhance() {
  const c = $('#ov-canvas');
  if (!c) return;
  if ($('#ovs-toolbar')) return;
  ovsEnsure();

  const bar = document.createElement('div');
  bar.id = 'ovs-toolbar';
  bar.className = 's2-toolbar ovs-toolbar';
  bar.innerHTML = 
    '<div class="row ovs-row">' +
      '<span class="s2-lbl">Canvas:</span>' +
      '<button class="sm" data-ovs-mode="move" title="Original behaviour: drag the selected layer">Move layer</button>' +
      '<button class="sm" data-ovs-mode="pan" title="Drag to pan the view">Pan view</button>' +
      '<button class="sm" data-ovs-mode="box" title="Click a rune box or drag a rectangle">Select: Box / Click</button>' +
      '<button class="sm" data-ovs-mode="lasso" title="Draw a freehand loop">Select: Lasso</button>' +
      '<select id="ovs-lasso-rule" aria-label="Lasso rule" style="display:none">' +
        '<option value="center"' + (OVS.lassoRule === 'center' ? ' selected' : '') + '>Lasso: rune centre inside</option>' +
        '<option value="intersect"' + (OVS.lassoRule === 'intersect' ? ' selected' : '') + '>Lasso: any box intersect</option>' +
      '</select>' +
    '</div>' +
    '<div class="row ovs-row">' +
      '<label class="check-inline" for="ovs-active">Active layer</label><select id="ovs-active"></select>' +
      '<label class="check-inline"><input type="checkbox" id="ovs-add"> Add mode</label>' +
      '<label class="check-inline"><input type="checkbox" id="ovs-show"> Show rune boxes</label>' +
      '<span id="ovs-swatches" class="ovs-swatches"></span>' +
      '<button class="sm" id="ovs-count">0 selected ↓</button>' +
      '<button class="sm danger" id="ovs-clear">Clear selection</button>' +
    '</div>' +
    '<div id="ovs-hover" class="ovs-hover"></div><div id="ovs-status" class="ovs-hover"></div>';
  const layout = c.closest('.ov-layout');
  layout.parentNode.insertBefore(bar, layout);

  const panel = document.createElement('div');
  panel.className = 'panel';
  panel.id = 'ovs-panel';
  panel.innerHTML =
    '<div class="panel-head"><h2>Overlay selection <span class="pill">per layer · combined</span></h2>' +
    '<button class="sm danger" id="ovs-readout-clear">Clear all</button></div>' +
    '<p class="step-doc">Typed ranges work separately for each layer: <code>L3:5</code> = line 3, 5th rune · <code>L3:5-L4:12</code> = across lines · <code>L8-L9</code> or <code>L8</code> = whole lines · <code>#17-#20</code> = page rune numbers · comma lists allowed. A matching <code>P49:</code> prefix (master page) is also accepted.</p>' +
    '<div id="ovs-layers"></div><h3 class="ovs-combined-title">Combined selection</h3><div id="ovs-combined"></div>';
  layout.closest('.panel').after(panel);

  $$('[data-ovs-mode]', bar).forEach(b => b.onclick = () => {
    const m = b.dataset.ovsMode;
    if (m === 'box' || m === 'lasso') ovsSetMode('select', m);
    else ovsSetMode(m);
  });
  $('#ovs-active').onchange = (e) => {
    if (e.target.value === 'all') OVS.activeAll = true;
    else {
      OVS.activeAll = false;
      OVS.active = ov.layers[Number(e.target.value)] || ov.layers[0];
    }
    if (OVS.mode !== 'select') ovsSetMode('select', OVS.tool);
    else { ovsRefreshToolbar(); ovDraw(); }
  };
  $('#ovs-add').onchange = (e) => { OVS.addMode = e.target.checked; };
  $('#ovs-show').onchange = (e) => { OVS.showBoxes = e.target.checked; ovDraw(); };
  $('#ovs-lasso-rule').onchange = (e) => { OVS.lassoRule = e.target.value; };
  $('#ovs-clear').onclick = ovsClearAll;
  $('#ovs-readout-clear').onclick = ovsClearAll;
  $('#ovs-count').onclick = () => panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
  panel.addEventListener('click', (e) => {
    const b = e.target.closest('[data-ovs-action]');
    if (b && !b.disabled) ovsAction(b.dataset.ovsScope, b.dataset.ovsAction);
  });

  const overlaps = $('#s2-ov-results');
  if (overlaps) {
    overlaps.addEventListener('click', (e) => {
      const row = e.target.closest('.s2-ov-row[data-ovs-pair]');
      if (row) ovsSelectPair(Number(row.dataset.ovsPair), e);
    });
    overlaps.addEventListener('keydown', (e) => {
      const row = e.target.closest('.s2-ov-row[data-ovs-pair]');
      if (row && (e.key === 'Enter' || e.key === ' ')) {
        e.preventDefault();
        ovsSelectPair(Number(row.dataset.ovsPair), e);
      }
    });
  }

  ovsBindCanvas(c);
  OVS.structure = '';
  ovsRefresh(true);
  ovDraw();
}

// Restore the overlay selection saved for this arrangement of layers.
(() => {
  try {
    const saved = JSON.parse(localStorage.getItem(OVS_STORE) || 'null');
    if (saved && Array.isArray(saved.layers) && saved.layers.length === ov.layers.length) {
      saved.layers.forEach((x, i) => {
        const l = ov.layers[i];
        if (l && x && x.image === l.image && Array.isArray(x.ns)) {
          const s = ovsState(l);
          x.ns.filter(n => Number.isInteger(n) && n > 0).forEach(n => s.ns.add(n));
        }
      });
    }
  } catch (e) { /* ignore */ }
})();

const _ovsOriginalDraw = ovDraw;
ovDraw = function () {
  _ovsOriginalDraw();
  ovsDraw();
};

const _ovsOriginalRenderLayers = renderOvLayers;
renderOvLayers = function () {
  _ovsOriginalRenderLayers();
  if ($('#ovs-toolbar')) {
    ovsEnsure();
    if (ovsStructureSig() !== OVS.structure) ovsRefresh(false);
    else ovsRefreshToolbar();
    // Reattach finder rows when returning to an earlier overlay result is unnecessary;
    // each Find overlaps run creates its own rows.
  }
};

const _ovsOriginalRenderOverlay = renderOverlayTab;
renderOverlayTab = async function () {
  await _ovsOriginalRenderOverlay();
  // Refresh merged boxes so corrections made in Rune Select's Fix mode are used.
  const masters = [...new Set(ov.layers.map(ovsMaster).filter(m => m != null))];
  for (const m of masters) OVS.failed.delete(m);
  await ovsEnhance();
  await Promise.all(masters.map(m => ovsLoad(m, true)));
  if ($('#ovs-toolbar')) { ovsRefresh(false); ovDraw(); }
};

if ($('#ov-canvas')) {
  ovsEnhance().then(() => Promise.all([...new Set(ov.layers.map(ovsMaster).filter(m => m != null))].map(m => ovsLoad(m, true))));
}
