"""Doublet-avoiding cipher models.

Each construction starts from a base keystream (OTP/random, prime stream,
totient stream, or ciphertext autokey) and then applies a rule that suppresses
c[i] == c[i-1]. Partial versions keep a would-be doublet with leak probability
``leak`` so a rate between 0 and the base rate can be fitted.

Literature constructions included for comparison:

* Playfair (Wheatstone / Playfair): a ciphertext digram is never a double
  letter, because a plaintext double is split with a filler before enciphering
  (Wikipedia, Playfair cipher; US Army field manual on polygraphic systems).
  Adjacent doubles can still occur across digram boundaries.
* Enigma: the reflector is a fixed-point-free involution, so a letter never
  enciphers as itself (Crypto Museum, Enigma; this is not an adjacent-doublet
  constraint).
* Interruptor / key-skip: classical key streams are sometimes interrupted when
  a forbidden event occurs; the LP F-interrupt on solved pages is the local
  example of a skip rule.
"""
from __future__ import annotations

import random
from typing import Callable, Dict, List, Optional, Sequence

from .models import (
    MOD,
    autokey_encrypt,
    register_model,
    sample_plaintext,
)
from .stack import parse_mode
from .steps_key import keystream

# Playfair filler: classical X. GP rune X is index 14; if the doubled rune is
# already X, use F (index 0), matching the usual "X, or Q if the letter is X".
PLAYFAIR_FILLER = 14
PLAYFAIR_FILLER_ALT = 0

LEAK_GRID = (0.0, 0.05, 0.10, 0.15, 0.19, 0.20, 0.25, 0.30, 0.40, 0.50, 0.75, 1.0)


def _enc_symbol(p: int, k: int, mode: str = 'sub') -> int:
    """Encrypt one rune so LPKnife decrypt ``mode`` recovers p. Default add."""
    mode = parse_mode(mode)
    p = int(p) % MOD
    k = int(k) % MOD
    if mode == 'sub':
        return (p + k) % MOD
    if mode == 'add':
        return (p - k) % MOD
    return (k - p) % MOD


def _key_for_output(p: int, c: int, mode: str = 'sub') -> int:
    """Key that encrypts p to c under decrypt-mode ``mode``."""
    mode = parse_mode(mode)
    p = int(p) % MOD
    c = int(c) % MOD
    if mode == 'sub':
        return (c - p) % MOD
    if mode == 'add':
        return (p - c) % MOD
    return (c + p) % MOD


class KeyTape:
    """Consumable keystream. ``next()`` advances one step."""

    def next(self) -> int:
        raise NotImplementedError


class RandomTape(KeyTape):
    def __init__(self, rng: random.Random):
        self.rng = rng

    def next(self) -> int:
        return self.rng.randrange(MOD)


class StreamTape(KeyTape):
    def __init__(self, source: str, start: int, n_hint: int = 4096):
        self.source = source
        self.start = int(start)
        self.n_hint = max(int(n_hint), 64)
        self.i = 0
        self.buf = []
        self._fill(self.n_hint)

    def _fill(self, n):
        raw = keystream(self.source, self.start + n, 0, 1, 0, None)
        self.buf = [int(k) % MOD for k in raw[self.start:]]

    def next(self) -> int:
        if self.i >= len(self.buf):
            self._fill(len(self.buf) + self.n_hint)
        k = self.buf[self.i]
        self.i += 1
        return k


class AutokeyTape:
    """Ciphertext-autokey state: first key is a primer, then previous output."""

    def __init__(self, primer: int):
        self.prev = int(primer) % MOD
        self.started = False

    def key_for(self, prev_cipher: Optional[int]) -> int:
        if prev_cipher is None:
            return self.prev
        return int(prev_cipher) % MOD


def _base_keystreams(kind: str, rng: random.Random, n: int):
    kind = str(kind)
    if kind in ('otp', 'random'):
        return RandomTape(rng), 'sub'
    if kind == 'prime':
        source = rng.choice(('primes', 'prime_minus_1', 'primes3301', 'totient_prime'))
        start = rng.randrange(0, 64)
        return StreamTape(source, start, n_hint=n + 256), rng.choice(('sub', 'add', 'beaufort'))
    if kind == 'totient':
        source = rng.choice(('totient', 'totient_prime'))
        start = rng.randrange(0, 64)
        return StreamTape(source, start, n_hint=n + 256), rng.choice(('sub', 'add', 'beaufort'))
    raise ValueError(f'unknown base keystream {kind!r}')


def apply_collision_skip(plain: Sequence[int], tape: KeyTape, mode: str,
                         leak: float, rng: random.Random) -> List[int]:
    """If the output would equal the previous output, advance the key and retry.

    With probability ``leak`` the colliding output is kept instead.
    """
    leak = float(leak)
    out = []
    prev = None
    for p in plain:
        guard = 0
        while True:
            k = tape.next()
            c = _enc_symbol(p, k, mode)
            guard += 1
            if prev is None or c != prev:
                out.append(c)
                prev = c
                break
            if leak > 0 and rng.random() < leak:
                out.append(c)
                prev = c
                break
            if guard > 64:
                # Pathological key cycle: force a non-doublet so generation ends.
                c = (prev + 1) % MOD
                out.append(c)
                prev = c
                break
    return out


def apply_collision_increment(plain: Sequence[int], tape: KeyTape, mode: str,
                              leak: float, rng: random.Random,
                              random_shift: bool = False) -> List[int]:
    """If the output would repeat the previous rune, bump it by +1, or by a
    random nonzero shift, mod 29. Leak keeps the colliding output."""
    leak = float(leak)
    out = []
    prev = None
    for p in plain:
        k = tape.next()
        c = _enc_symbol(p, k, mode)
        if prev is not None and c == prev:
            if not (leak > 0 and rng.random() < leak):
                shift = rng.randrange(1, MOD) if random_shift else 1
                c = (c + shift) % MOD
        out.append(c)
        prev = c
    return out


def apply_forbidden_key(plain: Sequence[int], mode: str, leak: float,
                        rng: random.Random) -> List[int]:
    """Choose the key so the output never repeats the previous rune.

    The first rune is free. Later, the key is drawn uniformly from the 28
    values that do not produce the previous ciphertext rune. Leak restores
    the unconstrained draw.
    """
    leak = float(leak)
    out = []
    prev = None
    for p in plain:
        if prev is None:
            k = rng.randrange(MOD)
            c = _enc_symbol(p, k, mode)
        else:
            if leak > 0 and rng.random() < leak:
                k = rng.randrange(MOD)
                c = _enc_symbol(p, k, mode)
            else:
                forbidden_k = _key_for_output(p, prev, mode)
                k = rng.randrange(MOD - 1)
                if k >= forbidden_k:
                    k += 1
                c = _enc_symbol(p, k, mode)
        out.append(c)
        prev = c
    return out


def apply_autokey_avoid(plain: Sequence[int], rule: str, leak: float,
                        rng: random.Random, random_shift: bool = False) -> List[int]:
    """Ciphertext autokey, then an output-stage doublet rule.

    Base encrypt is LPKnife ciphertext autokey (decrypt mode sub, random primer).
    """
    primer = [rng.randrange(MOD)]
    base = autokey_encrypt(plain, source='cipher', mode='sub', primer=primer)
    leak = float(leak)
    out = []
    prev = None
    for c in base:
        if prev is not None and c == prev:
            keep = leak > 0 and rng.random() < leak
            if not keep:
                if rule == 'increment':
                    shift = rng.randrange(1, MOD) if random_shift else 1
                    c = (c + shift) % MOD
                elif rule == 'skip':
                    # Skip: bump using a fresh random nonzero shift derived as
                    # "advance" of the autokey output (cannot consume an external
                    # tape without leaving autokey). Use +1 as the skip analogue
                    # only when a redraw is impossible; prefer redraw of this
                    # position from the remaining 28 runes.
                    c = rng.randrange(MOD - 1)
                    if c >= prev:
                        c += 1
                elif rule == 'forbidden':
                    c = rng.randrange(MOD - 1)
                    if c >= prev:
                        c += 1
        out.append(c)
        prev = c
    return out


def playfair_nodouble(plain: Sequence[int], rng: random.Random) -> List[int]:
    """Playfair-style digraphic encipher on 29 runes.

    Plaintext doubles are split with filler X (or F if the rune is already X).
    A random digraph table maps every pair to a pair of unequal runes, so no
    ciphertext digram is a double. Length is restored to len(plain) by dropping
    the extra filler outputs from the end, matching a solver who knows the
    original length. Adjacent doubles can still occur across pair boundaries.
    """
    src = [int(x) % MOD for x in plain]
    prepared = []
    i = 0
    while i < len(src):
        a = src[i]
        if i + 1 >= len(src):
            prepared.extend([a, PLAYFAIR_FILLER if a != PLAYFAIR_FILLER else PLAYFAIR_FILLER_ALT])
            break
        b = src[i + 1]
        if a == b:
            filler = PLAYFAIR_FILLER if a != PLAYFAIR_FILLER else PLAYFAIR_FILLER_ALT
            prepared.extend([a, filler])
            i += 1
        else:
            prepared.extend([a, b])
            i += 2
    # Random digraph table with no equal output pairs.
    table = {}
    for a in range(MOD):
        for b in range(MOD):
            c = rng.randrange(MOD)
            d = rng.randrange(MOD - 1)
            if d >= c:
                d += 1
            table[(a, b)] = (c, d)
    out = []
    for j in range(0, len(prepared) - 1, 2):
        c, d = table[(prepared[j], prepared[j + 1])]
        out.extend([c, d])
    return out[:len(plain)]


def enigma_derange(plain: Sequence[int], rng: random.Random) -> List[int]:
    """Enigma-style encipher: each position uses a random derangement, so
    c[i] != p[i]. Adjacent doublets are not suppressed."""
    out = []
    for p in plain:
        p = int(p) % MOD
        # Random derangement by cycle or rejection.
        while True:
            perm = list(range(MOD))
            rng.shuffle(perm)
            if all(perm[i] != i for i in range(MOD)):
                break
        out.append(perm[p])
    return out


def _make_rule_model(base: str, rule: str, leak: float = 0.0, random_shift: bool = False):
    leak = float(leak)

    def encrypt(plain, rng, ctx=None):
        n = len(plain)
        if base == 'autokey':
            return apply_autokey_avoid(plain, rule if rule != 'increment_rand' else 'increment',
                                       leak, rng, random_shift=(rule == 'increment_rand' or random_shift))
        if rule == 'forbidden':
            mode = 'sub' if base == 'otp' else rng.choice(('sub', 'add', 'beaufort'))
            return apply_forbidden_key(plain, mode, leak, rng)
        tape, mode = _base_keystreams(base, rng, n)
        if rule == 'skip':
            return apply_collision_skip(plain, tape, mode, leak, rng)
        if rule == 'increment':
            return apply_collision_increment(plain, tape, mode, leak, rng, random_shift=False)
        if rule == 'increment_rand':
            return apply_collision_increment(plain, tape, mode, leak, rng, random_shift=True)
        raise ValueError(rule)

    encrypt.__name__ = f'{base}_{rule}'
    return encrypt


# Hard (leak=0) models and named leak variants. Best-leak models are registered
# at fit time after the sweep.
HARD_SPECS = []
for _base in ('otp', 'prime', 'totient'):
    for _rule in ('skip', 'increment', 'increment_rand', 'forbidden'):
        HARD_SPECS.append((_base, _rule))
for _rule in ('skip', 'increment', 'increment_rand', 'forbidden'):
    HARD_SPECS.append(('autokey', _rule))


def register_doublet_models():
    names = []
    for base, rule in HARD_SPECS:
        name = f'{base}_{rule}'
        register_model(
            name, _make_rule_model(base, rule, leak=0.0),
            family='doublet_avoid',
            doc=f'{base} keystream with {rule} doublet avoidance (leak=0)',
        )
        names.append(name)
        # Partial model: leak drawn uniformly from LEAK_GRID each sample, so the
        # cloud covers rates between 0 and the base rate. Best leak is estimated
        # separately.
        def _partial(plain, rng, ctx=None, base=base, rule=rule):
            leak = rng.choice(LEAK_GRID)
            return _make_rule_model(base, rule, leak=leak)(plain, rng, ctx)
        pname = f'{base}_{rule}_leak'
        register_model(
            pname, _partial, family='doublet_avoid_leak',
            doc=f'{base} {rule} with leak drawn from {LEAK_GRID}',
        )
        names.append(pname)
    register_model(
        'playfair_nodouble', lambda plain, rng, ctx=None: playfair_nodouble(plain, rng),
        family='literature',
        doc='Playfair-style: no double-letter ciphertext digram (Wheatstone/Playfair)',
    )
    register_model(
        'enigma_derange', lambda plain, rng, ctx=None: enigma_derange(plain, rng),
        family='literature',
        doc='Enigma-style: no letter enciphers as itself (reflector derangement)',
    )
    names += ['playfair_nodouble', 'enigma_derange']
    return names


def doublet_model_names() -> List[str]:
    return register_doublet_models()


def make_leak_model(base: str, rule: str, leak: float):
    return _make_rule_model(base, rule, leak=float(leak))


def estimate_leak_rates(units, observed_rate: float, samples: int, seed: int,
                        plaintext_source: str = 'both') -> dict:
    """Sweep leak on each partial family; pick the leak whose mean doublet rate
    is closest to the observed rate. Also record the full sweep."""
    from .fingerprint import fingerprint

    def _page_seed(seed: int, label) -> int:
        s = str(label)
        acc = int(seed) & 0xFFFFFFFF
        for ch in s:
            acc = (acc * 131 + ord(ch)) & 0xFFFFFFFF
        return acc

    families = []
    for base, rule in HARD_SPECS:
        families.append((base, rule))
    rows = []
    best_overall = None
    for base, rule in families:
        sweep = []
        for leak in LEAK_GRID:
            rates = []
            fn = make_leak_model(base, rule, leak)
            for t in range(int(samples)):
                rng = random.Random(_page_seed(seed, f'leak:{base}:{rule}:{leak}:{t}'))
                pages = []
                for u in units:
                    n = len(u['runes'])
                    page_rng = random.Random(_page_seed(rng.randrange(1 << 30), u['label']))
                    plain = sample_plaintext(n, page_rng, source=plaintext_source)
                    cipher = fn(plain, page_rng, {})
                    pages.append(dict(runes=cipher, seps=u.get('seps'), page=u.get('page')))
                fp = fingerprint(pages)
                rates.append(fp['statistics']['doublets']['rate'])
            mean = sum(rates) / len(rates) if rates else None
            err = abs(mean - observed_rate) if mean is not None else None
            rec = dict(base=base, rule=rule, leak=leak, mean_doublet_rate=mean,
                       abs_error=err, samples=rates)
            sweep.append(rec)
        best = min(sweep, key=lambda r: (r['abs_error'] is None, r['abs_error'] or 9, r['leak']))
        row = dict(base=base, rule=rule, best_leak=best['leak'],
                   best_mean_doublet_rate=best['mean_doublet_rate'],
                   best_abs_error=best['abs_error'], sweep=sweep)
        rows.append(row)
        if best_overall is None or (best['abs_error'] is not None and
                                    best['abs_error'] < best_overall['best_abs_error']):
            best_overall = row
    return dict(
        observed_doublet_rate=observed_rate,
        leak_grid=list(LEAK_GRID),
        samples_per_leak=int(samples),
        seed=int(seed),
        families=rows,
        best=best_overall,
        note=('Best leak minimises |mean synthetic doublet rate - observed rate|. '
              'Information only.'),
    )


def format_leak_report(est: dict) -> str:
    lines = ['=== Leak-rate sweep (partial doublet avoidance) ===']
    lines.append(f"observed_doublet_rate={est.get('observed_doublet_rate')}  "
                 f"grid={est.get('leak_grid')}  samples_per_leak={est.get('samples_per_leak')}  "
                 f"seed={est.get('seed')}")
    best = est.get('best') or {}
    lines.append(
        f"best overall: base={best.get('base')}  rule={best.get('rule')}  "
        f"leak={best.get('best_leak')}  mean_rate={best.get('best_mean_doublet_rate')}  "
        f"abs_error={best.get('best_abs_error')}"
    )
    for fam in est.get('families') or []:
        lines.append(
            f"{fam['base']}_{fam['rule']}: best_leak={fam['best_leak']}  "
            f"mean_rate={fam['best_mean_doublet_rate']}  abs_error={fam['best_abs_error']}"
        )
        for s in fam['sweep']:
            lines.append(
                f"  leak={s['leak']:.2f}  mean_doublet_rate={s['mean_doublet_rate']}  "
                f"abs_error={s['abs_error']}  samples={s['samples']}"
            )
    lines.append(est.get('note') or '')
    return '\n'.join(lines)
