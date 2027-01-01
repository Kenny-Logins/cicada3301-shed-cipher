"""Page Overlay layer looks and transforms.

Background removal, black/red ink recolouring, and transform helpers used by
the Workbench overlay JSON sanitiser and by tests. Overlay viewing is not
decryption, so the solved-page guard does not apply.
"""
from __future__ import annotations

import math

IMAGE_W, IMAGE_H = 2400, 3600

DEFAULT_BG_THRESHOLD = 188.0
DEFAULT_BG_SOFTNESS = 36.0
COLOR_MODES = ('original', 'recolor')

# Distinct black/red ink pairs. New overlay layers cycle through this palette.
INK_PALETTE = (
    {'black': '#1b4f72', 'red': '#5dade2'},
    {'black': '#196f3d', 'red': '#7dcea0'},
    {'black': '#6c3483', 'red': '#c39bd3'},
    {'black': '#b9770e', 'red': '#f5b041'},
    {'black': '#922b21', 'red': '#f1948a'},
    {'black': '#0e6655', 'red': '#76d7c4'},
    {'black': '#1a5276', 'red': '#85c1e9'},
    {'black': '#7b241c', 'red': '#e6b0aa'},
)


def _num(value, default=0.0):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return default
    return n if math.isfinite(n) else default


def _clamp(value, lo, hi):
    return min(hi, max(lo, value))


def palette_for_index(index):
    pair = INK_PALETTE[int(index) % len(INK_PALETTE)]
    return {'black': pair['black'], 'red': pair['red']}


def luminance(r, g, b):
    return 0.299 * r + 0.587 * g + 0.114 * b


def is_red_ink(r, g, b):
    """Liber Primus red headers and accents: strong red, weak green and blue."""
    return r >= 70 and (r - g) >= 28 and (r - b) >= 28 and g < 150 and b < 150


def redness(r, g, b):
    return max(0.0, r - max(g, b))


def smoothstep(t):
    t = _clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def paper_matte_alpha(r, g, b, threshold=DEFAULT_BG_THRESHOLD, softness=DEFAULT_BG_SOFTNESS):
    """Ink opacity in 0..1. Paper at or above the luminance threshold is 0.

    A softness band below the threshold keeps anti-aliased edges. Red ink and
    red/paper mixes stay visible even when their luminance sits in that band.
    """
    threshold = _clamp(_num(threshold, DEFAULT_BG_THRESHOLD), 1.0, 255.0)
    softness = _clamp(_num(softness, DEFAULT_BG_SOFTNESS), 1.0, 120.0)
    lum = luminance(r, g, b)
    lo = threshold - softness
    if lum <= lo:
        lum_alpha = 1.0
    elif lum >= threshold:
        lum_alpha = 0.0
    else:
        lum_alpha = smoothstep((threshold - lum) / softness)

    red_alpha = 0.0
    chroma = redness(r, g, b)
    if chroma >= 16 and r >= 55:
        # Fade with both redness and remaining distance from white.
        red_alpha = smoothstep((chroma - 16.0) / 48.0) * smoothstep((min(255.0, threshold + 24.0) - lum) / 40.0)
        if is_red_ink(r, g, b) and lum < threshold:
            red_alpha = max(red_alpha, lum_alpha, 0.85 if lum <= lo else lum_alpha)
    return _clamp(max(lum_alpha, red_alpha), 0.0, 1.0)


def classify_ink(r, g, b, threshold=DEFAULT_BG_THRESHOLD, softness=DEFAULT_BG_SOFTNESS):
    alpha = paper_matte_alpha(r, g, b, threshold, softness)
    if alpha <= 0.02:
        return 'paper'
    if is_red_ink(r, g, b) or (redness(r, g, b) >= 22 and r >= 70):
        return 'red'
    return 'black'


def _normalize_hex(value, default=''):
    if not isinstance(value, str):
        return default
    text = value.strip()
    if len(text) == 6 and all(c in '0123456789abcdefABCDEF' for c in text):
        return '#' + text.lower()
    if len(text) == 7 and text.startswith('#') and all(c in '0123456789abcdefABCDEF' for c in text[1:]):
        return text.lower()
    return default


def hex_rgb(value, default=(0, 0, 0)):
    if not isinstance(value, str):
        return default
    text = value.strip().lstrip('#')
    if len(text) != 6:
        return default
    try:
        n = int(text, 16)
    except ValueError:
        return default
    return ((n >> 16) & 255, (n >> 8) & 255, n & 255)


def apply_pixel(r, g, b, a, layer):
    """Return (r, g, b, a) after optional paper removal and ink recolouring."""
    layer = layer or {}
    remove_bg = bool(layer.get('removeBg')) and not bool(layer.get('useTransparent'))
    use_transparent = bool(layer.get('useTransparent'))
    color_mode = layer.get('colorMode') if layer.get('colorMode') in COLOR_MODES else 'original'
    threshold = layer.get('bgThreshold', DEFAULT_BG_THRESHOLD)
    softness = layer.get('bgSoftness', DEFAULT_BG_SOFTNESS)
    src_a = _clamp(_num(a, 255.0), 0.0, 255.0)

    ink_alpha = 1.0
    if use_transparent:
        if src_a <= 0:
            return (r, g, b, 0)
    elif remove_bg:
        ink_alpha = paper_matte_alpha(r, g, b, threshold, softness)
        if ink_alpha <= 0.0:
            return (r, g, b, 0)

    out_r, out_g, out_b = r, g, b
    if color_mode == 'recolor':
        if use_transparent:
            if src_a < 8:
                kind = 'paper'
            elif is_red_ink(r, g, b) or (redness(r, g, b) >= 22 and r >= 70):
                kind = 'red'
            else:
                kind = 'black'
        elif remove_bg:
            kind = classify_ink(r, g, b, threshold, softness)
        elif is_red_ink(r, g, b) or (redness(r, g, b) >= 22 and r >= 70):
            kind = 'red'
        elif luminance(r, g, b) >= _num(threshold, DEFAULT_BG_THRESHOLD):
            kind = 'paper'
        else:
            kind = 'black'
        target = hex_rgb(layer.get('redInk' if kind == 'red' else 'blackInk'), (0, 0, 0))
        # Recolour ink only. Paper stays the original colour unless it was removed.
        if kind != 'paper':
            out_r, out_g, out_b = target

    out_a = int(round(src_a * ink_alpha))
    return (int(out_r), int(out_g), int(out_b), out_a)


def apply_layer_look(image, layer):
    """Apply paper removal and ink colours to a PIL image. Returns RGBA."""
    from PIL import Image
    import numpy as np

    rgba = image.convert('RGBA')
    arr = np.array(rgba, dtype=np.uint8, copy=True)
    layer = layer or {}
    use_transparent = bool(layer.get('useTransparent'))
    remove_bg = bool(layer.get('removeBg')) and not use_transparent
    color_mode = layer.get('colorMode') if layer.get('colorMode') in COLOR_MODES else 'original'
    if not remove_bg and color_mode != 'recolor':
        return Image.fromarray(arr, 'RGBA')

    threshold = layer.get('bgThreshold', DEFAULT_BG_THRESHOLD)
    softness = layer.get('bgSoftness', DEFAULT_BG_SOFTNESS)
    black = hex_rgb(layer.get('blackInk'), (0, 0, 0))
    red = hex_rgb(layer.get('redInk'), (180, 0, 0))

    rgb = arr[:, :, :3].astype(np.float32)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    chroma = np.maximum(0.0, r - np.maximum(g, b))
    red_mask = (r >= 70) & ((r - g) >= 28) & ((r - b) >= 28) & (g < 150) & (b < 150)
    red_mask = red_mask | ((chroma >= 22) & (r >= 70))

    if remove_bg:
        thr = float(_clamp(_num(threshold, DEFAULT_BG_THRESHOLD), 1.0, 255.0))
        soft = float(_clamp(_num(softness, DEFAULT_BG_SOFTNESS), 1.0, 120.0))
        lo = thr - soft
        lum_alpha = np.ones_like(lum, dtype=np.float32)
        lum_alpha[lum >= thr] = 0.0
        band = (lum > lo) & (lum < thr)
        t = np.zeros_like(lum, dtype=np.float32)
        t[band] = (thr - lum[band]) / soft
        lum_alpha[band] = t[band] * t[band] * (3.0 - 2.0 * t[band])

        red_alpha = np.zeros_like(lum, dtype=np.float32)
        red_cand = (chroma >= 16) & (r >= 55)
        if np.any(red_cand):
            t_red = np.clip((chroma - 16.0) / 48.0, 0.0, 1.0)
            t_red = t_red * t_red * (3.0 - 2.0 * t_red)
            t_lum = np.clip((min(255.0, thr + 24.0) - lum) / 40.0, 0.0, 1.0)
            t_lum = t_lum * t_lum * (3.0 - 2.0 * t_lum)
            red_alpha[red_cand] = t_red[red_cand] * t_lum[red_cand]
            strong = red_mask & (lum < thr)
            red_alpha[strong] = np.maximum(red_alpha[strong], lum_alpha[strong])
            strong_solid = strong & (lum <= lo)
            red_alpha[strong_solid] = np.maximum(red_alpha[strong_solid], 0.85)
        ink_alpha = np.clip(np.maximum(lum_alpha, red_alpha), 0.0, 1.0)
        arr[:, :, 3] = np.clip(np.round(arr[:, :, 3].astype(np.float32) * ink_alpha), 0, 255).astype(np.uint8)
    else:
        ink_alpha = np.ones_like(lum, dtype=np.float32)

    if color_mode == 'recolor':
        if use_transparent:
            paper = arr[:, :, 3] < 8
        elif remove_bg:
            paper = ink_alpha <= 0.02
        else:
            thr = float(_clamp(_num(threshold, DEFAULT_BG_THRESHOLD), 1.0, 255.0))
            paper = (lum >= thr) & ~red_mask
        use_red = red_mask & ~paper
        use_black = ~red_mask & ~paper
        arr[:, :, 0][use_black] = black[0]
        arr[:, :, 1][use_black] = black[1]
        arr[:, :, 2][use_black] = black[2]
        arr[:, :, 0][use_red] = red[0]
        arr[:, :, 1][use_red] = red[1]
        arr[:, :, 2][use_red] = red[2]

    return Image.fromarray(arr, 'RGBA')


def layer_scales(layer):
    layer = layer or {}
    scale = max(0.01, _num(layer.get('scale'), 1.0))
    scale_x = max(0.01, _num(layer.get('scaleX'), scale))
    scale_y = max(0.01, _num(layer.get('scaleY'), scale))
    if not layer.get('nonUniform'):
        # Uniform mode keeps one scale. Old files only have `scale`.
        if 'scaleX' not in layer and 'scaleY' not in layer:
            scale_x = scale_y = scale
        elif abs(scale_x - scale_y) < 1e-9:
            scale = scale_x
        else:
            scale_x = scale_y = scale
    return scale, scale_x, scale_y


def layer_to_world(layer, sx, sy, width=IMAGE_W, height=IMAGE_H):
    layer = layer or {}
    _, scale_x, scale_y = layer_scales(layer)
    cx, cy = width / 2.0, height / 2.0
    x = (sx - cx) * (-1 if layer.get('flipH') else 1) * scale_x
    y = (sy - cy) * (-1 if layer.get('flipV') else 1) * scale_y
    angle = _num(layer.get('rotation'), 0.0) * math.pi / 180.0
    rx = x * math.cos(angle) - y * math.sin(angle)
    ry = x * math.sin(angle) + y * math.cos(angle)
    dx = layer.get('dx')
    dy = layer.get('dy')
    if dx is None:
        dx = layer.get('x', 0.0)
    if dy is None:
        dy = layer.get('y', 0.0)
    return [rx + cx + _num(dx, 0.0), ry + cy + _num(dy, 0.0)]


def world_to_layer(layer, wx, wy, width=IMAGE_W, height=IMAGE_H):
    layer = layer or {}
    _, scale_x, scale_y = layer_scales(layer)
    cx, cy = width / 2.0, height / 2.0
    dx = layer.get('dx')
    dy = layer.get('dy')
    if dx is None:
        dx = layer.get('x', 0.0)
    if dy is None:
        dy = layer.get('y', 0.0)
    x = wx - cx - _num(dx, 0.0)
    y = wy - cy - _num(dy, 0.0)
    angle = -_num(layer.get('rotation'), 0.0) * math.pi / 180.0
    rx = x * math.cos(angle) - y * math.sin(angle)
    ry = x * math.sin(angle) + y * math.cos(angle)
    rx = rx / scale_x * (-1 if layer.get('flipH') else 1)
    ry = ry / scale_y * (-1 if layer.get('flipV') else 1)
    return [rx + cx, ry + cy]


def extra_layer_fields(layer, defaults_for_new=False):
    """Sanitised look/transform fields. Missing keys keep old overlay files looking the same."""
    layer = layer if isinstance(layer, dict) else {}
    scale = max(0.01, _num(layer.get('scale'), 1.0))
    has_xy_scale = 'scaleX' in layer or 'scaleY' in layer
    non_uniform = bool(layer.get('nonUniform')) if 'nonUniform' in layer else (
        has_xy_scale and abs(_num(layer.get('scaleX'), scale) - _num(layer.get('scaleY'), scale)) > 1e-9
    )
    if non_uniform:
        scale_x = max(0.01, _num(layer.get('scaleX'), scale))
        scale_y = max(0.01, _num(layer.get('scaleY'), scale))
    else:
        scale_x = scale_y = scale
        if has_xy_scale and 'scale' not in layer:
            scale = max(0.01, _num(layer.get('scaleX', layer.get('scaleY')), 1.0))
            scale_x = scale_y = scale

    dx = layer.get('dx')
    dy = layer.get('dy')
    if dx is None:
        dx = layer.get('x', 0.0)
    if dy is None:
        dy = layer.get('y', 0.0)

    if 'removeBg' in layer:
        remove_bg = bool(layer.get('removeBg'))
    else:
        remove_bg = bool(defaults_for_new)

    color_mode = layer.get('colorMode') if layer.get('colorMode') in COLOR_MODES else (
        'recolor' if defaults_for_new else 'original'
    )
    pal = palette_for_index(0)
    black = _normalize_hex(layer.get('blackInk'), pal['black'] if defaults_for_new or color_mode == 'recolor' else '')
    red = _normalize_hex(layer.get('redInk'), pal['red'] if defaults_for_new or color_mode == 'recolor' else '')
    if color_mode == 'recolor' and not black:
        black = pal['black']
    if color_mode == 'recolor' and not red:
        red = pal['red']

    return {
        'locked': bool(layer.get('locked')),
        'scale': scale,
        'scaleX': scale_x,
        'scaleY': scale_y,
        'nonUniform': non_uniform,
        'dx': _num(dx, 0.0),
        'dy': _num(dy, 0.0),
        'removeBg': remove_bg,
        'useTransparent': bool(layer.get('useTransparent')),
        'bgThreshold': _clamp(_num(layer.get('bgThreshold'), DEFAULT_BG_THRESHOLD), 1.0, 255.0),
        'bgSoftness': _clamp(_num(layer.get('bgSoftness'), DEFAULT_BG_SOFTNESS), 1.0, 120.0),
        'colorMode': color_mode,
        'blackInk': black,
        'redInk': red,
    }
