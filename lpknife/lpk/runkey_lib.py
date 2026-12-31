"""Running-key text library: load public-domain texts and transliterate to GP indices.

Drop a .txt file in lpknife/runkey_texts/ to add a key. Curated entries live in
catalog.json with a source and licence note. The virtual id ``lp_solved`` is the
known solved Liber Primus plaintext, used only as a key source.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from functools import lru_cache

from .data import ROOT, key_to_indices, load_unit
from .score import LAT

LIB_DIR = os.path.join(ROOT, 'runkey_texts')
CATALOG_PATH = os.path.join(LIB_DIR, 'catalog.json')

# Same known-solution chains used for IoC calibration. Key source only; not a page scan.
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


def library_dir():
    return os.environ.get('LPKNIFE_RUNKEY') or LIB_DIR


def _fold(text):
    text = (text.replace('æ', 'ae').replace('Æ', 'AE')
                .replace('œ', 'oe').replace('Œ', 'OE')
                .replace('ð', 'd').replace('Ð', 'D')
                .replace('þ', 'th').replace('Þ', 'TH'))
    text = unicodedata.normalize('NFKD', text)
    return ''.join(c for c in text if not unicodedata.combining(c))


def text_to_gp(text):
    """Latin text -> Gematria Primus indices. Non-letters are dropped."""
    letters = re.sub(r'[^A-Z]', '', _fold(text).upper())
    if not letters:
        return []
    return key_to_indices(letters)


def gp_to_latin(indices):
    return ''.join(LAT[int(v) % 29] for v in indices)


def load_catalog():
    path = os.path.join(library_dir(), 'catalog.json')
    if os.path.isfile(path):
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    return {'texts': [], 'omitted': []}


def _solved_plaintext_indices():
    from .core import Stream, compile_steps, execute, load_all
    load_all()
    runes = []
    for pages, steps in _SOLVED_PLAINTEXT:
        # Key-source use of solved plaintext. load_unit still requires the opt-in.
        vals, seps = load_unit(pages, include_solved=True)
        start = Stream('num', vals, mod=29, seps=seps)
        out = start if not steps else next(execute(compile_steps(steps), start))[1]
        runes.extend(int(v) % 29 for v in out.data)
    return runes


def _discover_files():
    folder = library_dir()
    if not os.path.isdir(folder):
        return []
    return sorted(f for f in os.listdir(folder) if f.endswith('.txt') and not f.startswith('_'))


@lru_cache(maxsize=1)
def list_texts():
    """Catalog entries plus any extra .txt dropped in the folder."""
    cat = load_catalog()
    by_id = {}
    listed_files = set()
    for entry in cat.get('texts') or []:
        item = dict(entry)
        by_id[item['id']] = item
        if item.get('file'):
            listed_files.add(item['file'])
    extras = []
    for fname in _discover_files():
        if fname in listed_files:
            continue
        stem = fname[:-4]
        extras.append(dict(
            id=stem, title=stem, author='', file=fname, year=None,
            source='User-added file in the running-key folder',
            licence='Unknown; only add public-domain texts to this public repository',
            extra=True,
        ))
        by_id[stem] = extras[-1]
    ordered = [by_id[e['id']] for e in (cat.get('texts') or []) if e['id'] in by_id]
    ordered.extend(extras)
    return ordered


def text_meta(text_id):
    for item in list_texts():
        if item['id'] == text_id:
            return item
    raise KeyError(f'unknown running-key text {text_id!r}; see: lpknife.py runkey --list')


def resolve_ids(spec):
    """'all' | comma list of ids | a filesystem path."""
    if spec is None or str(spec).strip().lower() in ('', 'all', '*'):
        return [t['id'] for t in list_texts()]
    out = []
    for part in str(spec).split(','):
        part = part.strip()
        if not part:
            continue
        if os.path.isfile(part):
            out.append(part)
        else:
            text_meta(part)
            out.append(part)
    if not out:
        raise ValueError('no running-key texts selected')
    return out


@lru_cache(maxsize=64)
def load_key(text_id):
    """Return GP indices for a library id or a .txt path."""
    if text_id == 'lp_solved':
        return tuple(_solved_plaintext_indices())
    if os.path.isfile(text_id):
        raw = open(text_id, encoding='utf-8', errors='replace').read()
        return tuple(text_to_gp(raw))
    meta = text_meta(text_id)
    if meta.get('virtual') or meta.get('kind') == 'gp_indices':
        if meta['id'] == 'lp_solved':
            return tuple(_solved_plaintext_indices())
        raise ValueError(f'virtual text {text_id!r} has no loader')
    path = os.path.join(library_dir(), meta['file'])
    raw = open(path, encoding='utf-8', errors='replace').read()
    gp = text_to_gp(raw)
    if not gp:
        raise ValueError(f'text {text_id!r} produced no Gematria Primus symbols')
    return tuple(gp)


def key_length(text_id):
    return len(load_key(text_id))


def describe_library():
    rows = []
    for item in list_texts():
        n = key_length(item['id'] if not item.get('file') or item.get('virtual') else item['id'])
        rows.append({**item, 'gp_length': n})
    return rows
