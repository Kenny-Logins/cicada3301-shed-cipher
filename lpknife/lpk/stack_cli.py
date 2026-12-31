"""CLI for the per-loop skip stack: full raw outputs, IoC diagnostics, baseline ranking."""
from __future__ import annotations

import json
import os
import sys
import time

from . import data
from .stack import (
    format_stack_row,
    parse_keys,
    parse_modes,
    parse_offsets,
    parse_policy,
    parse_transform,
    rank_per_loop_skip_stack,
)


def add_stack_parser(sub):
    p = sub.add_parser(
        'stack',
        help='per-loop skip multi-key stack, with IoC diagnostics and a random-key baseline',
    )
    p.add_argument('--pages', default='37',
                   help='37 | 16-71 | 17,29,37 | all | unsolved | primes | lp2:21')
    p.add_argument('--include-solved', action='store_true',
                   help='also run on already-solved master pages (1-15, 72, 73); excluded by default')
    p.add_argument('--concat', action='store_true', help='join the selected pages into one stream')
    p.add_argument('--continue-key', action='store_true', dest='continue_key',
                   help='continue each loop key across the selected pages in order')
    p.add_argument('--runes', help='rune slice start:end')
    p.add_argument('--lines')
    p.add_argument('--section')
    p.add_argument('--keys', default='SHEDOUROWN+SHEDOUROWN',
                   help='loop keys joined with + (Latin GP words or index lists)')
    p.add_argument('--modes', default='sub',
                   help='sub|add|beaufort per loop, joined with +')
    p.add_argument('--offsets', default='0', help='rotation of each key, joined with +')
    p.add_argument('--policy', default='every', help='none | every | first | last')
    p.add_argument('--r', default='all',
                   help='skip rune: all (0..28), one index, a list, or a range. Ignored when policy=none')
    p.add_argument('--transform', default='none', help='none | atbash | caesar | shift 0..28')
    p.add_argument('--caesar', type=int, default=0, help='Caesar shift when --transform caesar')
    p.add_argument('--new-index0', action='store_true', dest='new_index0',
                   help='set r to the rune that maps to index 0 after the pre-transform')
    p.add_argument('--baseline', type=int, default=1000,
                   help='random matched stacks per page (0 = no baseline). Default 1000')
    p.add_argument('--seed', type=int, default=3301, help='baseline RNG seed')
    p.add_argument('--rank', choices=('z', 'percentile', 'none'), default='z',
                   help='print a ranking line by per-page z or percentile (outputs are never dropped)')
    p.add_argument('--out', help='write results.jsonl and summary.txt under this folder')
    return p


def _units(pages, concat, runes, lines, section, include_solved):
    if '+' in str(pages):
        groups = data.ordered_groups(pages, include_solved=include_solved)
    else:
        nums = data.select_pages(pages, include_solved=include_solved)
        groups = [nums] if concat and nums else [[n] for n in nums]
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


def handle_stack(a):
    include = bool(a.include_solved)
    continue_key = bool(getattr(a, 'continue_key', False))
    units = _units(a.pages, a.concat or continue_key, a.runes, a.lines, a.section, include)
    if not units:
        return 1
    if continue_key and not a.concat:
        print('continue-key: stack keystream continues across the selected pages in order')

    keys = parse_keys(a.keys)
    n = len(keys)
    modes = parse_modes(a.modes, n)
    offsets = parse_offsets(a.offsets, n)
    policy = parse_policy(a.policy)
    kind, shift = parse_transform(a.transform, a.caesar)
    transform = kind if kind != 'caesar' else 'caesar'
    skip_runes = None if str(a.r).strip().lower() in ('all', '*') else a.r
    if a.new_index0:
        skip_runes = None

    ranked = []
    records = []
    print(
        f"per-loop skip stack  keys={a.keys}  modes={'+'.join(modes)}  offsets={'+'.join(map(str, offsets))}  "
        f"policy={policy}  r={a.r}  transform={transform if transform != 'caesar' else f'caesar{shift}'}  "
        f"new_index0={bool(a.new_index0)}  baseline={a.baseline}  seed={a.seed}"
    )
    print('Raw outputs below are complete. Chance baselines are information only; nothing is dropped.')

    for u in units:
        ranked_one = rank_per_loop_skip_stack(
            u['vals'], keys, modes=modes, offsets=offsets, policy=policy,
            transform=transform, caesar=shift, new_index0=a.new_index0,
            skip_runes=skip_runes, trials=a.baseline, seed=a.seed, page=u['pages'][0],
            seps=u['seps'],
        )
        ranked.append((u, ranked_one))
        print()
        print(f"=== page {u['label']}  ({len(u['vals'])} runes) ===")
        for row in ranked_one['rows']:
            print(format_stack_row(row, u['label']))
            print()
            rec = dict(
                page=u['label'], pages=u['pages'],
                keys=a.keys, modes=modes, offsets=offsets, policy=policy,
                skip_rune=row['skip_rune'], transform=row['transform'],
                new_index0=bool(a.new_index0),
                iocs=row['iocs'], quad=row['quad'],
                text=row['score'].get('text'),
                indices=row['final'],
                stages=row['stages'],
                near_miss=row['near_miss'],
                near_miss_info=row['near_miss_info'],
                score={k: row['score'].get(k) for k in
                       ('quad', 'ioc', 'words', 'cribs', 'printable', 'near_miss', 'text')},
            )
            records.append(rec)
        if a.baseline:
            z = ranked_one['z']
            pct = ranked_one['percentile']
            print(
                f"page {u['label']} ranking  max-over-r={ranked_one['stat']:.6f}  "
                f"best_r={ranked_one['best']['skip_rune'] if policy != 'none' and not a.new_index0 else '-'}  "
                f"z={z:.6f}  percentile={pct:.6f}  "
                f"baseline mean={ranked_one['mean']:.6f} sd={ranked_one['sd']:.6f}  "
                f"n={a.baseline} seed={a.seed}"
            )
            print('baseline max-over-r scores (information only):')
            print(' '.join(f'{x:.6f}' for x in ranked_one['baseline']))

    if a.rank != 'none' and a.baseline and ranked:
        keyfn = (lambda item: item[1]['z']) if a.rank == 'z' else (lambda item: item[1]['percentile'])
        order = sorted(ranked, key=keyfn, reverse=True)
        print()
        print(f'Pages ranked by per-page {a.rank} (information only; every page stays above):')
        for u, info in order:
            print(
                f"  page {u['label']}  {a.rank}="
                f"{(info['z'] if a.rank == 'z' else info['percentile']):.6f}  "
                f"stat={info['stat']:.6f}  text={info['best']['score'].get('text')}"
            )

    if a.out:
        os.makedirs(a.out, exist_ok=True)
        path = os.path.join(a.out, 'results.jsonl')
        with open(path, 'w', encoding='utf-8') as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        summary = os.path.join(a.out, 'summary.txt')
        with open(summary, 'w', encoding='utf-8') as f:
            f.write(f'stack run {time.strftime("%Y-%m-%d %H:%M:%S")}\n')
            f.write(f'pages={a.pages} keys={a.keys} modes={a.modes} policy={a.policy} r={a.r}\n')
            f.write(f'{len(records)} outputs written to results.jsonl\n')
        print(f'\n{len(records)} outputs. Folder: {a.out}')
    else:
        print(f'\n{len(records)} outputs.')
    return 0
