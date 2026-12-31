"""Chain step: emit the key implied by a crib at each placement (fan-out)."""
from .core import Stream, step
from .crib import drag_crib, parse_mode
from .data import LAT


@step('crib_drag', 'key', fan=True, params={
    'crib': ('WELCOME', 'Latin GP phrase, runes, or index list'),
    'mode': ('sub', 'sub | add | beaufort'),
    'fskip': ('none', 'none | all  (skip rune passes through and does not advance the key)'),
    'skip_rune': (0, 'rune index that skips when fskip=all'),
    'skip_on': ('cipher', 'cipher | plain'),
    'align': ('any', 'any | word'),
    'phrase': (False, 'require crib spaces to match page word breaks'),
    'pos': (None, 'only this start position; default fans every valid placement'),
})
def crib_drag_step(s, crib, mode, fskip, skip_rune, skip_on, align, phrase, pos):
    """Derive the key implied by a crib. Fans out one rune stream per placement
    (the derived key). Ranking and NEAR-MISS then apply to those key streams.
    Full forensics and baselines: python lpknife.py crib --help
    """
    if s.mod not in (None, 29):
        raise ValueError('crib_drag works on rune indices mod 29')
    recs = drag_crib(
        s.data, crib, mode=parse_mode(mode), fskip=fskip, skip_rune=int(skip_rune),
        skip_on=skip_on, seps=s.seps, align=align, phrase=bool(phrase),
    )
    if pos is not None and str(pos) != '':
        recs = [r for r in recs if r['pos'] == int(pos)]
    out = []
    for rec in recs:
        tag = f"crib:{rec['crib']}@{rec['pos']}:{rec['mode']}:k={''.join(LAT[v] for v in rec['key'])}"
        out.append((
            dict(pos=rec['pos'], key_len=rec['key_len']),
            Stream('num', rec['key'], mod=29, tag=tag, page=s.page),
        ))
    return out
