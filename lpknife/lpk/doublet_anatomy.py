"""Anatomy of surviving ciphertext doublets.

Lists every adjacent equal pair in full and compares separator, boundary and
rune-identity rates with the null given by all adjacent pairs. Also reports
near-doublet rates (difference ±1, and lag-2 equality).
"""
from __future__ import annotations

import collections
import math
from typing import Dict, List, Optional, Sequence

from .data import LAT, pages, parse_runes, SOLVED

MOD = 29


def _annotate_page(n: int, include_solved: bool = False):
    if n in SOLVED and not include_solved:
        raise ValueError(f'solved page {n} requires include_solved')
    text = pages()[n]
    vals, seps, lines, sects = parse_runes(text)
    return dict(page=n, runes=vals, seps=seps, lines=lines, sects=sects)


def _sep_flags(sep: str) -> dict:
    sep = sep or ''
    return dict(
        sep=sep,
        any_separator=bool(sep),
        at_word='-' in sep,
        at_line='/' in sep,
        at_sentence='.' in sep,
        at_section=any(c in sep for c in '&$§'),
    )


def _binom_z(observed, n, p):
    if n <= 0 or p <= 0 or p >= 1:
        return None
    mu = n * p
    sd = math.sqrt(n * p * (1 - p))
    if sd == 0:
        return None
    return (observed - mu) / sd


def _chi2_independence(a_yes, a_no, b_yes, b_no):
    """2x2 chi-square: group A vs B, feature yes/no. Returns chi2 and rates."""
    table = [[a_yes, a_no], [b_yes, b_no]]
    n = a_yes + a_no + b_yes + b_no
    if n == 0:
        return dict(chi2=None, n=0)
    row = [a_yes + a_no, b_yes + b_no]
    col = [a_yes + b_yes, a_no + b_no]
    chi2 = 0.0
    for i in range(2):
        for j in range(2):
            exp = row[i] * col[j] / n
            if exp > 0:
                chi2 += (table[i][j] - exp) ** 2 / exp
    return dict(
        chi2=chi2,
        n=n,
        group_a_rate=(a_yes / (a_yes + a_no)) if (a_yes + a_no) else None,
        group_b_rate=(b_yes / (b_yes + b_no)) if (b_yes + b_no) else None,
    )


def list_doublets(page_nums: Sequence[int], include_solved: bool = False) -> dict:
    """Every within-page doublet, plus page-boundary pairs, with full context."""
    annotated = [_annotate_page(int(n), include_solved=include_solved) for n in page_nums]
    doublets = []
    all_pairs = []
    for pg in annotated:
        r, seps, lines, sects = pg['runes'], pg['seps'], pg['lines'], pg['sects']
        for i in range(len(r) - 1):
            flags = _sep_flags(seps[i] if i < len(seps) else '')
            rec = dict(
                page=pg['page'],
                position=i,
                rune=int(r[i]),
                rune_latin=LAT[int(r[i])],
                next_rune=int(r[i + 1]),
                prev2=int(r[i - 2]) if i >= 2 else None,
                prev1=int(r[i - 1]) if i >= 1 else None,
                next2=int(r[i + 2]) if i + 2 < len(r) else None,
                line=lines[i],
                next_line=lines[i + 1],
                section=sects[i],
                next_section=sects[i + 1],
                involves_F=(int(r[i]) == 0),
                **flags,
            )
            rec['neighbours'] = [rec['prev2'], rec['prev1'], rec['rune'], rec['next_rune'], rec['next2']]
            rec['neighbours_latin'] = [None if v is None else LAT[v] for v in rec['neighbours']]
            all_pairs.append(rec)
            if r[i] == r[i + 1]:
                doublets.append(rec)

    boundary_pairs = []
    boundary_doublets = []
    for a, b in zip(annotated, annotated[1:]):
        if not a['runes'] or not b['runes']:
            continue
        left = int(a['runes'][-1])
        right = int(b['runes'][0])
        rec = dict(
            page_left=a['page'], page_right=b['page'],
            rune_left=left, rune_right=right,
            latin_left=LAT[left], latin_right=LAT[right],
            equal=(left == right),
            involves_F=(left == 0 or right == 0),
        )
        boundary_pairs.append(rec)
        if left == right:
            boundary_doublets.append(rec)

    return dict(
        pages=list(page_nums),
        n_pages=len(annotated),
        n_pairs=len(all_pairs),
        n_doublets=len(doublets),
        doublets=doublets,
        all_pairs=all_pairs,
        page_boundary_pairs=boundary_pairs,
        page_boundary_doublets=boundary_doublets,
        n_page_boundary_pairs=len(boundary_pairs),
        n_page_boundary_doublets=len(boundary_doublets),
    )


def near_doublet_rates(page_nums: Sequence[int], include_solved: bool = False) -> dict:
    annotated = [_annotate_page(int(n), include_solved=include_solved) for n in page_nums]
    n_pairs = 0
    diff_plus1 = 0  # c[i+1]-c[i] == 1
    diff_minus1 = 0  # == 28
    lag2_pairs = 0
    lag2_eq = 0
    lag2_by_page = []
    for pg in annotated:
        r = pg['runes']
        p_plus = p_minus = 0
        pc = max(0, len(r) - 1)
        for i in range(len(r) - 1):
            d = (int(r[i + 1]) - int(r[i])) % MOD
            n_pairs += 1
            if d == 1:
                diff_plus1 += 1
                p_plus += 1
            elif d == MOD - 1:
                diff_minus1 += 1
                p_minus += 1
        l2 = 0
        l2n = max(0, len(r) - 2)
        for i in range(len(r) - 2):
            lag2_pairs += 1
            if r[i] == r[i + 2]:
                lag2_eq += 1
                l2 += 1
        lag2_by_page.append(dict(page=pg['page'], lag2_pairs=l2n, lag2_equal=l2,
                                 rate=(l2 / l2n) if l2n else 0.0,
                                 diff_plus1=p_plus, diff_minus1=p_minus, pairs=pc))
    expected = 1.0 / MOD
    return dict(
        pairs=n_pairs,
        diff_plus1_count=diff_plus1,
        diff_minus1_count=diff_minus1,
        diff_pm1_count=diff_plus1 + diff_minus1,
        diff_plus1_rate=(diff_plus1 / n_pairs) if n_pairs else 0.0,
        diff_minus1_rate=(diff_minus1 / n_pairs) if n_pairs else 0.0,
        diff_pm1_rate=((diff_plus1 + diff_minus1) / n_pairs) if n_pairs else 0.0,
        expected_one_bin=expected,
        expected_pm1=2.0 / MOD,
        lag2_pairs=lag2_pairs,
        lag2_equal=lag2_eq,
        lag2_rate=(lag2_eq / lag2_pairs) if lag2_pairs else 0.0,
        lag2_expected_rate=expected,
        lag2_expected_count=lag2_pairs * expected,
        lag2_by_page=lag2_by_page,
        z_plus1=_binom_z(diff_plus1, n_pairs, expected),
        z_minus1=_binom_z(diff_minus1, n_pairs, expected),
        z_lag2=_binom_z(lag2_eq, lag2_pairs, expected),
    )


def null_tests(listing: dict) -> dict:
    pairs = listing['all_pairs']
    dbl = listing['doublets']
    n_p = len(pairs)
    n_d = len(dbl)

    def count(rows, key):
        return sum(1 for r in rows if r.get(key))

    features = ('any_separator', 'at_word', 'at_line', 'at_sentence', 'at_section', 'involves_F')
    tests = {}
    for feat in features:
        d_yes = count(dbl, feat)
        p_yes = count(pairs, feat)
        tests[feat] = dict(
            doublets_yes=d_yes,
            doublets_n=n_d,
            doublet_rate=(d_yes / n_d) if n_d else None,
            pairs_yes=p_yes,
            pairs_n=n_p,
            pair_rate=(p_yes / n_p) if n_p else None,
            expected_among_doublets=(n_d * p_yes / n_p) if n_p else None,
            z=_binom_z(d_yes, n_d, (p_yes / n_p) if n_p else 0.0),
            chi2=_chi2_independence(d_yes, n_d - d_yes, p_yes - d_yes, (n_p - n_d) - (p_yes - d_yes)),
        )

    # Per-rune doublet counts vs independence null n_pairs * p_r^2
    rune_counts = collections.Counter()
    first_counts = collections.Counter()
    for rec in pairs:
        first_counts[rec['rune']] += 1
    for rec in dbl:
        rune_counts[rec['rune']] += 1
    n_runes = 0
    unigram = collections.Counter()
    # reconstruct unigram from pair firsts plus last runes is messy; use first+last per page via pairs
    # Use observed pair first-rune counts as exposure.
    per_rune = []
    for r in range(MOD):
        obs = rune_counts[r]
        # expected under uniform 1/29 of doublets, and under unigram from pair starts
        per_rune.append(dict(
            rune=r, latin=LAT[r],
            doublet_count=obs,
            pair_starts=first_counts[r],
            share_of_doublets=(obs / n_d) if n_d else None,
            expected_uniform=(n_d / MOD) if n_d else None,
        ))
    chi2_uniform = 0.0
    if n_d:
        exp = n_d / MOD
        chi2_uniform = sum((rune_counts[r] - exp) ** 2 / exp for r in range(MOD))

    b_pairs = listing['n_page_boundary_pairs']
    b_dbl = listing['n_page_boundary_doublets']
    within_rate = (n_d / n_p) if n_p else None
    return dict(
        features=tests,
        per_rune=per_rune,
        rune_chi2_uniform=chi2_uniform,
        page_boundary=dict(
            pairs=b_pairs,
            doublets=b_dbl,
            rate=(b_dbl / b_pairs) if b_pairs else None,
            within_page_doublet_rate=within_rate,
            expected_if_within_rate=(b_pairs * within_rate) if within_rate is not None else None,
            expected_if_random=(b_pairs / MOD) if b_pairs else None,
        ),
        note='Null rates are the corresponding rates among all adjacent pairs. Information only.',
    )


def analyse_doublets(page_nums: Sequence[int], include_solved: bool = False) -> dict:
    listing = list_doublets(page_nums, include_solved=include_solved)
    near = near_doublet_rates(page_nums, include_solved=include_solved)
    tests = null_tests(listing)
    # Drop the bulky all_pairs list from the returned listing copy used in reports;
    # keep the full doublet list. all_pairs is only needed for the null tests.
    slim = dict(listing)
    slim.pop('all_pairs', None)
    return dict(listing=slim, near=near, tests=tests)


def format_anatomy(report: dict) -> str:
    listing = report['listing']
    near = report['near']
    tests = report['tests']
    lines = ['=== Doublet anatomy ===']
    lines.append(
        f"within-page doublets={listing['n_doublets']}  pairs={listing['n_pairs']}  "
        f"page-boundary pairs={listing['n_page_boundary_pairs']}  "
        f"page-boundary doublets={listing['n_page_boundary_doublets']}"
    )
    lines.append('Every within-page doublet:')
    lines.append(
        'page  pos  rune latin  prev2 prev1 next next2  sep  word line sent sect  F  '
        'line# next_line  section next_section  neighbours_latin'
    )
    for d in listing['doublets']:
        lines.append(
            f"{d['page']:4d}  {d['position']:3d}  {d['rune']:2d} {d['rune_latin']:<3s}  "
            f"{str(d['prev2']):>5s} {str(d['prev1']):>5s} {d['next_rune']:4d} {str(d['next2']):>5s}  "
            f"{d['sep']!r}  word={d['at_word']} line={d['at_line']} sent={d['at_sentence']} sect={d['at_section']}  "
            f"F={d['involves_F']}  L{d['line']}->L{d['next_line']}  S{d['section']}->S{d['next_section']}  "
            f"{d['neighbours_latin']}"
        )
    lines.append('Page-boundary pairs (last rune of page i vs first of next selected page):')
    for b in listing['page_boundary_pairs']:
        lines.append(
            f"  {b['page_left']}->{b['page_right']}: {b['rune_left']} {b['latin_left']} | "
            f"{b['rune_right']} {b['latin_right']}  equal={b['equal']}  F={b['involves_F']}"
        )
    lines.append('Null tests (doublets vs all adjacent pairs):')
    for feat, t in tests['features'].items():
        lines.append(
            f"  {feat}: doublets {t['doublets_yes']}/{t['doublets_n']} rate={t['doublet_rate']}  "
            f"pairs {t['pairs_yes']}/{t['pairs_n']} rate={t['pair_rate']}  "
            f"expected_among_doublets={t['expected_among_doublets']}  z={t['z']}  chi2={t['chi2']}"
        )
    lines.append(f"Per-rune doublet counts (chi2 vs uniform among doublets={tests['rune_chi2_uniform']}):")
    for row in tests['per_rune']:
        lines.append(
            f"  rune {row['rune']:2d} {row['latin']:<3s}: doublets={row['doublet_count']}  "
            f"pair_starts={row['pair_starts']}  share={row['share_of_doublets']}  "
            f"expected_uniform={row['expected_uniform']}"
        )
    pb = tests['page_boundary']
    lines.append(
        f"Page-boundary doublets: {pb['doublets']}/{pb['pairs']} rate={pb['rate']}  "
        f"within-page rate={pb['within_page_doublet_rate']}  "
        f"expected_if_within={pb['expected_if_within_rate']}  expected_if_random={pb['expected_if_random']}"
    )
    lines.append('Near-doublet rates:')
    lines.append(
        f"  diff +1: count={near['diff_plus1_count']} rate={near['diff_plus1_rate']}  "
        f"expected={near['expected_one_bin']}  z={near['z_plus1']}"
    )
    lines.append(
        f"  diff -1 (28): count={near['diff_minus1_count']} rate={near['diff_minus1_rate']}  "
        f"expected={near['expected_one_bin']}  z={near['z_minus1']}"
    )
    lines.append(
        f"  diff ±1: count={near['diff_pm1_count']} rate={near['diff_pm1_rate']}  "
        f"expected={near['expected_pm1']}"
    )
    lines.append(
        f"  lag-2 equality c[i]==c[i-2]: count={near['lag2_equal']}/{near['lag2_pairs']}  "
        f"rate={near['lag2_rate']}  expected_rate={near['lag2_expected_rate']}  "
        f"expected_count={near['lag2_expected_count']}  z={near['z_lag2']}"
    )
    for row in near['lag2_by_page']:
        lines.append(
            f"    page {row['page']}: lag2={row['lag2_equal']}/{row['lag2_pairs']} rate={row['rate']}  "
            f"diff+1={row['diff_plus1']} diff-1={row['diff_minus1']} pairs={row['pairs']}"
        )
    lines.append(tests.get('note') or '')
    return '\n'.join(lines)
