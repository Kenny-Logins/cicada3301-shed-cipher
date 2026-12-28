"""Plugin: Comprehensive Analysis document, sections 3.2-3.4 (musical scale & prime mapping).

Source: Cicada_3301_Comprehensive_Analysis.md (private research repo, commit 77a42f0).
Section 3.2 says dyads (two-note intervals) are mapped to rune pairs, frequencies correspond to prime
numbers, and musical intervals encode cipher keys. It gives one dyad example:
    rune pair ᚠᚢ (F-U), decimals 0,1 -> interval 1 semitone (minor second); primes 2,3 -> product 6.
Section 3.4 adds four theories: prime-to-interval, MIDI note mapping, harmonic ratios in rune pairs,
and bitmask-scale integration (scale bits as key positions, rising/falling = bits, circle of fifths
f = 7*interval mod 12, which the existing shed_bits / fifths steps already do).

Steps added here (all fully parameterized; ambiguities in the document are exposed as parameters):
  dyad             3.2 dyad mapping on rune pairs: decimal interval, prime interval, prime product/sum/ratio.
  prime_interval   3.4 Theory 1: rune -> its GP prime -> interval in semitones.
  midi_map         3.4 Theory 2: MIDI_Note = base + (prime - 2) mod 12  (formula), or the doc's worked
                   example (prime 5 -> 2, prime 7 -> 3), which is the rune index, not (prime-2).
  harmonic_pair    3.2 harmonic ratios / 3.4 Theory 3: rune pair -> prime ratio -> nearest harmonic interval.
  scale_key        3.3 / 3.4 Theory 4: Ian Ring scale bits (or its pitch classes / steps) as a repeating key.
  rune_scale       rune -> pitch class -> degree inside an Ian Ring scale (e.g. 757 Lipsean Mode 2).

Existing steps that already cover parts of the document: notes (rune -> pitch class), intervals,
scale_degrees / scale_fit / radix_pack (plugins/scale_degrees.py), scale_mask (plugins/music_analysis.py),
mask (scale bitmask as a keep/drop filter), shed_bits and fifths (circle of fifths), stream
(totient / prime keystreams), lookup (prime_mod, totient).
"""
import math
from fractions import Fraction
from lpk.core import step, Stream
from lpk.data import PRIME_VALUES

try:
    from scale_degrees import parse_scale          # when loaded as a plugin file
except ImportError:                                 # pragma: no cover
    parse_scale = None
if parse_scale is None:
    import importlib.util, os
    _p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scale_degrees.py')
    _spec = importlib.util.spec_from_file_location('lpk_scale_degrees_helper', _p)
    _m = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_m)
    parse_scale = _m.parse_scale


def _runes(s):
    if s.kind != 'num' or any(not 0 <= v < 29 for v in s.data):
        raise ValueError('needs rune indices 0..28 as input')
    return list(s.data)


def _is_break(x, within):
    if within == 'word':
        return x != ''
    if within == 'line':
        return '/' in x or '\n' in x
    return False


def _pairs(s, pair, within, lag):
    """-> list of (i, j) index pairs and the seps carried from j."""
    d = s.data
    n = len(d)
    lag = int(lag)
    if lag < 1:
        raise ValueError('lag must be >= 1')
    if within not in ('all', 'word', 'line'):
        raise ValueError('within must be all | word | line')
    seps = s.seps if s.seps and len(s.seps) == n else None
    if within != 'all' and seps is None:
        raise ValueError(f'within={within} needs the page delimiters')
    if pair == 'slide':
        cand = [(i, i + lag) for i in range(n - lag)]
    elif pair == 'block':
        cand = [(i, i + lag) for i in range(0, n - lag, lag + 1)]
    else:
        raise ValueError('pair must be slide | block')
    out = []
    for i, j in cand:
        if within != 'all' and any(_is_break(seps[k], within) for k in range(i, j)):
            continue
        out.append((i, j))
    carried = [seps[j] for _, j in out] if seps else None
    return out, carried


def _finish(s, vals, seps, out_mod, tag):
    out_mod = int(out_mod)
    if out_mod > 0:
        vals = [v % out_mod for v in vals]
        return s.but(kind='num', data=vals, mod=out_mod, seps=seps, tag=tag)
    return s.but(kind='num', data=vals, mod=None, seps=seps, tag=tag)


# ------------------------------------------------------------------ 3.2 dyads
@step('dyad', 'music', params={
        'pair': ('slide', 'slide = every rune with the rune lag later (overlapping) | block = disjoint pairs'),
        'within': ('all', 'all | word | line: skip pairs that cross a word / line break'),
        'lag': (1, 'distance between the two runes of the dyad'),
        'measure': ('index_diff', 'index_diff (3.2 example: 1-0 = 1 semitone) | index_sum | prime_diff | prime_sum | '
                    'prime_product (3.2 example: 2*3 = 6) | prime_ratio_cents | prime_ratio_semitones | index_circle12'),
        'direction': ('fwd', 'fwd = second - first | back = first - second'),
        'abs': (False, 'use the absolute value of a difference'),
        'out_mod': (29, 'reduce the result mod this (29 = runes); 0 = leave raw numbers')})
def dyad(s, pair, within, lag, measure, direction, abs, out_mod):
    """3.2 dyad mapping: each rune pair -> decimal interval (e.g. 0,1 -> 1), prime interval, prime product (2*3 = 6), sum or ratio."""
    d = _runes(s)
    pr, seps = _pairs(s, pair, within, lag)
    vals = []
    for i, j in pr:
        a, b = (d[i], d[j]) if direction == 'fwd' else (d[j], d[i])
        pa, pb = PRIME_VALUES[a], PRIME_VALUES[b]
        if measure == 'index_diff':
            v = b - a
        elif measure == 'index_circle12':
            v = (b - a) % 12
        elif measure == 'index_sum':
            v = a + b
        elif measure == 'prime_diff':
            v = pb - pa
        elif measure == 'prime_sum':
            v = pa + pb
        elif measure == 'prime_product':
            v = pa * pb
        elif measure in ('prime_ratio_cents', 'prime_ratio_semitones'):
            c = 1200 * math.log2(pb / pa)
            v = int(round(c)) if measure == 'prime_ratio_cents' else int(round(c / 100))
        else:
            raise ValueError('unknown measure')
        if abs and measure not in ('index_circle12',):
            v = builtins_abs(v)
        vals.append(v)
    return _finish(s, vals, seps, out_mod, 'dyad:' + measure)


def builtins_abs(v):
    return v if v >= 0 else -v


# ------------------------------------------------------------------ 3.4 Theory 1
@step('prime_interval', 'music', params={
        'mode': ('ordinal', 'ordinal = position of the GP prime in 2,3,5,.. (doc table: prime 2->0, 3->1, 5->2 ...; equals the rune index) | '
                 'prime_index = which prime the GP prime is (2->1, 3->2, 5->3) | prime_value = the prime itself | '
                 'prime_minus_2 = prime - 2 | totient = prime - 1'),
        'mod': (12, 'reduce mod this (12 = semitones in an octave); 0 = no reduction'),
        'base': (0, 'added before the mod'),
        'out_mod': (29, 'final modulus (29 = runes); 0 = leave as is')})
def prime_interval(s, mode, mod, base, out_mod):
    """3.4 Theory 1, prime-to-interval mapping: each rune's GP prime -> a musical interval in semitones."""
    d = _runes(s)
    primes = PRIME_VALUES
    vals = []
    for v in d:
        p = primes[v]
        if mode == 'ordinal':
            x = v
        elif mode == 'prime_index':
            x = v + 1
        elif mode == 'prime_value':
            x = p
        elif mode == 'prime_minus_2':
            x = p - 2
        elif mode == 'totient':
            x = p - 1
        else:
            raise ValueError('unknown mode')
        x += int(base)
        if int(mod) > 0:
            x %= int(mod)
        vals.append(x)
    return _finish(s, vals, s.seps, out_mod, 'prime_interval:' + mode)


# ------------------------------------------------------------------ 3.4 Theory 2
@step('midi_map', 'music', params={
        'mode': ('formula', 'formula = (prime - 2) mod 12 as written | example = the worked example (prime 5 -> 2, 7 -> 3), i.e. rune index mod 12 | '
                 'prime_mod12 = prime mod 12'),
        'base': (0, 'Base_Note added'),
        'out': ('pc', 'pc = pitch class 0..11 | midi = base + value, not reduced (MIDI 0..127)')})
def midi_map(s, mode, base, out):
    """3.4 Theory 2, MIDI note mapping: MIDI_Note = Base_Note + (Prime_Value - 2) mod 12 (the doc's example instead follows the rune index)."""
    d = _runes(s)
    vals = []
    for v in d:
        p = PRIME_VALUES[v]
        if mode == 'formula':
            x = (p - 2) % 12
        elif mode == 'example':
            x = v % 12
        elif mode == 'prime_mod12':
            x = p % 12
        else:
            raise ValueError('mode must be formula | example | prime_mod12')
        x += int(base)
        if out == 'pc':
            x %= 12
        elif out != 'midi':
            raise ValueError('out must be pc | midi')
        vals.append(x)
    return s.but(data=vals, mod=(12 if out == 'pc' else None), tag='midi:' + mode)


# ------------------------------------------------------------------ 3.2 / 3.4 Theory 3
JUST = [  # (ratio, semitones) just-intonation intervals within one octave
    (Fraction(1, 1), 0), (Fraction(16, 15), 1), (Fraction(9, 8), 2), (Fraction(6, 5), 3), (Fraction(5, 4), 4),
    (Fraction(4, 3), 5), (Fraction(45, 32), 6), (Fraction(3, 2), 7), (Fraction(8, 5), 8), (Fraction(5, 3), 9),
    (Fraction(9, 5), 10), (Fraction(15, 8), 11), (Fraction(2, 1), 12)]


def _ratio_semitones(pa, pb, octave):
    r = Fraction(max(pa, pb), min(pa, pb))
    octs = 0
    if octave:
        while r >= 2:
            r /= 2; octs += 1
    best = min(JUST, key=lambda t: abs(math.log(float(r / t[0]))))
    st = best[1] + (12 * octs if not octave else 0) if octave else int(round(12 * math.log2(float(r))))
    if pb < pa:
        st = -st
    return st, best[0], octs


@step('harmonic_pair', 'music', params={
        'pair': ('slide', 'slide = overlapping pairs | block = disjoint pairs'),
        'within': ('all', 'all | word | line'),
        'lag': (1, 'distance between the two runes'),
        'octave': ('reduce', 'reduce = fold the prime ratio into one octave before matching | keep = count octaves'),
        'out': ('semitones', 'semitones = nearest just interval in semitones (signed: second<first -> negative) | '
                'ratio_num | ratio_den = numerator / denominator of the nearest just ratio | octaves = octave folds'),
        'out_mod': (29, 'reduce mod this (29 = runes); 0 = raw')})
def harmonic_pair(s, pair, within, lag, octave, out, out_mod):
    """3.2 harmonic ratios / 3.4 Theory 3: rune pair -> ratio of GP primes -> nearest just-intonation interval (1:1, 2:1, 3:2, 4:3, 5:4, 6:5 ...)."""
    d = _runes(s)
    pr, seps = _pairs(s, pair, within, lag)
    vals = []
    for i, j in pr:
        pa, pb = PRIME_VALUES[d[i]], PRIME_VALUES[d[j]]
        st, r, oc = _ratio_semitones(pa, pb, octave == 'reduce')
        if out == 'semitones':
            v = st
        elif out == 'ratio_num':
            v = r.numerator
        elif out == 'ratio_den':
            v = r.denominator
        elif out == 'octaves':
            v = oc
        else:
            raise ValueError('unknown out')
        vals.append(v)
    return _finish(s, vals, seps, out_mod, 'harmonic:' + out)


# ------------------------------------------------------------------ 3.3 / 3.4 Theory 4
def _scale_key_values(scale, root, source, bit_order):
    pcs = parse_scale(scale)
    root = int(root) % 12
    inset = sorted((p + root) % 12 for p in pcs)
    if source == 'bits':
        n = int(scale) if str(scale).strip().isdigit() else sum(1 << p for p in pcs)
        bits = [(n >> k) & 1 for k in range(12)]          # LSB first: bit k = pitch class k
        if bit_order == 'msb':
            bits = bits[::-1]
        elif bit_order != 'lsb':
            raise ValueError('bit_order must be lsb | msb')
        return bits
    if source == 'bits_rooted':
        bits = [1 if (k + root) % 12 in pcs else 0 for k in range(12)]   # absolute scale bits, read starting at the root
        return bits[::-1] if bit_order == 'msb' else bits
    if source == 'pcs':
        return inset
    if source == 'degrees':
        return list(range(len(pcs)))
    if source == 'steps':
        q = sorted(pcs)
        return [(q[(i + 1) % len(q)] - q[i]) % 12 for i in range(len(q))]
    raise ValueError('source must be bits | bits_rooted | pcs | degrees | steps')


@step('scale_key', 'music', params={
        'scale': (757, 'Ian Ring number | preset (lipsean2, major, ...) | pcs 0+2+4+5+6+7+9'),
        'root': (0, 'root 0..11 (used by bits_rooted, pcs)'),
        'source': ('bits', 'bits = the 12 scale bits (bit k = pitch class k) | bits_rooted = bits rotated to the root | '
                   'pcs = pitch classes present | degrees = 0..n-1 | steps = semitone gaps between scale notes'),
        'bit_order': ('lsb', 'lsb = bit 0 (C) first | msb = bit 11 first'),
        'phase': (0, 'rotate the key start'),
        'op': ('sub', 'sub | add | beaufort | xor | key = output the key itself'),
        'advance': ('rune', 'rune = key advances every rune | word = every word'),
        'm': (29, 'modulus')})
def scale_key(s, scale, root, source, bit_order, phase, op, advance, m):
    """3.4 Theory 4, bitmask-scale integration: the binary form of an Ian Ring scale (e.g. 757) used as a repeating cipher key."""
    d = _runes(s)
    k = _scale_key_values(scale, root, source, bit_order)
    L = len(k)
    ph = int(phase)
    m = int(m)
    if advance == 'word':
        from lpk.steps_transform import _unit_ids
        ids = _unit_ids(s, 'word')
    elif advance == 'rune':
        ids = list(range(len(d)))
    else:
        raise ValueError('advance must be rune | word')
    key = [k[(i + ph) % L] for i in ids]
    if op == 'key':
        out = key
    elif op == 'sub':
        out = [(c - kk) % m for c, kk in zip(d, key)]
    elif op == 'add':
        out = [(c + kk) % m for c, kk in zip(d, key)]
    elif op == 'beaufort':
        out = [(kk - c) % m for c, kk in zip(d, key)]
    elif op == 'xor':
        out = [(c ^ kk) % m for c, kk in zip(d, key)]
    else:
        raise ValueError('op must be sub | add | beaufort | xor | key')
    return s.but(data=out, mod=m, tag='scale_key')


# ------------------------------------------------------------------ rune -> scale degree
@step('rune_scale', 'music', params={
        'pitch': ('index_mod12', 'index_mod12 = rune index mod 12 | prime_formula = (prime-2) mod 12 | prime_mod12 | midi_example = index mod 12'),
        'scale': (757, 'Ian Ring number | preset | pcs'),
        'root': (0, 'root 0..11'),
        'oos': ('nearest', 'out-of-scale pitch classes: nearest (tie -> lower) | keep (leave the pitch class) | mark (value = scale size)'),
        'out': ('degree', 'degree 0..n-1 | pc = pitch class after snapping | shift = degree - pitch class'),
        'out_mod': (29, 'reduce mod this; 0 = raw')})
def rune_scale(s, pitch, scale, root, oos, out, out_mod):
    """Map each rune to a pitch class, snap it into an Ian Ring scale, and output its scale degree (3.3 scale classification applied to runes)."""
    d = _runes(s)
    pcs = parse_scale(scale)
    n = len(pcs)
    root = int(root) % 12
    vals = []
    for v in d:
        if pitch in ('index_mod12', 'midi_example'):
            pc = v % 12
        elif pitch == 'prime_formula':
            pc = (PRIME_VALUES[v] - 2) % 12
        elif pitch == 'prime_mod12':
            pc = PRIME_VALUES[v] % 12
        else:
            raise ValueError('unknown pitch')
        rel = (pc - root) % 12
        if rel in pcs:
            snapped = rel
        elif oos == 'nearest':
            snapped = None
            for dist in range(1, 12):
                if (rel - dist) % 12 in pcs:
                    snapped = (rel - dist) % 12; break
                if (rel + dist) % 12 in pcs:
                    snapped = (rel + dist) % 12; break
        elif oos == 'keep':
            snapped = rel
        elif oos == 'mark':
            snapped = None
        else:
            raise ValueError('oos must be nearest | keep | mark')
        if snapped is None and oos == 'mark':
            deg = n; spc = pc
        elif snapped in pcs:
            deg = pcs.index(snapped); spc = (snapped + root) % 12
        else:
            deg = snapped; spc = (snapped + root) % 12
        if out == 'degree':
            vals.append(deg)
        elif out == 'pc':
            vals.append(spc)
        elif out == 'shift':
            vals.append((deg - rel) % 29)
        else:
            raise ValueError('out must be degree | pc | shift')
    return _finish(s, vals, s.seps, out_mod, 'rune_scale')
