"""Plugin: music analysis of a note transcription (MIDI numbers), e.g. data/interconnectedness_notes.csv.

Steps (all take a num stream of MIDI notes, normally from notes_csv, and output a JSON or CSV text report):
  pitchset_rank            exhaustive ranking of all k-note pitch-class sets (k=5..8) by coverage; ties, Ian Ring
                           number, binary mask, best root / mode.
  scale_mask               convert between Ian Ring number, 12-bit binary mask and pitch-class list; name presets.
  scale_events             in-scale / out-of-scale notes plus selectable "distinguishing" pitch classes
                           (e.g. F#, which separates 757 from its 6-note subset); signed in/out intervals, context pcs.
  context_intervals        window of +-N intervals around events; mod-12 histograms; tritone share.
  motif_find               repeated pitch-class n-grams (octave independent) with retrograde, inversion and
                           retrograde-inversion; same-pitch returns x-y-x.
  tritone_stats            tritone count / rate over all intervals and at events; neighbour symmetry of events.
  null_control             seeded Monte Carlo controls that keep musical character: interval shuffle, first-order
                           Markov chain over pitch classes, circular shift of event positions, pitch-order shuffle
                           (same pitch multiset = same key). Empirical p-values, Bonferroni and Holm correction.
  transcription_stability  compare 2+ note CSVs (best-fit sets, event sets, distinguishing-note count, agreement,
                           ties); with one CSV, simulate seeded +-1 semitone and octave errors.

Chain syntax as elsewhere: ; separates params, , sweeps values, + lists items inside one value.
Common params: scale= (Ian Ring number | preset | pcs joined with +), root=, base=0 (0-based indices, CSV idx) |
1 (1-based indices), format=json|csv, keep=report|stream, file= (also write the report to this path).
Every report is information for the analyst; chance comparisons are reported, never used to discard anything.
"""
import csv, io, json, math, os, random
from collections import Counter, defaultdict
from itertools import combinations

from lpk.core import step, Stream
from lpk.data import find_file, ROOT as ROOT_DIR

# reuse the scale plugin's helpers (Ian Ring mask conversion, presets, note names)
try:
    from lpk_plugin_scale_degrees import parse_scale, scale_name, note_name, NAMES, PRESETS, load_notes_csv
except ImportError:  # direct import (tests)
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location('lpk_plugin_scale_degrees', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scale_degrees.py'))
    _sd = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_sd)
    parse_scale, scale_name, note_name, NAMES, PRESETS, load_notes_csv = (
        _sd.parse_scale, _sd.scale_name, _sd.note_name, _sd.NAMES, _sd.PRESETS, _sd.load_notes_csv)

EXTRA_DIRS = (os.path.join(ROOT_DIR, '..', 'public_release', 'data'),)


def find_path(path):
    if os.path.isfile(path):
        return path
    return find_file(os.path.basename(path), extra=EXTRA_DIRS)


def load_rows(path):
    p = find_path(path)
    with open(p, newline='') as f:
        return list(csv.DictReader(f)), p


def mask_of(pcs):
    return sum(1 << (p % 12) for p in pcs)


def bin12(n):
    return format(int(n), '012b')


def pcs_names(pcs):
    return ' '.join(NAMES[p % 12] for p in pcs)


def is_prime(n):
    n = int(n)
    if n < 2:
        return False
    if n % 2 == 0:
        return n == 2
    d = 3
    while d * d <= n:
        if n % d == 0:
            return False
        d += 2
    return True


def parse_pcs_list(v):
    """'6' or '1+6' or '' -> sorted list of pitch classes."""
    t = str(v).strip()
    if t == '' or t.lower() == 'none':
        return []
    return sorted({int(x) % 12 for x in t.replace(',', '+').split('+') if x.strip() != ''})


def parse_files(v):
    t = str(v).strip()
    if not t:
        return []
    return [x.strip() for x in t.split('+') if x.strip()]


# ------------------------------------------------------------------ output helpers
def _flatten(prefix, obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            _flatten(f'{prefix}.{k}' if prefix else str(k), v, out)
    elif isinstance(obj, list):
        out[prefix] = ' '.join(json.dumps(x) if isinstance(x, (dict, list)) else str(x) for x in obj)
    else:
        out[prefix] = obj


def to_csv(report):
    """CSV view of a report: the first list-of-dicts found becomes the table; otherwise key,value rows."""
    buf = io.StringIO()
    table = None
    if isinstance(report, dict):
        for k, v in report.items():
            if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
                table = v
                break
    w = csv.writer(buf, lineterminator='\n')
    if table is not None:
        cols = []
        for row in table:
            for k in row:
                if k not in cols:
                    cols.append(k)
        w.writerow(cols)
        for row in table:
            w.writerow([json.dumps(row.get(c)) if isinstance(row.get(c), (dict, list)) else row.get(c, '') for c in cols])
    else:
        flat = {}
        _flatten('', report, flat)
        w.writerow(['key', 'value'])
        for k, v in flat.items():
            w.writerow([k, v])
    return buf.getvalue()


def emit(s, report, fmt, keep, file, tag):
    text = to_csv(report) if str(fmt) == 'csv' else json.dumps(report, indent=1)
    if str(file).strip():
        p = str(file).strip()
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, 'w') as f:
            f.write(text if text.endswith('\n') else text + '\n')
    if str(keep) == 'stream':
        return s
    return Stream('text', text, tag=tag, page=s.page)


# ------------------------------------------------------------------ pitch-set ranking
def pc_weights(notes, weights=None):
    w = [0.0] * 12
    for i, m in enumerate(notes):
        w[m % 12] += 1.0 if weights is None else float(weights[i])
    return w


def rank_sets(notes, k=7, weights=None, top=15):
    """Exhaustive ranking of all C(12,k) pitch-class sets by (weighted) coverage."""
    w = pc_weights(notes, weights)
    res = []
    for s in combinations(range(12), k):
        res.append((sum(w[p] for p in s), s))
    res.sort(key=lambda x: (-x[0], x[1]))
    return res, w


def best_root_mode(pcs, w):
    """Best root = member pitch class with the most (weighted) notes; mode = set rotated to that root."""
    members = sorted(pcs, key=lambda p: (-w[p], p))
    r = members[0]
    return r, sorted((p - r) % 12 for p in pcs)


def set_row(rank, score, pcs, w, n_total, tie_group):
    r, mode = best_root_mode(pcs, w)
    m = mask_of(pcs)
    return {'rank': rank, 'score': round(score, 4) if isinstance(score, float) and not score.is_integer() else int(score),
            'pcs': list(pcs), 'names': pcs_names(pcs), 'ian_ring': m, 'binary_mask': bin12(m),
            'coverage': f'{score:g}/{n_total:g}', 'percent': round(100.0 * score / n_total, 3) if n_total else 0.0,
            'best_root': r, 'best_root_name': NAMES[r], 'mode_pcs_from_best_root': mode,
            'ian_ring_prime': is_prime(m), 'tie_group': tie_group}


def ranked_table(res, w, n_total, top):
    rows, ties = [], []
    prev, rank = None, 0
    groups = defaultdict(list)
    for i, (sc, s) in enumerate(res):
        if prev is None or sc != prev:
            rank = i + 1
        prev = sc
        groups[sc].append(s)
        if i < top:
            rows.append(set_row(rank, sc, s, w, n_total, sc))
    for sc, ss in groups.items():
        if len(ss) > 1:
            ties.append({'score': sc, 'sets': [{'pcs': list(s), 'ian_ring': mask_of(s)} for s in ss]})
    for row in rows:
        row['tie_group'] = len(groups[row['tie_group']])
    best = res[0][0]
    n_best = len(groups[best])
    return rows, ties, n_best


def duration_weights(path, column, n):
    rows, p = load_rows(path)
    if len(rows) != n:
        raise ValueError(f'{p}: {len(rows)} rows but stream has {n} notes')
    cols = rows[0].keys() if rows else []
    if column in cols:
        return [float(r[column]) for r in rows], column
    for c in ('dur_s', 'duration', 'dur'):
        if c in cols:
            return [float(r[c]) for r in rows], c
    if 'end_s' in cols and 'time_s' in cols:
        return [float(r['end_s']) - float(r['time_s']) for r in rows], 'end_s-time_s'
    if 'end_time_s' in cols and 'start_time_s' in cols:
        return [float(r['end_time_s']) - float(r['start_time_s']) for r in rows], 'end_time_s-start_time_s'
    return None, None


@step('pitchset_rank', 'representation', accepts=('num',), params={
        'k': (7, 'notes per set, 1..11 (sweepable, e.g. k=5..8)'),
        'top': (15, 'rows to report'),
        'weight': ('count', 'count = one per note | duration = weight by note duration (needs file with end_s/dur_s) | amp'),
        'file': ('interconnectedness_notes.csv', 'notes CSV used to read durations / amplitudes when weight != count'),
        'durcol': ('', 'duration column name (blank = auto)'),
        'format': ('json', 'json | csv'), 'keep': ('report', 'report | stream'),
        'write': ('', 'optional path to also write the report')})
def pitchset_rank(s, k, top, weight, file, durcol, format, keep, write):
    """Rank every k-note pitch-class set by how many notes of the stream it contains (exhaustive, C(12,k) sets)."""
    notes = [int(v) for v in s.data]
    k = int(k)
    weights, wname = None, 'count'
    if str(weight) == 'duration':
        weights, wname = duration_weights(str(file), str(durcol), len(notes))
        if weights is None:
            raise ValueError(f'no duration column found in {file}')
    elif str(weight) == 'amp':
        rows, p = load_rows(str(file))
        col = 'amp' if 'amp' in rows[0] else ('amplitude' if 'amplitude' in rows[0] else None)
        if col is None or len(rows) != len(notes):
            raise ValueError(f'no amplitude column matching the stream in {file}')
        weights, wname = [float(r[col]) for r in rows], col
    res, w = rank_sets(notes, k, weights)
    total = float(len(notes)) if weights is None else float(sum(weights))
    rows, ties, n_best = ranked_table(res, w, total, int(top))
    rep = {'step': 'pitchset_rank', 'k': k, 'sets_tested': len(res), 'notes': len(notes), 'weight': wname,
           'total_weight': round(total, 4), 'pc_weights': {NAMES[p]: round(w[p], 4) for p in range(12)},
           'best_is_unique': n_best == 1, 'sets_tied_for_best': n_best,
           'ranking': rows, 'ties_anywhere_in_ranking': ties}
    return emit(s, rep, format, keep, write, 'pitchset_rank')


# ------------------------------------------------------------------ scale mask
@step('scale_mask', 'representation', accepts=('num', 'bytes', 'bits', 'text'), params={
        'scale': ('757', 'Ian Ring number | preset | pcs joined with + (e.g. 0+2+4+5+6+7+9)'),
        'binary': ('', 'optional 12-bit binary mask (bit k = pitch class k, written bit 11 .. bit 0); overrides scale'),
        'root': (0, 'root 0..11 used to show the transposed scale'),
        'format': ('json', 'json | csv'), 'keep': ('report', 'report | stream'),
        'write': ('', 'optional path to also write the report')})
def scale_mask(s, scale, binary, root, format, keep, write):
    """Convert between Ian Ring scale number, 12-bit binary mask and pitch-class list; name matching presets."""
    if str(binary).strip():
        b = str(binary).strip().replace(' ', '')
        if any(c not in '01' for c in b):
            raise ValueError('binary must contain only 0 and 1')
        pcs = [k for k in range(12) if (int(b, 2) >> k) & 1]
    else:
        pcs = parse_scale(scale)
    m = mask_of(pcs)
    root = int(root) % 12
    rep = {'step': 'scale_mask', 'ian_ring': m, 'binary_mask': bin12(m), 'pcs': pcs, 'names': pcs_names(pcs),
           'size': len(pcs), 'ian_ring_prime': is_prime(m), 'palindrome_decimal': str(m) == str(m)[::-1],
           'presets': sorted(n for n, v in PRESETS.items() if v == m),
           'root': root, 'transposed_pcs': sorted((p + root) % 12 for p in pcs),
           'transposed_ian_ring': mask_of((p + root) % 12 for p in pcs),
           'complement_pcs': [p for p in range(12) if p not in pcs],
           'modes': [{'root': r, 'root_name': NAMES[r], 'mode_pcs': sorted((p - r) % 12 for p in pcs),
                      'mode_ian_ring': mask_of((p - r) % 12 for p in pcs)} for r in pcs]}
    return emit(s, rep, format, keep, write, 'scale_mask')


# ------------------------------------------------------------------ events
def event_list(notes, scale_pcs, root, distinguish, base=0):
    inset = {(p + root) % 12 for p in scale_pcs}
    dist = {(p + root) % 12 for p in distinguish}
    n = len(notes)
    ev = []
    for i, m in enumerate(notes):
        pc = m % 12
        if pc in inset and pc not in dist:
            continue
        kind = 'distinguishing' if pc in inset else 'out_of_scale'
        inc = notes[i] - notes[i - 1] if i > 0 else None
        out = notes[i + 1] - notes[i] if i < n - 1 else None
        ev.append({'index': i + base, 'index0': i, 'midi': m, 'note': note_name(m), 'pc': pc, 'kind': kind,
                   'incoming': inc, 'outgoing': out,
                   'in_pc': notes[i - 1] % 12 if i > 0 else None,
                   'out_pc': notes[i + 1] % 12 if i < n - 1 else None,
                   'prev_note': note_name(notes[i - 1]) if i > 0 else None,
                   'next_note': note_name(notes[i + 1]) if i < n - 1 else None,
                   'in_tritone': inc is not None and abs(inc) % 12 == 6,
                   'out_tritone': out is not None and abs(out) % 12 == 6,
                   'returns_same_midi': inc is not None and out is not None and notes[i - 1] == notes[i + 1],
                   'returns_same_pc': inc is not None and out is not None and notes[i - 1] % 12 == notes[i + 1] % 12,
                   'symmetric_semitones': inc is not None and out is not None and inc == -out,
                   'symmetric_mod12': inc is not None and out is not None and (inc + out) % 12 == 0})
    return ev


def event_indices0(notes, scale_pcs, root, distinguish):
    inset = {(p + root) % 12 for p in scale_pcs}
    dist = {(p + root) % 12 for p in distinguish}
    return [i for i, m in enumerate(notes) if m % 12 not in inset or m % 12 in dist]


SCALE_P = ('scale', (757, 'Ian Ring number | preset | pcs joined with +'))
ROOT_P = ('root', (0, 'root pitch class 0..11 (0 = C)'))
DIST_P = ('distinguish', ('6', 'pitch classes (relative to root) counted as events although in the scale, e.g. 6 = F#; blank = none'))
BASE_P = ('base', (0, '0 = 0-based indices (CSV idx column) | 1 = 1-based indices'))
FMT_P = ('format', ('json', 'json | csv'))
KEEP_P = ('keep', ('report', 'report | stream'))
WRITE_P = ('write', ('', 'optional path to also write the report'))


@step('scale_events', 'representation', accepts=('num',), params=dict([
        SCALE_P, ROOT_P, DIST_P, BASE_P,
        ('show', ('events', 'events = out-of-scale + distinguishing | out = out-of-scale only | all = every note')),
        ('out', ('report', 'report | indices (num stream of event indices, 0-based) | flags (1 at events, 0 elsewhere)')),
        FMT_P, KEEP_P, WRITE_P]))
def scale_events(s, scale, root, distinguish, base, show, out, format, keep, write):
    """List notes outside the scale and notes on distinguishing pitch classes, with signed incoming/outgoing intervals."""
    notes = [int(v) for v in s.data]
    pcs = parse_scale(scale)
    root = int(root) % 12
    dist = parse_pcs_list(distinguish)
    base = int(base)
    if str(out) == 'indices':
        return s.but(data=[i for i in event_indices0(notes, pcs, root, dist)], mod=None, tag='event_indices', seps=None)
    if str(out) == 'flags':
        ev = set(event_indices0(notes, pcs, root, dist))
        return s.but(data=[1 if i in ev else 0 for i in range(len(notes))], mod=2, tag='event_flags', seps=None)
    inset = {(p + root) % 12 for p in pcs}
    ev = event_list(notes, pcs, root, dist, base)
    if str(show) == 'out':
        ev = [e for e in ev if e['kind'] == 'out_of_scale']
    elif str(show) == 'all':
        allev = {e['index0']: e for e in event_list(notes, [], root, [], base)}
        allev.update({e['index0']: e for e in ev})
        ev = []
        for i in sorted(allev):
            e = dict(allev[i])
            if notes[i] % 12 in inset and e['kind'] != 'distinguishing':
                e['kind'] = 'in_scale'
            ev.append(e)
    oos = [e for e in ev if e['kind'] == 'out_of_scale']
    dis = [e for e in ev if e['kind'] == 'distinguishing']
    rep = {'step': 'scale_events', 'scale': str(scale), 'pcs': pcs, 'names': pcs_names((p + root) % 12 for p in pcs),
           'root': root, 'distinguish_pcs': dist, 'distinguish_names': [NAMES[(p + root) % 12] for p in dist],
           'index_base': base, 'notes': len(notes),
           'in_scale': sum(1 for m in notes if m % 12 in inset),
           'out_of_scale': sum(1 for m in notes if m % 12 not in inset),
           'distinguishing': sum(1 for m in notes if m % 12 in dist and m % 12 in inset),
           'events': len(oos) + len(dis),
           'pc_counts': {NAMES[p]: c for p, c in sorted(Counter(m % 12 for m in notes).items())},
           'sign_convention': 'incoming = midi[i] - midi[i-1]; outgoing = midi[i+1] - midi[i]',
           'event_rows': ev,
           'compact_rows': [f"{e['index']},{e['midi']},{'' if e['incoming'] is None else e['incoming']},{'' if e['outgoing'] is None else e['outgoing']}" for e in ev]}
    return emit(s, rep, format, keep, write, 'scale_events')


# ------------------------------------------------------------------ context intervals
def context_for(notes, idxs, window):
    """Intervals around each event: offsets -(window-1)..-1 are before the incoming interval, 0 = incoming? see doc."""
    n = len(notes)
    iv = [notes[j + 1] - notes[j] for j in range(n - 1)]   # iv[j] goes from note j to note j+1
    rows = []
    for i in idxs:
        ctx = []
        for off in range(-window, window + 1):
            if off == 0:
                continue
            j = i + off if off < 0 else i + off - 1   # off=-1 -> interval i-1 (incoming); off=+1 -> interval i (outgoing)
            ctx.append({'offset': off, 'interval': iv[j] if 0 <= j < len(iv) else None})
        rows.append({'index0': i, 'context': ctx})
    return rows


@step('context_intervals', 'representation', accepts=('num',), params=dict([
        SCALE_P, ROOT_P, DIST_P, BASE_P,
        ('window', (1, 'number of intervals on each side of an event (1 = incoming + outgoing)')),
        ('positions', ('events', 'events | out | distinguishing | all (every note as a centre)')),
        FMT_P, KEEP_P, WRITE_P]))
def context_intervals(s, scale, root, distinguish, base, window, positions, format, keep, write):
    """Intervals in a window of +-N around each event; mod-12 histograms and the tritone share."""
    notes = [int(v) for v in s.data]
    pcs = parse_scale(scale)
    root = int(root) % 12
    dist = parse_pcs_list(distinguish)
    base = int(base)
    window = int(window)
    ev = event_list(notes, pcs, root, dist, 0)
    if str(positions) == 'out':
        idxs = [e['index0'] for e in ev if e['kind'] == 'out_of_scale']
    elif str(positions) == 'distinguishing':
        idxs = [e['index0'] for e in ev if e['kind'] == 'distinguishing']
    elif str(positions) == 'all':
        idxs = list(range(len(notes)))
    else:
        idxs = [e['index0'] for e in ev]
    rows = context_for(notes, idxs, window)
    hist_signed, hist_m12, hist_abs = Counter(), Counter(), Counter()
    total = trit = 0
    out_rows = []
    for r in rows:
        vals = [c['interval'] for c in r['context']]
        for v in vals:
            if v is None:
                continue
            total += 1
            hist_signed[v] += 1
            hist_m12[v % 12] += 1
            hist_abs[abs(v)] += 1
            trit += abs(v) % 12 == 6
        out_rows.append({'index': r['index0'] + base, 'midi': notes[r['index0']], 'note': note_name(notes[r['index0']]),
                         'context_offsets': [c['offset'] for c in r['context']],
                         'context_intervals': vals,
                         'context_mod12': [None if v is None else v % 12 for v in vals]})
    all_iv = [notes[j + 1] - notes[j] for j in range(len(notes) - 1)]
    all_tr = sum(1 for v in all_iv if abs(v) % 12 == 6)
    rep = {'step': 'context_intervals', 'window': window, 'positions': str(positions), 'index_base': base,
           'offset_meaning': 'offset -1 = incoming interval (note before -> event), +1 = outgoing (event -> note after)',
           'centres': len(idxs), 'intervals_counted': total, 'tritones': trit,
           'tritone_share': round(trit / total, 4) if total else None,
           'whole_piece_intervals': len(all_iv), 'whole_piece_tritones': all_tr,
           'whole_piece_tritone_share': round(all_tr / len(all_iv), 4) if all_iv else None,
           'hist_mod12': {str(k): hist_m12.get(k, 0) for k in range(12)},
           'hist_signed': {str(k): v for k, v in sorted(hist_signed.items())},
           'hist_abs': {str(k): v for k, v in sorted(hist_abs.items())},
           'whole_piece_hist_mod12': {str(k): c for k, c in sorted(Counter(v % 12 for v in all_iv).items())},
           'rows': out_rows}
    return emit(s, rep, format, keep, write, 'context_intervals')


# ------------------------------------------------------------------ motifs
def invert_seq(t, axis=0):
    return tuple((axis - x) % 12 for x in t)


def canon_forms(t):
    r = tuple(reversed(t))
    return {'P': tuple(t), 'R': r, 'I': invert_seq(t), 'RI': tuple(reversed(invert_seq(t)))}


@step('motif_find', 'representation', accepts=('num',), params=dict([
        SCALE_P, ROOT_P, DIST_P, BASE_P,
        ('n', (3, 'n-gram length in notes')),
        ('motifs', ('', 'pitch-class motifs to look up, notes joined with - and motifs with +, e.g. 0-6-2+2-6-0+7-1-2; blank = all repeated n-grams')),
        ('min_count', (2, 'for blank motifs: report n-grams occurring at least this often')),
        ('centre', ('events', 'which positions count as motif centres for centre_counts: events | any')),
        FMT_P, KEEP_P, WRITE_P]))
def motif_find(s, scale, root, distinguish, base, n, motifs, min_count, centre, format, keep, write):
    """Repeated pitch-class n-grams (octave independent), their retrogrades, inversions and retrograde-inversions; x-y-x returns."""
    notes = [int(v) for v in s.data]
    pcs = [m % 12 for m in notes]
    pcs_s = parse_scale(scale)
    root = int(root) % 12
    dist = parse_pcs_list(distinguish)
    base = int(base)
    n = int(n)
    L = len(pcs)
    grams = defaultdict(list)
    for i in range(L - n + 1):
        grams[tuple(pcs[i:i + n])].append(i)
    ev = event_list(notes, pcs_s, root, dist, 0)
    evset = {e['index0'] for e in ev}
    mid = n // 2

    def describe(t):
        forms = canon_forms(t)
        d = {'motif_pcs': list(t), 'motif_names': '-'.join(NAMES[x] for x in t)}
        for k, f in forms.items():
            pos = grams.get(tuple(f), [])
            d[k] = {'form': '-'.join(NAMES[x] for x in f), 'count': len(pos),
                    'starts': [p + base for p in pos],
                    'centred_on_event': sum(1 for p in pos if (p + mid) in evset) if n % 2 == 1 else None}
        d['forms_equal'] = sorted(k for k, f in forms.items() if tuple(f) == tuple(t))
        return d

    if str(motifs).strip():
        todo = [tuple(int(x) % 12 for x in m.split('-')) for m in str(motifs).split('+') if m.strip()]
    else:
        todo = sorted([g for g, p in grams.items() if len(p) >= int(min_count)], key=lambda g: (-len(grams[g]), g))
    rows = [describe(t) for t in todo]
    # same-pitch returns x-y-x
    ret_midi = [i for i in range(1, L - 1) if notes[i - 1] == notes[i + 1]]
    ret_pc = [i for i in range(1, L - 1) if pcs[i - 1] == pcs[i + 1]]
    rep = {'step': 'motif_find', 'n': n, 'index_base': base, 'notes': L,
           'distinct_ngrams': len(grams),
           'motifs': rows,
           'returns_same_midi_centres': [i + base for i in ret_midi],
           'returns_same_midi_count': len(ret_midi),
           'returns_same_pc_count': len(ret_pc),
           'event_centres_returning_same_midi': [i + base for i in ret_midi if i in evset],
           'event_centres_returning_same_pc': [i + base for i in ret_pc if i in evset],
           'events': [i + base for i in sorted(evset)]}
    return emit(s, rep, format, keep, write, 'motif_find')


# ------------------------------------------------------------------ tritone stats
def tritone_summary(notes, ev):
    iv = [notes[j + 1] - notes[j] for j in range(len(notes) - 1)]
    touch = [e for e in ev if e['in_tritone'] or e['out_tritone']]
    surr = [e['incoming'] for e in ev if e['incoming'] is not None] + [e['outgoing'] for e in ev if e['outgoing'] is not None]
    st = sum(1 for v in surr if abs(v) % 12 == 6)
    both = [e for e in ev if e['in_tritone'] and e['out_tritone']]
    return {'intervals': len(iv), 'tritones': sum(1 for v in iv if abs(v) % 12 == 6),
            'tritone_rate': round(sum(1 for v in iv if abs(v) % 12 == 6) / len(iv), 4) if iv else None,
            'events': len(ev), 'events_touching_tritone': len(touch), 'events_both_sides_tritone': len(both),
            'surrounding_intervals': len(surr), 'surrounding_tritones': st,
            'surrounding_tritone_share': round(st / len(surr), 4) if surr else None,
            'events_symmetric_semitones': sum(1 for e in ev if e['symmetric_semitones']),
            'events_symmetric_mod12': sum(1 for e in ev if e['symmetric_mod12']),
            'events_return_same_midi': sum(1 for e in ev if e['returns_same_midi']),
            'events_return_same_pc': sum(1 for e in ev if e['returns_same_pc']),
            'tritone_is_self_inverse_mod12': (-6) % 12 == 6}


@step('tritone_stats', 'representation', accepts=('num',), params=dict([
        SCALE_P, ROOT_P, DIST_P, BASE_P, FMT_P, KEEP_P, WRITE_P]))
def tritone_stats(s, scale, root, distinguish, base, format, keep, write):
    """Tritone count and rate over all intervals and around events; symmetry of each event's neighbours."""
    notes = [int(v) for v in s.data]
    pcs = parse_scale(scale)
    root = int(root) % 12
    dist = parse_pcs_list(distinguish)
    ev = event_list(notes, pcs, root, dist, int(base))
    summ = tritone_summary(notes, ev)
    rows = [{'index': e['index'], 'note': e['note'], 'kind': e['kind'], 'prev': e['prev_note'], 'next': e['next_note'],
             'incoming': e['incoming'], 'outgoing': e['outgoing'],
             'in_mod12': None if e['incoming'] is None else e['incoming'] % 12,
             'out_mod12': None if e['outgoing'] is None else e['outgoing'] % 12,
             'in_tritone': e['in_tritone'], 'out_tritone': e['out_tritone'],
             'touches_tritone': e['in_tritone'] or e['out_tritone'],
             'symmetric_semitones': e['symmetric_semitones'], 'symmetric_mod12': e['symmetric_mod12'],
             'returns_same_midi': e['returns_same_midi']} for e in ev]
    iv = [notes[j + 1] - notes[j] for j in range(len(notes) - 1)]
    rep = {'step': 'tritone_stats', 'index_base': int(base), **summ,
           'hist_mod12_all_intervals': {str(k): c for k, c in sorted(Counter(v % 12 for v in iv).items())},
           'hist_abs_all_intervals': {str(k): c for k, c in sorted(Counter(abs(v) for v in iv).items())},
           'rows': rows}
    return emit(s, rep, format, keep, write, 'tritone_stats')


# ------------------------------------------------------------------ null controls
def stats_bundle(notes, scale_pcs, root, dist, fixed_idx=None, motifs=((0, 6, 2), (2, 6, 0), (7, 1, 2))):
    """Statistics used by the controls. fixed_idx: event positions supplied externally (circular-shift model)."""
    pcs = [m % 12 for m in notes]
    L = len(notes)
    if fixed_idx is None:
        ev = event_list(notes, scale_pcs, root, dist, 0)
    else:
        ev = []
        for i in fixed_idx:
            inc = notes[i] - notes[i - 1] if i > 0 else None
            out = notes[i + 1] - notes[i] if i < L - 1 else None
            ev.append({'index0': i, 'incoming': inc, 'outgoing': out,
                       'in_tritone': inc is not None and abs(inc) % 12 == 6,
                       'out_tritone': out is not None and abs(out) % 12 == 6,
                       'returns_same_midi': inc is not None and out is not None and notes[i - 1] == notes[i + 1],
                       'returns_same_pc': inc is not None and out is not None and pcs[i - 1] == pcs[i + 1],
                       'symmetric_semitones': inc is not None and out is not None and inc == -out,
                       'symmetric_mod12': inc is not None and out is not None and (inc + out) % 12 == 0})
    t = tritone_summary(notes, ev)
    st = {'events_touching_tritone': t['events_touching_tritone'],
          'surrounding_tritones': t['surrounding_tritones'],
          'events_return_same_midi': t['events_return_same_midi'],
          'events_symmetric_mod12': t['events_symmetric_mod12'],
          'event_count': len(ev)}
    tri = Counter(tuple(pcs[i:i + 3]) for i in range(L - 2))
    for m in motifs:
        st['motif_' + '-'.join(NAMES[x] for x in m)] = tri.get(tuple(m), 0)
    evset = {e['index0'] for e in ev}
    for m in motifs:
        st['motif_centred_on_event_' + '-'.join(NAMES[x] for x in m)] = sum(
            1 for i in range(1, L - 1) if tuple(pcs[i - 1:i + 2]) == tuple(m) and i in evset)
    inset = {(p + root) % 12 for p in scale_pcs}
    st['scale_coverage'] = sum(1 for p in pcs if p in inset)
    st['distinguishing_count'] = sum(1 for p in pcs if p in {(d + root) % 12 for d in dist})
    st['out_of_scale_count'] = sum(1 for p in pcs if p not in inset)
    return st


def null_interval_shuffle(notes, rng):
    iv = [notes[j + 1] - notes[j] for j in range(len(notes) - 1)]
    rng.shuffle(iv)
    out = [notes[0]]
    for v in iv:
        out.append(out[-1] + v)
    return out


def null_interval_shuffle_mod12(notes, rng):
    """Shuffle the mod-12 intervals; keep the original octave displacements in order.
    Keeps the mod-12 interval multiset (and the whole-piece tritone count) and roughly the register."""
    iv12 = [(notes[j + 1] - notes[j]) % 12 for j in range(len(notes) - 1)]
    octstep = [(notes[j + 1] - notes[j]) - iv12[j] for j in range(len(notes) - 1)]
    rng.shuffle(iv12)
    out = [notes[0]]
    for a, b in zip(iv12, octstep):
        out.append(out[-1] + a + b)
    return out


def null_pitch_shuffle(notes, rng):
    out = list(notes)
    rng.shuffle(out)
    return out


def markov_model(notes):
    pcs = [m % 12 for m in notes]
    start = Counter(pcs)
    trans = defaultdict(Counter)
    octs = defaultdict(list)
    for m in notes:
        octs[m % 12].append(m)
    for a, b in zip(pcs, pcs[1:]):
        trans[a][b] += 1
    return start, trans, octs


def _draw(counter, rng):
    tot = sum(counter.values())
    x = rng.randrange(tot)
    for k, v in sorted(counter.items()):
        if x < v:
            return k
        x -= v
    return k


def null_markov(notes, rng, model=None):
    start, trans, octs = model or markov_model(notes)
    pc = _draw(start, rng)
    out = [rng.choice(octs[pc])]
    for _ in range(len(notes) - 1):
        pc = _draw(trans[pc], rng) if trans[pc] else _draw(start, rng)
        out.append(rng.choice(octs[pc]))
    return out


def holm(pvals):
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    run = 0.0
    for r, i in enumerate(order):
        run = max(run, (m - r) * pvals[i])
        adj[i] = min(1.0, run)
    return adj


def parse_motifs(v):
    t = str(v).strip()
    if not t:
        return []
    return [tuple(int(x) % 12 for x in m.split('-')) for m in t.split('+') if m.strip()]


@step('null_control', 'representation', accepts=('num',), params=dict([
        SCALE_P, ROOT_P, DIST_P,
        ('models', ('interval_shuffle+interval_shuffle_mod12+markov_pc+circular_shift+pitch_shuffle', 'null models joined with +')),
        ('n', (2000, 'Monte Carlo samples per model')),
        ('seed', (3301, 'random seed')),
        ('motifs', ('0-6-2+2-6-0+7-1-2', 'pitch-class trigrams to count, notes joined with -, motifs joined with +')),
        FMT_P, KEEP_P, WRITE_P]))
def null_control(s, scale, root, distinguish, models, n, seed, motifs, format, keep, write):
    """Seeded Monte Carlo controls; empirical one-sided p-values (>= observed), Bonferroni and Holm adjusted."""
    notes = [int(v) for v in s.data]
    pcs_s = parse_scale(scale)
    root = int(root) % 12
    dist = parse_pcs_list(distinguish)
    n = int(n)
    mots = parse_motifs(motifs)
    obs = stats_bundle(notes, pcs_s, root, dist, None, mots)
    ev0 = event_indices0(notes, pcs_s, root, dist)
    model_list = [m.strip() for m in str(models).split('+') if m.strip()]
    results = []
    tests = []
    L = len(notes)
    for mi, model in enumerate(model_list):
        rng = random.Random(int(seed) * 1000 + mi)
        samples = defaultdict(list)
        mm = markov_model(notes) if model == 'markov_pc' else None
        for _ in range(n):
            if model == 'interval_shuffle':
                sim = null_interval_shuffle(notes, rng); st = stats_bundle(sim, pcs_s, root, dist, None, mots)
            elif model == 'interval_shuffle_mod12':
                sim = null_interval_shuffle_mod12(notes, rng); st = stats_bundle(sim, pcs_s, root, dist, None, mots)
            elif model == 'pitch_shuffle':
                sim = null_pitch_shuffle(notes, rng); st = stats_bundle(sim, pcs_s, root, dist, None, mots)
            elif model == 'markov_pc':
                sim = null_markov(notes, rng, mm); st = stats_bundle(sim, pcs_s, root, dist, None, mots)
            elif model == 'circular_shift':
                k = rng.randrange(1, L)
                shifted = sorted((i + k) % L for i in ev0)
                st = stats_bundle(notes, pcs_s, root, dist, shifted, mots)
            else:
                raise ValueError(f'unknown null model {model!r}')
            for k2, v in st.items():
                samples[k2].append(v)
        rows = []
        for k2, ov in obs.items():
            if model == 'circular_shift' and k2 in ('event_count', 'scale_coverage', 'distinguishing_count', 'out_of_scale_count'):
                continue
            if model == 'pitch_shuffle' and k2 in ('event_count', 'scale_coverage', 'distinguishing_count', 'out_of_scale_count'):
                continue   # invariant under pitch-order shuffle
            vals = samples[k2]
            ge = sum(1 for v in vals if v >= ov)
            le = sum(1 for v in vals if v <= ov)
            mean = sum(vals) / len(vals)
            sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals))
            row = {'model': model, 'statistic': k2, 'observed': ov, 'null_mean': round(mean, 4), 'null_sd': round(sd, 4),
                   'null_min': min(vals), 'null_max': max(vals),
                   'p_ge': round((1 + ge) / (1 + len(vals)), 5), 'p_le': round((1 + le) / (1 + len(vals)), 5)}
            rows.append(row)
            tests.append(row)
        results.append({'model': model, 'samples': n, 'rows': rows})
    m = len(tests)
    ps = [r['p_ge'] for r in tests]
    hp = holm(ps)
    for r, h in zip(tests, hp):
        r['p_ge_bonferroni'] = round(min(1.0, r['p_ge'] * m), 5)
        r['p_ge_holm'] = round(h, 5)
    rep = {'step': 'null_control', 'seed': int(seed), 'samples_per_model': n, 'models': model_list,
           'tests_run': m, 'correction': 'Bonferroni and Holm over all (model, statistic) p_ge tests in this run',
           'p_definition': 'p_ge = (1 + #null >= observed) / (1 + samples); p_le likewise for <=; Monte Carlo, one-sided',
           'observed': obs, 'events_index0': ev0,
           'notes_on_models': {
               'interval_shuffle': 'signed intervals shuffled, rebuilt from the first note: keeps the interval multiset and contour sizes',
               'interval_shuffle_mod12': 'mod-12 intervals shuffled, original octave displacements kept in order: keeps the mod-12 interval multiset (and so the whole-piece tritone count) and roughly the register',
               'markov_pc': 'first-order pitch-class Markov chain fitted to the piece; octave drawn from the observed octaves of that pitch class',
               'circular_shift': 'melody fixed; the observed event positions rotated by a random offset (keeps event spacing)',
               'pitch_shuffle': 'note order shuffled: same pitch multiset, same key/transposition; destroys melodic order'},
           'results': results, 'tests': tests}
    return emit(s, rep, format, keep, write, 'null_control')


# ------------------------------------------------------------------ transcription stability
def best_sets(notes, k=7):
    res, w = rank_sets(notes, k)
    best = res[0][0]
    return [s for sc, s in res if sc == best], best, res, w


def perturb(notes, rng, p_semi, p_oct):
    out = []
    changed = 0
    for m in notes:
        x = m
        if rng.random() < p_semi:
            x += rng.choice((-1, 1))
        if rng.random() < p_oct:
            x += rng.choice((-12, 12))
        changed += x != m
        out.append(x)
    return out, changed


@step('transcription_stability', 'representation', accepts=('num',), params=dict([
        ('files', ('', 'note CSVs to compare, joined with + (column midi, or pitch_midi); blank = use the input stream only')),
        ('column', ('midi', 'MIDI column name (pitch_midi is also tried)')),
        SCALE_P, ROOT_P, DIST_P,
        ('k', (7, 'pitch-set size for the best-fit search')),
        ('simulate', ('auto', 'auto = simulate only when fewer than 2 files | yes | no')),
        ('rates', ('0.01+0.02+0.03', 'per-note +-1 semitone error rates joined with +')),
        ('octave_rate', (0.01, 'per-note octave (+-12) error rate used in the simulation')),
        ('n', (500, 'simulations per rate')),
        ('seed', (3301, 'random seed')),
        FMT_P, KEEP_P, WRITE_P]))
def transcription_stability(s, files, column, scale, root, distinguish, k, simulate, rates, octave_rate, n, seed, format, keep, write):
    """Compare best-fit sets, event sets and distinguishing-note counts across transcriptions; or simulate transcription errors."""
    pcs_s = parse_scale(scale)
    root = int(root) % 12
    dist = parse_pcs_list(distinguish)
    k = int(k)
    target = tuple(sorted((p + root) % 12 for p in pcs_s))
    fl = parse_files(files)
    variants = []
    for f in fl:
        rows, p = load_rows(f)
        col = str(column) if rows and str(column) in rows[0] else ('pitch_midi' if rows and 'pitch_midi' in rows[0] else 'midi')
        variants.append((os.path.basename(p), [int(float(r[col])) for r in rows]))
    if not fl:
        variants.append(('input_stream', [int(v) for v in s.data]))
    per = []
    for name, notes in variants:
        bs, best, res, w = best_sets(notes, k)
        rows_, ties, n_best = ranked_table(res, w, len(notes), 5)
        inset = set(target)
        dset = {(d + root) % 12 for d in dist}
        ev = event_list(notes, pcs_s, root, dist, 0)
        per.append({'file': name, 'notes': len(notes),
                    'pc_counts': {NAMES[p]: c for p, c in sorted(Counter(m % 12 for m in notes).items())},
                    'best_score': best, 'best_sets': [{'pcs': list(b), 'ian_ring': mask_of(b)} for b in bs],
                    'best_is_unique': len(bs) == 1, 'target_in_best': target in bs,
                    'target_score': sum(1 for m in notes if m % 12 in inset),
                    'target_coverage_percent': round(100.0 * sum(1 for m in notes if m % 12 in inset) / len(notes), 3) if notes else None,
                    'top5': rows_,
                    'target_out_of_scale_index0': [e['index0'] for e in ev if e['kind'] == 'out_of_scale'],
                    'target_distinguishing_index0': [e['index0'] for e in ev if e['kind'] == 'distinguishing'],
                    'distinguishing_count': sum(1 for m in notes if m % 12 in dset)})
    pairs = []
    for a in range(len(variants)):
        for b in range(a + 1, len(variants)):
            na, nb = variants[a][1], variants[b][1]
            # time-free alignment: longest common subsequence on MIDI values
            pairs.append({'a': variants[a][0], 'b': variants[b][0], 'lcs_midi': lcs_len(na, nb),
                          'len_a': len(na), 'len_b': len(nb),
                          'pc_multiset_overlap': sum((Counter(x % 12 for x in na) & Counter(x % 12 for x in nb)).values())})
    sim = None
    do_sim = str(simulate) == 'yes' or (str(simulate) == 'auto' and len(variants) < 2)
    if do_sim:
        base_notes = variants[0][1]
        sim = []
        for ri, r in enumerate([float(x) for x in str(rates).split('+') if x.strip()]):
            rng = random.Random(int(seed) * 100 + ri)
            uniq = inbest = changed_tot = 0
            winners = Counter()
            fsharp = []
            ev_same = 0
            base_ev = set(event_indices0(base_notes, pcs_s, root, dist))
            for _ in range(int(n)):
                pn, ch = perturb(base_notes, rng, r, float(octave_rate))
                changed_tot += ch
                bs, best, _, _ = best_sets(pn, k)
                if len(bs) == 1 and bs[0] == target:
                    uniq += 1
                if target in bs:
                    inbest += 1
                for b in bs:
                    winners[mask_of(b)] += 1
                fsharp.append(sum(1 for m in pn if m % 12 in {(d + root) % 12 for d in dist}))
                ev_same += set(event_indices0(pn, pcs_s, root, dist)) == base_ev
            N = int(n)
            sim.append({'semitone_error_rate': r, 'octave_error_rate': float(octave_rate), 'simulations': N,
                        'mean_changed_notes': round(changed_tot / N, 3),
                        'target_unique_best': uniq, 'target_unique_best_fraction': round(uniq / N, 4),
                        'target_among_best': inbest, 'target_among_best_fraction': round(inbest / N, 4),
                        'winning_ian_ring_counts': {str(kk): v for kk, v in winners.most_common()},
                        'distinguishing_count_mean': round(sum(fsharp) / N, 3),
                        'distinguishing_count_min': min(fsharp), 'distinguishing_count_max': max(fsharp),
                        'event_index_set_identical': ev_same})
    rep = {'step': 'transcription_stability', 'k': k, 'target_pcs': list(target), 'target_ian_ring': mask_of(target),
           'variants': per, 'pairwise_agreement': pairs, 'simulation_seed': int(seed), 'simulation': sim}
    return emit(s, rep, format, keep, write, 'transcription_stability')


def lcs_len(a, b):
    if len(a) < len(b):
        a, b = b, a
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            cur[j] = prev[j - 1] + 1 if x == y else max(prev[j], cur[j - 1])
        prev = cur
    return prev[-1]
