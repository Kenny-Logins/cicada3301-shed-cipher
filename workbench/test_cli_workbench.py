#!/usr/bin/env python3
"""CLI engine.run and Workbench _run_chain share one execute-and-score core."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LPK = ROOT / 'lpknife'
WB = ROOT / 'workbench'
sys.path.insert(0, str(LPK))
sys.path.insert(0, str(WB))

from lpk import engine  # noqa: E402
from lpk.core import load_all  # noqa: E402
from lpk.data import load_unit  # noqa: E402

import server  # noqa: E402

load_all()


def _cli_rows(pages, steps, **kw):
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, 'run')
        cfg = dict(pages=pages, steps=steps, log='all', log_tried=False, out=out, top=200)
        cfg.update(kw)
        engine.run(cfg, yes=True, quiet=True)
        path = os.path.join(out, 'results.jsonl')
        if not os.path.isfile(path):
            return []
        return [json.loads(line) for line in open(path, encoding='utf-8')]


def _wb(payload):
    body = dict(log_tried=False, top=200)
    body.update(payload)
    return server._run_chain(body)


def _key(row, steps_field='steps'):
    steps = row[steps_field]
    hex_ = row.get('hex')
    text = row.get('text')
    pages = tuple(row.get('pages') or [])
    return (pages, json.dumps(steps, sort_keys=True, default=str), hex_, text)


class CliWorkbenchParityTest(unittest.TestCase):
    def test_reverse_page_37_matches(self):
        cli = _cli_rows('37', ['reverse'])
        wb = _wb(dict(pages='37', steps=['reverse']))
        self.assertEqual(len(cli), 1)
        self.assertEqual(len(wb['results']), 1)
        self.assertEqual(cli[0]['hex'], wb['results'][0]['hex'])
        self.assertEqual(cli[0]['text'], wb['results'][0]['text'])
        self.assertEqual(cli[0]['quad'], wb['results'][0]['scores']['quad'])
        self.assertEqual(bool(cli[0]['near_miss']), bool(wb['results'][0]['near_miss']))
        self.assertTrue(cli[0]['text'])
        self.assertTrue(wb['step_trace'])

    def test_small_shift_sweep_matches(self):
        cli = _cli_rows('37', ['shift:b=0..3'])
        wb = _wb(dict(pages='37', steps=[{'step': 'shift', 'b': '0..3'}]))
        self.assertEqual(len(cli), 4)
        self.assertEqual(wb['summary']['executed'], 4)
        cli_set = {_key(r) for r in cli}
        wb_set = {_key(r) for r in wb['results']}
        self.assertEqual(cli_set, wb_set)
        for r in cli:
            self.assertIn('near_miss', r)
            self.assertTrue(r['text'])

    def test_solved_page_guard_matches(self):
        cli = _cli_rows('70-74', ['atbash'])
        wb = _wb(dict(pages='70-74', steps=['atbash']))
        self.assertEqual(sorted({p for r in cli for p in r['pages']}), [70, 71])
        self.assertEqual(sorted({p for r in wb['results'] for p in r['pages']}), [70, 71])
        self.assertEqual({r['hex'] for r in cli}, {r['hex'] for r in wb['results']})
        self.assertTrue(wb['summary']['notice'])

    def test_include_solved_matches(self):
        cli = _cli_rows('4', [], include_solved=True)
        wb = _wb(dict(pages='4', steps=[], include_solved=True))
        self.assertEqual(len(cli), 1)
        self.assertEqual(cli[0]['hex'], wb['results'][0]['hex'])
        self.assertEqual(cli[0]['text'], wb['results'][0]['text'])

    def test_skip_tried_defaults_off_on_both_surfaces(self):
        self.assertIs(engine.DEFAULTS['skip_tried'], False)
        wb = _wb(dict(pages='37', steps=['atbash']))
        self.assertIs(wb['summary']['skip_tried'], False)

    def test_shared_core_custom_selection_and_traces(self):
        vals, seps = load_unit([37])
        items = [{'page': 37, 'n': i} for i in range(1, 21)]
        units, excluded, text = engine.units_from_selection(items, include_solved=False)
        self.assertEqual(excluded, [])
        self.assertEqual(units[0]['label'], 'selection')
        self.assertEqual(len(units[0]['vals']), 20)
        scored = engine.execute_and_score(units, ['reverse'], traces=True)
        self.assertEqual(len(scored['rows']), 1)
        self.assertTrue(scored['rows'][0]['scores']['text'])
        self.assertTrue(scored['traces'])
        self.assertEqual(scored['traces'][0]['index'], 0)
        wb = _wb(dict(pages='37', steps=['reverse'], input_items=items))
        self.assertEqual(wb['results'][0]['hex'], scored['rows'][0]['scores']['hex'])
        self.assertEqual(wb['summary']['custom_input'], text)
        self.assertTrue(wb['step_trace'])

    def test_workbench_concat_label_and_cli_agree_on_output(self):
        cli = _cli_rows('61+29', ['atbash'])
        wb = _wb(dict(pages='61+29', steps=['atbash']))
        self.assertEqual(len(cli), 1)
        self.assertEqual(cli[0]['hex'], wb['results'][0]['hex'])
        self.assertEqual(wb['results'][0]['unit'], '61+29')


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f'{result.testsRun - len(result.failures) - len(result.errors)}/{result.testsRun} passed')
    sys.exit(0 if result.wasSuccessful() else 1)
