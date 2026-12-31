"""Scoring and detection. Every number here is information; nothing is filtered out."""
import math, functools, collections
import numpy as np
from .data import LAT, find_file
from . import letters as lt

GP_LETTER = np.array([ord(l[0]) - 65 for l in LAT], dtype=np.int64)

MAGICS = [('PNG', b'\x89PNG'), ('JPEG', b'\xff\xd8\xff'), ('GIF8', b'GIF8'), ('ZIP', b'PK\x03\x04'), ('PDF', b'%PDF'),
          ('gzip', b'\x1f\x8b'), ('BZh', b'BZh'), ('7z', b'7z\xbc\xaf\x27\x1c'), ('xz', b'\xfd7zXZ\x00'), ('Rar', b'Rar!'),
          ('OggS', b'OggS'), ('FLAC', b'fLaC'), ('MThd', b'MThd'), ('ID3', b'ID3'), ('RIFF', b'RIFF'), ('TIFF', b'II*\x00'),
          ('ELF', b'\x7fELF'), ('SQLite', b'SQLite format 3'), ('PGP_armor', b'-----BEGIN'), ('onion', b'.onion'),
          ('http', b'http')]

CRIBS = ['DIVINITY', 'PRIMES', 'PRIME', 'INSTAR', 'CIRCUMFERENCE', 'WISDOM', 'KOAN', 'PILGRIM', 'SACRED', 'WELCOME',
         'WARNING', 'WARNNG', 'PARABLE', 'WITHIN', 'EMERGE', 'SHED', 'ONION', 'PATH', 'TRUTH', 'SELF', 'BELIEUE',
         'FOLLOW', 'INSTRUCTION', 'CONSUMPTION', 'PRESERUE', 'COMMAND', 'YOURSELF', 'CICADA', 'TOTIENT', 'TOTIAN',
         'DECEPTION', 'REALITY', 'JOURNEY', 'SEEK', 'HOLY', 'INTELLIGENCE', 'ENCRYPTED', 'SHADOWS', 'BUFFERS', 'VOID',
         'CARNAL', 'MOBIUS', 'ANALOG', 'CABAL', 'DEEP', 'WEB', 'PAGE', 'DUTY', 'SURFACE', 'TUNNELNG']

METRICS = ('quad', 'qstrict', 'words', 'cribs', 'printable', 'ioc', 'low_entropy', 'magic')


class Scorer:
    def __init__(self):
        z = np.load(find_file('ngrams.npz'))
        c = z['quad'].astype(np.float64)
        self.quad = np.log10((c + 0.01) / (c.sum() + 0.01 * 26 ** 4))
        floor = float(self.quad.min())
        q27 = np.full((27, 27, 27, 27), floor)
        q27[:26, :26, :26, :26] = self.quad.reshape(26, 26, 26, 26)
        self.q27 = q27.ravel()
        words = set()
        for w in open(find_file('american-english'), encoding='utf-8', errors='ignore'):
            w = w.strip()
            if w.isascii() and w.isalpha():
                words.add(w.upper())
        self.words = words

    def quadgram(self, a):
        if len(a) < 4:
            return None
        return float(self.quad[a[:-3] * 17576 + a[1:-2] * 676 + a[2:-1] * 26 + a[3:]].mean())

    def qstrict(self, a):
        """a: 0..25 letters, 26 = anything else (counts at floor)."""
        if len(a) < 4:
            return None
        return float(self.q27[a[:-3] * 19683 + a[1:-2] * 729 + a[2:-1] * 27 + a[3:]].mean())


@functools.lru_cache(maxsize=1)
def scorer():
    return Scorer()


BYTE_SYM = np.full(256, 26, dtype=np.int64)
for _i in range(26):
    BYTE_SYM[65 + _i] = _i; BYTE_SYM[97 + _i] = _i
PRINTABLE = np.zeros(256, dtype=bool); PRINTABLE[32:127] = True; PRINTABLE[[9, 10, 13]] = True


def show(bs):
    return ''.join(chr(c) if 32 <= c < 127 else '.' for c in bs)


def sep_str(x):
    out = ''
    if '-' in x:
        out += ' '
    if '.' in x:
        out += '. '
    if any(c in x for c in '&$§'):
        out += ' / '
    if '\n' in x or '/' in x:
        out += '\n'
    return out


def views(s):
    """-> (text for humans, raw bytes) of a Stream. The bytes are what the hex column shows."""
    if s.kind == 'bytes':
        b = bytes(s.data)
        return show(b), b
    if s.kind == 'text':
        return s.data, s.data.encode()
    if s.kind == 'bits':
        d = s.data
        b = bytes(int(''.join(map(str, d[i:i + 8])), 2) for i in range(0, len(d) - 7, 8))
        return ''.join(map(str, d)), b
    if s.mod is not None and s.mod <= 29 and all(0 <= v < 29 for v in s.data):
        parts = []
        for i, v in enumerate(s.data):
            parts.append(LAT[v])
            if s.seps and i < len(s.seps):
                parts.append(sep_str(s.seps[i]))
        return ''.join(parts).strip(), ''.join(LAT[v] for v in s.data).encode()
    if s.mod and s.mod > 256:
        w = ((s.mod - 1).bit_length() + 7) // 8
        return ' '.join(map(str, s.data)), b''.join((v % s.mod).to_bytes(w, 'big') for v in s.data)
    return ' '.join(map(str, s.data)), bytes(v & 0xFF for v in s.data)


def find_magic(b):
    out = []
    for name, m in MAGICS:
        p = b.find(m)
        while p >= 0:
            out.append([name, p])
            p = b.find(m, p + 1)
    return out


def magic_weight(hits):
    lens = dict((n, len(m)) for n, m in MAGICS)
    return sum(256.0 ** (lens[n] - 2) for n, _ in hits)


@functools.lru_cache(maxsize=16)
def _folded(spec):
    """Dictionary and cribs rewritten with the letter table, mapped back to their normal spelling."""
    tab = lt.table(spec)
    words = {}
    for w in sorted(scorer().words):
        words.setdefault(lt.replace(w, tab), w)
    cribs = {}
    for c in CRIBS:
        cribs.setdefault(lt.replace(c, tab), c)
    return tab, words, cribs


def _score_metrics(s, min_word=4, letters=None):
    """-> dict of metrics plus text and hex (full), before the near-miss flag."""
    S = scorer()
    tab, vocab, cribmap = _folded(letters)
    text, b = views(s)
    arr = np.frombuffer(b, dtype=np.uint8)
    runeish = s.kind == 'num' and s.mod is not None and s.mod <= 29 and all(0 <= v < 29 for v in s.data)
    if runeish:
        letters = GP_LETTER[np.asarray(s.data, dtype=np.int64)]
        sym = letters
        toks = []
        cur = ''
        for i, v in enumerate(s.data):
            cur += LAT[v]
            if s.seps and i < len(s.seps) and s.seps[i] != '':
                toks.append(cur); cur = ''
        toks.append(cur)
        toks = [lt.replace(t, tab) for t in toks]
        if s.seps:      # substring words inside each rune word
            words = [t[i:j] for t in toks for i in range(len(t)) for j in range(i + min_word, min(len(t), i + 24) + 1) if t[i:j] in vocab]
        else:
            ft = lt.replace(text, tab)
            words = [w for w in (ft[i:j] for i in range(len(ft)) for j in range(i + min_word, min(len(ft), i + 16) + 1)) if w in vocab]
    else:
        sym = BYTE_SYM[arr] if len(arr) else np.zeros(0, dtype=np.int64)
        letters = sym[sym < 26]
        t = ''.join(chr(c) if (65 <= c <= 90 or 97 <= c <= 122) else ' ' for c in b).upper()
        words = [w for w in lt.replace(t, tab).split() if len(w) >= min_word and w in vocab]
    n = len(b)
    counts = collections.Counter(b)
    ent = -sum(c / n * math.log2(c / n) for c in counts.values()) if n else 0.0
    ioc = 0.0
    if s.kind == 'num' and s.mod and len(s.data) > 1:
        c = collections.Counter(v % s.mod for v in s.data); L = len(s.data)
        ioc = sum(x * (x - 1) for x in c.values()) / (L * (L - 1)) * s.mod
    elif n > 1:
        ioc = sum(x * (x - 1) for x in counts.values()) / (n * (n - 1)) * 256
    upper = ''.join(ch for ch in text.upper() if 'A' <= ch <= 'Z')
    upper = lt.replace(upper, tab)
    cribs = {orig: upper.count(c) for c, orig in cribmap.items() if c in upper}
    magic = find_magic(b)
    out = dict(kind=s.kind, length=len(s.data), letters=int(len(letters)),
               quad=S.quadgram(letters) if len(letters) >= 8 else None, qstrict=S.qstrict(sym),
               words=sum(len(w) for w in words), word_list=sorted({vocab[w] for w in words}, key=len, reverse=True),
               cribs=sum(len(k) * v for k, v in cribs.items()), crib_list=cribs,
               printable=float(PRINTABLE[arr].mean()) if n else 0.0, ioc=ioc,
               low_entropy=(-ent / math.log2(min(n, 256))) if n > 1 else None, entropy=ent,
               magic=magic_weight(magic), magic_list=magic, text=text, hex=b.hex())
    from .nearmiss import annotate
    return annotate(s, out)


def score(s, min_word=4, letters=None):
    """-> dict of metrics plus text and hex (full). Adds a near-miss flag; never drops the output."""
    return _score_metrics(s, min_word, letters)
