"""Persistent tried-methods log shared by the LPKnife CLI and Workbench UI.

Every evaluated recipe (canonical pages + ordered normalized steps) is hashed and stored
with its full raw plaintext, scores, timestamps, run count, and verdict (lead / dead / untested).
Nothing is ever deleted: 'dead' only flags a recipe as skippable on future runs/sweeps.
"""
import csv
import datetime
import hashlib
import io
import json
import os
import threading
from .core import STEPS, load_all
from .data import ROOT

CALIBRATION = {
    'solved_p72': -5.62,
    'random_avg': -7.45,
    'lead_threshold': -6.20,
    'dead_threshold': -6.80,
}

VERDICTS = ('lead', 'dead', 'untested')

_LOCK = threading.Lock()


def default_path():
    return os.environ.get('LPKNIFE_TRIED_LOG') or os.path.join(ROOT, 'tried_log.json')


def _now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def _norm_val(v):
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    if isinstance(v, (list, tuple)):
        return [_norm_val(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _norm_val(val) for k, val in sorted(v.items())}
    return str(v)


def canonical_step(step_dict):
    """Normalize a concrete step dict {'step': name, ...params} using registered defaults."""
    load_all()
    if isinstance(step_dict, (list, tuple)) and len(step_dict) == 2:
        name, raw_params = step_dict[0], dict(step_dict[1] or {})
    else:
        d = dict(step_dict)
        name = d.pop('step', None) or d.pop('name')
        raw_params = d.pop('params', None)
        if raw_params is None:
            raw_params = d
        else:
            raw_params = {**raw_params, **d}
    sd = STEPS.get(name)
    params = {}
    if sd:
        for k, (default, _help) in sorted(sd.params.items()):
            params[k] = _norm_val(raw_params.get(k, default))
        for k in sorted(raw_params):
            if k not in params:
                params[k] = _norm_val(raw_params[k])
    else:
        for k in sorted(raw_params):
            params[k] = _norm_val(raw_params[k])
    return {'step': name, 'params': params}


def canonical_recipe(pages, steps, *, runes=None, lines=None, section=None, letters=None, concat=False, sweep=None):
    """Build a canonical, deterministic recipe dict."""
    rec = {
        'pages': [int(p) for p in pages],
        'steps': [canonical_step(s) for s in (steps or [])],
    }
    if concat and len(rec['pages']) > 1:
        rec['concat'] = True
    if runes:
        rec['runes'] = str(runes)
    if lines:
        rec['lines'] = str(lines)
    if section:
        rec['section'] = str(section)
    if letters:
        rec['letters'] = str(letters)
    if sweep:
        rec['sweep'] = _norm_val(sweep)
    return rec


def recipe_hash(recipe):
    """Deterministic 16-char SHA-256 hash of a canonical recipe."""
    payload = json.dumps(recipe, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]


def recipe_to_cli(recipe):
    """Render a canonical recipe as a copy-pasteable lpknife.py CLI command."""
    load_all()
    pages = recipe.get('pages') or []
    if len(pages) == 1:
        p_arg = str(pages[0])
    elif recipe.get('concat'):
        p_arg = '+'.join(map(str, pages))
    else:
        p_arg = ','.join(map(str, pages))
    parts = ['python lpknife.py run', f'--pages {p_arg}']
    if recipe.get('runes'):
        parts.append(f"--runes {recipe['runes']}")
    if recipe.get('lines'):
        parts.append(f"--lines {recipe['lines']}")
    if recipe.get('section'):
        parts.append(f"--section {recipe['section']}")
    if recipe.get('letters'):
        parts.append(f"--letters {recipe['letters']}")
    for st in recipe.get('steps') or []:
        name = st['step']
        sd = STEPS.get(name)
        non_default = []
        for k, v in (st.get('params') or {}).items():
            default = sd.params[k][0] if (sd and k in sd.params) else None
            if v == default or (v is None and str(default).lower() == 'none'):
                continue
            if True:
                val = str(v).lower() if isinstance(v, bool) else str(v)
                non_default.append(f'{k}={val}')
        if non_default:
            parts.append(f'--step "{name}:{";".join(non_default)}"')
        else:
            parts.append(f'--step "{name}"')
    return ' '.join(parts)


def auto_verdict(scores):
    """Assign an automatic verdict from scores against LPKnife calibration.
    'dead' only marks a recipe as skippable; full output is always retained.
    """
    if not scores:
        return 'untested'
    quad = scores.get('quad')
    cribs = scores.get('cribs') or 0
    magic = scores.get('magic') or 0
    words = scores.get('words') or 0
    if cribs >= 1 or magic >= 1:
        return 'lead'
    if quad is not None:
        if quad >= CALIBRATION['lead_threshold']:
            return 'lead'
        if words >= 12 and quad >= -6.50:
            return 'lead'
        if quad < CALIBRATION['dead_threshold'] and words < 8:
            return 'dead'
        return 'untested'
    return 'untested'


class TriedLog:
    """Thread-safe JSON-backed persistent log of tried LPKnife recipes."""

    def __init__(self, path=None):
        self.path = os.path.abspath(path or default_path())
        self._data = None

    def _empty(self):
        return {'version': 1, 'calibration': CALIBRATION, 'entries': {}}

    def load(self):
        if not os.path.isfile(self.path):
            self._data = self._empty()
            return self._data
        try:
            with open(self.path, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if not isinstance(raw, dict) or not isinstance(raw.get('entries'), dict):
                self._data = self._empty()
            else:
                self._data = raw
        except (OSError, json.JSONDecodeError):
            self._data = self._empty()
        return self._data

    def _ensure(self):
        if self._data is None:
            self.load()
        return self._data

    def save(self):
        data = self._ensure()
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write('\n')
        os.replace(tmp, self.path)

    def get(self, h):
        with _LOCK:
            self.load()
            return self._data['entries'].get(h)

    def is_dead(self, h):
        with _LOCK:
            self.load()
            e = self._data['entries'].get(h)
            return bool(e and e.get('verdict') == 'dead')

    def dead_hashes(self):
        with _LOCK:
            self.load()
            return {h for h, e in self._data['entries'].items() if e.get('verdict') == 'dead'}

    def record_many(self, items):
        """Record a batch of dicts: {recipe, scores, plaintext, metric}. Returns list of stored entries."""
        if not items:
            return []
        now = _now_iso()
        out = []
        with _LOCK:
            data = self.load()
            entries = data['entries']
            for item in items:
                recipe = item['recipe']
                h = recipe_hash(recipe)
                sc = item.get('scores') or {}
                metric = item.get('metric') or 'quad'
                best_val = sc.get(metric)
                if best_val is None:
                    best_val = sc.get('quad')
                plaintext = item.get('plaintext') if item.get('plaintext') is not None else sc.get('text', '')
                compact_scores = {
                    k: sc[k] for k in ('quad', 'qstrict', 'words', 'cribs', 'printable', 'ioc', 'low_entropy', 'magic', 'len')
                    if k in sc and sc[k] is not None
                }
                near_miss = bool(sc.get('near_miss'))
                near_miss_info = sc.get('near_miss_info')
                existing = entries.get(h)
                if existing:
                    existing['last_tried'] = now
                    existing['runs'] = int(existing.get('runs', 1)) + 1
                    existing['scores'] = compact_scores
                    existing['best_score'] = best_val
                    existing['metric'] = metric
                    existing['top_plaintext'] = plaintext
                    existing['near_miss'] = near_miss
                    if near_miss_info:
                        existing['near_miss_info'] = near_miss_info
                    if existing.get('verdict_source') != 'user':
                        existing['verdict'] = auto_verdict(compact_scores)
                    out.append(dict(existing))
                else:
                    entry = {
                        'hash': h,
                        'recipe': recipe,
                        'recipe_cli': recipe_to_cli(recipe),
                        'first_tried': now,
                        'last_tried': now,
                        'runs': 1,
                        'best_score': best_val,
                        'metric': metric,
                        'scores': compact_scores,
                        'top_plaintext': plaintext,
                        'verdict': auto_verdict(compact_scores),
                        'verdict_source': 'auto',
                        'notes': '',
                        'near_miss': near_miss,
                        'near_miss_info': near_miss_info or {},
                    }
                    entries[h] = entry
                    out.append(dict(entry))
            self.save()
        return out

    def record(self, recipe, scores, plaintext=None, metric='quad'):
        return self.record_many([{'recipe': recipe, 'scores': scores, 'plaintext': plaintext, 'metric': metric}])[0]

    def set_verdict(self, h, verdict=None, notes=None):
        if verdict is not None and verdict not in VERDICTS:
            raise ValueError(f'verdict must be one of {VERDICTS}')
        with _LOCK:
            data = self.load()
            entry = data['entries'].get(h)
            if not entry:
                # allow prefix match if unambiguous
                matches = [k for k in data['entries'] if k.startswith(h)]
                if len(matches) == 1:
                    entry = data['entries'][matches[0]]
                else:
                    raise KeyError(f'recipe hash {h!r} not found in tried log')
            if verdict is not None:
                entry['verdict'] = verdict
                entry['verdict_source'] = 'user'
            if notes is not None:
                entry['notes'] = str(notes)
            self.save()
            return dict(entry)

    def stats(self):
        with _LOCK:
            entries = self.load()['entries'].values()
            counts = {'total': 0, 'lead': 0, 'dead': 0, 'untested': 0, 'near_miss': 0}
            for e in entries:
                counts['total'] += 1
                v = e.get('verdict', 'untested')
                counts[v] = counts.get(v, 0) + 1
                if e.get('near_miss'):
                    counts['near_miss'] += 1
            return counts

    def list_entries(self, *, verdict=None, page=None, q=None, sort='last_tried', desc=True, limit=None,
                     near_miss=None):
        with _LOCK:
            entries = list(self.load()['entries'].values())
        if verdict and verdict != 'all':
            entries = [e for e in entries if e.get('verdict') == verdict]
        if near_miss:
            entries = [e for e in entries if e.get('near_miss')]
        if page is not None and str(page).strip() != '':
            p_int = int(page)
            entries = [e for e in entries if p_int in (e.get('recipe', {}).get('pages') or [])]
        if q:
            ql = q.lower()
            entries = [
                e for e in entries
                if ql in e.get('hash', '').lower()
                or ql in e.get('recipe_cli', '').lower()
                or ql in (e.get('top_plaintext') or '').lower()
                or ql in (e.get('notes') or '').lower()
            ]
        if sort == 'best_score':
            entries.sort(key=lambda e: (e.get('best_score') is None, -(e.get('best_score') or -999) if desc else (e.get('best_score') or 999)))
        elif sort == 'runs':
            entries.sort(key=lambda e: e.get('runs', 0), reverse=desc)
        else:
            entries.sort(key=lambda e: e.get(sort) or '', reverse=desc)
        if limit is not None:
            entries = entries[:int(limit)]
        return entries

    def export_json(self):
        with _LOCK:
            data = self.load()
            return json.dumps(data, indent=2, ensure_ascii=False)

    def export_csv(self):
        entries = self.list_entries(sort='best_score', desc=True)
        buf = io.StringIO()
        cols = ['hash', 'verdict', 'verdict_source', 'best_score', 'metric', 'pages', 'steps', 'runs',
                'first_tried', 'last_tried', 'top_plaintext', 'notes', 'recipe_cli', 'near_miss']
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        for e in entries:
            rec = e.get('recipe') or {}
            step_str = ' -> '.join(
                f"{s['step']}({','.join(f'{k}={v}' for k, v in (s.get('params') or {}).items())})"
                for s in rec.get('steps') or []
            )
            w.writerow({
                'hash': e.get('hash', ''),
                'verdict': e.get('verdict', ''),
                'verdict_source': e.get('verdict_source', ''),
                'best_score': e.get('best_score', ''),
                'metric': e.get('metric', ''),
                'pages': '+'.join(map(str, rec.get('pages') or [])),
                'steps': step_str,
                'runs': e.get('runs', 1),
                'first_tried': e.get('first_tried', ''),
                'last_tried': e.get('last_tried', ''),
                'top_plaintext': e.get('top_plaintext', ''),
                'notes': e.get('notes', ''),
                'recipe_cli': e.get('recipe_cli', ''),
                'near_miss': e.get('near_miss', False),
            })
        return buf.getvalue()
