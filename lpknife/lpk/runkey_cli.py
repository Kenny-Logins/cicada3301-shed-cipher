"""CLI for the running-key library and offset sweep."""
from __future__ import annotations

import json
import os
import sys
import time

from . import data
from .runkey import parse_modes, parse_skips, sweep_pages
from .runkey_lib import describe_library, list_texts, load_key


def add_runkey_parser(sub):
    p = sub.add_parser(
        'runkey',
        help='running-key library sweep with a shuffled-key baseline',
    )
    p.add_argument('--pages', default='unsolved',
                   help='37 | 16-71 | 17,29,37 | all | unsolved | primes | lp2:21 | 16+17+18')
    p.add_argument('--include-solved', action='store_true',
                   help='also run on already-solved master pages (1-15, 72, 73); excluded by default')
    p.add_argument('--concat', action='store_true', help='join the selected pages into one stream')
    p.add_argument('--continue-key', action='store_true', dest='continue_key',
                   help='continue the running key across the selected pages in order')
    p.add_argument('--runes', help='rune slice start:end')
    p.add_argument('--lines')
    p.add_argument('--section')
    p.add_argument('--texts', default='all', help='all, or comma-separated library ids / .txt paths')
    p.add_argument('--text', help='one text id (same as --texts)')
    p.add_argument('--modes', default='sub,add,beaufort', help='sub,add,beaufort')
    p.add_argument('--skip', default='none,f', help='none | f | rune 0..28; comma list')
    p.add_argument('--stride', type=int, default=1, help='offset stride (1 = every offset)')
    p.add_argument('--max-offsets', type=int, dest='max_offsets',
                   help='cap offsets per text/page (after stride); default all')
    p.add_argument('--baseline', type=int, default=20,
                   help='shuffled-key trials of equal length (0 = no baseline). Default 20')
    p.add_argument('--seed', type=int, default=3301)
    p.add_argument('--top', type=int, default=3, help='full decrypts printed per text and page')
    p.add_argument('--workers', type=int, default=1, help='1-4 page/text workers')
    p.add_argument('--list', action='store_true', dest='list_texts', help='list library texts and exit')
    p.add_argument('--out', help='write results.jsonl, scores.jsonl and summary.txt under this folder')
    p.add_argument('--rank', choices=('z', 'percentile', 'quad', 'none'), default='z')
    return p


def _units(pages, concat, runes, lines, section, include_solved, continue_key):
    if '+' in str(pages):
        groups = data.ordered_groups(pages, include_solved=include_solved)
    else:
        nums = data.select_pages(pages, include_solved=include_solved)
        groups = [nums] if (concat and not continue_key) and nums else [[n] for n in nums]
    if not groups:
        print(data.no_pages_message(pages), file=sys.stderr, flush=True)
        return []
    out = []
    for g in groups:
        vals, seps = data.load_unit(g, runes, lines, section, include_solved=include_solved)
        if not vals:
            continue
        label = str(g[0]) if len(g) == 1 else '+'.join(map(str, g))
        out.append(dict(pages=g, label=label, vals=vals, seps=seps))
    return out


def _print_full(rec, prefix=''):
    skip = 'none' if rec.get('skip') is None else rec.get('skip')
    print(
        f"{prefix}text={rec.get('text_id')}  mode={rec.get('mode')}  skip={skip}  "
        f"offset={rec.get('offset')}  quad={rec.get('quad')}  ioc={rec.get('ioc')}"
        + ('  NEAR-MISS' if rec.get('near_miss') else '')
    )
    print(rec.get('text') or '')
    print('indices: ' + ' '.join(map(str, rec.get('plain') or [])))
    if rec.get('near_miss') and rec.get('near_miss_info'):
        info = rec['near_miss_info']
        print(f"near-miss hint: {info.get('hint_kind')} ioc={info.get('ioc')} ({info.get('hint')})")
    for sl in rec.get('page_slices') or []:
        print(f"  -- continued slice page {sl['page']}  quad={sl.get('quad')}  ioc={sl.get('ioc')}"
              + ('  NEAR-MISS' if sl.get('near_miss') else ''))
        print(sl.get('text') or '')
        print('  indices: ' + ' '.join(map(str, sl.get('plain') or [])))


def handle_runkey(a):
    if a.list_texts:
        print('Running-key library (GP lengths after transliteration):')
        for row in describe_library():
            print(f"  {row['id']:24s}  {row['gp_length']:6d}  {row.get('title')}")
            print(f"      source: {row.get('source')}")
            print(f"      licence: {row.get('licence')}")
        cat_omitted = []
        try:
            from .runkey_lib import load_catalog
            cat_omitted = load_catalog().get('omitted') or []
        except Exception:
            pass
        for item in cat_omitted:
            print(f"  omitted {item.get('id')}: {item.get('reason')}")
        return 0

    include = bool(a.include_solved)
    continue_key = bool(getattr(a, 'continue_key', False))
    units = _units(a.pages, a.concat, a.runes, a.lines, a.section, include, continue_key)
    if not units:
        return 1

    texts = a.text or a.texts
    modes = parse_modes(a.modes)
    skips = parse_skips(a.skip)
    print(
        f"running-key sweep  pages={a.pages}  texts={texts}  modes={','.join(modes)}  "
        f"skip={a.skip}  stride={a.stride}  baseline={a.baseline}  seed={a.seed}  "
        f"continue_key={continue_key}"
    )
    print('Raw outputs below are complete. Chance baselines are information only; nothing is dropped.')
    print('Library:')
    for tid in ([t['id'] for t in list_texts()] if str(texts).strip().lower() in ('all', '*', '')
                else [x.strip() for x in str(texts).split(',') if x.strip()]):
        try:
            n = len(load_key(tid))
            print(f'  {tid}: {n} GP symbols')
        except Exception as e:
            print(f'  {tid}: {e}')

    result = sweep_pages(
        units, texts=texts, modes=modes, skips=skips, stride=a.stride,
        baseline=a.baseline, seed=a.seed, continue_key=continue_key,
        max_offsets=a.max_offsets, top=a.top, workers=getattr(a, 'workers', 1),
    )
    print(
        f"sweep outputs={result['outputs']}  seconds={result['seconds']:.3f}  "
        f"outputs_per_second={result['per_second']:.1f}"
    )

    records = []
    ranking = []
    for page in result['pages']:
        u = page['unit']
        print()
        print(f"=== page {u['label']}  ({len(u['vals'])} runes) ===")
        for tr in page['texts']:
            print(
                f"-- text {tr['text_id']}  key_len={tr['key_length']}  offsets_scored={tr['n']}  "
                f"{tr['per_second']:.1f} offsets/s"
            )
            if tr['best'] is None:
                print('   key shorter than this page; no offsets')
                continue
            if tr['z'] is not None:
                print(
                    f"   best quad={tr['best']['quad']}  z={tr['z']:.6f}  "
                    f"percentile={tr['percentile']:.6f}  "
                    f"baseline mean={tr['baseline_mean']:.6f} sd={tr['baseline_sd']:.6f}  "
                    f"n={a.baseline} seed={a.seed}"
                )
                print('   baseline max-over-sweep quads (information only):')
                print('   ' + ' '.join(f'{x:.6f}' for x in tr['baseline_stats']))
            for rec in tr['tops']:
                _print_full(rec, prefix='   ')
                print()
                records.append(dict(
                    page=u['label'], pages=u['pages'], text_id=tr['text_id'],
                    mode=rec['mode'], skip=rec['skip'], offset=rec['offset'],
                    quad=rec['quad'], ioc=rec['ioc'], text_out=rec.get('text'),
                    indices=rec.get('plain'), near_miss=rec.get('near_miss'),
                    near_miss_info=rec.get('near_miss_info'),
                    z=tr['z'], percentile=tr['percentile'],
                    page_slices=rec.get('page_slices'),
                ))
            ranking.append((u['label'], tr['text_id'], tr))

    if a.rank != 'none' and ranking:
        def keyfn(item):
            tr = item[2]
            if a.rank == 'z':
                return tr['z'] if tr['z'] is not None else float('-inf')
            if a.rank == 'percentile':
                return tr['percentile'] if tr['percentile'] is not None else float('-inf')
            b = tr['best']
            return (b.get('quad') if b and b.get('quad') is not None else float('-inf'))
        order = sorted(ranking, key=keyfn, reverse=True)
        print()
        print(f'Ranking by {a.rank} (information only; every result stays above):')
        beat = False
        for label, tid, tr in order:
            z = tr['z']
            pct = tr['percentile']
            q = None if not tr['best'] else tr['best'].get('quad')
            if z is not None and z > 0:
                beat = True
            print(
                f"  page {label}  text={tid}  quad={q}  z={z}  percentile={pct}  "
                f"text_out={(tr['best'] or {}).get('text')}"
            )
        if a.baseline:
            if beat:
                print('At least one page/text max beat the shuffled-key baseline mean (z > 0).')
            else:
                print('Nothing beat the shuffled-key baseline mean (no z > 0). Top raw outputs are above in full.')

    if a.out:
        os.makedirs(a.out, exist_ok=True)
        path = os.path.join(a.out, 'results.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        scores_path = os.path.join(a.out, 'scores.jsonl')
        with open(scores_path, 'w', encoding='utf-8') as f:
            for page in result['pages']:
                for tr in page['texts']:
                    f.write(json.dumps(dict(
                        page=page['unit']['label'], text_id=tr['text_id'], n=tr['n'],
                        best_quad=None if not tr['best'] else tr['best'].get('quad'),
                        z=tr['z'], percentile=tr['percentile'],
                        baseline_stats=tr['baseline_stats'],
                    ), ensure_ascii=False) + '\n')
        summary = os.path.join(a.out, 'summary.txt')
        with open(summary, 'w', encoding='utf-8') as f:
            f.write(f'runkey {time.strftime("%Y-%m-%d %H:%M:%S")}\n')
            f.write(f"outputs={result['outputs']} per_second={result['per_second']:.1f}\n")
            f.write(f'{len(records)} top decrypts written to results.jsonl\n')
        print(f'\n{len(records)} top decrypts. Folder: {a.out}')
    else:
        print(f'\n{len(records)} top decrypts printed in full.')
    return 0
