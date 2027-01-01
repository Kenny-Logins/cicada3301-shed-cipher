#!/usr/bin/env python3
"""Tests for overlay paper removal, ink recolouring, and transform JSON."""
import os
import sys
import unittest
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
REPO = BASE.parent
sys.path.insert(0, str(BASE))

from overlay_export import sanitize_layer, sanitize_overlay_state  # noqa: E402
from overlay_layers import (  # noqa: E402
    apply_layer_look,
    apply_pixel,
    classify_ink,
    extra_layer_fields,
    layer_to_world,
    palette_for_index,
    paper_matte_alpha,
    world_to_layer,
)

IMAGE_URL = 'https://raw.githubusercontent.com/scream314/cicada3301/master/assets/2014/liber-primus-complete/{}'


def _image_path(name):
    candidates = []
    if os.environ.get('LPKNIFE_IMAGES'):
        candidates.append(Path(os.environ['LPKNIFE_IMAGES']) / name)
    candidates.append(REPO / 'images' / 'liber-primus-complete' / name)
    candidates.append(REPO.parent / 'images' / 'scream314' / 'assets' / '2014' / 'liber-primus-complete' / name)
    for path in candidates:
        if path.is_file():
            return path
    dest_dir = REPO / 'images' / 'liber-primus-complete'
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / name
    data = urllib.request.urlopen(IMAGE_URL.format(name), timeout=60).read()
    dest.write_bytes(data)
    return dest


def _load(name):
    from PIL import Image
    return Image.open(_image_path(name)).convert('RGB')


class OverlayLookTest(unittest.TestCase):
    def test_paper_matte_clears_white_and_keeps_ink(self):
        self.assertEqual(paper_matte_alpha(255, 255, 255), 0.0)
        self.assertEqual(paper_matte_alpha(244, 244, 244), 0.0)
        self.assertGreater(paper_matte_alpha(20, 20, 20), 0.95)
        edge = paper_matte_alpha(170, 170, 170)
        self.assertGreater(edge, 0.05)
        self.assertLess(edge, 0.95)

    def test_red_ink_is_kept_and_classified(self):
        self.assertGreater(paper_matte_alpha(185, 5, 6), 0.9)
        self.assertEqual(classify_ink(185, 5, 6), 'red')
        self.assertEqual(classify_ink(10, 10, 10), 'black')
        self.assertEqual(classify_ink(255, 255, 255), 'paper')

    def test_recolor_maps_black_and_red_separately(self):
        layer = {
            'removeBg': True, 'colorMode': 'recolor',
            'blackInk': '#196f3d', 'redInk': '#7dcea0',
            'bgThreshold': 188, 'bgSoftness': 36,
        }
        paper = apply_pixel(250, 250, 250, 255, layer)
        black = apply_pixel(8, 8, 8, 255, layer)
        red = apply_pixel(185, 5, 6, 255, layer)
        self.assertEqual(paper[3], 0)
        self.assertEqual(black[:3], (0x19, 0x6f, 0x3d))
        self.assertGreater(black[3], 240)
        self.assertEqual(red[:3], (0x7d, 0xce, 0xa0))
        self.assertGreater(red[3], 240)

    def test_recolor_without_paper_removal_leaves_paper_alone(self):
        layer = {
            'removeBg': False, 'colorMode': 'recolor',
            'blackInk': '#196f3d', 'redInk': '#7dcea0',
            'bgThreshold': 188, 'bgSoftness': 36,
        }
        paper = apply_pixel(250, 250, 250, 255, layer)
        black = apply_pixel(8, 8, 8, 255, layer)
        self.assertEqual(paper, (250, 250, 250, 255))
        self.assertEqual(black[:3], (0x19, 0x6f, 0x3d))

    def test_original_colors_keep_rgb_after_paper_removal(self):
        layer = {'removeBg': True, 'colorMode': 'original', 'bgThreshold': 188, 'bgSoftness': 36}
        black = apply_pixel(12, 11, 10, 255, layer)
        self.assertEqual(black[:3], (12, 11, 10))
        self.assertGreater(black[3], 240)
        self.assertEqual(apply_pixel(255, 255, 255, 255, layer)[3], 0)

    def test_background_removal_on_sample_lp_page(self):
        image = _load('38.jpg')  # master 37, unsolved
        out = apply_layer_look(image, {
            'removeBg': True, 'colorMode': 'original',
            'bgThreshold': 188, 'bgSoftness': 36,
        })
        pix = out.load()
        w, h = out.size
        paper = pix[20, 20]
        self.assertEqual(paper[3], 0, 'corner paper should be fully transparent')
        # Find a dark ink pixel and a mid-tone edge if present.
        ink = None
        edge = None
        src = image.load()
        for y in range(200, h - 200, 7):
            for x in range(200, w - 200, 7):
                r, g, b = src[x, y]
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                if ink is None and lum < 40:
                    ink = pix[x, y]
                if edge is None and 150 <= lum <= 180:
                    edge = pix[x, y]
                if ink and edge:
                    break
            if ink and edge:
                break
        self.assertIsNotNone(ink, 'sample page should contain dark ink')
        self.assertGreater(ink[3], 200)
        if edge is not None:
            self.assertGreater(edge[3], 0)
            self.assertLess(edge[3], 255)

    def test_offwhite_paper_on_sample_lp_page_can_be_cleared(self):
        image = _load('49.jpg')  # master 48, unsolved; has some off-white paper
        out = apply_layer_look(image, {
            'removeBg': True, 'colorMode': 'recolor',
            'blackInk': '#1b4f72', 'redInk': '#5dade2',
            'bgThreshold': 188, 'bgSoftness': 36,
        })
        src = image.load()
        pix = out.load()
        cleared = 0
        kept_offwhite = 0
        recolored = 0
        w, h = image.size
        for y in range(0, h, 11):
            for x in range(0, w, 11):
                r, g, b = src[x, y]
                lum = 0.299 * r + 0.587 * g + 0.114 * b
                if 200 <= lum <= 245:
                    if pix[x, y][3] == 0:
                        cleared += 1
                    else:
                        kept_offwhite += 1
                if lum < 40 and pix[x, y][3] > 200:
                    self.assertEqual(pix[x, y][:3], (0x1b, 0x4f, 0x72))
                    recolored += 1
        self.assertGreater(cleared, 20)
        self.assertGreater(recolored, 20)
        self.assertLess(kept_offwhite, cleared)

    def test_red_header_recolor_on_sample_lp_page(self):
        image = _load('50.jpg')  # master 49, unsolved; has red accents
        out = apply_layer_look(image, {
            'removeBg': True, 'colorMode': 'recolor',
            'blackInk': '#6c3483', 'redInk': '#c39bd3',
            'bgThreshold': 188, 'bgSoftness': 36,
        })
        src = image.load()
        pix = out.load()
        found = 0
        w, h = image.size
        for y in range(0, h, 5):
            for x in range(0, w, 5):
                r, g, b = src[x, y]
                if r >= 70 and (r - g) >= 28 and (r - b) >= 28 and g < 150:
                    self.assertEqual(pix[x, y][:3], (0xc3, 0x9b, 0xd3))
                    self.assertGreater(pix[x, y][3], 180)
                    found += 1
                    if found >= 12:
                        break
            if found >= 12:
                break
        self.assertGreaterEqual(found, 12)


class OverlayTransformJsonTest(unittest.TestCase):
    def test_old_offset_only_files_stay_compatible(self):
        layer = sanitize_layer({'image': 66, 'dx': -762, 'dy': 564})
        self.assertEqual(layer['dx'], -762)
        self.assertEqual(layer['dy'], 564)
        self.assertEqual(layer['scale'], 1.0)
        self.assertEqual(layer['scaleX'], 1.0)
        self.assertEqual(layer['scaleY'], 1.0)
        self.assertFalse(layer['nonUniform'])
        self.assertFalse(layer['removeBg'])
        self.assertFalse(layer['useTransparent'])
        self.assertEqual(layer['colorMode'], 'original')
        self.assertFalse(layer['locked'])
        world = layer_to_world(layer, 0, 0)
        self.assertAlmostEqual(world[0], -762)
        self.assertAlmostEqual(world[1], 564)

    def test_xy_aliases_and_nonuniform_scale_round_trip(self):
        raw = {
            'image': 49, 'x': 12.5, 'y': -8, 'rotation': 15,
            'nonUniform': True, 'scaleX': 1.2, 'scaleY': 0.8,
            'locked': True, 'removeBg': True, 'colorMode': 'recolor',
            'blackInk': '196F3D', 'redInk': '#7DCEA0',
            'bgThreshold': 200, 'bgSoftness': 20,
        }
        layer = sanitize_layer(raw)
        self.assertEqual(layer['dx'], 12.5)
        self.assertEqual(layer['dy'], -8)
        self.assertEqual(layer['scaleX'], 1.2)
        self.assertEqual(layer['scaleY'], 0.8)
        self.assertTrue(layer['nonUniform'])
        self.assertTrue(layer['locked'])
        self.assertTrue(layer['removeBg'])
        self.assertEqual(layer['blackInk'], '#196f3d')
        self.assertEqual(layer['redInk'], '#7dcea0')
        sx, sy = 100, 200
        wx, wy = layer_to_world(layer, sx, sy)
        back = world_to_layer(layer, wx, wy)
        self.assertAlmostEqual(back[0], sx, places=6)
        self.assertAlmostEqual(back[1], sy, places=6)
        again = sanitize_overlay_state({'layers': [layer]})
        self.assertEqual(again['layers'][0]['scaleX'], 1.2)
        self.assertEqual(again['layers'][0]['bgThreshold'], 200)

    def test_palette_gives_distinct_layer_colors(self):
        a = palette_for_index(0)
        b = palette_for_index(1)
        self.assertNotEqual(a['black'], b['black'])
        self.assertNotEqual(a['red'], b['red'])
        self.assertEqual(palette_for_index(0), palette_for_index(8))

    def test_new_defaults_can_be_requested(self):
        extra = extra_layer_fields({}, defaults_for_new=True)
        self.assertTrue(extra['removeBg'])
        self.assertEqual(extra['colorMode'], 'recolor')
        self.assertTrue(extra['blackInk'].startswith('#'))


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f'{result.testsRun - len(result.failures) - len(result.errors)}/{result.testsRun} passed')
    sys.exit(0 if result.wasSuccessful() else 1)
