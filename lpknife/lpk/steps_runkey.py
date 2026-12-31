"""Chain step for a library running key."""
from .core import step
from .runkey import decrypt_running_key, parse_skip
from .runkey_lib import load_key


@step('runkey', 'key', params={
    'text': ('emerson_self_reliance', 'library text id, or a path to a .txt file'),
    'offset': (0, 'start offset in the GP keystream (scan with 0..100)'),
    'op': ('sub', 'sub (p=c-k) | add | beaufort (p=k-c)'),
    'skip': ('none', 'none | f | rune index 0..28: that ciphertext rune is left unchanged'),
})
def runkey_step(s, text, offset, op, skip):
    """Running key from the LPKnife text library. Offset scans a start position in the key."""
    if s.mod not in (None, 29):
        raise ValueError('runkey works on rune indices mod 29')
    key = load_key(str(text))
    skip_r = parse_skip(skip)
    plain = decrypt_running_key(s.data, key, int(offset), op, skip_r)
    return s.but(data=plain, mod=29, tag='rune')
