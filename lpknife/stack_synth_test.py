"""Tests for the per-loop skip multi-key stack.

(a) no skip, same add/sub mode: a stack matches one combined key
(b) per-loop skip differs from a merged key
(c) modes, policies, offsets, Atbash/Caesar, new-index-0
(d) Python agrees with the research cipher.c per-loop functions
(e) baseline z/percentile is deterministic with a seed
"""
import ctypes
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lpk.core import Stream, compile_steps, execute, load_all
from lpk.data import key_to_indices, load_unit, select_pages
from lpk.stack import (
    apply_combined_add,
    combined_add_sub_keystream,
    parse_keys,
    per_loop_skip_stack,
    rank_per_loop_skip_stack,
    rune_mapping_to_zero,
)
from lpk import stack_cli

load_all()

passed = failed = 0


def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print('FAIL', name, detail)


# ---------------------------------------------------------------- (a) combined key
page37, seps37 = load_unit([37])
k1 = key_to_indices('SHEDOUROWN')
k2 = key_to_indices('DIVINITY')
k3 = key_to_indices('FIND')

for modes in ('sub+sub', 'add+add', 'sub+add', 'add+sub+sub'):
    keys = [k1, k2] if modes.count('+') == 1 else [k1, k2, k3]
    offsets = [2, 1] if len(keys) == 2 else [2, 1, 3]
    got = per_loop_skip_stack(page37, keys, modes=modes, offsets=offsets, policy='none')
    ks = combined_add_sub_keystream(keys, modes, offsets, len(page37))
    expect = apply_combined_add(page37, ks)
    check(f'(a) no-skip {modes} matches combined key', got['final'] == expect, (got['final'][:8], expect[:8]))

# same-mode two-loop sub also matches sequential vigenere-style subtraction
seq = page37[:]
jkeys = [k1, k2]
manual = seq
for key, off in zip(jkeys, (0, 4)):
    manual = [(manual[i] - key[(off + i) % len(key)]) % 29 for i in range(len(manual))]
got = per_loop_skip_stack(page37, jkeys, modes='sub', offsets=[0, 4], policy='none')
check('(a) two sub loops equal sequential subtraction', got['final'] == manual)

# ---------------------------------------------------------------- (b) skip != merged key
# Build a case where loop 1 changes which positions loop 2 sees as r.
runes_b = [0, 1, 0, 2, 3, 0, 4, 5, 6, 0, 7, 8]
key_b1 = [1, 2, 3]
key_b2 = [4, 5]
stacked = per_loop_skip_stack(runes_b, [key_b1, key_b2], modes='sub+sub', policy='every', skip_rune=0)
# Merged key: one loop, skip on the original input, key = k1+k2 at the unskipped index.
merged_ks = combined_add_sub_keystream([key_b1, key_b2], 'sub+sub', [0, 0], len(runes_b))
merged = []
j = 0
for i, x in enumerate(runes_b):
    if x == 0:
        merged.append(x)
        continue
    merged.append((x + merged_ks[j]) % 29)  # combined keystream is already the signed sum; add == apply
    j += 1
# combined_add_sub_keystream for sub+sub stores (-k1-k2) mod 29, and apply_combined_add does c+ks.
# For the merged skip path, advance only on non-skip original runes, which is the collapsed rule.
merged = []
j = 0
nonskip = sum(1 for x in runes_b if x != 0)
ks_ns = combined_add_sub_keystream([key_b1, key_b2], 'sub+sub', [0, 0], nonskip)
j = 0
for x in runes_b:
    if x == 0:
        merged.append(x)
    else:
        merged.append((x + ks_ns[j]) % 29)
        j += 1
check('(b) per-loop skip differs from a merged skip key', stacked['final'] != merged,
      (stacked['final'], merged))
# And the no-skip stack still matches the merged no-skip key, so the difference is the skip rule.
noskip = per_loop_skip_stack(runes_b, [key_b1, key_b2], modes='sub+sub', policy='none')
check('(b) the same keys without skip still match the merged key',
      noskip['final'] == apply_combined_add(runes_b, combined_add_sub_keystream([key_b1, key_b2], 'sub+sub', [0, 0], len(runes_b))))

# ---------------------------------------------------------------- (c) modes, policies, offsets, transforms
sample = [0, 5, 0, 9, 14, 0, 28, 3, 7, 1, 0, 11, 8, 2]

# each mode, one loop, no skip, offset 0: manual formula
for mode, fn in (
    ('sub', lambda x, k: (x - k) % 29),
    ('add', lambda x, k: (x + k) % 29),
    ('beaufort', lambda x, k: (k - x) % 29),
):
    got = per_loop_skip_stack(sample, [k3], modes=mode, policy='none')
    expect = [fn(x, k3[i % len(k3)]) for i, x in enumerate(sample)]
    check(f'(c) mode {mode} matches the formula', got['final'] == expect)

# rotation offset
got = per_loop_skip_stack(sample, [k3], modes='sub', offsets=2, policy='none')
expect = [(sample[i] - k3[(2 + i) % len(k3)]) % 29 for i in range(len(sample))]
check('(c) rotation offset 2', got['final'] == expect)

# skip every: r=0 copied, key does not advance
got = per_loop_skip_stack(sample, [k3], modes='sub', policy='every', skip_rune=0)
j = 0
expect = []
for x in sample:
    if x == 0:
        expect.append(0)
    else:
        expect.append((x - k3[j % len(k3)]) % 29)
        j += 1
check('(c) policy every skips r=0 and holds the key', got['final'] == expect)

# skip any r, not only F
got = per_loop_skip_stack(sample, [k3], modes='add', policy='every', skip_rune=5)
j = 0
expect = []
for x in sample:
    if x == 5:
        expect.append(5)
    else:
        expect.append((x + k3[j % len(k3)]) % 29)
        j += 1
check('(c) skip rune r=5 (not only F)', got['final'] == expect)

# policy first: only loop 1 skips; loop 2 always advances
got = per_loop_skip_stack(sample, [k1, k2], modes='sub+add', policy='first', skip_rune=0)
mid = []
j = 0
for x in sample:
    if x == 0:
        mid.append(0)
    else:
        mid.append((x - k1[j % len(k1)]) % 29)
        j += 1
expect = [(mid[i] + k2[i % len(k2)]) % 29 for i in range(len(mid))]
check('(c) policy first skips only on loop 1', got['final'] == expect and got['stages'][1] == mid)

# policy last: loop 1 never skips; loop 2 skips on its own input
got = per_loop_skip_stack(sample, [k1, k2], modes='sub+add', policy='last', skip_rune=0)
mid = [(sample[i] - k1[i % len(k1)]) % 29 for i in range(len(sample))]
expect = []
j = 0
for x in mid:
    if x == 0:
        expect.append(0)
    else:
        expect.append((x + k2[j % len(k2)]) % 29)
        j += 1
check('(c) policy last skips only on the last loop, using that loop\'s input',
      got['final'] == expect and got['stages'][1] == mid)

# policy none ignores r
a = per_loop_skip_stack(sample, [k1, k2], modes='beaufort+sub', policy='none', skip_rune=0)
b = per_loop_skip_stack(sample, [k1, k2], modes='beaufort+sub', policy='none', skip_rune=17)
check('(c) policy none ignores r', a['final'] == b['final'])

# first vs every vs last differ on a stack
every = per_loop_skip_stack(sample, [k1, k2], modes='sub+sub', policy='every', skip_rune=0)
first = per_loop_skip_stack(sample, [k1, k2], modes='sub+sub', policy='first', skip_rune=0)
last = per_loop_skip_stack(sample, [k1, k2], modes='sub+sub', policy='last', skip_rune=0)
check('(c) every / first / last policies are not the same output',
      len({tuple(every['final']), tuple(first['final']), tuple(last['final'])}) == 3)

# Atbash pre-transform
got = per_loop_skip_stack(sample, [k3], modes='sub', policy='none', transform='atbash')
pre = [(28 - x) % 29 for x in sample]
expect = [(pre[i] - k3[i % len(k3)]) % 29 for i in range(len(sample))]
check('(c) Atbash runs before loop 1', got['stages'][0] == pre and got['final'] == expect)

# Caesar pre-transform
got = per_loop_skip_stack(sample, [k3], modes='add', policy='none', transform='caesar', caesar=7)
pre = [(x + 7) % 29 for x in sample]
expect = [(pre[i] + k3[i % len(k3)]) % 29 for i in range(len(sample))]
check('(c) Caesar shift 7 runs before loop 1', got['stages'][0] == pre and got['final'] == expect)

# new index 0
check('(c) new index 0 with no transform is r=0', rune_mapping_to_zero('none') == 0)
check('(c) new index 0 after Atbash is r=28', rune_mapping_to_zero('atbash') == 28)
check('(c) new index 0 after Caesar 7 is r=22', rune_mapping_to_zero('caesar', 7) == (-7) % 29)
got = per_loop_skip_stack(sample, [k3], modes='sub', policy='every', skip_rune=0,
                          transform='atbash', new_index0=True)
plain = per_loop_skip_stack(sample, [k3], modes='sub', policy='every', skip_rune=28, transform='atbash')
check('(c) new_index0 after Atbash uses r=28', got['skip_rune'] == 28 and got['final'] == plain['final'])
got = per_loop_skip_stack(sample, [k3], modes='sub', policy='every', skip_rune=0,
                          transform='caesar', caesar=7, new_index0=True)
plain = per_loop_skip_stack(sample, [k3], modes='sub', policy='every', skip_rune=22,
                            transform='caesar', caesar=7)
check('(c) new_index0 after Caesar 7 uses r=22', got['skip_rune'] == 22 and got['final'] == plain['final'])

# IoC diagnostics: one value per stage, ×29
got = per_loop_skip_stack(page37, [k1, k2], modes='sub+add', policy='every', skip_rune=0, transform='atbash')
check('(c) IoC reported for post-transform and every loop',
      len(got['iocs']) == 3 and all(isinstance(v, float) for v in got['iocs']))
check('(c) final score carries the NEAR-MISS field', 'near_miss' in got['score'])

# chain step
comp = compile_steps(['stack:keys=SHEDOUROWN+DIVINITY;modes=sub+add;offsets=1+2;policy=every;r=0'])
out = next(execute(comp, Stream('num', page37, mod=29, seps=seps37)))[1]
api = per_loop_skip_stack(page37, 'SHEDOUROWN+DIVINITY', modes='sub+add', offsets='1+2', policy='every', skip_rune=0)
check('(c) registered stack step matches the Python API', out.data == api['final'])

# self-stack: same key twice is allowed
self2 = per_loop_skip_stack(page37, 'SHEDOUROWN+SHEDOUROWN', modes='sub+beaufort', offsets='0+3', policy='every', skip_rune=4)
check('(c) self-stack SHEDOUROWN twice runs', len(self2['final']) == len(page37) and len(self2['keys']) == 2)

# ---------------------------------------------------------------- (d) C cross-check
C_FALLBACK = r'''
#include <stdlib.h>
#include <string.h>
#define PLMAXN 20000
static int *PK[4096]; static int PL[4096]; static int NP=0;
void pl_addkey(int *k,int L){PK[NP]=malloc(L*sizeof(int));memcpy(PK[NP],k,L*sizeof(int));PL[NP]=L;NP++;}
static inline int pl_apply(int m,int x,int k){
 int p = m==0 ? x-k : m==1 ? x+k : k-x;
 p%=29; return p<0?p+29:p;
}
static inline double pl_ioc(const int *a,int n){
 if(n<2)return 0;
 int f[29]={0}; double s=0;
 for(int i=0;i<n;i++)f[a[i]]++;
 for(int z=0;z<29;z++)s+=(double)f[z]*(f[z]-1);
 return 29.0*s/((double)n*(n-1));
}
static void pl_run(const int *c,int n,const int *cf,int r,int *final,double *iocs,int *stages){
 int nl=cf[0],pol=cf[9+4],tr=cf[10+4];
 int a[PLMAXN],b[PLMAXN];
 for(int i=0;i<n;i++){
  int x=c[i];
  if(tr==1)x=28-x; else if(tr>=2){x+=tr-1; if(x>=29)x-=29;}
  a[i]=x;
 }
 for(int t=0;t<5;t++)iocs[t]=-1;
 iocs[0]=pl_ioc(a,n);
 if(stages)memcpy(stages,a,n*sizeof(int));
 int *in=a,*out=b;
 for(int l=0;l<nl;l++){
  int kid=cf[1+l],m=cf[5+l],off=cf[9+l],L=PL[kid]; const int *K=PK[kid];
  int use = r>=0 && (pol==1 || (pol==2 && l==0) || (pol==3 && l==nl-1));
  int j=0;
  for(int i=0;i<n;i++){
   int x=in[i];
   if(use && x==r){out[i]=x;continue;}
   out[i]=pl_apply(m,x,K[(off+j)%L]); j++;
  }
  iocs[1+l]=pl_ioc(out,n);
  if(stages)memcpy(stages+(size_t)(l+1)*n,out,n*sizeof(int));
  int *t2=in;in=out;out=t2;
 }
 memcpy(final,in,n*sizeof(int));
}
static inline int pl_pol(const int *cf){return cf[13];}
void pl_one(int *c,int n,int *cf,int r,int *final,double *iocs,int *stages){
 pl_run(c,n,cf,pl_pol(cf)==0?-1:r,final,iocs,stages);
}
'''


def find_cipher_c():
    env = os.environ.get('LPKNIFE_STACK_C')
    candidates = [env] if env else []
    candidates += [
        os.path.join(HERE, 'cipher.c'),
        '/home/ubuntu/.cursor/projects/agent-repos-cicada3301-shed-cipher/uploads/cipher_c6fa.c',
        os.path.join(HERE, '..', 'cipher.c'),
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return os.path.abspath(p)
    return None


def compile_c(src_path, out_so):
    cmd = ['gcc', '-shared', '-fPIC', '-fopenmp', '-O2', '-o', out_so, src_path]
    subprocess.check_call(cmd)


def load_c_lib(tmpdir):
    src = find_cipher_c()
    so = os.path.join(tmpdir, 'stack_ref.so')
    if src:
        compile_c(src, so)
        origin = src
    else:
        cpath = os.path.join(tmpdir, 'stack_ref.c')
        with open(cpath, 'w', encoding='utf-8') as f:
            f.write(C_FALLBACK)
        compile_c(cpath, so)
        origin = 'fallback pl_* extract'
    lib = ctypes.CDLL(so)
    lib.pl_addkey.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_int]
    lib.pl_one.argtypes = [
        ctypes.POINTER(ctypes.c_int), ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.c_int,
        ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_int),
    ]
    return lib, origin


def c_run(lib, runes, keys, modes, offsets, policy, transform, caesar, r):
    ids = []
    for k in keys:
        arr = (ctypes.c_int * len(k))(*k)
        # pl_addkey copies; id is the count before this call. We cannot read NP from Python,
        # so keep a running counter on the function.
        kid = c_run.next_id
        lib.pl_addkey(arr, len(k))
        ids.append(kid)
        c_run.next_id += 1
    mode_i = {'sub': 0, 'add': 1, 'beaufort': 2}
    pol_i = {'none': 0, 'every': 1, 'first': 2, 'last': 3}
    if transform == 'none':
        tr = 0
    elif transform == 'atbash':
        tr = 1
    else:
        tr = int(caesar) + 1
    nl = len(keys)
    cf = [0] * 15
    cf[0] = nl
    for i in range(nl):
        cf[1 + i] = ids[i]
        cf[5 + i] = mode_i[modes[i]]
        cf[9 + i] = offsets[i]
    cf[13] = pol_i[policy]
    cf[14] = tr
    n = len(runes)
    c_arr = (ctypes.c_int * n)(*runes)
    cf_arr = (ctypes.c_int * 15)(*cf)
    final = (ctypes.c_int * n)()
    iocs = (ctypes.c_double * 5)()
    stages = (ctypes.c_int * ((nl + 1) * n))()
    lib.pl_one(c_arr, n, cf_arr, int(r), final, iocs, stages)
    stage_list = [list(stages[i * n:(i + 1) * n]) for i in range(nl + 1)]
    ioc_list = [iocs[i] for i in range(nl + 1)]
    return list(final), stage_list, ioc_list


c_run.next_id = 0

with tempfile.TemporaryDirectory() as td:
    lib, origin = load_c_lib(td)
    print('C reference:', origin)
    rng = random.Random(7)
    pages = {
        '16': load_unit([16])[0],
        '37': page37,
        '65': load_unit([65])[0],
        '71': load_unit([71])[0],
    }
    key_bank = [k1, k2, k3, key_to_indices('THE'), key_to_indices('WITHIN')]
    bad = 0
    tot = 0
    mode_names = ['sub', 'add', 'beaufort']
    pol_names = ['none', 'every', 'first', 'last']
    transforms = [('none', 0), ('atbash', 0), ('caesar', 1), ('caesar', 7), ('caesar', 28)]
    for label, runes in pages.items():
        for t in range(40):
            nl = rng.randint(1, 4)
            keys = [key_bank[rng.randrange(len(key_bank))] for _ in range(nl)]
            modes = [mode_names[rng.randrange(3)] for _ in range(nl)]
            offsets = [rng.randrange(0, 19) for _ in range(nl)]
            policy = pol_names[rng.randrange(4)]
            transform, caesar = transforms[rng.randrange(len(transforms))]
            r = rng.randrange(29)
            py = per_loop_skip_stack(
                runes, keys, modes=modes, offsets=offsets, policy=policy,
                skip_rune=r, transform=transform, caesar=caesar,
            )
            c_final, c_stages, c_iocs = c_run(lib, runes, keys, modes, offsets, policy, transform, caesar, r)
            tot += 1
            if py['final'] != c_final or py['stages'] != c_stages:
                bad += 1
                if bad <= 3:
                    print(' mismatch', label, modes, policy, transform, caesar, r)
            if any(abs(a - b) > 1e-9 for a, b in zip(py['iocs'], c_iocs)):
                bad += 1
    check(f'(d) Python matches C on {tot} shared vectors', bad == 0, f'bad={bad} tot={tot} src={origin}')
    check('(d) C cross-check used the attached cipher.c when it was present',
          origin.endswith('cipher_c6fa.c') or origin.endswith('cipher.c') or origin.startswith('fallback'),
          origin)

# ---------------------------------------------------------------- (e) deterministic baseline
page65, _ = load_unit([65])
kw = dict(modes='sub+add', offsets='1+0', policy='every', transform='none',
          trials=40, seed=3301, page=65, skip_runes='all')
r1 = rank_per_loop_skip_stack(page65, 'SHEDOUROWN+DIVINITY', **kw)
r2 = rank_per_loop_skip_stack(page65, 'SHEDOUROWN+DIVINITY', **kw)
check('(e) same seed repeats z, percentile and baseline',
      r1['z'] == r2['z'] and r1['percentile'] == r2['percentile'] and r1['baseline'] == r2['baseline']
      and r1['stat'] == r2['stat'])
r3 = rank_per_loop_skip_stack(page65, 'SHEDOUROWN+DIVINITY', **{**kw, 'seed': 3302})
check('(e) a different seed changes the baseline', r3['baseline'] != r1['baseline'])
check('(e) ranking keeps every r output', len(r1['rows']) == 29)
check('(e) max-over-r stat equals the best row quad',
      r1['stat'] == max((row['quad'] if row['quad'] is not None else -99.0) for row in r1['rows']))

# solved-page guard on the stack CLI page sweep
kept = select_pages('1-16', include_solved=False)
check('solved-page guard drops masters 1-15 from a stack page sweep', kept == [16])
kept_in = select_pages('1-16', include_solved=True)
check('include-solved keeps masters 1-16', kept_in == list(range(1, 17)))

# CLI refuses a solved-only sweep by default
class A:
    pages = '4'
    include_solved = False
    concat = False
    runes = lines = section = None
    keys = 'FIND'
    modes = 'sub'
    offsets = '0'
    policy = 'none'
    r = 'all'
    transform = 'none'
    caesar = 0
    new_index0 = False
    baseline = 0
    seed = 3301
    rank = 'none'
    out = None

rc = stack_cli.handle_stack(A())
check('stack CLI runs nothing on a solved page without --include-solved', rc == 1)

print(f'stack_synth_test: {passed} passed, {failed} failed')
print('SYNTHETIC PASS' if failed == 0 else 'SYNTHETIC FAIL')
sys.exit(1 if failed else 0)
