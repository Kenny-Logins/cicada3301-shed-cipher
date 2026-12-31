"""CLI for cipher-model fit tests."""
from __future__ import annotations

import os
import sys
import time

from .data import ROOT
from .modelfit import format_report, run_modelfit, write_report


def add_modelfit_parser(sub):
    p = sub.add_parser(
        'modelfit',
        help='cipher-model fit tests: fingerprint ciphertext and compare synthetic models',
    )
    p.add_argument('--pages', default='unsolved',
                   help='37 | 16-71 | unsolved | all | lp2:21  (solved pages excluded by default)')
    p.add_argument('--include-solved', action='store_true',
                   help='also scan already-solved master pages (1-15, 72, 73); excluded by default')
    p.add_argument('--concat', action='store_true', help='join the selected pages into one stream')
    p.add_argument('--runes', help='rune slice start:end')
    p.add_argument('--lines')
    p.add_argument('--section')
    p.add_argument('--samples', type=int, default=80,
                   help='synthetic samples per model (default 80)')
    p.add_argument('--seed', type=int, default=3301, help='RNG seed (default 3301)')
    p.add_argument('--plaintext', default='both', choices=('solved', 'words', 'both'),
                   help='English GP source: solved LP plaintext, word list, or both')
    p.add_argument('--vigenere-max-period', type=int, default=12, dest='vigenere_max_period',
                   help='register Vigenère models for periods 1..N (default 12)')
    p.add_argument('--models',
                   help='comma-separated model names (default: every built-in model)')
    p.add_argument('--step', action='append',
                   help='optional LPKnife chain used as an extra encipher model (repeat, in order)')
    p.add_argument('--per-page', action='store_true', dest='per_page',
                   help='also fit every selected page, not only the pooled corpus')
    p.add_argument('--fingerprint-only', action='store_true', dest='fingerprint_only',
                   help='print fingerprints and skip model simulation')
    p.add_argument('--leak-samples', type=int, default=24, dest='leak_samples',
                   help='samples per leak value when estimating the best leak rate')
    p.add_argument('--no-leak-sweep', action='store_true', dest='no_leak_sweep',
                   help='skip the leak-rate sweep and best-leak models')
    p.add_argument('--out', help='write modelfit.json and modelfit.txt under this folder')
    return p


def handle_modelfit(a):
    models = None
    if a.models:
        models = [m.strip() for m in str(a.models).split(',') if m.strip()]
    report = run_modelfit(
        pages=a.pages,
        concat=bool(a.concat),
        runes=a.runes,
        lines=a.lines,
        section=a.section,
        include_solved=bool(a.include_solved),
        samples=int(a.samples),
        seed=int(a.seed),
        plaintext_source=a.plaintext,
        vigenere_max_period=int(a.vigenere_max_period),
        models=models,
        chain_steps=a.step,
        per_page=bool(a.per_page),
        fingerprint_only=bool(a.fingerprint_only),
        leak_samples=int(a.leak_samples),
        leak_sweep=not bool(a.no_leak_sweep),
    )
    if not report.get('ok'):
        print(report.get('error') or 'nothing was run', file=sys.stderr)
        return 1
    text = format_report(report)
    print(text)
    out = a.out
    if out is None:
        stamp = time.strftime('%Y%m%d-%H%M%S')
        out = os.path.join(ROOT, 'lpk_runs', f'modelfit_{stamp}')
    paths = write_report(report, out)
    print(f"JSON report: {paths['json']}")
    print(f"Text report: {paths['text']}")
    return 0
