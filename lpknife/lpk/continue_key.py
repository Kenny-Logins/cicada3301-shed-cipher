"""Cross-page key continuation.

By default LPKnife restarts a key on each page. Continuation joins the selected
pages in the given order, runs the keyed chain once so the keystream keeps
going, then splits the length-preserving output back into pages.

Separators stay on their own pages. A page-join mark ``&`` is inserted between
pages so word/line resets can see the boundary. Skip runes are decided on each
page's ciphertext, so a skipped rune still does not consume a key symbol after
the join.

Chains that change length cannot be split back by the original page lengths;
the joined output is still returned in full.
"""
from __future__ import annotations

from typing import List, Sequence

from .core import Stream, compile_steps, execute, load_all
from .data import load_unit
from .runkey import decrypt_running_key, encrypt_running_key
from .score import score
from .stack import (
    apply_pretransform,
    parse_keys,
    parse_modes,
    parse_offsets,
    parse_policy,
    parse_transform,
    per_loop_skip_stack,
    rune_mapping_to_zero,
    _as_bool,
    _loop_skips,
)


def join_units(units):
    """Join page units in order. Returns joined unit plus (unit, start, end) spans."""
    vals, seps, spans = [], [], []
    pos = 0
    pages = []
    for u in units:
        spans.append((u, pos, pos + len(u['vals'])))
        vals.extend(int(v) for v in u['vals'])
        page_seps = list(u['seps'] or [''] * len(u['vals']))
        if page_seps:
            page_seps[-1] = (page_seps[-1] or '') + '&'
        seps.extend(page_seps)
        pages.extend(u['pages'])
        pos += len(u['vals'])
    label = '+'.join(u['label'] for u in units)
    joined = dict(pages=pages, label=label, vals=vals, seps=seps)
    return joined, spans


def split_by_spans(data, spans):
    out = []
    for unit, a, b in spans:
        chunk = list(data[a:b])
        out.append(dict(unit=unit, data=chunk, start=a, end=b))
    return out


def continue_running_pages(units, key, offset=0, mode='sub', skip=None):
    """Decrypt pages with one running key that continues across the join."""
    joined, spans = join_units(units)
    plain = decrypt_running_key(joined['vals'], key, offset, mode, skip)
    pages = []
    for part in split_by_spans(plain, spans):
        u = part['unit']
        sc = score(Stream('num', part['data'], mod=29, seps=u['seps'], tag='rune', page=u['pages'][0]))
        pages.append(dict(page=u['label'], pages=u['pages'], plain=part['data'],
                          text=sc.get('text'), score=sc, start=part['start'], end=part['end']))
    joined_score = score(Stream('num', plain, mod=29, seps=joined['seps'], tag='rune',
                                page=joined['pages'][0] if joined['pages'] else None))
    return dict(joined_plain=plain, joined_text=joined_score.get('text'),
                joined_score=joined_score, pages=pages, spans=spans)


def encrypt_running_pages(units_plain, key, offset=0, mode='sub', skip=None):
    """Encrypt concatenated page plains with one continuing running key."""
    joined, spans = join_units(units_plain)
    cipher = encrypt_running_key(joined['vals'], key, offset, mode, skip)
    pages = []
    for part in split_by_spans(cipher, spans):
        u = part['unit']
        pages.append(dict(page=u['label'], pages=u['pages'], cipher=part['data'],
                          start=part['start'], end=part['end']))
    return dict(joined_cipher=cipher, pages=pages, spans=spans)


def apply_loop_from(inp, key, mode, start_j, skip_rune, mod=29):
    """One stack loop that starts at key index ``start_j`` (not wrapped first)."""
    out = []
    j = int(start_j)
    L = len(key)
    for x in inp:
        x = int(x) % mod
        if skip_rune is not None and x == skip_rune:
            out.append(x)
            continue
        out.append(_apply_mode(mode, x, key[j % L], mod))
        j += 1
    return out, j


def _apply_mode(mode, x, k, mod):
    from .stack import apply_mode
    return apply_mode(mode, x, k, mod)


def continue_stack_pages(units, keys, modes='sub', offsets=0, skip_rune=0, policy='every',
                         transform='none', caesar=0, new_index0=False):
    """Run a per-loop skip stack with each loop's key continuing across pages."""
    parsed_keys = parse_keys(keys)
    n = len(parsed_keys)
    parsed_modes = parse_modes(modes, n)
    parsed_offsets = parse_offsets(offsets, n)
    policy = parse_policy(policy)
    kind, shift = parse_transform(transform, caesar)
    new_index0 = _as_bool(new_index0)
    r = rune_mapping_to_zero(kind if kind != 'caesar' else 'caesar', shift) if new_index0 else int(skip_rune)

    cursors = list(parsed_offsets)
    pages = []
    for u in units:
        stage0 = apply_pretransform(u['vals'], kind if kind != 'caesar' else shift, shift)
        current = stage0
        stages = [stage0]
        next_cursors = []
        for i, (key, mode) in enumerate(zip(parsed_keys, parsed_modes)):
            use = None if not _loop_skips(policy, i, n) else r
            current, consumed_end = apply_loop_from(current, key, mode, cursors[i], use)
            next_cursors.append(consumed_end)
            stages.append(current)
        cursors = next_cursors
        sc = score(Stream('num', current, mod=29, seps=u['seps'], tag='rune', page=u['pages'][0]))
        pages.append(dict(page=u['label'], pages=u['pages'], final=list(current),
                          stages=stages, text=sc.get('text'), score=sc,
                          cursors=list(cursors)))
    # Compare with encrypting/decrypting the concatenation in one stack call.
    joined, spans = join_units(units)
    stacked = per_loop_skip_stack(
        joined['vals'], keys, modes=modes, offsets=offsets, skip_rune=skip_rune,
        policy=policy, transform=transform, caesar=caesar, new_index0=new_index0,
        seps=joined['seps'],
    )
    return dict(pages=pages, joined=stacked, spans=spans, cursors=cursors)


def continue_chain(units, steps, errors=None):
    """Run a length-preserving chain on the joined pages, then split by page."""
    load_all()
    joined, spans = join_units(units)
    start = Stream('num', joined['vals'], mod=29, seps=joined['seps'], tag='rune',
                   page=joined['pages'][0] if joined['pages'] else None)
    compiled = compile_steps(steps)
    results = []
    for step_dicts, out in execute(compiled, start, errors):
        rec = dict(steps=step_dicts, joined=out, pages=[], split_ok=False)
        if out.kind == 'num' and len(out.data) == len(joined['vals']):
            rec['split_ok'] = True
            for part in split_by_spans(out.data, spans):
                u = part['unit']
                seps = u['seps']
                sc = score(Stream('num', part['data'], mod=out.mod or 29, seps=seps,
                                  tag=out.tag, page=u['pages'][0]))
                rec['pages'].append(dict(
                    page=u['label'], pages=u['pages'], data=part['data'],
                    text=sc.get('text'), score=sc, start=part['start'], end=part['end'],
                ))
        rec['joined_score'] = score(out)
        results.append(rec)
    return dict(joined=joined, spans=spans, results=results)


def units_from_pages(page_nums, runes=None, lines=None, section=None, include_solved=False):
    units = []
    for n in page_nums:
        vals, seps = load_unit([n], runes, lines, section, include_solved=include_solved)
        if vals:
            units.append(dict(pages=[n], label=str(n), vals=vals, seps=seps))
    return units
