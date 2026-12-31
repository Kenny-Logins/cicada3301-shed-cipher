#!/usr/bin/env python3
"""Near-miss counts, chance expectation, and the running-key report.

(a) the scan count equals a brute-force count on a constructed multi-hit case
(b) the null expected-count estimate is close to the empirical rate on random data
(c) a planted running-key plaintext is readable; a planted near-miss is counted
    and a constructed high-rate case is labelled above chance
(d) the solved-page guard still holds
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lpk.core import Stream, load_all
from lpk.data import load_unit, select_pages
from lpk.nearmiss import (
    GARBLED_QUAD, MIN_LEN, SHORT_PAGE_QUAD, is_quad_pass, is_readable, is_readable_quad,
    readable_quad_threshold, short_quad_threshold,
)
from lpk.core import compile_steps, execute
from lpk.nearmiss_stats import (
    compare_counts, conditional_binomial_upper, empty_counts, expectation_row, tally_flags,
)
from lpk.runkey import (
    brute_near_miss_count,
    encrypt_running_key,
    estimate_null_near_misses,
    scan_near_misses,
    sweep_pages,
)
from lpk.runkey_lib import load_key
from lpk.score import score
from lpk import runkey_cli

load_all()

passed = failed = 0


def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
        print('PASS', name)
    else:
        failed += 1
        print('FAIL', name, detail)


# ---------------------------------------------------------------- (a) count
plain = list(load_key('lp_solved'))[:180]
rev = list(reversed(plain))
zero_key = [0] * (len(rev) + 12)
seps = [''] * len(rev)
scan = scan_near_misses(rev, seps, zero_key, modes=['sub'], skips=['none'],
                        stride=1, max_offsets=12, top=0, page=[37])
brute = brute_near_miss_count(rev, seps, zero_key, modes=['sub'], skips=['none'],
                              stride=1, max_offsets=12, page=[37])
check('(a) constructed reverse-English sweep flags more than one near-miss',
      scan['near_miss'] > 1, f"scan={scan['near_miss']}")
check('(a) scan count equals brute-force flagged outputs',
      scan['near_miss'] == brute['near_miss'] and scan['n'] == brute['n']
      and scan['polyalphabetic'] == brute['polyalphabetic']
      and scan['other'] == brute['other'],
      f"scan={scan} brute={brute}")
check('(a) top=0 keeps every flagged decrypt',
      scan['hits_kept'] == scan['near_miss'] and all(h.get('text') for h in scan['hits']))
scan20 = scan_near_misses(rev, seps, zero_key, modes=['sub'], skips=['none'],
                          stride=1, max_offsets=12, top=20, page=[37])
check('(a) default-style top keeps more than one near-miss when several exist',
      scan20['hits_kept'] == min(20, scan['near_miss']) and scan20['hits_kept'] > 1)

# tally helper matches the same flags
flags = []
for off in range(12):
    sc = score(Stream('num', rev, mod=29))
    flags.append(dict(near_miss=sc.get('near_miss'),
                      hint_kind=(sc.get('near_miss_info') or {}).get('hint_kind'),
                      readable=bool(sc.get('readable')),
                      quad_pass=bool(sc.get('quad_pass'))))
tallied = tally_flags(flags, n_outputs=12)
check('(a) tally_flags counts every flagged row',
      tallied['near_miss'] == sum(1 for f in flags if f['near_miss']))

# ---------------------------------------------------------------- (b) expected count
import numpy as np
rng = np.random.default_rng(3301)
# Empirical rate on random length-66 streams, where near-misses are common enough to measure.
emp_n = 3000
emp_hits = 0
for _ in range(emp_n):
    seq = rng.integers(0, 29, size=66).tolist()
    sc = score(Stream('num', seq, mod=29))
    if sc.get('near_miss'):
        emp_hits += 1
emp_rate = emp_hits / emp_n
rand_cipher = rng.integers(0, 29, size=66).tolist()
rand_key = rng.integers(0, 29, size=400).tolist()
null = estimate_null_near_misses(
    rand_cipher, [rand_key], modes=['sub'], skips=['none'], stride=1,
    n_nulls=2500, seed=3301, page=[51], seps=[''] * 66,
    min_null_hits=0,
)
null_rate = (null['near_miss'] / null['n']) if null['n'] else None
check('(b) null sample size is the requested number of decrypts',
      null['n'] == 2500, f"n={null['n']}")
check('(b) quad_pass is the old quad-only gate',
      is_quad_pass(-6.20) and is_quad_pass(-5.97)
      and not is_quad_pass(-6.21) and not is_quad_pass(None)
      and is_readable_quad(-6.20) and not is_readable_quad(-6.21))
check('(b) readable needs English-like IoC once length allows',
      is_readable(-5.97, n=66, ioc=1.78, alphabet='gp29')
      and not is_readable(-5.97, n=66, ioc=1.04, alphabet='gp29')
      and not is_readable(-6.21, n=66, ioc=1.78, alphabet='gp29'))
check('(b) length 50-99 also needs quad >= -6.10',
      readable_quad_threshold(66) == SHORT_PAGE_QUAD
      and readable_quad_threshold(100) == GARBLED_QUAD
      and not is_readable(-6.1424, n=66, ioc=1.4872, alphabet='gp29')
      and is_readable(-6.05, n=66, ioc=1.78, alphabet='gp29')
      and is_readable(-6.15, n=100, ioc=1.78, alphabet='gp29')
      and not is_readable(-6.15, n=66, ioc=1.78, alphabet='gp29'))
check('(b) short texts use the length-aware quad threshold',
      short_quad_threshold(30, 'gp29') > GARBLED_QUAD
      and is_readable(short_quad_threshold(30, 'gp29'), n=30, alphabet='gp29')
      and not is_readable(GARBLED_QUAD, n=30, alphabet='gp29'))
p65, s65 = load_unit([65])
k65 = load_key('kjv_genesis')
scan65 = scan_near_misses(p65, s65, k65, modes=['sub', 'add', 'beaufort'],
                          skips=['none', 'f'], stride=1, top=1, page=[65])
# Spot-check the known readable decrypt and the full readable count.
from lpk.core import Stream as _Stream
from lpk.score import score as _score
from lpk.runkey import decrypt_running_key as _dec
plain65 = _dec(p65, k65, 69301, 'sub', None)
sc65 = _score(_Stream('num', plain65, mod=29, seps=s65, tag='rune', page=65))
check('(b) page 65 offset 69301 is quad_pass but not readable',
      is_quad_pass(sc65.get('quad')) and sc65.get('near_miss') is False
      and sc65.get('quad') is not None and abs(sc65.get('quad') + 5.97) < 0.02
      and sc65.get('ioc') is not None and abs(sc65.get('ioc') - 1.04) < 0.02
      and sc65.get('readable') is False and sc65.get('quad_pass') is True,
      f"quad={sc65.get('quad')} ioc={sc65.get('ioc')} readable={sc65.get('readable')}")
check('(b) page 65 x kjv_genesis still scores every offset; readable is the shared rule',
      scan65['n'] == 848976 and scan65['readable'] == len(scan65.get('readable_hits') or [])
      and scan65['quad_pass'] >= scan65['readable'],
      f"readable={scan65['readable']} quad_pass={scan65.get('quad_pass')} n={scan65['n']}")
# Solved-page plaintext fixture. include_solved is used only inside this test.
p4, s4 = load_unit([4], include_solved=True)
sc4 = _score(_Stream('num', p4, mod=29, seps=s4, tag='rune', page=4))
check('(b) solved page 4 plaintext is readable',
      sc4.get('readable') is True and sc4.get('near_miss') is False
      and sc4.get('quad_pass') is True,
      f"quad={sc4.get('quad')} ioc={sc4.get('ioc')} readable={sc4.get('readable')}")
plain140802 = _dec(p65, k65, 140802, 'beaufort', None)
sc140802 = _score(_Stream('num', plain140802, mod=29, seps=s65, tag='rune', page=65))
info140802 = sc140802.get('near_miss_info') or {}
check('(b) page 65 beaufort offset 140802 is not readable',
      sc140802.get('readable') is False and sc140802.get('quad_pass') is True
      and sc140802.get('quad') is not None and abs(sc140802['quad'] + 6.1424) < 0.001
      and sc140802.get('ioc') is not None and abs(sc140802['ioc'] - 1.4872) < 0.001,
      f"quad={sc140802.get('quad')} ioc={sc140802.get('ioc')} readable={sc140802.get('readable')} "
      f"zE={info140802.get('z_english')} zR={info140802.get('z_random')}")
check('(b) page 65 x kjv_genesis readable count is 0 under the short-page quad floor',
      scan65['readable'] == 0 and scan65['quad_pass'] == 48,
      f"readable={scan65['readable']} quad_pass={scan65.get('quad_pass')}")

solved_recipes = (
    ([1], ['atbash']),
    ([2, 3], ['vigenere:key=DIVINITY;op=sub;fskip=beam;beam=60']),
    ([4], []),
    ([5, 6, 7, 8], ['atbash', 'shift:b=3']),
    ([9, 10, 11, 12], []),
    ([13, 14], ['vigenere:key=FIRFUMFERENFE;op=sub;fskip=beam;beam=60']),
    ([15], []),
    ([72], ['stream:source=prime_minus_1;op=sub;fskip=beam;beam=60']),
    ([73], []),
)
solved_runes = []
solved_ok = True
for pages, steps in solved_recipes:
    vals, seps = load_unit(pages, include_solved=True)
    start = _Stream('num', vals, mod=29, seps=seps)
    out = start if not steps else next(execute(compile_steps(steps), start))[1]
    sc = _score(out)
    solved_runes.extend(out.data)
    if not sc.get('readable'):
        solved_ok = False
check('(b) every solved page stays readable', solved_ok and len(solved_runes) == 2977,
      f"runes={len(solved_runes)} ok={solved_ok}")
fail_windows = 0
n_windows = 0
for i in range(0, len(solved_runes) - 66 + 1, 5):
    n_windows += 1
    scw = _score(_Stream('num', solved_runes[i:i + 66], mod=29))
    if not scw.get('readable'):
        fail_windows += 1
check('(b) 16 of 583 solved 66-rune windows fail the readable rule',
      n_windows == 583 and fail_windows == 16,
      f"windows={n_windows} fail={fail_windows}")
check('(b) expected-count estimate is close to the empirical random rate',
      null_rate is not None and emp_rate > 0
      and abs(null_rate - emp_rate) < 0.01,
      f"null_rate={null_rate} emp_rate={emp_rate} emp_hits={emp_hits}")
# Analytic Poisson helper: 0 observed is never an upper-tail surprise.
row0 = expectation_row(0, 1000, 10, 1000, n_tests=1)
check('(b) zero observed count is consistent with chance',
      row0['verdict'] == 'consistent with chance' and row0['p_poisson'] == 1.0
      and row0['p_decision'] == 1.0)
row_hi = expectation_row(80, 1000, 10, 1000, n_tests=1)
check('(b) a large excess over a known 1% rate is above chance',
      row_hi['verdict'] == 'above chance' and row_hi['expected'] == 10.0
      and row_hi['ratio'] == 8.0)

# ---------------------------------------------------------------- (c) planted running key
plain = list(load_key('lp_solved'))[:200]
key = list(load_key('liber_al'))
offset = 41
cipher = encrypt_running_key(plain, key, offset=offset, mode='sub', skip=None)
scan_p = scan_near_misses(cipher, [''] * len(plain), key, modes=['sub'], skips=['none'],
                          stride=1, max_offsets=None, top=20, page=[37])
# The true decrypt is readable English, so it is not a near-miss.
true_sc = score(Stream('num', plain, mod=29))
check('(c) planted running-key plaintext is readable',
      true_sc.get('readable') is True and true_sc.get('near_miss') is False
      and true_sc.get('quad') is not None and true_sc['quad'] >= GARBLED_QUAD)
check('(c) planted sweep reports at least one readable decrypt',
      scan_p['readable'] >= 1, f"readable={scan_p['readable']}")

rev_plain = list(reversed(plain))
rev_cipher = encrypt_running_key(rev_plain, key, offset=offset, mode='sub', skip=None)
scan_r = scan_near_misses(rev_cipher, [''] * len(rev_plain), key, modes=['sub'],
                          skips=['none'], stride=1, top=0, page=[37])
hit_offsets = {h['offset'] for h in scan_r['hits']}
check('(c) planted reverse-English running key counts the true offset as a near-miss',
      offset in hit_offsets and scan_r['near_miss'] >= 1,
      f"near_miss={scan_r['near_miss']} offsets={sorted(hit_offsets)[:12]}")

# High observed count versus shuffled-ciphertext nulls.
# A key whose period equals the page length recovers the same reverse-English
# near-miss at every period. Shuffling the ciphertext breaks that alignment.
import numpy as np
import tempfile
rng = np.random.default_rng(3301)
block = rng.integers(0, 29, size=len(rev)).tolist()
period_key = block * 16
period_cipher = encrypt_running_key(rev, period_key, offset=0, mode='sub')
td = tempfile.TemporaryDirectory()
key_path = os.path.join(td.name, 'period_key.txt')
# Path keys are transliterated from letters. Write GP indices through a latin map.
from lpk.score import LAT
open(key_path, 'w').write(''.join(LAT[v] for v in period_key))
units = [dict(pages=[37], label='37', vals=period_cipher, seps=[''] * len(period_cipher))]
result = sweep_pages(
    units, texts=key_path, modes=['sub'], skips=['none'], stride=1,
    baseline=0, seed=3301, max_offsets=len(rev) * 12, top=1, workers=1,
    near_miss_top=20, near_miss_nulls=4000, near_miss_min_null_hits=0,
)
pair = result['pages'][0]['texts'][0]
exp = (pair.get('near_miss_expectation') or {}).get('near_miss') or {}
check('(c) constructed periodic near-miss sweep is labelled above chance',
      pair['near_miss_scan']['near_miss'] >= 10
      and exp.get('verdict') == 'above chance',
      f"scan={pair['near_miss_scan']['near_miss']} exp={exp}")
check('(c) report rows include observed, expected, ratio and p-value',
      result['near_miss_rows'] and 'expectation' in result['near_miss_rows'][0]
      and result['near_miss_rows'][0]['expectation']['near_miss'].get('null_n') == 4000)
check('(c) the all-row expected count is the sum of the variant expected counts',
      result['near_miss_rows'][0]['mode'] == 'all'
      and abs(
          (result['near_miss_rows'][0]['expectation']['near_miss'].get('expected') or 0)
          - sum((r['expectation']['near_miss'].get('expected') or 0)
                for r in result['near_miss_rows'] if r.get('mode') != 'all')
      ) < 1e-9)
check('(c) Bonferroni family size is every report row, including the all row',
      result['near_miss_n_tests'] == len(result['near_miss_rows'])
      and result['near_miss_rows'][0]['expectation']['near_miss'].get('n_tests')
      == result['near_miss_n_tests'],
      f"n_tests={result.get('near_miss_n_tests')} rows={len(result['near_miss_rows'])}")
check('(c) the all-row test is the per-variant bootstrap, not a pooled binomial',
      (result['near_miss_rows'][0]['expectation']['near_miss'].get('test') or '').startswith('parametric bootstrap')
      and result['near_miss_rows'][0]['expectation']['near_miss'].get('p_raw') is not None
      and result['near_miss_rows'][0]['expectation']['near_miss'].get('p_corrected') is not None)
td.cleanup()

# readable planted case through sweep_pages as well
plain_units = [dict(pages=[37], label='37', vals=cipher, seps=[''] * len(cipher))]
planted = sweep_pages(
    plain_units, texts='liber_al', modes=['sub'], skips=['none'], stride=1,
    baseline=0, seed=3301, max_offsets=80, top=1, workers=1,
    near_miss_top=5, near_miss_nulls=64,
)
best = planted['pages'][0]['texts'][0]['best']
check('(c) sweep_pages recovers a readable planted decrypt',
      best and best.get('readable') is True and best.get('offset') == offset,
      f"best={None if not best else {k: best.get(k) for k in ('offset', 'quad', 'near_miss', 'readable')}}")

# Adaptive null sampling: keep going until the minimum hit count, deterministically.
low_cipher = list(load_key('lp_solved'))[:180]
low_key = list(load_key('liber_al'))
a1 = estimate_null_near_misses(
    low_cipher, [low_key], modes=['sub'], skips=['none'],
    n_nulls=64, seed=3301, page=[37], seps=[''] * len(low_cipher),
    min_null_hits=8, nulls_max=20000, batch=64,
)
a2 = estimate_null_near_misses(
    low_cipher, [low_key], modes=['sub'], skips=['none'],
    n_nulls=64, seed=3301, page=[37], seps=[''] * len(low_cipher),
    min_null_hits=8, nulls_max=20000, batch=64,
)
check('(b) adaptive null sampling is deterministic for a fixed seed',
      a1['n'] == a2['n'] and a1['near_miss'] == a2['near_miss'] and a1['n'] >= 64,
      f"a1={a1} a2={a2}")
check('(b) one-variant null sample is stored under that mode/skip',
      (a1.get('variants') or {}).get('sub|none', {}).get('n') == a1['n'])
# Two variants must not share one null rate.
two = estimate_null_near_misses(
    low_cipher, [low_key], modes=['sub'], skips=['none', 'f'],
    n_nulls=64, seed=3301, page=[37], seps=[''] * len(low_cipher),
    min_null_hits=0, nulls_max=64, batch=32,
)
v_none = (two.get('variants') or {}).get('sub|none') or {}
v_f = (two.get('variants') or {}).get('sub|0') or {}
check('(b) each (mode, skip) variant gets its own null sample',
      v_none.get('n') == 64 and v_f.get('n') == 64 and two.get('n') == 128,
      f"none={v_none} f={v_f} total={two.get('n')}")
check('(b) adaptive null sampling stops at the minimum hit count or the cap',
      (a1['near_miss'] >= 8 and not a1['cap_reached'] and a1['n'] >= 64)
      or (a1['cap_reached'] and a1['n'] == 20000),
      f"a1={a1}")
cap = estimate_null_near_misses(
    low_cipher, [low_key], modes=['sub'], skips=['none'],
    n_nulls=32, seed=3301, page=[37], seps=[''] * len(low_cipher),
    min_null_hits=10**6, nulls_max=96, batch=32,
)
check('(b) adaptive null sampling stops at the cap and records cap_reached',
      cap['n'] == 96 and cap['cap_reached'] is True and cap['near_miss'] < 10**6,
      f"cap={cap}")
check('(b) conditional binomial upper tail is 1 when nothing was observed',
      conditional_binomial_upper(0, 1000, 5, 1000) == 1.0)
check('(b) conditional binomial flags a large observed excess',
      conditional_binomial_upper(80, 1000, 10, 1000) < 0.05)

# ---------------------------------------------------------------- (d) solved-page guard
kept = select_pages('1-16', include_solved=False)
check('(d) solved-page guard drops masters 1-15 from a page sweep', kept == [16])
kept_in = select_pages('1-16', include_solved=True)
check('(d) include-solved keeps masters 1-16', kept_in == list(range(1, 17)))


class RK:
    pages = '4'
    include_solved = False
    concat = False
    continue_key = False
    runes = lines = section = None
    texts = 'liber_al'
    text = None
    modes = 'sub'
    skip = 'none'
    stride = 1
    max_offsets = 2
    baseline = 0
    seed = 3301
    top = 1
    near_miss_top = 20
    near_miss_nulls = 8
    workers = 1
    list_texts = False
    out = None
    rank = 'none'


rc = runkey_cli.handle_runkey(RK())
check('(d) runkey CLI runs nothing on a solved page without --include-solved', rc == 1)

print(f'nearmiss_count_synth_test: {passed} passed, {failed} failed')
print('SYNTHETIC PASS' if failed == 0 else 'SYNTHETIC FAIL')
sys.exit(1 if failed else 0)
