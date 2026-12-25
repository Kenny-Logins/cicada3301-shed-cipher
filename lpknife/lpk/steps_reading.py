"""Readings / decoders: bits and text back into bytes, Base32 and runes."""
import base64, binascii
from .core import step, Stream

B32 = 'abcdefghijklmnopqrstuvwxyz234567'          # onion alphabet, a=0 ... 7=31
ALPHABETS = {'onion': B32, 'rfc': B32.upper(), 'crockford': '0123456789ABCDEFGHJKMNPQRSTVWXYZ'}


def _bytes(bits, width=8, msb=True):
    out = []
    for i in range(0, len(bits) - width + 1, width):
        g = bits[i:i + width]
        if not msb:
            g = g[::-1]
        out.append(int(''.join(map(str, g)), 2) & 0xFF)
    return bytes(out)


@step('pack', 'reading', accepts=('bits',), params={'offset': (0, 'bit offset 0..7'), 'width': (8, 'bits per output byte, 7 = 7-bit ASCII (values over 255 keep the low 8 bits; use regroup)'),
      'msb': (True, 'most significant bit first'), 'invert': (False, 'flip bits')})
def pack(s, offset, width, msb, invert):
    """Bits -> bytes (ASCII view) from a chosen bit offset."""
    bits = s.data[offset:]
    if invert:
        bits = [b ^ 1 for b in bits]
    return Stream('bytes', _bytes(bits, width, msb), tag='pack')


@step('base32', 'reading', accepts=('bits',), params={'offset': (0, 'bit offset 0..4'), 'alphabet': ('onion', 'onion | rfc | crockford')})
def base32_enc(s, offset, alphabet):
    """Bits -> Base32 characters."""
    a = ALPHABETS[alphabet]
    b = s.data[offset:]
    return Stream('text', ''.join(a[int(''.join(map(str, b[i:i + 5])), 2)] for i in range(0, len(b) - 4, 5)), tag='base32')


@step('base64', 'reading', accepts=('bits',), params={'offset': (0, 'bit offset 0..5')})
def base64_enc(s, offset):
    """Bits -> Base64 characters."""
    a = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
    b = s.data[offset:]
    return Stream('text', ''.join(a[int(''.join(map(str, b[i:i + 6])), 2)] for i in range(0, len(b) - 5, 6)), tag='base64')


@step('b32decode', 'reading', accepts=('text',), params={})
def b32decode(s):
    """Layered: decode Base32 text into bytes."""
    t = s.data.upper()
    bits = ''.join(format('ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.index(c), '05b') for c in t)
    return Stream('bytes', bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits) - 7, 8)), tag='b32decode')


@step('b64decode', 'reading', accepts=('text', 'bytes'), params={})
def b64decode(s):
    """Decode Base64 text."""
    t = s.data.encode() if s.kind == 'text' else bytes(s.data)
    t = t.strip()
    try:
        return Stream('bytes', base64.b64decode(t + b'=' * (-len(t) % 4), validate=True), tag='b64decode')
    except binascii.Error as e:
        raise ValueError(str(e))


@step('hexdecode', 'reading', accepts=('text', 'bytes'), params={})
def hexdecode(s):
    """Decode hex text."""
    t = s.data if s.kind == 'text' else bytes(s.data).decode('ascii', 'replace')
    t = t[:len(t) // 2 * 2]
    return Stream('bytes', bytes.fromhex(t), tag='hexdecode')


@step('runes', 'reading', accepts=('num', 'bytes'), params={'m': (29, 'modulus'), 'b': (0, 'added first')})
def runes(s, m, b):
    """Read any numbers or bytes back as runes (value + b) mod 29 and transliterate."""
    return Stream('num', [(v + b) % m for v in s.data], mod=m, tag='rune', seps=s.seps)


def _anchors(anchor, lo, n):
    if anchor == 'all':
        return range(lo, n)
    a = n - 1 if anchor == 'last' else int(anchor)
    if not lo <= a < n:
        raise ValueError(f'anchor {a} out of range {lo}..{n - 1}')
    return [a]


@step('shed_layers', 'reading', accepts=('bits',), fan=True, params={'layers': (5, 'number of layers'),
      'size': (128, 'bits per layer'), 'direction': ('back', 'back | forward'), 'group': (8, 'XOR group size'),
      'order': ('column', 'column | row'), 'anchor': ('last', 'interval index, last, or all'),
      'spacing': (None, 'distance between layer anchors; default = size'), 'alphabet': ('onion', 'onion | rfc | crockford'),
      'width': (5, 'base32 only: other widths give numbers instead of text'),
      'encoding': ('base32', 'base32 | base64 | ascii85 | b85 | hex | raw: how the final bits are written')})
def shed_layers(s, layers, size, direction, group, order, anchor, spacing, alphabet, width, encoding):
    from .steps_text import encode_bits
    """Shed Cipher layered reading: each group of bits XORs to one bit; columns across layers -> Base32."""
    bits, n = s.data, len(s.data)
    spacing = spacing or size
    step_ = -1 if direction == 'back' else 1
    if layers < 1 or group < 1 or not 1 <= width <= 32:
        raise ValueError('layers and group must be >= 1, width 1..32')
    if size % group:
        raise ValueError('size must be a multiple of group')
    lo = (layers - 1) * spacing + (size - 1 if step_ < 0 else 0)
    hi = n if step_ < 0 else n - size + 1
    if hi <= lo:
        raise ValueError(f'needs {lo + 1 + (size - 1 if step_ > 0 else 0)} bits, got {n} (use --concat, or smaller layers/size)')
    a_ = ALPHABETS[alphabet]
    out = []
    for a in _anchors(anchor, lo, hi):
        rows = []
        for k in range(layers):
            raw = [bits[a - spacing * k + step_ * j] for j in range(size)]
            rows.append([sum(raw[j:j + group]) & 1 for j in range(0, size, group)])
        flat = ([r[j] for j in range(size // group) for r in rows] if order == 'column' else [x for r in rows for x in r])
        vals = [int(''.join(map(str, flat[i:i + width])), 2) for i in range(0, len(flat) - width + 1, width)]
        if encoding != 'base32':
            o = encode_bits(flat, encoding, alphabet, s.page)
        elif width == 5:
            o = Stream('text', ''.join(a_[v] for v in vals), tag='shed32', page=s.page)
        else:
            o = Stream('num', vals, mod=1 << width, tag='value', page=s.page)
        out.append(({'anchor': a}, o))
    return out


@step('blk', 'reading', accepts=('bits',), fan=True, params={'size': (128, 'bits read ending at the anchor'),
      'anchor': ('last', 'index, last, or all'), 'width': (8, 'bits per byte, e.g. 7 or 8'), 'msb': (True, 'most significant bit first')})
def blk(s, size, anchor, width, msb):
    """Shed 8-bit block mode: 'size' consecutive bits ending at the anchor -> bytes."""
    n = len(s.data)
    if n < size:
        raise ValueError(f'needs {size} bits, got {n}')
    return [({'anchor': a}, Stream('bytes', _bytes(s.data[a - size + 1:a + 1], width, msb), tag='blk', page=s.page))
            for a in _anchors(anchor, size - 1, n)]
