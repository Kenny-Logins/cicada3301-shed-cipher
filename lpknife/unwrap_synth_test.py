import sys, io, os, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import importlib.util
from PIL import Image
spec = importlib.util.spec_from_file_location('uw', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plugins/unwrap_image.py'))
uw = importlib.util.module_from_spec(spec)
from lpk.core import load_all; load_all(); spec.loader.exec_module(uw)
buf = io.BytesIO(); Image.new('RGB', (16, 16), (200, 30, 90)).save(buf, 'JPEG', quality=80); J = buf.getvalue()
print('tiny JPEG', len(J), 'bytes', J[:6].hex(), '...', J[-2:].hex(), 'PIL', uw.pil_open(J))
rnd = random.Random(3301)
def filler(n):  # random bytes with no FF or 00, so no stray markers
    return bytes(rnd.choice([x for x in range(1, 255) if x != 0xD9]) for _ in range(n))
forms = {'forward': J, 'reversed': J[::-1], 'inverted': bytes(255 - c for c in J)}
ok = True
for kind, blob in forms.items():
    stream = filler(37) + blob + filler(23)
    recs = uw.carve(stream)
    hit = [r for r in recs if r['kind'] == kind and r['hex'] == J.hex()]
    print(f'{kind}: embedded at 37, carved {len(recs)} record(s):', [(r['kind'], r['start'], r['end'], r['length'], r['valid'], r['opens'], r['pil']) for r in recs], 'RECOVERED' if hit and hit[0]['opens'] else 'MISSING')
    ok &= bool(hit and hit[0]['opens'])
# 2014-style: inverted stream holding forward, forward, reversed images back to back
inner = J + J + J[::-1]
stream = filler(11) + bytes(255 - c for c in inner) + filler(9)
recs = uw.carve(bytes(255 - c for c in stream), kinds=('forward', 'reversed', 'inverted', 'boundary'))
print('2014-style inverted container, un-inverted first:')
for r in recs: print('  ', uw.fmt(r, 12).replace('\n', ' '))
bnd = uw.boundaries(inner)
print('boundaries in J+J+J[::-1]:', [(r['kind'], r['start']) for r in bnd])
# chain usage
from lpk.core import Stream, compile_steps, execute
s = Stream('bytes', filler(37) + J[::-1] + filler(23))
for steps, o in execute(compile_steps(['unwrap_jpeg:kinds=all+boundary']), s):
    print('chain unwrap_jpeg ->', steps, o.tag, 'equals J:', o.data == J)
print('SYNTHETIC', 'PASS' if ok else 'FAIL')

# ---------------- range options: start / stop / skip / max_len ----------------
passed = failed = 0
def check(name, cond, detail=''):
    global passed, failed, ok
    if cond: passed += 1
    else: failed += 1; ok = False; print('  FAIL', name, detail)

def store(kind, plain):
    return {'forward': plain, 'reversed': plain[::-1], 'inverted': bytes(255 - c for c in plain)}[kind]
def unview(kind, b):
    return {'forward': b, 'reversed': b[::-1], 'inverted': bytes(255 - c for c in b)}[kind]

print('range options:')
for kind in ('forward', 'reversed', 'inverted'):
    pre, post = filler(37), filler(23)
    stream = pre + store(kind, J) + post
    n = len(stream)
    V = unview(kind, stream)
    hs = V.find(J[:3]); assert V[hs:hs + len(J)] == J
    fe = hs + len(J)
    base = [r for r in uw.carve(stream, kinds=(kind,)) if r['hex'] == J.hex()]
    check(f'{kind} default', len(base) == 1 and base[0]['ustart'] == hs and base[0]['uend'] == fe)
    seg_span = (base[0]['start'], base[0]['end'])
    cases = [
        # (kwargs, expected unwrapped [a, z))
        (dict(start='header'), (hs, fe)),
        (dict(start='after'), (hs + 3, fe)),
        (dict(start='+5'), (hs + 5, fe)),
        (dict(start='5'), (hs + 5, fe)),
        (dict(start='-4'), (hs - 4, fe)),
        (dict(start=f'abs:{hs + 7}'), (hs + 7, fe)),
        (dict(stop='before_footer'), (hs, fe - 2)),
        (dict(start='after', stop='before_footer'), (hs + 3, fe - 2)),
        (dict(stop='len:16'), (hs, hs + 16)),
        (dict(start='after', stop='len:32'), (hs + 3, hs + 35)),
        (dict(stop='eof'), (hs, n)),
        (dict(start='after', stop='eof'), (hs + 3, n)),
        (dict(stop=f'abs:{fe + 10}'), (hs, fe + 10)),
        (dict(stop=f'abs:{fe + 10}:include'), (hs, fe + 11)),
        (dict(skip=2), (hs + 2, fe)),
        (dict(start='after', skip=3, stop='len:10'), (hs + 6, hs + 16)),
        (dict(max_len=20), (hs, hs + 20)),
        (dict(start='after', stop='eof', max_len=50), (hs + 3, hs + 53)),
        (dict(start='-100'), (0, fe)),
    ]
    # bytes: stop at the footer bytes FF D9 (they end the image), and at a pattern in the trailing filler
    cases.append((dict(start='after', stop='bytes:FFD9'), (hs + 3, fe - 2)))
    cases.append((dict(start='after', stop='bytes:ffd9:include'), (hs + 3, fe)))
    tail = V[fe:fe + 6]
    cases.append((dict(stop='bytes:' + tail[2:5].hex()), (hs, fe + 2)))
    cases.append((dict(stop='bytes:' + tail[2:5].hex() + ':include'), (hs, fe + 5)))
    for kw, (a, z) in cases:
        recs = uw.carve(stream, kinds=(kind,), min_len=0, **kw)
        m = [r for r in recs if r['useg_start'] == hs]
        good = len(m) == 1 and m[0]['hex'] == V[a:z].hex() and m[0]['ustart'] == a and m[0]['uend'] == z
        if good:  # input span maps back to the same bytes
            s0, e0 = m[0]['start'], m[0]['end']
            good = unview(kind, stream[s0:e0]) == V[a:z] and (m[0]['seg_start'], m[0]['seg_end']) == seg_span
        check(f'{kind} {kw}', good, [(r['ustart'], r['uend'], r['useg_start']) for r in recs])
    # next_header: a second image of the same kind after the first, in unwrapped order
    plain2 = J + filler(9) + J
    stream2 = pre + store(kind, plain2) + post
    V2 = unview(kind, stream2)
    h1 = V2.find(J[:3]); h2 = V2.find(J[:3], h1 + len(J))
    recs = uw.carve(stream2, kinds=(kind,), stop='next_header', min_len=0)
    m = [r for r in recs if r['useg_start'] == h1]
    check(f'{kind} next_header', len(m) == 1 and m[0]['hex'] == V2[h1:h2].hex() and m[0]['stop_found'],
          [(r['ustart'], r['uend']) for r in recs])
    recs = uw.carve(stream, kinds=(kind,), stop='next_header', min_len=0)
    m = [r for r in recs if r['useg_start'] == hs]
    check(f'{kind} next_header none -> eof', len(m) == 1 and m[0]['uend'] == n and not m[0]['stop_found'])
    recs = uw.carve(stream, kinds=(kind,), start='after', stop='bytes:0102030405', min_len=0)
    m = [r for r in recs if r['useg_start'] == hs]
    absent = bytes.fromhex('0102030405') not in V[hs + 3:]
    check(f'{kind} bytes not found -> eof', len(m) == 1 and (not absent or (m[0]['uend'] == n and not m[0]['stop_found'])))

# chain usage with range options, including a sweep over stop=len:16,len:32
from lpk.core import Stream, compile_steps, execute
for kind in ('forward', 'reversed', 'inverted'):
    stream = filler(37) + store(kind, J) + filler(23)
    V = unview(kind, stream); hs = V.find(J[:3])
    outs = [o for _, o in execute(compile_steps(['unwrap_jpeg:kinds=' + kind + ';start=after;stop=len:16,len:32']), Stream('bytes', stream))]
    got = sorted(o.data for o in outs if V[hs + 3:hs + 3 + len(o.data)] == o.data and len(o.data) in (16, 32))
    check(f'{kind} chain sweep stop=len:16,len:32', [len(g) for g in got] == [16, 32], [o.tag for o in outs])
    outs = [o for _, o in execute(compile_steps(['unwrap_jpeg:kinds=' + kind + ';start=after;stop=bytes:FFD9']), Stream('bytes', stream))]
    check(f'{kind} chain start=after;stop=bytes:FFD9', any(o.data == J[3:-2] for o in outs), [o.tag for o in outs])
    outs = [o for _, o in execute(compile_steps(['unwrap_jpeg:kinds=' + kind + ';stop=eof']), Stream('bytes', stream))]
    check(f'{kind} chain stop=eof', any(o.data == V[hs:] for o in outs), [o.tag for o in outs])
    outs = [o for _, o in execute(compile_steps(['unwrap_jpeg:kinds=' + kind + ';keep=report;start=-2;stop=before_footer']), Stream('bytes', stream))]
    check(f'{kind} chain keep=report', len(outs) == 1 and outs[0].data == stream and 'cut ustart' in outs[0].tag, [o.tag for o in outs])
# bad specs raise
for bad in (dict(start='middle'), dict(stop='len:x'), dict(stop='bytes:FFD'), dict(stop='bytes:')):
    try:
        uw.carve(J, **bad); check(f'bad {bad}', False)
    except ValueError:
        check(f'bad {bad}', True)
print(f'RANGE OPTIONS: {passed} passed, {failed} failed')
print('SYNTHETIC', 'PASS' if ok else 'FAIL')

# ---------------- 4-byte pairs: FF D8 FF D9 (footer shares the header's last FF) ----------------
p4 = f4 = 0
def check4(name, cond, detail=''):
    global p4, f4, ok
    if cond: p4 += 1
    else: f4 += 1; ok = False; print('  FAIL', name, detail)
print('4-byte pairs:')
for kind in ('forward', 'reversed', 'inverted'):
    pair = store(kind, bytes.fromhex('ffd8ffd9'))
    stream = filler(20) + pair + filler(15)
    V = unview(kind, stream); hs = V.find(bytes.fromhex('ffd8ffd9'))
    recs = uw.carve(stream, kinds=(kind,))
    m = [r for r in recs if r['hex'] == 'ffd8ffd9']
    check4(f'{kind} stored {pair.hex()} carved', len(m) == 1 and m[0]['length'] == 4 and m[0]['useg_start'] == hs
           and unview(kind, stream[m[0]['start']:m[0]['end']]) == bytes.fromhex('ffd8ffd9'), [(r['kind'], r['start'], r['end'], r['hex']) for r in recs])
    check4(f'{kind} min_len=4 keeps it', len(uw.carve(stream, kinds=(kind,), min_len=4)) == len(recs) and len(m) == 1)
    check4(f'{kind} ends=all same single pair', len([r for r in uw.carve(stream, kinds=(kind,), ends='all') if r['hex'] == 'ffd8ffd9']) == 1)
    # range options on the 4-byte pair
    fe = hs + 4
    exp = {
        'start=header': (dict(), (hs, fe)),
        'start=after;stop=footer': (dict(start='after'), None),            # 1 byte (d9): dropped by min_len
        'start=after;stop=before_footer': (dict(start='after', stop='before_footer'), None),  # empty: dropped
        'stop=before_footer': (dict(stop='before_footer'), None),          # 2 bytes (ffd8): dropped by min_len
        'start=-2': (dict(start='-2'), (hs - 2, fe)),
        'stop=len:6': (dict(stop='len:6'), (hs, hs + 6)),
        'stop=eof': (dict(stop='eof'), (hs, len(stream))),
        'start=after;stop=eof': (dict(start='after', stop='eof'), (hs + 3, len(stream))),
    }
    for name, (kw, want) in exp.items():
        rr = [r for r in uw.carve(stream, kinds=(kind,), **kw) if r.get('useg_start') == hs]
        if want is None:
            check4(f'{kind} pair {name} -> dropped by min_len', rr == [], [(r['ustart'], r['uend']) for r in rr])
        else:
            a, z = want
            check4(f'{kind} pair {name}', len(rr) == 1 and rr[0]['hex'] == V[a:z].hex(), [(r['ustart'], r['uend']) for r in rr])
    rr = [r for r in uw.carve(stream, kinds=(kind,), min_len=0, start='after') if r.get('useg_start') == hs]
    check4(f'{kind} pair start=after min_len=0 -> 1 byte d9', len(rr) == 1 and rr[0]['hex'] == 'd9')
    # chain
    outs = [o for _, o in execute(compile_steps(['unwrap_jpeg:kinds=' + kind]), Stream('bytes', stream))]
    check4(f'{kind} pair chain default', any(o.data == bytes.fromhex('ffd8ffd9') for o in outs), [o.tag for o in outs])
# boundaries stay as they were, and are not turned into segment records
inner = J + J + J[::-1]
bs = uw.boundaries(inner)
check4('boundary FF D9 FF D8 FF still flagged once', [(r['kind'], r['start']) for r in bs] == [('boundary_forward', len(J) - 2)], [(r['kind'], r['start']) for r in bs])
allr = uw.carve(inner, kinds=('forward', 'reversed', 'inverted', 'boundary'))
segs = [r for r in allr if not r['kind'].startswith('boundary')]
# the boundary FF D9 FF D8 FF holds D9 FF D8 FF at its bytes 1-4, the stored form of a reversed 4-byte pair,
# so it now also yields one 'reversed' 4-byte segment record next to the unchanged boundary record
check4('J+J+J[::-1] segments = 3 images + reversed 4-byte pair inside the boundary', sorted((r['kind'], r['start'], r['end']) for r in segs) ==
       sorted([('forward', 0, len(J)), ('reversed', len(J) - 1, len(J) + 3), ('forward', len(J), 2 * len(J)), ('reversed', 2 * len(J), 3 * len(J))]), [(r['kind'], r['start'], r['end']) for r in segs])
check4('boundary record itself unchanged', [(r['kind'], r['start'], r['end']) for r in allr if r['kind'].startswith('boundary')] == [('boundary_forward', len(J) - 2, len(J) + 3)])
for bpat, bkind in ((BOUND_FWD_ := b'\xff\xd9\xff\xd8\xff', 'boundary_forward'), (b'\xff\xd8\xff\xd9\xff', 'boundary_reversed'), (b'\x00\x26\x00\x27\x00', 'boundary_inverted')):
    stream = filler(10) + bpat + filler(10)
    rr = uw.carve(stream, kinds=('forward', 'reversed', 'inverted', 'boundary'))
    bnd = [r for r in rr if r['kind'].startswith('boundary')]
    check4(f'{bkind} {bpat.hex()} flagged once', len([r for r in bnd if r['kind'] == bkind]) == 1, [(r['kind'], r['start'], r['hex']) for r in rr])
    print(f'  {bkind} {bpat.hex()} ->', [(r['kind'], r['start'], r['end'], r['hex']) for r in rr])
print(f'4-BYTE PAIRS: {p4} passed, {f4} failed')
print('SYNTHETIC', 'PASS' if ok else 'FAIL')
