"""Tests for unknown-key hill climbing / simulated annealing search.

(a) encrypt/decrypt round trips for every key space
(b) Vigenere L=7 recovery from synthetic English
(c) monoalphabetic substitution recovery from ~300 runes
(d) columnar transposition L=6 recovery
(e) seeded runs are deterministic
(f) solved-page guard on page search
(g) CLI search subcommand and profile
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lpk.core import Stream, compile_steps, execute, load_all
from lpk.data import LAT2IDX, load_unit, select_pages
from lpk.search import search_pages, search_runes, search_with_null
from lpk.search_score import latin_text, quadgram_fast
from lpk.search_spaces import make_space
from lpk.stack import per_loop_skip_stack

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


def english_runes(n):
    """Synthetic English mapped onto Gematria Primus (V=U, K=C, ...)."""
    para = (
        "WHENINTHECOURSEOFHUMANEVENTSITBECOMESNECESSARYFORONEPEOPLETODISSOLVE"
        "THEPOLITICALBANDSWHICHHAVECONNECTEDTHEMWITHANOTHERANDTOASSUMEAMONGTHE"
        "POWERSOFTHEEARTHTHESEPARATEANDEQUALSTATIONTOWHICHTHELAWSOFNATUREAND"
        "OFNATURESGODENTITLETHEMADECENTRESPECTTOTHEOPINIONSOFMANKINDREQUIRESTHAT"
        "THEYSHOULDDECLARETHECAUSESWHICHIMPELTHEMTOTHESEPARATIONWEHOLDTHESETRUTHS"
        "TOBESELFEVIDENTTHATALLMENARECREATEDEQUALTHATTHEYAREENDOWEDBYTHEIRCREATOR"
        "WITHCERTAINUNALIENABLERIGHTSTHATAMONGTHESEARELIFELIBERTYANDTHEPURSUITOFHAPPINESS"
    )
    letters = ''.join(ch for ch in para if 'A' <= ch <= 'Z')
    if len(letters) < n:
        letters = (letters * ((n // len(letters)) + 1))
    return [LAT2IDX[ch] for ch in letters[:n]]


def gp_plain(n):
    """Known solved-page plaintext, used only as synthetic test data."""
    vals = []
    for p in (4, 9, 10, 11, 12, 15, 73):
        v, _ = load_unit([p], include_solved=True)
        vals.extend(v)
        if len(vals) >= n:
            break
    return vals[:n]


# ---------------------------------------------------------------- (a) round trips
plain = gp_plain(240)
rng_spaces = [
    ('vigenere', dict(length=7, mode='sub')),
    ('vigenere', dict(length=7, mode='add')),
    ('vigenere', dict(length=5, mode='beaufort')),
    ('substitution', {}),
    ('columnar', dict(length=6)),
    ('sub_trans', dict(length=6)),
    ('autokey', dict(length=5, mode='sub', source='cipher')),
    ('autokey', dict(length=4, mode='beaufort', source='plain')),
    ('stack', dict(length=3, loops=1, mode='sub', policy='none')),
    ('stack', dict(length=3, loops=2, mode='sub+add', policy='none')),
]
import random
rng = random.Random(11)
for name, kw in rng_spaces:
    sp = make_space(name, **kw)
    key = sp.random_key(rng)
    ct = sp.encrypt(plain, key)
    back = sp.decrypt(ct, key)
    check(f'(a) {name} {kw} round trip', back == plain, (back[:8], plain[:8]))

# autokey decrypt matches the lpknife step
from lpk.data import LAT
primer = [1, 2, 3, 4, 5]
word = ''.join(LAT[i] for i in primer)
sp = make_space('autokey', length=5, mode='sub', source='cipher')
ct = sp.encrypt(plain, ('sub', tuple(primer)))
s = Stream('num', ct, mod=29)
out = next(execute(compile_steps([f'autokey:source=cipher;op=sub;primer={word}']), s))[1]
check('(a) autokey decrypt matches lpknife step', list(out.data) == plain)

# columnar decrypt matches the lpknife step
sp = make_space('columnar', length=6)
key = (2, 0, 5, 1, 4, 3)
ct = sp.encrypt(plain, key)
s = Stream('num', ct, mod=29)
out = next(execute(compile_steps(['columnar:cols=6;mode=undo;key=2-0-5-1-4-3']), s))[1]
check('(a) columnar decrypt matches lpknife step', list(out.data) == plain)

# stack decrypt matches the public stack API
keys = [[1, 2, 3], [4, 5, 6]]
st = per_loop_skip_stack(plain, keys, modes='sub+add', offsets=[0, 1], policy='none')
sp = make_space('stack', length=3, loops=2, mode='sub+add', policy='none', offsets='0+1')
stack_key = (((1, 2, 3), (4, 5, 6)), 0)
got = sp.decrypt(plain, stack_key)
check('(a) stack space decrypt matches per_loop_skip_stack', got == st['final'], (got[:8], st['final'][:8]))
ct = sp.encrypt(st['final'], stack_key)
check('(a) stack encrypt inverts decrypt', ct == plain)

# ---------------------------------------------------------------- (b) Vigenere L=7
text = gp_plain(300)
sp = make_space('vigenere', length=7, mode='sub')
import numpy as np
from lpk.data import key_to_indices
vig_key = ('sub', np.array(key_to_indices('DIVINIT'), dtype=np.int64))
ct = sp.encrypt(text, vig_key)
res = search_runes(ct, space='vigenere', length=7, mode='sub', method='hc',
                   restarts=12, iters=2500, seed=3301, top_k=5, workers=1)
got = res['top'][0]['plain'] if res['top'] else []
check('(b) Vigenere L=7 recovers plaintext', list(got) == list(text),
      (latin_text(got)[:60], latin_text(text)[:60], res.get('best_key')))
check('(b) Vigenere L=7 recovers key DIVINIT',
      res['top'] and 'DIUINIT' in (res['top'][0]['key_text'] or ''),
      res.get('best_key'))

res_sa = search_runes(ct, space='vigenere', length=7, mode='sub', method='sa',
                      restarts=8, iters=3000, seed=3301, top_k=3, workers=1,
                      t0=0.3, tmin=0.005)
check('(b) Vigenere L=7 annealing recovers plaintext',
      res_sa['top'] and list(res_sa['top'][0]['plain']) == list(text),
      res_sa.get('best_key'))

# ---------------------------------------------------------------- (c) substitution ~300
text = english_runes(300)
sp = make_space('substitution')
sub_key = sp.random_key(random.Random(7))
ct = sp.encrypt(text, sub_key)
res = search_runes(ct, space='substitution', method='sa', restarts=20, iters=8000,
                   seed=3301, top_k=8, workers=4, word_weight=0.001, t0=0.1, tmin=0.002)
# Exact rune recovery can fail on symbols that appear once or twice: the
# first-letter quadgram scorer does not uniquely pin rare mappings. Count a
# recovery when some top-K plaintext matches every position whose ciphertext
# symbol appears at least 3 times, and at least 98% of all runes.
obs_strong = [i for i, c in enumerate(ct) if ct.count(c) >= 3]


def subst_recovered(rows, plain, strong_idx):
    for row in rows:
        got = row['plain']
        if list(got) == list(plain):
            return True, 0, True
        strong_ok = all(got[i] == plain[i] for i in strong_idx)
        ham = sum(a != b for a, b in zip(got, plain))
        if strong_ok and ham <= max(6, int(0.02 * len(plain))):
            return True, ham, False
    best = min((sum(a != b for a, b in zip(r['plain'], plain)) for r in rows), default=len(plain))
    return False, best, False


ok, ham, exact = subst_recovered(res['top'], text, obs_strong)
check('(c) substitution ~300 recovers frequent-symbol plaintext', ok,
      dict(ham=ham, exact=exact, best=latin_text(res['top'][0]['plain'])[:80] if res['top'] else None,
           true=latin_text(text)[:80]))
check('(c) substitution search returns full plaintext',
      res['top'] and len(res['top'][0]['text'] or '') >= 300,
      None if not res['top'] else len(res['top'][0]['text'] or ''))
check('(c) substitution result carries IoC / near-miss fields',
      res['top'] and 'near_miss' in res['top'][0] and res['top'][0].get('ioc') is not None)

# ---------------------------------------------------------------- (d) columnar L=6
text = gp_plain(300)
sp = make_space('columnar', length=6)
col_key = (2, 0, 5, 1, 4, 3)
ct = sp.encrypt(text, col_key)
res = search_runes(ct, space='columnar', length=6, method='hc',
                   restarts=12, iters=800, seed=3301, top_k=5, workers=1)
got = res['top'][0]['plain'] if res['top'] else []
check('(d) columnar L=6 recovers plaintext', list(got) == list(text),
      (latin_text(got)[:60], res.get('best_key')))
check('(d) columnar L=6 recovers key order',
      res['top'] and tuple(res['top'][0]['key']) == col_key,
      None if not res['top'] else res['top'][0]['key'])

# ---------------------------------------------------------------- (e) seeded determinism
text = gp_plain(180)
sp = make_space('vigenere', length=5, mode='sub')
key = sp.random_key(random.Random(3))
ct = sp.encrypt(text, key)
a = search_runes(ct, space='vigenere', length=5, mode='sub', method='sa',
                 restarts=6, iters=400, seed=3301, top_k=3, workers=1, t0=0.25, tmin=0.01)
b = search_runes(ct, space='vigenere', length=5, mode='sub', method='sa',
                 restarts=6, iters=400, seed=3301, top_k=3, workers=1, t0=0.25, tmin=0.01)
check('(e) seeded hill/anneal runs are deterministic',
      a['best_key'] == b['best_key'] and a['best_fitness'] == b['best_fitness']
      and a['best_text'] == b['best_text'] and a['evals'] == b['evals'],
      (a.get('best_key'), b.get('best_key'), a.get('best_fitness'), b.get('best_fitness')))
c = search_runes(ct, space='vigenere', length=5, mode='sub', method='sa',
                 restarts=6, iters=400, seed=3301, top_k=3, workers=2, t0=0.25, tmin=0.01)
check('(e) multiprocessing keeps the same seeded result',
      c['best_key'] == a['best_key'] and c['best_text'] == a['best_text'],
      (a.get('best_key'), c.get('best_key')))
d = search_runes(ct, space='vigenere', length=5, mode='sub', method='sa',
                 restarts=6, iters=400, seed=3302, top_k=3, workers=1, t0=0.25, tmin=0.01)
check('(e) a different seed is allowed to differ or match; run still returns a key',
      d['best_key'] is not None and d['evals'] > 0)

null = search_with_null(ct, space='vigenere', length=5, mode='sub', method='hc',
                        restarts=4, iters=200, seed=3301, top_k=2, workers=1, nulls=3)
check('(e) null comparison reports z and percentile',
      null.get('null') and null['null'].get('n') == 3
      and null['null'].get('z') is not None and null['null'].get('percentile') is not None,
      null.get('null'))
check('(e) null comparison keeps the real top outputs in full',
      null['top'] and null['top'][0].get('text') and len(null['top'][0]['indices']) == len(ct))

# ---------------------------------------------------------------- (f) solved-page guard
kept = select_pages('14-16')
check('(f) default guard drops solved masters 14 and 15', kept == [16], kept)
pages = search_pages(pages='1-3', space='vigenere', length=3, method='hc',
                     restarts=1, iters=5, seed=1, nulls=0, top_k=1, workers=1)
check('(f) search_pages runs nothing when every selected page is solved',
      pages['n_units'] == 0, pages['n_units'])
pages = search_pages(pages='16', space='vigenere', length=3, method='hc',
                     restarts=1, iters=8, seed=1, nulls=0, top_k=1, workers=1, progress=None)
check('(f) unsolved master 16 is searchable under the default guard',
      pages['n_units'] == 1 and pages['units'][0]['label'] == '16'
      and pages['units'][0]['top'] and pages['units'][0]['top'][0].get('text'),
      pages.get('n_units'))

# ---------------------------------------------------------------- (g) CLI
cli = [sys.executable, os.path.join(HERE, 'lpknife.py')]
r = subprocess.run(cli + ['search', '--help'], capture_output=True, text=True)
check('(g) search --help exits 0', r.returncode == 0 and 'hill climbing' in (r.stdout + r.stderr).lower(),
      r.stdout[-200:] + r.stderr[-200:])
r = subprocess.run(cli + ['search', '--list-spaces'], capture_output=True, text=True)
check('(g) --list-spaces names the key spaces',
      r.returncode == 0 and 'vigenere' in r.stdout and 'substitution' in r.stdout and 'stack' in r.stdout,
      r.stdout)
r = subprocess.run(cli + ['search', '--profile', '--space', 'vigenere', '--length', '7'],
                   capture_output=True, text=True)
check('(g) --profile reports keys/s',
      r.returncode == 0 and 'keys/s' in r.stdout, r.stdout + r.stderr)

with tempfile.TemporaryDirectory() as td:
    out = os.path.join(td, 'run')
    tlog = os.path.join(td, 'tried.json')
    r = subprocess.run(
        cli + ['search', '--pages', '16', '--space', 'vigenere', '--length', '3',
               '--restarts', '2', '--iters', '20', '--nulls', '1', '--top', '2',
               '--seed', '3301', '--workers', '1', '--quiet',
               '--out', out, '--tried-log', tlog],
        capture_output=True, text=True,
    )
    summary = os.path.join(out, 'summary.md')
    results = os.path.join(out, 'results.jsonl')
    top = os.path.join(out, 'top.json')
    check('(g) CLI search writes a run folder',
          r.returncode == 0 and os.path.isfile(summary) and os.path.isfile(results) and os.path.isfile(top),
          r.stdout[-300:] + r.stderr[-300:])
    if os.path.isfile(summary):
        body = open(summary, encoding='utf-8').read()
        check('(g) summary prints plaintext in full and a null comparison',
              'plaintext:' in body and 'null comparison' in body and 'z=' in body, body[:400])
    check('(g) CLI search writes the tried log', os.path.isfile(tlog), tlog)

r = subprocess.run(cli + ['search', '--pages', '1-3', '--space', 'vigenere', '--length', '3',
                          '--restarts', '1', '--iters', '5', '--nulls', '0', '--quiet'],
                   capture_output=True, text=True)
check('(g) CLI honours the solved-page guard',
      r.returncode == 1 and 'excluded solved' in (r.stdout + r.stderr).lower(),
      r.stdout + r.stderr)

print()
print(f'{passed} passed, {failed} failed')
if failed:
    print('SYNTHETIC FAIL')
    sys.exit(1)
print('SYNTHETIC PASS')
