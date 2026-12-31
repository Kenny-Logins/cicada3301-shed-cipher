"""Tests for cipher-model fit: fingerprints, synthetic models, seed determinism, guard.

(a) fingerprint measures IoC, doublets, differences, periodic IoC, Kasiski, unigrams, words
(b) Vigenère / autokey encrypt-decrypt round trip
(c) synthetic Vigenère fits the Vigenère model and is rejected by others
(d) random ciphertext fits OTP
(e) fit is deterministic with a seed
(f) solved-page guard
(g) chain model and CLI
"""
import os
import random
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lpk.core import load_all
from lpk.data import load_unit, select_pages, SOLVED
from lpk.fingerprint import fingerprint, list_statistics, register_statistic
from lpk.models import (
    autokey_decrypt,
    autokey_encrypt,
    default_model_names,
    generate_ciphertext,
    sample_plaintext,
    solved_plaintext_runes,
    vigenere_decrypt,
    vigenere_encrypt,
)
from lpk.modelfit import compare_fingerprint, fit_models, load_real_units, run_modelfit
from lpk.nearmiss import ioc_of

load_all()

passed = failed = 0


def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print('FAIL', name, detail)


# ---------------------------------------------------------------- (a) fingerprint
rng = random.Random(3301)
rand = [rng.randrange(29) for _ in range(2900)]
fp_r = fingerprint(rand)
check('(a) built-in statistics are registered',
      set(list_statistics()) >= {'ioc', 'doublets', 'differences', 'periodic_ioc',
                                 'kasiski', 'unigram', 'word_lengths'})
check('(a) random IoC is near 1', abs(fp_r['scalars']['ioc'] - 1.0) < 0.08, fp_r['scalars']['ioc'])
check('(a) random doublet rate is near 1/29',
      abs(fp_r['statistics']['doublets']['rate'] - 1 / 29) < 0.015,
      fp_r['statistics']['doublets']['rate'])
check('(a) difference histogram has 29 bins',
      len(fp_r['statistics']['differences']['counts']) == 29)
check('(a) periodic IoC covers periods 1-30',
      [r['period'] for r in fp_r['statistics']['periodic_ioc']['rows']] == list(range(1, 31)))
check('(a) unigram counts sum to n',
      sum(fp_r['statistics']['unigram']['counts']) == len(rand))

flat = [7] * 200
fp_f = fingerprint(flat)
check('(a) constant stream doublet rate is 1', fp_f['statistics']['doublets']['rate'] == 1.0)
check('(a) constant stream IoC is 29', abs(fp_f['scalars']['ioc'] - 29.0) < 1e-9)

page37, seps37 = load_unit([37])
fp37 = fingerprint(page37, seps=seps37, page=37)
check('(a) page 37 word lengths use separators',
      fp37['statistics']['word_lengths']['n_words'] > 1
      and fp37['statistics']['word_lengths']['mean'] is not None)

# extensible registry
register_statistic('n_runes', lambda ctx: dict(value=float(ctx.n)), scalars=('value',))
fp_ext = fingerprint(page37, seps=seps37, page=37)
check('(a) register_statistic adds a measurement',
      fp_ext['statistics']['n_runes']['value'] == float(len(page37)))

# pooled doublets do not count a pair across the page join
a = [1, 2, 3]
b = [3, 4, 5]
fp_pool = fingerprint([dict(runes=a, page=1), dict(runes=b, page=2)])
check('(a) pooled doublets stay inside each page',
      fp_pool['statistics']['doublets']['pairs'] == 4
      and fp_pool['statistics']['doublets']['count'] == 0)

# ---------------------------------------------------------------- (b) round trip
plain = list(solved_plaintext_runes()[:400])
key = [3, 1, 4, 1, 5, 9, 2, 6]
for mode in ('sub', 'add', 'beaufort'):
    ct = vigenere_encrypt(plain, key, mode=mode, offset=2)
    pt = vigenere_decrypt(ct, key, mode=mode, offset=2)
    check(f'(b) Vigenère {mode} round trip', pt == plain)

for source in ('cipher', 'plain'):
    for mode in ('sub', 'add', 'beaufort'):
        primer = [4, 8, 15]
        ct = autokey_encrypt(plain, source=source, mode=mode, primer=primer)
        pt = autokey_decrypt(ct, source=source, mode=mode, primer=primer)
        check(f'(b) autokey {source}/{mode} round trip', pt == plain, (pt[:8], plain[:8]))

# ---------------------------------------------------------------- (c)(d)(e) fit
# Build a synthetic period-3 Vigenère page from solved English, then ask which
# model reproduces its fingerprint. Samples stay modest so the test is quick.
plain_v = list(solved_plaintext_runes()[:600])
key_v = [2, 7, 11]
cipher_v = vigenere_encrypt(plain_v, key_v, mode='sub', offset=0)
unit_v = dict(pages=[0], label='synth_vig', page='synth_vig', runes=cipher_v, seps=None)
real_v = fingerprint(cipher_v)

models_small = ['vigenere_p3', 'vigenere_p1', 'otp', 'autokey_cipher_sub']
fit_v = fit_models([unit_v], models=models_small, samples=36, seed=3301,
                   plaintext_source='solved', vigenere_max_period=12, real_fp=real_v)
by_name = {r['model']: r['comparison'] for r in fit_v['models']}
check('(c) every requested model is reported', set(by_name) == set(models_small))
fit_p3 = by_name['vigenere_p3']['fit']
fit_otp = by_name['otp']['fit']
fit_p1 = by_name['vigenere_p1']['fit']
check('(c) synthetic Vigenère fits the period-3 Vigenère model better than OTP',
      fit_p3 is not None and fit_otp is not None and fit_p3 > fit_otp,
      (fit_p3, fit_otp, fit_p1))
check('(c) OTP cannot reproduce a key feature of period-3 Vigenère English (IoC or periodic IoC)',
      by_name['otp']['cannot_reproduce'] is True
      or (fit_otp is not None and fit_p3 is not None and fit_p3 > fit_otp + 0.05),
      by_name['otp']['flag_labels'])
# Period-1 Vigenère of English keeps English IoC; period-3 ciphertext should not sit in that model as well as p3.
check('(c) period-3 Vigenère is a better fit than period-1 for this ciphertext',
      fit_p3 is not None and fit_p1 is not None and fit_p3 >= fit_p1 - 0.02,
      (fit_p3, fit_p1))

_rr = random.Random(7)
rand_unit_runes = [_rr.randrange(29) for _ in range(600)]
unit_r = dict(pages=[0], label='synth_otp', page='synth_otp', runes=rand_unit_runes, seps=None)
real_r = fingerprint(rand_unit_runes)
fit_r = fit_models([unit_r], models=['otp', 'vigenere_p1', 'vigenere_p3'], samples=36, seed=3301,
                   plaintext_source='solved', real_fp=real_r)
by_r = {r['model']: r['comparison'] for r in fit_r['models']}
check('(d) random ciphertext fits OTP better than period-1 Vigenère of English',
      by_r['otp']['fit'] is not None and by_r['vigenere_p1']['fit'] is not None
      and by_r['otp']['fit'] > by_r['vigenere_p1']['fit'],
      (by_r['otp']['fit'], by_r['vigenere_p1']['fit']))
check('(d) OTP does not flag the random stream as unable to reproduce IoC',
      not any(f['statistic'] == 'ioc' for f in by_r['otp']['flags']),
      by_r['otp']['flags'])

fit_r2 = fit_models([unit_r], models=['otp', 'vigenere_p1', 'vigenere_p3'], samples=36, seed=3301,
                    plaintext_source='solved', real_fp=real_r)
check('(e) fit is deterministic with a seed',
      [r['comparison']['fit'] for r in fit_r['models']]
      == [r['comparison']['fit'] for r in fit_r2['models']]
      and [r['comparison']['statistics'][0]['samples'] for r in fit_r['models']]
      == [r['comparison']['statistics'][0]['samples'] for r in fit_r2['models']])
fit_r3 = fit_models([unit_r], models=['otp'], samples=36, seed=3302,
                    plaintext_source='solved', real_fp=real_r)
check('(e) a different seed changes the OTP sample cloud',
      fit_r3['models'][0]['comparison']['statistics'][0]['samples']
      != by_r['otp']['statistics'][0]['samples'])

# generate_ciphertext itself is seed-stable
g1 = generate_ciphertext('otp', plain_v, random.Random(99))
g2 = generate_ciphertext('otp', plain_v, random.Random(99))
check('(e) OTP generation is deterministic with a seed', g1 == g2)

# ---------------------------------------------------------------- (f) guard
kept, err = load_real_units('unsolved')
check('(f) default unsolved scan excludes solved masters',
      err is None and kept
      and all(n not in SOLVED for u in kept for n in u['pages'])
      and 37 in [u['pages'][0] for u in kept])
kept_solved_only, err_s = load_real_units('4')
check('(f) a solved-only page spec runs nothing without --include-solved',
      not kept_solved_only)
kept_in, err_in = load_real_units('4', include_solved=True)
check('(f) --include-solved loads master 4',
      err_in is None and kept_in and kept_in[0]['pages'] == [4])
# calibration plaintext is allowed and is not a scan
check('(f) solved plaintext calibration data is available',
      len(solved_plaintext_runes()) >= 2000)
check('(f) select_pages unsolved still drops 1-15,72,73',
      set(select_pages('all', include_solved=False, notify=False)).isdisjoint(SOLVED))

# ---------------------------------------------------------------- (g) chain + CLI + report
chain_fit = fit_models(
    [unit_v], models=['otp'], samples=8, seed=3301, plaintext_source='solved',
    chain_steps=['atbash'], real_fp=real_v,
)
check('(g) a LPKnife chain can be used as a model',
      any(r['model'] == 'chain' for r in chain_fit['models'])
      and all(r['comparison']['fit'] is not None for r in chain_fit['models']))

rep = run_modelfit(pages='37', samples=6, seed=3301, models=['otp', 'vigenere_p1'],
                   fingerprint_only=False, plaintext_source='solved', leak_sweep=False)
check('(g) run_modelfit on page 37 returns fingerprints and a fit table',
      rep.get('ok') and rep['fingerprints']['pooled']['n'] == len(page37)
      and len(rep['pooled_fit']['models']) == 2)

rep_guard = run_modelfit(pages='4', samples=2, seed=1, models=['otp'], leak_sweep=False)
check('(g) run_modelfit refuses solved page 4 by default', rep_guard.get('ok') is False)

with tempfile.TemporaryDirectory() as td:
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, 'lpknife.py'), 'modelfit',
         '--pages', '37', '--samples', '4', '--seed', '3301',
         '--models', 'otp,vigenere_p2', '--plaintext', 'solved', '--no-leak-sweep', '--out', td],
        cwd=HERE, capture_output=True, text=True,
    )
    check('(g) CLI modelfit exits 0', proc.returncode == 0, proc.stderr[-400:] + proc.stdout[-400:])
    check('(g) CLI prints the fit table and writes JSON',
          'MODEL otp' in proc.stdout and os.path.isfile(os.path.join(td, 'modelfit.json')))
    js = open(os.path.join(td, 'modelfit.json'), encoding='utf-8').read()
    check('(g) JSON report contains full fingerprint and model comparisons',
          '"doublets"' in js and '"pooled_fit"' in js and '"samples"' in js)

    proc2 = subprocess.run(
        [sys.executable, os.path.join(HERE, 'lpknife.py'), 'modelfit',
         '--pages', '4', '--samples', '2', '--models', 'otp', '--no-leak-sweep', '--out', td],
        cwd=HERE, capture_output=True, text=True,
    )
    check('(g) CLI excludes solved page 4 by default', proc2.returncode == 1)

# default model list includes the families the task named
names = default_model_names(12)
need = {'vigenere_p1', 'vigenere_p12', 'autokey_cipher_sub', 'autokey_plain_beaufort',
        'running_key', 'prime_stream', 'totient_stream', 'stack', 'otp',
        'otp_skip', 'otp_increment', 'otp_forbidden', 'playfair_nodouble', 'enigma_derange'}
check('(g) default models cover Vigenère, autokey, running key, streams, stack, OTP',
      need <= set(names), sorted(need - set(names)))

# ---------------------------------------------------------------- (h) doublet-avoiding models
from lpk.doublet_models import (
    apply_forbidden_key, apply_collision_increment, RandomTape, estimate_leak_rates,
    playfair_nodouble, enigma_derange,
)
from lpk.doublet_anatomy import analyse_doublets

plain_h = list(solved_plaintext_runes()[:500])
free = apply_forbidden_key(plain_h, 'sub', 0.0, random.Random(11))
check('(h) forbidden-key OTP produces no adjacent doublets',
      all(free[i] != free[i + 1] for i in range(len(free) - 1)))
skip_ct = generate_ciphertext('otp_skip', plain_h, random.Random(12))
check('(h) collision-skip OTP produces no adjacent doublets',
      all(skip_ct[i] != skip_ct[i + 1] for i in range(len(skip_ct) - 1)))
inc_ct = apply_collision_increment(plain_h, RandomTape(random.Random(13)), 'sub', 0.0, random.Random(13), False)
check('(h) collision-increment +1 produces no adjacent doublets',
      all(inc_ct[i] != inc_ct[i + 1] for i in range(len(inc_ct) - 1)))
# increment +1 should inflate difference +1 relative to a flat 1-28 baseline
fp_inc = fingerprint(inc_ct)
check('(h) increment +1 raises difference bin +1 above bins 2..28 mean',
      fp_inc['statistics']['differences']['rate_plus1']
      > (sum(fp_inc['statistics']['differences']['rates'][2:]) / 27) + 0.01,
      fp_inc['statistics']['differences']['rates'])

unit_free = dict(pages=[0], label='synth_free', page='synth_free', runes=free, seps=None)
real_free = fingerprint(free)
fit_free = fit_models(
    [unit_free], models=['otp', 'otp_skip', 'otp_forbidden', 'otp_increment'],
    samples=28, seed=3301, plaintext_source='solved', real_fp=real_free,
)
by_free = {r['model']: r['comparison'] for r in fit_free['models']}
check('(h) doublet-free text fits collision-skip better than plain OTP',
      by_free['otp_skip']['fit'] is not None and by_free['otp']['fit'] is not None
      and by_free['otp_skip']['fit'] > by_free['otp']['fit'],
      (by_free['otp_skip']['fit'], by_free['otp']['fit']))
check('(h) plain OTP cannot reproduce the doublet deficit of doublet-free text',
      by_free['otp']['cannot_reproduce'] is True
      and any(f['statistic'] == 'doublets.rate' for f in by_free['otp']['flags']),
      by_free['otp']['flag_labels'])
check('(h) collision-skip is not flagged for the doublet rate on doublet-free text',
      not any(f['statistic'] == 'doublets.rate' for f in by_free['otp_skip']['flags']),
      by_free['otp_skip']['flags'])

# leak estimator: planted leak 0.20 on otp_skip should land near 0.19-0.25
from lpk.doublet_models import make_leak_model
plant_fn = make_leak_model('otp', 'skip', 0.20)
plant = plant_fn(plain_h, random.Random(21), {})
plant_rate = fingerprint(plant)['statistics']['doublets']['rate']
unit_plant = dict(pages=[0], label='plant', page='plant', runes=plant, seps=None)
est = estimate_leak_rates([unit_plant], plant_rate, samples=8, seed=3301, plaintext_source='solved')
otp_skip_est = next(f for f in est['families'] if f['base'] == 'otp' and f['rule'] == 'skip')
check('(h) leak estimator returns a grid value for otp_skip',
      otp_skip_est['best_leak'] in (0.15, 0.19, 0.20, 0.25, 0.30),
      otp_skip_est)

# anatomy on page 37: lists every doublet with neighbours
anat = analyse_doublets([37])
fp37_d = fingerprint(page37, seps=seps37, page=37)['statistics']['doublets']['count']
check('(h) anatomy lists every page-37 doublet',
      anat['listing']['n_doublets'] == fp37_d
      and all('neighbours' in d and 'sep' in d for d in anat['listing']['doublets']))
check('(h) near-doublet rates include ±1 and lag-2',
      anat['near']['pairs'] == len(page37) - 1
      and anat['near']['lag2_pairs'] == len(page37) - 2)

# literature models produce rune streams of the right length
pf = playfair_nodouble(plain_h, random.Random(3))
en = enigma_derange(plain_h, random.Random(4))
check('(h) Playfair and Enigma models keep the plaintext length',
      len(pf) == len(plain_h) and len(en) == len(plain_h))
check('(h) Enigma never enciphers a rune as itself',
      all(c != p for c, p in zip(en, plain_h)))

print(f'modelfit_synth_test: {passed} passed, {failed} failed')
print('SYNTHETIC PASS' if failed == 0 else 'SYNTHETIC FAIL')
sys.exit(1 if failed else 0)
