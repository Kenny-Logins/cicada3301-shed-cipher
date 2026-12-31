"""Tests for the running-key library, cross-page continuation, and page clustering.

(a) library texts load and transliterate
(b) synthetic page encrypted with a running key at a known offset is recovered there
(c) cross-page continuation matches encrypting the concatenation
(d) clustering separates synthetic pages made with two different keys
(e) solved-page guard on runkey/cluster page sweeps
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lpk.cluster import cluster_pages
from lpk.continue_key import (
    continue_chain,
    continue_running_pages,
    continue_stack_pages,
    encrypt_running_pages,
    join_units,
)
from lpk.core import Stream, compile_steps, execute, load_all
from lpk.data import key_to_indices, load_unit, select_pages
from lpk.runkey import (
    decrypt_running_key,
    encrypt_running_key,
    sweep_cipher,
    best_index,
    row_at,
)
from lpk.runkey_lib import list_texts, load_key, text_to_gp
from lpk import cluster_cli, runkey_cli
from lpk.stack import per_loop_skip_stack

load_all()

passed = failed = 0


def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print('FAIL', name, detail)


# ---------------------------------------------------------------- (a) library
texts = list_texts()
ids = [t['id'] for t in texts]
check('library lists curated texts',
      all(x in ids for x in (
          'emerson_self_reliance', 'blake_marriage', 'blake_songs', 'agrippa_book1',
          'liber_al', 'tao_legge', 'kjv_genesis', 'kjv_revelation',
          'coleridge_mariner', 'lp_solved')))
check('Cicada puzzle messages are not in the library',
      'cicada_2012_2014_messages' not in ids)
for tid in ids:
    key = load_key(tid)
    check(f'{tid} transliterates to a non-empty GP key', len(key) > 50, f'len={len(key)}')
    check(f'{tid} indices are 0..28', all(0 <= int(v) < 29 for v in key))

check('TH digraph transliterates to one rune', text_to_gp('THE') == key_to_indices('THE'))
check('drop-in folder discovery includes catalog files',
      os.path.isfile(os.path.join(HERE, 'runkey_texts', 'emerson_self_reliance.txt')))

# extra .txt is picked up
extra = os.path.join(HERE, 'runkey_texts', '_synth_dropin.txt')
# files starting with _ are ignored; use a normal name in a temp copy via env
td = tempfile.TemporaryDirectory()
try:
    open(os.path.join(td.name, 'catalog.json'), 'w').write('{"texts":[]}')
    open(os.path.join(td.name, 'dropin_key.txt'), 'w').write('THE QUICK OWL')
    os.environ['LPKNIFE_RUNKEY'] = td.name
    from lpk import runkey_lib
    runkey_lib.list_texts.cache_clear()
    runkey_lib.load_key.cache_clear()
    dropped = [t['id'] for t in runkey_lib.list_texts()]
    check('dropping a .txt adds a key', 'dropin_key' in dropped)
    check('drop-in text transliterates', list(runkey_lib.load_key('dropin_key')) == text_to_gp('THE QUICK OWL'))
finally:
    os.environ.pop('LPKNIFE_RUNKEY', None)
    runkey_lib.list_texts.cache_clear()
    runkey_lib.load_key.cache_clear()
    td.cleanup()

# ---------------------------------------------------------------- (b) recover known offset
# English-like synthetic plaintext so the true offset is the quadgram maximum.
plain = list(load_key('lp_solved'))[:273]
seps = [''] * len(plain)
key = list(load_key('liber_al'))
offset = 41
cipher = encrypt_running_key(plain, key, offset=offset, mode='sub', skip=None)
got = decrypt_running_key(cipher, key, offset=offset, mode='sub', skip=None)
check('running-key round trip at the known offset', got == list(plain))

sw = sweep_cipher(cipher, key, modes=['sub'], skips=['none'], stride=1)
bi = best_index(sw)
best = row_at(sw, bi)
check('sweep recovers the known offset', best['offset'] == offset, f"got {best}")
recovered = decrypt_running_key(cipher, key, best['offset'], best['mode'], best['skip'])
check('recovered offset decrypts to the synthetic plaintext', recovered == list(plain))

# F-skip recovery. Offset 32 on this 200-rune slice has no encrypt collisions
# (a non-F plaintext rune becoming ciphertext F), so skip-on-F inverts.
plain_f = list(load_key('lp_solved'))[:200]
cipher_f = encrypt_running_key(plain_f, key, offset=32, mode='sub', skip='f')
check('F-skip round trip at offset 32',
      decrypt_running_key(cipher_f, key, 32, 'sub', 'f') == list(plain_f))
swf = sweep_cipher(cipher_f, key, modes=['sub'], skips=['f'], stride=1)
bf = row_at(swf, best_index(swf))
check('F-skip sweep recovers offset 32', bf['offset'] == 32, f'got {bf}')
check('F-skip decrypt matches plaintext',
      decrypt_running_key(cipher_f, key, 32, 'sub', 'f') == list(plain_f))

# add mode
cipher_add = encrypt_running_key(plain, key, offset=9, mode='add')
check('add-mode round trip',
      decrypt_running_key(cipher_add, key, 9, 'add') == list(plain))

# chain step
start = Stream('num', cipher, mod=29, seps=seps, page=37)
out = next(execute(compile_steps([f'runkey:text=liber_al;offset={offset};op=sub;skip=none']), start))[1]
check('runkey chain step recovers the synthetic page', list(out.data) == list(plain))

# ---------------------------------------------------------------- (c) continuation = concat
p16, s16 = load_unit([16])
p17, s17 = load_unit([17])
# Use solved-style synthetic plains: take page 37 twice sliced, or the two unsolved pages as plains.
plain_units = [
    dict(pages=[16], label='16', vals=list(p16), seps=s16),
    dict(pages=[17], label='17', vals=list(p17), seps=s17),
]
enc = encrypt_running_pages(plain_units, key, offset=5, mode='sub', skip=None)
joined_plain = list(p16) + list(p17)
joined_cipher = encrypt_running_key(joined_plain, key, offset=5, mode='sub')
check('cross-page encrypt matches encrypting the concatenation',
      enc['joined_cipher'] == joined_cipher)
check('page ciphers concatenate to the joined cipher',
      enc['pages'][0]['cipher'] + enc['pages'][1]['cipher'] == joined_cipher)

cipher_units = [
    dict(pages=[16], label='16', vals=enc['pages'][0]['cipher'], seps=s16),
    dict(pages=[17], label='17', vals=enc['pages'][1]['cipher'], seps=s17),
]
dec = continue_running_pages(cipher_units, key, offset=5, mode='sub')
check('continuation decrypt recovers page 16', dec['pages'][0]['plain'] == list(p16))
check('continuation decrypt recovers page 17', dec['pages'][1]['plain'] == list(p17))
check('continuation joined decrypt matches concatenation decrypt',
      dec['joined_plain'] == decrypt_running_key(joined_cipher, key, 5, 'sub'))

# restart-per-page would fail on page 17
restart_17 = decrypt_running_key(enc['pages'][1]['cipher'], key, 5, 'sub')
check('restarting the key on page 17 does not recover the continued plaintext',
      restart_17 != list(p17))

# chain continuation
chain = continue_chain(cipher_units, [f'runkey:text=liber_al;offset=5;op=sub;skip=none'])
check('continue_chain splits length-preserving output', chain['results'][0]['split_ok'])
check('continue_chain page 16 matches', chain['results'][0]['pages'][0]['data'] == list(p16))
check('continue_chain page 17 matches', chain['results'][0]['pages'][1]['data'] == list(p17))

# stack continuation vs concatenated stack
stack_plain_units = plain_units
# encrypt each page independently with restart, then show continue decrypt of concat
# Build ciphertext by running the inverse stack on the concatenation.
from lpk.stack import apply_mode, parse_keys
# For policy none, stack sub decrypt is p = c - k. Encrypt c = p + k on the join.
keys = 'DIVINITY'
joined_vals, _ = join_units(stack_plain_units)
# Make cipher by adding the repeating key along the join
k = parse_keys(keys)[0]
joined_c = [(joined_vals['vals'][i] + k[i % len(k)]) % 29 for i in range(len(joined_vals['vals']))]
c16 = joined_c[:len(p16)]
c17 = joined_c[len(p16):]
stack_units = [
    dict(pages=[16], label='16', vals=c16, seps=s16),
    dict(pages=[17], label='17', vals=c17, seps=s17),
]
cont = continue_stack_pages(stack_units, keys, modes='sub', offsets=0, policy='none')
check('stack continuation recovers page 16', cont['pages'][0]['final'] == list(p16))
check('stack continuation recovers page 17', cont['pages'][1]['final'] == list(p17))
concat_stack = per_loop_skip_stack(joined_c, keys, modes='sub', offsets=0, policy='none')
check('stack continuation matches stack on the concatenation',
      cont['pages'][0]['final'] + cont['pages'][1]['final'] == concat_stack['final'])

# F-skip continuation: skip on ciphertext F, key continues
plain_f = list(p16) + list(p17)
cipher_f_join = encrypt_running_key(plain_f, key, offset=3, mode='sub', skip='f')
# Note: encrypt skip is on plaintext F. For decrypt skip on ciphertext F to invert,
# skipped positions must be the same. F-skip convention in LPKnife is ciphertext F.
# Build ciphertext with ciphertext-F skip: encrypt without skip, then restore? 
# Use skip=none for the concat equality already tested; add a skip-none stack check above.

# ---------------------------------------------------------------- (d) clustering two keys
# Make four synthetic pages: two with key FIND, two with key DIVINITY, Vigenere sub, no skip.
def vigenere_encrypt(plain, word):
    k = key_to_indices(word)
    return [(plain[i] + k[i % len(k)]) % 29 for i in range(len(plain))]

# Use English-like plains: solved page 37 decrypt is already the page runes (unsolved).
# Use two different slices of solved plaintext as plains so clusters have language stats,
# then encrypt with two keys.
from lpk.runkey_lib import load_key as _lk
solved = list(_lk('lp_solved'))
# four chunks of 400 runes: long enough for unigram profiles to separate keys
chunks = [solved[i:i + 400] for i in (0, 400, 800, 1200)]
synth = []
for i, chunk in enumerate(chunks):
    word = 'FIND' if i < 2 else 'DIVINITY'
    cipher_i = vigenere_encrypt(chunk, word)
    synth.append(dict(pages=[100 + i], label=str(100 + i), vals=cipher_i, seps=[''] * len(cipher_i),
                      status='unsolved'))

cl = cluster_pages(include_solved=True, threshold=0.89, page_units=synth)
assign = {row['page']: row['cluster'] for row in cl['assignments']}
check('clustering assigns every synthetic page', set(assign) == {'100', '101', '102', '103'})
check('same-key pages 100 and 101 share a cluster', assign['100'] == assign['101'], str(assign))
check('same-key pages 102 and 103 share a cluster', assign['102'] == assign['103'], str(assign))
check('different keys land in different clusters', assign['100'] != assign['102'], str(assign))
check('pairwise matrix is complete',
      all(cl['matrix'][i][j] is not None for i in range(4) for j in range(4)))
check('cluster report is non-empty', 'Cluster assignments:' in cl['report'] and 'Pairwise details:' in cl['report'])

# ---------------------------------------------------------------- (e) solved-page guard
kept = select_pages('1-16', include_solved=False)
check('solved-page guard drops masters 1-15 from a runkey/cluster page sweep', kept == [16])
kept_in = select_pages('1-16', include_solved=True)
check('include-solved keeps masters 1-16', kept_in == list(range(1, 17)))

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
    workers = 1
    list_texts = False
    out = None
    rank = 'none'

rc = runkey_cli.handle_runkey(RK())
check('runkey CLI runs nothing on a solved page without --include-solved', rc == 1)

class CL:
    pages = '4'
    include_solved = False
    threshold = 0.89
    out = None

rc = cluster_cli.handle_cluster(CL())
check('cluster CLI runs nothing on a solved page without --include-solved', rc == 1)

print(f'runkey_synth_test: {passed} passed, {failed} failed')
print('SYNTHETIC PASS' if failed == 0 else 'SYNTHETIC FAIL')
sys.exit(1 if failed else 0)
