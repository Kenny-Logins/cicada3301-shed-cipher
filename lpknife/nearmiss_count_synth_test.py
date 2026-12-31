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
from lpk.nearmiss import GARBLED_QUAD
from lpk.nearmiss_stats import compare_counts, empty_counts, expectation_row, tally_flags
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
                      readable=sc.get('quad') is not None and sc['quad'] >= GARBLED_QUAD))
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
)
null_rate = (null['near_miss'] / null['n']) if null['n'] else None
check('(b) null sample size is the requested number of decrypts',
      null['n'] == 2500, f"n={null['n']}")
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
      true_sc.get('quad') is not None and true_sc['quad'] >= GARBLED_QUAD
      and true_sc.get('near_miss') is False)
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
    near_miss_top=20, near_miss_nulls=4000,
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
      best and best.get('quad') is not None and best['quad'] >= GARBLED_QUAD
      and best.get('offset') == offset,
      f"best={None if not best else {k: best.get(k) for k in ('offset', 'quad', 'near_miss')}}")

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
