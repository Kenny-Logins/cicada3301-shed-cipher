"""Schemes built on the 464 primes up to 3301 arranged as a table."""
from .core import step, Stream
from .primes import grid, primes_to_3301
from .steps_key import _op, _apply_key, load_key_bytes

ROWMODES = ('fixed', 'cycle', 'diag', 'line', 'word', 'page')


def walk(s, rowmode, row, nrows, reset='none'):
    """For each position -> (row number, column counter). This is the hand rule for picking a table cell.
    fixed: always row, read across and repeat      cycle: read the whole table row after row, starting at row
    diag: down one row and right one cell each rune line / word: next row for each line / word, restart at column 0
    page: row + page number (first page of a joined unit)"""
    if rowmode not in ROWMODES:
        raise ValueError('rowmode must be ' + ' | '.join(ROWMODES))
    n = len(s.data)
    if rowmode in ('line', 'word') and not s.seps:
        raise ValueError(f'rowmode={rowmode} needs page delimiters')
    if rowmode == 'page' and s.page is None:
        raise ValueError('rowmode=page needs a page number')
    out, line, word, j = [], 0, 0, 0
    for i in range(n):
        if i and s.seps:
            x = s.seps[i - 1]
            if '/' in x:
                line += 1
                if rowmode == 'line':
                    j = 0
            if any(c in x for c in '-.&$§'):
                word += 1
                if rowmode == 'word':
                    j = 0
        r = {'fixed': row, 'cycle': row, 'diag': row + i, 'line': row + line, 'word': row + word,
             'page': row + (s.page or 0)}[rowmode]
        out.append((r % nrows, j))
        j += 1
    return out


def cell(g, rowmode, row, r, j):
    if rowmode == 'cycle':
        C = len(g[0])
        k = row * C + j
        return g[(k // C) % len(g)][k % C]
    return g[r][j % len(g[r])]


COMMON = {'layout': ('16x29', '16x29 | 29x16 | columns'), 'row': (0, 'table row (0-based)'),
          'rowmode': ('fixed', ' | '.join(ROWMODES)), 'value': ('value', 'value | gap | index')}


@step('primegrid', 'primes', params={**COMMON, 'op': ('sub', 'sub | add | beaufort | xor'),
      'fskip': ('none', 'none | all (F left as F, no key used)'), 'reverse': (False, 'read each row right to left'),
      'm': (29, 'modulus: 29 runes, 12 notes, 256 bytes')})
def primegrid(s, layout, row, rowmode, value, op, fskip, reverse, m):
    """A row of the prime table is the key: Vigenere (sub/add) or Beaufort."""
    g = grid(layout, value)
    if reverse:
        g = tuple(r[::-1] for r in g)
    cells = walk(s, rowmode, row, len(g))
    out, skipped, prev_line_j = [], 0, None
    for i, (c, (r, j)) in enumerate(zip(s.data, cells)):
        if j == 0:
            skipped = 0
        if (fskip == 'all' or fskip is True) and c == 0:
            out.append(c); skipped += 1; continue
        out.append(_op(c, cell(g, rowmode, row, r, j - skipped), op, m))
    return s.but(data=out, mod=m, tag=(s.tag if m == s.mod else 'value'))


@step('primesub', 'primes', params={'row': (0, 'row of the 16x29 table'), 'rowmode': ('fixed', 'fixed | diag | line | word | page'),
      'by': ('mod29', 'sort the row by mod29 | mod12 | last_digit | gap'), 'direction': ('decrypt', 'decrypt | encrypt')})
def primesub(s, row, rowmode, by, direction):
    """A row of 29 primes becomes a shuffled 29-letter alphabet: rank the 29 cells (ties: smaller prime first)."""
    g, gaps = grid('16x29'), grid('16x29', 'gap')
    keyf = {'mod29': lambda r, c: g[r][c] % 29, 'mod12': lambda r, c: g[r][c] % 12,
            'last_digit': lambda r, c: g[r][c] % 10, 'gap': lambda r, c: gaps[r][c]}[by]
    if rowmode == 'cycle':
        raise ValueError('primesub rowmode: fixed, diag, line, word or page')
    cache = {}
    out = []
    for v, (r, _) in zip(s.data, walk(s, rowmode, row, 16)):
        if r not in cache:
            enc = sorted(range(29), key=lambda c: (keyf(r, c), c))       # alphabet in sorted order
            dec = [0] * 29
            for new, old in enumerate(enc):
                dec[old] = new
            cache[r] = (enc, dec)
        if not 0 <= v < 29:
            raise ValueError('primesub needs rune values 0..28')
        out.append(cache[r][0][v] if direction == 'encrypt' else cache[r][1][v])
    return s.but(data=out, mod=29)


@step('primelookup', 'primes', params={**COMMON, 'm': (29, 'reduce the looked-up number mod m')})
def primelookup(s, layout, row, rowmode, value, m):
    """Rune value v picks a cell: 16x29: v-th prime of the row. 29x16/columns: row v of the table, 'row' picks the column.
    Several runes can give the same result, so this reads one way only."""
    g = grid(layout, value)
    R, C = len(g), len(g[0])
    out = []
    for v, (r, _) in zip(s.data, walk(s, rowmode, row, R if C == 29 else C)):
        if not 0 <= v < 29:
            raise ValueError('primelookup needs rune values 0..28')
        out.append((g[r][v] if C == 29 else g[v][r]) % m)
    return s.but(data=out, mod=m, tag='value')


@step('primeperm', 'primes', accepts=('num', 'bytes', 'bits', 'text'), params={'row': (0, 'row of the 16x29 table'),
      'kind': ('block', 'block (shuffle inside each 29) | columnar (29 columns read in key order)'),
      'by': (29, 'order the 29 cells by prime mod this'), 'mode': ('undo', 'undo | apply')})
def primeperm(s, row, kind, by, mode):
    """Transposition: the sort order of a prime row is the reading order."""
    r = grid('16x29')[row % 16]
    order29 = sorted(range(29), key=lambda c: (r[c] % by, c))
    n = len(s.data)
    if kind == 'block':
        order = [b + c for b in range(0, n, 29) for c in order29 if b + c < n]
    elif kind == 'columnar':
        order = [i for c in order29 for i in range(c, n, 29)]
    else:
        raise ValueError('kind must be block or columnar')
    if mode == 'undo':
        inv = [0] * n
        for new, old in enumerate(order):
            inv[old] = new
        order = inv
    d = [s.data[i] for i in order]
    if s.kind == 'bytes':
        d = bytes(d)
    elif s.kind == 'text':
        d = ''.join(d)
    return s.but(data=d)


@step('primeoffset', 'primes', accepts=('num', 'bytes'), params={'file': ('761', '761 | interconnectedness | hex:.. | path'),
      'row': (None, 'table row; default all 464 primes in order'), 'base': (0, 'added to every offset (scan it)'),
      'scale': (1, 'offset = base + scale * prime'), 'cumulative': (False, 'offsets are running totals of the primes'),
      'op': ('xor', 'xor | add | sub | take (output the file bytes) | book (rune v -> byte at the v-th prime of the row)'),
      'm': (29, 'modulus for rune streams')})
def primeoffset(s, file, row, base, scale, cumulative, op, m):
    """Primes are positions inside a file."""
    kb = load_key_bytes(file)
    ps = list(grid('16x29')[row % 16]) if row is not None else list(primes_to_3301())
    if cumulative:
        t, acc = 0, []
        for p in ps:
            t += p; acc.append(t)
        ps = acc
    at = [base + scale * p for p in ps]
    if not at or min(at) < 0 or max(at) >= len(kb):
        raise ValueError('a prime offset falls outside the file')
    if op == 'book':
        if s.kind != 'num' or row is None or any(not 0 <= v < 29 for v in s.data):
            raise ValueError('book needs rune values and a row')
        return Stream('bytes', bytes(kb[at[v]] for v in s.data), tag='book', page=s.page)
    k = [kb[at[i % len(at)]] for i in range(len(s.data))]
    if op == 'take':
        return Stream('bytes', bytes(k), tag='take', page=s.page)
    if s.kind == 'bytes':
        f = {'xor': lambda a, b: a ^ b, 'add': lambda a, b: (a + b) % 256, 'sub': lambda a, b: (a - b) % 256}[op]
        return s.but(data=bytes(f(a, b) for a, b in zip(s.data, k)), tag='xor')
    return s.but(data=[_op(c, x % m, op, m) for c, x in zip(s.data, k)], mod=m)
