"""CLI for the running-key library and offset sweep."""
from __future__ import annotations

import json
import os
import sys
import time

from . import data
from .nearmiss_stats import format_report, json_ready, tsv_rows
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
    p.add_argument('--near-miss-top', type=int, default=20, dest='near_miss_top',
                   help='near-miss decrypts printed/saved per page and text (default 20; 0 = all)')
    p.add_argument('--near-miss-nulls', type=int, default=4096, dest='near_miss_nulls',
                   help='starting null decrypts per (mode, skip) variant (default 4096; 0 = skip nulls)')
    p.add_argument('--near-miss-min-null-hits', type=int, default=20, dest='near_miss_min_null_hits',
                   help='keep sampling each variant until this many null near-miss hits (default 20; 0 = fixed sample)')
    p.add_argument('--near-miss-nulls-max', type=int, default=262144, dest='near_miss_nulls_max',
                   help='cap on adaptive null decrypts per (mode, skip) variant (default 262144)')
    p.add_argument('--workers', type=int, default=1, help='1-4 page/text workers')
    p.add_argument('--list', action='store_true', dest='list_texts', help='list library texts and exit')
    p.add_argument('--out', help='write results.jsonl, scores.jsonl, summary.txt, near_miss_report.json and near_miss_report.tsv under this folder')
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
        f"continue_key={continue_key}  near_miss_top={getattr(a, 'near_miss_top', 20)}  "
        f"near_miss_nulls={getattr(a, 'near_miss_nulls', 4096)}  "
        f"near_miss_min_null_hits={getattr(a, 'near_miss_min_null_hits', 20)}  "
        f"near_miss_nulls_max={getattr(a, 'near_miss_nulls_max', 262144)}"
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

    near_miss_top = int(getattr(a, 'near_miss_top', 20))
    near_miss_nulls = int(getattr(a, 'near_miss_nulls', 4096))
    near_miss_min_null_hits = int(getattr(a, 'near_miss_min_null_hits', 20))
    near_miss_nulls_max = int(getattr(a, 'near_miss_nulls_max', 262144))
    result = sweep_pages(
        units, texts=texts, modes=modes, skips=skips, stride=a.stride,
        baseline=a.baseline, seed=a.seed, continue_key=continue_key,
        max_offsets=a.max_offsets, top=a.top, workers=getattr(a, 'workers', 1),
        near_miss_top=near_miss_top, near_miss_nulls=near_miss_nulls,
        near_miss_min_null_hits=near_miss_min_null_hits,
        near_miss_nulls_max=near_miss_nulls_max,
    )
    print(
        f"sweep outputs={result['outputs']}  seconds={result['seconds']:.3f}  "
        f"outputs_per_second={result['per_second']:.1f}"
    )

    records = []
    near_miss_records = []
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
            scan = tr.get('near_miss_scan') or {}
            hits = scan.get('hits') or []
            print(
                f"   near-miss scan: outputs={scan.get('n', 0)}  quad_pass={scan.get('quad_pass', 0)}  "
                f"readable={scan.get('readable', 0)}  "
                f"near_miss={scan.get('near_miss', 0)}  poly={scan.get('polyalphabetic', 0)}  "
                f"other={scan.get('other', 0)}  kept={scan.get('hits_kept', 0)}  "
                f"top={near_miss_top if near_miss_top else 'all'}"
            )
            readable_hits = scan.get('readable_hits') or []
            if readable_hits:
                print('   readable decrypts (full text; quad >= -6.20 and English-like IoC):')
                for rec in readable_hits:
                    rec = dict(rec, text_id=tr['text_id'])
                    _print_full(rec, prefix='   ')
                    print()
            if hits:
                print('   near-miss decrypts (full text; ranked by quadgram; counts above are complete):')
                for rec in hits:
                    rec = dict(rec, text_id=tr['text_id'])
                    _print_full(rec, prefix='   ')
                    print()
                    near_miss_records.append(dict(
                        page=u['label'], pages=u['pages'], text_id=tr['text_id'],
                        mode=rec['mode'], skip=rec['skip'], offset=rec['offset'],
                        quad=rec['quad'], ioc=rec['ioc'], text_out=rec.get('text'),
                        indices=rec.get('plain'), near_miss=True,
                        near_miss_info=rec.get('near_miss_info'),
                        hint_kind=rec.get('hint_kind'),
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

    rows = result.get('near_miss_rows') or []
    n_tests = int(result.get('near_miss_n_tests') or 1)
    print()
    print(format_report(
        rows, n_tests=n_tests, seed=a.seed,
        null_n=None,
    ))
    print('Per-page null seed = (--seed + 1000003 * first page number) mod 2^32.')
    for page in result['pages']:
        null = page.get('near_miss_null') or {}
        print(
            f"page {page['unit']['label']} null sample: n={null.get('n', 0)}  "
            f"near_miss_hits={null.get('near_miss', 0)}  "
            f"min_hits={null.get('min_null_hits', near_miss_min_null_hits)}  "
            f"cap={null.get('nulls_max', near_miss_nulls_max)}  "
            f"cap_reached={bool(null.get('cap_reached'))}"
        )
        for vid, vc in (null.get('variants') or {}).items():
            print(
                f"   variant {vid}: n={vc.get('n', 0)}  near_miss_hits={vc.get('near_miss', 0)}  "
                f"readable_hits={vc.get('readable', 0)}  quad_pass_hits={vc.get('quad_pass', 0)}  "
                f"cap_reached={bool(vc.get('cap_reached'))}"
            )
    totals = result.get('near_miss_totals') or {}
    print(
        f"Near-miss totals: outputs={totals.get('n', 0)}  quad_pass={totals.get('quad_pass', 0)}  "
        f"readable={totals.get('readable', 0)}  "
        f"near_miss={totals.get('near_miss', 0)}  poly={totals.get('polyalphabetic', 0)}  "
        f"other={totals.get('other', 0)}"
    )
    print('Machine-readable counts (TSV):')
    print(tsv_rows(rows), end='')

    report = dict(
        seed=a.seed,
        near_miss_top=near_miss_top,
        near_miss_nulls=near_miss_nulls,
        n_tests=n_tests,
        totals=totals,
        rows=rows,
        near_misses=near_miss_records,
        pages=[
            dict(page=p['unit']['label'],
                 null=p.get('near_miss_null'),
                 texts=[dict(text_id=tr['text_id'],
                             scan={k: (tr.get('near_miss_scan') or {}).get(k)
                                   for k in ('n', 'quad_pass', 'readable', 'near_miss', 'polyalphabetic',
                                             'other', 'hits_kept', 'top', 'variants')},
                             expectation=tr.get('near_miss_expectation'))
                        for tr in p['texts']])
            for p in result['pages']
        ],
    )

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
                    scan = tr.get('near_miss_scan') or {}
                    f.write(json.dumps(json_ready(dict(
                        page=page['unit']['label'], text_id=tr['text_id'], n=tr['n'],
                        best_quad=None if not tr['best'] else tr['best'].get('quad'),
                        z=tr['z'], percentile=tr['percentile'],
                        baseline_stats=tr['baseline_stats'],
                        near_miss=scan.get('near_miss'),
                        polyalphabetic=scan.get('polyalphabetic'),
                        other=scan.get('other'),
                        readable=scan.get('readable'),
                        quad_pass=scan.get('quad_pass'),
                        near_miss_expectation=tr.get('near_miss_expectation'),
                    )), ensure_ascii=False) + '\n')
        nm_path = os.path.join(a.out, 'near_misses.jsonl')
        with open(nm_path, 'w', encoding='utf-8') as f:
            for rec in near_miss_records:
                f.write(json.dumps(json_ready(rec), ensure_ascii=False) + '\n')
        with open(os.path.join(a.out, 'near_miss_report.json'), 'w', encoding='utf-8') as f:
            json.dump(json_ready(report), f, ensure_ascii=False, indent=2)
            f.write('\n')
        with open(os.path.join(a.out, 'near_miss_report.tsv'), 'w', encoding='utf-8') as f:
            f.write(tsv_rows(rows))
        summary = os.path.join(a.out, 'summary.txt')
        with open(summary, 'w', encoding='utf-8') as f:
            f.write(f'runkey {time.strftime("%Y-%m-%d %H:%M:%S")}\n')
            f.write(f"outputs={result['outputs']} per_second={result['per_second']:.1f}\n")
            f.write(f'{len(records)} top decrypts written to results.jsonl\n')
            f.write(f'{len(near_miss_records)} near-miss decrypts written to near_misses.jsonl\n')
            f.write(format_report(rows, n_tests=n_tests, seed=a.seed,
                                  null_n=near_miss_nulls if near_miss_nulls else 0))
            f.write('\n')
        print(f'\n{len(records)} top decrypts. {len(near_miss_records)} near-miss decrypts. Folder: {a.out}')
    else:
        print(f'\n{len(records)} top decrypts printed in full.')
        print(f'{len(near_miss_records)} near-miss decrypts printed in full.')
    return 0
