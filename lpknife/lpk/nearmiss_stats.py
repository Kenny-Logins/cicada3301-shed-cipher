"""Near-miss counts, chance expectation, and observed-vs-expected reports.

The detector in ``nearmiss`` flags one output. This module counts those flags
across a sweep, estimates how many flags the same detector raises on null
outputs, and compares the two. Counts and chance figures are information only:
every output is kept, and a row is labelled ``consistent with chance`` or
``above chance`` from the numbers, never dropped.

Reusable from the running-key sweep, the generic offset sweep, stack ranking
and unknown-key search.
"""
from __future__ import annotations

import math
from typing import Iterable, List, Optional, Sequence

# One-sided significance level before Bonferroni. Applied to the Poisson
# upper tail of the observed count given the null expected count.
ALPHA = 0.05
HINT_POLY = 'polyalphabetic'
HINT_OTHER = 'other'
VERDICT_ABOVE = 'above chance'
VERDICT_CHANCE = 'consistent with chance'
VERDICT_NO_NULL = 'null sample not run'


def hint_bucket(hint_kind) -> str:
    """Split detector hints into the polyalphabetic hint and every other hint."""
    if str(hint_kind or '').strip().lower() == HINT_POLY:
        return HINT_POLY
    return HINT_OTHER


def empty_counts() -> dict:
    return dict(n=0, near_miss=0, polyalphabetic=0, other=0, readable=0, quad_pass=0)


def add_counts(dst: dict, src: dict) -> dict:
    for key in ('n', 'near_miss', 'polyalphabetic', 'other', 'readable', 'quad_pass'):
        dst[key] = int(dst.get(key) or 0) + int(src.get(key) or 0)
    return dst


def tally_flags(flags: Iterable[dict], n_outputs: Optional[int] = None) -> dict:
    """Count near-miss flags. ``flags`` items need ``near_miss`` and optional hint/quad."""
    counts = empty_counts()
    seen = 0
    for row in flags:
        seen += 1
        if row.get('readable'):
            counts['readable'] += 1
        if row.get('quad_pass'):
            counts['quad_pass'] += 1
        if not row.get('near_miss'):
            continue
        counts['near_miss'] += 1
        bucket = hint_bucket(row.get('hint_kind') or (row.get('near_miss_info') or {}).get('hint_kind'))
        counts[bucket] += 1
    counts['n'] = int(n_outputs) if n_outputs is not None else seen
    return counts


def poisson_upper_tail(observed: int, expected: float) -> Optional[float]:
    """P(X >= observed) for X ~ Poisson(expected). None if expected is missing."""
    if expected is None or not math.isfinite(float(expected)):
        return None
    k = int(observed)
    lam = float(expected)
    if k <= 0:
        return 1.0
    if lam <= 0.0:
        return 0.0
    try:
        from scipy.stats import poisson
        return float(poisson.sf(k - 1, lam))
    except Exception:
        return _poisson_sf_fallback(k, lam)


def _poisson_sf_fallback(k: int, lam: float) -> float:
    """Upper tail without scipy: sum_{i>=k} e^{-lam} lam^i / i!."""
    # Recurrence from i=0. Fine for the counts this report produces.
    term = math.exp(-lam)
    cdf_prev = 0.0
    if k <= 0:
        return 1.0
    cdf_prev = term
    for i in range(1, k):
        term *= lam / i
        cdf_prev += term
        if cdf_prev >= 1.0:
            return 0.0
    return max(0.0, min(1.0, 1.0 - cdf_prev))


def rate_upper_95(hits: int, n: int) -> Optional[float]:
    """One-sided 95% upper bound on a binomial rate. Used when a null sample saw 0 hits."""
    if n <= 0:
        return None
    hits = int(hits)
    n = int(n)
    if hits <= 0:
        return 1.0 - (0.05 ** (1.0 / n))
    if hits >= n:
        return 1.0
    try:
        from scipy.stats import beta
        return float(beta.ppf(0.95, hits + 1, n - hits))
    except Exception:
        # Wilson-style fallback, slightly conservative.
        p = hits / n
        z = 1.64485
        den = 1.0 + z * z / n
        centre = p + z * z / (2.0 * n)
        margin = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n))
        return min(1.0, (centre + margin) / den)


def conditional_binomial_upper(observed: int, n_outputs: int, null_hits: int, null_n: int) -> Optional[float]:
    """Upper tail of a conditional binomial test of two rates.

    Given the total hits ``observed + null_hits``, and assuming the observed
    sweep and the null sample share one rate, the observed count is
    Binomial(total, n_outputs / (n_outputs + null_n)). This accounts for
    uncertainty in the estimated null rate. Poisson, by contrast, treats the
    expected count as known.
    """
    observed = int(observed)
    n_outputs = int(n_outputs)
    null_hits = int(null_hits)
    null_n = int(null_n)
    if n_outputs <= 0 or null_n <= 0:
        return None
    total = observed + null_hits
    if total <= 0 or observed <= 0:
        return 1.0
    p = n_outputs / (n_outputs + null_n)
    try:
        from scipy.stats import binom
        return float(binom.sf(observed - 1, total, p))
    except Exception:
        # Direct sum; total hits in these reports stay modest.
        from math import comb
        tail = 0.0
        for k in range(observed, total + 1):
            tail += comb(total, k) * (p ** k) * ((1.0 - p) ** (total - k))
        return max(0.0, min(1.0, tail))


def expectation_row(observed: int, n_outputs: int, null_hits: int, null_n: int,
                    n_tests: int = 1, alpha: float = ALPHA,
                    cap_reached: bool = False, min_null_hits: int = 0) -> dict:
    """Observed count vs chance expectation from a null sample.

    ``expected = (null_hits / null_n) * n_outputs``.
    ``ratio = observed / expected`` (None when expected is 0).
    ``p_poisson`` is the Poisson upper tail using ``expected`` and treats that
    expected count as known. The decision p-value is a conditional binomial
    test, which accounts for uncertainty in the null rate.
    When the adaptive sampler hits its cap before ``min_null_hits``, and the
    null sample saw 0 hits, ``expected`` is 0; the significance decision then
    uses a 95% upper bound on the null rate so a capped sample cannot
    manufacture a zero expected count. Bonferroni uses ``n_tests``.
    """
    observed = int(observed)
    n_outputs = int(n_outputs)
    null_hits = int(null_hits)
    null_n = int(null_n)
    n_tests = max(1, int(n_tests))
    alpha = float(alpha)
    if null_n <= 0:
        return dict(
            observed=observed, n_outputs=n_outputs, null_hits=null_hits, null_n=null_n,
            null_rate=None, expected=None, expected_decision=None, ratio=None,
            p_poisson=None, p_bonferroni=None, n_tests=n_tests, alpha=alpha,
            alpha_bonferroni=alpha / n_tests, verdict=VERDICT_NO_NULL,
            used_rate_upper_bound=False,
        )
    null_rate = null_hits / null_n
    expected = null_rate * n_outputs
    used_bound = bool(cap_reached and null_hits < int(min_null_hits or 0) and null_hits == 0)
    if used_bound:
        bound = rate_upper_95(0, null_n) or 0.0
        expected_decision = bound * n_outputs
    else:
        expected_decision = expected
    p_point = poisson_upper_tail(observed, expected) if expected > 0 else (
        1.0 if observed <= 0 else 0.0
    )
    p_cond = conditional_binomial_upper(observed, n_outputs, null_hits, null_n)
    if used_bound:
        p_decision = poisson_upper_tail(observed, expected_decision)
    else:
        p_decision = p_cond
    p_bonf = None if p_decision is None else min(1.0, p_decision * n_tests)
    ratio = None if expected <= 0 else (observed / expected)
    alpha_b = alpha / n_tests
    above = (
        p_bonf is not None
        and observed > expected
        and observed > expected_decision
        and p_bonf < alpha
    )
    verdict = VERDICT_ABOVE if above else VERDICT_CHANCE
    underpowered = bool(used_bound and n_outputs > 0 and expected_decision >= 1.0)
    return dict(
        observed=observed, n_outputs=n_outputs, null_hits=null_hits, null_n=null_n,
        null_rate=null_rate, expected=expected, expected_decision=expected_decision,
        ratio=ratio, p_poisson=p_point, p_conditional=p_cond, p_decision=p_decision,
        p_bonferroni=p_bonf, n_tests=n_tests, alpha=alpha, alpha_bonferroni=alpha_b,
        verdict=verdict, used_rate_upper_bound=used_bound, underpowered=underpowered,
        cap_reached=bool(cap_reached), min_null_hits=int(min_null_hits or 0),
        test='conditional binomial' if not used_bound else 'poisson upper bound after null cap',
    )


def compare_counts(observed: dict, null_counts: dict, n_tests: int = 1,
                   alpha: float = ALPHA) -> dict:
    """Expectation rows for total / polyalphabetic / other / readable / quad_pass."""
    n_outputs = int(observed.get('n') or 0)
    null_n = int(null_counts.get('n') or 0)
    cap_reached = bool(null_counts.get('cap_reached'))
    min_null_hits = int(null_counts.get('min_null_hits') or 0)
    out = {}
    for key in ('near_miss', 'polyalphabetic', 'other', 'readable', 'quad_pass'):
        out[key] = expectation_row(
            int(observed.get(key) or 0), n_outputs,
            int(null_counts.get(key) or 0), null_n,
            n_tests=n_tests, alpha=alpha,
            cap_reached=cap_reached, min_null_hits=min_null_hits,
        )
    out['observed'] = dict(observed)
    out['null'] = dict(null_counts)
    return out


def compare_summed_variants(variant_expectations: Sequence[dict], n_tests: int = 1,
                            alpha: float = ALPHA) -> dict:
    """All-row comparison: expected counts are the sum of the per-variant expected counts.

    Each variant has its own null sample, so the all-row decision uses the
    Poisson upper tail of the observed sum given that summed expected count.
    Per-variant rows keep the conditional binomial test.
    """
    n_tests = max(1, int(n_tests))
    alpha = float(alpha)
    out = {}
    observed_all = {}
    for key in ('near_miss', 'polyalphabetic', 'other', 'readable', 'quad_pass'):
        rows = [(exp or {}).get(key) or {} for exp in variant_expectations]
        if not rows or any(r.get('expected') is None and r.get('verdict') == VERDICT_NO_NULL for r in rows):
            observed = sum(int(r.get('observed') or 0) for r in rows)
            n_outputs = sum(int(r.get('n_outputs') or 0) for r in rows)
            out[key] = expectation_row(observed, n_outputs, 0, 0, n_tests=n_tests, alpha=alpha)
            observed_all[key] = observed
            continue
        observed = sum(int(r.get('observed') or 0) for r in rows)
        n_outputs = sum(int(r.get('n_outputs') or 0) for r in rows)
        expected = sum(float(r.get('expected') or 0.0) for r in rows)
        expected_decision = sum(float(r.get('expected_decision') or 0.0) for r in rows)
        null_hits = sum(int(r.get('null_hits') or 0) for r in rows)
        null_n = sum(int(r.get('null_n') or 0) for r in rows)
        used_bound = any(r.get('used_rate_upper_bound') for r in rows)
        cap_reached = any(r.get('cap_reached') for r in rows)
        min_null_hits = max((int(r.get('min_null_hits') or 0) for r in rows), default=0)
        p_point = poisson_upper_tail(observed, expected) if expected > 0 else (
            1.0 if observed <= 0 else 0.0
        )
        p_decision = poisson_upper_tail(observed, expected_decision) if expected_decision > 0 else (
            1.0 if observed <= 0 else 0.0
        )
        p_bonf = None if p_decision is None else min(1.0, p_decision * n_tests)
        ratio = None if expected <= 0 else (observed / expected)
        above = (
            p_bonf is not None
            and observed > expected
            and observed > expected_decision
            and p_bonf < alpha
        )
        out[key] = dict(
            observed=observed, n_outputs=n_outputs, null_hits=null_hits, null_n=null_n,
            null_rate=None if null_n <= 0 else (null_hits / null_n),
            expected=expected, expected_decision=expected_decision, ratio=ratio,
            p_poisson=p_point, p_conditional=None, p_decision=p_decision,
            p_bonferroni=p_bonf, n_tests=n_tests, alpha=alpha,
            alpha_bonferroni=alpha / n_tests,
            verdict=VERDICT_ABOVE if above else VERDICT_CHANCE,
            used_rate_upper_bound=used_bound, underpowered=False,
            cap_reached=cap_reached, min_null_hits=min_null_hits,
            test='poisson on summed per-variant expected counts',
        )
        observed_all[key] = observed
    out['observed'] = observed_all
    out['null'] = dict(summed=True)
    return out


def format_p(p) -> str:
    if p is None:
        return 'n/a'
    if p == 0.0:
        return '0'
    if p < 1e-4:
        return f'{p:.3e}'
    return f'{p:.6f}'


def format_ratio(ratio) -> str:
    if ratio is None:
        return 'n/a'
    if not math.isfinite(ratio):
        return 'inf'
    return f'{ratio:.4f}'


def format_expected(expected) -> str:
    if expected is None:
        return 'n/a'
    return f'{expected:.4f}'


def summary_header() -> str:
    return (
        'page  text  mode  skip  outputs  quad_pass  readable  near_miss  poly  other  '
        'null_n  null_hits  expected  expected_decision  ratio  p_poisson  p_bonferroni  verdict'
    )


def format_summary_line(row: dict) -> str:
    skip = row.get('skip')
    skip_s = 'none' if skip is None or skip == '' else str(skip)
    exp = row.get('expectation') or {}
    total = exp.get('near_miss') or {}
    return (
        f"{row.get('page', '')}  {row.get('text_id', '')}  {row.get('mode', 'all')}  "
        f"{skip_s}  {row.get('n', 0)}  {row.get('quad_pass', 0)}  {row.get('readable', 0)}  {row.get('near_miss', 0)}  "
        f"{row.get('polyalphabetic', 0)}  {row.get('other', 0)}  "
        f"{total.get('null_n', row.get('null_n', 'n/a'))}  "
        f"{total.get('null_hits', 'n/a')}  "
        f"{format_expected(total.get('expected'))}  "
        f"{format_expected(total.get('expected_decision'))}  "
        f"{format_ratio(total.get('ratio'))}  "
        f"{format_p(total.get('p_poisson'))}  {format_p(total.get('p_bonferroni'))}  "
        f"{total.get('verdict', VERDICT_NO_NULL)}"
    )


def format_report(rows: Sequence[dict], n_tests: int, alpha: float = ALPHA,
                  seed: int = 3301, null_n: Optional[int] = None) -> str:
    """Human-readable observed-vs-expected table. Neutral wording."""
    lines = [
        'Near-miss counts versus chance (information only; every output is kept).',
        f'Significance: conditional binomial test, alpha={alpha}, Bonferroni over {n_tests} '
        f'page/text pair(s) so the per-pair threshold is {alpha / max(1, n_tests):.6g}.',
        'A pair is labelled "above chance" only when the observed near-miss count '
        'exceeds the expected count and the Bonferroni-adjusted p-value is below alpha. '
        'Otherwise the pair is labelled "consistent with chance".',
        'The decision p-value is a conditional binomial test of the observed count '
        'against the null hits, which accounts for uncertainty in the estimated null rate. '
        'The Poisson upper tail is also printed; it treats the expected count as known.',
        'Readable means quad >= -6.20 AND English-like IoC when length is at least 50 '
        '(|z_english| <= 3 and z_random >= 3). Shorter texts need the length-aware '
        'quad threshold in lpk.nearmiss. quad_pass is the old quad-only count. '
        'A readable output is not a near-miss.',
        f'Null sample: one shuffled-ciphertext sample per (mode, skip) variant, '
        f'seed={seed}. The all row expected count is the sum of the per-variant '
        f'expected counts.'
        + (f' Starting nulls per variant={null_n}.' if null_n is not None else ''),
        'Hint split: poly = polyalphabetic hint; other = transposition, substitution or unknown.',
        '',
        summary_header(),
    ]
    for row in rows:
        lines.append(format_summary_line(row))
        exp = row.get('expectation') or {}
        for key, label in (('polyalphabetic', 'poly'), ('other', 'other'),
                           ('readable', 'readable'), ('quad_pass', 'quad_pass')):
            part = exp.get(key) or {}
            if not part:
                continue
            lines.append(
                f"    {label}: observed={part.get('observed')}  "
                f"null_hits={part.get('null_hits')}  null_n={part.get('null_n')}  "
                f"null_rate={part.get('null_rate')}  expected={format_expected(part.get('expected'))}  "
                f"ratio={format_ratio(part.get('ratio'))}  p={format_p(part.get('p_poisson'))}  "
                f"p_decision={format_p(part.get('p_decision'))}  "
                f"p_bonf={format_p(part.get('p_bonferroni'))}  {part.get('verdict')}"
            )
            if part.get('used_rate_upper_bound'):
                lines.append(
                    f"    {label}: null sampling hit the cap with 0 hits; point expected count is 0. "
                    f"Significance uses the 95% upper bound on the null rate "
                    f"(expected_decision={format_expected(part.get('expected_decision'))})."
                )
            if part.get('cap_reached'):
                lines.append(
                    f"    {label}: null sample cap reached at n={part.get('null_n')} "
                    f"with {part.get('null_hits')} hits "
                    f"(minimum requested hits={part.get('min_null_hits')})."
                )
            if part.get('underpowered'):
                lines.append(
                    f"    {label}: null sample size {part.get('null_n')} is small for this "
                    f"output count; a rare flag rate can show 0 null hits by chance."
                )
    return '\n'.join(lines)


def tsv_rows(rows: Sequence[dict]) -> str:
    header = [
        'page', 'text_id', 'mode', 'skip', 'outputs', 'quad_pass', 'readable', 'near_miss',
        'polyalphabetic', 'other', 'null_n', 'null_hits', 'null_rate',
        'expected', 'expected_decision', 'ratio', 'p_poisson', 'p_decision',
        'p_bonferroni', 'n_tests', 'verdict',
        'poly_observed', 'poly_expected', 'poly_p_bonferroni', 'poly_verdict',
        'other_observed', 'other_expected', 'other_p_bonferroni', 'other_verdict',
    ]
    lines = ['\t'.join(header)]
    for row in rows:
        exp = row.get('expectation') or {}
        total = exp.get('near_miss') or {}
        poly = exp.get('polyalphabetic') or {}
        other = exp.get('other') or {}
        skip = row.get('skip')
        vals = [
            row.get('page', ''),
            row.get('text_id', ''),
            row.get('mode', 'all'),
            'none' if skip is None or skip == '' else skip,
            row.get('n', 0),
            row.get('quad_pass', 0),
            row.get('readable', 0),
            row.get('near_miss', 0),
            row.get('polyalphabetic', 0),
            row.get('other', 0),
            total.get('null_n', ''),
            total.get('null_hits', ''),
            total.get('null_rate', ''),
            total.get('expected', ''),
            total.get('expected_decision', ''),
            total.get('ratio', ''),
            total.get('p_poisson', ''),
            total.get('p_decision', ''),
            total.get('p_bonferroni', ''),
            total.get('n_tests', ''),
            total.get('verdict', ''),
            poly.get('observed', ''),
            poly.get('expected', ''),
            poly.get('p_bonferroni', ''),
            poly.get('verdict', ''),
            other.get('observed', ''),
            other.get('expected', ''),
            other.get('p_bonferroni', ''),
            other.get('verdict', ''),
        ]
        lines.append('\t'.join('' if v is None else str(v) for v in vals))
    return '\n'.join(lines) + '\n'


def json_ready(obj):
    """Convert numpy scalars so json.dumps can write the report."""
    if isinstance(obj, dict):
        return {str(k): json_ready(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_ready(v) for v in obj]
    if hasattr(obj, 'item') and not isinstance(obj, (bytes, str)):
        try:
            return obj.item()
        except Exception:
            return obj
    return obj
