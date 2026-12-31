"""Identify an integer sequence against named families and a bundled OEIS subset.

Matching allows a starting offset into the candidate, reduction mod m (default
also tries 29), first differences, and consecutive ratios. The identifier is a
standalone tool: any integer sequence can be passed in, including a key stream
recovered by crib dragging.

OEIS terms in lpknife/data/oeis_subset.txt.gz are CC BY-SA 4.0; see
lpknife/data/README.md. Built-in families below are generated in this module.
"""
from __future__ import annotations

import functools
import gzip
import math
import os
import re
from decimal import Decimal, getcontext
from typing import Iterable, List, Optional, Sequence, Tuple, Union

from .data import PRIME_VALUES, ROOT
from .primes import primes_to_3301
from .steps_key import _phi, _primes

SeqLike = Union[str, Sequence[int]]

OEIS_PATH = os.path.join(ROOT, 'data', 'oeis_subset.txt.gz')
DEFAULT_CATALOG_LEN = 256
MAX_OFFSET = 64


def parse_sequence(seq: SeqLike) -> List[int]:
    """Accept a list of ints, or a string of ints separated by space, comma, or semicolon."""
    if isinstance(seq, str):
        text = seq.strip()
        if not text:
            raise ValueError('empty sequence')
        parts = [p for p in re.split(r'[\s,;]+', text) if p]
        try:
            return [int(p, 10) for p in parts]
        except ValueError as e:
            raise ValueError(f'cannot parse sequence {seq!r}') from e
    out = [int(x) for x in seq]
    if not out:
        raise ValueError('empty sequence')
    return out


def _sieve_primes(n: int) -> List[int]:
    return list(_primes(n))


def _totients(n: int) -> List[int]:
    return [_phi(i) for i in range(1, n + 1)]


def _fib(n: int) -> List[int]:
    x, y, out = 0, 1, []
    for _ in range(n):
        out.append(x)
        x, y = y, x + y
    return out


def _lucas(n: int) -> List[int]:
    x, y, out = 2, 1, []
    for _ in range(n):
        out.append(x)
        x, y = y, x + y
    return out


def _digits_of(compute, n: int) -> List[int]:
    getcontext().prec = n + 8
    s = compute()
    digits = [int(ch) for ch in s if ch.isdigit()]
    return digits[:n]


def _pi_digits(n: int) -> List[int]:
    # Chudnovsky, enough for a few hundred digits.
    getcontext().prec = n + 8
    C = 426880 * Decimal(10005).sqrt()
    K, M, L, X, S = 6, 1, 13591409, 1, 13591409
    for k in range(1, n // 13 + 3):
        M = M * (K ** 3 - 16 * K) // (k ** 3)
        L += 545140134
        X *= -262537412640768000
        S += Decimal(M * L) / X
        K += 12
    pi = C / S
    text = format(pi, 'f').replace('.', '')
    return [int(ch) for ch in text[:n]]


def _e_digits(n: int) -> List[int]:
    getcontext().prec = n + 8
    s = Decimal(1)
    fact = 1
    for i in range(1, n + 12):
        fact *= i
        s += Decimal(1) / fact
    text = format(s, 'f').replace('.', '')
    return [int(ch) for ch in text[:n]]


def _phi_digits(n: int) -> List[int]:
    getcontext().prec = n + 8
    val = (Decimal(1) + Decimal(5).sqrt()) / 2
    text = format(val, 'f').replace('.', '')
    return [int(ch) for ch in text[:n]]


def _sqrt2_digits(n: int) -> List[int]:
    getcontext().prec = n + 8
    text = format(Decimal(2).sqrt(), 'f').replace('.', '')
    return [int(ch) for ch in text[:n]]


@functools.lru_cache(maxsize=1)
def builtin_families(length: int = DEFAULT_CATALOG_LEN) -> Tuple[dict, ...]:
    """Named sequences generated locally (not OEIS data)."""
    n = max(length, 32)
    primes = _sieve_primes(n)
    p3301 = list(primes_to_3301())
    gaps = [p3301[0]] + [b - a for a, b in zip(p3301, p3301[1:])]
    gp = list(PRIME_VALUES)
    gp_run = []
    s = 0
    for v in gp:
        s += v
        gp_run.append(s)
    families = [
        dict(id='primes', name='prime numbers', source='builtin', terms=primes),
        dict(id='prime_gaps', name='prime gaps (p_{n+1}-p_n), first gap 2', source='builtin',
             terms=[primes[0]] + [b - a for a, b in zip(primes, primes[1:])]),
        dict(id='totient', name='Euler totient φ(n) for n=1,2,3,...', source='builtin', terms=_totients(n)),
        dict(id='totient_prime', name='φ(p_n) = p_n-1 for the nth prime', source='builtin',
             terms=[p - 1 for p in primes]),
        dict(id='prime_minus_1', name='primes minus 1', source='builtin', terms=[p - 1 for p in primes]),
        dict(id='fibonacci', name='Fibonacci (0,1,1,2,...)', source='builtin', terms=_fib(n)),
        dict(id='lucas', name='Lucas (2,1,3,4,...)', source='builtin', terms=_lucas(n)),
        dict(id='squares', name='squares n^2 for n=0,1,2,...', source='builtin', terms=[i * i for i in range(n)]),
        dict(id='triangular', name='triangular numbers n(n+1)/2', source='builtin',
             terms=[i * (i + 1) // 2 for i in range(n)]),
        dict(id='natural', name='natural numbers 1,2,3,...', source='builtin', terms=list(range(1, n + 1))),
        dict(id='gp_primes', name='Gematria Primus prime values', source='builtin', terms=gp),
        dict(id='gp_prime_running_sum', name='running sum of GP prime values', source='builtin', terms=gp_run),
        dict(id='primes3301', name='primes up to 3301', source='builtin', terms=p3301),
        dict(id='gaps3301', name='gaps of primes up to 3301', source='builtin', terms=gaps),
        dict(id='pi_digits', name='digits of π', source='builtin', terms=_pi_digits(n)),
        dict(id='e_digits', name='digits of e', source='builtin', terms=_e_digits(n)),
        dict(id='phi_digits', name='digits of φ (golden ratio)', source='builtin', terms=_phi_digits(n)),
        dict(id='sqrt2_digits', name='digits of √2', source='builtin', terms=_sqrt2_digits(n)),
    ]
    return tuple(families)


@functools.lru_cache(maxsize=1)
def load_oeis_subset() -> Tuple[dict, ...]:
    path = OEIS_PATH
    if not os.path.isfile(path):
        raise FileNotFoundError(f'OEIS subset not found at {path}')
    rows = []
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rt', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split('\t')
            if len(parts) < 2:
                continue
            anum, terms_s = parts[0], parts[1]
            name = parts[2] if len(parts) > 2 else anum
            try:
                terms = [int(x) for x in terms_s.split(',') if x]
            except ValueError:
                continue
            if len(terms) >= 4:
                rows.append(dict(id=anum, name=name, source='oeis', terms=terms,
                                 url=f'https://oeis.org/{anum}'))
    return tuple(rows)


@functools.lru_cache(maxsize=1)
def catalog() -> Tuple[dict, ...]:
    return builtin_families() + load_oeis_subset()


def _diffs(seq: Sequence[int]) -> List[int]:
    return [seq[i] - seq[i - 1] for i in range(1, len(seq))]


def _mod(seq: Sequence[int], m: int) -> List[int]:
    return [int(x) % m for x in seq]


def _ratio_equal(a: Sequence[int], b: Sequence[int]) -> bool:
    if len(a) != len(b) or len(a) < 2:
        return False
    for i in range(1, len(a)):
        if a[i - 1] == 0 or b[i - 1] == 0:
            if a[i] != b[i] or a[i - 1] != b[i - 1]:
                return False
            continue
        if a[i] * b[i - 1] != b[i] * a[i - 1]:
            return False
    return True


def _find_window(hay: Sequence[int], needle: Sequence[int], max_offset: int) -> Optional[int]:
    n, m = len(hay), len(needle)
    if m == 0 or m > n:
        return None
    last = min(n - m, max_offset)
    for off in range(last + 1):
        if list(hay[off:off + m]) == list(needle):
            return off
    return None


def _match_one(query: Sequence[int], cand: dict, mods: Sequence[int], max_offset: int,
               allow_diff: bool, allow_ratio: bool) -> List[dict]:
    hits = []
    terms = cand['terms']
    q = list(query)
    n = len(q)

    def add(kind, offset, compared, extra=None):
        rec = dict(
            id=cand['id'], name=cand['name'], source=cand['source'],
            kind=kind, offset=offset, matched=len(compared),
            query=list(compared),
            candidate=list(terms[offset:offset + len(compared)]) if offset + len(compared) <= len(terms) else list(terms[offset:]),
        )
        if cand.get('url'):
            rec['url'] = cand['url']
        if extra:
            rec.update(extra)
        hits.append(rec)

    off = _find_window(terms, q, max_offset)
    if off is not None:
        add('exact', off, q)

    for m in mods:
        if m is None or m <= 1:
            continue
        qm = _mod(q, m)
        tm = _mod(terms, m)
        off = _find_window(tm, qm, max_offset)
        if off is not None:
            add(f'mod{m}', off, q, extra=dict(mod=m, query_mod=qm, candidate_mod=tm[off:off + n]))

    if allow_diff and n >= 3:
        qd = _diffs(q)
        td = _diffs(terms)
        off = _find_window(td, qd, max_offset)
        if off is not None:
            add('diff', off, q)
        for m in mods:
            if m is None or m <= 1:
                continue
            off = _find_window(_mod(td, m), _mod(qd, m), max_offset)
            if off is not None:
                add(f'diff_mod{m}', off, q, extra=dict(mod=m))

    if allow_ratio and n >= 3:
        last = min(len(terms) - n, max_offset)
        for off in range(max(0, last) + 1):
            window = terms[off:off + n]
            if len(window) < n:
                break
            if _ratio_equal(q, window):
                add('ratio', off, q)
                break
    return hits


def _rank_key(hit: dict) -> Tuple:
    kind = hit['kind']
    kind_rank = 0 if kind == 'exact' else 1 if kind.startswith('mod') else 2 if kind.startswith('diff') else 3
    source_rank = 0 if hit['source'] == 'builtin' else 1
    return (-hit['matched'], kind_rank, source_rank, hit['offset'], hit['id'])


def identify(seq: SeqLike, *, mod: Optional[int] = 29, extra_mods: Optional[Sequence[int]] = None,
             max_hits: int = 40, max_offset: int = MAX_OFFSET, allow_diff: bool = True,
             allow_ratio: bool = True, min_len: int = 3) -> dict:
    """Identify ``seq``. Returns every match kept by ``max_hits`` after ranking; ranking drops nothing from the search log if you ask for a large max_hits.

    ``mod`` is tried in addition to exact matching. Pass ``mod=None`` to skip the default mod 29 check.
    """
    query = parse_sequence(seq)
    mods = []
    if mod is not None:
        mods.append(int(mod))
    if extra_mods:
        for m in extra_mods:
            if int(m) not in mods:
                mods.append(int(m))
    matches = []
    if len(query) >= min_len:
        for cand in catalog():
            matches.extend(_match_one(query, cand, mods, max_offset, allow_diff, allow_ratio))
    matches.sort(key=_rank_key)
    # Deduplicate identical id+kind+offset
    seen = set()
    uniq = []
    for h in matches:
        key = (h['id'], h['kind'], h['offset'])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(h)
    shown = uniq[: max(0, int(max_hits))] if max_hits is not None else uniq
    return dict(
        query=query,
        length=len(query),
        mod=mod,
        mods=mods,
        n_catalog=len(catalog()),
        n_matches=len(uniq),
        matches=shown,
        all_matches=uniq,
    )


def best_match(seq: SeqLike, **kw) -> Optional[dict]:
    res = identify(seq, max_hits=1, **kw)
    return res['matches'][0] if res['matches'] else None


def match_score(seq: SeqLike, **kw) -> dict:
    """Compact score used by crib forensics: best match length, kind, and id."""
    query = parse_sequence(seq)
    hit = best_match(query, min_len=3, **kw)
    if not hit:
        return dict(matched=0, kind=None, id=None, name=None, offset=None, frac=0.0)
    return dict(
        matched=hit['matched'], kind=hit['kind'], id=hit['id'], name=hit['name'],
        offset=hit['offset'], frac=hit['matched'] / max(1, len(query)),
        source=hit['source'],
    )


# Fast mod-m index for crib sweeps: first 4 residues -> candidates.
@functools.lru_cache(maxsize=8)
def _mod_index(m: int, prefix: int = 4) -> dict:
    idx = {}
    for cand in catalog():
        terms = cand['terms']
        if len(terms) < prefix:
            continue
        last = min(MAX_OFFSET, len(terms) - prefix)
        tm = _mod(terms, m)
        for off in range(last + 1):
            key = tuple(tm[off:off + prefix])
            idx.setdefault(key, []).append((cand, off))
    return idx


def identify_mod_fast(seq: SeqLike, m: int = 29, max_hits: int = 12, min_match: int = 4) -> List[dict]:
    """Fast match of ``seq`` against catalog terms reduced mod m, with offsets.

    Full-length matches are preferred. Partial prefix matches of length at least
    ``min_match`` are kept so a near-totient key still scores above chance.
    """
    query = parse_sequence(seq)
    if len(query) < 3:
        return []
    qm = _mod(query, m)
    hits = []
    seen = set()
    need = min(len(qm), max(3, min_match if len(qm) >= min_match else len(qm)))
    prefix = 4 if len(qm) >= 4 else len(qm)
    idx = _mod_index(m, prefix=prefix)
    # Candidate (seq, offset) pairs whose prefix matches; then extend.
    if len(qm) >= prefix:
        cands = idx.get(tuple(qm[:prefix]), [])
    else:
        cands = []
    for cand, off in cands:
        tm = _mod(cand['terms'], m)
        matched = 0
        while off + matched < len(tm) and matched < len(qm) and tm[off + matched] == qm[matched]:
            matched += 1
        if matched < need:
            continue
        key = (cand['id'], off, matched)
        if key in seen:
            continue
        seen.add(key)
        hits.append(dict(
            id=cand['id'], name=cand['name'], source=cand['source'],
            kind=f'mod{m}', offset=off, matched=matched,
            query=list(query), query_mod=qm,
            candidate=list(cand['terms'][off:off + matched]),
            candidate_mod=tm[off:off + matched],
            url=cand.get('url'),
        ))
    # Exact unreduced hits on built-in families (full window).
    for cand in builtin_families():
        off = _find_window(cand['terms'], query, MAX_OFFSET)
        if off is not None:
            hits.append(dict(
                id=cand['id'], name=cand['name'], source='builtin',
                kind='exact', offset=off, matched=len(query),
                query=list(query), candidate=list(cand['terms'][off:off + len(query)]),
            ))
    hits.sort(key=_rank_key)
    return hits[:max_hits]


def format_identify(result: dict, show_all: bool = False) -> str:
    lines = [
        f"query ({result['length']}): {' '.join(map(str, result['query']))}",
        f"catalog: {result['n_catalog']} sequences  matches: {result['n_matches']}",
    ]
    rows = result['all_matches'] if show_all else result['matches']
    if not rows:
        lines.append('no match in the built-in families or the OEIS subset')
        return '\n'.join(lines)
    for i, h in enumerate(rows, 1):
        url = f"  {h['url']}" if h.get('url') else ''
        lines.append(
            f"{i:3d}  {h['id']:16s}  {h['kind']:12s}  offset={h['offset']}  "
            f"matched={h['matched']}  {h['name']}{url}"
        )
        lines.append(f"     query:     {' '.join(map(str, h['query']))}")
        lines.append(f"     candidate: {' '.join(map(str, h['candidate']))}")
        if h.get('query_mod') is not None:
            lines.append(f"     query mod {h['mod']}:     {' '.join(map(str, h['query_mod']))}")
            lines.append(f"     candidate mod {h['mod']}: {' '.join(map(str, h['candidate_mod']))}")
    if not show_all and result['n_matches'] > len(result['matches']):
        lines.append(f"... {result['n_matches'] - len(result['matches'])} more matches not shown; pass a larger --max-hits or --all")
    return '\n'.join(lines)


def main(argv=None):
    import argparse
    import sys
    ap = argparse.ArgumentParser(description='Identify an integer sequence')
    ap.add_argument('seq', nargs='*', help='integers, or a single quoted list')
    ap.add_argument('--file', help='read sequence from a file')
    ap.add_argument('--mod', default='29', help='also match mod m (default 29; none to skip)')
    ap.add_argument('--max-hits', type=int, default=40)
    ap.add_argument('--all', action='store_true', help='print every match')
    a = ap.parse_args(argv)
    if a.file:
        text = open(a.file, encoding='utf-8').read()
        seq = parse_sequence(text)
    elif a.seq:
        seq = parse_sequence(' '.join(a.seq))
    else:
        seq = parse_sequence(sys.stdin.read())
    mod = None if str(a.mod).lower() in ('none', 'off', '') else int(a.mod)
    res = identify(seq, mod=mod, max_hits=None if a.all else a.max_hits)
    print(format_identify(res, show_all=a.all or a.max_hits >= res['n_matches']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
