"""Running-key decrypt, vectorised offset sweep, and shuffled-key baseline.

Modes (mod 29):
  sub      p = c - k
  add      p = c + k
  beaufort p = k - c

Skip: a chosen ciphertext rune is copied unchanged and the key does not advance.
``none`` uses every rune. ``f`` skips ciphertext F (index 0). An integer 0..28
skips that rune value.

The sweep scores every offset. Ranking and the shuffled baseline are information
only; nothing is dropped.
"""
from __future__ import annotations

import math
import time
from typing import Iterable, List, Optional, Sequence

import numpy as np

from .core import Stream
from .nearmiss import ioc_of
from .runkey_lib import load_key, resolve_ids, text_meta
from .score import GP_LETTER, score, scorer

MOD = 29
MODES = ('sub', 'add', 'beaufort')
SKIP_NONE = None


def parse_mode(mode) -> str:
    t = str(mode).strip().lower()
    alias = {'sub': 'sub', 'c-k': 'sub', 'add': 'add', 'c+k': 'add',
             'beaufort': 'beaufort', 'beau': 'beaufort', 'k-c': 'beaufort'}
    if t not in alias:
        raise ValueError(f'mode must be sub, add or beaufort, got {mode!r}')
    return alias[t]


def parse_modes(spec) -> List[str]:
    if spec is None or spec == '':
        return list(MODES)
    if isinstance(spec, (list, tuple)):
        return [parse_mode(x) for x in spec]
    return [parse_mode(x) for x in str(spec).split(',') if x.strip()]


def parse_skip(skip):
    if skip is None:
        return SKIP_NONE
    if isinstance(skip, (int, np.integer)) and not isinstance(skip, bool):
        r = int(skip)
        if not 0 <= r < MOD:
            raise ValueError(f'skip rune must be 0..28, got {skip!r}')
        return r
    t = str(skip).strip().lower()
    if t in ('', 'none', 'off', 'no', '-'):
        return SKIP_NONE
    if t in ('f', 'all', 'fskip'):
        return 0
    if t.isdigit():
        return parse_skip(int(t))
    raise ValueError(f'skip must be none, f, or a rune index 0..28, got {skip!r}')


def parse_skips(spec) -> List[Optional[int]]:
    if spec is None or spec == '':
        return [SKIP_NONE]
    if isinstance(spec, (list, tuple)):
        return [parse_skip(x) for x in spec]
    return [parse_skip(x) for x in str(spec).split(',') if x.strip()]


def apply_mode_arr(cipher, key, mode):
    mode = parse_mode(mode)
    c = np.asarray(cipher, dtype=np.int16)
    k = np.asarray(key, dtype=np.int16)
    if mode == 'sub':
        return (c - k) % MOD
    if mode == 'add':
        return (c + k) % MOD
    return (k - c) % MOD


def invert_mode(mode) -> str:
    mode = parse_mode(mode)
    if mode == 'sub':
        return 'add'
    if mode == 'add':
        return 'sub'
    return 'beaufort'


def _active_mask(cipher, skip):
    c = np.asarray(cipher, dtype=np.int16)
    if skip is None:
        return np.ones(len(c), dtype=bool)
    return c != int(skip)


def decrypt_running_key(cipher: Sequence[int], key: Sequence[int], offset: int = 0,
                        mode: str = 'sub', skip=None) -> List[int]:
    """Decrypt one ciphertext with a running key at ``offset``."""
    skip = parse_skip(skip)
    mode = parse_mode(mode)
    c = [int(x) % MOD for x in cipher]
    k = [int(x) % MOD for x in key]
    out = []
    j = int(offset)
    for x in c:
        if skip is not None and x == skip:
            out.append(x)
            continue
        if j < 0 or j >= len(k):
            raise ValueError('running key is too short for this offset and skip setting')
        out.append(int(apply_mode_arr([x], [k[j]], mode)[0]))
        j += 1
    return out


def encrypt_running_key(plain: Sequence[int], key: Sequence[int], offset: int = 0,
                        mode: str = 'sub', skip=None) -> List[int]:
    """Inverse of decrypt_running_key when skip positions match.

    Skip is decided on the plaintext rune. Decrypt skips the same rune value in
    the ciphertext. The two invert when encryption does not turn a non-skip
    plaintext rune into the skip rune. Position lists avoid that collision.
    """
    skip = parse_skip(skip)
    mode = parse_mode(mode)
    p = [int(x) % MOD for x in plain]
    k = [int(x) % MOD for x in key]
    out = []
    j = int(offset)
    for x in p:
        if skip is not None and x == skip:
            out.append(x)
            continue
        if j < 0 or j >= len(k):
            raise ValueError('running key is too short for this offset and skip setting')
        # encrypt uses the inverse operation, except Beaufort which is involutive
        if mode == 'sub':
            out.append((x + k[j]) % MOD)
        elif mode == 'add':
            out.append((x - k[j]) % MOD)
        else:
            out.append((k[j] - x) % MOD)
        j += 1
    return out


def _windows(key, length, stride, max_offsets=None):
    k = np.asarray(key, dtype=np.int16)
    if length <= 0:
        raise ValueError('empty active ciphertext')
    if len(k) < length:
        return np.zeros((0, length), dtype=np.int16), np.zeros(0, dtype=np.int32)
    view = np.lib.stride_tricks.sliding_window_view(k, length)
    offsets = np.arange(0, view.shape[0], int(stride), dtype=np.int32)
    if max_offsets is not None:
        offsets = offsets[:int(max_offsets)]
    return view[offsets], offsets


def _quad_scores(plain):
    """Mean quadgram score of each row. plain: (n, L) rune indices."""
    if plain.shape[1] < 4:
        return np.full(plain.shape[0], np.nan)
    letters = GP_LETTER[plain.astype(np.int64)]
    idx = (letters[:, :-3] * 17576 + letters[:, 1:-2] * 676
           + letters[:, 2:-1] * 26 + letters[:, 3:])
    table = scorer().quad
    return table[idx].mean(axis=1)


def _ioc_scores(plain):
    n, L = plain.shape
    if L < 2:
        return np.zeros(n, dtype=np.float64)
    counts = np.stack([(plain == i).sum(axis=1) for i in range(MOD)], axis=1).astype(np.float64)
    return (counts * (counts - 1)).sum(axis=1) / (L * (L - 1)) * MOD


def sweep_cipher(cipher: Sequence[int], key: Sequence[int], modes=None, skips=None,
                 stride: int = 1, max_offsets=None):
    """Score every offset. Returns a dict of arrays, one row per (mode, skip, offset)."""
    modes = parse_modes(modes)
    skips = parse_skips(skips)
    stride = max(1, int(stride))
    c = np.asarray([int(x) % MOD for x in cipher], dtype=np.int16)
    rows_mode, rows_skip, rows_off, rows_quad = [], [], [], []
    t0 = time.perf_counter()
    n_out = 0
    for skip in skips:
        mask = _active_mask(c, skip)
        active = c[mask]
        windows, offsets = _windows(key, len(active), stride, max_offsets)
        if len(offsets) == 0:
            continue
        for mode in modes:
            plain_active = apply_mode_arr(active, windows, mode)
            if skip is None:
                plain = plain_active
            else:
                plain = np.repeat(c[None, :], len(offsets), axis=0)
                plain[:, mask] = plain_active
            quads = _quad_scores(plain)
            n = len(offsets)
            rows_mode.append(np.full(n, modes.index(mode), dtype=np.int8))
            rows_skip.append(np.full(n, -1 if skip is None else skip, dtype=np.int16))
            rows_off.append(offsets)
            rows_quad.append(quads)
            n_out += n
    elapsed = time.perf_counter() - t0
    if n_out == 0:
        empty = np.zeros(0)
        return dict(mode=empty, skip=empty, offset=empty, quad=empty,
                    n=0, seconds=elapsed, per_second=0.0, modes=modes, skips=skips)
    mode_i = np.concatenate(rows_mode)
    return dict(
        mode=np.array([modes[i] for i in mode_i]),
        skip=np.concatenate(rows_skip),
        offset=np.concatenate(rows_off),
        quad=np.concatenate(rows_quad),
        n=n_out,
        seconds=elapsed,
        per_second=(n_out / elapsed) if elapsed > 0 else float('inf'),
        modes=modes,
        skips=skips,
    )


def best_index(sweep) -> Optional[int]:
    if sweep['n'] == 0:
        return None
    q = np.asarray(sweep['quad'], dtype=np.float64)
    q = np.where(np.isnan(q), -99.0, q)
    return int(np.argmax(q))


def row_at(sweep, i) -> dict:
    skip = int(sweep['skip'][i])
    return dict(
        mode=str(sweep['mode'][i]),
        skip=None if skip < 0 else skip,
        offset=int(sweep['offset'][i]),
        quad=None if np.isnan(sweep['quad'][i]) else float(sweep['quad'][i]),
    )


def score_decrypt(cipher, seps, key, offset, mode, skip, page=None) -> dict:
    plain = decrypt_running_key(cipher, key, offset, mode, skip)
    stream = Stream('num', plain, mod=MOD, seps=seps, tag='rune', page=page)
    sc = score(stream)
    return dict(plain=plain, score=sc, text=sc.get('text'), quad=sc.get('quad'),
                ioc=sc.get('ioc'), near_miss=bool(sc.get('near_miss')),
                near_miss_info=sc.get('near_miss_info'))


def _max_quad(sweep) -> float:
    i = best_index(sweep)
    if i is None:
        return float('-inf')
    q = sweep['quad'][i]
    return -99.0 if np.isnan(q) else float(q)


def shuffled_baseline(cipher, key, modes, skips, stride, trials, seed, max_offsets=None):
    """Max-over-sweep quad for ``trials`` shuffles of ``key``. Same max rule as the real sweep."""
    rng = np.random.default_rng(int(seed))
    key = np.asarray(key, dtype=np.int16)
    stats = []
    t0 = time.perf_counter()
    n_out = 0
    for _ in range(int(trials)):
        shuffled = key.copy()
        rng.shuffle(shuffled)
        sw = sweep_cipher(cipher, shuffled, modes=modes, skips=skips, stride=stride,
                          max_offsets=max_offsets)
        stats.append(_max_quad(sw))
        n_out += sw['n']
    elapsed = time.perf_counter() - t0
    return dict(stats=stats, seconds=elapsed, n=n_out,
                per_second=(n_out / elapsed) if elapsed > 0 else float('inf'))


def z_and_percentile(stat, baseline_stats):
    vals = [float(x) for x in baseline_stats if x is not None and math.isfinite(x)]
    if not vals:
        return None, None, None, None
    mu = sum(vals) / len(vals)
    if len(vals) < 2:
        sd = 1.0
    else:
        var = sum((x - mu) ** 2 for x in vals) / (len(vals) - 1)
        sd = math.sqrt(var) if var > 0 else 1e-12
    z = (float(stat) - mu) / sd
    pct = 100.0 * sum(1 for x in vals if x <= stat) / len(vals)
    return z, pct, mu, sd


def sweep_pages(units, texts='all', modes=None, skips=None, stride=1, baseline=20,
                seed=3301, continue_key=False, max_offsets=None, top=5, workers=1):
    """Sweep library texts over page units.

    ``units`` is a list of dicts with pages, label, vals, seps.
    If ``continue_key`` is true, the selected pages are joined in order and the
    keystream continues across the join; per-page slices of each top decrypt
    are still reported.
    """
    modes = parse_modes(modes)
    skips = parse_skips(skips)
    ids = resolve_ids(texts)
    t_all = time.perf_counter()
    n_all = 0

    work = list(units)
    joined = None
    if continue_key and units:
        from .continue_key import join_units
        joined, spans = join_units(units)
        joined['spans'] = spans
        work = [joined]

    jobs = [(u, tid, modes, skips, stride, baseline, seed, max_offsets, top,
             bool(continue_key), None if joined is None else joined.get('spans'))
            for u in work for tid in ids]
    workers = max(1, min(4, int(workers or 1)))
    if workers > 1 and len(jobs) > 1:
        import multiprocessing as mp
        with mp.Pool(workers) as pool:
            reports = pool.map(_sweep_one_job, jobs)
    else:
        reports = [_sweep_one_job(j) for j in jobs]

    by_page = {u['label']: [] for u in work}
    for rec in reports:
        n_all += rec['n'] + rec.get('baseline_n', 0)
        by_page[rec['page']].append(rec)

    pages_out = []
    for u in work:
        text_reports = by_page[u['label']]
        page_best = None
        for tr in text_reports:
            best = tr['best']
            if best and (page_best is None or (best.get('quad') or -99) > (page_best.get('quad') or -99)):
                page_best = {**best, 'text_id': tr['text_id'], 'z': tr['z'], 'percentile': tr['percentile']}
        pages_out.append(dict(unit=u, texts=text_reports, best=page_best,
                              continue_key=bool(continue_key)))

    elapsed = time.perf_counter() - t_all
    return dict(
        pages=pages_out,
        texts=ids,
        modes=modes,
        skips=skips,
        stride=stride,
        baseline=baseline,
        seed=seed,
        continue_key=bool(continue_key),
        outputs=n_all,
        seconds=elapsed,
        per_second=(n_all / elapsed) if elapsed > 0 else float('inf'),
    )


def _sweep_one_job(job):
    u, tid, modes, skips, stride, baseline, seed, max_offsets, top, continue_key, spans = job
    key = load_key(tid)
    sw = sweep_cipher(u['vals'], key, modes=modes, skips=skips, stride=stride,
                      max_offsets=max_offsets)
    base = None
    if baseline and sw['n']:
        base = shuffled_baseline(u['vals'], key, modes, skips, stride, baseline, seed,
                                 max_offsets=max_offsets)
    ranked_idx = []
    if sw['n']:
        q = np.where(np.isnan(sw['quad']), -99.0, sw['quad'])
        ranked_idx = list(np.argsort(-q)[:max(1, int(top))])
    tops = []
    for i in ranked_idx:
        meta = row_at(sw, int(i))
        full = score_decrypt(u['vals'], u['seps'], key, meta['offset'], meta['mode'],
                             meta['skip'], page=u['pages'][0])
        rec = {**meta, **full, 'text_id': tid}
        if continue_key and spans is not None:
            rec['page_slices'] = []
            for unit, a, b in spans:
                sl = full['plain'][a:b]
                sc = score(Stream('num', sl, mod=MOD, seps=unit['seps'], tag='rune',
                                  page=unit['pages'][0]))
                rec['page_slices'].append(dict(
                    page=unit['label'], pages=unit['pages'], plain=sl,
                    text=sc.get('text'), quad=sc.get('quad'), ioc=sc.get('ioc'),
                    near_miss=bool(sc.get('near_miss')),
                    near_miss_info=sc.get('near_miss_info'),
                ))
        tops.append(rec)
    best = tops[0] if tops else None
    z = pct = mu = sd = None
    if base and best and best.get('quad') is not None:
        z, pct, mu, sd = z_and_percentile(best['quad'], base['stats'])
    return dict(
        page=u['label'],
        text_id=tid,
        meta=_safe_meta(tid),
        key_length=len(key),
        n=sw['n'],
        seconds=sw['seconds'],
        per_second=sw['per_second'],
        best=best,
        tops=tops,
        z=z, percentile=pct, baseline_mean=mu, baseline_sd=sd,
        baseline_stats=None if not base else base['stats'],
        baseline_seconds=None if not base else base['seconds'],
        baseline_n=0 if not base else base['n'],
    )


def _safe_meta(tid):
    try:
        return text_meta(tid)
    except KeyError:
        return dict(id=tid, title=tid, source='path', licence='')
