"""LPKnife Workbench — local HTTP server backed directly by the lpk Python package.

Zero external dependencies beyond Python 3.10+ stdlib and LPKnife's own requirements.
Run from the repository root:
    python lpknife/lpknife.py ui
or:
    python workbench/server.py
"""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, unquote
import datetime
import json
import os
import sys
import threading
import time
import uuid

BASE = Path(__file__).resolve().parent
REPO = BASE.parent
LPK_ROOT = REPO / 'lpknife'
if str(LPK_ROOT) not in sys.path:
    sys.path.insert(0, str(LPK_ROOT))

from lpk import data as lpk_data
from lpk.core import STEPS, Stream, compile_steps, combos, execute, load_all
from lpk.score import METRICS, score, views, sep_str
from lpk.tried import CALIBRATION, VERDICTS, TriedLog, canonical_recipe, recipe_hash, recipe_to_cli

load_all()

MAX_UI_COMBOS = 5000
_PRESET_LOCK = threading.Lock()

# Verified against LPKnife selftest & live runs
KNOWN_SOLVES = [
    {
        'id': 'known_p1_warning',
        'name': 'Page 1 — A Warning (Atbash)',
        'category': 'known_solves',
        'description': 'Verified solve: reversed Gematria Primus (quad -4.8782)',
        'pages': '1',
        'concat': False,
        'steps': [{'step': 'atbash'}],
    },
    {
        'id': 'known_p2_3_welcome',
        'name': 'Pages 2-3 — Welcome (Vigenere DIVINITY)',
        'category': 'known_solves',
        'description': 'Verified solve: Vigenere sub key=DIVINITY with F-skip beam (quad -4.5324)',
        'pages': '2,3',
        'concat': True,
        'steps': [{'step': 'vigenere', 'key': 'DIVINITY', 'op': 'sub', 'fskip': 'beam'}],
    },
    {
        'id': 'known_p4_wisdom',
        'name': 'Page 4 — Some Wisdom (Plain Runes)',
        'category': 'known_solves',
        'description': 'Verified solve: direct Gematria Primus reading (quad -5.1778)',
        'pages': '4',
        'concat': False,
        'steps': [],
    },
    {
        'id': 'known_p5_8_koan',
        'name': 'Pages 5-8 — A Koan (Atbash + Shift 3)',
        'category': 'known_solves',
        'description': 'Verified solve: reversed Gematria Primus then shift b=3 (quad -4.3513)',
        'pages': '5-8',
        'concat': True,
        'steps': [{'step': 'atbash'}, {'step': 'shift', 'b': 3}],
    },
    {
        'id': 'known_p13_14_koan2',
        'name': 'Pages 13-14 — Koan II (FIRFUMFERENFE)',
        'category': 'known_solves',
        'description': 'Verified solve: Vigenere sub key=FIRFUMFERENFE with F-skip beam (quad -4.6054)',
        'pages': '13,14',
        'concat': True,
        'steps': [{'step': 'vigenere', 'key': 'FIRFUMFERENFE', 'op': 'sub', 'fskip': 'beam'}],
    },
    {
        'id': 'known_p72_an_end',
        'name': 'Page 72 / LP2 p56 — An End (Totient Prime Stream)',
        'category': 'known_solves',
        'description': 'Verified calibration solve: prime_minus_1 sub with F-skip beam (quad -4.8570)',
        'pages': '72',
        'concat': False,
        'steps': [{'step': 'stream', 'source': 'prime_minus_1', 'op': 'sub', 'fskip': 'beam'}],
    },
    {
        'id': 'known_p73_parable',
        'name': 'Page 73 — Parable (Plain Runes)',
        'category': 'known_solves',
        'description': 'Verified solve: direct Gematria Primus reading (quad -4.8324)',
        'pages': '73',
        'concat': False,
        'steps': [],
    },
]

THEORETICAL_PRESETS = [
    {
        'id': 'p65_mask757_lead',
        'name': 'Page 65 — Scale 757 Mask Lead A',
        'category': 'theoretical',
        'description': '12-bit scale-757 mask (phase=10, keep=0) -> prime_minus_1 add -> group by word (quad -5.1246)',
        'pages': '65',
        'concat': False,
        'steps': [
            {'step': 'mask', 'mask': 757, 'phase': 10, 'keep': 0},
            {'step': 'stream', 'source': 'prime_minus_1', 'op': 'add'},
            {'step': 'group', 'by': 'word'},
        ],
    },
    {
        'id': 'p65_mask_sweep_96',
        'name': 'Page 65 — 96-Combo Mask Sweep (757/721/2228/3301)',
        'category': 'theoretical',
        'description': 'Sweep masks 757,721,2228,3301 x phase 0..11 x keep 0,1 -> prime_minus_1 add -> group by word',
        'pages': '65',
        'concat': False,
        'steps': [
            {'step': 'mask', 'mask': '757,721,2228,3301', 'phase': '0..11', 'keep': '0,1'},
            {'step': 'stream', 'source': 'prime_minus_1', 'op': 'add'},
            {'step': 'group', 'by': 'word'},
        ],
    },
    {
        'id': 'p65_mask757_word_totient',
        'name': 'Page 65 — Word-Unit Scale 757 Mask + Totient',
        'category': 'theoretical',
        'description': 'Filter whole words with 12-bit scale-757 mask -> prime_minus_1 sub -> group by word',
        'pages': '65',
        'concat': False,
        'steps': [
            {'step': 'mask', 'mask': 757, 'unit': 'word', 'keep': 1},
            {'step': 'stream', 'source': 'prime_minus_1', 'op': 'sub'},
            {'step': 'group', 'by': 'word'},
        ],
    },
]

BUILTIN_BY_ID = {p['id']: p for p in KNOWN_SOLVES + THEORETICAL_PRESETS}
# Backwards-compatible alias
BUILTIN_BY_ID['p72_solved_calibration'] = BUILTIN_BY_ID['known_p72_an_end']


def _now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


class UserPresetStore:
    """Thread-safe JSON-backed store for user-saved chain presets (separate from tried_log.json)."""

    def __init__(self, path=None):
        self.path = os.path.abspath(
            path or os.environ.get('LPKNIFE_USER_PRESETS') or os.path.join(str(LPK_ROOT), 'user_presets.json')
        )

    def _load_unlocked(self):
        if not os.path.isfile(self.path):
            return {'version': 1, 'presets': []}
        try:
            with open(self.path, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if isinstance(raw, dict) and isinstance(raw.get('presets'), list):
                return raw
        except (OSError, json.JSONDecodeError):
            pass
        return {'version': 1, 'presets': []}

    def _save_unlocked(self, data):
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write('\n')
        os.replace(tmp, self.path)

    def list(self):
        with _PRESET_LOCK:
            return list(self._load_unlocked()['presets'])

    def create(self, payload):
        name = str(payload.get('name') or '').strip()
        if not name:
            raise ValueError('Preset name is required')
        now = _now_iso()
        preset = {
            'id': 'usr_' + uuid.uuid4().hex[:10],
            'name': name,
            'category': 'user',
            'description': str(payload.get('description') or '').strip(),
            'pages': str(payload.get('pages') or '65').strip(),
            'concat': bool(payload.get('concat', False)),
            'runes': str(payload.get('runes') or ''),
            'lines': str(payload.get('lines') or ''),
            'section': str(payload.get('section') or ''),
            'letters': str(payload.get('letters') or ''),
            'steps': payload.get('steps') or [],
            'created_at': now,
            'updated_at': now,
        }
        with _PRESET_LOCK:
            data = self._load_unlocked()
            data['presets'].insert(0, preset)
            self._save_unlocked(data)
            return preset, list(data['presets'])

    def update(self, pid, payload):
        with _PRESET_LOCK:
            data = self._load_unlocked()
            target = next((p for p in data['presets'] if p.get('id') == pid), None)
            if not target:
                raise KeyError(f'User preset {pid!r} not found')
            for k in ('name', 'description', 'pages', 'runes', 'lines', 'section', 'letters'):
                if k in payload and payload[k] is not None:
                    val = str(payload[k]).strip()
                    if k == 'name' and not val:
                        raise ValueError('Preset name cannot be empty')
                    target[k] = val
            if 'concat' in payload:
                target['concat'] = bool(payload['concat'])
            if 'steps' in payload and isinstance(payload['steps'], list):
                target['steps'] = payload['steps']
            target['updated_at'] = _now_iso()
            self._save_unlocked(data)
            return dict(target), list(data['presets'])

    def delete(self, pid):
        with _PRESET_LOCK:
            data = self._load_unlocked()
            before = len(data['presets'])
            data['presets'] = [p for p in data['presets'] if p.get('id') != pid]
            if len(data['presets']) == before:
                raise KeyError(f'User preset {pid!r} not found')
            self._save_unlocked(data)
            return list(data['presets'])

    def export_json(self):
        with _PRESET_LOCK:
            return json.dumps(self._load_unlocked(), indent=2, ensure_ascii=False)

    def import_presets(self, raw):
        items = raw.get('presets') if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise ValueError('Expected a JSON list of presets or {"presets": [...]}')
        now = _now_iso()
        added = 0
        with _PRESET_LOCK:
            data = self._load_unlocked()
            existing_ids = {p.get('id') for p in data['presets']}
            for item in items:
                if not isinstance(item, dict) or not item.get('name'):
                    continue
                pid = str(item.get('id') or ('usr_' + uuid.uuid4().hex[:10]))
                if pid in existing_ids:
                    pid = 'usr_' + uuid.uuid4().hex[:10]
                existing_ids.add(pid)
                data['presets'].append({
                    'id': pid,
                    'name': str(item['name']).strip(),
                    'category': 'user',
                    'description': str(item.get('description') or ''),
                    'pages': str(item.get('pages') or '65'),
                    'concat': bool(item.get('concat', False)),
                    'runes': str(item.get('runes') or ''),
                    'lines': str(item.get('lines') or ''),
                    'section': str(item.get('section') or ''),
                    'letters': str(item.get('letters') or ''),
                    'steps': item.get('steps') or [],
                    'created_at': item.get('created_at') or now,
                    'updated_at': now,
                })
                added += 1
            self._save_unlocked(data)
            return added, list(data['presets'])


def _stream_tokens(stream):
    if stream.kind != 'num' or stream.mod != 29 or not stream.data:
        return None
    seps = stream.seps if (stream.seps and len(stream.seps) == len(stream.data)) else [''] * len(stream.data)
    tokens = []
    gp_sum = 0
    for v, sp in zip(stream.data, seps):
        idx = int(v) % 29
        p = lpk_data.PRIME_VALUES[idx]
        gp_sum += p
        tokens.append({
            'i': idx,
            'r': lpk_data.RUNES[idx],
            'l': lpk_data.LAT[idx],
            'p': p,
            'sep': sp,
            'br': sep_str(sp),
        })
    return {'tokens': tokens, 'gp_sum': gp_sum}


def _pages_summary():
    raw_pages = lpk_data.pages()
    out = []
    for i, text in sorted(raw_pages.items()):
        vals, seps, lines, _ = lpk_data.parse_runes(text)
        words = sum(1 for sp in seps if any(c in sp for c in '-.&$§/\n')) + (1 if vals else 0)
        gp_sum = sum(lpk_data.PRIME_VALUES[v] for v in vals)
        preview = ''.join(lpk_data.RUNES[v] + (' ' if '-' in sp else '') for v, sp in zip(vals[:24], seps[:24]))
        out.append({
            'page': i,
            'runes': len(vals),
            'words': words,
            'lines': max(lines) if lines else 0,
            'solved': i in lpk_data.SOLVED,
            'status': lpk_data.status(i),
            'lp2_image': (i - 16) if i >= 16 else None,
            'gp_sum': gp_sum,
            'preview': preview,
        })
    return out


def _page_detail(n):
    raw_pages = lpk_data.pages()
    if n not in raw_pages:
        return None
    text = raw_pages[n]
    vals, seps, lines, sects = lpk_data.parse_runes(text)
    tokens = []
    freq = [0] * 29
    gp_sum = 0
    for v, sp, ln, sc in zip(vals, seps, lines, sects):
        freq[v] += 1
        p = lpk_data.PRIME_VALUES[v]
        gp_sum += p
        tokens.append({
            'i': v,
            'r': lpk_data.RUNES[v],
            'l': lpk_data.LAT[v],
            'p': p,
            'sep': sp,
            'br': sep_str(sp),
            'line': ln,
            'sect': sc,
        })
    words = sum(1 for sp in seps if any(c in sp for c in '-.&$§/\n')) + (1 if vals else 0)
    return {
        'page': n,
        'status': lpk_data.status(n),
        'solved': n in lpk_data.SOLVED,
        'lp2_image': (n - 16) if n >= 16 else None,
        'runes': len(vals),
        'words': words,
        'lines': max(lines) if lines else 0,
        'gp_sum': gp_sum,
        'raw': text,
        'tokens': tokens,
        'freq': [
            {'i': i, 'r': lpk_data.RUNES[i], 'l': lpk_data.LAT[i], 'p': lpk_data.PRIME_VALUES[i], 'count': freq[i]}
            for i in range(29)
        ],
    }


def _repo_presets():
    out = []
    pdir = LPK_ROOT / 'presets'
    if pdir.is_dir():
        for f in sorted(pdir.glob('*.json')):
            try:
                p = json.loads(f.read_text(encoding='utf-8'))
                out.append({
                    'id': f.stem,
                    'name': f.stem.replace('_', ' '),
                    'category': p.get('category', 'theoretical'),
                    'description': p.get('description', ''),
                    'pages': str(p.get('pages', '')),
                    'concat': bool(p.get('concat', False)),
                    'steps': p.get('steps') or (p.get('pipelines', [{}])[0].get('steps') if p.get('pipelines') else []),
                    'from_repo': True,
                })
            except Exception:
                pass
    return out


def _categorized_presets():
    tlog = TriedLog()
    leads = []
    for e in tlog.list_entries(verdict='lead', sort='best_score', limit=25):
        rec = e.get('recipe') or {}
        pages = rec.get('pages') or []
        leads.append({
            'id': 'lead_' + e['hash'],
            'hash': e['hash'],
            'name': f"p{'+'.join(map(str, pages))} · quad {e['best_score']:.4f}" if isinstance(e.get('best_score'), (int, float)) else f"p{'+'.join(map(str, pages))}",
            'category': 'leads',
            'description': (e.get('top_plaintext') or '')[:90],
            'pages': ('+' if rec.get('concat') else ',').join(map(str, pages)),
            'concat': bool(rec.get('concat', False)),
            'runes': rec.get('runes') or '',
            'lines': rec.get('lines') or '',
            'section': rec.get('section') or '',
            'letters': rec.get('letters') or '',
            'steps': [{'step': s['step'], **(s.get('params') or {})} for s in (rec.get('steps') or [])],
            'score': e.get('best_score'),
        })
    repo = _repo_presets()
    return {
        'known_solves': KNOWN_SOLVES,
        'theoretical': THEORETICAL_PRESETS + [p for p in repo if p.get('category') != 'comprehensive'],
        'comprehensive': [p for p in repo if p.get('category') == 'comprehensive'],
        'leads': leads,
        'user': UserPresetStore().list(),
    }


def _meta():
    load_all()
    steps_out = []
    groups = {}
    for name, sd in STEPS.items():
        params = [{'name': k, 'default': d, 'help': h} for k, (d, h) in sd.params.items()]
        item = {
            'name': name,
            'group': sd.group,
            'doc': sd.doc,
            'accepts': list(sd.accepts),
            'fan': sd.fan,
            'params': params,
        }
        steps_out.append(item)
        groups.setdefault(sd.group, []).append(name)

    plugins = []
    pldir = LPK_ROOT / 'plugins'
    if pldir.is_dir():
        for f in sorted(pldir.glob('*.py')):
            if not f.name.startswith('_'):
                plugins.append({'file': f.name, 'size': f.stat().st_size})

    return {
        'steps': steps_out,
        'groups': groups,
        'presets': _categorized_presets(),
        'plugins': plugins,
        'metrics': list(METRICS),
        'verdicts': list(VERDICTS),
        'calibration': CALIBRATION,
        'gp': [{'i': i, 'r': r, 'l': l, 'p': p} for i, (r, l, p) in enumerate(lpk_data.GP)],
        'tried_log_path': TriedLog().path,
        'user_presets_path': UserPresetStore().path,
    }


def _load_preset(name):
    if name in BUILTIN_BY_ID:
        return BUILTIN_BY_ID[name]
    for up in UserPresetStore().list():
        if up.get('id') == name:
            return up
    pdir = (LPK_ROOT / 'presets').resolve()
    cand = (pdir / f'{name}.json').resolve()
    if cand.is_file() and cand.is_relative_to(pdir):
        return json.loads(cand.read_text(encoding='utf-8'))
    return None


def _run_chain(payload):
    load_all()
    t0 = time.perf_counter()
    pages_spec = str(payload.get('pages') or '65').strip()
    concat = bool(payload.get('concat', False))
    runes_slice = payload.get('runes') or None
    lines_slice = payload.get('lines') or None
    section_slice = payload.get('section') or None
    letters_spec = payload.get('letters') or None
    rank = payload.get('rank') or 'quad'
    if rank not in METRICS:
        rank = 'quad'
    top_n = max(1, min(200, int(payload.get('top') or 50)))
    min_word = max(2, min(12, int(payload.get('min_word') or 4)))
    skip_tried = bool(payload.get('skip_tried', True))
    log_tried = bool(payload.get('log_tried', True))
    raw_steps = payload.get('steps') or []

    step_specs = []
    for st in raw_steps:
        if isinstance(st, str):
            if st.strip():
                step_specs.append(st.strip())
        elif isinstance(st, dict):
            if st.get('enabled', True) is False:
                continue
            d = {'step': st.get('step') or st.get('name')}
            params = st.get('params') if isinstance(st.get('params'), dict) else {
                k: v for k, v in st.items() if k not in ('step', 'name', 'enabled')
            }
            for k, v in params.items():
                if v is not None and v != '':
                    d[k] = v
            step_specs.append(d)

    comp = compile_steps(step_specs)
    n_combos = combos(comp)

    if '+' in pages_spec:
        page_groups = lpk_data.ordered_groups(pages_spec)
    else:
        nums = lpk_data.select_pages(pages_spec)
        page_groups = [nums] if concat else [[n] for n in nums]

    units = []
    for g in page_groups:
        vals, seps = lpk_data.load_unit(g, runes_slice, lines_slice, section_slice)
        if vals:
            label = str(g[0]) if len(g) == 1 else '+'.join(map(str, g))
            units.append({'pages': g, 'label': label, 'vals': vals, 'seps': seps})

    if not units:
        raise ValueError(f'No runes found for pages={pages_spec!r}')

    total_planned = n_combos * len(units)
    if total_planned > MAX_UI_COMBOS:
        raise ValueError(
            f'Planned sweep has {total_planned:,} combinations (UI limit is {MAX_UI_COMBOS:,}). '
            'Narrow the parameter range here, or run the full sweep via the CLI.'
        )

    tlog = TriedLog()
    dead = tlog.dead_hashes() if skip_tried else set()

    results = []
    skipped_hashes = []
    errors = {}
    tried_batch = []

    for u in units:
        start = Stream('num', u['vals'], mod=29, seps=u['seps'], tag='rune', page=u['pages'][0])
        for steps_used, out_stream in execute(comp, start, errors):
            crec = canonical_recipe(
                u['pages'], steps_used,
                runes=runes_slice, lines=lines_slice, section=section_slice,
                letters=letters_spec, concat=concat or ('+' in pages_spec),
            )
            h = recipe_hash(crec)
            if skip_tried and h in dead:
                skipped_hashes.append(h)
                continue
            sc = score(out_stream, min_word, letters_spec)
            tok_info = _stream_tokens(out_stream)
            rec_item = {
                'hash': h,
                'pages': u['pages'],
                'unit': u['label'],
                'steps': steps_used,
                'recipe': crec,
                'cli_cmd': recipe_to_cli(crec),
                'kind': out_stream.kind,
                'mod': out_stream.mod,
                'tag': out_stream.tag,
                'scores': {
                    'quad': sc['quad'],
                    'qstrict': sc['qstrict'],
                    'words': sc['words'],
                    'cribs': sc['cribs'],
                    'printable': sc['printable'],
                    'ioc': sc['ioc'],
                    'entropy': sc['entropy'],
                    'low_entropy': sc['low_entropy'],
                    'magic': sc['magic'],
                    'length': sc['length'],
                    'letters': sc['letters'],
                },
                'word_list': sc['word_list'],
                'crib_list': sc['crib_list'],
                'magic_list': sc['magic_list'],
                'text': sc['text'],
                'hex': sc['hex'],
                'tokens': tok_info['tokens'] if tok_info else None,
                'gp_sum': tok_info['gp_sum'] if tok_info else None,
            }
            results.append(rec_item)
            if log_tried and len(tried_batch) <= 500:
                tried_batch.append({
                    'recipe': crec,
                    'scores': sc,
                    'plaintext': sc['text'],
                    'metric': rank,
                })

    results.sort(
        key=lambda r: float('-inf') if r['scores'].get(rank) is None else float(r['scores'][rank]),
        reverse=True,
    )

    logged_map = {}
    if log_tried and results:
        to_log = tried_batch if len(results) <= 500 else [
            {'recipe': r['recipe'], 'scores': r['scores'], 'plaintext': r['text'], 'metric': rank}
            for r in results[:top_n]
        ]
        for entry in tlog.record_many(to_log):
            logged_map[entry['hash']] = entry

    for r in results:
        entry = logged_map.get(r['hash']) or tlog.get(r['hash'])
        if entry:
            r['verdict'] = entry.get('verdict', 'untested')
            r['verdict_source'] = entry.get('verdict_source', 'auto')
            r['runs'] = entry.get('runs', 1)
            r['notes'] = entry.get('notes', '')
        else:
            r['verdict'] = 'untested'
            r['verdict_source'] = 'auto'
            r['runs'] = 1
            r['notes'] = ''

    # Step-by-step live trace for single-combo, single-unit runs
    step_trace = None
    if len(units) == 1 and n_combos == 1 and len(results) == 1:
        u = units[0]
        cur = Stream('num', u['vals'], mod=29, seps=u['seps'], tag='rune', page=u['pages'][0])
        step_trace = [{
            'index': 0,
            'step': f"Page {u['label']} (input runes)",
            'kind': cur.kind,
            'length': len(cur.data),
            'text': views(cur)[0],
        }]
        for idx, (sd, grid) in enumerate(comp, 1):
            params = {k: v[0] for k, v in grid.items()}
            try:
                nxt = sd.fn(cur, **params)
                cur = (nxt[0][1] if nxt else cur) if sd.fan else nxt
                step_trace.append({
                    'index': idx,
                    'step': sd.name,
                    'params': params,
                    'kind': cur.kind,
                    'length': len(cur.data),
                    'text': views(cur)[0],
                })
            except Exception as exc:
                step_trace.append({'index': idx, 'step': sd.name, 'error': str(exc)})
                break

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    top_results = results[:top_n]
    best_quad = None
    for r in top_results:
        q = r['scores'].get('quad')
        if q is not None and (best_quad is None or q > best_quad):
            best_quad = q

    return {
        'summary': {
            'total_planned': total_planned,
            'executed': len(results),
            'returned': len(top_results),
            'skipped_dead': len(skipped_hashes),
            'skipped_hashes': skipped_hashes[:50],
            'elapsed_ms': elapsed_ms,
            'rank': rank,
            'best_quad': best_quad,
            'calibration': CALIBRATION,
            'errors': errors,
        },
        'results': top_results,
        'step_trace': step_trace,
        'tried_stats': tlog.stats(),
    }


def _list_cli_runs():
    rdir = LPK_ROOT / 'lpk_runs'
    if not rdir.is_dir():
        return []
    out = []
    for d in sorted(rdir.iterdir(), reverse=True):
        if d.is_dir() and (d / 'top.json').is_file():
            cfg = {}
            if (d / 'config.json').is_file():
                try:
                    cfg = json.loads((d / 'config.json').read_text(encoding='utf-8'))
                except Exception:
                    pass
            out.append({'name': d.name, 'pages': cfg.get('pages', ''), 'rank': cfg.get('rank', 'quad')})
    return out[:60]


def _load_cli_run(name):
    rdir = (LPK_ROOT / 'lpk_runs').resolve()
    target = (rdir / name / 'top.json').resolve()
    if not target.is_file() or not target.is_relative_to(rdir):
        return None
    top_data = json.loads(target.read_text(encoding='utf-8'))
    rows = []
    for metric, items in top_data.items():
        for it in items:
            rows.append({
                'metric_bucket': metric,
                'page': it.get('unit'),
                'quad': it.get('quad'),
                'qstrict': it.get('qstrict'),
                'words': it.get('words'),
                'cribs': it.get('cribs'),
                'ioc': it.get('ioc'),
                'steps': ' | '.join(s.get('step', '') for s in (it.get('steps') or [])),
                'text': it.get('text', ''),
            })
    return {'name': name, 'rows': rows}


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        '.ttf': 'font/ttf',
        '.woff2': 'font/woff2',
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(BASE / 'static'), **kwargs)

    def log_message(self, fmt, *args):
        if os.getenv('LP_QUIET') != '1':
            super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header(
            'Content-Security-Policy',
            "default-src 'self'; font-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
        )
        self.send_header('X-Content-Type-Options', 'nosniff')
        super().end_headers()

    def _send_json(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_text(self, text, content_type='text/plain; charset=utf-8', filename=None, status=200):
        raw = text.encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        if filename:
            self.send_header('Content-Disposition', f'attachment; filename="{filename}"')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self):
        length = int(self.headers.get('Content-Length') or 0)
        if length > 10_000_000:
            raise ValueError('Request body too large')
        body = self.rfile.read(length) if length else b'{}'
        return json.loads(body.decode('utf-8'))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        try:
            if path == '/resources':
                result = {}
                for name in ['README.md', 'AGENTS.md', 'lpknife/README.md', 'data/master.txt']:
                    p = (REPO / name).resolve()
                    if p.is_file() and p.is_relative_to(REPO):
                        result[name] = p.read_text(encoding='utf-8', errors='replace')
                folder = LPK_ROOT / 'plugins'
                result['plugins'] = sorted(p.name for p in folder.glob('*.py') if not p.name.startswith('_'))
                return self._send_json(result)

            if path == '/api/meta':
                return self._send_json(_meta())

            if path == '/api/presets':
                return self._send_json(_categorized_presets())

            if path == '/api/user-presets':
                store = UserPresetStore()
                return self._send_json({'path': store.path, 'presets': store.list()})

            if path == '/api/user-presets/export':
                return self._send_text(
                    UserPresetStore().export_json(),
                    'application/json; charset=utf-8',
                    filename='lpknife_user_presets.json',
                )

            if path == '/api/pages':
                return self._send_json({'pages': _pages_summary()})

            if path.startswith('/api/pages/'):
                num_str = path[len('/api/pages/'):].strip('/')
                if not num_str.isdigit():
                    return self._send_json({'error': 'Invalid page number'}, 400)
                detail = _page_detail(int(num_str))
                if not detail:
                    return self._send_json({'error': 'Page not found'}, 404)
                return self._send_json(detail)

            if path.startswith('/api/preset/'):
                name = unquote(path[len('/api/preset/'):].strip('/'))
                preset = _load_preset(name)
                if not preset:
                    return self._send_json({'error': f'Preset {name!r} not found'}, 404)
                return self._send_json(preset)

            if path == '/api/tried':
                tlog = TriedLog()
                verdict = (qs.get('verdict') or [None])[0]
                page = (qs.get('page') or [None])[0]
                q = (qs.get('q') or [None])[0]
                sort = (qs.get('sort') or ['last_tried'])[0]
                limit_str = (qs.get('limit') or ['500'])[0]
                limit = int(limit_str) if limit_str.isdigit() else 500
                entries = tlog.list_entries(verdict=verdict, page=page, q=q, sort=sort, limit=limit)
                return self._send_json({
                    'stats': tlog.stats(),
                    'calibration': CALIBRATION,
                    'path': tlog.path,
                    'entries': entries,
                })

            if path == '/api/tried/export':
                tlog = TriedLog()
                fmt = (qs.get('format') or ['json'])[0].lower()
                if fmt == 'csv':
                    return self._send_text(tlog.export_csv(), 'text/csv; charset=utf-8', filename='lpknife_tried_log.csv')
                return self._send_text(tlog.export_json(), 'application/json; charset=utf-8', filename='lpknife_tried_log.json')

            if path == '/api/runs':
                return self._send_json({'runs': _list_cli_runs()})

            if path.startswith('/api/runs/'):
                rname = unquote(path[len('/api/runs/'):].strip('/'))
                rdata = _load_cli_run(rname)
                if not rdata:
                    return self._send_json({'error': 'Run not found'}, 404)
                return self._send_json(rdata)

        except Exception as exc:
            return self._send_json({'error': str(exc)}, 400)

        return super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path == '/api/run':
                return self._send_json(_run_chain(self._read_json_body()))

            if path == '/api/user-presets':
                preset, all_p = UserPresetStore().create(self._read_json_body())
                return self._send_json({'preset': preset, 'presets': all_p}, 201)

            if path == '/api/user-presets/import':
                added, all_p = UserPresetStore().import_presets(self._read_json_body())
                return self._send_json({'added': added, 'presets': all_p})

            if path.startswith('/api/tried/'):
                h = unquote(path[len('/api/tried/'):].strip('/'))
                payload = self._read_json_body()
                tlog = TriedLog()
                updated = tlog.set_verdict(h, verdict=payload.get('verdict'), notes=payload.get('notes'))
                return self._send_json({'entry': updated, 'stats': tlog.stats()})

            return self._send_json({'error': f'Unknown endpoint: {path}'}, 404)
        except KeyError as exc:
            return self._send_json({'error': str(exc)}, 404)
        except Exception as exc:
            return self._send_json({'error': str(exc)}, 400)

    def do_PATCH(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith('/api/user-presets/'):
                pid = unquote(path[len('/api/user-presets/'):].strip('/'))
                updated, all_p = UserPresetStore().update(pid, self._read_json_body())
                return self._send_json({'preset': updated, 'presets': all_p})
            return self._send_json({'error': f'Unknown endpoint: {path}'}, 404)
        except KeyError as exc:
            return self._send_json({'error': str(exc)}, 404)
        except Exception as exc:
            return self._send_json({'error': str(exc)}, 400)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith('/api/user-presets/'):
                pid = unquote(path[len('/api/user-presets/'):].strip('/'))
                all_p = UserPresetStore().delete(pid)
                return self._send_json({'presets': all_p})
            return self._send_json({'error': f'Unknown endpoint: {path}'}, 404)
        except KeyError as exc:
            return self._send_json({'error': str(exc)}, 404)
        except Exception as exc:
            return self._send_json({'error': str(exc)}, 400)


def serve(host=None, port=None):
    bind_host = host or os.getenv('LP_BIND', '127.0.0.1')
    bind_port = int(port or os.getenv('LP_PORT', '3301'))
    srv = ThreadingHTTPServer((bind_host, bind_port), Handler)
    print(f'LPKnife Workbench running at http://{bind_host}:{bind_port}  (Ctrl+C to stop)', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print('\nStopping LPKnife Workbench.')
        srv.server_close()


if __name__ == '__main__':
    serve()
