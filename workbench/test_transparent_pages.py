#!/usr/bin/env python3
"""Check the shipped transparent Liber Primus pages and overlay loading."""
import json
import os
import sys
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from PIL import Image

BASE = Path(__file__).resolve().parent
REPO = BASE.parent
PAGES = REPO / 'transparent_pages'
sys.path.insert(0, str(BASE))

from overlay_export import sanitize_layer  # noqa: E402
from overlay_layers import apply_layer_look, apply_pixel  # noqa: E402


class TransparentPageAssetTest(unittest.TestCase):
    def test_seventy_five_rgba_pngs_exist(self):
        files = sorted(PAGES.glob('*.png'))
        self.assertEqual(len(files), 75)
        self.assertEqual([p.name for p in files], [f'{i:02d}.png' for i in range(75)])
        for path in files:
            with Image.open(path) as im:
                self.assertEqual(im.mode, 'RGBA', path.name)
                self.assertEqual(im.size, (2400, 3600), path.name)
        with Image.open(PAGES / '38.png') as im:
            self.assertEqual(im.getpixel((20, 20))[3], 0)

    def test_premade_page_keeps_alpha_when_recoloured(self):
        with Image.open(PAGES / '50.png') as im:
            src = im.convert('RGBA')
        out = apply_layer_look(src, {
            'useTransparent': True, 'removeBg': False, 'colorMode': 'recolor',
            'blackInk': '#196f3d', 'redInk': '#7dcea0',
        })
        self.assertEqual(out.getpixel((20, 20))[3], 0)
        paper = apply_pixel(255, 255, 255, 0, {
            'useTransparent': True, 'colorMode': 'recolor',
            'blackInk': '#196f3d', 'redInk': '#7dcea0',
        })
        self.assertEqual(paper[3], 0)
        ink = apply_pixel(10, 10, 10, 255, {
            'useTransparent': True, 'colorMode': 'recolor',
            'blackInk': '#196f3d', 'redInk': '#7dcea0',
        })
        self.assertEqual(ink[:3], (0x19, 0x6f, 0x3d))
        self.assertEqual(ink[3], 255)

    def test_sanitize_keeps_use_transparent_and_old_files_default_off(self):
        old = sanitize_layer({'image': 49, 'dx': 0, 'dy': 0})
        self.assertFalse(old['useTransparent'])
        new = sanitize_layer({'image': 49, 'useTransparent': True, 'removeBg': False})
        self.assertTrue(new['useTransparent'])
        self.assertFalse(new['removeBg'])


class TransparentPageServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['LP_QUIET'] = '1'
        import server  # noqa: WPS433
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def _url(self, path):
        return f'http://127.0.0.1:{self.port}{path}'

    def test_overlay_can_load_a_transparent_page(self):
        with urllib.request.urlopen(self._url('/api/images'), timeout=10) as res:
            listing = json.loads(res.read().decode('utf-8'))
        self.assertTrue(listing.get('transparent_available'))
        with urllib.request.urlopen(self._url('/api/images/38.png'), timeout=20) as res:
            self.assertEqual(res.headers.get_content_type(), 'image/png')
            raw = res.read()
        self.assertGreater(len(raw), 1000)
        from io import BytesIO
        with Image.open(BytesIO(raw)) as im:
            self.assertEqual(im.mode, 'RGBA')
            self.assertEqual(im.size, (2400, 3600))
            self.assertEqual(im.getpixel((20, 20))[3], 0)
        with urllib.request.urlopen(self._url('/overlay_layers.js'), timeout=10) as res:
            self.assertIn('useTransparent', Path(BASE / 'static' / 'step1.js').read_text(encoding='utf-8'))
            self.assertIn('Use pre-made transparent page', Path(BASE / 'static' / 'step1.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f'{result.testsRun - len(result.failures) - len(result.errors)}/{result.testsRun} passed')
    sys.exit(0 if result.wasSuccessful() else 1)
