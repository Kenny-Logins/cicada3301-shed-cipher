"""CLI for unknown-key search: hill climbing and simulated annealing."""
from __future__ import annotations

import sys

from .search import (
    default_outdir,
    format_search_report,
    list_spaces,
    log_tried,
    profile_search,
    search_pages,
    write_run_folder,
)


def add_search_parser(sub):
    p = sub.add_parser(
        'search',
        help='search unknown keys by hill climbing or simulated annealing',
    )
    p.add_argument('--pages', default='16-20',
                   help='37 | 16-71 | 17,29,37 | all | unsolved | primes | lp2:21  (default 16-20)')
    p.add_argument('--include-solved', action='store_true',
                   help='also run on already-solved master pages (1-15, 72, 73); excluded by default')
    p.add_argument('--concat', action='store_true', help='join the selected pages into one stream')
    p.add_argument('--runes', help='rune slice start:end')
    p.add_argument('--lines')
    p.add_argument('--section')
    p.add_argument('--space', default='vigenere',
                   help='vigenere | substitution | columnar | sub_trans | autokey | stack')
    p.add_argument('--length', default=None,
                   help='key / primer / column length, or a range such as 4..8')
    p.add_argument('--mode', default='sub',
                   help='sub | add | beaufort | all  (vigenere, autokey, stack)')
    p.add_argument('--method', default='hc', choices=('hc', 'sa', 'hill', 'anneal'),
                   help='hc = hill climbing with random restarts; sa = simulated annealing')
    p.add_argument('--restarts', type=int, default=16, help='random restarts (split across lengths)')
    p.add_argument('--iters', type=int, default=2000, help='iterations per restart')
    p.add_argument('--seed', type=int, default=3301, help='RNG seed; same seed gives the same search')
    p.add_argument('--time', type=float, default=None, dest='time_limit',
                   help='optional time budget in seconds per restart')
    p.add_argument('--workers', type=int, default=1, help='processes for independent restarts')
    p.add_argument('--top', type=int, default=5, dest='top_k',
                   help='top K distinct plaintexts kept per page (every restart best is still logged)')
    p.add_argument('--nulls', type=int, default=8,
                   help='shuffled-ciphertext repeats of the same search (0 = skip). Information only')
    p.add_argument('--crib-bonus', type=float, default=0.0, dest='crib_weight',
                   help='fitness bonus weight for Cicada cribs (0 = off)')
    p.add_argument('--word-bonus', type=float, default=0.0, dest='word_weight',
                   help='fitness bonus weight for dictionary words (0 = off; slower)')
    p.add_argument('--cribs', default=None, help='default Cicada cribs, or a comma list')
    p.add_argument('--schedule', default='geometric', choices=('geometric', 'linear'),
                   help='annealing temperature schedule')
    p.add_argument('--t0', type=float, default=0.4, help='starting temperature for annealing')
    p.add_argument('--tmin', type=float, default=0.01, help='final temperature for annealing')
    p.add_argument('--alpha', type=float, default=None,
                   help='optional geometric cooling factor per iteration (overrides t0->tmin curve)')
    p.add_argument('--loops', type=int, default=1, help='stack: number of keyed loops')
    p.add_argument('--policy', default='every', help='stack skip policy: none | every | first | last')
    p.add_argument('--r', default='0', dest='skip_rune',
                   help='stack skip rune 0..28, or all to search it')
    p.add_argument('--source', default='cipher', help='autokey source: cipher | plain')
    p.add_argument('--plus', type=int, default=0, help='autokey plus value')
    p.add_argument('--transform', default='none', help='stack pre-transform: none | atbash | caesar')
    p.add_argument('--caesar', type=int, default=0)
    p.add_argument('--offsets', default='0', help='stack key rotation, one value or one per loop joined with +')
    p.add_argument('--out', help='output folder (default lpk_runs/search-TIMESTAMP)')
    p.add_argument('--tried-log', help='path to tried_log.json')
    p.add_argument('--no-log-tried', action='store_true', help='do not write this run to tried_log.json')
    p.add_argument('--quiet', action='store_true', help='suppress progress lines')
    p.add_argument('--profile', action='store_true',
                   help='measure decrypt+fitness keys/second for --space and exit')
    p.add_argument('--list-spaces', action='store_true', help='print the key-space names and exit')
    return p


def handle_search(a):
    if a.list_spaces:
        print('key spaces: ' + ', '.join(list_spaces()))
        return 0
    if a.profile:
        length = a.length if a.length is not None else (6 if a.space in ('columnar', 'sub_trans') else 7)
        extra = {}
        if a.space in ('vigenere', 'autokey', 'stack', 'beaufort'):
            extra['mode'] = a.mode if a.mode != 'all' else 'sub'
        if a.space == 'autokey':
            extra['source'] = a.source
            extra['plus'] = a.plus
        if a.space == 'stack':
            extra.update(loops=a.loops, policy=a.policy, skip_rune=a.skip_rune,
                         transform=a.transform, caesar=a.caesar, offsets=a.offsets)
        info = profile_search(space=a.space, length=length, **extra)
        print(
            f"profile space={info['space']} n={info['n']} text_len={info['text_len']} "
            f"elapsed={info['elapsed']:.4f}s  {info['keys_per_second']:.0f} keys/s  seed={info['seed']}"
        )
        return 0

    method = a.method
    if method == 'hill':
        method = 'hc'
    if method == 'anneal':
        method = 'sa'

    def progress(msg):
        if not a.quiet:
            print(msg, file=sys.stderr, flush=True)

    search_skip = str(a.skip_rune).strip().lower() in ('all', '*', 'search')
    skip_rune = a.skip_rune if search_skip else int(a.skip_rune)

    result = search_pages(
        pages=a.pages,
        space=a.space,
        include_solved=bool(a.include_solved),
        concat=bool(a.concat),
        runes=a.runes,
        lines=a.lines,
        section=a.section,
        nulls=int(a.nulls),
        seed=int(a.seed),
        progress=progress,
        length=a.length,
        mode=a.mode,
        method=method,
        restarts=int(a.restarts),
        iters=int(a.iters),
        time_limit=a.time_limit,
        workers=int(a.workers),
        top_k=int(a.top_k),
        crib_weight=float(a.crib_weight),
        word_weight=float(a.word_weight),
        cribs=a.cribs if a.cribs else (True if a.crib_weight else None),
        schedule=a.schedule,
        t0=float(a.t0),
        tmin=float(a.tmin),
        alpha=a.alpha,
        loops=int(a.loops),
        policy=a.policy,
        skip_rune=skip_rune,
        search_skip=search_skip,
        source=a.source,
        plus=int(a.plus),
        transform=a.transform,
        caesar=int(a.caesar),
        offsets=a.offsets,
    )
    if not result['units']:
        return 1

    print(format_search_report(result), end='')

    outdir = a.out or default_outdir('search')
    config = dict(
        kind='search', pages=a.pages, include_solved=bool(a.include_solved),
        concat=bool(a.concat), runes=a.runes, lines=a.lines, section=a.section,
        space=a.space, length=a.length, mode=a.mode, method=method,
        restarts=a.restarts, iters=a.iters, seed=a.seed, time_limit=a.time_limit,
        workers=a.workers, top_k=a.top_k, nulls=a.nulls,
        crib_weight=a.crib_weight, word_weight=a.word_weight, cribs=a.cribs,
        schedule=a.schedule, t0=a.t0, tmin=a.tmin, alpha=a.alpha,
        loops=a.loops, policy=a.policy, skip_rune=a.skip_rune,
        source=a.source, plus=a.plus, transform=a.transform, offsets=a.offsets,
    )
    write_run_folder(result, outdir, config=config)
    logged = 0
    if not a.no_log_tried:
        logged = log_tried(result, tried_log=a.tried_log)
    print(f"\n{sum(len(u.get('top') or []) for u in result['units'])} kept solutions. Folder: {outdir}"
          + (f"  tried-log entries written: {logged}" if logged else ''))
    return 0
