"""CLI for crib dragging and the sequence identifier."""
from __future__ import annotations

import json
import os
import sys

from . import data
from .crib import (
    DEFAULT_CRIBS, crib_drag_pages, format_placement, parse_cribs, parse_modes,
)
from .seqid import format_identify, identify, parse_sequence


def add_crib_parsers(sub):
    c = sub.add_parser('crib', help='crib-drag pages and score the implied keys')
    c.add_argument('--pages', default='unsolved',
                   help='37 | 16-71 | 17,29,37 | all | unsolved | primes | lp2:21')
    c.add_argument('--include-solved', action='store_true',
                   help='also run on already-solved master pages (1-15, 72, 73); excluded by default')
    c.add_argument('--concat', action='store_true', help='join the selected pages into one stream')
    c.add_argument('--runes', help='rune slice start:end')
    c.add_argument('--lines')
    c.add_argument('--section')
    c.add_argument('--crib', '--cribs', dest='cribs', default='default',
                   help='default | Latin/rune cribs separated by comma or |')
    c.add_argument('--modes', default='sub,add,beaufort', help='sub,add,beaufort')
    c.add_argument('--fskip', default='none', help='none | all | none,all')
    c.add_argument('--skip-rune', type=int, default=0, dest='skip_rune')
    c.add_argument('--skip-on', default='cipher', dest='skip_on', help='cipher | plain')
    c.add_argument('--align', default='any', help='any | word')
    c.add_argument('--phrase', action='store_true', help='require crib spaces to match page word breaks')
    c.add_argument('--baseline', type=int, default=400, help='random keys per length for z/p (information only)')
    c.add_argument('--seed', type=int, default=3301)
    c.add_argument('--top', type=int, default=25, help='print this many top placements in full (all are kept)')
    c.add_argument('--print-all', action='store_true', dest='print_all',
                   help='print every placement in full raw form')
    c.add_argument('--out', help='write every placement to results.jsonl under this folder')
    c.add_argument('--list-cribs', action='store_true', dest='list_cribs', help='print the default crib list and exit')

    s = sub.add_parser('seqid', help='identify an integer sequence (offsets, mod, diffs, ratios, OEIS subset)')
    s.add_argument('seq', nargs='*', help='integers, or one quoted list')
    s.add_argument('--file', help='read the sequence from a file')
    s.add_argument('--mod', default='29', help='also match mod m (default 29; none to skip)')
    s.add_argument('--max-hits', type=int, default=40, dest='max_hits')
    s.add_argument('--all', action='store_true', help='print every match in full')
    return c, s


def handle_crib(a):
    if a.list_cribs:
        print('default cribs:')
        for c in DEFAULT_CRIBS:
            print(f'  {c}')
        return 0
    include = bool(a.include_solved)
    # Touch page selection first so the solved-page notice is printed.
    try:
        if '+' in str(a.pages):
            groups = data.ordered_groups(a.pages, include_solved=include)
            if not groups:
                print(data.no_pages_message(a.pages), file=sys.stderr)
                return 1
        else:
            nums = data.select_pages(a.pages, include_solved=include)
            if not nums:
                print(data.no_pages_message(a.pages), file=sys.stderr)
                return 1
    except ValueError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1

    result = crib_drag_pages(
        a.pages, cribs=a.cribs, modes=a.modes, fskip=a.fskip, skip_rune=a.skip_rune,
        skip_on=a.skip_on, align=a.align, phrase=a.phrase, concat=a.concat,
        runes=a.runes, lines=a.lines, section=a.section, include_solved=include,
        baseline_trials=a.baseline, seed=a.seed,
    )
    print(
        f"crib drag  pages={a.pages}  units={result['n_units']}  placements={result['n_placements']}  "
        f"cribs={len(result['cribs'])}  modes={','.join(result['modes'])}  fskip={','.join(map(str, result['fskips']))}  "
        f"baseline={a.baseline}  seed={a.seed}"
    )
    print('Raw placements are complete. Ranking and z/p against random keys of the same length are information only; nothing is dropped.')
    print(f"placements with surprise_z >= 3: {len(result['beat_baseline'])} (information only)")

    show = result['ranked'] if a.print_all else result['ranked'][: max(0, a.top)]
    print()
    print(f"{'all' if a.print_all else 'top'} {len(show)} placements in full raw form:")
    for rec in show:
        print()
        print(format_placement(rec, rec.get('page', '')))

    if not a.print_all and result['n_placements'] > len(show):
        print()
        print(f"{result['n_placements'] - len(show)} further placements were kept; use --print-all or --out to write every one.")

    if a.out:
        os.makedirs(a.out, exist_ok=True)
        path = os.path.join(a.out, 'results.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            for rec in result['placements']:
                slim = dict(rec)
                # Keep full raw fields; drop bulky baseline sample arrays.
                fo = dict(slim.get('forensics') or {})
                feats = {}
                for k, v in (fo.get('features') or {}).items():
                    feats[k] = {kk: vv for kk, vv in v.items() if kk != 'samples'}
                fo['features'] = feats
                if 'neighbour' in fo:
                    fo['neighbour'] = {kk: vv for kk, vv in fo['neighbour'].items() if kk != 'samples'}
                slim['forensics'] = fo
                f.write(json.dumps(slim, ensure_ascii=False) + '\n')
        summary = os.path.join(a.out, 'summary.txt')
        with open(summary, 'w', encoding='utf-8') as f:
            f.write(f"crib drag pages={a.pages} placements={result['n_placements']}\n")
            f.write(f"surprise_z>=3: {len(result['beat_baseline'])}\n")
            for rec in result['ranked'][:50]:
                f.write('\n' + format_placement(rec, rec.get('page', '')) + '\n')
        print(f"\n{result['n_placements']} placements written to {path}")
    return 0


def handle_seqid(a):
    if a.file:
        text = open(a.file, encoding='utf-8').read()
        seq = parse_sequence(text)
    elif a.seq:
        seq = parse_sequence(' '.join(a.seq))
    else:
        seq = parse_sequence(sys.stdin.read())
    mod = None if str(a.mod).lower() in ('none', 'off', '') else int(a.mod)
    res = identify(seq, mod=mod, max_hits=None if a.all else a.max_hits)
    print(format_identify(res, show_all=bool(a.all)))
    if a.all:
        print(f"printed all {res['n_matches']} matches")
    elif res['n_matches'] > len(res['matches']):
        print(f"kept all {res['n_matches']} matches; printed {len(res['matches'])}. Use --all to print every match.")
    return 0
