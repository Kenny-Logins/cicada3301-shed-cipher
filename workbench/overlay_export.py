"""Helpers for Page Overlay image export: filenames, canvas limits, and state sanitising.

The Workbench draws the export in the browser from the source page images. These
functions keep filenames, size clamps and saved overlay JSON consistent and testable.
Overlay viewing and export are not decryption, so the solved-page guard does not apply.
"""
from __future__ import annotations

import math
import re

from overlay_layers import extra_layer_fields

IMAGE_MIN, IMAGE_MAX = 0, 74
HEX_COLOR = re.compile(r'^#?[0-9A-Fa-f]{6}$')
TINT_MODES = ('none', 'ink', 'multiply')
BACKGROUNDS = ('white', 'gray', 'black', 'transparent', 'custom')
CROPS = ('content', 'full')
BLENDS = ('normal', 'multiply', 'difference', 'screen')

# Conservative browser canvas limits. Phones are often nearer 4096 on a side.
DEFAULT_MAX_SIDE = 8192
DEFAULT_MAX_PIXELS = 32_000_000
PHONE_MAX_SIDE = 4096
PHONE_MAX_PIXELS = 16_000_000


def _num(value, default=0.0):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    return n if math.isfinite(n) else default


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def clamp_image(value):
    return min(IMAGE_MAX, max(IMAGE_MIN, _int(value, 0)))


def normalize_hex(value, default=''):
    if not isinstance(value, str):
        return default
    text = value.strip()
    if not HEX_COLOR.fullmatch(text):
        return default
    if not text.startswith('#'):
        text = '#' + text
    return text.lower()


def overlay_page_numbers(layers):
    """Unique image numbers from visible layers, in first-seen order."""
    seen = []
    for layer in layers or []:
        if not isinstance(layer, dict):
            continue
        if layer.get('visible') is False:
            continue
        image = clamp_image(layer.get('image', 0))
        if image not in seen:
            seen.append(image)
    return seen


def overlay_export_filename(layers, ext='png'):
    pages = overlay_page_numbers(layers)
    suffix = (ext or 'png').lstrip('.').lower() or 'png'
    if not pages:
        return f'lpknife_overlay.{suffix}'
    joined = '-'.join(f'{n:02d}' for n in pages)
    return f'lpknife_overlay_img{joined}.{suffix}'


def canvas_limits(phone=False, max_side=None, max_pixels=None):
    side = PHONE_MAX_SIDE if phone else DEFAULT_MAX_SIDE
    pixels = PHONE_MAX_PIXELS if phone else DEFAULT_MAX_PIXELS
    if max_side is not None:
        side = max(1, _int(max_side, side))
    if max_pixels is not None:
        pixels = max(1, _int(max_pixels, pixels))
    return {'max_side': side, 'max_pixels': pixels}


def _clamp(value, lo, hi):
    return min(hi, max(lo, value))


def export_text_sizes(width):
    """Readable export text sizes, scaled from the output image width."""
    w = max(1.0, _num(width, 1.0))
    return {
        'title': _clamp(w * 0.022, 28.0, 84.0),
        'subtitle': _clamp(w * 0.014, 18.0, 52.0),
        'legend_title': _clamp(w * 0.0145, 20.0, 48.0),
        'legend': _clamp(w * 0.013, 18.0, 44.0),
        'label': _clamp(w * 0.012, 16.0, 40.0),
        'pad': _clamp(w * 0.020, 40.0, 88.0),
        'legend_pad': _clamp(w * 0.012, 18.0, 36.0),
        'legend_gap': _clamp(w * 0.018, 32.0, 72.0),
        'swatch': _clamp(w * 0.011, 18.0, 34.0),
        'row_gap': _clamp(w * 0.006, 8.0, 18.0),
    }


def plan_canvas_size(width, height, scale=1.0, phone=False, max_side=None, max_pixels=None):
    """Return the output size after applying scale and browser canvas limits."""
    limits = canvas_limits(phone=phone, max_side=max_side, max_pixels=max_pixels)
    src_w = max(1.0, _num(width, 1.0))
    src_h = max(1.0, _num(height, 1.0))
    wanted = max(0.05, _num(scale, 1.0))
    out_w = src_w * wanted
    out_h = src_h * wanted
    clamp_scale = 1.0
    if out_w > limits['max_side']:
        clamp_scale = min(clamp_scale, limits['max_side'] / out_w)
    if out_h > limits['max_side']:
        clamp_scale = min(clamp_scale, limits['max_side'] / out_h)
    pixels = out_w * out_h
    if pixels > limits['max_pixels']:
        clamp_scale = min(clamp_scale, math.sqrt(limits['max_pixels'] / pixels))
    final_scale = wanted * clamp_scale
    final_w = max(1, int(math.floor(src_w * final_scale)))
    final_h = max(1, int(math.floor(src_h * final_scale)))
    clamped = clamp_scale < 0.999
    warning = None
    if clamped:
        warning = (
            f'Output clamped to {final_w}×{final_h} px '
            f'(limit {limits["max_side"]} px per side, {limits["max_pixels"]} pixels).'
        )
    return {
        'width': final_w,
        'height': final_h,
        'requested_scale': wanted,
        'scale': final_scale,
        'clamped': clamped,
        'warning': warning,
        'limits': limits,
    }


def sanitize_layer(layer):
    layer = layer if isinstance(layer, dict) else {}
    blend = layer.get('blend') if layer.get('blend') in BLENDS else 'normal'
    tint_mode = layer.get('tintMode') if layer.get('tintMode') in TINT_MODES else 'none'
    tint = normalize_hex(layer.get('tint'), '')
    if tint_mode != 'none' and not tint:
        tint_mode = 'none'
    label = str(layer.get('label') or '')[:80]
    extra = extra_layer_fields(layer, defaults_for_new=False)
    return {
        'image': clamp_image(layer.get('image', 0)),
        'visible': layer.get('visible') is not False,
        'opacity': min(1.0, max(0.0, _num(layer.get('opacity'), 1.0))),
        'rotation': _num(layer.get('rotation'), 0.0),
        'flipH': bool(layer.get('flipH')),
        'flipV': bool(layer.get('flipV')),
        'scale': extra['scale'],
        'scaleX': extra['scaleX'],
        'scaleY': extra['scaleY'],
        'nonUniform': extra['nonUniform'],
        'dx': extra['dx'],
        'dy': extra['dy'],
        'locked': extra['locked'],
        'blend': blend,
        'tint': tint,
        'tintMode': tint_mode,
        'removeBg': extra['removeBg'],
        'useTransparent': extra['useTransparent'],
        'bgThreshold': extra['bgThreshold'],
        'bgSoftness': extra['bgSoftness'],
        'colorMode': extra['colorMode'],
        'blackInk': extra['blackInk'],
        'redInk': extra['redInk'],
        'label': label,
    }


def sanitize_guide(guide):
    guide = guide if isinstance(guide, dict) else {}
    axis = 'v' if guide.get('axis') == 'v' else 'h'
    return {
        'axis': axis,
        'pos': _num(guide.get('pos'), 0.0),
        'label': str(guide.get('label') or '')[:40],
        'color': normalize_hex(guide.get('color'), '#3d6cb3'),
        'width': min(20.0, max(0.5, _num(guide.get('width'), 2.0))),
    }


def sanitize_marker(marker):
    marker = marker if isinstance(marker, dict) else {}
    return {
        'x': _num(marker.get('x'), 0.0),
        'y': _num(marker.get('y'), 0.0),
        'color': normalize_hex(marker.get('color'), '#c0392b'),
        'label': str(marker.get('label') or '')[:80],
        'labelDx': _num(marker.get('labelDx'), 36.0),
        'labelDy': _num(marker.get('labelDy'), -28.0),
        'r': min(80.0, max(2.0, _num(marker.get('r'), 10.0))),
    }


def sanitize_figure(figure):
    figure = figure if isinstance(figure, dict) else {}
    guides = [sanitize_guide(g) for g in (figure.get('guides') or []) if isinstance(g, dict)]
    markers = [sanitize_marker(m) for m in (figure.get('markers') or []) if isinstance(m, dict)]
    return {
        'title': str(figure.get('title') or '')[:160],
        'subtitle': str(figure.get('subtitle') or '')[:240],
        'showTitle': figure.get('showTitle') is not False,
        'showLegend': bool(figure.get('showLegend')),
        'legendTitle': str(figure.get('legendTitle') or 'Layers')[:80],
        'showGuides': figure.get('showGuides') is not False,
        'showMarkers': figure.get('showMarkers') is not False,
        'guides': guides[:80],
        'markers': markers[:200],
    }


def sanitize_overlay_state(data):
    data = data if isinstance(data, dict) else {}
    raw_layers = data.get('layers') if isinstance(data.get('layers'), list) else []
    layers = [sanitize_layer(layer) for layer in raw_layers] or [sanitize_layer({'image': 49})]
    selected = min(max(0, _int(data.get('selected'), 0)), len(layers) - 1)
    background = data.get('background') if data.get('background') in ('white', 'gray', 'black') else 'white'
    return {
        'layers': layers,
        'selected': selected,
        'half': bool(data.get('half')),
        'background': background,
        'figure': sanitize_figure(data.get('figure')),
        'filename': overlay_export_filename(layers),
    }


def plan_overlay_export(payload):
    payload = payload if isinstance(payload, dict) else {}
    state = sanitize_overlay_state(payload.get('state') or payload)
    options = payload.get('options') if isinstance(payload.get('options'), dict) else {}
    crop = options.get('crop') if options.get('crop') in CROPS else 'content'
    background = options.get('background') if options.get('background') in BACKGROUNDS else 'white'
    scale = max(0.05, _num(options.get('scale'), 1.0))
    width = max(1.0, _num(options.get('width'), 2400.0))
    height = max(1.0, _num(options.get('height'), 3600.0))
    phone = bool(options.get('phone'))
    size = plan_canvas_size(
        width, height, scale,
        phone=phone,
        max_side=options.get('max_side'),
        max_pixels=options.get('max_pixels'),
    )
    filename = options.get('filename')
    if not isinstance(filename, str) or not filename.strip():
        filename = overlay_export_filename(state['layers'])
    else:
        filename = re.sub(r'[^A-Za-z0-9._-]+', '_', filename.strip())[:120]
        if not filename.lower().endswith('.png'):
            filename += '.png'
    return {
        'state': state,
        'filename': filename,
        'crop': crop,
        'background': background,
        'size': size,
        'text': export_text_sizes(size['width']),
        'solved_guard': False,
    }
