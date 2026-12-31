"""CLI helper: run a chain with the key continued across pages."""
from __future__ import annotations

import json
import os
import sys
import time

from .continue_key import continue_chain
from . import data
from .engine import select_groups


def handle_continue_run(cfg, include_solved=False):
    pages = cfg.get('pages') or '37'
    groups, excluded = select_groups(pages, concat=False, include_solved=include_solved)
    if excluded:
        print(data.solved_notice(excluded), file=sys.stderr, flush=True)
    if not groups:
        print(data.no_pages_message(pages), file=sys.stderr, flush=True)
        return 1
    # Flatten groups in the order selected. '+' groups keep their written order.
    units = []
    for g in groups:
        if len(g) == 1:
            vals, seps = data.load_unit(g, cfg.get('runes'), cfg.get('lines'), cfg.get('section'),
                                        include_solved=include_solved)
            if vals:
                units.append(dict(pages=g, label=str(g[0]), vals=vals, seps=seps))
        else:
            # A '+' group is already a join; keep it as one unit, then continue across groups.
            vals, seps = data.load_unit(g, cfg.get('runes'), cfg.get('lines'), cfg.get('section'),
                                        include_solved=include_solved)
            if vals:
                units.append(dict(pages=g, label='+'.join(map(str, g)), vals=vals, seps=seps))
    steps = cfg.get('steps') or []
    if not steps and cfg.get('pipelines'):
        steps = cfg['pipelines'][0].get('steps') or []
    if not steps:
        print('continue-key needs --step or a preset with steps', file=sys.stderr)
        return 1
    print(
        f"continue-key  pages={'+'.join(u['label'] for u in units)}  steps={steps}"
    )
    print('Raw outputs below are complete. The keystream continues across these pages in order.')
    errors = {}
    packed = continue_chain(units, steps, errors)
    records = []
    for i, rec in enumerate(packed['results'], start=1):
        print()
        print(f"=== continued output {i}  steps={rec['steps']} ===")
        print('joined:')
        print(rec['joined_score'].get('text') or '')
        print('joined indices: ' + ' '.join(map(str, rec['joined'].data)))
        if rec['split_ok']:
            for p in rec['pages']:
                print(f"-- page {p['page']}  quad={p['score'].get('quad')}  ioc={p['score'].get('ioc')}"
                      + ('  NEAR-MISS' if p['score'].get('near_miss') else ''))
                print(p.get('text') or '')
                print('indices: ' + ' '.join(map(str, p['data'])))
                records.append(dict(
                    id=i, page=p['page'], pages=p['pages'], steps=rec['steps'],
                    text=p.get('text'), indices=p['data'],
                    quad=p['score'].get('quad'), ioc=p['score'].get('ioc'),
                    near_miss=p['score'].get('near_miss'),
                    near_miss_info=p['score'].get('near_miss_info'),
                    continue_key=True,
                ))
        else:
            print('output length changed; page split skipped. Joined output is above in full.')
            records.append(dict(
                id=i, page=packed['joined']['label'], pages=packed['joined']['pages'],
                steps=rec['steps'], text=rec['joined_score'].get('text'),
                indices=list(rec['joined'].data),
                quad=rec['joined_score'].get('quad'), ioc=rec['joined_score'].get('ioc'),
                continue_key=True, split_ok=False,
            ))
    if errors:
        print('errors:')
        for k, v in errors.items():
            print(f'  {k}: {v}')
    out = cfg.get('out')
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, 'results.jsonl'), 'w', encoding='utf-8') as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        print(f'\n{len(records)} outputs. Folder: {out}')
    else:
        print(f'\n{len(records)} outputs.')
    return 0
