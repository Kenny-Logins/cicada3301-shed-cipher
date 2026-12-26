"""Synthetic test for plugins/scale_degrees.py: encode a known degree sequence into notes of Ian Ring
scale 757 (Lipsean Mode II) at several roots, then check scale_fit and scale_degrees recover it."""
import os, sys, random, csv, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lpk.core import load_all, Stream, compile_steps, execute
load_all()
from lpk.core import STEPS
import importlib.util
spec = importlib.util.spec_from_file_location('sd', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'plugins', 'scale_degrees.py'))
sd = importlib.util.module_from_spec(spec); spec.loader.exec_module(sd)

passed = failed = 0
def check(name, cond, detail=''):
    global passed, failed
    if cond: passed += 1
    else:
        failed += 1
        print('FAIL', name, detail)

def run(steps, data):
    return [o for _, o in execute(compile_steps(steps), Stream('num', list(data), mod=29))]

check('steps registered', all(k in STEPS for k in ('notes_csv', 'scale_fit', 'scale_degrees', 'radix_pack')))
check('757 pcs', sd.parse_scale(757) == [0, 2, 4, 5, 6, 7, 9])
check('preset lipsean2', sd.parse_scale('lipsean2') == sd.parse_scale(757))
check('preset major', sd.parse_scale('major') == [0, 2, 4, 5, 7, 9, 11])
check('preset natural_minor', sd.parse_scale('natural_minor') == [0, 2, 3, 5, 7, 8, 10])
check('preset chromatic', len(sd.parse_scale('chromatic')) == 12)
check('explicit pcs', sd.parse_scale('0+2+4+5+6+7+9') == [0, 2, 4, 5, 6, 7, 9])

rnd = random.Random(757)
for root in range(12):
    pcs = sd.parse_scale(757)
    degs = [rnd.randrange(7) for _ in range(300)]
    octs = [rnd.randrange(2, 6) for _ in degs]
    notes = [root + 12 * o + pcs[d] for d, o in zip(degs, octs)]
    rep = run(['scale_fit'], notes)[0].data
    line = [l for l in rep.split('\n') if l.strip().startswith(f'root {root:2d} ')][0]
    check(f'fit 100% root {root}', '300/300 = 100.00%' in line and f'best root {root} ' in rep, rep)
    got = run([f'scale_degrees:scale=757;root={root}'], notes)[0]
    check(f'degrees round trip root {root}', got.data == degs and got.mod == 7, (got.data[:10], degs[:10]))
    ab = run([f'scale_degrees:scale=757;root={root};out=absolute'], notes)[0].data
    back = [root + 12 * (a // 7) + pcs[a % 7] for a in ab]
    check(f'absolute round trip root {root}', back == notes)
    pr = run([f'scale_degrees:scale=757;root={root};out=pair'], notes)[0].data
    check(f'pair root {root}', pr == [x for d, o in zip(degs, octs) for x in (d, (root + 12 * o + pcs[d] - root) // 12)])

# out-of-scale handling: insert B notes (pc 11) into a C-root 757 melody
pcs = sd.parse_scale(757)
degs = [rnd.randrange(7) for _ in range(50)]
notes = [60 + pcs[d] for d in degs]
notes_oos = notes[:10] + [71, 59] + notes[10:]
check('oos skip', run(['scale_degrees:scale=757;root=0;oos=skip'], notes_oos)[0].data == degs)
check('oos mark', run(['scale_degrees:scale=757;root=0;oos=mark'], notes_oos)[0].data == degs[:10] + [7, 7] + degs[10:])
near = run(['scale_degrees:scale=757;root=0;oos=nearest'], notes_oos)[0].data
# 71 = B4: neighbours A#4 (not in scale) and C5 (degree 0); 59 = B3 -> C4 degree 0
check('oos nearest', near == degs[:10] + [0, 0] + degs[10:], near[8:14])
check('nearest tie lower', sd.nearest(60 + 1, pcs, 0) == 60)   # C# between C and D -> C

# radix_pack
d = [1, 2, 3, 4, 5, 6, 0]
big = 0
for v in d: big = big * 7 + v
check('radix bigint bytes', run(['radix_pack:base=7'], d)[0].data == big.to_bytes((big.bit_length() + 7) // 8, 'big'))
check('radix group3 msd', list(run(['radix_pack:base=7;group=3'], d)[0].data) == [1 * 49 + 2 * 7 + 3, 4 * 49 + 5 * 7 + 6, 0])
check('radix group3 lsd', list(run(['radix_pack:base=7;group=3;order=lsd'], d)[0].data) == [3 * 49 + 2 * 7 + 1, (6 * 49 + 5 * 7 + 4) % 256, 0])
check('radix tail drop', list(run(['radix_pack:base=7;group=3;tail=drop'], d)[0].data) == [1 * 49 + 2 * 7 + 3, 4 * 49 + 5 * 7 + 6])
check('radix group2 mod29', run(['radix_pack:base=7;group=2;out=num;m=29'], d)[0].data == [(7 + 2) % 29, (21 + 4) % 29, (35 + 6) % 29, 0])
check('radix offset', list(run(['radix_pack:base=7;group=2;offset=1'], d)[0].data) == [14 + 3, 28 + 5, 42 + 0])

# notes_csv
with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, newline='') as f:
    w = csv.writer(f); w.writerow(['idx', 'note', 'midi']); [w.writerow([i, '', m]) for i, m in enumerate([60, 62, 64])]
check('notes_csv', run([f'notes_csv:file={f.name}'], [1, 2, 3])[0].data == [60, 62, 64])
os.unlink(f.name)
try:
    real = run(['notes_csv'], [0])[0].data
    check('notes_csv default interconnectedness 942', len(real) == 942, len(real))
except FileNotFoundError as e:
    print('notes_csv default skipped:', e)

print(f'scale_synth_test: {passed} passed, {failed} failed')
print('SYNTHETIC', 'PASS' if failed == 0 else 'FAIL')
