/* LPKnife Workbench — Page Overlay figure extras and image export.
   Loaded after overlay_select.js. Export renders from full-resolution source images,
   matching layer order, tints, transforms, selections, and any extras the user added. */

const OV_EXPORT_STORE_PAD = 48;
ov.figure = ovSanitizeFigure(ov.figure);
ov.placeMode = null; // null | 'marker' | 'guide-h' | 'guide-v'
ov.exportBusy = false;

function ovIsPhone() {
  return Math.min(window.innerWidth || 1200, window.innerHeight || 800) <= 700
    || (navigator.maxTouchPoints || 0) > 1 && window.innerWidth <= 900;
}

function ovLayerDrawSource(layer, img, key) {
  if (!layer || layer.tintMode === 'none' || !layer.tint || !img || !img.naturalWidth) return img;
  const cacheKey = `${key}_${layer.tint}_${layer.tintMode}_${img.naturalWidth}x${img.naturalHeight}`;
  if (ov.tintCache[cacheKey]) return ov.tintCache[cacheKey];
  const canvas = ovMakeTinted(img, layer.tint, layer.tintMode);
  ov.tintCache[cacheKey] = canvas;
  return canvas;
}

function ovMakeTinted(img, tint, mode) {
  const w = img.naturalWidth, h = img.naturalHeight;
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(img, 0, 0);
  if (mode === 'multiply') {
    g.globalCompositeOperation = 'multiply';
    g.fillStyle = tint;
    g.fillRect(0, 0, w, h);
    g.globalCompositeOperation = 'destination-in';
    g.drawImage(img, 0, 0);
    return c;
  }
  const rgb = ovHexRgb(tint);
  const data = g.getImageData(0, 0, w, h);
  const p = data.data;
  const paper = 214;
  for (let i = 0; i < p.length; i += 4) {
    const lum = 0.299 * p[i] + 0.587 * p[i + 1] + 0.114 * p[i + 2];
    let ink = (paper - lum) / paper;
    if (ink < 0) ink = 0;
    else if (ink > 1) ink = 1;
    ink = Math.pow(ink, 0.9);
    p[i] = rgb[0]; p[i + 1] = rgb[1]; p[i + 2] = rgb[2];
    p[i + 3] = Math.round(ink * p[i + 3]);
  }
  g.putImageData(data, 0, 0);
  return c;
}

function ovHexRgb(hex) {
  const h = ovHex(hex, '#000000').slice(1);
  const n = parseInt(h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function ovBackgroundFill(name, custom) {
  if (name === 'transparent') return null;
  if (name === 'black') return '#000000';
  if (name === 'gray') return '#808080';
  if (name === 'custom') return ovHex(custom, '#ffffff');
  if (name === 'overlay') {
    return ov.background === 'black' ? '#000000' : (ov.background === 'gray' ? '#808080' : '#ffffff');
  }
  return '#ffffff';
}

function ovVisibleLayers() {
  return ov.layers.filter(l => l.visible);
}

function ovLayerQuad(l) {
  return [[0, 0], [IMG_W, 0], [IMG_W, IMG_H], [0, IMG_H]].map(([x, y]) => ovToWorld(l, x, y));
}

function ovExpandBounds(b, x, y) {
  b.minX = Math.min(b.minX, x); b.maxX = Math.max(b.maxX, x);
  b.minY = Math.min(b.minY, y); b.maxY = Math.max(b.maxY, y);
}

function ovLayerBounds(layers) {
  const b = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  for (const l of layers) for (const [x, y] of ovLayerQuad(l)) ovExpandBounds(b, x, y);
  if (!Number.isFinite(b.minX)) return { minX: 0, minY: 0, maxX: IMG_W, maxY: IMG_H };
  return b;
}

function ovContentBounds(opts) {
  const layers = ovVisibleLayers();
  const b = ovLayerBounds(layers);
  const fig = ov.figure || ovEmptyFigure();
  if (opts.guides && fig.showGuides) {
    for (const g of fig.guides) {
      if (g.axis === 'v') { ovExpandBounds(b, g.pos, b.minY); ovExpandBounds(b, g.pos, b.maxY); }
      else { ovExpandBounds(b, b.minX, g.pos); ovExpandBounds(b, b.maxX, g.pos); }
      if (g.label) {
        if (g.axis === 'v') ovExpandBounds(b, g.pos, b.minY - 28);
        else ovExpandBounds(b, b.maxX + 70, g.pos);
      }
    }
  }
  if (opts.markers && fig.showMarkers) {
    for (const m of fig.markers) {
      ovExpandBounds(b, m.x - m.r, m.y - m.r);
      ovExpandBounds(b, m.x + m.r, m.y + m.r);
      if (m.label) {
        ovExpandBounds(b, m.x + m.labelDx, m.y + m.labelDy);
        ovExpandBounds(b, m.x + m.labelDx + m.label.length * 9, m.y + m.labelDy + 16);
      }
    }
  }
  return b;
}

function ovLegendRows() {
  return ov.layers.map((l, i) => {
    if (!l.visible) return null;
    const master = masterForImage(l.image);
    const lp2 = l.image >= 17 ? (l.image - 17) : null;
    const bits = [`img ${pad2(l.image)}`];
    if (master != null) bits.push(`master ${master}`);
    if (lp2 != null) bits.push(`LP2 ${lp2}`);
    if (l.label) bits.push(l.label);
    return { color: l.tintMode !== 'none' && l.tint ? l.tint : OV_TINT_PALETTE[i % OV_TINT_PALETTE.length], text: bits.join(' · '), index: i };
  }).filter(Boolean);
}

function ovDefaultFilename() {
  const pages = [];
  for (const l of ov.layers) {
    if (!l.visible) continue;
    if (!pages.includes(l.image)) pages.push(l.image);
  }
  if (!pages.length) return 'lpknife_overlay.png';
  return 'lpknife_overlay_img' + pages.map(n => pad2(n)).join('-') + '.png';
}

function ovProbeCanvasLimit() {
  const trySide = (n) => {
    try {
      const c = document.createElement('canvas');
      c.width = n; c.height = 1;
      const g = c.getContext('2d');
      if (!g) return false;
      g.fillStyle = '#000';
      g.fillRect(0, 0, 1, 1);
      return c.width === n;
    } catch (e) { return false; }
  };
  let side = 4096;
  for (const n of [16384, 8192, 4096, 2048]) {
    if (trySide(n)) { side = n; break; }
  }
  const phone = ovIsPhone();
  return {
    max_side: Math.min(side, phone ? 4096 : 8192),
    max_pixels: phone ? 16_000_000 : 32_000_000,
    phone,
  };
}

function ovPlanSize(width, height, scale) {
  const limits = ovProbeCanvasLimit();
  const wanted = Math.max(0.05, Number(scale) || 1);
  let outW = width * wanted, outH = height * wanted, clamp = 1;
  if (outW > limits.max_side) clamp = Math.min(clamp, limits.max_side / outW);
  if (outH > limits.max_side) clamp = Math.min(clamp, limits.max_side / outH);
  if (outW * outH > limits.max_pixels) clamp = Math.min(clamp, Math.sqrt(limits.max_pixels / (outW * outH)));
  const finalScale = wanted * clamp;
  return {
    width: Math.max(1, Math.floor(width * finalScale)),
    height: Math.max(1, Math.floor(height * finalScale)),
    requested_scale: wanted,
    scale: finalScale,
    clamped: clamp < 0.999,
    limits,
    warning: clamp < 0.999
      ? `Output clamped to ${Math.max(1, Math.floor(width * finalScale))}×${Math.max(1, Math.floor(height * finalScale))} px for this browser.`
      : '',
  };
}

function ovLoadFullImage(image) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    const timer = setTimeout(() => reject(new Error('Timed out loading image ' + pad2(image))), 30000);
    img.onload = () => { clearTimeout(timer); resolve(img); };
    img.onerror = () => { clearTimeout(timer); reject(new Error('Could not load image ' + pad2(image))); };
    img.src = '/api/images/' + pad2(image) + '.jpg';
  });
}

async function ovEnsureFullImages(onProgress) {
  const needed = [...new Set(ovVisibleLayers().map(l => l.image))];
  const loaded = {};
  const missing = [];
  for (let i = 0; i < needed.length; i++) {
    const image = needed[i];
    if (onProgress) onProgress(`Loading full-resolution image ${pad2(image)} (${i + 1}/${needed.length})…`);
    try { loaded[image] = await ovLoadFullImage(image); }
    catch (err) { missing.push(pad2(image) + ': ' + err.message); }
  }
  if (missing.length) throw new Error('Missing page images. ' + missing.join(' · '));
  if (!needed.length) throw new Error('No visible layers to export.');
  return loaded;
}

function ovMeasureFigure(opts) {
  const crop = opts.crop === 'full' ? ovLayerBounds(ovVisibleLayers()) : ovContentBounds(opts);
  const pad = OV_EXPORT_STORE_PAD;
  const plotW = Math.max(1, crop.maxX - crop.minX);
  const plotH = Math.max(1, crop.maxY - crop.minY);
  const fig = ov.figure || ovEmptyFigure();
  const showTitle = opts.title && (fig.title || fig.subtitle);
  const titleH = showTitle ? (fig.title ? 42 : 0) + (fig.subtitle ? 28 : 0) + 16 : 0;
  const legendRows = opts.legend ? ovLegendRows() : [];
  let legendW = 0;
  if (legendRows.length) {
    const probe = document.createElement('canvas').getContext('2d');
    probe.font = '15px sans-serif';
    let textW = probe.measureText(fig.legendTitle || 'Layers').width;
    for (const row of legendRows) textW = Math.max(textW, probe.measureText(row.text).width);
    legendW = Math.ceil(Math.max(220, textW + 64));
  }
  const legendH = legendRows.length ? 36 + legendRows.length * 26 : 0;
  const extraRight = (opts.guides && fig.guides.some(g => g.axis !== 'v' && g.label)) ? 80 : 0;
  const width = pad + plotW + extraRight + (legendW ? legendW + 24 : 0) + pad;
  const height = pad + titleH + Math.max(plotH, legendH) + pad;
  return { crop, pad, plotW, plotH, titleH, legendRows, legendW, legendH, extraRight, width, height, showTitle };
}

function ovWorldMapper(layout, scale) {
  const ox = (layout.pad) * scale;
  const oy = (layout.pad + layout.titleH) * scale;
  return (wx, wy) => [ox + (wx - layout.crop.minX) * scale, oy + (wy - layout.crop.minY) * scale];
}

function ovDrawLayerTo(g, layer, img, map, scale) {
  const src = ovLayerDrawSource(layer, img, `full_${pad2(layer.image)}_${img.naturalWidth}`);
  const [x0, y0] = map(0, 0); // unused; transform via world corners
  void x0; void y0;
  g.save();
  const cx = IMG_W / 2, cy = IMG_H / 2;
  // Map world -> output: translate so crop origin lands at pad, then apply scale.
  const origin = map(0, 0);
  const unit = map(1, 0);
  const s = unit[0] - origin[0];
  g.translate(origin[0], origin[1]);
  g.scale(s, s);
  g.translate(cx + layer.dx, cy + layer.dy);
  g.rotate(layer.rotation * Math.PI / 180);
  g.scale((layer.flipH ? -1 : 1) * layer.scale, (layer.flipV ? -1 : 1) * layer.scale);
  g.translate(-cx, -cy);
  g.globalAlpha = layer.opacity;
  g.globalCompositeOperation = (OV_BLENDS.find(b => b[0] === layer.blend) || OV_BLENDS[0])[1];
  const sw = src.naturalWidth || src.width, sh = src.naturalHeight || src.height;
  g.drawImage(src, 0, 0, sw, sh, 0, 0, IMG_W, IMG_H);
  g.restore();
}

function ovDrawGuides(g, map, scale, bounds) {
  const fig = ov.figure;
  if (!fig || !fig.showGuides) return;
  g.save();
  g.globalAlpha = 1;
  g.globalCompositeOperation = 'source-over';
  for (const guide of fig.guides) {
    g.strokeStyle = guide.color;
    g.lineWidth = Math.max(1, guide.width * scale);
    g.beginPath();
    if (guide.axis === 'v') {
      const a = map(guide.pos, bounds.minY), b = map(guide.pos, bounds.maxY);
      g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]);
    } else {
      const a = map(bounds.minX, guide.pos), b = map(bounds.maxX, guide.pos);
      g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]);
    }
    g.stroke();
    if (guide.label) {
      g.fillStyle = guide.color;
      g.font = `${Math.max(9, 16 * scale)}px sans-serif`;
      if (guide.axis === 'v') {
        const p = map(guide.pos, bounds.minY);
        g.fillText(guide.label, p[0] + 6 * scale, p[1] - 8 * scale);
      } else {
        const p = map(bounds.maxX, guide.pos);
        g.fillText(guide.label, p[0] + 8 * scale, p[1] + 5 * scale);
      }
    }
  }
  g.restore();
}

function ovDrawMarkers(g, map, scale) {
  const fig = ov.figure;
  if (!fig || !fig.showMarkers) return;
  g.save();
  g.globalCompositeOperation = 'source-over';
  g.globalAlpha = 1;
  for (const m of fig.markers) {
    const p = map(m.x, m.y);
    const lp = map(m.x + m.labelDx, m.y + m.labelDy);
    if (m.label) {
      g.strokeStyle = m.color;
      g.lineWidth = Math.max(1, 1.5 * scale);
      g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(lp[0], lp[1]); g.stroke();
    }
    g.fillStyle = m.color;
    g.beginPath(); g.arc(p[0], p[1], Math.max(2, m.r * scale), 0, Math.PI * 2); g.fill();
    g.strokeStyle = '#ffffff';
    g.lineWidth = Math.max(1, 1.5 * scale);
    g.stroke();
    if (m.label) {
      g.fillStyle = m.color;
      g.font = `600 ${Math.max(9, 15 * scale)}px sans-serif`;
      g.fillText(m.label, lp[0] + 4 * scale, lp[1]);
    }
  }
  g.restore();
}

function ovDrawSelections(g, map, scale) {
  if (typeof ovsState !== 'function' || typeof ovsBoxes !== 'function') return;
  g.save();
  g.globalCompositeOperation = 'source-over';
  ov.layers.forEach((l, i) => {
    if (!l.visible) return;
    const s = ovsState(l);
    if (!s.ns.size) return;
    const color = (typeof ovsColor === 'function') ? ovsColor(i) : '#0057ff';
    for (const b of ovsBoxes(l)) {
      if (!s.ns.has(b.n)) continue;
      const poly = s2WorldPoly(l, b).map(([x, y]) => map(x, y));
      g.beginPath();
      poly.forEach((p, k) => { if (k === 0) g.moveTo(p[0], p[1]); else g.lineTo(p[0], p[1]); });
      g.closePath();
      g.globalAlpha = 0.32;
      g.fillStyle = color;
      g.fill();
      g.globalAlpha = 1;
      g.strokeStyle = color;
      g.lineWidth = Math.max(1.5, 2.2 * scale);
      g.stroke();
    }
  });
  g.restore();
}

function ovDrawTitleLegend(g, layout, scale, opts) {
  const fig = ov.figure;
  const ink = opts.background === 'black' || opts.background === 'transparent' && ov.background === 'black' ? '#f4f4f4' : '#1b1b1b';
  const muted = opts.background === 'black' ? '#c8c8c8' : '#444444';
  if (layout.showTitle) {
    let y = (layout.pad + 28) * scale;
    if (fig.title) {
      g.fillStyle = ink;
      g.font = `700 ${Math.max(12, 28 * scale)}px sans-serif`;
      g.fillText(fig.title, layout.pad * scale, y);
      y += 30 * scale;
    }
    if (fig.subtitle) {
      g.fillStyle = muted;
      g.font = `${Math.max(9, 16 * scale)}px sans-serif`;
      g.fillText(fig.subtitle, layout.pad * scale, y);
    }
  }
  if (layout.legendRows.length) {
    const x = (layout.pad + layout.plotW + layout.extraRight + 24) * scale;
    const y = (layout.pad + layout.titleH) * scale;
    const w = layout.legendW * scale;
    const h = layout.legendH * scale;
    g.fillStyle = opts.background === 'black' ? 'rgba(20,20,20,0.92)' : 'rgba(255,255,255,0.94)';
    g.strokeStyle = opts.background === 'black' ? '#888' : '#222';
    g.lineWidth = Math.max(1, 1.5 * scale);
    g.beginPath();
    if (g.roundRect) g.roundRect(x, y, w, h, 8 * scale); else g.rect(x, y, w, h);
    g.fill(); g.stroke();
    g.fillStyle = ink;
    g.font = `700 ${Math.max(9, 15 * scale)}px sans-serif`;
    g.fillText(fig.legendTitle || 'Layers', x + 12 * scale, y + 22 * scale);
    layout.legendRows.forEach((row, i) => {
      const ry = y + (40 + i * 26) * scale;
      g.fillStyle = row.color;
      g.fillRect(x + 12 * scale, ry - 11 * scale, 14 * scale, 14 * scale);
      g.strokeStyle = '#222';
      g.strokeRect(x + 12 * scale, ry - 11 * scale, 14 * scale, 14 * scale);
      g.fillStyle = ink;
      g.font = `${Math.max(8, 13 * scale)}px sans-serif`;
      g.fillText(row.text, x + 34 * scale, ry);
    });
  }
}

async function ovRenderExport(opts, onProgress) {
  const images = await ovEnsureFullImages(onProgress);
  if (onProgress) onProgress('Rendering export…');
  const layout = ovMeasureFigure(opts);
  const plan = ovPlanSize(layout.width, layout.height, opts.scale);
  const canvas = document.createElement('canvas');
  canvas.width = plan.width;
  canvas.height = plan.height;
  const g = canvas.getContext('2d');
  if (!g) throw new Error('This browser could not create an export canvas.');
  const fill = ovBackgroundFill(opts.background, opts.customBg);
  if (fill) { g.fillStyle = fill; g.fillRect(0, 0, canvas.width, canvas.height); }
  else g.clearRect(0, 0, canvas.width, canvas.height);
  g.imageSmoothingEnabled = true;
  g.imageSmoothingQuality = 'high';
  const map = ovWorldMapper(layout, plan.scale);
  for (const layer of ov.layers) {
    if (!layer.visible) continue;
    ovDrawLayerTo(g, layer, images[layer.image], map, plan.scale);
  }
  if (opts.guides) ovDrawGuides(g, map, plan.scale, layout.crop);
  if (opts.markers) ovDrawMarkers(g, map, plan.scale);
  if (opts.selections) ovDrawSelections(g, map, plan.scale);
  ovDrawTitleLegend(g, layout, plan.scale, opts);
  return { canvas, plan, layout, filename: opts.filename || ovDefaultFilename() };
}

function ovCanvasToBlob(canvas) {
  return new Promise((resolve, reject) => {
    if (!canvas.toBlob) {
      try {
        const data = canvas.toDataURL('image/png');
        const bin = atob(data.split(',')[1]);
        const arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        resolve(new Blob([arr], { type: 'image/png' }));
      } catch (err) { reject(err); }
      return;
    }
    canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error('PNG export failed.')), 'image/png');
  });
}

function ovDownloadBlobFile(blob, filename) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}

function ovReadExportOptions() {
  const scaleSel = $('#ovx-scale');
  const customScale = Number($('#ovx-scale-custom') && $('#ovx-scale-custom').value);
  let scale = 1;
  if (scaleSel) {
    scale = scaleSel.value === 'custom' ? (Number.isFinite(customScale) && customScale > 0 ? customScale : 1) : Number(scaleSel.value);
  }
  return {
    scale,
    crop: ($('#ovx-crop') && $('#ovx-crop').value) || 'content',
    background: ($('#ovx-bg') && $('#ovx-bg').value) || 'white',
    customBg: ($('#ovx-bg-custom') && $('#ovx-bg-custom').value) || '#ffffff',
    title: !$('#ovx-title') || $('#ovx-title').checked,
    legend: !$('#ovx-legend') || $('#ovx-legend').checked,
    selections: !$('#ovx-sel') || $('#ovx-sel').checked,
    guides: !!( $('#ovx-guides') && $('#ovx-guides').checked ),
    markers: !!( $('#ovx-markers') && $('#ovx-markers').checked ),
    filename: (($('#ovx-filename') && $('#ovx-filename').value) || ovDefaultFilename()).trim() || ovDefaultFilename(),
  };
}

async function ovRefreshExportPreview() {
  const status = $('#ovx-status');
  const preview = $('#ovx-preview');
  if (!preview) return;
  const opts = ovReadExportOptions();
  try {
    if (status) status.textContent = 'Preparing preview…';
    const rendered = await ovRenderExport(opts, (msg) => { if (status) status.textContent = msg; });
    preview.width = rendered.canvas.width;
    preview.height = rendered.canvas.height;
    preview.getContext('2d').drawImage(rendered.canvas, 0, 0);
    const full = ovPlanSize(rendered.layout.width, rendered.layout.height, opts.scale);
    const warn = $('#ovx-warn');
    if (warn) {
      const bits = [`Export size ${full.width}×${full.height} px at ${Math.round(full.scale * 1000) / 1000}×.`];
      if (full.warning) bits.push(full.warning);
      if (ov.half) bits.push('Preview and export use the full-resolution page images, not the half-size view.');
      warn.textContent = bits.join(' ');
    }
    if (status) status.textContent = 'Preview matches the file that will be saved.';
  } catch (err) {
    if (status) status.textContent = err.message;
    toast(err.message, 'error');
  }
}

function ovOpenExportDialog() {
  if ($('#ovx-modal')) return;
  const fig = ov.figure;
  const hasSel = typeof ovsState === 'function' && ov.layers.some(l => ovsState(l).ns.size);
  const modal = document.createElement('div');
  modal.id = 'ovx-modal';
  modal.className = 'ovx-modal';
  modal.innerHTML = `
    <div class="ovx-dialog" role="dialog" aria-modal="true" aria-labelledby="ovx-title-h">
      <div class="panel-head">
        <h2 id="ovx-title-h">Export overlay image</h2>
        <button class="sm" id="ovx-close" type="button">Close</button>
      </div>
      <p class="step-doc">The preview is the file that will be saved: same layer order, tints, opacity, transforms, selections and any extras you added. Pages are drawn from the full-resolution scans.</p>
      <div class="ovx-body">
        <div class="ovx-preview-wrap"><canvas id="ovx-preview"></canvas></div>
        <div class="ovx-opts">
          <label>Format <select id="ovx-format"><option value="png">PNG</option></select></label>
          <label>Scale
            <select id="ovx-scale">
              <option value="0.5">0.5×</option>
              <option value="1" selected>1× full resolution</option>
              <option value="2">2×</option>
              <option value="custom">Custom</option>
            </select>
          </label>
          <label id="ovx-scale-custom-wrap" style="display:none">Custom scale <input type="number" id="ovx-scale-custom" min="0.1" max="4" step="0.1" value="1"></label>
          <label>Crop
            <select id="ovx-crop">
              <option value="content" selected>Content</option>
              <option value="full">Full canvas</option>
            </select>
          </label>
          <label>Background
            <select id="ovx-bg">
              <option value="white" selected>White</option>
              <option value="overlay">Match overlay</option>
              <option value="gray">Gray</option>
              <option value="black">Black</option>
              <option value="transparent">Transparent</option>
              <option value="custom">Custom</option>
            </select>
          </label>
          <label id="ovx-bg-custom-wrap" style="display:none">Custom colour <input type="color" id="ovx-bg-custom" value="#ffffff"></label>
          <label class="check-inline"><input type="checkbox" id="ovx-title" ${fig.title || fig.subtitle ? 'checked' : ''}> Title and subtitle</label>
          <label class="check-inline"><input type="checkbox" id="ovx-legend" ${fig.showLegend ? 'checked' : ''}> Legend</label>
          <label class="check-inline"><input type="checkbox" id="ovx-sel" ${hasSel ? 'checked' : ''}> Selections</label>
          <label class="check-inline"><input type="checkbox" id="ovx-guides" ${fig.guides.length ? 'checked' : ''}> Guide lines</label>
          <label class="check-inline"><input type="checkbox" id="ovx-markers" ${fig.markers.length ? 'checked' : ''}> Markers</label>
          <label>Filename <input type="text" id="ovx-filename" value="${esc(ovDefaultFilename())}"></label>
          <p class="ovx-warn" id="ovx-warn"></p>
          <p class="ovx-status" id="ovx-status">Preparing preview…</p>
          <div class="row">
            <button class="primary" id="ovx-download" type="button">Download PNG</button>
            <button class="sm" id="ovx-refresh" type="button">Refresh preview</button>
          </div>
        </div>
      </div>
    </div>`;
  document.body.appendChild(modal);
  const close = () => modal.remove();
  $('#ovx-close').onclick = close;
  modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
  $('#ovx-scale').onchange = () => {
    $('#ovx-scale-custom-wrap').style.display = $('#ovx-scale').value === 'custom' ? '' : 'none';
    ovRefreshExportPreview();
  };
  $('#ovx-bg').onchange = () => {
    $('#ovx-bg-custom-wrap').style.display = $('#ovx-bg').value === 'custom' ? '' : 'none';
    ovRefreshExportPreview();
  };
  ['ovx-crop', 'ovx-title', 'ovx-legend', 'ovx-sel', 'ovx-guides', 'ovx-markers', 'ovx-scale-custom', 'ovx-bg-custom'].forEach(id => {
    const el = $('#' + id);
    if (el) el.onchange = () => ovRefreshExportPreview();
  });
  $('#ovx-refresh').onclick = () => ovRefreshExportPreview();
  $('#ovx-download').onclick = async () => {
    const btn = $('#ovx-download');
    btn.disabled = true;
    try {
      const opts = ovReadExportOptions();
      $('#ovx-status').textContent = 'Rendering full-resolution PNG…';
      const rendered = await ovRenderExport(opts, (msg) => { $('#ovx-status').textContent = msg; });
      const blob = await ovCanvasToBlob(rendered.canvas);
      ovDownloadBlobFile(blob, opts.filename.replace(/[^\w.\-]+/g, '_'));
      $('#ovx-status').textContent = `Saved ${opts.filename} (${rendered.plan.width}×${rendered.plan.height}).`;
      toast('Overlay image exported.', 'ok');
    } catch (err) {
      $('#ovx-status').textContent = err.message;
      toast(err.message, 'error');
    } finally {
      btn.disabled = false;
    }
  };
  ovRefreshExportPreview();
}

function ovExportRefreshFigure() {
  const host = $('#ov-figure');
  if (!host) return;
  const fig = ov.figure;
  host.querySelector('#ov-fig-title').value = fig.title;
  host.querySelector('#ov-fig-sub').value = fig.subtitle;
  host.querySelector('#ov-fig-legend').checked = fig.showLegend;
  host.querySelector('#ov-fig-legend-title').value = fig.legendTitle;
  ovRenderGuideList();
  ovRenderMarkerList();
}

function ovRenderGuideList() {
  const el = $('#ov-guide-list');
  if (!el) return;
  const guides = ov.figure.guides;
  if (!guides.length) { el.innerHTML = '<p class="step-doc">No guide lines. Add one only if you want it on the overlay.</p>'; return; }
  el.innerHTML = guides.map((g, i) => `
    <div class="ov-extra-row" data-guide="${i}">
      <select class="ov-g-axis"><option value="h" ${g.axis !== 'v' ? 'selected' : ''}>horizontal</option><option value="v" ${g.axis === 'v' ? 'selected' : ''}>vertical</option></select>
      <input type="number" class="ov-g-pos" value="${g.pos}" title="World position">
      <input type="text" class="ov-g-label" value="${esc(g.label)}" placeholder="label">
      <input type="color" class="ov-g-color" value="${g.color}">
      <button class="sm danger ov-g-del" type="button">✕</button>
    </div>`).join('');
  $$('#ov-guide-list .ov-extra-row').forEach(row => {
    const i = Number(row.dataset.guide);
    const save = () => { ovSaveCurrent(); ovDraw(); };
    row.querySelector('.ov-g-axis').onchange = (e) => { ov.figure.guides[i].axis = e.target.value; save(); };
    row.querySelector('.ov-g-pos').onchange = (e) => { ov.figure.guides[i].pos = ovNum(e.target.value, 0); save(); };
    row.querySelector('.ov-g-label').onchange = (e) => { ov.figure.guides[i].label = e.target.value.slice(0, 40); save(); };
    row.querySelector('.ov-g-color').oninput = (e) => { ov.figure.guides[i].color = e.target.value; save(); };
    row.querySelector('.ov-g-del').onclick = () => { ov.figure.guides.splice(i, 1); ovRenderGuideList(); save(); };
  });
}

function ovRenderMarkerList() {
  const el = $('#ov-marker-list');
  if (!el) return;
  const markers = ov.figure.markers;
  if (!markers.length) { el.innerHTML = '<p class="step-doc">No markers. Add one only if you want a labelled point.</p>'; return; }
  el.innerHTML = markers.map((m, i) => `
    <div class="ov-extra-row" data-marker="${i}">
      <input type="number" class="ov-m-x" value="${Math.round(m.x)}" title="x">
      <input type="number" class="ov-m-y" value="${Math.round(m.y)}" title="y">
      <input type="text" class="ov-m-label" value="${esc(m.label)}" placeholder="label">
      <input type="color" class="ov-m-color" value="${m.color}">
      <button class="sm danger ov-m-del" type="button">✕</button>
    </div>`).join('');
  $$('#ov-marker-list .ov-extra-row').forEach(row => {
    const i = Number(row.dataset.marker);
    const save = () => { ovSaveCurrent(); ovDraw(); };
    row.querySelector('.ov-m-x').onchange = (e) => { ov.figure.markers[i].x = ovNum(e.target.value, 0); save(); };
    row.querySelector('.ov-m-y').onchange = (e) => { ov.figure.markers[i].y = ovNum(e.target.value, 0); save(); };
    row.querySelector('.ov-m-label').onchange = (e) => { ov.figure.markers[i].label = e.target.value.slice(0, 80); save(); };
    row.querySelector('.ov-m-color').oninput = (e) => { ov.figure.markers[i].color = e.target.value; save(); };
    row.querySelector('.ov-m-del').onclick = () => { ov.figure.markers.splice(i, 1); ovRenderMarkerList(); save(); };
  });
}

function ovAddStaffGuides() {
  const bounds = ovLayerBounds(ovVisibleLayers());
  const top = bounds.minY + (bounds.maxY - bounds.minY) * 0.62;
  const gap = Math.max(18, (bounds.maxY - bounds.minY) * 0.018);
  const labels = ['F5', 'D5', 'B4', 'G4', 'E4'];
  ov.figure.guides = labels.map((label, i) => ovSanitizeGuide({
    axis: 'h', pos: Math.round(top + i * gap), label, color: '#3d6cb3', width: 2,
  }));
  ov.figure.showGuides = true;
  ovSaveCurrent();
  ovRenderGuideList();
  ovDraw();
  toast('Added five labelled horizontal guides. Drag or edit their positions to match your overlay.', 'ok');
}

function ovMountFigurePanel() {
  if ($('#ov-figure') || !$('#ov-layers')) return;
  const box = document.createElement('div');
  box.id = 'ov-figure';
  box.className = 'ov-figure';
  box.innerHTML = `
    <b>Figure</b>
    <p class="step-doc">Optional title, legend and extras for export. Guides and markers stay off until you add them.</p>
    <label>Title <input type="text" id="ov-fig-title" maxlength="160" placeholder="optional"></label>
    <label>Subtitle <input type="text" id="ov-fig-sub" maxlength="240" placeholder="optional"></label>
    <label class="check-inline"><input type="checkbox" id="ov-fig-legend"> Show legend</label>
    <label>Legend title <input type="text" id="ov-fig-legend-title" maxlength="80" value="Layers"></label>
    <details class="ov-extras">
      <summary>Optional extras: guide lines and markers</summary>
      <div class="row" style="margin-top:8px">
        <button class="sm" id="ov-add-guide-h" type="button">Add horizontal guide</button>
        <button class="sm" id="ov-add-guide-v" type="button">Add vertical guide</button>
        <button class="sm" id="ov-place-guide" type="button">Place guide by click</button>
      </div>
      <div id="ov-guide-list"></div>
      <div class="row" style="margin-top:8px">
        <button class="sm" id="ov-add-marker" type="button">Add marker</button>
        <button class="sm" id="ov-place-marker" type="button">Place marker by click</button>
      </div>
      <div id="ov-marker-list"></div>
      <details class="ov-staff-preset">
        <summary>Staff-style guide preset</summary>
        <p class="step-doc">Adds five labelled horizontal guides (F5–E4). This is one optional preset, not part of a normal export.</p>
        <button class="sm" id="ov-staff-preset" type="button">Add staff-style guides</button>
      </details>
    </details>`;
  const presets = $('.ov-presets');
  if (presets) presets.parentNode.insertBefore(box, presets);
  else $('#ov-layers').after(box);

  const saveFig = () => { ovSaveCurrent(); ovDraw(); };
  $('#ov-fig-title').oninput = (e) => { ov.figure.title = e.target.value; saveFig(); };
  $('#ov-fig-sub').oninput = (e) => { ov.figure.subtitle = e.target.value; saveFig(); };
  $('#ov-fig-legend').onchange = (e) => { ov.figure.showLegend = e.target.checked; saveFig(); };
  $('#ov-fig-legend-title').oninput = (e) => { ov.figure.legendTitle = e.target.value; saveFig(); };
  $('#ov-add-guide-h').onclick = () => {
    const b = ovLayerBounds(ovVisibleLayers());
    ov.figure.guides.push(ovSanitizeGuide({ axis: 'h', pos: Math.round((b.minY + b.maxY) / 2), label: '', color: '#3d6cb3' }));
    ovRenderGuideList(); saveFig();
  };
  $('#ov-add-guide-v').onclick = () => {
    const b = ovLayerBounds(ovVisibleLayers());
    ov.figure.guides.push(ovSanitizeGuide({ axis: 'v', pos: Math.round((b.minX + b.maxX) / 2), label: '', color: '#3d6cb3' }));
    ovRenderGuideList(); saveFig();
  };
  $('#ov-place-guide').onclick = () => { ov.placeMode = 'guide-h'; toast('Click the overlay to place a horizontal guide.'); };
  $('#ov-add-marker').onclick = () => {
    const b = ovLayerBounds(ovVisibleLayers());
    const l = ov.layers[ov.selected];
    ov.figure.markers.push(ovSanitizeMarker({
      x: Math.round((b.minX + b.maxX) / 2), y: Math.round((b.minY + b.maxY) / 2),
      color: (l && l.tint) || '#c0392b', label: '',
    }));
    ovRenderMarkerList(); saveFig();
  };
  $('#ov-place-marker').onclick = () => { ov.placeMode = 'marker'; toast('Click the overlay to place a marker.'); };
  $('#ov-staff-preset').onclick = ovAddStaffGuides;
  ovExportRefreshFigure();
}

function ovMountExportButton() {
  if ($('#ov-export-img')) return;
  const head = $('.panel-head .row');
  if (!head) return;
  const btn = document.createElement('button');
  btn.className = 'sm primary';
  btn.id = 'ov-export-img';
  btn.type = 'button';
  btn.textContent = 'Export image';
  head.appendChild(btn);
  btn.onclick = () => ovOpenExportDialog();
}

function ovDrawFigureOverlay() {
  const c = ov.canvas;
  if (!c || !c.isConnected) return;
  const fig = ov.figure;
  if (!fig) return;
  if ((!fig.guides.length || !fig.showGuides) && (!fig.markers.length || !fig.showMarkers) && !ov.placeMode) return;
  const g = c.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  g.save();
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const map = (wx, wy) => [wx * ov.zoom + ov.panX, wy * ov.zoom + ov.panY];
  const bounds = ovLayerBounds(ovVisibleLayers());
  if (fig.showGuides) ovDrawGuides(g, map, ov.zoom, bounds);
  if (fig.showMarkers) ovDrawMarkers(g, map, Math.max(ov.zoom, 0.35));
  if (ov.placeMode) {
    g.fillStyle = 'rgba(46,204,113,0.9)';
    g.font = '12px sans-serif';
    g.fillText(ov.placeMode === 'marker' ? 'Click to place a marker' : 'Click to place a guide', 10, 18);
  }
  g.restore();
}

function ovBindPlaceClicks() {
  const c = ov.canvas;
  if (!c || c._ovPlaceBound) return;
  c._ovPlaceBound = true;
  c.addEventListener('pointerdown', (e) => {
    if (!ov.placeMode) return;
    const r = c.getBoundingClientRect();
    const [wx, wy] = ovCanvasToWorld(e.clientX - r.left, e.clientY - r.top);
    if (ov.placeMode === 'marker') {
      const l = ov.layers[ov.selected];
      ov.figure.markers.push(ovSanitizeMarker({
        x: Math.round(wx), y: Math.round(wy),
        color: (l && l.tint) || '#c0392b', label: '',
      }));
      ovRenderMarkerList();
    } else {
      ov.figure.guides.push(ovSanitizeGuide({
        axis: ov.placeMode === 'guide-v' ? 'v' : 'h',
        pos: Math.round(ov.placeMode === 'guide-v' ? wx : wy),
        label: '', color: '#3d6cb3',
      }));
      ovRenderGuideList();
    }
    ov.placeMode = null;
    ovSaveCurrent();
    ovDraw();
    e.preventDefault();
    e.stopPropagation();
  }, true);
}

const _ovExportOrigDraw = ovDraw;
ovDraw = function () {
  _ovExportOrigDraw();
  ovDrawFigureOverlay();
};

const _ovExportOrigRender = renderOverlayTab;
renderOverlayTab = async function () {
  await _ovExportOrigRender();
  ov.figure = ovSanitizeFigure(ov.figure);
  ovMountExportButton();
  ovMountFigurePanel();
  ovBindPlaceClicks();
  ovDraw();
};

if ($('#ov-canvas')) {
  ovMountExportButton();
  ovMountFigurePanel();
  ovBindPlaceClicks();
  ovDraw();
}

window.ovRenderExport = ovRenderExport;
window.ovDefaultFilename = ovDefaultFilename;
window.ovOpenExportDialog = ovOpenExportDialog;
