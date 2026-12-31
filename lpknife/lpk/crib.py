"""Crib dragging with key forensics for Liber Primus rune streams.

Slide a crib (Latin GP, runes, or indices) across a page. For each position and
mode (sub c-k, add c+k, Beaufort k-c, mod 29) derive the key the crib implies.
Optional skip: a chosen rune passes through unchanged and does not advance the
key. Word separators can be ignored, used as alignment, or required to match
the crib's spaces.

Each derived key is scored for structure (constant, period, arithmetic
progression, sequence-identifier hits, English / prime-value readings, and
agreement with neighbouring placements). Ranking uses a z-score against random
keys of the same length, so long cribs are not favoured just for being long.
Scores never drop a placement.
"""
from __future__ import annotations

import math
import random
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

from .data import (
    IDX, LAT, PRIME_VALUES, key_to_indices, load_unit,
    ordered_groups, select_pages,
)
from .score import GP_LETTER, scorer
from .seqid import identify_mod_fast

MOD = 29
MODES = ('sub', 'add', 'beaufort')
DEFAULT_CRIBS = (
    'A WARNING', 'WELCOME', 'PILGRIM', 'INSTAR', 'DIVINITY', 'CIRCUMFERENCE',
    'PRIMES', 'TOTIENT', 'KOAN', 'PARABLE', 'EMERGE', 'SACRED', 'WISDOM', 'THE',
)

_MODE_ALIAS = {
    'sub': 'sub', 'c-k': 'sub',
    'add': 'add', 'c+k': 'add',
    'beaufort': 'beaufort', 'beau': 'beaufort', 'k-c': 'beaufort',
}


def parse_mode(mode) -> str:
    t = str(mode).strip().lower()
    if t not in _MODE_ALIAS:
        raise ValueError(f'mode must be sub, add or beaufort, got {mode!r}')
    return _MODE_ALIAS[t]


def parse_modes(modes) -> List[str]:
    if modes is None:
        return list(MODES)
    if isinstance(modes, str):
        parts = [p for p in re.split(r'[,+]', modes) if p.strip()]
    else:
        parts = list(modes)
    return [parse_mode(p) for p in parts]


def parse_cribs(cribs) -> List[str]:
    if cribs is None or cribs == '' or str(cribs).strip().lower() in ('default', 'defaults'):
        return list(DEFAULT_CRIBS)
    if isinstance(cribs, (list, tuple)):
        return [str(c).strip() for c in cribs if str(c).strip()]
    text = str(cribs).strip()
    if text.lower() in ('default', 'defaults'):
        return list(DEFAULT_CRIBS)
    # Split on | or comma, keep spaces inside a phrase.
    if '|' in text:
        parts = text.split('|')
    elif ',' in text:
        parts = text.split(',')
    else:
        parts = [text]
    return [p.strip() for p in parts if p.strip()]


def crib_to_indices(crib) -> Tuple[List[int], List[Optional[str]]]:
    """Return (rune indices, word-break flags after each rune except the last).

    Latin phrases keep spaces as word breaks. Runes and index lists have no
    internal breaks unless '-' or spaces appear between rune tokens.
    """
    if isinstance(crib, (list, tuple)):
        vals = [int(x) % MOD for x in crib]
        return vals, [None] * max(0, len(vals) - 1)
    text = str(crib).strip()
    if not text:
        raise ValueError('empty crib')
    if any(ch in IDX for ch in text):
        vals, breaks, pending_break = [], [], False
        for ch in text:
            if ch in IDX:
                if vals:
                    breaks.append('-' if pending_break else None)
                pending_break = False
                vals.append(IDX[ch])
            elif ch in '-./ \t':
                pending_break = True
        if not vals:
            raise ValueError(f'crib {crib!r} contains no runes')
        return vals, breaks
    if re.fullmatch(r'[\d\s,;+-]+', text) and re.search(r'\d', text):
        vals = [int(x) % MOD for x in re.split(r'[\s,;]+', text) if x]
        return vals, [None] * max(0, len(vals) - 1)
    # Latin: split on spaces / hyphens to record word breaks.
    words = [w for w in re.split(r'[\s\-]+', text.upper()) if w]
    vals, breaks = [], []
    for wi, word in enumerate(words):
        idx = key_to_indices(word)
        if not idx:
            continue
        if vals:
            breaks.append('-')
        vals.extend(idx)
        breaks.extend([None] * (len(idx) - 1))
    if not vals:
        raise ValueError(f'cannot parse crib {crib!r}')
    return vals, breaks


def derive_key_value(c: int, p: int, mode: str, m: int = MOD) -> int:
    """Key implied by ciphertext c and crib plaintext p."""
    mode = parse_mode(mode)
    if mode == 'sub':          # p = c - k  => k = c - p
        return (c - p) % m
    if mode == 'add':          # p = c + k  => k = p - c
        return (p - c) % m
    return (p + c) % m         # beaufort: p = k - c => k = p + c


def apply_mode(c: int, k: int, mode: str, m: int = MOD) -> int:
    mode = parse_mode(mode)
    if mode == 'sub':
        return (c - k) % m
    if mode == 'add':
        return (c + k) % m
    return (k - c) % m


def _is_word_start(seps: Optional[Sequence[str]], i: int) -> bool:
    if i == 0:
        return True
    if not seps or i - 1 >= len(seps):
        return False
    return any(ch in seps[i - 1] for ch in '-./&$§\n')


def _word_break_after(seps: Optional[Sequence[str]], i: int) -> bool:
    if not seps or i >= len(seps):
        return False
    return any(ch in seps[i] for ch in '-./&$§\n')


def drag_crib(runes: Sequence[int], crib, *, mode: str = 'sub', fskip: str = 'none',
              skip_rune: int = 0, skip_on: str = 'cipher', seps: Optional[Sequence[str]] = None,
              align: str = 'any', phrase: bool = False, start: int = 0,
              stop: Optional[int] = None) -> List[dict]:
    """Slide one crib. Returns one record per valid placement (invalid skips omitted)."""
    mode = parse_mode(mode)
    plain, crib_breaks = crib_to_indices(crib)
    n, L = len(runes), len(plain)
    if L == 0 or L > n:
        return []
    fskip = str(fskip).lower()
    skip_on = str(skip_on).lower()
    align = str(align).lower()
    skip_rune = int(skip_rune) % MOD
    last = n - L if stop is None else min(n - L, int(stop))
    out = []
    for pos in range(max(0, int(start)), last + 1):
        if align == 'word' and not _is_word_start(seps, pos):
            continue
        if phrase:
            ok_phrase = True
            for j, br in enumerate(crib_breaks):
                page_br = _word_break_after(seps, pos + j)
                if bool(br) != bool(page_br):
                    ok_phrase = False
                    break
            if not ok_phrase:
                continue
        key = []
        skipped = []
        valid = True
        for j in range(L):
            c = int(runes[pos + j]) % MOD
            p = plain[j]
            skip_here = False
            if fskip in ('all', 'true', '1'):
                token = c if skip_on != 'plain' else p
                skip_here = token == skip_rune
            if skip_here:
                # Pass-through: the rune is unchanged, so cipher and crib must agree.
                if c != p:
                    valid = False
                    break
                skipped.append(pos + j)
                continue
            key.append(derive_key_value(c, p, mode))
        if not valid or not key:
            continue
        window = [int(runes[pos + j]) % MOD for j in range(L)]
        out.append(dict(
            pos=pos, end=pos + L, crib=str(crib), crib_indices=plain,
            mode=mode, fskip=fskip, skip_rune=skip_rune, skip_on=skip_on,
            cipher=window, key=key, skipped=skipped, key_len=len(key),
        ))
    return out


def apply_keystream(runes: Sequence[int], key: Sequence[int], mode: str = 'sub',
                    fskip: str = 'none', skip_rune: int = 0, skip_on: str = 'cipher') -> List[int]:
    """Decrypt with a keystream (same direction as LPKnife vigenere/stream)."""
    mode = parse_mode(mode)
    skip_rune = int(skip_rune) % MOD
    skip_on = str(skip_on).lower()
    out, j = [], 0
    for c in runes:
        c = int(c) % MOD
        if str(fskip).lower() in ('all', 'true', '1') and skip_on != 'plain' and c == skip_rune:
            out.append(c)
            continue
        if j >= len(key):
            raise ValueError('keystream shorter than the non-skipped runes')
        p = apply_mode(c, int(key[j]) % MOD, mode)
        if str(fskip).lower() in ('all', 'true', '1') and skip_on == 'plain' and p == skip_rune:
            # Plain skip is decided after decryption; rewind the key use.
            out.append(c if c == skip_rune else p)
            continue
        out.append(p)
        j += 1
    return out


def encrypt_keystream(plain: Sequence[int], key: Sequence[int], mode: str = 'sub',
                      fskip: str = 'none', skip_rune: int = 0, skip_on: str = 'plain') -> List[int]:
    """Encrypt plaintext with a keystream.

    F-skip default (skip_on=plain) leaves plaintext F as F and does not consume
    a key symbol, matching the solved-page rule that F is left unenciphered.
    """
    mode = parse_mode(mode)
    skip_rune = int(skip_rune) % MOD
    skip_on = str(skip_on).lower()
    out, j = [], 0
    for p in plain:
        p = int(p) % MOD
        if str(fskip).lower() in ('all', 'true', '1') and skip_on != 'cipher' and p == skip_rune:
            out.append(p)
            continue
        if j >= len(key):
            raise ValueError('keystream shorter than the non-skipped runes')
        k = int(key[j]) % MOD
        if mode == 'sub':          # decrypt p = c - k  => c = p + k
            c = (p + k) % MOD
        elif mode == 'add':        # decrypt p = c + k  => c = p - k
            c = (p - k) % MOD
        else:                      # beaufort is an involution
            c = (k - p) % MOD
        if str(fskip).lower() in ('all', 'true', '1') and skip_on == 'cipher' and c == skip_rune:
            out.append(p if p == skip_rune else c)
            continue
        out.append(c)
        j += 1
    return out


def _period_fit(key: Sequence[int]) -> Tuple[int, float]:
    n = len(key)
    if n < 2:
        return 1, 1.0
    best_p, best = 1, 0.0
    for p in range(1, n):
        agree = sum(1 for i in range(p, n) if key[i] == key[i - p])
        frac = agree / (n - p)
        # Prefer shorter periods on ties.
        if frac > best + 1e-12 or (abs(frac - best) <= 1e-12 and p < best_p):
            best, best_p = frac, p
        if frac == 1.0:
            return p, 1.0
    return best_p, best


def _ap_fit(key: Sequence[int], m: int = MOD) -> Tuple[int, float]:
    n = len(key)
    if n < 2:
        return 0, 1.0
    best_d, best = 0, 0.0
    for d in range(m):
        agree = sum(1 for i in range(1, n) if (key[i] - key[i - 1]) % m == d)
        frac = agree / (n - 1)
        if frac > best:
            best, best_d = frac, d
        if frac == 1.0:
            return d, 1.0
    return best_d, best


def _constant_fit(key: Sequence[int]) -> float:
    if not key:
        return 0.0
    top = max(key.count(v) for v in set(key))
    return top / len(key)


def _english_quad(key: Sequence[int]) -> Optional[float]:
    if len(key) < 8:
        return None
    letters = [int(GP_LETTER[v % 29]) for v in key]
    return scorer().quadgram(letters)


def _ioc(key: Sequence[int], m: int = MOD) -> float:
    n = len(key)
    if n < 2:
        return 0.0
    counts = [0] * m
    for v in key:
        counts[int(v) % m] += 1
    return sum(c * (c - 1) for c in counts) / (n * (n - 1)) * m


def structure_stats(key: Sequence[int]) -> dict:
    """Raw structure measurements for one key segment. No ranking here."""
    key = [int(v) % MOD for v in key]
    period, period_frac = _period_fit(key)
    ap_d, ap_frac = _ap_fit(key)
    const_frac = _constant_fit(key)
    primes = [PRIME_VALUES[v] for v in key]
    seq_fast = identify_mod_fast(key, 29, max_hits=6) if len(key) >= 3 else []
    if seq_fast:
        h = seq_fast[0]
        seq = dict(matched=h['matched'], kind=h['kind'], id=h['id'], name=h['name'],
                   offset=h['offset'], frac=h['matched'] / len(key), source=h['source'])
    else:
        seq = dict(matched=0, frac=0.0, kind=None, id=None, name=None, offset=None)
    prime_hits = identify_mod_fast(primes, 29, max_hits=4) if len(primes) >= 3 else []
    # Prime values are > 28, so also try an unreduced prefix match on built-in families.
    prime_seq = dict(matched=0, frac=0.0, kind=None, id=None, name=None, offset=None)
    if len(primes) >= 3:
        from .seqid import builtin_families, _find_window
        for cand in builtin_families():
            off = _find_window(cand['terms'], primes, 64)
            if off is not None:
                prime_seq = dict(matched=len(primes), kind='exact', id=cand['id'], name=cand['name'],
                                 offset=off, frac=1.0, source='builtin')
                break
        if prime_seq['matched'] == 0 and prime_hits:
            h = prime_hits[0]
            prime_seq = dict(matched=h['matched'], kind=h['kind'], id=h['id'], name=h['name'],
                             offset=h['offset'], frac=h['matched'] / len(primes), source=h['source'])
    quad = _english_quad(key)
    latin = ''.join(LAT[v] for v in key)
    return dict(
        length=len(key),
        const_frac=const_frac,
        period=period,
        period_frac=period_frac,
        ap_step=ap_d,
        ap_frac=ap_frac,
        ioc=_ioc(key),
        quad=quad,
        latin=latin,
        primes=primes,
        seq=seq,
        seq_hits=seq_fast,
        prime_seq=prime_seq,
        unique=len(set(key)),
    )


def _z(value: float, mean: float, sd: float) -> float:
    if sd <= 1e-12:
        return 0.0 if value <= mean + 1e-12 else 6.0
    return (value - mean) / sd


def _pvalue_ge(observed: float, samples: Sequence[float]) -> float:
    if not samples:
        return 1.0
    n = sum(1 for x in samples if x >= observed - 1e-15)
    return (1 + n) / (1 + len(samples))


def baseline_for_length(n: int, trials: int = 400, seed: int = 3301) -> dict:
    """Random-key baseline for structure stats at length n."""
    rng = random.Random(seed + 17 * n)
    rows = []
    for _ in range(max(1, trials)):
        key = [rng.randrange(MOD) for _ in range(n)]
        st = structure_stats(key)
        rows.append(st)
    def col(fn):
        return [fn(r) for r in rows]
    fields = {
        'const_frac': col(lambda r: r['const_frac']),
        'period_frac': col(lambda r: r['period_frac']),
        'ap_frac': col(lambda r: r['ap_frac']),
        'ioc': col(lambda r: r['ioc']),
        'quad': col(lambda r: r['quad'] if r['quad'] is not None else -9.0),
        'seq_frac': col(lambda r: r['seq']['frac']),
        'prime_seq_frac': col(lambda r: r['prime_seq']['frac']),
    }
    summary = {}
    for name, vals in fields.items():
        mean = sum(vals) / len(vals)
        var = sum((x - mean) ** 2 for x in vals) / max(1, len(vals) - 1)
        summary[name] = dict(mean=mean, sd=math.sqrt(var), samples=vals)
    summary['n'] = n
    summary['trials'] = len(rows)
    summary['seed'] = seed
    return summary


_BASE_CACHE: Dict[Tuple[int, int, int], dict] = {}


def get_baseline(n: int, trials: int = 400, seed: int = 3301) -> dict:
    key = (n, trials, seed)
    if key not in _BASE_CACHE:
        _BASE_CACHE[key] = baseline_for_length(n, trials=trials, seed=seed)
    return _BASE_CACHE[key]


def score_forensics(stats: dict, baseline: dict, neighbour: float = 0.0,
                    neighbour_base: Optional[dict] = None) -> dict:
    """Attach z-scores and p-values. Combined surprise is the max feature z."""
    feats = {}
    mapping = [
        ('const_frac', stats['const_frac']),
        ('period_frac', stats['period_frac']),
        ('ap_frac', stats['ap_frac']),
        ('ioc', stats['ioc']),
        ('seq_frac', stats['seq']['frac']),
        ('prime_seq_frac', stats['prime_seq']['frac']),
    ]
    if stats['quad'] is not None:
        mapping.append(('quad', stats['quad']))
    zs = []
    for name, value in mapping:
        b = baseline[name]
        z = _z(value, b['mean'], b['sd'])
        p = _pvalue_ge(value, b['samples'])
        feats[name] = dict(value=value, z=z, p=p, mean=b['mean'], sd=b['sd'])
        zs.append(z)
    neigh = dict(value=neighbour, z=0.0, p=1.0, mean=0.0, sd=0.0)
    if neighbour_base:
        neigh = dict(
            value=neighbour,
            z=_z(neighbour, neighbour_base['mean'], neighbour_base['sd']),
            p=_pvalue_ge(neighbour, neighbour_base.get('samples') or []),
            mean=neighbour_base['mean'], sd=neighbour_base['sd'],
        )
        zs.append(neigh['z'])
    surprise = max(zs) if zs else 0.0
    # Combined p: smallest feature p (information only).
    p_best = min((feats[k]['p'] for k in feats), default=1.0)
    if neighbour_base:
        p_best = min(p_best, neigh['p'])
    return dict(features=feats, neighbour=neigh, surprise_z=surprise, p_best=p_best)


def _neighbour_agreement(placements: List[dict]) -> None:
    """Fill neighbour agreement and a cover-aware chance expectation.

    Agreement is the fraction of key slots whose derived value equals the value
    from at least one other placement covering the same cipher index.
    Under independent uniform keys, P(match | k other covers) = 1 - (28/29)^k.
    """
    cover: Dict[int, List[Tuple[int, int]]] = {}
    for i, rec in enumerate(placements):
        skipped = set(rec['skipped'])
        kj = 0
        for pos in range(rec['pos'], rec['end']):
            if pos in skipped:
                continue
            cover.setdefault(pos, []).append((i, rec['key'][kj]))
            kj += 1
    for i, rec in enumerate(placements):
        skipped = set(rec['skipped'])
        agree = total = 0
        exp = 0.0
        var = 0.0
        kj = 0
        for pos in range(rec['pos'], rec['end']):
            if pos in skipped:
                continue
            others = [v for (pi, v) in cover.get(pos, []) if pi != i]
            if others:
                total += 1
                if rec['key'][kj] in others:
                    agree += 1
                p = 1.0 - ((MOD - 1) / MOD) ** len(others)
                exp += p
                var += p * (1.0 - p)
            kj += 1
        rec['neighbour'] = (agree / total) if total else 0.0
        rec['neighbour_mean'] = (exp / total) if total else 0.0
        rec['neighbour_sd'] = math.sqrt(var / (total * total)) if total else 0.0


def format_placement(rec: dict, page_label: str = '') -> str:
    key = rec['key']
    latin = ''.join(LAT[v] for v in key)
    primes = ' '.join(str(PRIME_VALUES[v]) for v in key)
    lines = [
        f"page {page_label or rec.get('page', '?')}  pos={rec['pos']}  crib={rec['crib']!r}  "
        f"mode={rec['mode']}  fskip={rec['fskip']}  skip_rune={rec['skip_rune']}  "
        f"align={rec.get('align', 'any')}  phrase={rec.get('phrase', False)}",
        f"  cipher indices: {' '.join(map(str, rec['cipher']))}",
        f"  cipher latin:   {''.join(LAT[v] for v in rec['cipher'])}",
        f"  crib indices:   {' '.join(map(str, rec['crib_indices']))}",
        f"  key indices:    {' '.join(map(str, key))}",
        f"  key latin:      {latin}",
        f"  key primes:     {primes}",
        f"  skipped pos:    {rec['skipped'] if rec['skipped'] else 'none'}",
    ]
    st = rec.get('stats') or {}
    fo = rec.get('forensics') or {}
    if st:
        seq = st.get('seq') or {}
        pseq = st.get('prime_seq') or {}
        lines.append(
            f"  structure: const={st['const_frac']:.4f}  period={st['period']}@{st['period_frac']:.4f}  "
            f"ap_step={st['ap_step']}@{st['ap_frac']:.4f}  ioc={st['ioc']:.4f}  "
            f"quad={st['quad'] if st['quad'] is not None else 'n/a'}  unique={st['unique']}"
        )
        lines.append(
            f"  seqid: {seq.get('id')} {seq.get('kind')} offset={seq.get('offset')} "
            f"matched={seq.get('matched')} frac={seq.get('frac')}  {seq.get('name')}"
        )
        lines.append(
            f"  prime-value seqid: {pseq.get('id')} {pseq.get('kind')} offset={pseq.get('offset')} "
            f"matched={pseq.get('matched')}  {pseq.get('name')}"
        )
        if st.get('seq_hits'):
            lines.append('  seqid hits:')
            for h in st['seq_hits']:
                lines.append(
                    f"    {h['id']} {h['kind']} offset={h['offset']} matched={h['matched']}  {h['name']}"
                )
    if fo:
        lines.append(
            f"  surprise_z={fo['surprise_z']:.4f}  p_best={fo['p_best']:.6f}  "
            f"neighbour={fo['neighbour']['value']:.4f} z={fo['neighbour']['z']:.4f}"
        )
        for name, feat in fo['features'].items():
            lines.append(
                f"    {name}: value={feat['value']:.6f}  z={feat['z']:.4f}  p={feat['p']:.6f}  "
                f"baseline mean={feat['mean']:.6f} sd={feat['sd']:.6f}"
            )
    return '\n'.join(lines)


def _units(pages, concat=False, runes=None, lines=None, section=None, include_solved=False):
    if '+' in str(pages):
        groups = ordered_groups(pages, include_solved=include_solved)
    else:
        nums = select_pages(pages, include_solved=include_solved)
        groups = [nums] if concat and nums else [[n] for n in nums]
    if not groups:
        return []
    out = []
    for g in groups:
        vals, seps = load_unit(g, runes, lines, section, include_solved=include_solved)
        if not vals:
            continue
        label = str(g[0]) if len(g) == 1 else '+'.join(map(str, g))
        out.append(dict(pages=g, label=label, vals=vals, seps=seps))
    return out


def crib_drag_pages(pages='unsolved', *, cribs=None, modes=None, fskip='none',
                    skip_rune=0, skip_on='cipher', align='any', phrase=False,
                    concat=False, runes=None, lines=None, section=None,
                    include_solved=False, baseline_trials=400, seed=3301,
                    fskips=None) -> dict:
    """Drag cribs across selected pages. Solved pages stay excluded unless include_solved."""
    crib_list = parse_cribs(cribs)
    mode_list = parse_modes(modes)
    if fskips is None:
        if isinstance(fskip, str) and ',' in fskip:
            skip_list = [x.strip() for x in fskip.split(',') if x.strip()]
        else:
            skip_list = [fskip]
    else:
        skip_list = list(fskips)
    units = _units(pages, concat=concat, runes=runes, lines=lines, section=section,
                   include_solved=include_solved)
    placements = []
    for unit in units:
        page_recs = []
        for crib in crib_list:
            for mode in mode_list:
                for fs in skip_list:
                    recs = drag_crib(
                        unit['vals'], crib, mode=mode, fskip=fs, skip_rune=skip_rune,
                        skip_on=skip_on, seps=unit['seps'], align=align, phrase=phrase,
                    )
                    for rec in recs:
                        rec['page'] = unit['label']
                        rec['pages'] = unit['pages']
                        rec['align'] = align
                        rec['phrase'] = phrase
                        rec['stats'] = structure_stats(rec['key'])
                        page_recs.append(rec)
        _neighbour_agreement(page_recs)
        placements.extend(page_recs)

    # Score against length-matched baselines.
    lengths = sorted({rec['key_len'] for rec in placements})
    bases = {n: get_baseline(n, trials=baseline_trials, seed=seed) for n in lengths}
    for rec in placements:
        neigh_base = dict(
            mean=rec.get('neighbour_mean', 0.0),
            sd=rec.get('neighbour_sd', 0.0),
            samples=[],
        )
        rec['forensics'] = score_forensics(
            rec['stats'], bases[rec['key_len']], neighbour=rec.get('neighbour', 0.0),
            neighbour_base=neigh_base,
        )
        rec['surprise_z'] = rec['forensics']['surprise_z']
        rec['p_best'] = rec['forensics']['p_best']

    ranked = sorted(placements, key=lambda r: (r['surprise_z'], r['stats']['seq']['frac'], r['key_len']), reverse=True)
    beat = [r for r in ranked if r['surprise_z'] >= 3.0]
    return dict(
        pages=pages,
        include_solved=bool(include_solved),
        cribs=crib_list,
        modes=mode_list,
        fskips=skip_list,
        n_units=len(units),
        n_placements=len(placements),
        baseline_trials=baseline_trials,
        seed=seed,
        placements=placements,
        ranked=ranked,
        beat_baseline=beat,
        units=[{'label': u['label'], 'pages': u['pages'], 'n': len(u['vals'])} for u in units],
    )


def recover_known_key(plain: Sequence[int], cipher: Sequence[int], crib, *,
                      mode='sub', fskip='none', skip_rune=0, skip_on='cipher', pos=None) -> dict:
    """Validation helper: drag ``crib`` and return the placement that recovers the key."""
    plain_idx, _ = crib_to_indices(crib) if not isinstance(crib, (list, tuple)) else (list(crib), None)
    if pos is None:
        # Find crib in plaintext.
        L = len(plain_idx)
        pos = None
        for i in range(len(plain) - L + 1):
            if list(plain[i:i + L]) == list(plain_idx):
                pos = i
                break
        if pos is None:
            raise ValueError('crib does not occur in the plaintext')
    recs = drag_crib(cipher, crib, mode=mode, fskip=fskip, skip_rune=skip_rune, skip_on=skip_on)
    hit = next((r for r in recs if r['pos'] == pos), None)
    if hit is None:
        raise ValueError(f'no valid placement at pos {pos}')
    hit['stats'] = structure_stats(hit['key'])
    return hit
