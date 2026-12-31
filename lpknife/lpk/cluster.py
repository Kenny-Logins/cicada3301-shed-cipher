"""Cluster Liber Primus pages that may share a key or method.

Per-page statistics: IoC, periodic IoC, doublet rate, unigram profile, and
difference profiles. Pairwise tests: cross-IoC (Friedman kappa), aligned
coincidence, unigram cosine, sorted-unigram cosine, periodic-IoC correlation,
and difference-profile correlation.

Cluster assignments, the full pairwise matrix, and a short report are all
returned. Nothing is dropped.
"""
from __future__ import annotations

from typing import List, Sequence

import numpy as np

from .data import load_unit, select_pages, status
from .nearmiss import ioc_of

MOD = 29
MAX_PERIOD = 12


def _counts(seq, mod=MOD):
    c = np.zeros(mod, dtype=np.float64)
    for v in seq:
        c[int(v) % mod] += 1
    return c


def _profile(seq, mod=MOD):
    c = _counts(seq, mod)
    s = c.sum()
    return c / s if s else c


def doublet_rate(seq) -> float:
    if len(seq) < 2:
        return 0.0
    hits = sum(1 for i in range(1, len(seq)) if int(seq[i]) == int(seq[i - 1]))
    return hits / (len(seq) - 1)


def periodic_ioc(seq, max_period=MAX_PERIOD) -> List[float]:
    out = []
    n = len(seq)
    for p in range(1, max_period + 1):
        cols = []
        for r in range(p):
            col = seq[r::p]
            if len(col) >= 2:
                cols.append(ioc_of(col, MOD))
        out.append(float(sum(cols) / len(cols)) if cols else 0.0)
    return out


def difference_profile(seq, lag=1) -> np.ndarray:
    if len(seq) <= lag:
        return np.zeros(MOD, dtype=np.float64)
    diffs = [(int(seq[i + lag]) - int(seq[i])) % MOD for i in range(len(seq) - lag)]
    return _profile(diffs)


def page_stats(seq: Sequence[int]) -> dict:
    seq = [int(v) % MOD for v in seq]
    uni = _profile(seq)
    return dict(
        n=len(seq),
        ioc=float(ioc_of(seq, MOD)) if len(seq) > 1 else 0.0,
        periodic_ioc=periodic_ioc(seq),
        doublet_rate=doublet_rate(seq),
        unigram=uni.tolist(),
        unigram_sorted=sorted(uni.tolist(), reverse=True),
        diff1=difference_profile(seq, 1).tolist(),
        diff2=difference_profile(seq, 2).tolist(),
    )


def _cosine(a, b) -> float:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def _corr(a, b) -> float:
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    if len(a) < 2 or np.std(a) == 0 or np.std(b) == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def cross_ioc(a: Sequence[int], b: Sequence[int]) -> float:
    """Friedman-style kappa: 29 * sum p_i(a) p_i(b). 1.0 is random."""
    pa, pb = _profile(a), _profile(b)
    return float(MOD * np.dot(pa, pb))


def aligned_coincidence(a: Sequence[int], b: Sequence[int]) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    hits = sum(1 for i in range(n) if int(a[i]) % MOD == int(b[i]) % MOD)
    return hits / n * MOD


def pairwise(sa, sb, a, b) -> dict:
    return dict(
        cross_ioc=cross_ioc(a, b),
        aligned_coincidence=aligned_coincidence(a, b),
        unigram_cosine=_cosine(sa['unigram'], sb['unigram']),
        sorted_unigram_cosine=_cosine(sa['unigram_sorted'], sb['unigram_sorted']),
        periodic_corr=_corr(sa['periodic_ioc'], sb['periodic_ioc']),
        diff1_cosine=_cosine(sa['diff1'], sb['diff1']),
        ioc_delta=abs(sa['ioc'] - sb['ioc']),
        doublet_delta=abs(sa['doublet_rate'] - sb['doublet_rate']),
    )


def similarity(pair) -> float:
    """Blend of pairwise tests. Higher means more likely shared key or method.

    Unigram cosine carries most of the weight: pages enciphered with the same
    repeating key keep similar ciphertext letter counts. Cross-IoC and periodic
    IoC add Friedman-style and period evidence. Sorted unigrams stay as a
    substitution-invariant check.
    """
    return (
        0.55 * pair['unigram_cosine']
        + 0.15 * pair['sorted_unigram_cosine']
        + 0.15 * min(pair['cross_ioc'] / 1.8, 1.0)
        + 0.15 * max(0.0, pair['periodic_corr'])
    )


def _agglomerate(n, sim, threshold):
    """Average-linkage clustering. Merge while mean similarity >= threshold."""
    clusters = [[i] for i in range(n)]

    def mean_sim(c1, c2):
        vals = [sim[i][j] for i in c1 for j in c2]
        return sum(vals) / len(vals) if vals else 0.0

    while len(clusters) > 1:
        best = (-1.0, None, None)
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                s = mean_sim(clusters[i], clusters[j])
                if s > best[0]:
                    best = (s, i, j)
        if best[0] < threshold:
            break
        i, j = best[1], best[2]
        merged = clusters[i] + clusters[j]
        clusters = [c for k, c in enumerate(clusters) if k not in (i, j)]
        clusters.append(merged)
    clusters.sort(key=lambda c: min(c))
    assign = [0] * n
    for cid, members in enumerate(clusters, start=1):
        for i in members:
            assign[i] = cid
    return clusters, assign


def cluster_pages(pages='unsolved', include_solved=False, threshold=0.89, page_units=None):
    """Cluster selected pages. ``page_units`` overrides page loading (for tests)."""
    if page_units is None:
        nums = select_pages(pages, include_solved=include_solved)
        units = []
        for n in nums:
            vals, seps = load_unit([n], include_solved=include_solved)
            units.append(dict(pages=[n], label=str(n), vals=vals, seps=seps, status=status(n)))
    else:
        units = list(page_units)
        if not include_solved:
            kept = []
            for u in units:
                if any(status(n) == 'solved' for n in u['pages']):
                    continue
                kept.append(u)
            units = kept

    stats = [page_stats(u['vals']) for u in units]
    n = len(units)
    matrix = [[None] * n for _ in range(n)]
    sim = [[0.0] * n for _ in range(n)]
    for i in range(n):
        matrix[i][i] = dict(
            cross_ioc=stats[i]['ioc'],
            aligned_coincidence=float(MOD),
            unigram_cosine=1.0,
            sorted_unigram_cosine=1.0,
            periodic_corr=1.0,
            diff1_cosine=1.0,
            ioc_delta=0.0,
            doublet_delta=0.0,
            similarity=1.0,
        )
        sim[i][i] = 1.0
        for j in range(i + 1, n):
            pair = pairwise(stats[i], stats[j], units[i]['vals'], units[j]['vals'])
            pair['similarity'] = similarity(pair)
            matrix[i][j] = matrix[j][i] = pair
            sim[i][j] = sim[j][i] = pair['similarity']

    groups, assign = _agglomerate(n, sim, float(threshold))
    clusters = []
    for cid, members in enumerate(groups, start=1):
        clusters.append(dict(
            cluster=cid,
            pages=[units[i]['label'] for i in members],
            page_numbers=[units[i]['pages'][0] for i in members],
            size=len(members),
        ))
    assignments = [
        dict(page=units[i]['label'], pages=units[i]['pages'], cluster=assign[i],
             n=stats[i]['n'], ioc=stats[i]['ioc'], doublet_rate=stats[i]['doublet_rate'],
             periodic_ioc=stats[i]['periodic_ioc'])
        for i in range(n)
    ]
    report = format_report(units, stats, matrix, assignments, clusters, threshold)
    return dict(
        pages=[u['label'] for u in units],
        units=units,
        stats=stats,
        matrix=matrix,
        similarity=sim,
        assignments=assignments,
        clusters=clusters,
        threshold=threshold,
        report=report,
    )


def format_report(units, stats, matrix, assignments, clusters, threshold) -> str:
    lines = []
    lines.append('Page clustering report')
    lines.append(f'Pages: {len(units)}  threshold={threshold}')
    lines.append('Scores and clusters are information only; every page is listed.')
    lines.append('')
    lines.append('Per-page statistics:')
    for u, st in zip(units, stats):
        peak_p = int(np.argmax(st['periodic_ioc'])) + 1
        lines.append(
            f"  page {u['label']:>4s}  n={st['n']:4d}  ioc={st['ioc']:.4f}  "
            f"doublet={st['doublet_rate']:.4f}  peak_period={peak_p}  "
            f"periodic_ioc={','.join(f'{x:.3f}' for x in st['periodic_ioc'])}"
        )
    lines.append('')
    lines.append('Cluster assignments:')
    for row in assignments:
        lines.append(f"  page {row['page']:>4s}  cluster {row['cluster']}")
    lines.append('')
    lines.append('Clusters:')
    for c in clusters:
        lines.append(f"  cluster {c['cluster']}: {', '.join(c['pages'])}")
    lines.append('')
    lines.append('Full pairwise matrix (similarity / cross-IoC / unigram cosine / periodic corr):')
    labels = [u['label'] for u in units]
    header = '        ' + ' '.join(f'{lb:>7s}' for lb in labels)
    lines.append(header)
    for i, lb in enumerate(labels):
        cells = []
        for j in range(len(labels)):
            cells.append(f"{matrix[i][j]['similarity']:7.3f}")
        lines.append(f'{lb:>7s} ' + ' '.join(cells))
    lines.append('')
    lines.append('Pairwise details:')
    for i in range(len(units)):
        for j in range(i + 1, len(units)):
            p = matrix[i][j]
            lines.append(
                f"  {labels[i]} vs {labels[j]}  sim={p['similarity']:.4f}  "
                f"cross_ioc={p['cross_ioc']:.4f}  aligned={p['aligned_coincidence']:.4f}  "
                f"unigram_cos={p['unigram_cosine']:.4f}  sorted_cos={p['sorted_unigram_cosine']:.4f}  "
                f"periodic_corr={p['periodic_corr']:.4f}  diff1_cos={p['diff1_cosine']:.4f}  "
                f"ioc_delta={p['ioc_delta']:.4f}  doublet_delta={p['doublet_delta']:.4f}"
            )
    return '\n'.join(lines) + '\n'
