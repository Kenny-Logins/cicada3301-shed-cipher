"""The primes up to 3301 (the list the 2013 boot image printed): 464 = 16 x 29."""
import functools

LIMIT = 3301


@functools.lru_cache(maxsize=1)
def primes_to_3301():
    sieve = bytearray([1]) * (LIMIT + 1)
    sieve[:2] = b'\0\0'
    for p in range(2, int(LIMIT ** 0.5) + 1):
        if sieve[p]:
            sieve[p * p::p] = bytes(len(sieve[p * p::p]))
    return tuple(i for i, v in enumerate(sieve) if v)


@functools.lru_cache(maxsize=32)
def grid(layout='16x29', value='value'):
    """16x29: 16 rows of 29, filled left to right. 29x16: 29 rows of 16, filled left to right.
    columns: the 16x29 table turned on its side (row c = column c of 16x29).
    value: value (the prime) | gap (difference from the previous prime, first = 2) | index (1..464)."""
    ps = primes_to_3301()
    if value == 'value':
        seq = ps
    elif value == 'gap':
        seq = tuple(b - a for a, b in zip((0,) + ps, ps))
    elif value == 'index':
        seq = tuple(range(1, len(ps) + 1))
    else:
        raise ValueError('value must be value, gap or index')
    if layout == '16x29':
        return tuple(seq[r * 29:(r + 1) * 29] for r in range(16))
    if layout == '29x16':
        return tuple(seq[r * 16:(r + 1) * 16] for r in range(29))
    if layout == 'columns':
        return tuple(seq[c::29] for c in range(29))
    raise ValueError('layout must be 16x29, 29x16 or columns')
