"""Letter equivalence tables: Gematria Primus has one rune for several spellings (U/V, C/K, S/Z, NG/ING, IA/IO)."""
import functools

NAMED = {
    'uv': [('V', 'U')], 'kc': [('K', 'C'), ('Q', 'C')], 'zs': [('Z', 'S')], 'ng': [('ING', 'NG')],
    'io': [('IO', 'IA')], 'eo': [('EO', 'IO')],
    'gp': [('V', 'U'), ('K', 'C'), ('Q', 'C'), ('Z', 'S'), ('ING', 'NG'), ('IO', 'IA')],
    'all': [('V', 'U'), ('K', 'C'), ('Q', 'C'), ('Z', 'S'), ('ING', 'NG'), ('EO', 'IO'), ('IO', 'IA')],
}


@functools.lru_cache(maxsize=256)
def table(spec):
    """'gp', 'V=U,K=C', 'gp+EO=IO' -> tuple of (left, right), applied left to right in order."""
    if spec in (None, '', 'none', False):
        return ()
    out = []
    for part in str(spec).replace('+', ',').split(','):
        part = part.strip()
        if not part:
            continue
        if part.lower() in NAMED:
            out += NAMED[part.lower()]
            continue
        a, eq, b = part.upper().partition('=')
        if not eq or not a.isalpha() or not b.isalpha():
            raise ValueError(f'bad letter pair {part!r}: use V=U,K=C or one of {", ".join(NAMED)}')
        out.append((a, b))
    return tuple(out)


def replace(text, tab):
    for a, b in tab:
        text = text.replace(a, b)
    return text


def swap(text, tab):
    """Exchange both ways at once: V<->U."""
    pairs = sorted([(a, b) for a, b in tab] + [(b, a) for a, b in tab], key=lambda p: -len(p[0]))
    out, i = [], 0
    while i < len(text):
        for a, b in pairs:
            if text.startswith(a, i):
                out.append(b); i += len(a); break
        else:
            out.append(text[i]); i += 1
    return ''.join(out)
