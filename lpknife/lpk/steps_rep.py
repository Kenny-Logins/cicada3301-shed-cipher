"""Representations: turn a rune stream into values, notes, intervals, bytes or bits."""
from .core import step, Stream
from .data import LAT, RUNES, PRIME_VALUES


def _runes(s):
    if any(not 0 <= v < 29 for v in s.data):
        raise ValueError('needs rune indices 0..28 as input')
    return s.data


@step('index', 'representation', params={})
def index(s):
    """Rune index 0..28 (identity; this is also the starting stream)."""
    return s


@step('prime', 'representation', params={})
def prime(s):
    """Gematria Primus prime value of each rune (2..109)."""
    return s.but(data=[PRIME_VALUES[v] for v in _runes(s)], mod=None, tag='value')


@step('translit', 'representation', accepts=('num',), params={})
def translit(s):
    """Latin transliteration as ASCII bytes (letters only, no separators)."""
    return Stream('bytes', ''.join(LAT[v % 29] for v in s.data).encode(), tag='translit', page=s.page)


@step('notes', 'representation', params={'of': ('index', 'index | prime'),
      'mod': (12, 'pitch classes'), 'transpose': (0, 'added before mod'),
      'table': (None, 'optional custom map, e.g. 0-2-4-5-7-9-11: note = table[value % len]')})
def notes(s, of, mod, transpose, table):
    """Runes -> note numbers: value mod 12 (index or prime value), optional custom pitch table."""
    src = s.data if of == 'index' else [PRIME_VALUES[v] for v in _runes(s)]
    if table is not None:
        t = [int(x) for x in str(table).split('-')]
        src = [t[v % len(t)] for v in src]
    return s.but(data=[(v + transpose) % mod for v in src], mod=mod, tag='note')


@step('intervals', 'representation', params={'style': ('raw', 'raw (signed difference) | near (nearest, -m/2..m/2-1) | mod (0..m-1)'),
      'lag': (1, 'compare note n+lag with note n'), 'm': (None, 'modulus for near/mod; default stream mod')})
def intervals(s, style, lag, m):
    """Differences between consecutive values (melodic intervals)."""
    m = m or s.mod or 12
    d = [b - a for a, b in zip(s.data, s.data[lag:])]
    if style == 'near':
        d = [((x + m // 2) % m) - m // 2 for x in d]
    elif style == 'mod':
        d = [x % m for x in d]
    elif style != 'raw':
        raise ValueError('style must be raw, near or mod')
    return s.but(data=d, mod=(m if style == 'mod' else None), tag='interval', seps=(s.seps[lag:] if s.seps else None))


def _pack(bits):
    bits = list(bits) + [0] * (-len(bits) % 8)
    return bytes(int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))


def _bignum(vals, order):
    x = 0
    for v in (vals if order == 'msd' else reversed(vals)):
        x = x * 29 + v
    return x.to_bytes(max(1, (x.bit_length() + 7) // 8), 'big')


ENCODINGS = {
    'index_byte': lambda v: bytes(v),
    'prime_byte': lambda v: bytes(PRIME_VALUES[x] for x in v),
    'index_5bit': lambda v: _pack((x >> b) & 1 for x in v for b in range(4, -1, -1)),
    'translit_ascii': lambda v: ''.join(LAT[x] for x in v).encode(),
    'utf8_runes': lambda v: ''.join(RUNES[x] for x in v).encode('utf-8'),
    'codepoint_low': lambda v: bytes(ord(RUNES[x]) & 0xFF for x in v),
    'index_hex_text': lambda v: ''.join('%02X' % x for x in v).encode(),
    'prime_hex_text': lambda v: ''.join('%02X' % PRIME_VALUES[x] for x in v).encode(),
    'prime_dec_text': lambda v: ''.join(str(PRIME_VALUES[x]) for x in v).encode(),
    'index_binary_text': lambda v: ''.join(format(x, '05b') for x in v).encode(),
    'translit_hex_text': lambda v: ''.join(LAT[x] for x in v).encode().hex().upper().encode(),
    'base29_msd': lambda v: _bignum(v, 'msd'),
    'base29_lsd': lambda v: _bignum(v, 'lsd'),
}


@step('bytes', 'representation', params={'enc': ('index_byte', ' | '.join(ENCODINGS))})
def to_bytes(s, enc):
    """Byte encodings of the rune values (the 13 distinct encodings of XOR test B)."""
    return Stream('bytes', ENCODINGS[enc](_runes(s)), tag=enc, page=s.page)


@step('bits', 'representation', params={'width': (5, 'bits per value'), 'msb': (True, 'most significant bit first')})
def bits(s, width, msb):
    """Fixed-width binary of each value."""
    order = range(width - 1, -1, -1) if msb else range(width)
    return Stream('bits', [(v >> b) & 1 for v in s.data for b in order], tag='bits')


@step('shed_bits', 'representation', params={'k': (7, 'circle multiplier'), 'n': (12, 'circle size'),
      'split': (None, 'f < split -> 1; default n/2'), 'invert': (False, 'flip all bits')})
def shed_bits(s, k, n, split, invert):
    """Shed rule on signed intervals: f = k*x mod n; f in {0, n/2} -> bit = rising; else bit = f < split."""
    split = split if split is not None else n // 2
    out = []
    for x in s.data:
        f = k * x % n
        b = int(x > 0) if f == 0 or 2 * f == n else int(f < split)
        out.append(b ^ int(bool(invert)))
    return Stream('bits', out, tag='shed')


@step('parity', 'representation', params={'bit': (0, 'which bit of each value')})
def parity(s, bit):
    """One bit per value (bit 0 = odd/even)."""
    return Stream('bits', [(v >> bit) & 1 for v in s.data], tag='bits')


@step('threshold', 'representation', params={'t': (0, 'bit = value > t')})
def threshold(s, t):
    """One bit per value: greater than t (t=0 on intervals = rising/falling)."""
    return Stream('bits', [int(v > t) for v in s.data], tag='bits')
