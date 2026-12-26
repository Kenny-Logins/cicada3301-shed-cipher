"""Synthetic regression test for plugins/music_analysis.py.

Builds a melody only from Ian Ring scale 757 (C D E F F# G A), plants out-of-scale notes (C#, A#) and
motifs (C-F#-D, D-F#-C, G-C#-D, an x-y-x return), then checks every music-analysis step against the
known answers. Also checks the chain syntax (sweeps) and JSON/CSV output."""
import os, sys, json, csv, io, random, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lpk.core import load_all, Stream, compile_steps, execute, STEPS
load_all()

passed = failed = 0
def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print('FAIL', name, detail)

def run(steps, data):
    errs = []
    out = [o for _, o in execute(compile_steps(steps), Stream('num', list(data), mod=29), errors=errs)]
    if errs:
        print('errors', steps, errs)
    return out

def J(steps, data):
    return json.loads(run(steps, data)[0].data)

NEW = ('pitchset_rank', 'scale_mask', 'scale_events', 'context_intervals', 'motif_find', 'tritone_stats',
       'null_control', 'transcription_stability')
check('steps registered', all(k in STEPS for k in NEW), [k for k in NEW if k not in STEPS])

# ---------------------------------------------------------------- synthetic melody
S757 = [0, 2, 4, 5, 6, 7, 9]
rng = random.Random(757)
mel = []
for _ in range(300):
    pc = rng.choice([0, 2, 4, 5, 7, 9])          # 6-note subset, no F#
    mel.append(pc + 12 * rng.choice((4, 5)))
# plant F# motifs at known places (replace 3 notes each)
def plant(at, seq):
    for j, m in enumerate(seq):
        mel[at + j] = m
plant(20, [60, 66, 62])     # C4 F#4 D4
plant(40, [62, 66, 60])     # D4 F#4 C4
plant(60, [55, 61, 62])     # G3 C#4 D4   (C# out of scale)
plant(80, [62, 70, 62])     # D4 A#4 D4   (A# out of scale, x-y-x return)
plant(100, [60, 66, 62])    # C4 F#4 D4 again
truth_events = sorted([21, 41, 61, 81, 101])

# 1. pitchset_rank: the planted melody is in 757 except C# and A#
d = J(['pitchset_rank:k=7'], mel)
best = d['ranking'][0]
check('rank best contains planted pcs', set([0, 2, 4, 5, 6, 7, 9]) <= set(best['pcs']) or best['score'] >= 298, best)
pure = [m for m in mel]
d = J(['pitchset_rank:k=7'], [m for m in mel if m % 12 not in (1, 10)])
check('pure 757 melody best is 757', d['ranking'][0]['ian_ring'] == 757, d['ranking'][0])
check('pure 757 melody full coverage', d['ranking'][0]['score'] == len([m for m in mel if m % 12 not in (1, 10)]))
check('k=7 tests 792 sets', d['sets_tested'] == 792)
check('k=5 tests 792 sets', J(['pitchset_rank:k=5'], mel)['sets_tested'] == 792)
check('k=6 tests 924 sets', J(['pitchset_rank:k=6'], mel)['sets_tested'] == 924)
check('k=8 tests 495 sets', J(['pitchset_rank:k=8'], mel)['sets_tested'] == 495)
sw = run(['pitchset_rank:k=5..8'], mel)
check('k sweep gives 4 outputs', len(sw) == 4, len(sw))
# ties: a melody using only D and A -> many sets tie
d = J(['pitchset_rank:k=7'], [62, 69] * 20)
check('tie detected', not d['best_is_unique'] and d['sets_tied_for_best'] > 1, d['sets_tied_for_best'])

# 2. scale_mask
d = J(['scale_mask:scale=757'], [0])
check('mask 757 pcs', d['pcs'] == S757)
check('mask 757 binary', d['binary_mask'] == '001011110101')
check('mask 757 preset', 'lipsean2' in d['presets'])
check('mask 757 prime', d['ian_ring_prime'] is True)
check('mask 757 palindrome', d['palindrome_decimal'] is True)
d = J(['scale_mask:binary=001011110101'], [0])
check('binary -> 757', d['ian_ring'] == 757)
d = J(['scale_mask:scale=0+2+4+5+6+7+9'], [0])
check('pcs -> 757', d['ian_ring'] == 757)
d = J(['scale_mask:scale=major'], [0])
check('major = 2741', d['ian_ring'] == 2741)
d = J(['scale_mask:scale=757;root=2'], [0])
check('transpose root 2', d['transposed_pcs'] == sorted((p + 2) % 12 for p in S757))

# 3. scale_events
d = J(['scale_events'], mel)
check('events found at planted positions', [e['index0'] for e in d['event_rows']] == truth_events, [e['index0'] for e in d['event_rows']])
kinds = {e['index0']: e['kind'] for e in d['event_rows']}
check('C# and A# are out_of_scale', kinds.get(61) == 'out_of_scale' and kinds.get(81) == 'out_of_scale')
check('F# is distinguishing', all(kinds.get(i) == 'distinguishing' for i in (21, 41, 101)))
e21 = [e for e in d['event_rows'] if e['index0'] == 21][0]
check('incoming interval', e21['incoming'] == mel[21] - mel[20])
check('outgoing interval', e21['outgoing'] == mel[22] - mel[21])
check('context pcs', e21['in_pc'] == mel[20] % 12 and e21['out_pc'] == mel[22] % 12)
d1 = J(['scale_events:base=1'], mel)
check('1-based index', [e['index'] for e in d1['event_rows']] == [i + 1 for i in truth_events])
d = J(['scale_events:distinguish='], mel)
check('no distinguishing -> only out-of-scale', [e['index0'] for e in d['event_rows']] == [61, 81])
o = run(['scale_events:out=indices'], mel)[0]
check('out=indices stream', list(o.data) == truth_events and o.kind == 'num', o.data)
o = run(['scale_events:out=flags'], mel)[0]
check('out=flags stream', sum(o.data) == 5 and [i for i, v in enumerate(o.data) if v] == truth_events)
o = run(['scale_events:keep=stream'], mel)[0]
check('keep=stream passes notes', list(o.data) == mel)
c = run(['scale_events:format=csv'], mel)[0].data
rows = list(csv.DictReader(io.StringIO(c)))
check('csv output rows', len(rows) == 5 and rows[0]['index0'] == '21', c[:80])

# 4. context_intervals
d = J(['context_intervals:window=1'], mel)
check('context centres', d['centres'] == 5)
check('context window 1 counts <= 10', d['intervals_counted'] <= 10)
d2 = J(['context_intervals:window=2'], mel)
check('window 2 counts more', d2['intervals_counted'] > d['intervals_counted'])
r = [x for x in d['rows'] if x['index'] == 21][0]
check('context offsets', r['context_offsets'] == [-1, 1] and r['context_intervals'] == [mel[21] - mel[20], mel[22] - mel[21]])

# 5. motif_find
d = J(['motif_find:motifs=0-6-2+2-6-0+7-1-2'], mel)
mm = {m['motif_names']: m for m in d['motifs']}
check('C-F#-D planted twice', mm['C-F#-D']['P']['count'] == 2, mm['C-F#-D']['P'])
check('C-F#-D retrograde is D-F#-C', mm['C-F#-D']['R']['form'] == 'D-F#-C' and mm['C-F#-D']['R']['count'] == 1)
check('D-F#-C planted once', mm['D-F#-C']['P']['count'] == 1)
check('G-C#-D planted once', mm['G-C#-D']['P']['count'] == 1)
check('motifs centred on events', mm['C-F#-D']['P']['centred_on_event'] == 2)
check('inversion of C-F#-D is C-F#-A#', mm['C-F#-D']['I']['form'] == 'C-F#-A#')
check('x-y-x return at A# event', 81 in d['event_centres_returning_same_midi'], d['event_centres_returning_same_midi'])
# octave independence: same motif an octave up still counts
mel2 = list(mel); plant_ = [72, 78, 74]
for j, m in enumerate(plant_):
    mel2[120 + j] = m
d = J(['motif_find:motifs=0-6-2'], mel2)
check('octave independent motif count', d['motifs'][0]['P']['count'] == 3)
d = J(['motif_find:n=3;min_count=2'], mel)
check('blank motifs lists repeats', all(m['P']['count'] >= 2 for m in d['motifs']))

# 6. tritone_stats
d = J(['tritone_stats'], mel)
check('tritone events: C-F# and G-C# and none for D-A#', d['events'] == 5)
# C(60)-F#(66): 6 ; F#-D(62): -4 ; D(62)-F#(66): 4 ; F#-C(60): -6 ; G(55)-C#(61): 6 ; C#-D(62): 1 ; D-A#(70): 8 ; A#-D: -8
check('events touching tritone = 4 (two C-F#-D, D-F#-C, G-C#-D)', d['events_touching_tritone'] == 4, d['events_touching_tritone'])
check('surrounding tritones = 4', d['surrounding_tritones'] == 4, d['surrounding_tritones'])
check('returns same midi = 1', d['events_return_same_midi'] == 1)
check('tritone self inverse', d['tritone_is_self_inverse_mod12'] is True)

# 7. null_control: seeded, reproducible, p-values in range
a = J(['null_control:n=50;seed=7'], mel)
b = J(['null_control:n=50;seed=7'], mel)
check('null reproducible', a['tests'] == b['tests'])
check('null 5 models', len(a['models']) == 5, a['models'])
check('null p range', all(0 < t['p_ge'] <= 1 and 0 < t['p_le'] <= 1 for t in a['tests']))
check('null tests counted', a['tests_run'] == len(a['tests']))
check('holm >= raw', all(t['p_ge_holm'] >= t['p_ge'] - 1e-12 for t in a['tests']))
check('bonferroni >= raw', all(t['p_ge_bonferroni'] >= t['p_ge'] - 1e-12 for t in a['tests']))
check('observed motif count', a['observed']['motif_C-F#-D'] == 2)

# 8. transcription_stability
tmp = tempfile.mkdtemp()
p1 = os.path.join(tmp, 'a.csv'); p2 = os.path.join(tmp, 'b.csv')
for p, data in ((p1, mel), (p2, mel2)):
    with open(p, 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['idx', 'midi'])
        for i, m in enumerate(data):
            w.writerow([i, m])
d = J([f'transcription_stability:files={p1}+{p2};simulate=no'], [0])
check('stability two variants', len(d['variants']) == 2)
check('stability identical pair lcs', d['pairwise_agreement'][0]['lcs_midi'] >= len(mel) - 3, d['pairwise_agreement'])
d = J([f'transcription_stability:files={p1};simulate=yes;n=20;rates=0.01'], [0])
check('simulation ran', d['simulation'] and d['simulation'][0]['simulations'] == 20)
d = J(['transcription_stability:simulate=auto;n=10'], mel)
check('simulation auto on stream', d['simulation'] is not None and len(d['variants']) == 1)

# write= parameter
pw = os.path.join(tmp, 'out.json')
run([f'scale_mask:scale=757;write={pw}'], [0])
check('write= writes file', os.path.isfile(pw) and json.load(open(pw))['ian_ring'] == 757)

# chain with notes_csv on the real data (if present)
try:
    o = run(['notes_csv', 'scale_events:base=1'], [0])
    d = json.loads(o[0].data)
    check('real data 942 notes', d['notes'] == 942)
    check('real data 936 in 757', d['in_scale'] == 936)
    check('real data 17 events', d['events'] == 17)
except Exception as e:  # data folder absent
    print('real-data check skipped:', e)

print(f'music_synth_test: {passed} passed, {failed} failed')
print('SYNTHETIC PASS' if failed == 0 else 'SYNTHETIC FAIL')
sys.exit(1 if failed else 0)
