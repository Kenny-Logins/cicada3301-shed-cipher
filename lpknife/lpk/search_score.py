"""Fast fitness for unknown-key search.

Inner-loop scoring uses the same quadgram table as ``lpk.score.Scorer`` and the
same first-letter mapping of Gematria Primus runes. Optional crib and word
bonuses can be added. Full LPKnife scoring (NEAR-MISS, IoC, words, cribs) is
applied only to kept results.
"""
from __future__ import annotations

import functools
from typing import Iterable, List, Optional, Sequence

import numpy as np

from .data import LAT
from .score import CRIBS, GP_LETTER, scorer

MOD = 29


@functools.lru_cache(maxsize=1)
def quad_table() -> np.ndarray:
    """Precomputed English quadgram log-probabilities, shape (26**4,)."""
    return np.ascontiguousarray(scorer().quad, dtype=np.float64)


@functools.lru_cache(maxsize=1)
def gp_letter() -> np.ndarray:
    return np.ascontiguousarray(GP_LETTER, dtype=np.int64)


def latin_text(seq: Sequence[int]) -> str:
    return ''.join(LAT[int(v) % MOD] for v in seq)


def letters_of(seq: Sequence[int]) -> np.ndarray:
    arr = np.asarray(seq, dtype=np.int64)
    if arr.size == 0:
        return arr
    return gp_letter()[arr % MOD]


def quadgram_fast(seq: Sequence[int]) -> float:
    """Mean quadgram score of rune indices. Matches Scorer.quadgram on GP letters."""
    a = letters_of(seq)
    n = int(a.size)
    if n < 4:
        return -99.0
    q = quad_table()
    idx = a[:-3] * 17576 + a[1:-2] * 676 + a[2:-1] * 26 + a[3:]
    return float(q[idx].mean())


def crib_bonus_of(text: str, cribs: Optional[Iterable[str]] = None) -> float:
    """Sum of crib lengths found in the concatenated Latin text."""
    upper = ''.join(ch for ch in text.upper() if 'A' <= ch <= 'Z')
    total = 0.0
    for crib in (cribs if cribs is not None else CRIBS):
        c = ''.join(ch for ch in str(crib).upper() if 'A' <= ch <= 'Z')
        if c:
            total += len(c) * upper.count(c)
    return total


@functools.lru_cache(maxsize=1)
def _word_set():
    return scorer().words


def word_bonus_of(text: str, min_word: int = 4) -> float:
    """Total length of dictionary words found as substrings of the Latin text."""
    vocab = _word_set()
    ft = ''.join(ch for ch in text.upper() if 'A' <= ch <= 'Z')
    total = 0
    n = len(ft)
    max_w = 12
    for i in range(n):
        last = min(n, i + max_w)
        for j in range(i + min_word, last + 1):
            if ft[i:j] in vocab:
                total += j - i
    return float(total)


def fitness(
    seq: Sequence[int],
    crib_weight: float = 0.0,
    word_weight: float = 0.0,
    cribs: Optional[Sequence[str]] = None,
) -> float:
    """Quadgram fitness, plus optional crib/word bonuses. Higher is better."""
    fit = quadgram_fast(seq)
    if crib_weight or word_weight:
        text = latin_text(seq)
        if crib_weight:
            fit += float(crib_weight) * crib_bonus_of(text, cribs)
        if word_weight:
            fit += float(word_weight) * word_bonus_of(text)
    return fit


def parse_cribs(spec) -> Optional[List[str]]:
    if spec is None or spec is False:
        return None
    if spec is True:
        return list(CRIBS)
    if isinstance(spec, (list, tuple)):
        return [str(x) for x in spec if str(x).strip()]
    t = str(spec).strip()
    if not t or t.lower() in ('none', 'off', '0'):
        return None
    if t.lower() in ('default', 'cicada', 'all', '1', 'true', 'yes'):
        return list(CRIBS)
    return [p.strip() for p in t.replace(';', ',').split(',') if p.strip()]
