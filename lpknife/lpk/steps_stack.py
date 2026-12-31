"""Registered chain step for the per-loop skip multi-key stack."""
from .core import step
from .stack import per_loop_skip_stack


@step('stack', 'key', params={
    'keys': ('SHEDOUROWN+SHEDOUROWN',
             'loop keys joined with + (Latin GP words or index lists). Commas sweep separate stacks'),
    'modes': ('sub', 'sub | add | beaufort, one per loop joined with +, or one mode for every loop'),
    'offsets': ('0', 'rotation of each key, joined with +, or one offset for every loop'),
    'policy': ('every', 'none | every | first | last  (skip on every loop, loop 1 only, or the last loop only)'),
    'r': (0, 'skip rune index 0..28; ignored when policy=none'),
    'transform': ('none', 'none | atbash | caesar  (Caesar uses caesar=)'),
    'caesar': (0, 'Caesar shift s when transform=caesar'),
    'new_index0': (False, 'set r to the rune that maps to index 0 after the pre-transform'),
})
def stack_step(s, keys, modes, offsets, policy, r, transform, caesar, new_index0):
    """Sequential multi-key stack with per-loop skip. Each loop has its own mode, offset and key.
    A loop copies its input rune unchanged and does not advance the key when that rune equals r.
    Returns the final rune stream so the usual scorers and the NEAR-MISS flag apply.
    Intermediate IoC and baseline z/percentile: python lpknife.py stack --help
    """
    if s.mod not in (None, 29):
        raise ValueError('stack works on rune indices mod 29')
    result = per_loop_skip_stack(
        s.data, keys, modes=modes, offsets=offsets, skip_rune=int(r), policy=policy,
        transform=transform, caesar=int(caesar), new_index0=new_index0, seps=s.seps,
    )
    return s.but(data=result['final'], mod=29, tag='rune')
