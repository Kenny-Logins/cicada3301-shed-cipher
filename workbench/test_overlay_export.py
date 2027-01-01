#!/usr/bin/env python3
"""Tests for Page Overlay export helpers and the Workbench plan endpoint."""
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

from overlay_export import (  # noqa: E402
    export_text_sizes,
    overlay_export_filename,
    overlay_page_numbers,
    plan_canvas_size,
    plan_overlay_export,
    sanitize_overlay_state,
)


class OverlayExportHelpersTest(unittest.TestCase):
    def test_filename_uses_visible_image_numbers_in_layer_order(self):
        layers = [
            {'image': 24, 'visible': True},
            {'image': 40, 'visible': True},
            {'image': 24, 'visible': True},
            {'image': 50, 'visible': False},
            {'image': 73, 'visible': True},
        ]
        self.assertEqual(overlay_page_numbers(layers), [24, 40, 73])
        self.assertEqual(overlay_export_filename(layers), 'lpknife_overlay_img24-40-73.png')

    def test_filename_without_layers(self):
        self.assertEqual(overlay_export_filename([]), 'lpknife_overlay.png')

    def test_canvas_size_keeps_requested_scale_when_under_limits(self):
        plan = plan_canvas_size(2400, 3600, 1, max_side=8192, max_pixels=32_000_000)
        self.assertEqual(plan['width'], 2400)
        self.assertEqual(plan['height'], 3600)
        self.assertFalse(plan['clamped'])
        self.assertIsNone(plan['warning'])

    def test_canvas_size_clamps_large_outputs(self):
        plan = plan_canvas_size(2400, 3600, 4, phone=True)
        self.assertTrue(plan['clamped'])
        self.assertLessEqual(plan['width'], 4096)
        self.assertLessEqual(plan['height'], 4096)
        self.assertLessEqual(plan['width'] * plan['height'], 16_000_000)
        self.assertIn('clamped', plan['warning'])

    def test_sanitize_keeps_tints_and_drops_bad_values(self):
        state = sanitize_overlay_state({
            'layers': [{
                'image': 99,
                'opacity': 4,
                'scale': 0,
                'tint': 'C0392B',
                'tintMode': 'ink',
                'label': 'bottom',
                'blend': 'nope',
            }],
            'figure': {
                'title': 'Five pages',
                'showLegend': True,
                'guides': [{'axis': 'h', 'pos': 1200, 'label': 'F5', 'color': '#3d6cb3'}],
                'markers': [{'x': 10, 'y': 20, 'label': 'dot', 'r': 1}],
            },
        })
        layer = state['layers'][0]
        self.assertEqual(layer['image'], 74)
        self.assertEqual(layer['opacity'], 1.0)
        self.assertEqual(layer['scale'], 0.01)
        self.assertEqual(layer['tint'], '#c0392b')
        self.assertEqual(layer['tintMode'], 'ink')
        self.assertEqual(layer['blend'], 'normal')
        self.assertFalse(layer['removeBg'])
        self.assertEqual(layer['colorMode'], 'original')
        self.assertEqual(layer['dx'], 0.0)
        self.assertEqual(state['figure']['title'], 'Five pages')
        self.assertTrue(state['figure']['showLegend'])
        self.assertEqual(state['figure']['guides'][0]['label'], 'F5')
        self.assertEqual(state['figure']['markers'][0]['r'], 2.0)
        self.assertEqual(state['filename'], 'lpknife_overlay_img74.png')

    def test_export_text_scales_with_output_width(self):
        large = export_text_sizes(2864)
        half = export_text_sizes(1432)
        tiny = export_text_sizes(400)
        huge = export_text_sizes(12000)
        self.assertGreater(large['title'], 50)
        self.assertGreater(large['legend'], 30)
        self.assertGreater(large['subtitle'], 30)
        self.assertGreater(large['label'], 28)
        self.assertAlmostEqual(half['title'], max(28.0, 1432 * 0.022), places=5)
        self.assertEqual(tiny['title'], 28.0)
        self.assertEqual(tiny['legend'], 18.0)
        self.assertEqual(huge['title'], 84.0)
        self.assertEqual(huge['legend'], 44.0)
        self.assertGreater(large['legend_gap'], 32)
        self.assertGreater(large['legend_pad'], 18)

    def test_plan_overlay_export_defaults_and_guard_flag(self):
        plan = plan_overlay_export({
            'state': {'layers': [{'image': 49}, {'image': 66, 'dx': -762, 'dy': 564}]},
            'options': {'width': 3000, 'height': 4000, 'scale': 1, 'crop': 'content'},
        })
        self.assertEqual(plan['filename'], 'lpknife_overlay_img49-66.png')
        self.assertEqual(plan['crop'], 'content')
        self.assertFalse(plan['solved_guard'])
        self.assertEqual(plan['size']['width'], 3000)
        self.assertEqual(plan['size']['height'], 4000)
        self.assertGreater(plan['text']['title'], 50)
        self.assertGreater(plan['text']['legend'], 30)


class OverlayExportServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ['LP_QUIET'] = '1'
        import server  # noqa: WPS433
        cls.server_mod = server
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

    def test_plan_endpoint_returns_filename_and_size(self):
        payload = json.dumps({
            'state': {'layers': [{'image': 24}, {'image': 40}]},
            'options': {'width': 1800, 'height': 2200, 'scale': 0.5, 'phone': False},
        }).encode('utf-8')
        req = urllib.request.Request(
            self._url('/api/overlay/plan'),
            data=payload,
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=10) as res:
            data = json.loads(res.read().decode('utf-8'))
        self.assertEqual(data['filename'], 'lpknife_overlay_img24-40.png')
        self.assertEqual(data['size']['width'], 900)
        self.assertEqual(data['size']['height'], 1100)
        self.assertEqual(data['text']['title'], 28.0)
        self.assertGreaterEqual(data['text']['legend'], 18.0)
        self.assertFalse(data['solved_guard'])

    def test_export_script_is_served(self):
        with urllib.request.urlopen(self._url('/overlay_export.js'), timeout=10) as res:
            body = res.read().decode('utf-8')
        self.assertIn('Export overlay image', body)
        self.assertIn('ovRenderExport', body)
        self.assertIn('ovExportTextSizes', body)
        self.assertIn('w * 0.022', body)
        self.assertIn('ovScaleX', body)

    def test_layer_script_is_served(self):
        with urllib.request.urlopen(self._url('/overlay_layers.js'), timeout=10) as res:
            body = res.read().decode('utf-8')
        self.assertIn('ovPaperMatteAlpha', body)
        self.assertIn('Remove paper', Path(BASE / 'static' / 'step1.js').read_text(encoding='utf-8'))
        self.assertIn('Black ink', Path(BASE / 'static' / 'step1.js').read_text(encoding='utf-8'))

    def test_solved_page_guard_still_excludes_solved_pages_from_runs(self):
        payload = json.dumps({
            'pages': '72',
            'runes': '0:5',
            'steps': ['atbash'],
            'log_tried': False,
        }).encode('utf-8')
        req = urllib.request.Request(
            self._url('/api/run'),
            data=payload,
            headers={'Content-Type': 'application/json'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=20) as res:
            data = json.loads(res.read().decode('utf-8'))
        self.assertEqual(data.get('results'), [])
        self.assertTrue(data.get('summary', {}).get('notice') or data.get('summary', {}).get('message'))


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f'{result.testsRun - len(result.failures) - len(result.errors)}/{result.testsRun} passed')
    sys.exit(0 if result.wasSuccessful() else 1)
