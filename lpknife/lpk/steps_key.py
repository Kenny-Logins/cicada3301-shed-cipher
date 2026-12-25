"""Keyed steps: Vigenere / Beaufort / autokey, numeric keystreams with F-skip and resets, XOR with a file or hex key."""
import os, functools
import numpy as np
from .core import step, Stream
from .data import ROOT, key_to_indices, pages, parse_runes, PRIME_VALUES
from . import letters

KEY_FILES = {
    '761': (['761.MP3', '761.mp3'], '83008217439110c3b824898af73b99cb2cf0657dda88cb363c3aa34a4ec0a460'),
    'interconnectedness': (['Interconnectedness.mp3'], '1ce3839b4a62462d9009c4469acc189b523e1bdcf338cb49cda1cd7bb4efffc6'),
}
AUDIO_DIRS = [os.environ.get('LPKNIFE_AUDIO'), os.path.join(ROOT, 'audio'), os.path.join(ROOT, '..', 'audio')]


@functools.lru_cache(maxsize=16)
def load_key_bytes(name):
    """'761' | 'interconnectedness' | 'hex:958d...' | any file path."""
    name = str(name)
    if name.startswith('hex:'):
        return bytes.fromhex(name[4:])
    if name.lower() in KEY_FILES:
        import hashlib
        files, sha = KEY_FILES[name.lower()]
        for d in AUDIO_DIRS:
            for f in files:
                if d and os.path.isfile(os.path.join(d, f)):
                    b = open(os.path.join(d, f), 'rb').read()
                    if hashlib.sha256(b).hexdigest() != sha:
                        raise ValueError(f'{os.path.join(d, f)} does not match the reference sha256')
                    return b
        raise FileNotFoundError(f'{files[0]} not found; put it in lpknife/audio/ or set LPKNIFE_AUDIO')
    return open(name, 'rb').read()


def _primes(n):
    out, x = [], 2
    while len(out) < n:
        if all(x % p for p in out if p * p <= x):
            out.append(x)
        x += 1
    return out


def _phi(n):
    r, x, p = n, n, 2
    while p * p <= x:
        if x % p == 0:
            while x % p == 0:
                x //= p
            r -= r // p
        p += 1
    return r - r // x if x > 1 else r


SOURCES = ('primes', 'prime_minus_1', 'totient', 'totient_prime', 'fibonacci', 'lucas', 'k17', 'k12', 'linear',
           'power', 'squares', 'triangular', 'natural', 'primes3301', 'primes3301_rev', 'gaps3301',
           'nums', 'word', 'hex', 'page', 'file')


@functools.lru_cache(maxsize=4096)
def keystream(source, n, start, a, b, key):
    N = n + start
    if source.endswith('3301') or source == 'primes3301_rev':
        from .primes import grid
        flat = [x for r in grid('16x29', 'gap' if source == 'gaps3301' else 'value') for x in r]
        if source == 'primes3301_rev':
            flat = flat[::-1]
        return tuple(flat[i % len(flat)] for i in range(start, N))
    if source == 'primes':
        k = _primes(N)
    elif source in ('prime_minus_1', 'totient_prime'):
        k = [p - 1 for p in _primes(N)]
    elif source == 'totient':
        k = [_phi(i) for i in range(1, N + 1)]
    elif source in ('fibonacci', 'lucas'):
        x, y = (0, 1) if source == 'fibonacci' else (2, 1)
        k = []
        for _ in range(N):
            k.append(x); x, y = y, x + y
    elif source == 'k17':
        k = [b + 17 * i for i in range(N)]
    elif source == 'k12':
        k = [b + 12 * i for i in range(N)]
    elif source == 'linear':
        k = [b + a * i for i in range(N)]
    elif source == 'power':
        k = [b * pow(a, i, 10 ** 12) for i in range(N)] if b else [pow(a, i, 29) for i in range(N)]
    elif source == 'squares':
        k = [i * i for i in range(N)]
    elif source == 'triangular':
        k = [i * (i + 1) // 2 for i in range(N)]
    elif source == 'natural':
        k = list(range(1, N + 1))
    else:
        if key is None:
            raise ValueError(f'source={source} needs key=...')
        if source == 'nums':
            base = [int(x) for x in str(key).replace('-', ' ').split()]
        elif source == 'word':
            base = key_to_indices(key)
        elif source == 'hex':
            base = list(bytes.fromhex(str(key).replace('hex:', '')))
        elif source == 'page':
            base = parse_runes(pages()[int(key)])[0]
        elif source == 'file':
            base = list(load_key_bytes(str(key))[:N])
        else:
            raise ValueError(f'source must be one of {SOURCES}')
        k = [base[i % len(base)] for i in range(N)]
    return tuple(k[start:N])


def _op(c, k, op, m):
    if op == 'sub':
        return (c - k) % m
    if op == 'add':
        return (c + k) % m
    if op == 'beaufort':
        return (k - c) % m
    if op == 'xor':
        return (c ^ (k % m)) % m
    raise ValueError('op must be sub, add, beaufort or xor')


def _resets(seps, n, reset):
    marks = {'word': lambda x: any(c in x for c in '-.&$§'), 'clause': lambda x: any(c in x for c in '.&$§'),
             'section': lambda x: any(c in x for c in '&$§'), 'line': lambda x: '/' in x}
    if reset in (None, 'none'):
        return [False] * n
    if not seps:
        raise ValueError('key reset needs page delimiters')
    f = marks[reset]
    return [i > 0 and f(seps[i - 1]) for i in range(n)]


_beam_cache = {}


def _beam(c, key, op, m, resets, width):
    """Choose, for every ciphertext F (0), whether it was left unenciphered; keep the best English readings."""
    from .score import scorer, GP_LETTER
    S = scorer()
    par, emit = [-1], [0]
    states = [(0, 0, ())]                     # node, key position, last three letters
    score = [0.0]
    for pos, x in enumerate(c):
        new, sc = [], []
        for (nd, j, tail), q in zip(states, score):
            if resets[pos]:
                j = 0
            opts = [(_op(x, key[j], op, m), j + 1)]
            if x == 0:
                opts.append((0, j))
            for p, j2 in opts:
                par.append(nd); emit.append(p)
                L = int(GP_LETTER[p % 29])
                add = 0.0
                if len(tail) == 3:
                    add = float(S.quad[tail[0] * 17576 + tail[1] * 676 + tail[2] * 26 + L])
                new.append((len(par) - 1, j2, (tail + (L,))[-3:])); sc.append(q + add)
        order = sorted(range(len(new)), key=sc.__getitem__, reverse=True)[:width]
        states = [new[i] for i in order]; score = [sc[i] for i in order]
    nd = states[0][0] if states else 0
    out = []
    while nd > 0:
        out.append(emit[nd]); nd = par[nd]
    return out[::-1]


def _apply_key(s, key, op, m, fskip, reset, beam):
    m = m or s.mod or 29
    n = len(s.data)
    resets = _resets(s.seps, n, reset)
    if fskip == 'beam':
        return s.but(data=_beam(s.data, key, op, m, resets, beam), mod=m)
    skip_pos = set()
    if isinstance(fskip, str) and fskip not in ('none', 'all'):
        skip_pos = {int(x) for x in str(fskip).split('-')}
    elif isinstance(fskip, int) and not isinstance(fskip, bool):
        skip_pos = {fskip}
    out, j = [], 0
    for i, x in enumerate(s.data):
        if resets[i]:
            j = 0
        if ((fskip == 'all' or fskip is True) and x == 0) or i in skip_pos:
            out.append(x); continue
        out.append(_op(x, key[j], op, m)); j += 1
    return s.but(data=out, mod=m)


COMMON = {'op': ('sub', 'sub (p=c-k) | add | beaufort (p=k-c) | xor'),
          'fskip': ('none', 'none | all (ciphertext F left as F, no key used) | beam (search) | positions e.g. 48-74'),
          'reset': ('none', 'none | word | clause | section | line: restart the key'),
          'm': (None, 'modulus; default stream mod'), 'beam': (200, 'beam width for fskip=beam')}


@step('vigenere', 'key', params={'key': ('DIVINITY', 'word(s) in Latin GP letters'),
      'keyswap': (None, 'letter table applied to the key word first, e.g. IO=IA or ING=NG'), **COMMON})
def vigenere(s, key, op, fskip, reset, m, beam, keyswap=None):
    """Repeating word key (op=beaufort gives Beaufort)."""
    k = key_to_indices(letters.replace(str(key).upper(), letters.table(keyswap)))
    if not k:
        raise ValueError('empty key')
    full = [k[i % len(k)] for i in range(len(s.data) + 1)]
    return _apply_key(s, full, op, m, fskip, reset, beam)


@step('beaufort', 'key', params={'key': ('DIVINITY', 'word key'), **{k: v for k, v in COMMON.items() if k != 'op'}})
def beaufort(s, key, fskip, reset, m, beam):
    """p = k - c."""
    return vigenere(s, key, 'beaufort', fskip, reset, m, beam)


@step('stream', 'key', params={'source': ('prime_minus_1', ' | '.join(SOURCES)), 'start': (0, 'skip this many key values'),
      'a': (1, 'multiplier for linear / base for power'), 'b': (0, 'offset for k17/k12/linear'),
      'key': (None, 'for nums (3-1-4) | word | hex | page (number) | file'), **COMMON})
def stream_key(s, source, start, a, b, key, op, fskip, reset, m, beam):
    """Numeric keystream: primes, totient, Fibonacci, 17/12 walks, user numbers, running key from another page."""
    k = keystream(source, len(s.data) + 1, start, a, b, key)
    return _apply_key(s, k, op, m, fskip, reset, beam)


@step('autokey', 'key', params={'source': ('cipher', 'cipher | plain'), 'op': ('sub', 'sub | add | beaufort'),
      'plus': (0, 'added to the previous value'), 'primer': (None, 'optional primer word; default first item kept'),
      'm': (None, 'modulus')})
def autokey(s, source, op, plus, primer, m):
    """Autokey from the previous ciphertext or plaintext values."""
    m = m or s.mod or 29
    pr = key_to_indices(primer) if primer else []
    lag = len(pr) or 1
    out = []
    for i, c in enumerate(s.data):
        if i < lag:
            out.append(_op(c, pr[i], op, m) if pr else c % m); continue
        prev = s.data[i - lag] if source == 'cipher' else out[i - lag]
        out.append(_op(c, prev + plus, op, m))
    return s.but(data=out, mod=m)


@step('xor', 'xor', accepts=('num', 'bytes'), params={'file': ('761', '761 | interconnectedness | hex:.. | path'),
      'offset': (0, 'byte offset in the key (scan with 0..1000)'), 'op': ('xor', 'xor | add | sub'),
      'stride': (1, 'use every Nth key byte'), 'reverse': (False, 'read the key backwards'),
      'cycle': (None, 'repeat a short key; default only for hex: keys'), 'm': (None, 'modulus for num streams')})
def xor_file(s, file, offset, op, stride, reverse, cycle, m):
    """Combine with a file or hex key: byte XOR/add/sub on bytes, symbol add/sub mod 29 on runes."""
    kb = load_key_bytes(file)
    if reverse:
        kb = kb[::-1]
    L = len(s.data)
    cycle = str(file).startswith('hex:') if cycle is None else cycle
    if cycle:
        kk = [kb[(offset + i * stride) % len(kb)] for i in range(L)]
    else:
        kk = kb[offset:offset + L * stride:stride]
        if len(kk) < L or offset < 0:
            raise ValueError('offset runs past the end of the key')
    if s.kind == 'bytes':
        if op == 'xor':
            out = bytes(c ^ k for c, k in zip(s.data, kk))
        else:
            sign = 1 if op == 'add' else -1
            out = bytes((c + sign * k) % 256 for c, k in zip(s.data, kk))
        return s.but(data=out, tag='xor')
    m = m or s.mod or 29
    return s.but(data=[_op(c, k % m, op, m) for c, k in zip(s.data, kk)], mod=m)
