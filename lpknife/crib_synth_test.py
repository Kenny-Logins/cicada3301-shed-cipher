"""Tests for crib dragging, key forensics, and the sequence identifier.

(a) sequence identifier finds primes, Fibonacci, φ(p), π digits, OEIS A000040
(b) crib drag recovers a φ(prime) key from a synthetic encrypted page
(c) same recovery on solved-page plaintext/ciphertext used as test data (opt-in)
(d) solved-page guard on crib --pages
(e) z-score ranking does not prefer long cribs just for length
(f) CLI crib / seqid and the crib_drag chain step
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lpk.core import Stream, compile_steps, execute, load_all
from lpk.crib import (
    DEFAULT_CRIBS, apply_keystream, crib_drag_pages, crib_to_indices, drag_crib,
    encrypt_keystream, recover_known_key, structure_stats,
)
from lpk.data import key_to_indices, load_unit, select_pages
from lpk.seqid import identify, identify_mod_fast, parse_sequence
from lpk.steps_key import _primes

load_all()

passed = failed = 0


def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print('FAIL', name, detail)


# ---------------------------------------------------------------- (a) seqid
r = identify([2, 3, 5, 7, 11, 13, 17, 19], mod=29, max_hits=20)
ids = {h['id'] for h in r['all_matches'] if h['kind'] == 'exact'}
check('seqid primes exact hits primes / A000040 / gp_primes',
      {'primes', 'A000040', 'gp_primes'} <= ids, ids)

r = identify('0 1 1 2 3 5 8 13 21', mod=29, max_hits=10)
check('seqid Fibonacci', any(h['id'] == 'fibonacci' and h['kind'] == 'exact' for h in r['all_matches']))

r = identify([2, 1, 3, 4, 7, 11, 18], mod=29, max_hits=10)
check('seqid Lucas', any(h['id'] == 'lucas' and h['kind'] == 'exact' for h in r['all_matches']))

phi_p = [p - 1 for p in _primes(10)]
r = identify(phi_p, mod=29, max_hits=10)
check('seqid φ(p) / primes-1',
      any(h['id'] in ('totient_prime', 'prime_minus_1') and h['kind'] == 'exact' for h in r['all_matches']))

r = identify([3, 1, 4, 1, 5, 9, 2, 6, 5, 3], mod=None, max_hits=8)
check('seqid π digits', any(h['id'] == 'pi_digits' and h['kind'] == 'exact' for h in r['all_matches']))

r = identify([1, 4, 9, 16, 25, 36], mod=None, max_hits=8)
check('seqid squares with offset 1',
      any(h['id'] == 'squares' and h['kind'] == 'exact' and h['offset'] == 1 for h in r['all_matches']))

key_mod = [(p - 1) % 29 for p in _primes(12)]
hits = identify_mod_fast(key_mod, 29, max_hits=8)
check('seqid mod 29 recovers φ(p) key',
      any(h['id'] in ('totient_prime', 'prime_minus_1') and h['matched'] == len(key_mod) for h in hits),
      hits[:3])

r = identify(parse_sequence('2,3,5,7,11'), mod=29, max_hits=5)
check('seqid parses comma lists', r['query'] == [2, 3, 5, 7, 11])

# ---------------------------------------------------------------- (b) synthetic φ(prime) key
plain = key_to_indices('AWARNINGWELCOMEPILGRIMINSTARDIVINITYTHEPRIMESTOTIENTKOANPARABLE')
ks = [(p - 1) % 29 for p in _primes(len(plain) + 8)]
cipher = encrypt_keystream(plain, ks, mode='sub', fskip='none')
hit = recover_known_key(plain, cipher, 'PILGRIM', mode='sub')
pidx, _ = crib_to_indices('PILGRIM')
pos = next(i for i in range(len(plain) - len(pidx) + 1) if plain[i:i + len(pidx)] == pidx)
expect = ks[pos:pos + len(pidx)]
check('synthetic φ(prime) encrypt/decrypt round trip',
      apply_keystream(cipher, ks, mode='sub') == plain)
check('synthetic crib drag recovers φ(prime) key segment', hit['key'] == expect, (hit['key'], expect))
st = structure_stats(hit['key'])
check('synthetic recovered key identified as prime_minus_1 / totient_prime',
      st['seq']['id'] in ('prime_minus_1', 'totient_prime') and st['seq']['frac'] == 1.0, st['seq'])

# F-skip synthetic
plain_f = key_to_indices('FINDTHEPRIMESTOTIENT')
# Constant key 1: keyed sub-encrypt never turns a non-F rune into F, so F positions stay aligned.
ks_f = [1] * (len(plain_f) + 2)
cipher_f = encrypt_keystream(plain_f, ks_f, mode='sub', fskip='all', skip_rune=0, skip_on='plain')
hit_f = recover_known_key(plain_f, cipher_f, 'PRIMES', mode='sub', fskip='all', skip_rune=0, skip_on='plain')
check('synthetic F-skip drag recovers a non-empty key', len(hit_f['key']) >= 4, hit_f)
check('synthetic F-skip decrypt returns plaintext',
      apply_keystream(cipher_f, ks_f, mode='sub', fskip='all', skip_on='cipher') == plain_f)

# modes add / beaufort
for mode in ('add', 'beaufort'):
    ciph = encrypt_keystream(plain, ks, mode=mode)
    h = recover_known_key(plain, ciph, 'WELCOME', mode=mode)
    pidx, _ = crib_to_indices('WELCOME')
    pos = next(i for i in range(len(plain) - len(pidx) + 1) if plain[i:i + len(pidx)] == pidx)
    window = ciph[pos:pos + len(pidx)]
    dec = apply_keystream(window, h['key'], mode=mode)
    check(f'synthetic {mode} recovered key decrypts WELCOME', dec == pidx, (dec, pidx, h['key']))

# ---------------------------------------------------------------- (c) solved pages as test data (opt-in)
# Page 4 is unencrypted plaintext: dragging WISDOM in sub mode yields a zero key.
vals4, seps4 = load_unit([4], include_solved=True)
plain4 = vals4
hit4 = recover_known_key(plain4, plain4, 'WISDOM', mode='sub')
check('solved page 4 (plaintext) crib WISDOM recovers the zero key',
      hit4['key'] == [0] * len(hit4['key']) and len(hit4['key']) >= 5, hit4['key'])

# Pages 2-3: decrypt with the known DIVINITY solve, re-encrypt, drag WELCOME.
vals23, seps23 = load_unit([2, 3], include_solved=True)
start = Stream('num', vals23, mod=29, seps=seps23)
plain23 = next(execute(compile_steps(['vigenere:key=DIVINITY;op=sub;fskip=beam;beam=60']), start))[1].data
div = key_to_indices('DIVINITY')
ks23 = [div[i % len(div)] for i in range(len(plain23))]
cipher23 = encrypt_keystream(plain23, ks23, mode='sub', fskip='none')
hit23 = recover_known_key(plain23, cipher23, 'WELCOME', mode='sub', fskip='none')
check('solved pages 2-3 test data: WELCOME drag recovers DIVINITY',
      hit23['key'] == div[:len(hit23['key'])], hit23['key'])
pidx, _ = crib_to_indices('WELCOME')
check('solved pages 2-3 recovered key decrypts WELCOME',
      apply_keystream(cipher23[:len(pidx)], hit23['key'], mode='sub') == pidx)

# Page 72: prime-1 keystream, opt-in load, re-encrypt, drag PILGRIM.
vals72, seps72 = load_unit([72], include_solved=True)
start = Stream('num', vals72, mod=29, seps=seps72)
plain72 = next(execute(compile_steps(['stream:source=prime_minus_1;op=sub;fskip=beam;beam=60']), start))[1].data
ks72 = [(p - 1) % 29 for p in _primes(len(plain72) + 4)][:len(plain72)]
cipher72 = encrypt_keystream(plain72, ks72, mode='sub', fskip='none')
# PILGRIM appears in the page 72 plaintext
try:
    hit72 = recover_known_key(plain72, cipher72, 'PILGRIM', mode='sub', fskip='none')
    st72 = structure_stats(hit72['key'])
    pidx, _ = crib_to_indices('PILGRIM')
    pos = next(i for i in range(len(plain72) - len(pidx) + 1) if list(plain72[i:i + len(pidx)]) == pidx)
    check('solved page 72 test data: PILGRIM drag recovers the prime-1 key segment',
          hit72['key'] == ks72[pos:pos + len(pidx)], (hit72['key'], ks72[pos:pos + len(pidx)]))
    check('solved page 72 recovered key is identified as prime-1 / totient_prime',
          st72['seq']['id'] in ('prime_minus_1', 'totient_prime') and st72['seq']['frac'] == 1.0, st72['seq'])
    check('solved page 72 recovered key decrypts PILGRIM',
          apply_keystream(cipher72[pos:pos + len(pidx)], hit72['key'], mode='sub') == pidx)
except ValueError as e:
    check('solved page 72 PILGRIM present and recoverable', False, e)

# Guard: default select_pages excludes solved; crib_drag_pages uses that path.
kept = select_pages('72,73,37', include_solved=False, notify=False)
check('solved-page guard keeps 37 and drops 72,73', kept == [37], kept)
res_guard = crib_drag_pages('72,37', cribs='THE', modes='sub', include_solved=False, baseline_trials=20)
check('crib drag without opt-in does not scan solved page 72',
      all(u['label'] != '72' for u in res_guard['units']) and any(u['label'] == '37' for u in res_guard['units']),
      res_guard['units'])
res_opt = crib_drag_pages('4', cribs='WISDOM', modes='sub', include_solved=True, baseline_trials=20)
check('crib drag with include_solved scans page 4',
      res_opt['n_units'] == 1 and res_opt['units'][0]['label'] == '4', res_opt['units'])

# ---------------------------------------------------------------- (e) length-normalised ranking
short_key = [(p - 1) % 29 for p in _primes(8)]
long_rand = [(i * 7 + 3) % 29 for i in range(16)]  # structured AP, still a control
# Compare a structured short key against a random-looking long key via page drag z.
plain_s = key_to_indices('WELCOMEPILGRIMXXXX')  # XXXX may fail parse
# Use a synthetic page: first 8 runes encrypted with totient, rest with random-looking key
plain_s = key_to_indices('WELCOMEPILGRIMABCDE')
ks_s = [(p - 1) % 29 for p in _primes(8)] + [((i * 11) + 5) % 29 for i in range(len(plain_s))]
cipher_s = encrypt_keystream(plain_s, ks_s[:len(plain_s)], mode='sub')
res_s = crib_drag_pages(
    '37', cribs='WELCOME,CIRCUMFERENCE', modes='sub', include_solved=False, baseline_trials=80, seed=3301,
)
# Ranking field exists and is not raw length
check('ranking uses surprise_z, not crib length',
      all('surprise_z' in r for r in res_s['ranked']) and res_s['ranked'][0]['surprise_z'] >= res_s['ranked'][-1]['surprise_z'])
# A length-7 totient key should beat a length-7 random key on seq_frac z when scored with the same baseline
from lpk.crib import get_baseline, score_forensics
base7 = get_baseline(7, trials=120, seed=3301)
z_struct = score_forensics(structure_stats(short_key[:7]), base7)['surprise_z']
rand7 = [1, 8, 3, 14, 0, 22, 9]
z_rand = score_forensics(structure_stats(rand7), base7)['surprise_z']
check('structured length-7 totient key has higher surprise_z than a random length-7 key',
      z_struct > z_rand, (z_struct, z_rand, structure_stats(short_key[:7])['seq']))

# Default crib list contains the required phrases
need = {'A WARNING', 'WELCOME', 'PILGRIM', 'INSTAR', 'DIVINITY', 'CIRCUMFERENCE',
        'PRIMES', 'TOTIENT', 'KOAN', 'PARABLE', 'EMERGE', 'SACRED', 'WISDOM', 'THE'}
check('default crib list includes the required phrases', need <= set(DEFAULT_CRIBS), DEFAULT_CRIBS)

# Word align / phrase options run
recs_word = drag_crib(vals4, 'WISDOM', mode='sub', seps=seps4, align='word')
recs_any = drag_crib(vals4, 'WISDOM', mode='sub', seps=seps4, align='any')
check('align=word yields a subset of align=any',
      {r['pos'] for r in recs_word} <= {r['pos'] for r in recs_any} and len(recs_any) >= len(recs_word))

# User crib
recs_user = drag_crib(vals4, 'KOAN', mode='sub')
check('user-supplied crib KOAN slides', len(recs_user) > 0)

# ---------------------------------------------------------------- (f) CLI and chain step
cli = [sys.executable, os.path.join(HERE, 'lpknife.py')]
p = subprocess.run(cli + ['seqid', '2', '3', '5', '7', '11', '13'], capture_output=True, text=True)
check('CLI seqid exits 0 and names primes', p.returncode == 0 and 'primes' in p.stdout, p.stdout[-400:] + p.stderr)

p = subprocess.run(cli + ['crib', '--pages', '72', '--crib', 'THE', '--baseline', '20'],
                   capture_output=True, text=True)
check('CLI crib --pages 72 without opt-in excludes the solved page',
      p.returncode != 0 and 'excluded solved' in (p.stderr + p.stdout).lower(),
      p.stdout + p.stderr)

p = subprocess.run(cli + ['crib', '--pages', '4', '--crib', 'WISDOM', '--modes', 'sub',
                          '--include-solved', '--baseline', '30', '--top', '3'],
                   capture_output=True, text=True)
check('CLI crib --include-solved on page 4 prints raw key output',
      p.returncode == 0 and 'key indices:' in p.stdout and 'WISDOM' in p.stdout, p.stdout[-500:] + p.stderr)

# chain step fans placements
vals37, seps37 = load_unit([37])
comp = compile_steps(['crib_drag:crib=THE;mode=sub;pos=0'])
outs = list(execute(comp, Stream('num', vals37, mod=29, seps=seps37, page=37)))
# GP parses THE as TH + E (two runes).
check('chain step crib_drag emits the derived key at pos 0',
      len(outs) == 1 and len(outs[0][1].data) == len(key_to_indices('THE')),
      outs[0][1].data if outs else None)

print(f'{passed} passed, {failed} failed')
print('SYNTHETIC PASS' if failed == 0 else 'SYNTHETIC FAIL')
sys.exit(0 if failed == 0 else 1)
