"""Ciphertext fingerprints for Liber Primus rune streams.

Every statistic is information. Nothing is dropped or hidden. The registry is
extensible: call ``register_statistic`` to add a named measurement.

IoC is the normalised index of coincidence (× alphabet size). 1.0 is random
for a 29-rune alphabet. Doublets are adjacent identical runes; for a random
29-rune stream the expected rate is 1/29.
"""
from __future__ import annotations

import collections
import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple, Union

from .nearmiss import ioc_of

MOD = 29
MAX_PERIOD = 30
KASISKI_LENGTHS = (3, 4, 5)
WORD_LEN_CAP = 24

PageLike = Union[Sequence[int], dict]


# --------------------------------------------------------------------------- registry
STATISTICS: Dict[str, dict] = {}


def register_statistic(name: str, fn: Callable, *, scalars: Sequence[str] = (),
                       key_feature: bool = False, doc: str = ''):
    """Add or replace a named fingerprint statistic.

    ``fn(ctx)`` receives a FingerprintContext and returns a JSON-serialisable
    value (usually a dict). ``scalars`` names numeric fields used by the fit
    (dotted paths into the returned dict, or the value itself if it is a number).
    ``key_feature`` marks statistics whose mismatch can rule a model out.
    """
    STATISTICS[name] = dict(name=name, fn=fn, scalars=tuple(scalars),
                            key_feature=bool(key_feature), doc=doc or (fn.__doc__ or ''))
    return fn


def statistic(name: str, *, scalars: Sequence[str] = (), key_feature: bool = False):
    def deco(fn):
        return register_statistic(name, fn, scalars=scalars, key_feature=key_feature)
    return deco


def list_statistics() -> List[str]:
    return list(STATISTICS)


# --------------------------------------------------------------------------- context
class FingerprintContext:
    """Rune pages plus optional separators. Adjacent stats stay inside a page."""

    def __init__(self, pages: Sequence[dict], mod: int = MOD):
        self.pages = list(pages)
        self.mod = int(mod)
        self.runes = [int(v) % self.mod for p in self.pages for v in p['runes']]
        self.n = len(self.runes)
        self.seps = []
        for p in self.pages:
            seps = p.get('seps')
            if seps is None:
                self.seps.extend([''] * len(p['runes']))
            else:
                self.seps.extend(list(seps) + [''] * max(0, len(p['runes']) - len(seps)))
                self.seps = self.seps[:len(self.runes)]


def _as_pages(data, seps=None, page=None) -> List[dict]:
    if data is None:
        return []
    if isinstance(data, FingerprintContext):
        return data.pages
    if isinstance(data, dict) and 'runes' in data:
        return [data]
    if isinstance(data, (list, tuple)) and data and isinstance(data[0], dict) and 'runes' in data[0]:
        return list(data)
    runes = [int(v) for v in data]
    return [dict(runes=runes, seps=list(seps) if seps is not None else None, page=page)]


def _adjacent_pairs(pages: Sequence[dict]) -> List[Tuple[int, int]]:
    pairs = []
    for p in pages:
        r = [int(v) for v in p['runes']]
        pairs.extend(zip(r, r[1:]))
    return pairs


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def _entropy(counts, n):
    if n <= 0:
        return 0.0
    h = 0.0
    for c in counts:
        if c:
            p = c / n
            h -= p * math.log2(p)
    return h


def _chi2_uniform(counts, n, mod):
    if n <= 0:
        return None
    exp = n / mod
    return sum((c - exp) ** 2 / exp for c in counts)


def _words_from_seps(runes, seps) -> List[int]:
    if not runes:
        return []
    lengths = []
    cur = 0
    for i, _ in enumerate(runes):
        cur += 1
        sep = seps[i] if seps and i < len(seps) else ''
        if sep:
            lengths.append(cur)
            cur = 0
    if cur:
        lengths.append(cur)
    return lengths


# --------------------------------------------------------------------------- built-in statistics
@statistic('ioc', scalars=('value',), key_feature=True)
def stat_ioc(ctx: FingerprintContext):
    """Normalised IoC (×29). 1.0 is random."""
    value = float(ioc_of(ctx.runes, ctx.mod)) if ctx.n > 1 else 0.0
    return dict(value=value, n=ctx.n, alphabet=ctx.mod, random=1.0)


@statistic('doublets', scalars=('rate',), key_feature=True)
def stat_doublets(ctx: FingerprintContext):
    """Adjacent identical runes. Random expectation is 1/29. Pairs do not cross pages."""
    pairs = _adjacent_pairs(ctx.pages)
    n_pairs = len(pairs)
    n_doubles = sum(1 for a, b in pairs if a == b)
    rate = (n_doubles / n_pairs) if n_pairs else 0.0
    expected_rate = 1.0 / ctx.mod
    expected_count = n_pairs * expected_rate
    ratio = (rate / expected_rate) if expected_rate else None
    by_page = []
    for p in ctx.pages:
        r = [int(v) for v in p['runes']]
        pc = max(0, len(r) - 1)
        dc = sum(1 for i in range(len(r) - 1) if r[i] == r[i + 1])
        by_page.append(dict(page=p.get('page'), pairs=pc, doublets=dc,
                            rate=(dc / pc) if pc else 0.0))
    return dict(
        pairs=n_pairs, count=n_doubles, rate=rate,
        expected_rate=expected_rate, expected_count=expected_count,
        deficit_count=expected_count - n_doubles,
        ratio_to_random=ratio,
        by_page=by_page,
    )


@statistic('differences', scalars=('chi2_uniform', 'chi2_nonzero', 'entropy', 'rate_0',
                                  'rate_plus1', 'rate_minus1'), key_feature=True)
def stat_differences(ctx: FingerprintContext):
    """Rate of each c[i+1]-c[i] difference, values 0..28. Pairs stay inside a page.

    ``chi2_nonzero`` is the chi-square of bins 1..28 against a flat distribution
    on those bins (the hole at 0 is ignored). A collision-increment rule that
    turns a doublet into difference +1 inflates this statistic.
    """
    pairs = _adjacent_pairs(ctx.pages)
    counts = [0] * ctx.mod
    for a, b in pairs:
        counts[(b - a) % ctx.mod] += 1
    n = len(pairs)
    rates = [(c / n) if n else 0.0 for c in counts]
    nonzero = counts[1:]
    n_nz = sum(nonzero)
    chi2_nz = _chi2_uniform(nonzero, n_nz, ctx.mod - 1) if n_nz else None
    return dict(
        pairs=n,
        counts=counts,
        rates=rates,
        rate_0=rates[0] if rates else 0.0,
        rate_plus1=rates[1] if len(rates) > 1 else 0.0,
        rate_minus1=rates[-1] if rates else 0.0,
        chi2_uniform=_chi2_uniform(counts, n, ctx.mod),
        chi2_nonzero=chi2_nz,
        entropy=_entropy(counts, n),
        max_rate=max(rates) if rates else 0.0,
        min_rate=min(rates) if rates else 0.0,
    )


@statistic('lag2', scalars=('rate',), key_feature=False)
def stat_lag2(ctx: FingerprintContext):
    """Rate of c[i] == c[i-2]. Pairs stay inside a page. Random expectation 1/29."""
    n_pairs = 0
    n_eq = 0
    by_page = []
    for p in ctx.pages:
        r = [int(v) for v in p['runes']]
        pc = max(0, len(r) - 2)
        eq = sum(1 for i in range(len(r) - 2) if r[i] == r[i + 2])
        n_pairs += pc
        n_eq += eq
        by_page.append(dict(page=p.get('page'), pairs=pc, equal=eq,
                            rate=(eq / pc) if pc else 0.0))
    rate = (n_eq / n_pairs) if n_pairs else 0.0
    expected = 1.0 / ctx.mod
    return dict(
        pairs=n_pairs, count=n_eq, rate=rate,
        expected_rate=expected, expected_count=n_pairs * expected,
        by_page=by_page,
    )


@statistic('periodic_ioc', scalars=('max_ioc', 'mean_ioc'), key_feature=True)
def stat_periodic_ioc(ctx: FingerprintContext):
    """Mean column IoC for periods 1..30. Period 1 is the overall IoC."""
    rows = []
    seq = ctx.runes
    n = len(seq)
    for period in range(1, MAX_PERIOD + 1):
        cols = [seq[i::period] for i in range(period)]
        vals = [float(ioc_of(c, ctx.mod)) for c in cols if len(c) > 1]
        col_lens = [len(c) for c in cols]
        rows.append(dict(
            period=period,
            columns=period,
            col_len_min=min(col_lens) if col_lens else 0,
            col_len_max=max(col_lens) if col_lens else 0,
            ioc=_mean(vals) if vals else None,
            column_iocs=vals,
        ))
    usable = [r for r in rows if r['period'] >= 2 and r['ioc'] is not None]
    best = max(usable, key=lambda r: r['ioc']) if usable else None
    return dict(
        max_period=MAX_PERIOD,
        rows=rows,
        max_ioc=best['ioc'] if best else None,
        max_period_at=best['period'] if best else None,
        mean_ioc=_mean(r['ioc'] for r in usable) if usable else None,
    )


def _kasiski_for(seq: Sequence[int], length: int):
    positions = collections.defaultdict(list)
    n = len(seq)
    if n < length:
        return dict(length=length, repeats=0, spacings=[], spacing_count=0,
                    mean_spacing=None, gcd_counts={}, factor_hits={})
    for i in range(n - length + 1):
        positions[tuple(seq[i:i + length])].append(i)
    spacings = []
    repeats = 0
    for pos in positions.values():
        if len(pos) < 2:
            continue
        repeats += len(pos) - 1
        for a, b in zip(pos, pos[1:]):
            spacings.append(b - a)
    factor_hits = {p: 0 for p in range(2, MAX_PERIOD + 1)}
    for s in spacings:
        for p in range(2, MAX_PERIOD + 1):
            if s % p == 0:
                factor_hits[p] += 1
    gcd_all = 0
    for s in spacings:
        gcd_all = math.gcd(gcd_all, s)
    return dict(
        length=length,
        repeats=repeats,
        distinct_repeated=sum(1 for pos in positions.values() if len(pos) >= 2),
        spacing_count=len(spacings),
        spacings=spacings,
        mean_spacing=_mean(spacings),
        gcd_of_spacings=gcd_all if spacings else None,
        factor_hits=factor_hits,
        factor_rates={p: (factor_hits[p] / len(spacings) if spacings else 0.0)
                      for p in factor_hits},
    )


@statistic('kasiski', scalars=('repeats_3', 'mean_spacing_3', 'factor_rate_3'), key_feature=False)
def stat_kasiski(ctx: FingerprintContext):
    """Kasiski-style repeat spacings for n-grams of length 3, 4 and 5.

    Repeats are searched on the concatenated rune stream. Full spacing lists
    are kept.
    """
    by_len = {L: _kasiski_for(ctx.runes, L) for L in KASISKI_LENGTHS}
    k3 = by_len[3]
    factor_rate_3 = None
    if k3['spacing_count']:
        # share of 3-gram spacings divisible by the strongest period in 2..30
        factor_rate_3 = max(k3['factor_rates'].values()) if k3['factor_rates'] else 0.0
    return dict(
        lengths=list(KASISKI_LENGTHS),
        by_length=by_len,
        repeats_3=k3['repeats'],
        mean_spacing_3=k3['mean_spacing'],
        factor_rate_3=factor_rate_3,
        gcd_of_spacings_3=k3['gcd_of_spacings'],
    )


@statistic('unigram', scalars=('chi2_uniform', 'entropy', 'flatness'), key_feature=True)
def stat_unigram(ctx: FingerprintContext):
    """Unigram counts, chi-square vs uniform, entropy, and flatness (entropy / log2 29)."""
    counts = [0] * ctx.mod
    for v in ctx.runes:
        counts[int(v) % ctx.mod] += 1
    n = ctx.n
    rates = [(c / n) if n else 0.0 for c in counts]
    ent = _entropy(counts, n)
    max_ent = math.log2(ctx.mod) if ctx.mod > 1 else 1.0
    return dict(
        n=n,
        counts=counts,
        rates=rates,
        chi2_uniform=_chi2_uniform(counts, n, ctx.mod),
        entropy=ent,
        max_entropy=max_ent,
        flatness=(ent / max_ent) if max_ent else None,
        max_rate=max(rates) if rates else 0.0,
        min_rate=min(rates) if rates else 0.0,
        distinct=sum(1 for c in counts if c),
    )


@statistic('word_lengths', scalars=('mean', 'entropy'), key_feature=False)
def stat_word_lengths(ctx: FingerprintContext):
    """Word-length distribution from page separators. Full histogram is kept."""
    lengths = []
    by_page = []
    for p in ctx.pages:
        runes = p['runes']
        seps = p.get('seps') or [''] * len(runes)
        wl = _words_from_seps(runes, seps)
        lengths.extend(wl)
        by_page.append(dict(page=p.get('page'), n_words=len(wl),
                            mean=_mean(wl), lengths=wl))
    hist = collections.Counter(lengths)
    cap_hist = {str(k): hist[k] for k in range(1, WORD_LEN_CAP + 1)}
    cap_hist[f'{WORD_LEN_CAP + 1}+'] = sum(v for k, v in hist.items() if k > WORD_LEN_CAP)
    n = len(lengths)
    ent = _entropy(list(hist.values()), n) if n else 0.0
    return dict(
        n_words=n,
        lengths=lengths,
        histogram=dict(sorted(hist.items())),
        histogram_capped=cap_hist,
        mean=_mean(lengths),
        median=(sorted(lengths)[n // 2] if n else None),
        min=min(lengths) if lengths else None,
        max=max(lengths) if lengths else None,
        entropy=ent,
        by_page=by_page,
    )


# --------------------------------------------------------------------------- public API
def fingerprint(data, seps=None, page=None, mod: int = MOD) -> dict:
    """Compute every registered statistic.

    ``data`` may be a rune sequence, one page dict ``{runes, seps, page}``,
    or a list of page dicts. Adjacent-rune statistics never cross a page
    boundary. The concatenated rune stream is used for IoC, periodic IoC,
    Kasiski and unigrams.
    """
    pages = _as_pages(data, seps=seps, page=page)
    ctx = FingerprintContext(pages, mod=mod)
    stats = {}
    for name, spec in STATISTICS.items():
        stats[name] = spec['fn'](ctx)
    scalars = extract_scalars(stats)
    return dict(
        n=ctx.n,
        n_pages=len(pages),
        pages=[p.get('page') for p in pages],
        mod=ctx.mod,
        statistics=stats,
        scalars=scalars,
    )


def extract_scalars(stats: dict) -> Dict[str, Optional[float]]:
    """Flatten registered scalar fields to name.field -> float."""
    out = {}
    for name, spec in STATISTICS.items():
        value = stats.get(name)
        fields = spec['scalars']
        if not fields:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[name] = float(value)
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool) and fields == ('value',):
            out[f'{name}.value'] = float(value)
            continue
        if not isinstance(value, dict):
            continue
        for field in fields:
            cur = value
            ok = True
            for part in field.split('.'):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            key = f'{name}.{field}' if field != 'value' or name != 'ioc' else 'ioc.value'
            if name == 'ioc' and field == 'value':
                key = 'ioc'
            if ok and isinstance(cur, (int, float)) and not isinstance(cur, bool) and cur is not None:
                out[key] = float(cur)
            elif ok and cur is None:
                out[key] = None
    return out


def key_feature_scalars() -> List[str]:
    names = []
    for name, spec in STATISTICS.items():
        if not spec['key_feature']:
            continue
        for field in spec['scalars']:
            if name == 'ioc' and field == 'value':
                names.append('ioc')
            else:
                names.append(f'{name}.{field}')
    return names


def format_fingerprint(fp: dict, title: str = '') -> str:
    """Human-readable fingerprint. Full histograms and spacing lists included."""
    lines = []
    if title:
        lines.append(title)
    lines.append(f"n={fp['n']}  pages={fp.get('pages')}  mod={fp.get('mod')}")
    st = fp['statistics']

    ioc = st.get('ioc') or {}
    lines.append(f"IoC (×{fp.get('mod', MOD)}): {ioc.get('value')}")

    d = st.get('doublets') or {}
    lines.append(
        f"Doublets: count={d.get('count')}  pairs={d.get('pairs')}  rate={d.get('rate')}  "
        f"expected_rate={d.get('expected_rate')}  expected_count={d.get('expected_count')}  "
        f"deficit_count={d.get('deficit_count')}  ratio_to_random={d.get('ratio_to_random')}"
    )
    if d.get('by_page'):
        lines.append('Doublets by page:')
        for row in d['by_page']:
            lines.append(
                f"  page {row.get('page')}: doublets={row['doublets']}  pairs={row['pairs']}  rate={row['rate']}"
            )

    diff = st.get('differences') or {}
    lines.append(
        f"Differences: pairs={diff.get('pairs')}  chi2_uniform={diff.get('chi2_uniform')}  "
        f"chi2_nonzero={diff.get('chi2_nonzero')}  entropy={diff.get('entropy')}  "
        f"rate_0={diff.get('rate_0')}  rate_plus1={diff.get('rate_plus1')}  "
        f"rate_minus1={diff.get('rate_minus1')}"
    )
    lag = st.get('lag2') or {}
    if lag:
        lines.append(
            f"Lag-2 equality: count={lag.get('count')}  pairs={lag.get('pairs')}  "
            f"rate={lag.get('rate')}  expected_rate={lag.get('expected_rate')}  "
            f"expected_count={lag.get('expected_count')}"
        )
    if diff.get('counts') is not None:
        lines.append('  difference counts: ' + ' '.join(f'{i}:{c}' for i, c in enumerate(diff['counts'])))
        lines.append('  difference rates:  ' + ' '.join(f'{i}:{r:.6f}' for i, r in enumerate(diff.get('rates') or [])))

    peri = st.get('periodic_ioc') or {}
    lines.append(
        f"Periodic IoC: max={peri.get('max_ioc')} at period {peri.get('max_period_at')}  "
        f"mean(periods 2..{peri.get('max_period')})={peri.get('mean_ioc')}"
    )
    for row in peri.get('rows') or []:
        lines.append(
            f"  period {row['period']:2d}: ioc={row['ioc']}  col_len={row['col_len_min']}-{row['col_len_max']}  "
            f"column_iocs={row['column_iocs']}"
        )

    kas = st.get('kasiski') or {}
    lines.append(
        f"Kasiski: repeats_3={kas.get('repeats_3')}  mean_spacing_3={kas.get('mean_spacing_3')}  "
        f"factor_rate_3={kas.get('factor_rate_3')}  gcd_3={kas.get('gcd_of_spacings_3')}"
    )
    for L, block in (kas.get('by_length') or {}).items():
        lines.append(
            f"  length {L}: repeats={block['repeats']}  distinct_repeated={block['distinct_repeated']}  "
            f"spacing_count={block['spacing_count']}  mean_spacing={block['mean_spacing']}  "
            f"gcd={block['gcd_of_spacings']}"
        )
        lines.append(f"    spacings: {block['spacings']}")
        lines.append(f"    factor_hits: {block['factor_hits']}")

    uni = st.get('unigram') or {}
    lines.append(
        f"Unigram: chi2_uniform={uni.get('chi2_uniform')}  entropy={uni.get('entropy')}  "
        f"flatness={uni.get('flatness')}  distinct={uni.get('distinct')}  "
        f"max_rate={uni.get('max_rate')}  min_rate={uni.get('min_rate')}"
    )
    if uni.get('counts') is not None:
        lines.append('  unigram counts: ' + ' '.join(f'{i}:{c}' for i, c in enumerate(uni['counts'])))
        lines.append('  unigram rates:  ' + ' '.join(f'{i}:{r:.6f}' for i, r in enumerate(uni.get('rates') or [])))

    wl = st.get('word_lengths') or {}
    lines.append(
        f"Word lengths: n_words={wl.get('n_words')}  mean={wl.get('mean')}  median={wl.get('median')}  "
        f"min={wl.get('min')}  max={wl.get('max')}  entropy={wl.get('entropy')}"
    )
    lines.append(f"  histogram: {wl.get('histogram')}")
    lines.append(f"  lengths: {wl.get('lengths')}")

    extra = [k for k in st if k not in (
        'ioc', 'doublets', 'differences', 'lag2', 'periodic_ioc', 'kasiski', 'unigram', 'word_lengths')]
    for name in extra:
        lines.append(f"{name}: {st[name]}")
    return '\n'.join(lines)
