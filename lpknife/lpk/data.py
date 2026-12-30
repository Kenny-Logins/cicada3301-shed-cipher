"""Gematria Primus, page parsing and page selection."""
import os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # the lpknife folder


def find_file(name, extra=()):
    """Locate a data file: $LPKNIFE_DATA, lpknife/data, ../data (repo layout), box layout."""
    dirs = [os.environ.get('LPKNIFE_DATA'), os.path.join(ROOT, 'data'), os.path.join(ROOT, '..', 'data')] + list(extra)
    for d in dirs:
        if d and os.path.isfile(os.path.join(d, name)):
            return os.path.abspath(os.path.join(d, name))
    raise FileNotFoundError(f'{name} not found; set LPKNIFE_DATA to the folder that holds it')


GP = [('ᚠ','F',2),('ᚢ','U',3),('ᚦ','TH',5),('ᚩ','O',7),('ᚱ','R',11),('ᚳ','C',13),('ᚷ','G',17),('ᚹ','W',19),
      ('ᚻ','H',23),('ᚾ','N',29),('ᛁ','I',31),('ᛄ','J',37),('ᛇ','EO',41),('ᛈ','P',43),('ᛉ','X',47),('ᛋ','S',53),
      ('ᛏ','T',59),('ᛒ','B',61),('ᛖ','E',67),('ᛗ','M',71),('ᛚ','L',73),('ᛝ','NG',79),('ᛟ','OE',83),('ᛞ','D',89),
      ('ᚪ','A',97),('ᚫ','AE',101),('ᚣ','Y',103),('ᛡ','IA',107),('ᛠ','EA',109)]
RUNES = [g[0] for g in GP]
LAT = [g[1] for g in GP]
PRIME_VALUES = [g[2] for g in GP]
IDX = {r: i for i, r in enumerate(RUNES)}
DELIMS = set('-./&$§')
LAT2IDX = {l: i for i, l in enumerate(LAT)}
LAT2IDX.update({'V': 1, 'K': 5, 'Q': 5, 'Z': 15})

# master.txt page numbers with a known solution
SOLVED = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 72, 73}


def key_to_indices(word):
    """Latin GP letters -> rune indices (greedy, longest token first; ING -> NG handled by table)."""
    word = re.sub(r'[^A-Z]', '', str(word).upper())
    toks = sorted(LAT2IDX, key=len, reverse=True)
    out, i = [], 0
    while i < len(word):
        for t in toks:
            if word.startswith(t, i):
                out.append(LAT2IDX[t]); i += len(t); break
        else:
            raise ValueError(f'cannot parse key at {word[i:]!r}')
    return out


def parse_runes(text):
    """Text -> (rune indices, delimiter string after each rune, line number of each rune, section number)."""
    vals, seps, lines, sects = [], [], [], []
    pending, line, sect = '', 1, 1
    for c in text:
        if c in IDX:
            if vals:
                seps.append(pending)
                if '/' in pending:
                    line += pending.count('/')
                if any(x in pending for x in '&$§'):
                    sect += 1
            pending = ''
            vals.append(IDX[c]); lines.append(line); sects.append(sect)
        elif c in DELIMS or c in '\n \t':
            pending += c
    if vals:
        seps.append(pending)
    return vals, seps, lines, sects


_PAGES = None


def pages():
    """{page number: raw text}. Page n is the text between the (n-1)th and nth '%' of master.txt."""
    global _PAGES
    if _PAGES is None:
        txt = open(find_file('master.txt'), encoding='utf-8').read().split('%')
        _PAGES = {n: t for n, t in enumerate(txt) if n > 0 and any(c in IDX for c in t)}
    return _PAGES


def is_prime(n):
    return n > 1 and all(n % p for p in range(2, int(n ** 0.5) + 1))


def status(n):
    return 'solved' if n in SOLVED else 'unsolved'


def _term(term):
    term = term.strip().lower()
    have = set(pages())
    if term == 'all':
        return have
    if term in ('solved', 'unsolved'):
        return {n for n in have if status(n) == term}
    if term == 'primes':
        return {n for n in have if is_prime(n)}
    off = 0
    if term.startswith('lp2:'):          # LP2 page = image - 17 = master - 16: lp2:0 = image 17 = master page 16
        term, off = term[4:], 16
    m = re.fullmatch(r'(\d+)(?:-(\d+))?', term)
    if not m:
        raise ValueError(f'bad page term {term!r} (use 37, 16-71, lp2:21, all, solved, unsolved, primes, a&b, !x)')
    a = int(m.group(1)); b = int(m.group(2) or a)
    return {n for n in range(a + off, b + off + 1) if n in have}


def solved_notice(excluded):
    return (f"Notice: excluded solved master page(s) {', '.join(map(str, excluded))}; "
            "use --include-solved (Workbench: Include solved pages) to include them.")


def filter_solved(nums, include_solved=False):
    # Return (kept pages, excluded solved pages), preserving order and repeats.
    nums = list(nums)
    if include_solved is True:
        return nums, []
    return [n for n in nums if n not in SOLVED], sorted({n for n in nums if n in SOLVED})


def no_pages_message(spec):
    return f'No pages remain for {str(spec)!r}: all selected pages are solved and were excluded; nothing was run.'


def select_pages(spec, include_solved=False, notify=True):
    """'37', '16-71', '17,29,37', 'unsolved&primes', 'unsolved,!37'."""
    inc, exc = set(), set()
    for part in str(spec).split(','):
        part = part.strip()
        if not part:
            continue
        neg = part.startswith('!')
        if neg:
            part = part[1:]
        s = None
        for t in part.split('&'):
            s = _term(t) if s is None else s & _term(t)
        (exc if neg else inc).update(s)
    if not inc and exc:
        inc = set(pages())
    out = sorted(inc - exc)
    if not out:
        raise ValueError(f'page spec {spec!r} selects no pages with runes')
    kept, excluded = filter_solved(out, include_solved)
    if excluded and notify:
        print(solved_notice(excluded), file=sys.stderr, flush=True)
    return kept


def ordered_groups(spec, include_solved=False, notify=True):
    """'61+29+37,16' -> [[61, 29, 37], [16]]; order is kept, repeats allowed."""
    out = []
    for part in str(spec).split(','):
        g = []
        for term in part.split('+'):
            g += sorted(_term(term))
        if g:
            out.append(g)
    kept_groups, excluded = [], set()
    for g in out:
        kept, ex = filter_solved(g, include_solved)
        excluded.update(ex)
        if kept:
            kept_groups.append(kept)
    if excluded and notify:
        print(solved_notice(sorted(excluded)), file=sys.stderr, flush=True)
    return kept_groups


def _rng(s):
    a, _, b = str(s).partition('-')
    return int(a), int(b or a)


def load_unit(nums, runes=None, lines=None, section=None, include_solved=False):
    """One working unit from one or more pages, with optional sub-range.
    lines / section are 1-based and inclusive ('2-4'); runes is a python slice 'start:end'."""
    _, excluded = filter_solved(nums, include_solved)
    if excluded:
        raise ValueError(solved_notice(excluded))
    text = '&'.join(pages()[n] for n in nums)
    vals, seps, ln, sc = parse_runes(text)
    keep = list(range(len(vals)))
    if lines is not None:
        a, b = _rng(lines); keep = [i for i in keep if a <= ln[i] <= b]
    if section is not None:
        a, b = _rng(section); keep = [i for i in keep if a <= sc[i] <= b]
    if runes is not None:
        s, _, e = str(runes).partition(':')
        keep = keep[int(s) if s else None:int(e) if e else None]
    return [vals[i] for i in keep], [seps[i] for i in keep]
