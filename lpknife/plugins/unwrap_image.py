"""Plugin: cut out ("unwrap") forward, byte-reversed and bit-inverted JPEGs from a byte stream.

Cicada 2014: a hex dump began 00 27 00 (bit-inverted FF D8 FF) and held 3 JPEGs; boundaries were FF D9 FF D8 FF;
the 3rd image was stored byte-reversed (D9 FF ... FF D8 FF).

Step:   unwrap_jpeg   (bytes in; fan-out: one output per carved segment, unwrapped to normal JPEG byte order)
Helper: from import of this module, or importlib: carve(data) -> list of record dicts.

Range options (start, stop, skip, max_len) cut out part of a segment, or data past its footer:
  start: header (default) | after | +N / -N / N (relative to the header) | abs:N (absolute position)
  stop:  footer (default) | before_footer | len:N | bytes:HEX[:include|:exclude] | abs:N[:include|:exclude]
         | eof | next_header
Orientation: every offset is counted in the UNWRAPPED view of the whole input, read the way the image reads:
  forward  - the input as is, left to right
  inverted - the input with every bit flipped, left to right (positions are the same as in the input)
  reversed - the whole input byte-reversed, left to right; unwrapped position u = len(input) - 1 - input position
Records keep start/end = the span in the input (stream) that the cut came from, and add ustart/uend = the cut in
unwrapped coordinates, plus the full segment's span (seg_start/seg_end, useg_start/useg_end).
"""
import io, struct
from lpk.core import step, Stream

FWD_START, FWD_END = b'\xff\xd8\xff', b'\xff\xd9'
REV_START, REV_END = b'\xd9\xff', b'\xff\xd8\xff'      # reversed image: D9 FF earlier ... ends FF D8 FF
INV_START, INV_END = b'\x00\x27\x00', b'\x00\x26'      # inverted image: 00 27 00 ... 00 26
BOUND_FWD = b'\xff\xd9\xff\xd8\xff'                   # 2014 boundary: end of one image, start of next
BOUND_REV = BOUND_FWD[::-1]                                # FF D8 FF D9 FF
BOUND_INV = bytes(255 - c for c in BOUND_FWD)              # 00 26 00 27 00
HDR_LEN, FTR_LEN = 3, 2

DEFINED = set([0xC0, 0xC1, 0xC2, 0xC4, 0xDB, 0xDD, 0xDA, 0xFE] + list(range(0xE0, 0xF0)))
NAMES = {0xC0: 'SOF0', 0xC1: 'SOF1', 0xC2: 'SOF2', 0xC4: 'DHT', 0xDB: 'DQT', 0xDD: 'DRI', 0xDA: 'SOS', 0xFE: 'COM', 0xD9: 'EOI'}


def _find_all(b, pat):
    out, i = [], b.find(pat)
    while i != -1:
        out.append(i)
        i = b.find(pat, i + 1)
    return out


def marker_walk(j):
    """Walk JPEG markers from the SOI. -> dict(walk=[...], defined, lengths_fit, reaches_sos, dims)."""
    walk, k, dims = [], 2, None
    defined = lengths_fit = True
    reaches_sos = False
    if j[:2] != b'\xff\xd8':
        return dict(walk=['no SOI'], defined=False, lengths_fit=False, reaches_sos=False, dims=None)
    while k + 1 < len(j):
        if j[k] != 0xFF:
            walk.append(f'no marker at byte {k} ({j[k]:02x})')
            defined = False
            break
        while k + 1 < len(j) and j[k + 1] == 0xFF:      # fill bytes
            k += 1
        if k + 1 >= len(j):
            walk.append('truncated marker')
            lengths_fit = False
            break
        m = j[k + 1]
        name = NAMES.get(m) or (f'APP{m - 0xE0}' if 0xE0 <= m <= 0xEF else f'{m:02X}')
        if m == 0xD9:
            walk.append('D9(EOI)')
            break
        if m == 0x01 or 0xD0 <= m <= 0xD8:               # standalone markers
            walk.append(f'{m:02X}(standalone)')
            k += 2
            continue
        if m not in DEFINED:
            defined = False
            name += '(undef)'
        if k + 4 > len(j):
            walk.append(f'{name} length missing')
            lengths_fit = False
            break
        ln = struct.unpack('>H', j[k + 2:k + 4])[0]
        fits = ln >= 2 and k + 2 + ln <= len(j)
        if m in (0xC0, 0xC1, 0xC2) and k + 9 <= len(j):
            h, w = struct.unpack('>HH', j[k + 5:k + 9])
            dims = (w, h)
        walk.append(f'{name} len{ln}' + ('' if fits else '>past end'))
        if not fits:
            lengths_fit = False
            break
        if m == 0xDA:
            reaches_sos = True
            # entropy-coded data: skip until the next real marker (FF 00 and RST are data)
            p = k + 2 + ln
            while p + 1 < len(j):
                if j[p] == 0xFF and j[p + 1] != 0x00 and not (0xD0 <= j[p + 1] <= 0xD7) and j[p + 1] != 0xFF:
                    break
                p += 1
            k = p
            continue
        k += 2 + ln
    return dict(walk=walk, defined=defined, lengths_fit=lengths_fit, reaches_sos=reaches_sos, dims=dims)


def pil_open(j):
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(j))
        im.load()
        return True, f'{im.format} {im.size[0]}x{im.size[1]}'
    except Exception as e:
        return False, type(e).__name__


def validate(j):
    w = marker_walk(j)
    opens, info = pil_open(j)
    w['valid'] = bool(w['defined'] and w['lengths_fit'] and w['reaches_sos'])
    w['opens'] = opens
    w['pil'] = info
    return w


# ---------------------------------------------------------------- views and range options

def view(data, kind):
    """The whole input as the given kind reads it (unwrapped orientation)."""
    b = bytes(data)
    if kind == 'reversed':
        return b[::-1]
    if kind == 'inverted':
        return bytes(255 - c for c in b)
    return b


def _int(t, what):
    try:
        return int(str(t).strip())
    except ValueError:
        raise ValueError(f'bad {what}: {t!r}')


def _none(v):
    return v is None or str(v).strip().lower() in ('', 'none', 'null')


def parse_start(spec):
    """-> ('header'|'after'|'rel'|'abs', n)."""
    t = 'header' if _none(spec) else str(spec).strip().lower()
    if t in ('header', 'after'):
        return (t, 0)
    if t.startswith('abs:'):
        return ('abs', _int(t[4:], 'start'))
    if t.lstrip('+-').isdigit():
        return ('rel', int(t))
    raise ValueError(f"bad start {spec!r}; use header | after | +N | -N | abs:N")


def parse_stop(spec):
    """-> (mode, arg, include)."""
    t = 'footer' if _none(spec) else str(spec).strip().lower()
    if t in ('footer', 'before_footer', 'eof', 'next_header'):
        return (t, None, None)
    if t.startswith('len:'):
        n = _int(t[4:], 'stop len')
        if n < 0:
            raise ValueError('stop len:N needs N >= 0')
        return ('len', n, None)
    for mode in ('bytes', 'abs'):
        if t.startswith(mode + ':'):
            parts = t[len(mode) + 1:].split(':')
            inc = False
            if len(parts) == 2 and parts[1] in ('include', 'exclude', 'incl', 'excl'):
                inc = parts[1] in ('include', 'incl')
                parts = parts[:1]
            if len(parts) != 1:
                raise ValueError(f'bad stop {spec!r}')
            if mode == 'abs':
                return ('abs', _int(parts[0], 'stop abs'), inc)
            h = parts[0].replace(' ', '')
            try:
                pat = bytes.fromhex(h)
            except ValueError:
                pat = b''
            if not pat or len(h) % 2:
                raise ValueError(f'bad stop bytes {spec!r}; give whole hex bytes, e.g. bytes:FFD9 or bytes:00:include')
            return ('bytes', pat, inc)
    raise ValueError(f"bad stop {spec!r}; use footer | before_footer | len:N | bytes:HEX[:include|:exclude] | "
                     "abs:N[:include|:exclude] | eof | next_header")


def _cut(V, kind, hs, fe, start, stop, skip, max_len, headers):
    """Cut one segment out of the unwrapped view V. hs = header start, fe = footer end (exclusive), both in V.
    -> (a, z, found) in V coordinates, or None if the cut is empty."""
    n = len(V)
    smode, sn = start
    if smode == 'header':
        a = hs
    elif smode == 'after':
        a = hs + HDR_LEN
    elif smode == 'rel':
        a = hs + sn
    else:
        a = sn
    a += skip
    a = max(0, min(a, n))
    tmode, arg, inc = stop
    found = True
    if tmode == 'footer':
        z = fe
    elif tmode == 'before_footer':
        z = fe - FTR_LEN
    elif tmode == 'len':
        z = a + arg
    elif tmode == 'eof':
        z = n
    elif tmode == 'abs':
        z = arg + 1 if inc else arg
    elif tmode == 'bytes':
        i = V.find(arg, a)
        if i == -1:
            found, z = False, n
        else:
            z = i + len(arg) if inc else i
    else:  # next_header: the next header of the same kind that starts after this segment's header
        nxt = [h for h in headers if h > hs]
        if nxt:
            z = nxt[0]
        else:
            found, z = False, n
    z = max(0, min(z, n))
    if max_len is not None and z - a > max_len:
        z = a + max_len
    if z <= a:
        return None
    return a, z, found


def _span(kind, n, a, z):
    """Unwrapped [a, z) -> input span [start, end), start inclusive, end exclusive."""
    return (n - z, n - a) if kind == 'reversed' else (a, z)


def _rec(kind, data, start, end, seg):
    r = dict(kind=kind, start=start, end=end, length=len(seg), raw_hex=data[start:end].hex(), hex=seg.hex())
    r.update(validate(seg))
    return r


def _pick(later, s, ends):
    """ends='all': every end. ends='first': the nearest end, plus the nearest end past the 4-byte pair when the
    nearest one is that pair (e == s + 2), so segments carved before the pair was allowed stay carved."""
    if ends != 'first':
        return later
    pick = later[:1]
    if pick and pick[0] == s + HDR_LEN - 1:
        pick += [e for e in later if e >= s + HDR_LEN][:1]
    return pick


def carve(data, kinds=('forward', 'reversed', 'inverted'), ends='first', min_len=4,
          start='header', stop='footer', skip=0, max_len=None):
    """Find and unwrap JPEG-like segments. ends='first': pair each start with the nearest end; 'all': every end.
    start/end are byte offsets in the input; end is exclusive. 'hex' is the unwrapped segment.
    start, stop, skip, max_len select a range (see module docstring); defaults give the whole header..footer segment.
    Each record also has ustart/uend (the cut, unwrapped coordinates) and seg_start/seg_end + useg_start/useg_end
    (the full header..footer segment, input and unwrapped coordinates)."""
    b = bytes(data)
    n = len(b)
    st = parse_start(start)
    sp = parse_stop(stop)
    skip = 0 if _none(skip) else _int(skip, 'skip')
    max_len = None if _none(max_len) else _int(max_len, 'max_len')
    if max_len is not None and max_len < 0:
        raise ValueError('max_len must be >= 0')
    recs = []

    def emit(kind, V, hs, fe, headers):
        c = _cut(V, kind, hs, fe, st, sp, skip, max_len, headers)
        if c is None:
            return
        a, z, found = c
        if z - a < min_len:
            return
        s0, e0 = _span(kind, n, a, z)
        ss, se = _span(kind, n, hs, fe)
        us0 = n - se if kind == 'reversed' else ss
        r = _rec(kind, b, s0, e0, V[a:z])
        r.update(ustart=a, uend=z, seg_start=ss, seg_end=se, useg_start=us0, useg_end=us0 + (fe - hs), stop_found=found)
        recs.append(r)

    if 'forward' in kinds or 'inverted' in kinds:
        for kind, S, E in (('forward', FWD_START, FWD_END), ('inverted', INV_START, INV_END)):
            if kind not in kinds:
                continue
            V = view(b, kind)
            headers = _find_all(V, FWD_START)
            es = _find_all(V, FWD_END)
            for s in headers:
                later = [e for e in es if e >= s + HDR_LEN - 1]   # -1: the 4-byte pair, footer shares the header's last FF
                for e in _pick(later, s, ends):
                    emit(kind, V, s, e + FTR_LEN, headers)
    if 'reversed' in kinds:
        V = view(b, 'reversed')
        headers = _find_all(V, FWD_START)
        es = _find_all(V, FWD_END)
        for s in headers:
            later = [e for e in es if e >= s + HDR_LEN - 1]   # -1: the 4-byte pair, footer shares the header's last FF
            for e in _pick(later, s, ends):
                emit('reversed', V, s, e + FTR_LEN, headers)
    if 'boundary' in kinds:
        for kind, pat in (('boundary_forward', BOUND_FWD), ('boundary_reversed', BOUND_REV), ('boundary_inverted', BOUND_INV)):
            for s in _find_all(b, pat):
                recs.append(dict(kind=kind, start=s, end=s + len(pat), length=len(pat), raw_hex=b[s:s + len(pat)].hex(),
                                 hex=b[s:s + len(pat)].hex(), walk=[], valid=False, opens=False, pil='n/a', dims=None))
    return sorted(recs, key=lambda r: (r['start'], r['kind']))


def boundaries(data):
    return [r for r in carve(data, kinds=('boundary',))]


def fmt(r, full_upto=140):
    h = r['hex'] if len(r['hex']) // 2 <= full_upto else r['hex'][:80] + '...' + r['hex'][-16:]
    if r['kind'].startswith('boundary'):
        return f"{r['kind']} start {r['start']} end {r['end']} hex {h}"
    rng = ''
    if 'ustart' in r and (r['start'], r['end']) != (r['seg_start'], r['seg_end']):
        rng = (f" [cut ustart {r['ustart']} uend {r['uend']}; segment {r['seg_start']}-{r['seg_end']}"
               + ('' if r['stop_found'] else '; stop not found') + ']')
    return (f"{r['kind']} start {r['start']} end {r['end']} len {r['length']} walk {r['walk']} "
            f"valid {r['valid']} opens {r['opens']} ({r['pil']}){rng}\n    hex {h}")


@step('unwrap_jpeg', 'reading', accepts=('bytes',), fan=True, params={
        'kinds': ('all', 'all (= forward+reversed+inverted) | boundary | a + list such as forward+reversed'),
        'ends': ('first', 'first = pair each start with the nearest end | all = every end'),
        'min_len': (4, 'shortest segment kept, in bytes'),
        'keep': ('segments', 'segments = output each unwrapped segment | report = output the input unchanged (records go in the tag)'),
        'start': ('header', 'header (include it) | after (data after the header) | +N/-N bytes from the header start | abs:N absolute'),
        'stop': ('footer', 'footer (include it) | before_footer | len:N | bytes:HEX[:include|:exclude] | abs:N[:include|:exclude] | eof | next_header'),
        'skip': (0, 'skip this many more bytes after the start point'),
        'max_len': ('none', 'cap the extracted length at this many bytes')})
def unwrap_jpeg(s, kinds, ends, min_len, keep, start='header', stop='footer', skip=0, max_len=None):
    """Cut out forward (FF D8 FF..FF D9), byte-reversed (D9 FF..FF D8 FF) and bit-inverted (00 27 00..00 26) JPEGs,
    unwrap them, and walk their markers / try to open them. start/stop/skip/max_len pick a range inside or past the
    segment, counted in the unwrapped orientation. Each output's tag names kind, position and result."""
    ks = tuple(k.strip() for k in str(kinds).replace(',', '+').split('+') if k.strip())
    ks = tuple(x for k in ks for x in (('forward', 'reversed', 'inverted') if k == 'all' else (k,)))
    bad = set(ks) - {'forward', 'reversed', 'inverted', 'boundary'}
    if bad or ends not in ('first', 'all'):
        raise ValueError(f'bad kinds {sorted(bad)} or ends {ends!r}')
    recs = carve(s.data, ks, ends, int(min_len), start=start, stop=stop, skip=skip, max_len=max_len)
    ranged = not (_none(start) or str(start) == 'header') or not (_none(stop) or str(stop) == 'footer') \
        or not (_none(skip) or str(skip) == '0') or not _none(max_len)
    if keep == 'report' or not recs:
        summ = '; '.join(fmt(r).split('\n')[0] for r in recs) or 'no segments'
        return [({'found': len(recs)}, s.but(tag=f'unwrap[{len(recs)}]: {summ}'))]
    out = []
    for r in recs:
        label = (f"{r['kind']}@{r['start']}-{r['end']}" if r['kind'].startswith('boundary') else
                 f"{r['kind']}@{r['start']}-{r['end']} len{r['length']} valid={r['valid']} opens={r['opens']}")
        if ranged and 'seg_start' in r:
            label += f" seg{r['seg_start']}-{r['seg_end']} u{r['ustart']}-{r['uend']}"
        out.append(({'kind': r['kind'], 'start': r['start'], 'end': r['end']},
                    Stream('bytes', bytes.fromhex(r['hex']), tag=label, page=s.page)))
    return out
