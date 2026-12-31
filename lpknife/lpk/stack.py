"""Per-loop skip multi-key stack.

A stack applies keyed loops in sequence: key 1 turns the input into out1, key 2
turns out1 into out2, and so on. Each loop has its own mode, rotation offset and
key. Keys may repeat (a self-stack).

Skip rule: one rune value r (0..28). Whenever a loop's own input rune equals r,
that rune is copied unchanged and that loop's key does not advance. The test is
fresh on each loop's input, so a skipping stack cannot be collapsed into one key.

Skip policy: none, every loop, first loop only, or last loop only.

An optional transform runs before loop 1: Atbash (28-x) or Caesar shift s
(x+s mod 29). The new-index-0 option sets r to the rune that maps to index 0
after that transform (0 with no transform, 28 after Atbash, (-s) mod 29 after
Caesar s). Skip still compares each loop's own input to that r.

Public API: ``per_loop_skip_stack`` and ``rank_per_loop_skip_stack``.
"""
from __future__ import annotations

import math
import random
from typing import Iterable, List, Optional, Sequence, Tuple, Union

from .core import Stream
from .data import LAT, key_to_indices
from .nearmiss import ioc_of
from .score import score

MOD = 29

MODES = ('sub', 'add', 'beaufort')
POLICIES = ('none', 'every', 'first', 'last')
TRANSFORMS = ('none', 'atbash', 'caesar')

_MODE_ALIAS = {
    'sub': 'sub', 'c-k': 'sub', '0': 'sub',
    'add': 'add', 'c+k': 'add', '1': 'add',
    'beaufort': 'beaufort', 'beau': 'beaufort', 'k-c': 'beaufort', '2': 'beaufort',
}
_POLICY_ALIAS = {
    'none': 'none', 'p0': 'none', 'noskip': 'none', 'no': 'none', 'off': 'none',
    'every': 'every', 'all': 'every', 'p1': 'every', 'every_loop': 'every',
    'first': 'first', 'p2': 'first', 'loop1': 'first', 'loop1_only': 'first',
    'last': 'last', 'p3': 'last', 'last_loop': 'last', 'last_loop_only': 'last',
}

KeyLike = Union[str, Sequence[int]]
KeysLike = Union[str, Sequence[KeyLike]]


def _as_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    if v is None:
        return False
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    t = str(v).strip().lower()
    if t in ('1', 'true', 'yes', 'on'):
        return True
    if t in ('0', 'false', 'no', 'off', ''):
        return False
    raise ValueError(f'expected a boolean, got {v!r}')


def parse_mode(mode) -> str:
    t = str(mode).strip().lower()
    if t not in _MODE_ALIAS:
        raise ValueError(f'mode must be sub, add or beaufort, got {mode!r}')
    return _MODE_ALIAS[t]


def parse_policy(policy) -> str:
    t = str(policy).strip().lower()
    if t not in _POLICY_ALIAS:
        raise ValueError(f'policy must be none, every, first or last, got {policy!r}')
    return _POLICY_ALIAS[t]


def parse_transform(transform, caesar=0) -> Tuple[str, int]:
    """Return (kind, caesar_shift). kind is none, atbash or caesar."""
    if transform is None or transform is False:
        return 'none', 0
    if isinstance(transform, int) and not isinstance(transform, bool):
        s = int(transform) % MOD
        return ('none', 0) if s == 0 else ('caesar', s)
    t = str(transform).strip().lower()
    if t in ('', 'none', 'off', '0'):
        return 'none', 0
    if t in ('atbash', 'atb'):
        return 'atbash', 0
    if t.startswith('caesar'):
        rest = t[6:].lstrip(':').lstrip('=')
        s = int(rest) if rest else int(caesar)
        s %= MOD
        return ('none', 0) if s == 0 else ('caesar', s)
    if t.lstrip('-').isdigit():
        s = int(t) % MOD
        return ('none', 0) if s == 0 else ('caesar', s)
    raise ValueError(f'transform must be none, atbash, caesar or a shift 0..28, got {transform!r}')


def parse_one_key(key: KeyLike) -> List[int]:
    """Latin GP word, or a sequence / hyphen-separated list of rune indices."""
    if isinstance(key, str):
        t = key.strip()
        if not t:
            raise ValueError('empty key')
        if all(c.isdigit() or c in '-.,: ' for c in t) and any(c.isdigit() for c in t):
            parts = [p for p in t.replace(',', '-').replace('.', '-').replace(':', '-').replace(' ', '-').split('-') if p]
            out = [int(p) for p in parts]
        else:
            out = key_to_indices(t)
    else:
        out = [int(x) for x in key]
    if not out:
        raise ValueError('empty key')
    bad = [x for x in out if not 0 <= x < MOD]
    if bad:
        raise ValueError(f'key values must be rune indices 0..28, got {bad[:5]}')
    return out


def parse_keys(keys: KeysLike) -> List[List[int]]:
    """One key, or several keys joined with + (or given as a list of keys)."""
    if isinstance(keys, str):
        parts = [p.strip() for p in keys.replace('>', '+').split('+') if p.strip()]
        if not parts:
            raise ValueError('need at least one key')
        return [parse_one_key(p) for p in parts]
    seq = list(keys)
    if not seq:
        raise ValueError('need at least one key')
    if all(isinstance(x, int) and not isinstance(x, bool) for x in seq):
        return [parse_one_key(seq)]
    return [parse_one_key(k) for k in seq]


def _split_plus(value, n: int, parse, default, label: str) -> list:
    if value is None:
        items = [default]
    elif isinstance(value, str):
        items = [p.strip() for p in value.split('+') if p.strip()] or [default]
    elif isinstance(value, (list, tuple)):
        items = list(value) or [default]
    else:
        items = [value]
    parsed = [parse(x) for x in items]
    if len(parsed) == 1 and n > 1:
        parsed = parsed * n
    if len(parsed) != n:
        raise ValueError(f'{label} needs 1 value or {n} values (one per loop), got {len(parsed)}')
    return parsed


def parse_modes(modes, n: int) -> List[str]:
    return _split_plus(modes, n, parse_mode, 'sub', 'modes')


def parse_offsets(offsets, n: int) -> List[int]:
    def one(v):
        o = int(v)
        return o
    return _split_plus(offsets, n, one, 0, 'offsets')


def rune_mapping_to_zero(transform='none', caesar=0) -> int:
    """Rune index that the pre-transform sends to 0."""
    kind, shift = parse_transform(transform, caesar)
    if kind == 'atbash':
        return MOD - 1
    if kind == 'caesar':
        return (-shift) % MOD
    return 0


def apply_mode(mode: str, x: int, k: int, mod: int = MOD) -> int:
    mode = parse_mode(mode)
    if mode == 'sub':
        return (x - k) % mod
    if mode == 'add':
        return (x + k) % mod
    return (k - x) % mod


def apply_pretransform(runes: Sequence[int], transform='none', caesar=0, mod: int = MOD) -> List[int]:
    kind, shift = parse_transform(transform, caesar)
    data = [int(x) % mod for x in runes]
    if kind == 'atbash':
        return [(mod - 1 - x) % mod for x in data]
    if kind == 'caesar':
        return [(x + shift) % mod for x in data]
    return data


def _loop_skips(policy: str, loop: int, nloops: int) -> bool:
    if policy == 'every':
        return True
    if policy == 'first':
        return loop == 0
    if policy == 'last':
        return loop == nloops - 1
    return False


def apply_loop(inp: Sequence[int], key: Sequence[int], mode: str, offset: int,
               skip_rune: Optional[int], mod: int = MOD) -> List[int]:
    """One keyed loop. skip_rune None means no skip on this loop."""
    out = []
    j = 0
    L = len(key)
    off = int(offset) % L
    mode = parse_mode(mode)
    for x in inp:
        x = int(x) % mod
        if skip_rune is not None and x == skip_rune:
            out.append(x)
            continue
        out.append(apply_mode(mode, x, key[(off + j) % L], mod))
        j += 1
    return out


def ioc29(seq: Sequence[int], mod: int = MOD) -> float:
    """Normalized IoC (× mod). 1.0 is random for this alphabet."""
    return float(ioc_of(seq, mod))


def latin_text(seq: Sequence[int]) -> str:
    return ''.join(LAT[int(v) % MOD] for v in seq)


def _score_runes(seq: Sequence[int], seps=None) -> dict:
    return score(Stream('num', list(seq), mod=MOD, seps=seps, tag='rune'))


def per_loop_skip_stack(
    runes: Sequence[int],
    keys: KeysLike,
    modes: Union[str, Sequence] = 'sub',
    offsets: Union[str, int, Sequence] = 0,
    skip_rune: int = 0,
    policy: str = 'every',
    transform: Union[str, int] = 'none',
    caesar: int = 0,
    new_index0: bool = False,
    seps=None,
) -> dict:
    """Decrypt ``runes`` with a sequential multi-key stack and per-loop skip.

    Parameters
    ----------
    runes:
        Gematria Primus indices, 0..28.
    keys:
        One key or a stack of keys. Each key is a Latin GP word (``SHEDOUROWN``),
        a list of indices, or several keys joined with ``+``.
    modes:
        ``sub`` (c-k), ``add`` (c+k) or ``beaufort`` (k-c), one per loop or one
        value for every loop. Join several with ``+``.
    offsets:
        Rotation of each key (the first key symbol used). One per loop or one
        value for every loop.
    skip_rune:
        Rune value r, 0..28. Ignored when policy is ``none``, unless
        ``new_index0`` replaces it.
    policy:
        ``none``, ``every``, ``first`` or ``last``.
    transform:
        Pre-transform before loop 1: ``none``, ``atbash``, ``caesar``, or an
        integer Caesar shift.
    caesar:
        Shift used when transform is ``caesar``.
    new_index0:
        Set r to the rune that maps to index 0 after the pre-transform.
    seps:
        Optional page separators, kept on the scored final stream.

    Returns
    -------
    dict with ``final``, ``stages`` (post-transform text, then each loop output),
    ``iocs`` (normalized IoC ×29 of every stage), ``quad`` (final quadgram),
    ``score`` (full LPKnife score dict, including the NEAR-MISS flag),
    ``skip_rune``, ``policy``, ``modes``, ``offsets``, ``transform``.
    """
    parsed_keys = parse_keys(keys)
    n = len(parsed_keys)
    parsed_modes = parse_modes(modes, n)
    parsed_offsets = parse_offsets(offsets, n)
    policy = parse_policy(policy)
    kind, shift = parse_transform(transform, caesar)
    new_index0 = _as_bool(new_index0)
    r = rune_mapping_to_zero(kind if kind != 'caesar' else 'caesar', shift) if new_index0 else int(skip_rune)
    if not 0 <= r < MOD:
        raise ValueError(f'skip rune r must be 0..28, got {r}')

    stage0 = apply_pretransform(runes, kind if kind != 'caesar' else shift, shift)
    stages = [stage0]
    current = stage0
    for i, (key, mode, off) in enumerate(zip(parsed_keys, parsed_modes, parsed_offsets)):
        use = None if not _loop_skips(policy, i, n) else r
        current = apply_loop(current, key, mode, off, use)
        stages.append(current)

    iocs = [ioc29(st) for st in stages]
    sc = _score_runes(current, seps=seps)
    return dict(
        final=list(current),
        stages=stages,
        iocs=iocs,
        quad=sc.get('quad'),
        ioc=sc.get('ioc'),
        score=sc,
        text=sc.get('text') or latin_text(current),
        skip_rune=r,
        policy=policy,
        modes=parsed_modes,
        offsets=parsed_offsets,
        keys=parsed_keys,
        transform=kind if kind != 'caesar' else f'caesar{shift}',
        caesar=shift,
        new_index0=new_index0,
        near_miss=bool(sc.get('near_miss')),
        near_miss_info=sc.get('near_miss_info'),
        readable=bool(sc.get('readable')),
        quad_pass=bool(sc.get('quad_pass')),
    )


def combined_add_sub_keystream(keys, modes, offsets, length: int) -> List[int]:
    """Keystream that matches a no-skip add/sub stack: p = c + sum(signed keys).

    sub contributes -k, add contributes +k. Raises if any loop is Beaufort.
    """
    parsed_keys = parse_keys(keys)
    n = len(parsed_keys)
    parsed_modes = parse_modes(modes, n)
    parsed_offsets = parse_offsets(offsets, n)
    if any(m == 'beaufort' for m in parsed_modes):
        raise ValueError('combined add/sub keystream does not cover Beaufort loops')
    out = []
    for j in range(length):
        acc = 0
        for key, mode, off in zip(parsed_keys, parsed_modes, parsed_offsets):
            k = key[(off + j) % len(key)]
            acc += k if mode == 'add' else -k
        out.append(acc % MOD)
    return out


def apply_combined_add(runes: Sequence[int], keystream: Sequence[int]) -> List[int]:
    return [(int(c) + int(k)) % MOD for c, k in zip(runes, keystream)]


def _quad_of(seq: Sequence[int]) -> float:
    sc = _score_runes(seq)
    q = sc.get('quad')
    return float(q) if q is not None else -99.0


def _r_values(policy: str, skip_runes, new_index0: bool) -> List[Optional[int]]:
    policy = parse_policy(policy)
    if policy == 'none':
        return [None]
    if new_index0:
        return [None]  # r is fixed by the transform; skip_rune argument is ignored
    if skip_runes is None:
        return list(range(MOD))
    if isinstance(skip_runes, str):
        t = skip_runes.strip().lower()
        if t in ('all', '0..28', '*'):
            return list(range(MOD))
        if '..' in t:
            a, _, b = t.partition('..')
            return list(range(int(a), int(b) + 1))
        if ',' in t:
            return [int(x) for x in t.split(',') if x.strip()]
        return [int(t)]
    if isinstance(skip_runes, int) and not isinstance(skip_runes, bool):
        return [int(skip_runes)]
    return [int(x) for x in skip_runes]


def _max_over_r(runes, keys, modes, offsets, policy, transform, caesar, new_index0, skip_runes, seps=None):
    rows = []
    best = None
    for r in _r_values(policy, skip_runes, _as_bool(new_index0)):
        kw = dict(modes=modes, offsets=offsets, policy=policy, transform=transform,
                  caesar=caesar, new_index0=new_index0, seps=seps)
        if r is None and parse_policy(policy) != 'none' and _as_bool(new_index0):
            result = per_loop_skip_stack(runes, keys, skip_rune=0, **kw)
        elif r is None:
            result = per_loop_skip_stack(runes, keys, skip_rune=0, **kw)
        else:
            result = per_loop_skip_stack(runes, keys, skip_rune=r, **kw)
        q = result['quad'] if result['quad'] is not None else -99.0
        rows.append(result)
        if best is None or q > (best['quad'] if best['quad'] is not None else -99.0):
            best = result
    stat = best['quad'] if best and best['quad'] is not None else -99.0
    return float(stat), best, rows


def _page_seed(seed: int, page) -> int:
    if page is None:
        return int(seed) & 0xFFFFFFFF
    try:
        p = int(page)
    except (TypeError, ValueError):
        p = abs(hash(str(page))) % 1000003
    return (int(seed) + 1000003 * p) & 0xFFFFFFFF


def random_baseline_stats(
    runes: Sequence[int],
    keys: KeysLike,
    modes='sub',
    offsets=0,
    policy='every',
    transform='none',
    caesar=0,
    new_index0=False,
    skip_runes=None,
    trials: int = 1000,
    seed: int = 3301,
    page=None,
) -> List[float]:
    """Max-over-r quadgram of ``trials`` random stacks matched in length, mode, policy and transform."""
    parsed = parse_keys(keys)
    n = len(parsed)
    parsed_modes = parse_modes(modes, n)
    policy = parse_policy(policy)
    rng = random.Random(_page_seed(seed, page))
    stats = []
    lengths = [len(k) for k in parsed]
    for _ in range(int(trials)):
        rand_keys = [[rng.randrange(MOD) for _ in range(L)] for L in lengths]
        stat, _, _ = _max_over_r(
            runes, rand_keys, parsed_modes, [0] * n, policy, transform, caesar,
            new_index0, skip_runes,
        )
        stats.append(stat)
    return stats


def rank_per_loop_skip_stack(
    runes: Sequence[int],
    keys: KeysLike,
    modes: Union[str, Sequence] = 'sub',
    offsets: Union[str, int, Sequence] = 0,
    policy: str = 'every',
    transform: Union[str, int] = 'none',
    caesar: int = 0,
    new_index0: bool = False,
    skip_runes=None,
    trials: int = 1000,
    seed: int = 3301,
    page=None,
    seps=None,
) -> dict:
    """Run the real stack over the r sweep, then rank it against a random-key baseline.

    The ranking statistic is the max quadgram over r (a single score when policy
    is none, or when new_index0 fixes r). z = (stat - mean) / sd of the page's
    random max-over-r scores (population sd). percentile is the share of random
    stats that are <= the real stat. Every r output is kept in ``rows``.
    """
    trials = int(trials)
    if trials < 0:
        raise ValueError('trials must be >= 0')
    stat, best, rows = _max_over_r(
        runes, keys, modes, offsets, policy, transform, caesar, new_index0, skip_runes, seps=seps,
    )
    out = dict(
        stat=stat,
        best=best,
        rows=rows,
        trials=trials,
        seed=int(seed),
        page=page,
        baseline=[],
        mean=None,
        sd=None,
        z=None,
        percentile=None,
    )
    if trials == 0:
        return out
    baseline = random_baseline_stats(
        runes, keys, modes=modes, offsets=offsets, policy=policy, transform=transform,
        caesar=caesar, new_index0=new_index0, skip_runes=skip_runes, trials=trials,
        seed=seed, page=page,
    )
    mean = sum(baseline) / trials
    var = sum((x - mean) ** 2 for x in baseline) / trials
    sd = math.sqrt(var)
    if sd == 0:
        z = 0.0 if stat == mean else (math.inf if stat > mean else -math.inf)
    else:
        z = (stat - mean) / sd
    percentile = sum(1 for x in baseline if x <= stat) / trials
    out.update(baseline=baseline, mean=mean, sd=sd, z=z, percentile=percentile)
    return out


def format_stack_row(result: dict, page_label: str, rank_info: Optional[dict] = None) -> str:
    """Full raw report for one stack result. Nothing is shortened."""
    lines = []
    r = result['skip_rune']
    pol = result['policy']
    r_txt = '-' if pol == 'none' else str(r)
    lines.append(
        f"page {page_label}  keys={'+'.join(latin_text(k) for k in result['keys'])}  "
        f"modes={'+'.join(result['modes'])}  offsets={'+'.join(map(str, result['offsets']))}  "
        f"policy={pol}  r={r_txt}  transform={result['transform']}"
        + ('  new_index0' if result.get('new_index0') else '')
    )
    for i, (st, ioc) in enumerate(zip(result['stages'], result['iocs'])):
        name = 'post-transform' if i == 0 else f'loop {i}'
        lines.append(f"  IoC {name}: {ioc:.6f}")
        lines.append(f"  {name} indices: {' '.join(map(str, st))}")
        lines.append(f"  {name} latin: {latin_text(st)}")
    sc = result['score']
    q = result['quad']
    qtxt = 'n/a' if q is None else f'{q:.6f}'
    nm = ''
    if sc.get('near_miss'):
        info = sc.get('near_miss_info') or {}
        nm = f"  NEAR-MISS ioc={info.get('ioc', sc.get('ioc'))} hint={info.get('hint_kind')}"
    lines.append(
        f"  final quad={qtxt}  ioc={sc.get('ioc')}  words={sc.get('words')}  "
        f"cribs={sc.get('cribs')}  readable={bool(sc.get('readable'))}  "
        f"quad_pass={bool(sc.get('quad_pass'))}{nm}"
    )
    lines.append(f"  final text: {sc.get('text')}")
    if rank_info:
        z = rank_info.get('z')
        pct = rank_info.get('percentile')
        ztxt = 'n/a' if z is None else (f'{z:.6f}' if math.isfinite(z) else str(z))
        ptxt = 'n/a' if pct is None else f'{pct:.6f}'
        lines.append(
            f"  max-over-r stat={rank_info['stat']:.6f}  z={ztxt}  percentile={ptxt}  "
            f"baseline n={rank_info['trials']} mean={rank_info['mean']} sd={rank_info['sd']} seed={rank_info['seed']}"
        )
    return '\n'.join(lines)
