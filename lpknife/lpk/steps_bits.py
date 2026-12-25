"""Bit width control (regroup) and page / stream combining (combine)."""
from .core import step, Stream
from .data import pages, parse_runes
from .steps_rep import ENCODINGS
from .steps_key import load_key_bytes

ANY = ('num', 'bytes', 'bits', 'text')


def natural_width(s):
    if s.kind in ('bytes', 'text'):
        return 8
    if s.kind == 'bits':
        return 1
    top = (s.mod - 1) if s.mod else max(map(abs, s.data), default=1)
    return max(1, int(top).bit_length())


@step('regroup', 'representation', accepts=ANY, params={
    'w_in': (None, 'bits written per input item; default: runes 5, notes 4, bytes 8, else enough for the modulus'),
    'w_out': (8, 'bits read per output item, 1..32'), 'offset': (0, 'bits skipped before the first output item'),
    'in_order': ('msb', 'msb | lsb first when writing'), 'out_order': ('msb', 'msb | lsb first when reading'),
    'pad': ('drop', 'last short group: drop | zero | one'), 'out': ('num', 'num | bytes (value mod 256) | bits')})
def regroup(s, w_in, w_out, offset, in_order, out_order, pad, out):
    """Write every item as w_in bits, then cut the bit string into w_out-bit numbers."""
    if in_order not in ('msb', 'lsb') or out_order not in ('msb', 'lsb') or pad not in ('drop', 'zero', 'one'):
        raise ValueError('in_order/out_order: msb|lsb; pad: drop|zero|one')
    if out not in ('num', 'bytes', 'bits'):
        raise ValueError('out must be num, bytes or bits')
    if s.kind == 'bits':
        bits = list(s.data)
    else:
        w = w_in or natural_width(s)
        vals = s.data.encode() if s.kind == 'text' else s.data
        if not 1 <= w <= 64 or any(v < 0 or v >= (1 << w) for v in vals):
            raise ValueError(f'w_in={w} cannot hold every input value (negative values: use xmody first)')
        order = range(w - 1, -1, -1) if in_order == 'msb' else range(w)
        bits = [(v >> b) & 1 for v in vals for b in order]
    if not 1 <= w_out <= 32 or offset < 0:
        raise ValueError('w_out must be 1..32 and offset >= 0')
    bits = bits[offset:]
    rest = len(bits) % w_out
    if rest:
        bits = bits[:-rest] if pad == 'drop' else bits + [int(pad == 'one')] * (w_out - rest)
    nums = []
    for i in range(0, len(bits), w_out):
        g = bits[i:i + w_out]
        if out_order == 'lsb':
            g = g[::-1]
        nums.append(int(''.join(map(str, g)), 2))
    if out == 'bytes':
        return Stream('bytes', bytes(v & 0xFF for v in nums), tag='regroup', page=s.page)
    if out == 'bits':
        flat = [(v >> b) & 1 for v in nums for b in range(w_out - 1, -1, -1)]
        return Stream('bits', flat, tag='regroup', page=s.page)
    return Stream('num', nums, mod=1 << w_out, tag='value', page=s.page)


def other_values(other, rep, s):
    """The second stream: page number(s) '29' or '61+29', 'file:761', 'file:path' or 'hex:..'."""
    o = str(other)
    if o.startswith('hex:') or o.startswith('file:') or o.lower() == 'interconnectedness':
        b = load_key_bytes(o[5:] if o.startswith('file:') else o)
        return list(b), None
    try:
        nums = [int(x) for x in o.split('+')]
        text = '&'.join(pages()[n] for n in nums)
    except (ValueError, KeyError):
        raise ValueError(f'other={o!r}: use a page number, 29+61, file:761, file:interconnectedness, file:path or hex:...')
    vals, seps = parse_runes(text)[:2]
    if rep == 'auto':
        rep = (s.tag if s.tag in ENCODINGS else 'translit_ascii' if s.tag == 'translit' else 'index_byte') if s.kind == 'bytes' else 'runes'
    if rep == 'runes':
        return vals, seps
    if rep == 'prime':
        from .data import PRIME_VALUES
        return [PRIME_VALUES[v] for v in vals], seps
    if rep == 'mod12':
        return [v % 12 for v in vals], seps
    if rep in ENCODINGS:
        return list(ENCODINGS[rep](vals)), None
    raise ValueError('rep must be auto, runes, prime, mod12 or a bytes encoding name')


@step('combine', 'combine', accepts=('num', 'bytes', 'bits'), params={
    'other': (29, 'page (29), pages in order (61+29), file:761, file:interconnectedness, file:path, hex:..'),
    'mode': ('sub', 'concat | prepend | interleave | add | sub (this-other) | beaufort (other-this) | xor'),
    'rep': ('auto', 'how the other PAGE is represented: auto | runes | prime | mod12 | any bytes encoding'),
    'offset': (0, 'start this far into the other stream'), 'block': (1, 'interleave block size'),
    'align': ('cycle', 'if the other is shorter: cycle | truncate'), 'm': (None, 'modulus; default stream mod')})
def combine(s, other, mode, rep, offset, block, align, m):
    """Combine the current stream with another page, file or hex key."""
    o, oseps = other_values(other, rep, s)
    d = list(s.data)
    if offset < 0 or offset >= len(o):
        raise ValueError('offset is outside the other stream')
    is_file = str(other).startswith(('file:', 'hex:')) or str(other).lower() == 'interconnectedness'
    o = o[offset:]

    def make(vals, seps, mod=None, tag=None):
        if s.kind == 'bytes':
            return Stream('bytes', bytes(v % 256 for v in vals), tag=tag or s.tag, page=s.page)
        return s.but(data=vals, seps=seps, mod=(mod if s.kind == 'num' else None), tag=tag or s.tag)

    if mode in ('concat', 'prepend', 'interleave'):
        if is_file:
            o = o[:len(d)]                      # a whole MP3 is never appended: take as many values as this stream has
        if s.kind == 'bits' and any(v > 1 for v in o):
            raise ValueError('combine bits with bits only (regroup first)')
        mod = m or s.mod
        if s.kind == 'num' and mod and any(v >= mod for v in o):
            mod = max(o) + 1 if not is_file else 256
        if mode == 'concat':
            return make(d + o, None if not (s.seps and oseps) else s.seps[:-1] + ['&'] + oseps[offset:], mod)
        if mode == 'prepend':
            return make(o + d, None if not (s.seps and oseps) else oseps[offset:-1] + ['&'] + s.seps, mod)
        if block < 1:
            raise ValueError('block must be >= 1')
        out = []
        for i in range(0, max(len(d), len(o)), block):
            out += d[i:i + block] + o[i:i + block]
        return make(out, None, mod)
    if align == 'cycle':
        k = [o[i % len(o)] for i in range(len(d))]
    else:
        d = d[:len(o)]
        k = o[:len(d)]
    seps = s.seps[:len(d)] if s.seps else None
    mod = 256 if s.kind == 'bytes' else 2 if s.kind == 'bits' else (m or s.mod or 29)
    if mode == 'add':
        return make([(a + b) % mod for a, b in zip(d, k)], seps, mod)
    if mode == 'sub':
        return make([(a - b) % mod for a, b in zip(d, k)], seps, mod)
    if mode == 'beaufort':
        return make([(b - a) % mod for a, b in zip(d, k)], seps, mod)
    if mode == 'xor':
        x = [a ^ b for a, b in zip(d, k)]
        if s.kind == 'num':
            if m:
                return make([v % m for v in x], seps, m)
            top = max(x, default=1)
            return make(x, seps, max(32, 1 << top.bit_length()), tag='value')      # raw XOR, nothing reduced
        return make(x, seps)
    raise ValueError('unknown combine mode')
