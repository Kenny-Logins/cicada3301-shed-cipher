/* LPKnife Workbench — Page Overlay paper matte, ink colours, and transform helpers.
   Loaded after step1.js. Algorithms match workbench/overlay_layers.py. */

const OV_BG_THRESHOLD = 188;
const OV_BG_SOFTNESS = 36;
const OV_COLOR_MODES = ['original', 'recolor'];
const OV_INK_PALETTE = [
  { black: '#1b4f72', red: '#5dade2' },
  { black: '#196f3d', red: '#7dcea0' },
  { black: '#6c3483', red: '#c39bd3' },
  { black: '#b9770e', red: '#f5b041' },
  { black: '#922b21', red: '#f1948a' },
  { black: '#0e6655', red: '#76d7c4' },
  { black: '#1a5276', red: '#85c1e9' },
  { black: '#7b241c', red: '#e6b0aa' },
];

function ovPalette(i) {
  return OV_INK_PALETTE[((i % OV_INK_PALETTE.length) + OV_INK_PALETTE.length) % OV_INK_PALETTE.length];
}

function ovScaleX(l) {
  if (!l) return 1;
  if (l.nonUniform) return Math.max(0.01, ovNum(l.scaleX, l.scale || 1));
  return Math.max(0.01, ovNum(l.scale, 1));
}
function ovScaleY(l) {
  if (!l) return 1;
  if (l.nonUniform) return Math.max(0.01, ovNum(l.scaleY, l.scale || 1));
  return Math.max(0.01, ovNum(l.scale, 1));
}

function ovLuminance(r, g, b) { return 0.299 * r + 0.587 * g + 0.114 * b; }
function ovRedness(r, g, b) { return Math.max(0, r - Math.max(g, b)); }
function ovIsRedInk(r, g, b) {
  return r >= 70 && (r - g) >= 28 && (r - b) >= 28 && g < 150 && b < 150;
}
function ovSmoothstep(t) {
  t = Math.min(1, Math.max(0, t));
  return t * t * (3 - 2 * t);
}

function ovPaperMatteAlpha(r, g, b, threshold, softness) {
  threshold = Math.min(255, Math.max(1, ovNum(threshold, OV_BG_THRESHOLD)));
  softness = Math.min(120, Math.max(1, ovNum(softness, OV_BG_SOFTNESS)));
  const lum = ovLuminance(r, g, b);
  const lo = threshold - softness;
  let lumAlpha = 1;
  if (lum >= threshold) lumAlpha = 0;
  else if (lum > lo) lumAlpha = ovSmoothstep((threshold - lum) / softness);

  let redAlpha = 0;
  const chroma = ovRedness(r, g, b);
  if (chroma >= 16 && r >= 55) {
    redAlpha = ovSmoothstep((chroma - 16) / 48) * ovSmoothstep((Math.min(255, threshold + 24) - lum) / 40);
    if (ovIsRedInk(r, g, b) && lum < threshold) {
      redAlpha = Math.max(redAlpha, lumAlpha, lum <= lo ? 0.85 : lumAlpha);
    }
  }
  return Math.min(1, Math.max(0, Math.max(lumAlpha, redAlpha)));
}

function ovClassifyInk(r, g, b, threshold, softness) {
  const alpha = ovPaperMatteAlpha(r, g, b, threshold, softness);
  if (alpha <= 0.02) return 'paper';
  if (ovIsRedInk(r, g, b) || (ovRedness(r, g, b) >= 22 && r >= 70)) return 'red';
  return 'black';
}

function ovLayerNeedsLook(layer) {
  if (!layer) return false;
  if (layer.removeBg && !layer.useTransparent) return true;
  if (layer.useTransparent && layer.colorMode === 'recolor') return true;
  if (layer.colorMode === 'recolor') return true;
  if (layer.tintMode && layer.tintMode !== 'none' && layer.tint) return true;
  return false;
}

function ovLookCacheKey(layer, key, img) {
  return [
    key, img.naturalWidth + 'x' + img.naturalHeight,
    layer.removeBg ? 1 : 0, layer.useTransparent ? 1 : 0, layer.bgThreshold, layer.bgSoftness,
    layer.colorMode, layer.blackInk, layer.redInk,
    layer.tintMode, layer.tint,
  ].join('_');
}

function ovApplyLayerLook(img, layer) {
  const w = img.naturalWidth, h = img.naturalHeight;
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(img, 0, 0);

  if (layer.tintMode === 'multiply' && layer.tint) {
    g.globalCompositeOperation = 'multiply';
    g.fillStyle = layer.tint;
    g.fillRect(0, 0, w, h);
    g.globalCompositeOperation = 'destination-in';
    g.drawImage(img, 0, 0);
    if (!layer.removeBg && !layer.useTransparent && layer.colorMode !== 'recolor') return c;
  }

  const data = g.getImageData(0, 0, w, h);
  const p = data.data;
  const threshold = ovNum(layer.bgThreshold, OV_BG_THRESHOLD);
  const softness = ovNum(layer.bgSoftness, OV_BG_SOFTNESS);
  const black = ovHexRgb(layer.blackInk || '#000000');
  const red = ovHexRgb(layer.redInk || '#b40000');
  const legacyInk = layer.tintMode === 'ink' && layer.tint && layer.colorMode !== 'recolor';
  const tintRgb = legacyInk ? ovHexRgb(layer.tint) : null;
  const paper = 214;

  for (let i = 0; i < p.length; i += 4) {
    const r = p[i], gv = p[i + 1], b = p[i + 2];
    let inkAlpha = 1;
    if (layer.useTransparent) {
      if (p[i + 3] <= 0) continue;
    } else if (layer.removeBg || legacyInk) {
      if (legacyInk && !layer.removeBg) {
        const lum = ovLuminance(r, gv, b);
        inkAlpha = (paper - lum) / paper;
        if (inkAlpha < 0) inkAlpha = 0;
        else if (inkAlpha > 1) inkAlpha = 1;
        inkAlpha = Math.pow(inkAlpha, 0.9);
      } else {
        inkAlpha = ovPaperMatteAlpha(r, gv, b, threshold, softness);
      }
    }
    if (inkAlpha <= 0) {
      p[i + 3] = 0;
      continue;
    }
    if (legacyInk) {
      p[i] = tintRgb[0]; p[i + 1] = tintRgb[1]; p[i + 2] = tintRgb[2];
    } else if (layer.colorMode === 'recolor') {
      let kind;
      if (layer.useTransparent) {
        if (p[i + 3] < 8) kind = 'paper';
        else if (ovIsRedInk(r, gv, b) || (ovRedness(r, gv, b) >= 22 && r >= 70)) kind = 'red';
        else kind = 'black';
      } else if (layer.removeBg) kind = ovClassifyInk(r, gv, b, threshold, softness);
      else if (ovIsRedInk(r, gv, b) || (ovRedness(r, gv, b) >= 22 && r >= 70)) kind = 'red';
      else if (ovLuminance(r, gv, b) >= threshold) kind = 'paper';
      else kind = 'black';
      if (kind === 'red') { p[i] = red[0]; p[i + 1] = red[1]; p[i + 2] = red[2]; }
      else if (kind !== 'paper') { p[i] = black[0]; p[i + 1] = black[1]; p[i + 2] = black[2]; }
    }
    if (!layer.useTransparent) p[i + 3] = Math.round(p[i + 3] * inkAlpha);
  }
  g.putImageData(data, 0, 0);
  return c;
}

function ovHexRgb(hex) {
  const h = (typeof ovHex === 'function' ? ovHex(hex, '#000000') : '#000000').slice(1);
  const n = parseInt(h, 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

window.ovPalette = ovPalette;
window.ovScaleX = ovScaleX;
window.ovScaleY = ovScaleY;
window.ovPaperMatteAlpha = ovPaperMatteAlpha;
window.ovApplyLayerLook = ovApplyLayerLook;
window.ovLayerNeedsLook = ovLayerNeedsLook;
window.ovLookCacheKey = ovLookCacheKey;
window.OV_INK_PALETTE = OV_INK_PALETTE;
window.OV_BG_THRESHOLD = OV_BG_THRESHOLD;
window.OV_BG_SOFTNESS = OV_BG_SOFTNESS;
