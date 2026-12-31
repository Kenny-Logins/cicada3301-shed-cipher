#!/usr/bin/env python3
"""Near-miss coverage for bits, hex, bytes, and offset sweeps.

Calibration is measured from solved-page Latin / Gutenberg data inside
lpk.nearmiss; this script checks behaviour, not guessed constants.
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from lpk.core import Stream, compile_steps, execute, load_all
from lpk.data import load_unit, LAT, SOLVED
from lpk.score import score
from lpk.nearmiss import calibration, MIN_LEN
from lpk import sweep as sweepmod
from lpk import engine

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


def solved_latin(n=400):
    recipes = (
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
    runes = []
    for pages, steps in recipes:
        vals, seps = load_unit(pages, include_solved=True)
        start = Stream('num', vals, mod=29, seps=seps)
        out = start if not steps else next(execute(compile_steps(steps), start))[1]
        runes.extend(out.data)
    text = ''.join(LAT[v] for v in runes)
    return text[:n] if n else text


def bits_of(bs):
    out = []
    for c in bs:
        for k in range(7, -1, -1):
            out.append((c >> k) & 1)
    return out


cal = calibration()
bcal = cal['bytes256']
check('byte IoC calibration is measured from solved-page Latin, not a guessed constant',
      bcal['n'] >= 2000 and 12 < bcal['mean'] < 24 and bcal['window']['sd'] > 0
      and 0.8 < bcal['random_window']['mean'] < 1.2 and bcal['random_window']['sd'] > 0)
check('byte entropy calibration separates English ASCII from random bytes',
      bcal['entropy']['mean'] < 5.0 and bcal['entropy']['random_mean'] > 5.5
      and bcal['entropy']['sd'] > 0 and bcal['entropy']['random_sd'] > 0)
check('solved-page guard set is unchanged',
      SOLVED == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 72, 73})

text = solved_latin(428)
plain = text.encode()
rev = plain[::-1]

plain_bytes = score(Stream('bytes', plain))
rev_bytes = score(Stream('bytes', rev))
check('readable English bytes are not a near-miss',
      plain_bytes['near_miss'] is False and plain_bytes['quad'] is not None and plain_bytes['quad'] >= -6.20)
check('reversed English bytes flag as a near-miss',
      rev_bytes['near_miss'] is True and rev_bytes['near_miss_info']['hint_kind'] == 'transposition')

plain_hex = score(Stream('text', plain.hex(), tag='hex'))
rev_hex = score(Stream('text', rev.hex(), tag='hex'))
check('hex of readable English is not a near-miss',
      plain_hex['near_miss'] is False and plain_hex['near_miss_info'].get('view') == 'hex')
check('hex of reversed English flags as a near-miss',
      rev_hex['near_miss'] is True and rev_hex['near_miss_info'].get('view') == 'hex'
      and rev_hex['text'] and rev_hex['hex'])

plain_hex_bytes = score(Stream('bytes', plain.hex().encode()))
rev_hex_bytes = score(Stream('bytes', rev.hex().encode()))
check('hex-as-bytes of readable English is not a near-miss', plain_hex_bytes['near_miss'] is False)
check('hex-as-bytes of reversed English flags as a near-miss', rev_hex_bytes['near_miss'] is True)

plain_bits = score(Stream('bits', bits_of(plain)))
rev_bits = score(Stream('bits', bits_of(rev)))
check('bits of readable English are not a near-miss',
      plain_bits['near_miss'] is False and plain_bits['near_miss_info'].get('view') == 'bits')
check('bits of reversed English flag as a near-miss',
      rev_bits['near_miss'] is True and rev_bits['near_miss_info'].get('view') == 'bits'
      and rev_bits['text'] and rev_bits['hex'])

import random
rnd = bytes(random.Random(3301).randrange(256) for _ in range(400))
rnd_sc = score(Stream('bytes', rnd))
check('random bytes are not flagged as a near-miss',
      rnd_sc['near_miss'] is False and rnd_sc['near_miss_info'].get('alphabet') == 'bytes256')

key = b'DIVINITY'
xored = bytes(plain[i] ^ key[i % len(key)] for i in range(len(plain)))
xor_sc = score(Stream('bytes', xored))
check('repeating-key XOR of English flags as a polyalphabetic near-miss',
      xor_sc['near_miss'] is True and xor_sc['near_miss_info'].get('hint_kind') == 'polyalphabetic')

short = score(Stream('bytes', rev[:30]))
check(f'short byte output (n=30 < {MIN_LEN}) is not flagged',
      short['near_miss'] is False)

# Offset sweep: XOR reversed English with a zero key recovers the reversed text.
with tempfile.TemporaryDirectory() as td:
    key_path = os.path.join(td, 'zeros.bin')
    open(key_path, 'wb').write(b'\x00' * (len(rev) + 8))
    stream = Stream('bytes', rev)
    res = sweepmod.sweep(stream, dict(key=key_path, offsets='0:4', op='xor', top=5, max_hits=50))
    check('sweep reports a near-miss count and keeps full text/hex',
          res['near_miss_count'] >= 1 and res['near_misses']
          and res['near_misses'][0]['text'] and res['near_misses'][0]['hex']
          and res['near_misses'][0]['near_miss'] is True)
    check('sweep best_english rows carry the near-miss flag without dropping outputs',
          res['best_english'] and 'near_miss' in res['best_english'][0])

    out = os.path.join(td, 'sweep')
    run = engine.run(dict(pages='37', steps=['reverse', 'bytes:enc=translit_ascii'],
                          sweep=dict(key=key_path, offsets='0:3', op='xor'),
                          log_tried=False, out=out, near_miss=True, include_solved=False),
                     yes=True, quiet=True)
    summary = open(os.path.join(out, 'summary.md'), encoding='utf-8').read()
    check('engine sweep summary reports the near-miss count',
          'Near-misses:' in summary and run.get('near_miss_count') is not None)

print(f'nearmiss_synth_test: {passed} passed, {failed} failed')
print('SYNTHETIC PASS' if failed == 0 else 'SYNTHETIC FAIL')
sys.exit(1 if failed else 0)
