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
from .nearmiss import (
    GARBLED_QUAD,
    readable_quad_threshold,
    MAX_PERIOD,
    MIN_COL_LEN,
    MIN_LEN,
    Z_ENGLISH_MAX,
    Z_RANDOM_MIN,
    _model_for,
    _sd_at,
    detect,
    is_quad_pass,
    is_readable,
    short_quad_threshold,
)
from .nearmiss_stats import (
    add_counts,
    apply_family_correction,
    compare_counts,
    compare_summed_variants,
    empty_counts,
    hint_bucket,
)
from .runkey_lib import load_key, resolve_ids, text_meta
from .score import GP_LETTER, LAT, score, scorer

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
                near_miss_info=sc.get('near_miss_info'),
                readable=bool(sc.get('readable')), quad_pass=bool(sc.get('quad_pass')))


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


def _english_like_mask(ioc, n, model):
    """Vectorised copy of nearmiss._english_like for an array of IoC values."""
    ioc = np.asarray(ioc, dtype=np.float64)
    if n < MIN_LEN:
        return np.zeros(len(ioc), dtype=bool)
    mu = model['mean']
    sd_e = _sd_at(n, model['window']['n_ref'], model['window']['sd'])
    sd_r = _sd_at(n, model['random_window']['n_ref'], model['random_window']['sd'])
    z_eng = (ioc - mu) / (sd_e if sd_e else 1e-12)
    z_rnd = (ioc - 1.0) / (sd_r if sd_r else 1e-12)
    return (z_rnd >= Z_RANDOM_MIN) & (np.abs(z_eng) <= Z_ENGLISH_MAX)


def _quad_pass_mask(quads):
    quads = np.asarray(quads, dtype=np.float64)
    return (~np.isnan(quads)) & (quads >= GARBLED_QUAD)


def _readable_mask(quads, like, n):
    """Vectorised form of nearmiss.is_readable for GP rune rows of length n."""
    quads = np.asarray(quads, dtype=np.float64)
    scored = ~np.isnan(quads)
    if n < MIN_LEN:
        thr = short_quad_threshold(n, 'gp29')
        if thr is None:
            return np.zeros(len(quads), dtype=bool)
        return scored & (quads >= float(thr))
    return scored & (quads >= readable_quad_threshold(n)) & np.asarray(like, dtype=bool)


def _periodic_candidate_mask(plain, iocs, like, model):
    """Rows whose column IoC could raise the leftover-polyalphabetic flag."""
    n = plain.shape[1]
    hit = np.zeros(plain.shape[0], dtype=bool)
    bump = 0.15
    for period in range(2, MAX_PERIOD + 1):
        if n // period < MIN_COL_LEN:
            continue
        cols = [plain[:, i::period] for i in range(period)]
        col_len = min(col.shape[1] for col in cols)
        col_iocs = np.mean(np.stack([_ioc_scores(col) for col in cols], axis=0), axis=0)
        col_like = _english_like_mask(col_iocs, col_len, model)
        hit |= col_like & ((~like) | (col_iocs > iocs + bump))
    return hit


def _plain_chunk(cipher, windows, mode, skip, mask):
    active = cipher[mask]
    plain_active = apply_mode_arr(active, windows, mode)
    if skip is None:
        return plain_active
    plain = np.repeat(cipher[None, :], len(windows), axis=0)
    plain[:, mask] = plain_active
    return plain


def _detect_plain_row(plain_row, seps, page, quad):
    seq = [int(v) for v in plain_row]
    stream = Stream('num', seq, mod=MOD, seps=seps, tag='rune', page=page)
    info = detect(stream, {'quad': None if quad is None or (isinstance(quad, float) and math.isnan(quad)) else float(quad)})
    text = ''.join(LAT[v] for v in seq)
    return seq, text, info


def scan_near_misses(cipher, seps, key, modes=None, skips=None, stride=1,
                     max_offsets=None, top=20, page=None, chunk=20000):
    """Run the near-miss detector on every running-key decrypt.

    Returns complete counts plus the top ``top`` near-miss decrypts by quadgram
    (``top=0`` keeps every flagged decrypt). Nothing is dropped from the counts.
    """
    modes = parse_modes(modes)
    skips = parse_skips(skips)
    stride = max(1, int(stride))
    keep_all = int(top) == 0
    keep_n = None if keep_all else max(1, int(top))
    c = np.asarray([int(x) % MOD for x in cipher], dtype=np.int16)
    key = np.asarray(key, dtype=np.int16)
    model = _model_for('gp29')
    totals = empty_counts()
    variants = []
    hits = []
    readable_hits = []
    t0 = time.perf_counter()
    page0 = None if not page else (page[0] if isinstance(page, (list, tuple)) else page)

    def consider(rec):
        hits.append(rec)
        if keep_all:
            return
        hits.sort(key=lambda r: (-(r.get('quad') if r.get('quad') is not None else -99.0),
                                 r.get('offset', 0)))
        del hits[keep_n:]

    for skip in skips:
        mask = _active_mask(c, skip)
        active = c[mask]
        windows, offsets = _windows(key, len(active), stride, max_offsets)
        if len(offsets) == 0:
            for mode in modes:
                variants.append(dict(mode=mode, skip=skip, **empty_counts()))
            continue
        for mode in modes:
            counts = empty_counts()
            for s0 in range(0, len(offsets), int(chunk)):
                w = windows[s0:s0 + int(chunk)]
                off = offsets[s0:s0 + int(chunk)]
                plain = _plain_chunk(c, w, mode, skip, mask)
                quads = _quad_scores(plain)
                iocs = _ioc_scores(plain)
                n = plain.shape[1]
                like = _english_like_mask(iocs, n, model)
                garbled = np.isnan(quads) | (quads < GARBLED_QUAD)
                quad_pass = _quad_pass_mask(quads)
                readable = _readable_mask(quads, like, n)
                period_hit = _periodic_candidate_mask(plain, iocs, like, model)
                cand = garbled & (like | period_hit)
                counts['n'] += len(off)
                counts['quad_pass'] += int(quad_pass.sum())
                counts['readable'] += int(readable.sum())
                for i in np.nonzero(readable)[0]:
                    seq = [int(v) for v in plain[i]]
                    readable_hits.append(dict(
                        mode=mode, skip=skip, offset=int(off[i]),
                        quad=None if np.isnan(quads[i]) else float(quads[i]),
                        ioc=float(iocs[i]),
                        plain=seq,
                        text=''.join(LAT[v] for v in seq),
                        readable=True,
                        quad_pass=True,
                    ))
                for i in np.nonzero(cand)[0]:
                    seq, text, info = _detect_plain_row(plain[i], seps, page0, quads[i])
                    if not info.get('near_miss'):
                        continue
                    bucket = hint_bucket(info.get('hint_kind'))
                    counts['near_miss'] += 1
                    counts[bucket] += 1
                    rec = dict(
                        mode=mode,
                        skip=skip,
                        offset=int(off[i]),
                        quad=None if np.isnan(quads[i]) else float(quads[i]),
                        ioc=float(iocs[i]),
                        plain=seq,
                        text=text,
                        near_miss=True,
                        near_miss_info={k: info[k] for k in (
                            'alphabet', 'n', 'ioc', 'mean_english', 'z_english', 'z_random',
                            'english_like', 'garbled', 'hint', 'hint_kind', 'periodic',
                            'reason', 'view', 'entropy') if k in info},
                        hint_kind=info.get('hint_kind'),
                    )
                    consider(rec)
            add_counts(totals, counts)
            variants.append(dict(mode=mode, skip=skip, **counts))
    hits.sort(key=lambda r: (-(r.get('quad') if r.get('quad') is not None else -99.0),
                             r.get('offset', 0)))
    # Rescore kept hits so printed text keeps page separators, matching other decrypts.
    rescored = []
    for rec in hits:
        full = score_decrypt(cipher, seps, key, rec['offset'], rec['mode'], rec['skip'],
                             page=page0)
        rescored.append({**rec, **full, 'hint_kind': (full.get('near_miss_info') or {}).get('hint_kind')})
    hits = rescored
    readable_rescored = []
    for rec in readable_hits:
        full = score_decrypt(cipher, seps, key, rec['offset'], rec['mode'], rec['skip'],
                             page=page0)
        readable_rescored.append({**rec, **full})
    readable_hits = readable_rescored
    elapsed = time.perf_counter() - t0
    return dict(
        **totals,
        variants=variants,
        hits=hits,
        hits_kept=len(hits),
        readable_hits=readable_hits,
        top=0 if keep_all else keep_n,
        seconds=elapsed,
    )


def _numpy_decrypt(cipher, key, offset, mode, skip):
    """One running-key decrypt as a numpy row, including copied skip runes."""
    c = np.asarray(cipher, dtype=np.int16)
    k = np.asarray(key, dtype=np.int16)
    skip = parse_skip(skip)
    mode = parse_mode(mode)
    mask = _active_mask(c, skip)
    active = c[mask]
    window = k[int(offset):int(offset) + len(active)]
    plain_active = apply_mode_arr(active, window, mode)
    if skip is None:
        return plain_active
    plain = c.copy()
    plain[mask] = plain_active
    return plain


def _variant_id(mode, skip) -> str:
    return f"{mode}|{'none' if skip is None else skip}"


def _score_null_batch(plains, seps, page0, model):
    """Count readable / quad_pass / near-miss flags on a batch of null decrypts."""
    counts = empty_counts()
    if plains is None or len(plains) == 0:
        return counts
    plains = np.asarray(plains, dtype=np.int16)
    quads = _quad_scores(plains)
    iocs = _ioc_scores(plains)
    n = plains.shape[1]
    like = _english_like_mask(iocs, n, model)
    garbled = np.isnan(quads) | (quads < GARBLED_QUAD)
    quad_pass = _quad_pass_mask(quads)
    readable = _readable_mask(quads, like, n)
    period_hit = _periodic_candidate_mask(plains, iocs, like, model)
    cand = garbled & (like | period_hit)
    counts['n'] = int(len(plains))
    counts['quad_pass'] = int(quad_pass.sum())
    counts['readable'] = int(readable.sum())
    for i in np.nonzero(cand)[0]:
        quad = None if np.isnan(quads[i]) else float(quads[i])
        _seq, _text, info = _detect_plain_row(plains[i], seps, page0, quad)
        if not info.get('near_miss'):
            continue
        counts['near_miss'] += 1
        counts[hint_bucket(info.get('hint_kind'))] += 1
    return counts


def estimate_null_near_misses(cipher, keys, modes=None, skips=None, stride=1,
                              max_offsets=None, n_nulls=4096, seed=3301, page=None,
                              seps=None, min_null_hits=20, nulls_max=262144,
                              batch=4096):
    """Adaptive shuffled-ciphertext null sample, one sample per (mode, skip) variant.

    ``n_nulls`` is the starting sample for each variant. Sampling continues in
    seeded batches until that variant's near-miss hit count reaches
    ``min_null_hits`` or the sample reaches ``nulls_max``. ``min_null_hits=0``
    keeps a fixed sample of ``n_nulls``. Shuffle batches are shared across
    variants that are still sampling. Returns aggregated counts plus a
    ``variants`` map. Top-level ``n`` is the sum of the per-variant sample sizes.
    """
    n_nulls = int(n_nulls or 0)
    min_null_hits = max(0, int(min_null_hits or 0))
    nulls_max = max(n_nulls, int(nulls_max or 0))
    batch = max(1, int(batch or 1))
    counts = empty_counts()
    counts.update(cap_reached=False, min_null_hits=min_null_hits, nulls_max=nulls_max,
                  start_nulls=n_nulls, variants={}, per_variant=True)
    if n_nulls <= 0:
        return counts
    modes = parse_modes(modes)
    skips = parse_skips(skips)
    stride = max(1, int(stride))
    rng = np.random.default_rng(int(seed))
    c0 = np.asarray([int(x) % MOD for x in cipher], dtype=np.int16)
    key_list = [np.asarray(k, dtype=np.int16) for k in keys]
    if not key_list:
        return counts
    page0 = None if not page else (page[0] if isinstance(page, (list, tuple)) else page)
    seps = seps if seps is not None else [''] * len(c0)
    model = _model_for('gp29')
    states = []
    for skip in skips:
        active_len = int(_active_mask(c0, skip).sum())
        grids = []
        for key in key_list:
            _windows_unused, offsets = _windows(key, active_len, stride, max_offsets)
            if len(offsets):
                grids.append((key, offsets))
        if not grids:
            continue
        for mode in modes:
            vc = empty_counts()
            vc.update(cap_reached=False, min_null_hits=min_null_hits, nulls_max=nulls_max,
                      start_nulls=n_nulls, mode=mode, skip=skip, done=False)
            states.append(dict(mode=mode, skip=skip, grids=grids, counts=vc))
    if not states:
        return counts

    def variant_done(vc):
        if vc['n'] < n_nulls:
            return False
        if min_null_hits <= 0 or vc['near_miss'] >= min_null_hits:
            return True
        if vc['n'] >= nulls_max:
            vc['cap_reached'] = True
            return True
        return False

    while any(not variant_done(st['counts']) for st in states):
        active = [st for st in states if not variant_done(st['counts'])]
        # Draw one shared shuffle batch; each active variant decrypts it with
        # its own mode and skip handling.
        need = 0
        for st in active:
            vc = st['counts']
            if vc['n'] < n_nulls:
                need = max(need, min(batch, n_nulls - vc['n']))
            else:
                need = max(need, min(batch, nulls_max - vc['n']))
        need = max(1, need)
        order = np.argsort(rng.random((need, len(c0))), axis=1)
        shuffled = c0[order]
        for st in active:
            vc = st['counts']
            if vc['n'] < n_nulls:
                take = min(need, n_nulls - vc['n'])
            else:
                take = min(need, nulls_max - vc['n'])
            if take <= 0:
                continue
            plains = np.empty((take, len(c0)), dtype=np.int16)
            grids = st['grids']
            for i in range(take):
                key, offsets = grids[int(rng.integers(0, len(grids)))]
                offset = int(offsets[int(rng.integers(0, len(offsets)))])
                plains[i] = _numpy_decrypt(shuffled[i], key, offset, st['mode'], st['skip'])
            add_counts(vc, _score_null_batch(plains, seps, page0, model))
        for st in states:
            variant_done(st['counts'])

    any_cap = False
    for st in states:
        vc = st['counts']
        if min_null_hits > 0 and vc['near_miss'] < min_null_hits and vc['n'] >= nulls_max:
            vc['cap_reached'] = True
        vc['done'] = True
        counts['variants'][_variant_id(st['mode'], st['skip'])] = vc
        add_counts(counts, vc)
        any_cap = any_cap or bool(vc.get('cap_reached'))
    counts['cap_reached'] = any_cap
    return counts


def brute_near_miss_count(cipher, seps, key, modes=None, skips=None, stride=1,
                          max_offsets=None, page=None):
    """Slow reference count: decrypt and score every offset. Used by tests."""
    modes = parse_modes(modes)
    skips = parse_skips(skips)
    stride = max(1, int(stride))
    c = [int(x) % MOD for x in cipher]
    counts = empty_counts()
    page0 = None if not page else (page[0] if isinstance(page, (list, tuple)) else page)
    for skip in skips:
        active = [x for x in c if skip is None or x != skip]
        _w, offsets = _windows(key, len(active), stride, max_offsets)
        for mode in modes:
            for offset in offsets:
                full = score_decrypt(c, seps, key, int(offset), mode, skip, page=page0)
                counts['n'] += 1
                if full.get('quad_pass') or is_quad_pass(full.get('quad')):
                    counts['quad_pass'] += 1
                if full.get('readable') or is_readable(
                        full.get('quad'), n=len(full.get('plain') or []),
                        ioc=full.get('ioc'), alphabet='gp29'):
                    counts['readable'] += 1
                if full.get('near_miss'):
                    counts['near_miss'] += 1
                    kind = (full.get('near_miss_info') or {}).get('hint_kind')
                    counts[hint_bucket(kind)] += 1
    return counts


def sweep_pages(units, texts='all', modes=None, skips=None, stride=1, baseline=20,
                seed=3301, continue_key=False, max_offsets=None, top=5, workers=1,
                near_miss_top=20, near_miss_nulls=4096,
                near_miss_min_null_hits=20, near_miss_nulls_max=262144):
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
             bool(continue_key), None if joined is None else joined.get('spans'),
             near_miss_top)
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
    report_rows = []
    grand = empty_counts()
    for u in work:
        text_reports = by_page[u['label']]
        page_best = None
        page_seed = (int(seed) + 1000003 * (int(u['pages'][0]) if u.get('pages') else 0)) & 0xFFFFFFFF
        page_null = None
        for tr in text_reports:
            best = tr['best']
            if best and (page_best is None or (best.get('quad') or -99) > (page_best.get('quad') or -99)):
                page_best = {**best, 'text_id': tr['text_id'], 'z': tr['z'], 'percentile': tr['percentile']}
            scan = tr.get('near_miss_scan') or empty_counts()
            pair_counts = dict(n=scan.get('n', tr['n']), readable=scan.get('readable', 0),
                               quad_pass=scan.get('quad_pass', 0),
                               near_miss=scan.get('near_miss', 0),
                               polyalphabetic=scan.get('polyalphabetic', 0),
                               other=scan.get('other', 0))
            add_counts(grand, pair_counts)
            text_seed = (page_seed + 10007 * (sum(ord(ch) for ch in str(tr['text_id'])) % 9973)) & 0xFFFFFFFF
            null_counts = estimate_null_near_misses(
                u['vals'], [load_key(tr['text_id'])], modes=modes, skips=skips, stride=stride,
                max_offsets=max_offsets, n_nulls=near_miss_nulls, seed=text_seed,
                page=u['pages'], seps=u['seps'],
                min_null_hits=near_miss_min_null_hits, nulls_max=near_miss_nulls_max,
            )
            if page_null is None:
                page_null = null_counts
            variant_exps = []
            variant_rows = []
            for var in scan.get('variants') or []:
                vcounts = dict(n=var.get('n', 0), readable=var.get('readable', 0),
                               quad_pass=var.get('quad_pass', 0),
                               near_miss=var.get('near_miss', 0),
                               polyalphabetic=var.get('polyalphabetic', 0),
                               other=var.get('other', 0))
                vnull = (null_counts.get('variants') or {}).get(
                    _variant_id(var.get('mode'), var.get('skip')), empty_counts())
                vexp = compare_counts(vcounts, vnull, n_tests=1)
                variant_exps.append(vexp)
                variant_rows.append(dict(
                    page=u['label'], text_id=tr['text_id'], mode=var.get('mode'),
                    skip=var.get('skip'), **vcounts,
                    expectation=vexp, null_n=vnull.get('n', 0),
                ))
            if variant_exps:
                expectation = compare_summed_variants(variant_exps, n_tests=1, seed=int(seed))
            else:
                expectation = compare_counts(pair_counts, null_counts, n_tests=1)
            tr['near_miss_expectation'] = expectation
            tr['near_miss_null'] = null_counts
            report_rows.append(dict(
                page=u['label'], text_id=tr['text_id'], mode='all', skip='all',
                **pair_counts, expectation=expectation, null_n=null_counts.get('n', 0),
            ))
            report_rows.extend(variant_rows)
        pages_out.append(dict(unit=u, texts=text_reports, best=page_best,
                              continue_key=bool(continue_key),
                              near_miss_null=page_null or empty_counts()))

    n_tests = apply_family_correction(report_rows)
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
        near_miss_top=near_miss_top,
        near_miss_nulls=near_miss_nulls,
        near_miss_min_null_hits=near_miss_min_null_hits,
        near_miss_nulls_max=near_miss_nulls_max,
        near_miss_n_tests=n_tests,
        near_miss_totals=grand,
        near_miss_rows=report_rows,
    )


def _sweep_one_job(job):
    u, tid, modes, skips, stride, baseline, seed, max_offsets, top, continue_key, spans, near_miss_top = job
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
        near_miss_scan=scan_near_misses(
            u['vals'], u['seps'], key, modes=modes, skips=skips, stride=stride,
            max_offsets=max_offsets, top=near_miss_top, page=u['pages'],
        ) if sw['n'] else dict(**empty_counts(), variants=[], hits=[], hits_kept=0, top=near_miss_top, seconds=0.0),
    )


def _safe_meta(tid):
    try:
        return text_meta(tid)
    except KeyError:
        return dict(id=tid, title=tid, source='path', licence='')
