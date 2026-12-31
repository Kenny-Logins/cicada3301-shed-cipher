"""Pluggable key spaces for unknown-key search.

Each space can draw a random key, propose a neighbour, decrypt ciphertext, and
(for tests) encrypt plaintext. Decrypt matches the corresponding LPKnife steps
where those steps exist: Vigenere/Beaufort, autokey, columnar, and the per-loop
skip stack.
"""
from __future__ import annotations

from typing import Any, List, Sequence

import numpy as np

from .data import LAT
from .search_score import MOD, latin_text
from .stack import apply_loop, apply_mode, apply_pretransform, parse_mode, parse_policy, parse_transform

Key = Any


def _as_int_list(seq: Sequence[int]) -> List[int]:
    return [int(x) % MOD for x in seq]


def parse_length_spec(spec, default=7) -> List[int]:
    """7 | 4..8 | 4,6,8 -> list of lengths."""
    if spec is None:
        return [int(default)]
    if isinstance(spec, (list, tuple)):
        out = [int(x) for x in spec]
        if not out:
            raise ValueError('empty length list')
        return out
    if isinstance(spec, int) and not isinstance(spec, bool):
        return [int(spec)]
    t = str(spec).strip()
    if not t:
        return [int(default)]
    if '..' in t:
        a, _, rest = t.partition('..')
        b, _, step = rest.partition('/')
        start, stop = int(a), int(b)
        stride = int(step) if step else 1
        if stride < 1:
            raise ValueError('length step must be >= 1')
        if start > stop:
            start, stop = stop, start
        return list(range(start, stop + 1, stride))
    if ',' in t:
        return [int(x) for x in t.split(',') if x.strip()]
    return [int(t)]


def parse_modes(spec) -> List[str]:
    if spec is None:
        return ['sub']
    if isinstance(spec, (list, tuple)):
        items = [str(x) for x in spec]
    else:
        t = str(spec).strip().lower()
        if t in ('all', '*'):
            return ['sub', 'add', 'beaufort']
        items = [p.strip() for p in t.replace('+', ',').split(',') if p.strip()]
    out = []
    for m in items:
        if m in ('all', '*'):
            out.extend(['sub', 'add', 'beaufort'])
        else:
            out.append(parse_mode(m))
    # unique, keep order
    seen = []
    for m in out:
        if m not in seen:
            seen.append(m)
    if not seen:
        raise ValueError('need at least one mode')
    return seen


class KeySpace:
    """Base class. Subclasses implement random_key, neighbour, decrypt, encrypt."""

    name = 'base'
    preserves_positions = True

    def __init__(self, **params):
        self.params = dict(params)

    def spec(self) -> dict:
        return dict(space=self.name, **self.params)

    def random_key(self, rng) -> Key:
        raise NotImplementedError

    def neighbour(self, key: Key, rng) -> Key:
        raise NotImplementedError

    def decrypt(self, cipher: Sequence[int], key: Key) -> List[int]:
        raise NotImplementedError

    def encrypt(self, plain: Sequence[int], key: Key) -> List[int]:
        raise NotImplementedError

    def key_id(self, key: Key) -> str:
        return repr(key)

    def format_key(self, key: Key) -> str:
        return self.key_id(key)

    def as_steps(self, key: Key) -> List[dict]:
        return [{'step': 'search', 'params': {**self.spec(), 'key': self.format_key(key)}}]

    def copy_key(self, key: Key) -> Key:
        if isinstance(key, np.ndarray):
            return key.copy()
        if isinstance(key, list):
            return [self.copy_key(x) if isinstance(x, (list, tuple, np.ndarray)) else x for x in key]
        if isinstance(key, tuple):
            return tuple(self.copy_key(x) if isinstance(x, (list, tuple, np.ndarray)) else x for x in key)
        return key


def _mode_decrypt(c: np.ndarray, k: np.ndarray, mode: str) -> np.ndarray:
    if mode == 'sub':
        return (c - k) % MOD
    if mode == 'add':
        return (c + k) % MOD
    return (k - c) % MOD


def _mode_encrypt(p: np.ndarray, k: np.ndarray, mode: str) -> np.ndarray:
    if mode == 'sub':
        return (p + k) % MOD
    if mode == 'add':
        return (p - k) % MOD
    return (k - p) % MOD


class VigenereSpace(KeySpace):
    """Periodic Vigenere / Beaufort key of fixed length, one or more modes."""

    name = 'vigenere'
    preserves_positions = True

    def __init__(self, length=7, mode='sub'):
        lengths = parse_length_spec(length, 7)
        if len(lengths) != 1:
            raise ValueError('VigenereSpace takes one length; search each length separately')
        L = int(lengths[0])
        if L < 1:
            raise ValueError('Vigenere length must be >= 1')
        modes = parse_modes(mode)
        super().__init__(length=L, mode='+'.join(modes) if len(modes) > 1 else modes[0])
        self.length = L
        self.modes = modes

    def random_key(self, rng) -> Key:
        mode = self.modes[int(rng.randrange(len(self.modes)))]
        key = np.array([rng.randrange(MOD) for _ in range(self.length)], dtype=np.int64)
        return (mode, key)

    def neighbour(self, key: Key, rng) -> Key:
        mode, arr = key
        arr = arr.copy()
        if len(self.modes) > 1 and rng.random() < 0.08:
            mode = self.modes[int(rng.randrange(len(self.modes)))]
        else:
            i = int(rng.randrange(self.length))
            arr[i] = rng.randrange(MOD)
        return (mode, arr)

    def decrypt(self, cipher: Sequence[int], key: Key) -> List[int]:
        mode, arr = key
        c = np.asarray(cipher, dtype=np.int64)
        n = c.size
        ks = np.resize(np.asarray(arr, dtype=np.int64), n)
        return _mode_decrypt(c, ks, mode).tolist()

    def encrypt(self, plain: Sequence[int], key: Key) -> List[int]:
        mode, arr = key
        p = np.asarray(plain, dtype=np.int64)
        n = p.size
        ks = np.resize(np.asarray(arr, dtype=np.int64), n)
        return _mode_encrypt(p, ks, mode).tolist()

    def key_id(self, key: Key) -> str:
        mode, arr = key
        return mode + ':' + ','.join(str(int(x)) for x in arr)

    def format_key(self, key: Key) -> str:
        mode, arr = key
        latin = latin_text(arr)
        idx = '-'.join(str(int(x)) for x in arr)
        return f'mode={mode} length={self.length} latin={latin} indices={idx}'

    def as_steps(self, key: Key) -> List[dict]:
        mode, arr = key
        word = latin_text(arr)
        if mode == 'beaufort':
            return [{'step': 'beaufort', 'params': {'key': word}}]
        return [{'step': 'vigenere', 'params': {'key': word, 'op': mode}}]


class SubstitutionSpace(KeySpace):
    """Monoalphabetic substitution: key[c] = plaintext rune for ciphertext rune c."""

    name = 'substitution'
    preserves_positions = True

    def __init__(self):
        super().__init__()

    def random_key(self, rng) -> Key:
        perm = list(range(MOD))
        rng.shuffle(perm)
        return np.array(perm, dtype=np.int64)

    def neighbour(self, key: Key, rng) -> Key:
        arr = np.array(key, dtype=np.int64, copy=True)
        i, j = rng.sample(range(MOD), 2)
        arr[i], arr[j] = arr[j], arr[i]
        # Occasionally swap three entries so the walk can leave a 2-cycle rut.
        if rng.random() < 0.15:
            k = rng.randrange(MOD)
            arr[j], arr[k] = arr[k], arr[j]
        return arr

    def polish(self, cipher: Sequence[int], key: Key, fitness_fn) -> Key:
        """Steepest-ascent pairwise swaps. Used after a restart."""
        arr = np.array(key, dtype=np.int64, copy=True)
        best = float(fitness_fn(self.decrypt(cipher, arr)))
        improved = True
        while improved:
            improved = False
            pick = None
            pick_fit = best
            for i in range(MOD):
                for j in range(i + 1, MOD):
                    arr[i], arr[j] = arr[j], arr[i]
                    fit = float(fitness_fn(self.decrypt(cipher, arr)))
                    arr[i], arr[j] = arr[j], arr[i]
                    if fit > pick_fit + 1e-15:
                        pick_fit = fit
                        pick = (i, j)
            if pick is not None:
                i, j = pick
                arr[i], arr[j] = arr[j], arr[i]
                best = pick_fit
                improved = True
        # Rare ciphertext symbols are weakly constrained; try reassigning them.
        counts = [0] * MOD
        for x in cipher:
            counts[int(x) % MOD] += 1
        rare = [i for i in range(MOD) if 0 < counts[i] <= 3]
        improved = True
        while improved and rare:
            improved = False
            pick = None
            pick_fit = best
            for i in rare:
                for j in range(MOD):
                    if i == j:
                        continue
                    arr[i], arr[j] = arr[j], arr[i]
                    fit = float(fitness_fn(self.decrypt(cipher, arr)))
                    arr[i], arr[j] = arr[j], arr[i]
                    if fit > pick_fit + 1e-15:
                        pick_fit = fit
                        pick = (i, j)
            if pick is not None:
                i, j = pick
                arr[i], arr[j] = arr[j], arr[i]
                best = pick_fit
                improved = True
        return arr

    def decrypt(self, cipher: Sequence[int], key: Key) -> List[int]:
        c = np.asarray(cipher, dtype=np.int64)
        return np.asarray(key, dtype=np.int64)[c % MOD].tolist()

    def encrypt(self, plain: Sequence[int], key: Key) -> List[int]:
        inv = np.empty(MOD, dtype=np.int64)
        inv[np.asarray(key, dtype=np.int64)] = np.arange(MOD)
        p = np.asarray(plain, dtype=np.int64)
        return inv[p % MOD].tolist()

    def key_id(self, key: Key) -> str:
        return ','.join(str(int(x)) for x in key)

    def format_key(self, key: Key) -> str:
        mapping = ' '.join(f'{LAT[i]}->{LAT[int(key[i])]}' for i in range(MOD))
        idx = '-'.join(str(int(x)) for x in key)
        return f'substitution map {mapping} indices={idx}'

    def as_steps(self, key: Key) -> List[dict]:
        return [{'step': 'search', 'params': {'space': 'substitution', 'key': self.key_id(key)}}]


def columnar_encrypt(plain: Sequence[int], order: Sequence[int]) -> List[int]:
    """Write rows, read columns in ``order``. Matches the columnar step mode=read."""
    cols = len(order)
    n = len(plain)
    return [int(plain[i]) for c in order for i in range(int(c), n, cols)]


def columnar_decrypt(cipher: Sequence[int], order: Sequence[int]) -> List[int]:
    cols = len(order)
    n = len(cipher)
    read_order = [i for c in order for i in range(int(c), n, cols)]
    plain = [0] * n
    for new, old in enumerate(read_order):
        plain[old] = int(cipher[new])
    return plain


class ColumnarSpace(KeySpace):
    """Columnar transposition with a permutation key of fixed length."""

    name = 'columnar'
    preserves_positions = False

    def __init__(self, length=6):
        lengths = parse_length_spec(length, 6)
        if len(lengths) != 1:
            raise ValueError('ColumnarSpace takes one length; search each length separately')
        L = int(lengths[0])
        if L < 2:
            raise ValueError('columnar length must be >= 2')
        super().__init__(length=L)
        self.length = L

    def random_key(self, rng) -> Key:
        order = list(range(self.length))
        rng.shuffle(order)
        return tuple(order)

    def neighbour(self, key: Key, rng) -> Key:
        order = list(key)
        i, j = rng.sample(range(self.length), 2)
        order[i], order[j] = order[j], order[i]
        return tuple(order)

    def decrypt(self, cipher: Sequence[int], key: Key) -> List[int]:
        return columnar_decrypt(cipher, key)

    def encrypt(self, plain: Sequence[int], key: Key) -> List[int]:
        return columnar_encrypt(plain, key)

    def key_id(self, key: Key) -> str:
        return '-'.join(str(int(x)) for x in key)

    def format_key(self, key: Key) -> str:
        return f'columnar length={self.length} order={self.key_id(key)}'

    def as_steps(self, key: Key) -> List[dict]:
        return [{'step': 'columnar', 'params': {'cols': self.length, 'mode': 'undo', 'key': self.key_id(key)}}]


class SubTransSpace(KeySpace):
    """Substitution then columnar transposition.

    Encrypt: substitute, then transpose. Decrypt: undo transposition, then
    undo substitution.
    """

    name = 'sub_trans'
    preserves_positions = False

    def __init__(self, length=6):
        lengths = parse_length_spec(length, 6)
        if len(lengths) != 1:
            raise ValueError('SubTransSpace takes one length; search each length separately')
        L = int(lengths[0])
        if L < 2:
            raise ValueError('columnar length must be >= 2')
        super().__init__(length=L)
        self.length = L
        self._sub = SubstitutionSpace()
        self._col = ColumnarSpace(L)

    def random_key(self, rng) -> Key:
        return (self._sub.random_key(rng), self._col.random_key(rng))

    def neighbour(self, key: Key, rng) -> Key:
        sub, col = key
        if rng.random() < 0.7:
            return (self._sub.neighbour(sub, rng), col)
        return (sub, self._col.neighbour(col, rng))

    def decrypt(self, cipher: Sequence[int], key: Key) -> List[int]:
        sub, col = key
        mid = self._col.decrypt(cipher, col)
        return self._sub.decrypt(mid, sub)

    def encrypt(self, plain: Sequence[int], key: Key) -> List[int]:
        sub, col = key
        mid = self._sub.encrypt(plain, sub)
        return self._col.encrypt(mid, col)

    def key_id(self, key: Key) -> str:
        sub, col = key
        return self._sub.key_id(sub) + '|' + self._col.key_id(col)

    def format_key(self, key: Key) -> str:
        sub, col = key
        return self._sub.format_key(sub) + ' ; ' + self._col.format_key(col)

    def as_steps(self, key: Key) -> List[dict]:
        sub, col = key
        return [
            {'step': 'columnar', 'params': {'cols': self.length, 'mode': 'undo', 'key': self._col.key_id(col)}},
            {'step': 'search', 'params': {'space': 'substitution', 'key': self._sub.key_id(sub)}},
        ]


def autokey_decrypt(cipher: Sequence[int], primer: Sequence[int], source='cipher', op='sub', plus=0) -> List[int]:
    """Match lpk.steps_key.autokey."""
    pr = [int(x) % MOD for x in primer]
    lag = len(pr) or 1
    out = []
    data = [int(x) % MOD for x in cipher]
    for i, c in enumerate(data):
        if i < lag:
            out.append(apply_mode(op, c, pr[i]) if pr else c)
            continue
        prev = data[i - lag] if source == 'cipher' else out[i - lag]
        out.append(apply_mode(op, c, (prev + plus) % MOD))
    return out


def autokey_encrypt(plain: Sequence[int], primer: Sequence[int], source='cipher', op='sub', plus=0) -> List[int]:
    pr = [int(x) % MOD for x in primer]
    lag = len(pr) or 1
    p = [int(x) % MOD for x in plain]
    out = []
    op = parse_mode(op)
    for i, pt in enumerate(p):
        if i < lag:
            k = pr[i] if pr else 0
            if not pr:
                out.append(pt)
                continue
        else:
            prev = out[i - lag] if source == 'cipher' else p[i - lag]
            k = (prev + plus) % MOD
        if op == 'sub':
            out.append((pt + k) % MOD)
        elif op == 'add':
            out.append((pt - k) % MOD)
        else:
            out.append((k - pt) % MOD)
    return out


class AutokeySpace(KeySpace):
    """Autokey with an unknown primer of fixed length."""

    name = 'autokey'
    preserves_positions = True

    def __init__(self, length=7, mode='sub', source='cipher', plus=0):
        lengths = parse_length_spec(length, 7)
        if len(lengths) != 1:
            raise ValueError('AutokeySpace takes one primer length; search each length separately')
        L = int(lengths[0])
        if L < 1:
            raise ValueError('autokey primer length must be >= 1')
        modes = parse_modes(mode)
        src = str(source).strip().lower()
        if src not in ('cipher', 'plain'):
            raise ValueError('autokey source must be cipher or plain')
        super().__init__(length=L, mode='+'.join(modes) if len(modes) > 1 else modes[0], source=src, plus=int(plus))
        self.length = L
        self.modes = modes
        self.source = src
        self.plus = int(plus)

    def random_key(self, rng) -> Key:
        mode = self.modes[int(rng.randrange(len(self.modes)))]
        primer = tuple(rng.randrange(MOD) for _ in range(self.length))
        return (mode, primer)

    def neighbour(self, key: Key, rng) -> Key:
        mode, primer = key
        primer = list(primer)
        if len(self.modes) > 1 and rng.random() < 0.08:
            mode = self.modes[int(rng.randrange(len(self.modes)))]
        else:
            i = int(rng.randrange(self.length))
            primer[i] = rng.randrange(MOD)
        return (mode, tuple(primer))

    def decrypt(self, cipher: Sequence[int], key: Key) -> List[int]:
        mode, primer = key
        return autokey_decrypt(cipher, primer, source=self.source, op=mode, plus=self.plus)

    def encrypt(self, plain: Sequence[int], key: Key) -> List[int]:
        mode, primer = key
        return autokey_encrypt(plain, primer, source=self.source, op=mode, plus=self.plus)

    def key_id(self, key: Key) -> str:
        mode, primer = key
        return mode + ':' + ','.join(str(int(x)) for x in primer)

    def format_key(self, key: Key) -> str:
        mode, primer = key
        return (f'autokey mode={mode} source={self.source} plus={self.plus} '
                f'primer={latin_text(primer)} indices={"-".join(str(int(x)) for x in primer)}')

    def as_steps(self, key: Key) -> List[dict]:
        mode, primer = key
        return [{'step': 'autokey', 'params': {
            'source': self.source, 'op': mode, 'plus': self.plus, 'primer': latin_text(primer),
        }}]


def _invert_mode(mode: str, plain: int, k: int) -> int:
    """Cipher rune x such that apply_mode(mode, x, k) == plain."""
    mode = parse_mode(mode)
    if mode == 'sub':
        return (plain + k) % MOD
    if mode == 'add':
        return (plain - k) % MOD
    return (k - plain) % MOD


def stack_encrypt(plain, keys, modes, offsets, skip_rune, policy, transform='none', caesar=0) -> List[int]:
    """Inverse of a per-loop skip stack. Skip is decided on each loop's input."""
    nloops = len(keys)
    modes = [parse_mode(m) for m in modes]
    policy = parse_policy(policy)
    current = [int(x) % MOD for x in plain]
    # invert loops from last to first
    for i in range(nloops - 1, -1, -1):
        key = [int(x) % MOD for x in keys[i]]
        mode = modes[i]
        off = int(offsets[i]) % len(key)
        use_skip = policy == 'every' or (policy == 'first' and i == 0) or (policy == 'last' and i == nloops - 1)
        r = None if not use_skip else int(skip_rune)
        inp = []
        j = 0
        L = len(key)
        for p in current:
            p = int(p) % MOD
            if r is not None and p == r:
                # Prefer a non-skip inverse when it does not land on r; otherwise skip.
                k = key[(off + j) % L]
                cand = _invert_mode(mode, p, k)
                if cand != r:
                    inp.append(cand)
                    j += 1
                else:
                    inp.append(r)
            else:
                k = key[(off + j) % L]
                cand = _invert_mode(mode, p, k)
                if r is not None and cand == r:
                    raise ValueError('stack encrypt hit an ambiguous skip position')
                inp.append(cand)
                j += 1
        current = inp
    kind, shift = parse_transform(transform, caesar)
    if kind == 'atbash':
        current = [(MOD - 1 - x) % MOD for x in current]
    elif kind == 'caesar':
        current = [(x - shift) % MOD for x in current]
    return current


def stack_decrypt(cipher, keys, modes, offsets, skip_rune, policy, transform='none', caesar=0) -> List[int]:
    kind, shift = parse_transform(transform, caesar)
    current = apply_pretransform(cipher, kind if kind != 'caesar' else shift, shift)
    nloops = len(keys)
    policy = parse_policy(policy)
    r = int(skip_rune)
    for i, (key, mode, off) in enumerate(zip(keys, modes, offsets)):
        use = None
        if policy == 'every' or (policy == 'first' and i == 0) or (policy == 'last' and i == nloops - 1):
            use = r
        current = apply_loop(current, key, mode, off, use)
    return current


class StackSpace(KeySpace):
    """Per-loop skip stack with unknown short keys and a fixed or searched skip rune."""

    name = 'stack'
    preserves_positions = True

    def __init__(self, length=3, loops=1, mode='sub', policy='every', skip_rune=0,
                 search_skip=False, transform='none', caesar=0, offsets=0):
        lengths = parse_length_spec(length, 3)
        if len(lengths) != 1:
            raise ValueError('StackSpace takes one key length; search each length separately')
        L = int(lengths[0])
        n = int(loops)
        if L < 1 or n < 1:
            raise ValueError('stack key length and loops must be >= 1')
        modes = parse_modes(mode)
        if len(modes) == 1:
            mode_list = modes * n
        elif len(modes) == n:
            mode_list = modes
        else:
            raise ValueError('stack mode must be one value or one per loop')
        policy = parse_policy(policy)
        search_skip = bool(search_skip) or str(skip_rune).strip().lower() in ('all', '*', 'search')
        r = 0 if search_skip else int(skip_rune)
        if not search_skip and not 0 <= r < MOD:
            raise ValueError('skip rune must be 0..28')
        if isinstance(offsets, str):
            off_items = [int(x) for x in offsets.replace('+', ',').split(',') if x.strip()]
        elif isinstance(offsets, (list, tuple)):
            off_items = [int(x) for x in offsets]
        else:
            off_items = [int(offsets)]
        if len(off_items) == 1:
            off_items = off_items * n
        if len(off_items) != n:
            raise ValueError('stack offsets must be one value or one per loop')
        kind, shift = parse_transform(transform, caesar)
        super().__init__(
            length=L, loops=n, mode='+'.join(mode_list), policy=policy,
            skip_rune=('all' if search_skip else r), search_skip=search_skip,
            transform=kind if kind != 'caesar' else f'caesar{shift}', caesar=shift,
            offsets='+'.join(map(str, off_items)),
        )
        self.length = L
        self.loops = n
        self.modes = mode_list
        self.policy = policy
        self.search_skip = search_skip
        self.skip_rune = r
        self.transform = kind if kind != 'caesar' else shift
        self.caesar = shift
        self.offsets = off_items

    def random_key(self, rng) -> Key:
        keys = tuple(tuple(rng.randrange(MOD) for _ in range(self.length)) for _ in range(self.loops))
        r = rng.randrange(MOD) if self.search_skip else self.skip_rune
        return (keys, r)

    def neighbour(self, key: Key, rng) -> Key:
        keys, r = key
        keys = [list(k) for k in keys]
        if self.search_skip and self.policy != 'none' and rng.random() < 0.12:
            r = rng.randrange(MOD)
        else:
            li = int(rng.randrange(self.loops))
            ki = int(rng.randrange(self.length))
            keys[li][ki] = rng.randrange(MOD)
        return (tuple(tuple(k) for k in keys), int(r))

    def decrypt(self, cipher: Sequence[int], key: Key) -> List[int]:
        keys, r = key
        return stack_decrypt(
            cipher, keys, self.modes, self.offsets, r, self.policy,
            transform=self.transform if not isinstance(self.transform, int) else self.transform,
            caesar=self.caesar,
        )

    def encrypt(self, plain: Sequence[int], key: Key) -> List[int]:
        keys, r = key
        return stack_encrypt(
            plain, keys, self.modes, self.offsets, r, self.policy,
            transform=self.transform if not isinstance(self.transform, int) else self.transform,
            caesar=self.caesar,
        )

    def key_id(self, key: Key) -> str:
        keys, r = key
        body = '+'.join(','.join(str(int(x)) for x in k) for k in keys)
        return f'{body}|r={r}'

    def format_key(self, key: Key) -> str:
        keys, r = key
        words = '+'.join(latin_text(k) for k in keys)
        idx = '+'.join('-'.join(str(int(x)) for x in k) for k in keys)
        rtxt = '-' if self.policy == 'none' else str(r)
        return (f'stack keys={words} indices={idx} modes={"+".join(self.modes)} '
                f'policy={self.policy} r={rtxt} offsets={"+".join(map(str, self.offsets))}')

    def as_steps(self, key: Key) -> List[dict]:
        keys, r = key
        return [{'step': 'stack', 'params': {
            'keys': '+'.join(latin_text(k) for k in keys),
            'modes': '+'.join(self.modes),
            'offsets': '+'.join(map(str, self.offsets)),
            'policy': self.policy,
            'r': int(r),
            'transform': self.params.get('transform', 'none'),
        }}]


SPACE_NAMES = ('vigenere', 'substitution', 'columnar', 'sub_trans', 'autokey', 'stack')

_ALIASES = {
    'vigenere': 'vigenere', 'vigenère': 'vigenere', 'vig': 'vigenere', 'beaufort': 'vigenere',
    'substitution': 'substitution', 'mono': 'substitution', 'monoalphabetic': 'substitution',
    'columnar': 'columnar', 'transposition': 'columnar',
    'sub_trans': 'sub_trans', 'sub+trans': 'sub_trans', 'substitution_transposition': 'sub_trans',
    'combo': 'sub_trans',
    'autokey': 'autokey',
    'stack': 'stack', 'skip_stack': 'stack',
}


def canonical_space_name(name: str) -> str:
    t = str(name).strip().lower().replace('-', '_')
    if t not in _ALIASES:
        raise ValueError(f'unknown key space {name!r}; use one of {", ".join(SPACE_NAMES)}')
    return _ALIASES[t]


def make_space(name: str, **params) -> KeySpace:
    name = canonical_space_name(name)
    if name == 'vigenere':
        mode = params.get('mode', 'beaufort' if str(params.get('_alias', '')).lower() == 'beaufort' else 'sub')
        return VigenereSpace(length=params.get('length', 7), mode=mode)
    if name == 'substitution':
        return SubstitutionSpace()
    if name == 'columnar':
        return ColumnarSpace(length=params.get('length', 6))
    if name == 'sub_trans':
        return SubTransSpace(length=params.get('length', 6))
    if name == 'autokey':
        return AutokeySpace(
            length=params.get('length', 7), mode=params.get('mode', 'sub'),
            source=params.get('source', 'cipher'), plus=params.get('plus', 0),
        )
    if name == 'stack':
        skip = params.get('skip_rune', params.get('r', 0))
        search_skip = bool(params.get('search_skip', False))
        return StackSpace(
            length=params.get('length', 3), loops=params.get('loops', 1),
            mode=params.get('mode', 'sub'), policy=params.get('policy', 'every'),
            skip_rune=skip, search_skip=search_skip,
            transform=params.get('transform', 'none'), caesar=params.get('caesar', 0),
            offsets=params.get('offsets', 0),
        )
    raise ValueError(f'unknown key space {name!r}')


def space_from_spec(spec: dict) -> KeySpace:
    d = dict(spec)
    name = d.pop('space')
    return make_space(name, **d)


def expand_spaces(name: str, length=None, mode='sub', **params) -> List[KeySpace]:
    """Build one space per length in a range. Other parameters stay fixed."""
    cname = canonical_space_name(name)
    if cname == 'substitution':
        return [make_space(cname)]
    default_len = {'vigenere': 7, 'columnar': 6, 'sub_trans': 6, 'autokey': 7, 'stack': 3}[cname]
    lengths = parse_length_spec(length, default_len)
    out = []
    for L in lengths:
        kw = dict(params)
        kw['length'] = L
        kw['mode'] = mode
        out.append(make_space(cname, **kw))
    return out
