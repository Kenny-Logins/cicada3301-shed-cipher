"""Arithmetic substitutions and order-of-reading transforms."""
from .core import step, Stream
import re
from .data import PRIME_VALUES


def _m(s, m):
    return m or s.mod or 29


def _num(s, data, m):
    return s.but(data=data, mod=m, tag=(s.tag if m == s.mod else 'value'))


@step('shift', 'substitution', params={'b': (0, 'added'), 'm': (None, 'modulus; default stream mod')})
def shift(s, b, m):
    """Caesar: x + b mod m."""
    m = _m(s, m)
    return _num(s, [(x + b) % m for x in s.data], m)


@step('atbash', 'substitution', params={'m': (None, 'modulus')})
def atbash(s, m):
    """Reversed Gematria: m-1-x (28-x on runes)."""
    m = _m(s, m)
    return _num(s, [(m - 1 - x) % m for x in s.data], m)


@step('affine', 'substitution', params={'a': (1, 'multiplier'), 'b': (0, 'offset'), 'm': (None, 'modulus')})
def affine(s, a, b, m):
    """a*x + b mod m."""
    m = _m(s, m)
    return _num(s, [(a * x + b) % m for x in s.data], m)


@step('fifths', 'substitution', params={'k': (7, '7 = fifths, 5 = fourths on 12; 17/12 on 29'),
      'n': (None, 'circle size; default stream mod'), 'b': (0, 'rotation'), 'signed': (False, 'output -n/2..n/2 coordinate')})
def fifths(s, k, n, b, signed):
    """Circle of fifths generalised: k*x + b mod n."""
    n = _m(s, n)
    out = [(k * x + b) % n for x in s.data]
    if signed:
        out = [f - n if f > n // 2 else f for f in out]
        return s.but(data=out, mod=None, tag='cof')
    return _num(s, out, n)


@step('xmody', 'substitution', params={'a': (1, 'x*a'), 'b': (0, '+b'), 'y': (29, 'mod y')})
def xmody(s, a, b, y):
    """General (a*x + b) mod y. Changes the stream alphabet to y."""
    if y < 2:
        raise ValueError('y must be >= 2')
    return _num(s, [(a * x + b) % y for x in s.data], y)


@step('powmod', 'substitution', params={'e': (2, 'exponent'), 'm': (29, 'modulus')})
def powmod(s, e, m):
    """x^e mod m."""
    return _num(s, [pow(x, e, m) if x >= 0 or e >= 0 else 0 for x in s.data], m)


@step('posmul', 'substitution', params={'g': (17, 'base'), 'm': (None, 'modulus'), 'start': (0, 'first exponent')})
def posmul(s, g, m, start):
    """Position-dependent multiplier: x[n] * g^n mod m (17/12 walk)."""
    m = _m(s, m)
    return _num(s, [x * pow(g, i + start, m) % m for i, x in enumerate(s.data)], m)


@step('integrate', 'substitution', params={'start': (0, 'initial sum'), 'k': (1, 'multiplier'), 'm': (None, 'modulus')})
def integrate(s, start, k, m):
    """Running sum (treat values as intervals)."""
    m = _m(s, m)
    out, t = [], start
    for x in s.data:
        t = (t + k * x) % m; out.append(t)
    return _num(s, out, m)


@step('lookup', 'substitution', params={'of': ('prime_mod', 'prime_mod | totient'), 'm': (29, 'modulus')})
def lookup(s, of, m):
    """Replace a rune with (prime value) mod m, or (prime value - 1) mod m."""
    off = 1 if of == 'totient' else 0
    return _num(s, [(PRIME_VALUES[x % 29] - off) % m for x in s.data], m)


# ------------------------------------------------------------ order of reading
ANY = ('num', 'bytes', 'bits', 'text')


def _re(s, order):
    """Re-order / select items; the page delimiters no longer line up, except they stay in place when all items are kept."""
    d = [s.data[i] for i in order]
    if s.kind == 'bytes':
        d = bytes(d)
    elif s.kind == 'text':
        d = ''.join(d)
    return s.but(data=d, seps=(s.seps if len(order) == len(s.data) else None))


@step('reverse', 'order', accepts=ANY, params={'unit': ('all', 'all | word (reverse inside each word) | wordorder')})
def reverse(s, unit):
    """Retrograde."""
    n = len(s.data)
    if unit == 'all':
        return _re(s, list(range(n - 1, -1, -1)))
    if not s.seps:
        raise ValueError('word reversal needs page delimiters (use before byte/bit steps)')
    words, cur = [], []
    for i in range(n):
        cur.append(i)
        if i < len(s.seps) and s.seps[i] != '':
            words.append(cur); cur = []
    if cur:
        words.append(cur)
    if unit == 'word':
        return _re(s, [i for w in words for i in reversed(w)])
    return _re(s, [i for w in reversed(words) for i in w]).but(seps=None)


@step('rotate', 'order', accepts=ANY, params={'n': (1, 'rotate left by n')})
def rotate(s, n):
    """Cyclic rotation."""
    L = len(s.data)
    k = n % L if L else 0
    return _re(s, list(range(k, L)) + list(range(k)))


@step('skip', 'order', accepts=ANY, params={'every': (2, 'keep every Nth'), 'offset': (0, 'starting at')})
def skip(s, every, offset):
    """Decimation: items offset, offset+every, ..."""
    if every < 1:
        raise ValueError('every must be >= 1')
    return _re(s, list(range(offset, len(s.data), every)))


@step('primepos', 'order', accepts=ANY, params={'keep': ('prime', 'prime | composite positions'), 'base': (1, 'first position number')})
def primepos(s, keep, base):
    """Keep items at prime (or non-prime) positions."""
    from .data import is_prime
    return _re(s, [i for i in range(len(s.data)) if is_prime(i + base) == (keep == 'prime')])


@step('columnar', 'order', accepts=ANY, params={'cols': (3, 'columns'), 'mode': ('read', 'read (write rows, read columns) | undo'),
      'key': (None, 'column order, e.g. 2-0-1')})
def columnar(s, cols, mode, key):
    """Columnar transposition / interleave."""
    n = len(s.data)
    colorder = [int(x) for x in str(key).split('-')] if key is not None else list(range(cols))
    if sorted(colorder) != list(range(len(colorder))) or cols < 1:
        raise ValueError('key must be a permutation like 2-0-1')
    cols = len(colorder) if key is not None else cols
    if key is None:
        colorder = list(range(cols))
    order = [i for c in colorder for i in range(c, n, cols)]
    if mode == 'undo':
        inv = [0] * n
        for new, old in enumerate(order):
            inv[old] = new
        order = inv
    return _re(s, order)


@step('railfence', 'order', accepts=ANY, params={'rails': (3, 'rails'), 'mode': ('decrypt', 'decrypt | encrypt')})
def railfence(s, rails, mode):
    """Rail fence (zig-zag)."""
    n = len(s.data)
    if rails < 2:
        raise ValueError('rails >= 2')
    cyc = 2 * rails - 2
    order = sorted(range(n), key=lambda i: (min(i % cyc, cyc - i % cyc), i))
    if mode == 'decrypt':
        inv = [0] * n
        for new, old in enumerate(order):
            inv[old] = new
        order = inv
    return _re(s, order)


@step('crab', 'order', params={'mode': ('retro_invert', 'retrograde | invert | retro_invert | add | sub | weave'), 'm': (None, 'modulus')})
def crab(s, mode, m):
    """Crab canon: retrograde, inversion, or the line combined with its own retrograde."""
    m = _m(s, m)
    d, r = s.data, s.data[::-1]
    if mode == 'retrograde':
        out = r
    elif mode == 'invert':
        out = [(2 * d[0] - x) % m for x in d] if d else []
    elif mode == 'retro_invert':
        out = [(2 * d[0] - x) % m for x in r] if d else []
    elif mode == 'add':
        out = [(a + b) % m for a, b in zip(d, r)]
    elif mode == 'sub':
        out = [(a - b) % m for a, b in zip(d, r)]
    elif mode == 'weave':
        out = [v for i in range((len(d) + 1) // 2) for v in (d[i], r[i])][:len(d)]
    else:
        raise ValueError('unknown crab mode')
    return _num(s, list(out), m)


# ------------------------------------------------------------ mask / filter, then regroup
def _is_word_end(x):
    return x != ''


def _is_line_end(x):
    return '/' in x or '\n' in x


def _unit_ids(s, unit):
    """Unit number (word or line) of each item, from the page delimiters."""
    n = len(s.data)
    if unit == 'rune':
        return list(range(n))
    if not s.seps:
        raise ValueError(f'unit={unit} needs page delimiters (use it before steps that drop them)')
    f = _is_word_end if unit == 'word' else _is_line_end
    ids, u = [], 0
    for i in range(n):
        ids.append(u)
        if i < len(s.seps) and f(s.seps[i]):
            u += 1
    return ids


def _carry_seps(s, keep):
    """Delimiters of the kept stream: everything between kept item j and kept item j+1 in the original,
    so a word or line break that sat on a dropped item still shows between the kept neighbours."""
    if not s.seps:
        return None
    out = []
    for j, i in enumerate(keep):
        end = keep[j + 1] if j + 1 < len(keep) else i + 1
        out.append(''.join(s.seps[k] for k in range(i, min(end, len(s.seps)))))
    return out


def _pattern(mask, width, reverse_bits):
    t = str(mask).strip()
    if t.lower().startswith('bits:'):
        t = t[5:]
        if not t or set(t) - {'0', '1'}:
            raise ValueError('bits: pattern must contain only 0 and 1')
        bits = [int(c) for c in t]
    elif re.fullmatch(r'[01]+', t) and (t.startswith('0') or len(t) == width):
        bits = [int(c) for c in t]          # literal bit string, leftmost bit first
    elif re.fullmatch(r'\d+', t):
        v = int(t)
        if v >= (1 << width):
            raise ValueError(f'mask {v} needs more than width={width} bits')
        bits = [(v >> (width - 1 - i)) & 1 for i in range(width)]   # MSB left, as written
    else:
        raise ValueError(f'bad mask {mask!r}')
    return bits[::-1] if reverse_bits else bits



@step('mask', 'order', accepts=ANY, params={
    'mask': (757, 'integer as a width-bit pattern (757, 721, 2228, 3301) | bit string (001011110101 or bits:101) | primes | list:3-5-7 (1-based positions)'),
    'width': (12, 'bits in the integer pattern'), 'phase': (0, 'rotate the pattern start by this many units'),
    'keep': ('1', '1 | 0: keep units whose bit is 1 or 0 (primes/list: 0 keeps the others)'),
    'reverse_bits': (False, 'reverse the pattern (2228 <-> 721)'),
    'unit': ('rune', 'rune | word | line: one mask bit per rune, word or line')})
def mask(s, mask, width, phase, keep, reverse_bits, unit):
    """Mask / filter: lay a repeating bit pattern over the runes (or whole words or lines) and keep the units whose bit matches keep."""
    keep = str(keep)
    if keep not in ('0', '1'):
        raise ValueError("keep must be '1' or '0'")
    if unit not in ('rune', 'word', 'line'):
        raise ValueError('unit must be rune, word or line')
    width = int(width)
    if width < 1:
        raise ValueError('width must be >= 1')
    n = len(s.data)
    ids = _unit_ids(s, unit)
    t = str(mask).strip().lower()
    want = keep == '1'
    if t == 'primes' or t.startswith('list:') or t.startswith('pos:'):
        from .data import is_prime
        if t == 'primes':
            sel = lambda p: is_prime(p + 1)
        else:
            body = t.split(':', 1)[1]
            pos = {int(x) for x in re.split(r'[-.,+ ]+', body) if x}
            sel = lambda p: (p + 1) in pos
        kept = [i for i in range(n) if sel(ids[i]) == want]
    else:
        bits = _pattern(mask, width, bool(reverse_bits))
        w = len(bits)
        kept = [i for i in range(n) if bits[(ids[i] + int(phase)) % w] == int(keep)]
    out = _re(s, kept)
    return out.but(seps=_carry_seps(s, kept))


def _with_breaks(s, ends, mark='-'):
    """Put a separator mark after each item index in ends (keeps existing delimiters otherwise)."""
    n = len(s.data)
    if mark == '-':          # fixed blocks / grid: the new groups replace the old word breaks
        seps = [''] * n
    else:
        seps = list(s.seps) if s.seps and len(s.seps) == n else [''] * n
    for i in range(n):
        if i in ends and mark not in seps[i]:
            seps[i] = seps[i] + mark
    return seps


@step('group', 'order', accepts=ANY, params={
    'size': (None, 'fixed blocks of N items'), 'by': (None, 'word | line: restore the original word or line breaks over the kept items'),
    'columns': (None, 'write into a grid this many columns wide'), 'read': ('rows', 'rows | cols: read the grid by rows or by columns')})
def group(s, size, by, columns, read):
    """Regroup for reading: fixed blocks, original word/line breaks, or a grid read by rows or columns. The text shows the group breaks."""
    n = len(s.data)
    if columns is not None:
        cols = int(columns)
        if cols < 1:
            raise ValueError('columns must be >= 1')
        if read not in ('rows', 'cols'):
            raise ValueError('read must be rows or cols')
        if read == 'rows':
            order = list(range(n))
            ends = {i for i in range(n) if (i + 1) % cols == 0}
        else:
            order, ends, c0 = [], set(), 0
            for c in range(cols):
                col = list(range(c, n, cols))
                order += col
                if col:
                    ends.add(len(order) - 1)
        out = _re(s, order)
        base = s.but(seps=None) if read == 'cols' else s
        return out.but(seps=_with_breaks(base.but(data=out.data, seps=None), ends))
    if by is not None:
        if by not in ('word', 'line'):
            raise ValueError('by must be word or line')
        if not s.seps or len(s.seps) != n:
            raise ValueError(f'by={by} needs the page delimiters carried by mask (none on this stream)')
        f = _is_word_end if by == 'word' else _is_line_end
        ends = {i for i in range(n) if f(s.seps[i])}
        return s.but(seps=_with_breaks(s, ends, '-' if by == 'word' else '/'))
    if size is not None:
        k = int(size)
        if k < 1:
            raise ValueError('size must be >= 1')
        return s.but(seps=_with_breaks(s, {i for i in range(n) if (i + 1) % k == 0}))
    raise ValueError('group needs size=N, by=word|line or columns=N')
