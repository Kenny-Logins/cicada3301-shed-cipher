"""Hypothesis models that encrypt GP plaintext into synthetic ciphertext.

Each model draws randomised parameters and returns a rune stream of the same
length as the plaintext. Page separators are copied from the real page so
length and word-break structure match.

Plaintext is real English transliterated to Gematria Primus with
``data.key_to_indices``. Solved Liber Primus plaintext is calibration / test
data, not a scan of solved pages.
"""
from __future__ import annotations

import functools
import random
from typing import Callable, Dict, List, Optional, Sequence

from .core import Stream, compile_steps, execute, load_all
from .data import LAT2IDX, SOLVED, key_to_indices, load_unit, find_file
from .engine import execute_and_score
from .nearmiss import _SOLVED_PLAINTEXT
from .stack import apply_loop, parse_mode
from .steps_key import keystream

MOD = 29

MODELS: Dict[str, dict] = {}


def register_model(name: str, fn: Callable, *, doc: str = '', family: str = ''):
    """Add or replace a named generative model. ``fn(plain, rng, ctx) -> runes``."""
    MODELS[name] = dict(name=name, fn=fn, doc=doc or (fn.__doc__ or ''), family=family or name)
    return fn


def model(name: str, *, family: str = ''):
    def deco(fn):
        return register_model(name, fn, family=family)
    return deco


def list_models() -> List[str]:
    return list(MODELS)


# --------------------------------------------------------------------------- plaintext
def _decrypt_solved_pages():
    """Decrypted solved-page runes, kept per page. Calibration data only."""
    load_all()
    pages = []
    for nums, steps in _SOLVED_PLAINTEXT:
        vals, seps = load_unit(nums, include_solved=True)
        start = Stream('num', vals, mod=29, seps=seps)
        out = start if not steps else next(execute(compile_steps(steps), start))[1]
        pages.append(dict(pages=list(nums), runes=[int(v) for v in out.data], seps=list(out.seps or seps)))
    return pages


@functools.lru_cache(maxsize=1)
def solved_plaintext_runes() -> tuple:
    runes = []
    for p in _decrypt_solved_pages():
        runes.extend(p['runes'])
    return tuple(runes)


@functools.lru_cache(maxsize=1)
def wordlist_plaintext_runes() -> tuple:
    """Transliterate data/american-english with LPKnife's GP parser."""
    runes = []
    path = find_file('american-english')
    with open(path, encoding='utf-8', errors='ignore') as fh:
        for line in fh:
            w = line.strip()
            if not w.isascii() or not w.isalpha():
                continue
            runes.extend(key_to_indices(w))
    return tuple(runes)


@functools.lru_cache(maxsize=4)
def english_corpus(source: str = 'both') -> tuple:
    source = (source or 'both').strip().lower()
    if source in ('solved', 'lp', 'solved_plaintext'):
        return solved_plaintext_runes()
    if source in ('words', 'wordlist', 'american-english'):
        return wordlist_plaintext_runes()
    if source in ('both', 'all'):
        return solved_plaintext_runes() + wordlist_plaintext_runes()
    raise ValueError("plaintext source must be solved, words, or both")


def latin_to_gp(text: str) -> List[int]:
    """Transliterate Latin letters to GP indices (V/U, K/C, Q/C, Z/S as LPKnife does)."""
    return key_to_indices(text)


def sample_plaintext(n: int, rng: random.Random, source: str = 'both') -> List[int]:
    """Take n consecutive GP runes from the English corpus, wrapping if needed."""
    corpus = english_corpus(source)
    if n <= 0:
        return []
    if not corpus:
        raise ValueError('English GP corpus is empty')
    if len(corpus) >= n:
        start = rng.randrange(0, len(corpus) - n + 1)
        return list(corpus[start:start + n])
    out = []
    while len(out) < n:
        start = rng.randrange(0, len(corpus))
        out.extend(corpus[start:])
        out.extend(corpus[:start])
    return out[:n]


def corpus_info(source: str = 'both') -> dict:
    solved = solved_plaintext_runes()
    words = wordlist_plaintext_runes()
    corpus = english_corpus(source)
    return dict(
        source=source,
        n=len(corpus),
        solved_plaintext_runes=len(solved),
        wordlist_plaintext_runes=len(words),
        solved_pages=sorted(SOLVED),
        note=('Solved Liber Primus plaintext is calibration/test data, not a scan. '
              'Word-list English is transliterated with key_to_indices.'),
        latin_map_extra={k: LAT2IDX[k] for k in ('V', 'K', 'Q', 'Z')},
    )


# --------------------------------------------------------------------------- encrypt helpers
def _mode_encrypt(decrypt_mode: str) -> str:
    decrypt_mode = parse_mode(decrypt_mode)
    return {'sub': 'add', 'add': 'sub', 'beaufort': 'beaufort'}[decrypt_mode]


def vigenere_encrypt(plain: Sequence[int], key: Sequence[int], mode: str = 'sub',
                     offset: int = 0) -> List[int]:
    """Encrypt so that LPKnife vigenere decrypt with ``mode`` recovers ``plain``."""
    enc = _mode_encrypt(mode)
    return apply_loop(plain, key, enc, offset, skip_rune=None)


def vigenere_decrypt(cipher: Sequence[int], key: Sequence[int], mode: str = 'sub',
                     offset: int = 0) -> List[int]:
    return apply_loop(cipher, key, mode, offset, skip_rune=None)


def autokey_encrypt(plain: Sequence[int], source: str = 'cipher', mode: str = 'sub',
                    primer: Optional[Sequence[int]] = None, plus: int = 0) -> List[int]:
    """Inverse of LPKnife ``autokey`` decrypt.

    Decrypt with no primer keeps the first rune. Encrypt does the same.
    ``source`` is ``cipher`` or ``plain``. ``mode`` is the decrypt mode.
    """
    source = str(source).strip().lower()
    if source not in ('cipher', 'plain'):
        raise ValueError('autokey source must be cipher or plain')
    mode = parse_mode(mode)
    pr = [int(x) % MOD for x in (primer or [])]
    lag = len(pr) or 1
    out = []
    for i, p in enumerate(plain):
        p = int(p) % MOD
        if i < lag:
            if pr:
                # decrypt: p = op(c, primer)  =>  invert
                k = pr[i]
                if mode == 'sub':
                    out.append((p + k) % MOD)
                elif mode == 'add':
                    out.append((p - k) % MOD)
                else:
                    out.append((k - p) % MOD)
            else:
                out.append(p)
            continue
        if source == 'cipher':
            prev = out[i - lag]
        else:
            prev = int(plain[i - lag]) % MOD
        k = (prev + plus) % MOD
        if mode == 'sub':
            out.append((p + k) % MOD)
        elif mode == 'add':
            out.append((p - k) % MOD)
        else:
            out.append((k - p) % MOD)
    return out


def autokey_decrypt(cipher: Sequence[int], source: str = 'cipher', mode: str = 'sub',
                    primer: Optional[Sequence[int]] = None, plus: int = 0) -> List[int]:
    # Manual decrypt matching steps_key.autokey, including index primers.
    pr = [int(x) % MOD for x in (primer or [])]
    lag = len(pr) or 1
    out = []
    m = MOD
    op = parse_mode(mode)
    for i, c in enumerate(cipher):
        c = int(c) % m
        if i < lag:
            if pr:
                k = pr[i]
                if op == 'sub':
                    out.append((c - k) % m)
                elif op == 'add':
                    out.append((c + k) % m)
                else:
                    out.append((k - c) % m)
            else:
                out.append(c)
            continue
        prev = cipher[i - lag] if source == 'cipher' else out[i - lag]
        k = (int(prev) + plus) % m
        if op == 'sub':
            out.append((c - k) % m)
        elif op == 'add':
            out.append((c + k) % m)
        else:
            out.append((k - c) % m)
    return out


def running_key_encrypt(plain: Sequence[int], key: Sequence[int], mode: str = 'sub') -> List[int]:
    if len(key) < len(plain):
        raise ValueError('running key is shorter than the plaintext')
    return vigenere_encrypt(plain, key[:len(plain)], mode=mode, offset=0)


def stream_encrypt(plain: Sequence[int], source: str, start: int = 0, mode: str = 'sub',
                   a: int = 1, b: int = 0) -> List[int]:
    key = keystream(source, len(plain), int(start), int(a), int(b), None)
    key = [int(k) % MOD for k in key]
    return vigenere_encrypt(plain, key, mode=mode, offset=0)


def invert_loop(plain: Sequence[int], key: Sequence[int], decrypt_mode: str, offset: int,
                skip_rune: Optional[int]) -> List[int]:
    """Invert one stack loop.

    Decrypt skips when the loop input equals ``skip_rune``. Encrypt uses the
    composer convention used on solved LP pages: when plaintext equals
    ``skip_rune``, emit it unchanged and do not advance the key. policy=none
    is exactly invertible. With skip, a non-skip encryption that lands on the
    skip rune is the known F-skip ambiguity; the generated stream is still a
    well-defined skip-stack ciphertext for fingerprinting.
    """
    enc_mode = _mode_encrypt(decrypt_mode)
    out = []
    j = 0
    L = len(key)
    off = int(offset) % L
    for p in plain:
        p = int(p) % MOD
        if skip_rune is not None and p == skip_rune:
            out.append(p)
            continue
        k = key[(off + j) % L]
        c = apply_loop([p], [k], enc_mode, 0, skip_rune=None)[0]
        out.append(c)
        j += 1
    return out


def stack_encrypt(plain: Sequence[int], keys, modes='sub', offsets=0, skip_rune=0,
                  policy='every', transform='none', caesar=0) -> List[int]:
    """Encrypt plaintext so the per-loop skip stack decrypts toward it.

    Loops are inverted last-to-first. Pre-transform is inverted first on the
    plaintext side... decrypt applies transform then loops, so encrypt inverts
    loops last-to-first, then inverts the transform.
    """
    from .stack import parse_keys, parse_modes, parse_offsets, parse_policy, parse_transform
    parsed_keys = parse_keys(keys)
    n = len(parsed_keys)
    parsed_modes = parse_modes(modes, n)
    parsed_offsets = parse_offsets(offsets, n)
    policy = parse_policy(policy)
    kind, shift = parse_transform(transform, caesar)

    current = [int(x) % MOD for x in plain]
    # Invert pre-transform first? Decrypt: stage0 = transform(cipher); then loops.
    # So cipher = inverse_transform(inverse_loops(plain)).
    # Invert loops from last to first, starting from plaintext.
    for i in range(n - 1, -1, -1):
        use = None
        if policy == 'every' or (policy == 'first' and i == 0) or (policy == 'last' and i == n - 1):
            use = int(skip_rune)
        current = invert_loop(current, parsed_keys[i], parsed_modes[i], parsed_offsets[i], use)
    if kind == 'atbash':
        current = [(MOD - 1 - x) % MOD for x in current]
    elif kind == 'caesar':
        current = [(x - shift) % MOD for x in current]
    return current


def apply_chain_encrypt(plain: Sequence[int], steps: Sequence, seps=None) -> List[int]:
    """Apply an LPKnife chain to plaintext and return rune indices."""
    load_all()
    errors = {}
    unit = dict(pages=[], label='plain', vals=list(plain), seps=seps)
    scored = execute_and_score([unit], steps, errors=errors)
    if not scored['rows']:
        raise ValueError(f'chain produced no output: {errors}')
    stream = scored['rows'][0]['stream']
    if stream.kind != 'num':
        raise ValueError(f'chain model needs rune output, got {stream.kind}')
    data = [int(v) % MOD for v in stream.data]
    if len(data) != len(plain):
        # Keep the produced stream; caller fingerprints whatever length comes back.
        return data
    return data


# --------------------------------------------------------------------------- built-in models
def _rand_key(rng: random.Random, n: int) -> List[int]:
    return [rng.randrange(MOD) for _ in range(n)]


def _rand_mode(rng: random.Random) -> str:
    return rng.choice(('sub', 'add', 'beaufort'))


def make_vigenere_model(period: int):
    period = int(period)
    if period < 1:
        raise ValueError('Vigenère period must be >= 1')

    def encrypt(plain, rng, ctx=None):
        key = _rand_key(rng, period)
        mode = _rand_mode(rng)
        offset = rng.randrange(period)
        return vigenere_encrypt(plain, key, mode=mode, offset=offset)

    encrypt.__doc__ = f'Vigenère with period {period}, random key, mode and offset.'
    encrypt.__name__ = f'vigenere_p{period}'
    return encrypt


def register_vigenere_periods(max_period: int = 12):
    """Register vigenere_p1 .. vigenere_pN. Existing names are replaced."""
    names = []
    for p in range(1, int(max_period) + 1):
        name = f'vigenere_p{p}'
        register_model(name, make_vigenere_model(p), family='vigenere',
                       doc=f'Vigenère period {p}, randomised key/mode/offset')
        names.append(name)
    return names


@model('autokey_cipher_sub', family='autokey')
def autokey_cipher_sub(plain, rng, ctx=None):
    primer = _rand_key(rng, rng.randint(1, 4))
    return autokey_encrypt(plain, source='cipher', mode='sub', primer=primer)


@model('autokey_cipher_add', family='autokey')
def autokey_cipher_add(plain, rng, ctx=None):
    primer = _rand_key(rng, rng.randint(1, 4))
    return autokey_encrypt(plain, source='cipher', mode='add', primer=primer)


@model('autokey_cipher_beaufort', family='autokey')
def autokey_cipher_beaufort(plain, rng, ctx=None):
    primer = _rand_key(rng, rng.randint(1, 4))
    return autokey_encrypt(plain, source='cipher', mode='beaufort', primer=primer)


@model('autokey_plain_sub', family='autokey')
def autokey_plain_sub(plain, rng, ctx=None):
    primer = _rand_key(rng, rng.randint(1, 4))
    return autokey_encrypt(plain, source='plain', mode='sub', primer=primer)


@model('autokey_plain_add', family='autokey')
def autokey_plain_add(plain, rng, ctx=None):
    primer = _rand_key(rng, rng.randint(1, 4))
    return autokey_encrypt(plain, source='plain', mode='add', primer=primer)


@model('autokey_plain_beaufort', family='autokey')
def autokey_plain_beaufort(plain, rng, ctx=None):
    primer = _rand_key(rng, rng.randint(1, 4))
    return autokey_encrypt(plain, source='plain', mode='beaufort', primer=primer)


@model('running_key', family='running_key')
def running_key_model(plain, rng, ctx=None):
    """Running key: another stretch of English GP text, random mode."""
    source = (ctx or {}).get('plaintext_source', 'both')
    key = sample_plaintext(len(plain), rng, source=source)
    mode = _rand_mode(rng)
    return running_key_encrypt(plain, key, mode=mode)


@model('prime_stream', family='stream')
def prime_stream_model(plain, rng, ctx=None):
    source = rng.choice(('primes', 'prime_minus_1', 'primes3301', 'totient_prime'))
    start = rng.randrange(0, 64)
    mode = _rand_mode(rng)
    return stream_encrypt(plain, source, start=start, mode=mode)


@model('totient_stream', family='stream')
def totient_stream_model(plain, rng, ctx=None):
    source = rng.choice(('totient', 'totient_prime'))
    start = rng.randrange(0, 64)
    mode = _rand_mode(rng)
    return stream_encrypt(plain, source, start=start, mode=mode)


@model('stack', family='stack')
def stack_model(plain, rng, ctx=None):
    """Per-loop skip stack with a random skip rune, 1-3 loops, random keys."""
    nloops = rng.randint(1, 3)
    keys = [_rand_key(rng, rng.randint(3, 12)) for _ in range(nloops)]
    modes = '+'.join(_rand_mode(rng) for _ in range(nloops))
    offsets = '+'.join(str(rng.randrange(0, 8)) for _ in range(nloops))
    policy = rng.choice(('every', 'first', 'last', 'none'))
    skip = rng.randrange(MOD)
    transform = rng.choice(('none', 'none', 'none', 'atbash'))
    return stack_encrypt(plain, keys, modes=modes, offsets=offsets, skip_rune=skip,
                         policy=policy, transform=transform)


@model('otp', family='otp')
def otp_model(plain, rng, ctx=None):
    """One-time pad: independent uniform random runes, same length as the page."""
    return [rng.randrange(MOD) for _ in range(len(plain))]


def make_chain_model(steps: Sequence):
    steps = list(steps)

    def encrypt(plain, rng, ctx=None):
        seps = None if not ctx else ctx.get('seps')
        return apply_chain_encrypt(plain, steps, seps=seps)

    label = ','.join(steps) if steps else 'identity'
    encrypt.__doc__ = f'LPKnife chain as encipher: {label}'
    encrypt.__name__ = 'chain'
    return encrypt


def default_model_names(vigenere_max_period: int = 12) -> List[str]:
    register_vigenere_periods(vigenere_max_period)
    names = [f'vigenere_p{p}' for p in range(1, int(vigenere_max_period) + 1)]
    names += [
        'autokey_cipher_sub', 'autokey_cipher_add', 'autokey_cipher_beaufort',
        'autokey_plain_sub', 'autokey_plain_add', 'autokey_plain_beaufort',
        'running_key', 'prime_stream', 'totient_stream', 'stack', 'otp',
    ]
    from .doublet_models import doublet_model_names
    names += doublet_model_names()
    return names


def generate_ciphertext(model_name: str, plain: Sequence[int], rng: random.Random,
                        ctx: Optional[dict] = None) -> List[int]:
    if model_name not in MODELS:
        raise ValueError(f'unknown model {model_name!r}; known: {list_models()}')
    out = MODELS[model_name]['fn'](plain, rng, ctx or {})
    return [int(v) % MOD for v in out]


# Register default Vigenère periods at import so list_models() is populated.
register_vigenere_periods(12)
from .doublet_models import register_doublet_models
register_doublet_models()
