"""Plugin: musical scales (Ian Ring scale numbers) -> scale fit and scale degrees.

Steps:
  notes_csv      load a notes CSV (column `midi`, e.g. data/interconnectedness_notes.csv) as a num stream;
                 the page stream it is given is replaced.
  scale_fit      report: how many notes of the stream lie in the scale, for each root.
  scale_degrees  map each MIDI note to its scale degree 0..n-1 (num stream, mod = scale size).
  radix_pack     read a num stream as digits in a base (e.g. base 7) and pack them into bytes or mod-m numbers.

scale=  Ian Ring number (bitmask: bit k set = pitch class k above the root, C = 0), e.g. 757;
        or a preset name: lipsean2=757, major=2741, natural_minor=1453, chromatic=4095;
        or explicit pitch classes joined with +, e.g. 0+2+4+5+6+7+9.
root=   0..11 (0 = C), sweepable with root=0..11.
"""
import csv, os
from lpk.core import step, Stream
from lpk.data import find_file, LAT, ROOT as ROOT_DIR

PRESETS = {'lipsean2': 757, 'lipsean_mode_2': 757, 'lipsean_mode_ii': 757, 'major': 2741,
           'natural_minor': 1453, 'minor': 1453, 'chromatic': 4095}
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def parse_scale(scale):
    """-> sorted list of pitch classes relative to the root."""
    if isinstance(scale, str):
        t = scale.strip().lower()
        if t in PRESETS:
            n = PRESETS[t]
        elif '+' in t or '-' in t:
            pcs = sorted({int(x) % 12 for x in t.replace('-', '+').split('+') if x.strip()})
            return pcs
        elif t.isdigit():
            n = int(t)
        else:
            raise ValueError(f'unknown scale {scale!r}; use an Ian Ring number, a preset {sorted(PRESETS)} or pcs like 0+2+4+5+6+7+9')
    else:
        n = int(scale)
    if not 1 <= n <= 4095:
        raise ValueError(f'scale number must be 1..4095, got {n}')
    return [k for k in range(12) if (n >> k) & 1]


def scale_name(pcs, root=0):
    return ' '.join(NAMES[(p + root) % 12] for p in pcs)


def note_name(m):
    return f'{NAMES[m % 12]}{m // 12 - 1}'


def degree_of(m, pcs, root):
    """-> (degree, octave) if in scale, else (None, None). octave counts from the root."""
    rel = (m - root) % 12
    if rel in pcs:
        return pcs.index(rel), (m - root) // 12
    return None, None


def nearest(m, pcs, root):
    """Nearest in-scale MIDI note; ties go to the lower note."""
    for d in range(0, 12):
        for cand in ((m - d, m + d) if d else (m,)):
            if (cand - root) % 12 in pcs:
                return cand
    return m


def load_notes_csv(path, column='midi'):
    p = path if os.path.isfile(path) else find_file(os.path.basename(path), extra=(os.path.join(ROOT_DIR, '..', 'public_release', 'data'),))
    with open(p, newline='') as f:
        rows = list(csv.DictReader(f))
    if rows and column not in rows[0]:
        raise ValueError(f'column {column!r} not in {p}; columns: {list(rows[0])}')
    return [int(float(r[column])) for r in rows], p


# ------------------------------------------------------------------ steps
@step('notes_csv', 'source', accepts=('num', 'bytes', 'bits', 'text'), params={
        'file': ('interconnectedness_notes.csv', 'notes CSV path or name found in the data folder'),
        'column': ('midi', 'CSV column holding MIDI note numbers')})
def notes_csv(s, file, column):
    """Load a notes CSV (column `midi`) as a num stream of MIDI note numbers; replaces the input stream."""
    notes, p = load_notes_csv(str(file), str(column))
    return Stream('num', notes, mod=None, tag='midi:' + os.path.basename(p), page=s.page)


@step('scale_fit', 'representation', accepts=('num',), params={
        'scale': (757, 'Ian Ring number | preset (lipsean2, major, natural_minor, chromatic) | pcs 0+2+4+5+6+7+9'),
        'root': ('all', 'all = report every root 0..11 | one root 0..11'),
        'keep': ('report', 'report = output the report as text | stream = pass the input on unchanged')})
def scale_fit(s, scale, root, keep):
    """Count how many notes (MIDI numbers) lie in the scale, for each root; output a per-root count/percent report."""
    pcs = parse_scale(scale)
    roots = range(12) if str(root) == 'all' else [int(root) % 12]
    n = len(s.data)
    lines = [f'scale_fit scale={scale} pcs={pcs} ({scale_name(pcs)}) notes={n}']
    best = []
    for r in roots:
        inset = {(p + r) % 12 for p in pcs}
        c = sum(1 for m in s.data if m % 12 in inset)
        best.append((c, r))
        lines.append(f'  root {r:2d} {NAMES[r]:2s}: {c}/{n} = {100.0 * c / n if n else 0:.2f}%  out={n - c}')
    if len(best) > 1:
        c, r = max(best)
        lines.append(f'  best root {r} {NAMES[r]}: {c}/{n}')
    if str(keep) == 'stream':
        return s
    return Stream('text', '\n'.join(lines), tag='scale_fit', page=s.page)


@step('scale_degrees', 'representation', accepts=('num',), params={
        'scale': (757, 'Ian Ring number | preset (lipsean2, major, natural_minor, chromatic) | pcs 0+2+4+5+6+7+9'),
        'root': (0, 'root pitch class 0..11 (0 = C)'),
        'oos': ('skip', 'out-of-scale notes: skip (drop) | mark (value = scale size) | nearest (nearest in-scale note, tie -> lower)'),
        'out': ('degree', 'degree (0..n-1) | octave | absolute (octave*n + degree) | pair (degree, octave alternating)')})
def scale_degrees(s, scale, root, oos, out):
    """Map each MIDI note to its scale degree 0..n-1 (+ octave counted from the root)."""
    pcs = parse_scale(scale)
    n = len(pcs)
    root = int(root) % 12
    res = []
    for m in s.data:
        d, o = degree_of(m, pcs, root)
        if d is None:
            if oos == 'skip':
                continue
            if oos == 'mark':
                res.append((n, None)); continue
            if oos == 'nearest':
                d, o = degree_of(nearest(m, pcs, root), pcs, root)
            else:
                raise ValueError('oos must be skip | mark | nearest')
        res.append((d, o))
    vals = []
    for d, o in res:
        if out == 'degree' or d == n:          # a mark (d == n) is written as n in every out mode
            vals.append(d)
            if out == 'pair' and d == n:
                vals.append(n)
        elif out == 'octave':
            vals.append(o)
        elif out == 'absolute':
            vals.append(o * n + d)
        elif out == 'pair':
            vals += [d, o]
        else:
            raise ValueError('out must be degree | octave | absolute | pair')
    mod = n if out == 'degree' and oos != 'mark' else None
    return s.but(data=vals, mod=mod, tag=f'degree:{scale}@{NAMES[root]}', seps=None)


@step('radix_pack', 'representation', accepts=('num',), params={
        'base': (7, 'digit base (each value must be 0..base-1; others are taken mod base)'),
        'group': (0, 'digits per output value; 0 = whole stream as one big number'),
        'order': ('msd', 'msd | lsd: first digit of a group is most / least significant'),
        'offset': (0, 'digits skipped at the start'),
        'tail': ('keep', 'last short group: keep | drop'),
        'out': ('bytes', 'bytes (value mod 256) | num'),
        'm': (256, 'modulus for out=num (e.g. 29 for runes)')})
def radix_pack(s, base, group, order, offset, tail, out, m):
    """Read numbers as digits in a base and pack groups of them into one value (base-7 degrees -> bytes / runes)."""
    base = int(base)
    d = [v % base for v in s.data][int(offset):]
    group = int(group)
    vals = []
    if group <= 0:
        x = 0
        for v in (d if order == 'msd' else reversed(d)):
            x = x * base + v
        vals = list(x.to_bytes(max(1, (x.bit_length() + 7) // 8), 'big'))
        if out == 'num' and int(m) != 256:
            vals = [x % int(m)]
    else:
        for i in range(0, len(d), group):
            g = d[i:i + group]
            if len(g) < group and tail == 'drop':
                break
            x = 0
            for v in (g if order == 'msd' else reversed(g)):
                x = x * base + v
            vals.append(x)
    if out == 'bytes':
        return Stream('bytes', bytes(v % 256 for v in vals), tag=f'base{base}pack', page=s.page)
    return s.but(data=[v % int(m) for v in vals], mod=int(m), tag=f'base{base}pack_mod{m}', seps=None)
