"""Near-miss detector: garbled output whose IoC still looks like English.

IoC is unchanged by transposition and by monoalphabetic substitution, so a poor
quadgram score together with English-like IoC can mean the chain is one step
short. This module only adds a flag and a hint. It never drops an output.

Calibration uses known solved Liber Primus plaintext (decrypted here as
reference data) and the Gutenberg letter counts already stored in ngrams.npz.
That is not a scan of solved pages: the solved-page guard on runs is unchanged.
"""
import collections
import functools
import math
import random

import numpy as np

from .data import LAT, SOLVED, find_file, load_unit
from .tried import CALIBRATION

# Short windows make IoC noisy. Below this length the detector reports stats
# and does not raise the flag.
MIN_LEN = 50
# Periodic (column) IoC needs enough symbols in each column.
MIN_COL_LEN = 50
MAX_PERIOD = 12
# English-like: clearly above random, and inside the calibrated English spread.
Z_RANDOM_MIN = 3.0
Z_ENGLISH_MAX = 3.0
# Quad at or above the tried-log lead line already looks like a readable solve.
# Readable, everywhere in LPKnife, means this same test on the scored output:
# quad is not None and quad >= GARBLED_QUAD. A readable output is not a near-miss.
GARBLED_QUAD = CALIBRATION['lead_threshold']  # -6.20


def is_readable_quad(quad) -> bool:
    """True when the quadgram score is in the readable range used by the near-miss detector."""
    return quad is not None and float(quad) >= GARBLED_QUAD

# Known solves, used only to measure English IoC / frequencies. Not a page scan.
_SOLVED_PLAINTEXT = (
    ([1], ['atbash']),
    ([2, 3], ['vigenere:key=DIVINITY;op=sub;fskip=beam;beam=60']),
    ([4], []),
    ([5, 6, 7, 8], ['atbash', 'shift:b=3']),
    ([9, 10, 11, 12], []),
    ([13, 14], ['vigenere:key=FIRFUMFERENFE;op=sub;fskip=beam;beam=60']),
    ([15], []),
    ([72], ['stream:source=prime_minus_1;op=sub;fskip=beam;beam=60']),
    ([73], []),
)


def ioc_of(seq, mod):
    """Normalised index of coincidence: 1.0 is random for this alphabet size."""
    L = len(seq)
    if L < 2 or not mod:
        return 0.0
    counts = collections.Counter(int(v) % mod for v in seq)
    return sum(x * (x - 1) for x in counts.values()) / (L * (L - 1)) * mod


def _chi2(seq, freqs, mod):
    L = len(seq)
    if L < 1:
        return None
    counts = collections.Counter(int(v) % mod for v in seq)
    total = 0.0
    for i in range(mod):
        expected = freqs[i] * L
        if expected <= 0:
            if counts[i]:
                total += counts[i] * 10.0
            continue
        total += (counts[i] - expected) ** 2 / expected
    return total


def _chi2_sorted(seq, freqs, mod):
    """Chi-square of the sorted frequency profile (invariant under substitution)."""
    L = len(seq)
    if L < 1:
        return None
    counts = collections.Counter(int(v) % mod for v in seq)
    observed = sorted((counts[i] for i in range(mod)), reverse=True)
    expected = sorted((freqs[i] * L for i in range(mod)), reverse=True)
    total = 0.0
    for obs, exp in zip(observed, expected):
        if exp <= 0:
            if obs:
                total += obs * 10.0
            continue
        total += (obs - exp) ** 2 / exp
    return total


def _windows(seq, n, step=None):
    step = step or max(1, n // 4)
    if len(seq) < n:
        return []
    return [seq[i:i + n] for i in range(0, len(seq) - n + 1, step)]


def _mean_sd(vals):
    if not vals:
        return 0.0, 1.0
    mu = sum(vals) / len(vals)
    if len(vals) < 2:
        return mu, 1.0
    var = sum((x - mu) ** 2 for x in vals) / (len(vals) - 1)
    return mu, math.sqrt(var) if var > 0 else 1e-6


def _percentile(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    i = min(len(s) - 1, max(0, int(round((len(s) - 1) * p))))
    return s[i]


def _sd_at(n, n_ref, sd_ref):
    """IoC spread falls roughly as 1/sqrt(n)."""
    if n < 2:
        return sd_ref
    return sd_ref * math.sqrt(n_ref / n)


def _decrypt_solved_runes():
    from .core import Stream, compile_steps, execute, load_all
    load_all()
    runes = []
    for pages, steps in _SOLVED_PLAINTEXT:
        # Calibration data only. load_unit still refuses these pages unless asked.
        vals, seps = load_unit(pages, include_solved=True)
        start = Stream('num', vals, mod=29, seps=seps)
        out = start if not steps else next(execute(compile_steps(steps), start))[1]
        runes.extend(int(v) for v in out.data)
    return runes


def _gutenberg_latin_freqs():
    z = np.load(find_file('ngrams.npz'))
    quad = z['quad'].astype(np.float64).reshape(26, 26, 26, 26)
    uni = quad.sum(axis=(1, 2, 3))
    uni = uni / uni.sum()
    return [float(x) for x in uni]


def _freqs(seq, mod):
    L = len(seq) or 1
    counts = collections.Counter(int(v) % mod for v in seq)
    # Lidstone smoothing so a missing symbol is rare, not impossible.
    return [(counts[i] + 0.5) / (L + 0.5 * mod) for i in range(mod)]


def _random_seq(n, mod, seed=3301):
    # Deterministic LCG so calibration does not depend on process hash seed.
    x = seed
    out = []
    for _ in range(n):
        x = (1103515245 * x + 12345) & 0x7FFFFFFF
        out.append(x % mod)
    return out


def _random_bytes(n, seed=3303):
    # The LCG above has a short period in the low 8 bits, so byte calibration
    # uses a seeded Random instead. Existing 26/29-symbol calibration is unchanged.
    rng = random.Random(seed)
    return [rng.randrange(256) for _ in range(n)]


def _entropy(seq):
    n = len(seq)
    if n < 2:
        return 0.0
    counts = collections.Counter(int(v) & 0xFF for v in seq)
    return -sum(c / n * math.log2(c / n) for c in counts.values())


def _band_from_windows(seq, mod, n_ref=80):
    wins = _windows(seq, n_ref)
    iocs = [ioc_of(w, mod) for w in wins]
    mu, sd = _mean_sd(iocs)
    return dict(n_ref=n_ref, mean=mu, sd=sd,
                p05=_percentile(iocs, 0.05), p95=_percentile(iocs, 0.95),
                min=min(iocs) if iocs else None, max=max(iocs) if iocs else None,
                n_windows=len(iocs))


@functools.lru_cache(maxsize=1)
def calibration():
    """English IoC mean/spread and frequencies, derived from text rather than guessed."""
    gp = _decrypt_solved_runes()
    gp_latin = []
    for v in gp:
        gp_latin.extend(ord(ch) - 65 for ch in LAT[v])
    latin = _gutenberg_latin_freqs()
    gp_freqs = _freqs(gp, 29)
    gp_latin_freqs = _freqs(gp_latin, 26)

    gp_band = _band_from_windows(gp, 29)
    latin_band = _band_from_windows(gp_latin, 26)
    # Gutenberg IoC from the stored unigrams; spread from solved-page Latin windows.
    kappa = sum(p * p for p in latin)
    latin_mean = kappa * 26

    rnd29 = _random_seq(max(len(gp), 4000), 29)
    rnd26 = _random_seq(max(len(gp_latin), 4000), 26, seed=3302)
    rnd29_band = _band_from_windows(rnd29, 29)
    rnd26_band = _band_from_windows(rnd26, 26)

    # English ASCII: solved-page Latin letters as bytes, plus Gutenberg letters mapped onto A-Z.
    ascii_bytes = [ord('A') + v for v in gp_latin]
    ascii_band = _band_from_windows(ascii_bytes, 256)
    ascii_ent_wins = [_entropy(w) for w in _windows(ascii_bytes, 80)]
    ascii_ent_mu, ascii_ent_sd = _mean_sd(ascii_ent_wins)
    gutenberg_bytes = [0.0] * 256
    for i, p in enumerate(latin):
        gutenberg_bytes[65 + i] = p
    gutenberg_ascii_mean = sum(p * p for p in gutenberg_bytes) * 256
    rnd256 = _random_bytes(max(len(ascii_bytes), 4000))
    rnd256_band = _band_from_windows(rnd256, 256)
    rnd256_ent_wins = [_entropy(w) for w in _windows(rnd256, 80)]
    rnd256_ent_mu, rnd256_ent_sd = _mean_sd(rnd256_ent_wins)
    ascii_freqs = _freqs(ascii_bytes, 256)

    def chi_table(seq, freqs, mod, n=80):
        wins = _windows(seq, n)
        labeled = [_chi2(w, freqs, mod) for w in wins]
        sorted_p = [_chi2_sorted(w, freqs, mod) for w in wins]
        return dict(
            labeled_p95=_percentile(labeled, 0.95),
            labeled_mean=sum(labeled) / len(labeled) if labeled else None,
            sorted_p95=_percentile(sorted_p, 0.95),
            sorted_mean=sum(sorted_p) / len(sorted_p) if sorted_p else None,
        )

    return dict(
        solved_pages=sorted(SOLVED),
        gp29=dict(
            alphabet='gp29', mod=29, n=len(gp),
            mean=ioc_of(gp, 29), freqs=gp_freqs,
            window=gp_band, random_window=rnd29_band,
            chi=chi_table(gp, gp_freqs, 29),
        ),
        latin26=dict(
            alphabet='latin26', mod=26, n=len(gp_latin),
            mean=latin_mean, gutenberg_mean=latin_mean,
            gp_latin_mean=ioc_of(gp_latin, 26),
            freqs=latin, gp_latin_freqs=gp_latin_freqs,
            window=latin_band, random_window=rnd26_band,
            chi=chi_table(gp_latin, latin, 26),
            chi_gp=chi_table(gp_latin, gp_latin_freqs, 26),
        ),
        bytes256=dict(
            alphabet='bytes256', mod=256, n=len(ascii_bytes),
            mean=ioc_of(ascii_bytes, 256), gutenberg_mean=gutenberg_ascii_mean,
            freqs=ascii_freqs,
            window=ascii_band, random_window=rnd256_band,
            entropy=dict(n_ref=80, mean=ascii_ent_mu, sd=ascii_ent_sd,
                         random_mean=rnd256_ent_mu, random_sd=rnd256_ent_sd,
                         n_windows=len(ascii_ent_wins)),
            chi=chi_table(ascii_bytes, ascii_freqs, 256),
        ),
        min_len=MIN_LEN, min_col_len=MIN_COL_LEN,
        z_random_min=Z_RANDOM_MIN, z_english_max=Z_ENGLISH_MAX,
        garbled_quad=GARBLED_QUAD,
    )


def _model_for(alphabet):
    cal = calibration()
    if alphabet == 'gp29':
        m = cal['gp29']
        return dict(alphabet='gp29', mod=29, mean=m['mean'], freqs=m['freqs'],
                    alt_freqs=None, window=m['window'], random_window=m['random_window'],
                    chi=m['chi'], chi_alt=None)
    if alphabet == 'latin26':
        m = cal['latin26']
        return dict(alphabet='latin26', mod=26, mean=m['mean'], freqs=m['freqs'],
                    alt_freqs=m['gp_latin_freqs'], window=m['window'],
                    random_window=m['random_window'], chi=m['chi'], chi_alt=m['chi_gp'])
    if alphabet == 'bytes256':
        m = cal['bytes256']
        return dict(alphabet='bytes256', mod=256, mean=m['mean'], freqs=m['freqs'],
                    alt_freqs=None, window=m['window'], random_window=m['random_window'],
                    chi=m['chi'], chi_alt=None, entropy=m['entropy'])
    return None


def extract_symbols(stream):
    """Return (alphabet, symbols, mod) for language-like outputs, else None."""
    if stream.kind == 'num' and stream.mod == 29 and stream.data and all(0 <= int(v) < 29 for v in stream.data):
        return 'gp29', [int(v) for v in stream.data], 29
    if stream.kind == 'num' and stream.mod == 26 and stream.data and all(0 <= int(v) < 26 for v in stream.data):
        return 'latin26', [int(v) for v in stream.data], 26
    letters = []
    if stream.kind == 'text':
        for ch in str(stream.data).upper():
            if 'A' <= ch <= 'Z':
                letters.append(ord(ch) - 65)
    elif stream.kind == 'bytes':
        for c in stream.data:
            if 65 <= c <= 90:
                letters.append(c - 65)
            elif 97 <= c <= 122:
                letters.append(c - 97)
    elif stream.kind == 'num' and stream.mod is not None and stream.mod <= 29 and stream.data and all(0 <= int(v) < 29 for v in stream.data):
        return 'gp29', [int(v) for v in stream.data], 29
    if len(letters) >= 2 and len(set(letters)) >= 12:
        return 'latin26', letters, 26
    return None


_HEX = set('0123456789abcdefABCDEF')


def _pack_bits(bits):
    d = list(bits)
    return bytes(int(''.join(map(str, d[i:i + 8])), 2) for i in range(0, len(d) - 7, 8))


def _hex_payload(stream):
    """Decode hex text or hex-as-bytes, else None."""
    raw = None
    if stream.kind == 'text':
        t = ''.join(ch for ch in str(stream.data) if ch not in ' \n\r\t')
        if len(t) >= 4 and len(t) % 2 == 0 and all(c in _HEX for c in t):
            raw = t
    elif stream.kind == 'bytes':
        b = bytes(stream.data)
        try:
            t = b.decode('ascii')
        except UnicodeDecodeError:
            t = ''
        t = ''.join(ch for ch in t if ch not in ' \n\r\t')
        if len(t) >= 4 and len(t) % 2 == 0 and all(c in _HEX for c in t):
            raw = t
    if raw is None and getattr(stream, 'tag', None) == 'hex' and stream.kind == 'text':
        t = ''.join(ch for ch in str(stream.data) if ch in _HEX)
        if len(t) >= 4 and len(t) % 2 == 0:
            raw = t
    if not raw:
        return None
    try:
        return bytes.fromhex(raw)
    except ValueError:
        return None


def _letters_from_bytes(bs):
    letters = []
    for c in bs:
        if 65 <= c <= 90:
            letters.append(c - 65)
        elif 97 <= c <= 122:
            letters.append(c - 97)
    if len(letters) >= 2 and len(set(letters)) >= 12:
        return letters
    return None


def extract_view(stream):
    """Language view of a stream, including packed bits, decoded hex and raw bytes.

    Existing gp29 / latin26 extraction is tried first so those paths stay unchanged.
    Returns (alphabet, symbols, mod, view) where view names the decoding used.
    """
    extracted = extract_symbols(stream)
    if extracted:
        alphabet, seq, mod = extracted
        return alphabet, seq, mod, 'direct'
    payload = None
    view = None
    if stream.kind == 'bits' and stream.data:
        payload = _pack_bits(stream.data)
        view = 'bits'
    else:
        payload = _hex_payload(stream)
        if payload is not None:
            view = 'hex'
        elif stream.kind == 'bytes' and stream.data:
            payload = bytes(stream.data)
            view = 'bytes'
    if not payload:
        return None
    letters = _letters_from_bytes(payload)
    if letters:
        return 'latin26', letters, 26, view
    if all(b < 29 for b in payload) and len(set(payload)) >= 8:
        return 'gp29', list(payload), 29, view
    return 'bytes256', list(payload), 256, view


def _quad_of_letters(letters):
    from .score import scorer
    import numpy as np
    if len(letters) < 8:
        return None
    return scorer().quadgram(np.asarray(letters, dtype=np.int64))


def _entropy_like(ent, n, model):
    band = model.get('entropy')
    if not band:
        return True, None, None
    sd_e = _sd_at(n, band['n_ref'], band['sd'])
    sd_r = _sd_at(n, band['n_ref'], band['random_sd'])
    z_eng = (ent - band['mean']) / sd_e if sd_e else 0.0
    z_rnd = (band['random_mean'] - ent) / sd_r if sd_r else 0.0
    like = n >= MIN_LEN and z_rnd >= Z_RANDOM_MIN and abs(z_eng) <= Z_ENGLISH_MAX
    return like, z_eng, z_rnd


def _periodic(seq, mod, max_period=MAX_PERIOD):
    n = len(seq)
    rows = []
    for p in range(2, max_period + 1):
        col_len = n // p
        if col_len < MIN_COL_LEN:
            continue
        cols = [seq[i::p] for i in range(p)]
        vals = [ioc_of(c, mod) for c in cols if len(c) > 1]
        if not vals:
            continue
        rows.append(dict(period=p, col_len=min(len(c) for c in cols), ioc=sum(vals) / len(vals)))
    return rows


def _english_like(ioc, n, model):
    mu = model['mean']
    sd_e = _sd_at(n, model['window']['n_ref'], model['window']['sd'])
    sd_r = _sd_at(n, model['random_window']['n_ref'], model['random_window']['sd'])
    z_eng = (ioc - mu) / sd_e if sd_e else 0.0
    z_rnd = (ioc - 1.0) / sd_r if sd_r else 0.0
    like = (n >= MIN_LEN and z_rnd >= Z_RANDOM_MIN and abs(z_eng) <= Z_ENGLISH_MAX)
    return like, z_eng, z_rnd, sd_e, sd_r


def _hint(seq, model, periodic_hit):
    """Label a likely missing step. Hint only, not a verdict."""
    mod, freqs = model['mod'], model['freqs']
    labeled = _chi2(seq, freqs, mod)
    sorted_p = _chi2_sorted(seq, freqs, mod)
    alt_labeled = _chi2(seq, model['alt_freqs'], mod) if model.get('alt_freqs') else None
    chi = model['chi']
    # Window p95 is tight; a single page can sit a bit above it and still be a
    # transposition of English. Substitution inflates labelled chi-square far more.
    labeled_p95 = chi['labeled_p95'] or 50
    labeled_cut = labeled_p95 * 2.0
    sorted_cut = (chi['sorted_p95'] or 15) * 1.35
    if model.get('chi_alt') and model['chi_alt']['labeled_p95']:
        labeled_cut_alt = model['chi_alt']['labeled_p95'] * 2.0
    else:
        labeled_cut_alt = None
    best_labeled = labeled if alt_labeled is None else min(labeled, alt_labeled)
    match_cut = labeled_cut if alt_labeled is None or (labeled is not None and alt_labeled is not None and labeled <= alt_labeled) else labeled_cut_alt
    labels_aligned = (best_labeled is not None and sorted_p is not None
                      and best_labeled <= (sorted_p * 4.0 + 25.0))
    if best_labeled is not None and ((match_cut is not None and best_labeled <= match_cut) or labels_aligned):
        kind = 'transposition'
        why = 'unigram frequencies already match English, but quadgrams are poor'
    elif sorted_p is not None and sorted_p <= sorted_cut:
        kind = 'substitution'
        why = 'IoC is English-like but the labelled frequency profile does not match English'
    elif periodic_hit:
        kind = 'polyalphabetic'
        why = f"column IoC at period {periodic_hit['period']} looks English-like"
    else:
        kind = 'unknown'
        why = 'IoC is English-like and the text is garbled; the missing step is unclear'
    if periodic_hit and kind != 'polyalphabetic':
        why += f"; column IoC at period {periodic_hit['period']} is also English-like"
    return dict(kind=kind, why=why, labeled_chi2=labeled, sorted_chi2=sorted_p,
                alt_labeled_chi2=alt_labeled, periodic=periodic_hit)


def detect(stream, sc=None):
    """Inspect one scored stream. Always returns a dict; near_miss is True or False."""
    extracted = extract_view(stream)
    quad = None if not sc else sc.get('quad')
    words = None if not sc else sc.get('words')
    info = dict(
        near_miss=False, alphabet=None, n=0, ioc=None, mean_english=None,
        z_english=None, z_random=None, english_like=False, garbled=False,
        too_short=False, hint=None, hint_kind=None, periodic=None,
        quad=quad, words=words, note='hint only; every output is still kept',
        view=None, entropy=None,
    )
    if not extracted:
        info['reason'] = 'output is not in a language alphabet this detector calibrates'
        return info
    alphabet, seq, mod, view = extracted
    model = _model_for(alphabet)
    n = len(seq)
    ioc = ioc_of(seq, mod)
    like, z_eng, z_rnd, sd_e, sd_r = _english_like(ioc, n, model)
    ent = _entropy(seq) if alphabet == 'bytes256' else None
    if alphabet == 'bytes256':
        ent_like, _, _ = _entropy_like(ent, n, model)
        like = bool(like and ent_like)
    # Hex / packed bits: judge readability on the decoded payload, not the encoding alphabet.
    if view != 'direct':
        if alphabet == 'latin26':
            decoded_quad = _quad_of_letters(seq)
            if decoded_quad is not None:
                quad = decoded_quad
        elif alphabet == 'bytes256':
            letters = _letters_from_bytes(seq)
            if letters:
                decoded_quad = _quad_of_letters(letters)
                if decoded_quad is not None:
                    quad = decoded_quad
        elif alphabet == 'gp29':
            from .data import LAT
            letters = [ord(LAT[v][0]) - 65 for v in seq]
            decoded_quad = _quad_of_letters(letters)
            if decoded_quad is not None:
                quad = decoded_quad
    garbled = quad is not None and quad < GARBLED_QUAD
    if alphabet == 'bytes256' and quad is None:
        # Binary-looking payloads cannot be readable English; IoC/entropy decide the flag.
        garbled = True
    periodic_rows = _periodic(seq, mod)
    periodic_hit = None
    bump = 0.15 if alphabet != 'bytes256' else 1.5
    for row in periodic_rows:
        col_like, _, _, _, _ = _english_like(row['ioc'], row['col_len'], model)
        if col_like and (not like or row['ioc'] > ioc + bump):
            if periodic_hit is None or row['ioc'] > periodic_hit['ioc']:
                periodic_hit = row
    info.update(
        alphabet=alphabet, n=n, ioc=ioc, mean_english=model['mean'],
        z_english=z_eng, z_random=z_rnd, english_like=like, garbled=garbled,
        too_short=n < MIN_LEN, sd_english=sd_e, sd_random=sd_r,
        periodic=periodic_hit, periodic_scan=periodic_rows, view=view, entropy=ent,
        quad=quad,
    )
    if n < MIN_LEN:
        info['reason'] = f'length {n} is below the minimum {MIN_LEN} for a near-miss flag'
        return info
    if quad is None and alphabet != 'bytes256':
        info['reason'] = 'no quadgram score, so the text is not judged garbled'
        return info
    if not garbled:
        info['reason'] = 'quadgram score is already in the readable range'
        return info
    if like:
        hint = _hint(seq, model, periodic_hit)
        info.update(near_miss=True, hint=hint['why'], hint_kind=hint['kind'], hint_detail=hint,
                    reason='garbled text with English-like IoC')
        return info
    # Leftover polyalphabetic layer: overall IoC is flat, columns look English.
    if periodic_hit and garbled:
        hint = _hint(seq, model, periodic_hit)
        hint['kind'] = 'polyalphabetic'
        hint['why'] = (f"overall IoC is not English-like, but column IoC at period "
                       f"{periodic_hit['period']} is (hint only)")
        info.update(near_miss=True, hint=hint['why'], hint_kind='polyalphabetic', hint_detail=hint,
                    reason='garbled text with English-like periodic IoC')
        return info
    info['reason'] = 'IoC is not English-like at this length'
    return info


def annotate(stream, sc):
    """Add near-miss fields onto a score dict. Does not remove any existing field."""
    info = detect(stream, sc)
    sc['near_miss'] = bool(info['near_miss'])
    sc['near_miss_info'] = {k: info[k] for k in (
        'alphabet', 'n', 'ioc', 'mean_english', 'z_english', 'z_random',
        'english_like', 'garbled', 'too_short', 'hint', 'hint_kind', 'periodic',
        'reason', 'note', 'view', 'entropy') if k in info}
    return sc


def tag(sc):
    """Short label for CLI / UI, or empty if this output is not a near-miss."""
    if not sc or not sc.get('near_miss'):
        return ''
    info = sc.get('near_miss_info') or {}
    ioc = info.get('ioc')
    hint = info.get('hint_kind') or 'unknown'
    ioc_s = 'n/a' if ioc is None else f'{ioc:.3f}'
    return f'NEAR-MISS ioc={ioc_s} hint={hint}'


def format_info(sc):
    info = (sc or {}).get('near_miss_info') or {}
    if not sc or not sc.get('near_miss'):
        return ''
    parts = [tag(sc)]
    if info.get('z_random') is not None:
        parts.append(f"z_random={info['z_random']:.2f}")
    if info.get('z_english') is not None:
        parts.append(f"z_english={info['z_english']:.2f}")
    if info.get('alphabet'):
        parts.append(f"alphabet={info['alphabet']}")
    if info.get('view') and info.get('view') != 'direct':
        parts.append(f"view={info['view']}")
    if info.get('n'):
        parts.append(f"n={info['n']}")
    if info.get('entropy') is not None:
        parts.append(f"entropy={info['entropy']:.2f}")
    line = '  ' + ' '.join(parts) + '  (hint only)'
    if info.get('hint'):
        line += '\n  hint: ' + info['hint']
    return line
