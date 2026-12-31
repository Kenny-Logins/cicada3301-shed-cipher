"""Unknown-key search: hill climbing and simulated annealing.

Public API
----------
``search_runes`` searches one ciphertext stream.
``search_pages`` applies the solved-page guard, then searches each selected page.
``profile_search`` measures decrypt+fitness evaluations per second.

The inner loop uses the fast quadgram fitness in ``search_score``. Kept results
are rescored with the full LPKnife scorer, including the NEAR-MISS flag.
A null comparison reruns the same search on shuffled ciphertext of the same
length. Ranking, z-scores and percentiles are information only; every kept
output is reported in full.
"""
from __future__ import annotations

import json
import math
import os
import random
import sys
import time
from typing import Callable, Dict, List, Optional, Sequence

from .core import Stream, load_all
from .data import (
    ROOT,
    load_unit,
    no_pages_message,
    ordered_groups,
    select_pages,
)
from .nearmiss import format_info, tag
from .score import score
from .search_score import fitness, latin_text, parse_cribs, quadgram_fast
from .search_spaces import SPACE_NAMES, expand_spaces, make_space, space_from_spec
from .tried import TriedLog, canonical_recipe

ProgressFn = Optional[Callable[[str], None]]


def _page_seed(seed: int, page) -> int:
    if page is None:
        return int(seed) & 0xFFFFFFFF
    try:
        p = int(page)
    except (TypeError, ValueError):
        p = abs(hash(str(page))) % 1000003
    return (int(seed) + 1000003 * p) & 0xFFFFFFFF


def _cool(method: str, schedule: str, t0: float, tmin: float, alpha: Optional[float], i: int, n: int) -> float:
    if method != 'sa':
        return 0.0
    n = max(int(n), 1)
    if schedule == 'linear':
        frac = min(1.0, i / n)
        return float(t0 + (tmin - t0) * frac)
    if alpha is not None:
        return float(max(tmin, t0 * (float(alpha) ** i)))
    # geometric from t0 to tmin over the iteration budget
    if t0 <= 0:
        return float(tmin)
    frac = min(1.0, i / n)
    return float(t0 * ((tmin / t0) ** frac))


def _accept(method: str, delta: float, temp: float, rng: random.Random) -> bool:
    if delta >= 0:
        return True
    if method != 'sa' or temp <= 0:
        return False
    try:
        return rng.random() < math.exp(delta / temp)
    except OverflowError:
        return delta > -1e-12


def _one_restart(payload: dict) -> dict:
    """One hill-climb or annealing restart. Top-level so multiprocessing can pickle it."""
    space = space_from_spec(payload['space'])
    cipher = payload['cipher']
    rng = random.Random(int(payload['seed']))
    method = payload['method']
    iters = int(payload['iters'])
    time_limit = payload.get('time_limit')
    crib_weight = float(payload.get('crib_weight') or 0.0)
    word_weight = float(payload.get('word_weight') or 0.0)
    cribs = payload.get('cribs')
    schedule = payload.get('schedule') or 'geometric'
    t0 = float(payload.get('t0') if payload.get('t0') is not None else 0.4)
    tmin = float(payload.get('tmin') if payload.get('tmin') is not None else 0.01)
    alpha = payload.get('alpha')

    t_start = time.perf_counter()
    key = space.random_key(rng)
    plain = space.decrypt(cipher, key)
    fit = fitness(plain, crib_weight, word_weight, cribs)
    best_key, best_plain, best_fit = space.copy_key(key), list(plain), fit
    evals = 1
    accepted = 0
    stopped = 'iters'
    for i in range(iters):
        if time_limit is not None and (time.perf_counter() - t_start) >= float(time_limit):
            stopped = 'time'
            break
        cand = space.neighbour(key, rng)
        cplain = space.decrypt(cipher, cand)
        cfit = fitness(cplain, crib_weight, word_weight, cribs)
        evals += 1
        temp = _cool(method, schedule, t0, tmin, alpha, i, iters)
        if _accept(method, cfit - fit, temp, rng):
            key, plain, fit = cand, cplain, cfit
            accepted += 1
            if fit > best_fit:
                best_key, best_plain, best_fit = space.copy_key(key), list(plain), fit
    # Substitution polish is useful when the fitness includes word/crib bonuses
    # that distinguish runes sharing a first letter (N/NG, O/OE, E/EO/EA).
    if hasattr(space, 'polish') and (crib_weight or word_weight):
        polished = space.polish(
            cipher, best_key,
            lambda seq: fitness(seq, crib_weight, word_weight, cribs),
        )
        pplain = space.decrypt(cipher, polished)
        pfit = fitness(pplain, crib_weight, word_weight, cribs)
        evals += 406
        if pfit >= best_fit:
            best_key, best_plain, best_fit = space.copy_key(polished), list(pplain), pfit
    elapsed = time.perf_counter() - t_start
    return dict(
        restart=int(payload['restart']),
        seed=int(payload['seed']),
        space=space.spec(),
        key=best_key,
        key_id=space.key_id(best_key),
        key_text=space.format_key(best_key),
        plain=best_plain,
        fitness=float(best_fit),
        quad=float(quadgram_fast(best_plain)),
        evals=evals,
        accepted=accepted,
        elapsed=elapsed,
        stopped=stopped,
        steps=space.as_steps(best_key),
        preserves_positions=bool(space.preserves_positions),
    )


def _latin_plain(seq: Sequence[int]) -> str:
    return latin_text(seq)


def _distinct_top(rows: List[dict], top_k: int) -> List[dict]:
    """Keep the best row for each distinct plaintext, then the top K. Nothing else is dropped from logs."""
    best_by_plain = {}
    for row in rows:
        token = tuple(row['plain'])
        prev = best_by_plain.get(token)
        if prev is None or row['fitness'] > prev['fitness'] or (
            row['fitness'] == prev['fitness'] and row['restart'] < prev['restart']
        ):
            best_by_plain[token] = row
    ranked = sorted(best_by_plain.values(), key=lambda r: (-r['fitness'], r['restart'], r['key_id']))
    if top_k is None or top_k <= 0:
        return ranked
    return ranked[: int(top_k)]


def _full_score(plain: Sequence[int], seps=None) -> dict:
    return score(Stream('num', list(plain), mod=29, seps=seps, tag='rune'))


def _attach_full(row: dict, seps=None) -> dict:
    use_seps = seps if row.get('preserves_positions') else None
    sc = _full_score(row['plain'], seps=use_seps)
    out = dict(row)
    out['score'] = sc
    out['text'] = sc.get('text') or _latin_plain(row['plain'])
    out['quad'] = sc.get('quad') if sc.get('quad') is not None else row.get('quad')
    out['ioc'] = sc.get('ioc')
    out['near_miss'] = bool(sc.get('near_miss'))
    out['near_miss_info'] = sc.get('near_miss_info')
    out['readable'] = bool(sc.get('readable'))
    out['quad_pass'] = bool(sc.get('quad_pass'))
    out['indices'] = list(row['plain'])
    return out


def _run_restarts(payloads: List[dict], workers: int, progress: ProgressFn, label: str) -> List[dict]:
    workers = max(1, int(workers or 1))
    n = len(payloads)
    results = []
    t0 = time.perf_counter()
    evals = 0
    if workers == 1 or n == 1:
        for i, p in enumerate(payloads, 1):
            row = _one_restart(p)
            results.append(row)
            evals += row['evals']
            if progress:
                elapsed = time.perf_counter() - t0
                rate = evals / elapsed if elapsed > 0 else 0.0
                best = max(r['fitness'] for r in results)
                progress(
                    f'{label}  restart {i}/{n}  best={best:.6f}  evals={evals}  '
                    f'{rate:.0f} keys/s  elapsed={elapsed:.2f}s'
                )
        results.sort(key=lambda r: r['restart'])
        return results

    import multiprocessing as mp
    ctx = mp.get_context('fork') if hasattr(os, 'fork') else mp.get_context()
    done = 0
    with ctx.Pool(processes=min(workers, n)) as pool:
        for row in pool.imap_unordered(_one_restart, payloads, chunksize=1):
            results.append(row)
            done += 1
            evals += row['evals']
            if progress:
                elapsed = time.perf_counter() - t0
                rate = evals / elapsed if elapsed > 0 else 0.0
                best = max(r['fitness'] for r in results)
                progress(
                    f'{label}  restart {done}/{n}  best={best:.6f}  evals={evals}  '
                    f'{rate:.0f} keys/s  elapsed={elapsed:.2f}s'
                )
    results.sort(key=lambda r: r['restart'])
    return results


def _payloads_for(cipher, spaces, *, method, restarts, iters, seed, time_limit,
                  crib_weight, word_weight, cribs, schedule, t0, tmin, alpha) -> List[dict]:
    payloads = []
    restart = 0
    # Split the restart budget across spaces (lengths / modes already expanded).
    n_spaces = max(1, len(spaces))
    base = max(1, int(restarts) // n_spaces)
    extra = max(0, int(restarts) - base * n_spaces)
    for si, space in enumerate(spaces):
        n = base + (1 if si < extra else 0)
        for j in range(n):
            payloads.append(dict(
                space=space.spec(),
                cipher=list(cipher),
                seed=(int(seed) + 10007 * restart + 17 * si) & 0xFFFFFFFF,
                restart=restart,
                method=method,
                iters=int(iters),
                time_limit=time_limit,
                crib_weight=crib_weight,
                word_weight=word_weight,
                cribs=cribs,
                schedule=schedule,
                t0=t0,
                tmin=tmin,
                alpha=alpha,
            ))
            restart += 1
    return payloads


def search_runes(
    cipher: Sequence[int],
    space: str = 'vigenere',
    *,
    length=None,
    mode: str = 'sub',
    method: str = 'hc',
    restarts: int = 16,
    iters: int = 2000,
    seed: int = 3301,
    time_limit: Optional[float] = None,
    workers: int = 1,
    top_k: int = 5,
    crib_weight: float = 0.0,
    word_weight: float = 0.0,
    cribs=None,
    schedule: str = 'geometric',
    t0: float = 0.4,
    tmin: float = 0.01,
    alpha: Optional[float] = None,
    seps=None,
    progress: ProgressFn = None,
    label: str = 'search',
    loops: int = 1,
    policy: str = 'every',
    skip_rune=0,
    search_skip: bool = False,
    source: str = 'cipher',
    plus: int = 0,
    transform: str = 'none',
    caesar: int = 0,
    offsets=0,
) -> dict:
    """Search one rune stream. Returns every restart best plus the top-K distinct plains."""
    method = str(method).strip().lower()
    if method in ('hill', 'climb', 'hillclimb', 'hill-climbing'):
        method = 'hc'
    if method in ('anneal', 'annealing', 'simulated_annealing', 'simulated-annealing'):
        method = 'sa'
    if method not in ('hc', 'sa'):
        raise ValueError('method must be hc (hill climbing) or sa (simulated annealing)')
    schedule = str(schedule).strip().lower()
    if schedule not in ('geometric', 'linear'):
        raise ValueError('schedule must be geometric or linear')
    cribs = parse_cribs(cribs) if not isinstance(cribs, list) else cribs
    spaces = expand_spaces(
        space, length=length, mode=mode, loops=loops, policy=policy,
        skip_rune=skip_rune, search_skip=search_skip, source=source, plus=plus,
        transform=transform, caesar=caesar, offsets=offsets,
    )
    cipher = [int(x) % 29 for x in cipher]
    payloads = _payloads_for(
        cipher, spaces, method=method, restarts=restarts, iters=iters, seed=seed,
        time_limit=time_limit, crib_weight=crib_weight, word_weight=word_weight,
        cribs=cribs, schedule=schedule, t0=t0, tmin=tmin, alpha=alpha,
    )
    t0s = time.perf_counter()
    rows = _run_restarts(payloads, workers, progress, label)
    elapsed = time.perf_counter() - t0s
    evals = sum(r['evals'] for r in rows)
    top = [_attach_full(r, seps=seps) for r in _distinct_top(rows, top_k)]
    best = top[0] if top else None
    return dict(
        cipher=cipher,
        length=len(cipher),
        space=space,
        method=method,
        restarts=len(payloads),
        iters=int(iters),
        seed=int(seed),
        workers=int(workers),
        top_k=int(top_k),
        elapsed=elapsed,
        evals=evals,
        keys_per_second=(evals / elapsed) if elapsed > 0 else 0.0,
        restarts_best=rows,
        top=top,
        best_fitness=(best['fitness'] if best else None),
        best_quad=(best['quad'] if best else None),
        best_text=(best['text'] if best else None),
        best_key=(best['key_text'] if best else None),
    )


def _null_stats(real_stat: float, baseline: Sequence[float]) -> dict:
    n = len(baseline)
    if n == 0:
        return dict(n=0, mean=None, sd=None, z=None, percentile=None, baseline=[])
    mean = sum(baseline) / n
    var = sum((x - mean) ** 2 for x in baseline) / n
    sd = math.sqrt(var)
    if sd == 0:
        z = 0.0 if real_stat == mean else (math.inf if real_stat > mean else -math.inf)
    else:
        z = (real_stat - mean) / sd
    percentile = sum(1 for x in baseline if x <= real_stat) / n
    return dict(n=n, mean=mean, sd=sd, z=z, percentile=percentile, baseline=list(baseline))


def _shuffle(cipher: Sequence[int], seed: int) -> List[int]:
    out = list(cipher)
    random.Random(int(seed) & 0xFFFFFFFF).shuffle(out)
    return out


def search_with_null(
    cipher: Sequence[int],
    *,
    nulls: int = 8,
    seed: int = 3301,
    progress: ProgressFn = None,
    label: str = 'search',
    seps=None,
    **kwargs,
) -> dict:
    """Run the search, then the same search on ``nulls`` shuffles of the ciphertext."""
    real = search_runes(cipher, seed=seed, progress=progress, label=label, seps=seps, **kwargs)
    baseline = []
    null_runs = []
    for i in range(int(nulls)):
        shuffled = _shuffle(cipher, seed + 900001 + 1009 * i)
        if progress:
            progress(f'{label}  null {i + 1}/{nulls}  shuffled ciphertext, same search budget')
        one = search_runes(
            shuffled, seed=seed + 5003 * (i + 1), progress=None,
            label=f'{label} null {i + 1}', seps=None, **kwargs,
        )
        stat = one['best_fitness'] if one['best_fitness'] is not None else -99.0
        baseline.append(float(stat))
        null_runs.append(dict(
            index=i, seed=seed + 5003 * (i + 1), best_fitness=stat,
            best_quad=one['best_quad'], best_key=one['best_key'], best_text=one['best_text'],
            evals=one['evals'], elapsed=one['elapsed'],
        ))
    real_stat = real['best_fitness'] if real['best_fitness'] is not None else -99.0
    stats = _null_stats(float(real_stat), baseline)
    real['null'] = dict(stats, runs=null_runs, note='same search on shuffled ciphertext; information only')
    # Attach the page-level null comparison to every kept result (information only).
    for row in real['top']:
        row['null_z'] = stats['z']
        row['null_percentile'] = stats['percentile']
        row['null_mean'] = stats['mean']
        row['null_sd'] = stats['sd']
    return real


def _units(pages, concat, runes, lines, section, include_solved):
    if '+' in str(pages):
        groups = ordered_groups(pages, include_solved=include_solved)
    else:
        nums = select_pages(pages, include_solved=include_solved)
        groups = [nums] if concat and nums else [[n] for n in nums]
    if not groups:
        print(no_pages_message(pages), file=sys.stderr, flush=True)
        return []
    out = []
    for g in groups:
        vals, seps = load_unit(g, runes, lines, section, include_solved=include_solved)
        if not vals:
            continue
        label = str(g[0]) if len(g) == 1 else '+'.join(map(str, g))
        out.append(dict(pages=g, label=label, vals=vals, seps=seps))
    return out


def search_pages(
    pages='16-20',
    space: str = 'vigenere',
    *,
    include_solved: bool = False,
    concat: bool = False,
    runes=None,
    lines=None,
    section=None,
    nulls: int = 8,
    seed: int = 3301,
    progress: ProgressFn = None,
    **kwargs,
) -> dict:
    """Search selected pages. Solved master pages 1-15, 72 and 73 stay excluded unless include_solved."""
    load_all()
    units = _units(pages, concat, runes, lines, section, include_solved)
    results = []
    for u in units:
        page_seed = _page_seed(seed, u['pages'][0] if len(u['pages']) == 1 else u['label'])
        label = f"page {u['label']}"
        if progress:
            progress(f'{label}  ({len(u["vals"])} runes)  space={space}')
        one = search_with_null(
            u['vals'], nulls=nulls, seed=page_seed, progress=progress, label=label,
            seps=u['seps'], space=space, **kwargs,
        )
        one['pages'] = u['pages']
        one['label'] = u['label']
        results.append(one)
    return dict(
        pages=pages,
        include_solved=bool(include_solved),
        space=space,
        seed=int(seed),
        nulls=int(nulls),
        units=results,
        n_units=len(results),
    )


def format_result_row(row: dict, page_label: str, rank: int) -> str:
    """Full raw report for one kept solution. Nothing is shortened."""
    lines = []
    q = row.get('quad')
    qtxt = 'n/a' if q is None else f'{q:.6f}'
    fit = row.get('fitness')
    ftxt = 'n/a' if fit is None else f'{fit:.6f}'
    sc = row.get('score') or {}
    nm = ''
    if row.get('near_miss'):
        nm = '  ' + tag(sc)
    lines.append(
        f"page {page_label}  rank {rank}  fitness={ftxt}  quad={qtxt}  "
        f"ioc={sc.get('ioc')}  words={sc.get('words')}  cribs={sc.get('cribs')}  "
        f"readable={bool(row.get('readable'))}  quad_pass={bool(row.get('quad_pass'))}{nm}"
    )
    lines.append(f"  key: {row.get('key_text')}")
    lines.append(f"  indices: {' '.join(map(str, row.get('indices') or row.get('plain') or []))}")
    lines.append(f"  plaintext: {row.get('text')}")
    if row.get('near_miss'):
        info = format_info(sc)
        if info:
            lines.append(info)
    elif sc.get('near_miss_info'):
        info = sc['near_miss_info']
        lines.append(
            f"  IoC diagnostics: ioc={info.get('ioc')} z_random={info.get('z_random')} "
            f"z_english={info.get('z_english')} english_like={info.get('english_like')} "
            f"hint={info.get('hint_kind')} reason={info.get('reason')}"
        )
    z = row.get('null_z')
    pct = row.get('null_percentile')
    if z is not None or pct is not None:
        ztxt = 'n/a' if z is None else (f'{z:.6f}' if math.isfinite(z) else str(z))
        ptxt = 'n/a' if pct is None else f'{pct:.6f}'
        lines.append(
            f"  null comparison (information only): z={ztxt}  percentile={ptxt}  "
            f"null_mean={row.get('null_mean')}  null_sd={row.get('null_sd')}"
        )
    return '\n'.join(lines)


def format_search_report(result: dict) -> str:
    lines = []
    lines.append(
        f"unknown-key search  space={result.get('space')}  seed={result.get('seed')}  "
        f"nulls={result.get('nulls')}  pages={result.get('pages')}"
    )
    lines.append('Raw outputs below are complete. Ranking, NEAR-MISS flags and null comparisons are information only; nothing is dropped.')
    for unit in result.get('units') or []:
        lines.append('')
        lines.append(
            f"=== page {unit['label']}  ({unit['length']} runes)  method={unit['method']}  "
            f"restarts={unit['restarts']}  iters={unit['iters']}  "
            f"evals={unit['evals']}  {unit['keys_per_second']:.0f} keys/s  elapsed={unit['elapsed']:.2f}s ==="
        )
        null = unit.get('null') or {}
        if null.get('n'):
            z = null.get('z')
            ztxt = 'n/a' if z is None else (f'{z:.6f}' if math.isfinite(z) else str(z))
            lines.append(
                f"null: n={null['n']} mean={null['mean']:.6f} sd={null['sd']:.6f}  "
                f"best_fitness={unit['best_fitness']:.6f}  z={ztxt}  percentile={null['percentile']:.6f}"
            )
            lines.append('null best fitness values (information only): ' + ' '.join(f'{x:.6f}' for x in null.get('baseline') or []))
        for i, row in enumerate(unit.get('top') or [], 1):
            lines.append(format_result_row(row, unit['label'], i))
            lines.append('')
        lines.append(f"Near-misses on kept results: {sum(1 for r in unit.get('top') or [] if r.get('near_miss'))}")
    return '\n'.join(lines).rstrip() + '\n'


def _jsonable_key(key):
    if hasattr(key, 'tolist'):
        return key.tolist()
    if isinstance(key, tuple):
        return [_jsonable_key(x) for x in key]
    if isinstance(key, list):
        return [_jsonable_key(x) for x in key]
    if isinstance(key, (int, float, str, bool)) or key is None:
        return key
    return str(key)


def write_run_folder(result: dict, outdir: str, config: Optional[dict] = None) -> str:
    os.makedirs(outdir, exist_ok=True)
    cfg = dict(config or {})
    cfg.setdefault('kind', 'search')
    with open(os.path.join(outdir, 'config.json'), 'w', encoding='utf-8') as f:
        json.dump(cfg, f, indent=1, ensure_ascii=False)
        f.write('\n')
    results_path = os.path.join(outdir, 'results.jsonl')
    tops = []
    with open(results_path, 'w', encoding='utf-8') as f:
        rid = 0
        for unit in result.get('units') or []:
            # Log every restart best in full, then the top-K distinct plains.
            for row in unit.get('restarts_best') or []:
                rid += 1
                rec = dict(
                    id=rid, kind='restart', pages=unit.get('pages'), unit=unit.get('label'),
                    restart=row.get('restart'), seed=row.get('seed'), space=row.get('space'),
                    key=_jsonable_key(row.get('key')), key_text=row.get('key_text'),
                    fitness=row.get('fitness'), quad=row.get('quad'),
                    plaintext=latin_text(row.get('plain') or []),
                    indices=list(row.get('plain') or []),
                    evals=row.get('evals'), elapsed=row.get('elapsed'),
                )
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
            for rank, row in enumerate(unit.get('top') or [], 1):
                rec = dict(
                    id=f"top-{unit.get('label')}-{rank}", kind='top', rank=rank,
                    pages=unit.get('pages'), unit=unit.get('label'),
                    key=_jsonable_key(row.get('key')), key_text=row.get('key_text'),
                    fitness=row.get('fitness'), quad=row.get('quad'),
                    plaintext=row.get('text'), indices=row.get('indices'),
                    ioc=row.get('ioc'), near_miss=row.get('near_miss'),
                    near_miss_info=row.get('near_miss_info'),
                    score={k: (row.get('score') or {}).get(k) for k in
                           ('quad', 'ioc', 'words', 'cribs', 'printable', 'near_miss', 'text', 'word_list', 'crib_list')},
                    null_z=row.get('null_z'), null_percentile=row.get('null_percentile'),
                    steps=row.get('steps'),
                )
                tops.append(rec)
    with open(os.path.join(outdir, 'top.json'), 'w', encoding='utf-8') as f:
        json.dump(tops, f, indent=1, ensure_ascii=False)
        f.write('\n')
    summary = format_search_report(result)
    with open(os.path.join(outdir, 'summary.md'), 'w', encoding='utf-8') as f:
        f.write(summary)
    return outdir


def log_tried(result: dict, tried_log=None, metric: str = 'quad') -> int:
    tlog = TriedLog(tried_log)
    items = []
    for unit in result.get('units') or []:
        pages = unit.get('pages') or []
        for row in unit.get('top') or []:
            steps = row.get('steps') or [{'step': 'search', 'params': {'key': row.get('key_text')}}]
            recipe = canonical_recipe(pages, steps)
            sc = dict(row.get('score') or {})
            items.append(dict(recipe=recipe, scores=sc, plaintext=row.get('text') or '', metric=metric))
    stored = tlog.record_many(items)
    return len(stored)


def default_outdir(name: str = 'search') -> str:
    return os.path.join(ROOT, 'lpk_runs', f"{name}-{time.strftime('%Y%m%d-%H%M%S')}")


def profile_search(space: str = 'vigenere', length=7, n: int = 20000, text_len: int = 260, seed: int = 3301, **params) -> dict:
    """Measure decrypt + fast fitness evaluations per second on a dummy stream."""
    rng = random.Random(int(seed))
    cipher = [rng.randrange(29) for _ in range(int(text_len))]
    sp = make_space(space, length=length, **params) if space != 'substitution' else make_space(space)
    key = sp.random_key(rng)
    # warmup
    for _ in range(50):
        fitness(sp.decrypt(cipher, key))
        key = sp.neighbour(key, rng)
    t0 = time.perf_counter()
    last = None
    for _ in range(int(n)):
        key = sp.neighbour(key, rng)
        last = fitness(sp.decrypt(cipher, key))
    elapsed = time.perf_counter() - t0
    rate = (n / elapsed) if elapsed > 0 else 0.0
    return dict(space=sp.spec(), n=int(n), text_len=int(text_len), elapsed=elapsed,
                keys_per_second=rate, last_fitness=last, seed=int(seed))


def list_spaces() -> List[str]:
    return list(SPACE_NAMES)
