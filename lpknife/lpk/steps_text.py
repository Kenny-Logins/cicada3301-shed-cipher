"""Final text encodings and the letter swap step."""
import base64
from .core import step, Stream
from .data import LAT
from . import letters
from .steps_reading import ALPHABETS, B32

B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
ENCODINGS = ('base32', 'base64', 'ascii85', 'b85', 'hex', 'raw')


def _symbols(bits, width, alphabet):
    return ''.join(alphabet[int(''.join(map(str, bits[i:i + width])), 2)] for i in range(0, len(bits) - width + 1, width))


def encode_bits(bits, encoding, alphabet='onion', page=None):
    """Bit list -> output stream. base32 takes 5 bits per character, base64 6, hex 4;
    ascii85 / b85 first pack bytes (8 bits), then turn each 4 bytes into 5 characters (a short last block gives fewer)."""
    if encoding == 'base32':
        return Stream('text', _symbols(bits, 5, ALPHABETS[alphabet]), tag='base32', page=page)
    if encoding == 'base64':
        return Stream('text', _symbols(bits, 6, B64), tag='base64', page=page)
    if encoding == 'hex':
        return Stream('text', _symbols(bits, 4, '0123456789abcdef'), tag='hex', page=page)
    data = bytes(int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 7, 8))
    if encoding == 'raw':
        return Stream('bytes', data, tag='raw', page=page)
    if encoding == 'ascii85':
        return Stream('text', base64.a85encode(data).decode(), tag='ascii85', page=page)
    if encoding == 'b85':
        return Stream('text', base64.b85encode(data).decode(), tag='b85', page=page)
    raise ValueError('encoding must be ' + ' | '.join(ENCODINGS))


@step('textenc', 'reading', accepts=('bits', 'bytes'), params={
    'encoding': ('base32', 'base32 | base64 | ascii85 | b85 (RFC 1924, as in git) | hex | raw'),
    'offset': (0, 'bits skipped first'), 'alphabet': ('onion', 'base32 alphabet: onion | rfc | crockford')})
def textenc(s, encoding, offset, alphabet):
    """Write bits (or bytes) out in the chosen text encoding; bits are grouped to suit the encoding."""
    bits = s.data if s.kind == 'bits' else [(v >> b) & 1 for v in s.data for b in range(7, -1, -1)]
    return encode_bits(bits[offset:], encoding, alphabet, s.page)


@step('textdecode', 'reading', accepts=('text', 'bytes'), params={'encoding': ('base32', 'base32 | base64 | ascii85 | b85 | hex')})
def textdecode(s, encoding):
    """Read text in the chosen encoding back into bytes (for layered readings). Fails if it is not valid."""
    t = s.data if s.kind == 'text' else bytes(s.data).decode('latin-1')
    t = t.strip()
    if encoding == 'base32':
        t = t.upper()
        bits = ''.join(format('ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'.index(c), '05b') for c in t)
        out = bytes(int(bits[i:i + 8], 2) for i in range(0, len(bits) - 7, 8))
    elif encoding == 'base64':
        t = t[:len(t) - (len(t) % 4 == 1)]
        out = base64.b64decode(t + '=' * (-len(t) % 4), validate=True)
    elif encoding == 'ascii85':
        out = base64.a85decode(t)
    elif encoding == 'b85':
        out = base64.b85decode(t)
    elif encoding == 'hex':
        out = bytes.fromhex(t[:len(t) // 2 * 2])
    else:
        raise ValueError('encoding must be base32, base64, ascii85, b85 or hex')
    return Stream('bytes', out, tag='textdecode', page=s.page)


@step('letterswap', 'letters', accepts=('num', 'bytes', 'text'), params={
    'pairs': ('gp', 'V=U,K=C or a named table: ' + ', '.join(letters.NAMED) + ' (join with +)'),
    'mode': ('replace', 'replace (left becomes right) | swap (exchange both ways)')})
def letterswap(s, pairs, mode):
    """Apply a letter table to the transliteration (runes become text first)."""
    if s.kind == 'num':
        if not all(0 <= v < 29 for v in s.data):
            raise ValueError('letterswap needs rune values 0..28 or text')
        from .score import views
        text = views(s)[0]                     # keeps word spacing
    elif s.kind == 'bytes':
        text = bytes(s.data).decode('latin-1')
    else:
        text = s.data
    tab = letters.table(pairs)
    if mode == 'replace':
        out = letters.replace(text.upper(), tab)
    elif mode == 'swap':
        out = letters.swap(text.upper(), tab)
    else:
        raise ValueError('mode must be replace or swap')
    return Stream('text', out, tag='letters', page=s.page)
