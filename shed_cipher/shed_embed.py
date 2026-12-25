#!/usr/bin/env python3
"""
Shed Cipher EMBEDDER.

  python shed_embed.py                                        # @_Luke_Slytalker, 8-bit mode -> shed_test.*
  python shed_embed.py --mode base32 --message nr2wwzltnr4xiylm --prefix shed_base32_demo
  python shed_embed.py --decoy --prefix shed_control_decoy     # same ONION markers, random bits

Writes <prefix>.mid, <prefix>_notes.csv, <prefix>.mp3 (ffmpeg; no WAV is kept), <prefix>.ly/.pdf/.png (lilypond).
"""
import argparse
import tempfile, csv, os, random, shutil, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shed_common as sc

INTRO = 8            # free notes before interval 0 of the data block... (notes 0..7; data starts at interval 7)
DATA = 128           # 8-bit mode data block: 128 intervals = 128 bits = 16 bytes
PRE = 127            # the lowest backward layer starts 127 intervals before the lowest marker
LAYERS = 640         # 5 layers x 128 intervals, lowest marker = first interval of this region
MARKER_AT = {0: 9, 128: 3, 256: 10, 384: 9, 512: 3}   # relative to region start: N O I N O (time order) = O N I O N backwards


def ascii_bits(msg):
    b = msg.encode('latin-1')
    if len(b) != 16:
        sys.exit('8-bit mode needs exactly 16 characters (got %d)' % len(b))
    return [(byte >> (7 - k)) & 1 for byte in b for k in range(8)]


def base32_layers(msg, rng):
    msg = msg.lower()
    if len(msg) != 16 or any(c not in sc.B32 for c in msg):
        sys.exit('base32 mode needs exactly 16 chars from a-z2-7 (got %r)' % msg)
    bits = ''.join(format(sc.B32.index(c), '05b') for c in msg)       # 80 bits, column order j*5+k
    rows = [[int(bits[j * 5 + k]) for j in range(16)] for k in range(5)]
    # layer k anchor is at region offset 512-128k; backward j = 0..127 -> offset = anchor - j
    lay = {}
    for k in range(5):
        a = 512 - 128 * k
        for j in range(128):
            g = j // 8
            lay.setdefault(k, []).append(j)
        # build group by group
        for g in range(16):
            vals = [rng.randint(0, 1) for _ in range(7)]
            if g == 0:                       # j=0 is the ONION marker: its bit is fixed by its rune
                vals[0] = sc.shed_bit_of_rune(sc.ONION_BACK[k])
            vals.append(rows[k][g] ^ (sum(vals) % 2))
            for q in range(8):
                lay[(k, 8 * g + q)] = vals[q]
    per_offset = {}
    for k in range(5):
        a = 512 - 128 * k
        for j in range(128):
            per_offset[a - j] = (lay[(k, j)], k, j // 8, j % 8)
    return per_offset, rows


def candidates(prev, bit, marker):
    out = []
    for m in range(sc.LO, sc.HI + 1):
        x = m - prev
        if x == 0:
            continue
        if marker is not None and x % 12 != marker:
            continue
        if bit is not None and sc.shed_bit(x) != bit:
            continue
        out.append(m)
    return out


def choose(prev, c, rng):
    def w(m):
        x = abs(m - prev)
        s = {1: 3.0, 2: 3.0, 3: 3.5, 4: 3.0, 5: 2.5, 6: 0.8, 7: 2.5, 8: 1.2, 9: 1.0, 10: 0.8}.get(x, 0.35 if x < 12 else 0.25)
        if m % 12 in (2, 4, 5, 7, 9, 10, 0):          # D natural minor tones preferred
            s *= 1.6
        s /= 1.0 + 0.12 * abs(m - sc.CENTER)
        if (prev > sc.HI - 4 and m > prev) or (prev < sc.LO + 4 and m < prev):
            s *= 0.3
        return s
    return rng.choices(c, weights=[w(m) for m in c])[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--message', default='@_Luke_Slytalker')
    ap.add_argument('--mode', choices=['ascii', 'base32'], default='ascii')
    ap.add_argument('--prefix', default=None)
    ap.add_argument('--seed', type=int, default=3301)
    ap.add_argument('--bpm', type=float, default=120.0)
    ap.add_argument('--decoy', action='store_true', help='control: ONION markers kept, all bits random')
    ap.add_argument('--outdir', default='shed_out', help='output folder (default: ./shed_out)')
    ap.add_argument('--no-score', action='store_true')
    ap.add_argument('--style', choices=['random', 'musical'], default='random',
                    help='random = original seeded random walk; musical = Viterbi-composed D minor fingerstyle song '
                         '(sampled guitar, accompaniment, melody-only and full-mix renders)')
    ap.add_argument('--melody-program', type=int, default=24, help='GM program for the melody (24 nylon, 25 steel)')
    # genre / vibe composer (shed_genre.py)
    ap.add_argument('--genre', default=None, help='pop, classical, country, blues, jazz, rock, folk, rnb')
    ap.add_argument('--vibe', default=None, help='happy, upbeat, sad, somber, tense, dark, dreamy, calm, triumphant, ascending, descending, neutral')
    ap.add_argument('--progression', default=None, help='progression preset id, see --list-presets GENRE')
    ap.add_argument('--motif', default=None, help='motif preset id or number, or none')
    ap.add_argument('--out', default=None, help='output prefix (same as --prefix)')
    ap.add_argument('--list-genres', action='store_true', help='list genres and vibes')
    ap.add_argument('--list-presets', default=None, metavar='GENRE', help='list progressions, motifs, scales, tempo and instruments of a genre')
    ap.add_argument('--suggest', action='store_true', help='compose every genre x vibe x progression for the message and rank the fit')
    ap.add_argument('--suggest-genres', default=None, help='comma list restricting --suggest')
    ap.add_argument('--suggest-vibes', default=None, help='comma list restricting --suggest')
    ap.add_argument('--suggest-all', action='store_true', help='print every --suggest combination, not only the top')
    ap.add_argument('--top', type=int, default=12, help='how many --suggest rows to print')
    a = ap.parse_args()
    if a.list_genres or a.list_presets or a.suggest or a.genre or a.vibe or a.progression or a.motif:
        import shed_genre
        return shed_genre.genre_main(a, sys.modules[__name__])
    prefix = a.prefix or ('shed_control_decoy' if a.decoy else ('shed_test' if a.mode == 'ascii' else 'shed_base32_demo'))
    os.makedirs(a.outdir, exist_ok=True)
    base = os.path.join(a.outdir, prefix)
    rng = random.Random(a.seed)
    if a.style == 'musical':
        return musical_main(a, prefix, base, rng)

    S = INTRO - 1                        # interval index of data-block start
    D0 = S                               # data block intervals D0 .. D0+127
    R0 = D0 + DATA + PRE                 # region start = lowest marker
    total_intervals = R0 + LAYERS + 3    # + outro intervals
    # requirements per interval index: (bit or None, marker rune or None, role, layer, group, pos)
    req = {}
    if a.decoy:
        desc = 'decoy control: ONION markers kept, random bits, no message'
        data_bits = [rng.randint(0, 1) for _ in range(DATA)]
    elif a.mode == 'ascii':
        desc = '8-bit mode, message %r' % a.message
        data_bits = ascii_bits(a.message)
    else:
        desc = 'Base32 80-bit mode, id %r (data block free)' % a.message.lower()
        data_bits = [None] * DATA
    for q in range(DATA):
        req[D0 + q] = (data_bits[q], None, 'data8' if data_bits[q] is not None else 'free', '', q // 8, q % 8)
    b32 = None
    if a.mode == 'base32' and not a.decoy:
        b32, rows = base32_layers(a.message, rng)
    for off in range(-PRE, LAYERS):
        i = R0 + off
        mk = MARKER_AT.get(off)
        k = 0; j = 0
        for kk in range(5):
            anc = 512 - 128 * kk
            if anc - 127 <= off <= anc:
                k = kk; j = anc - off
        if b32 is not None and off in b32:
            bit, k, g, p = b32[off]
        elif b32 is not None:
            bit = None
        elif a.decoy:
            bit, g, p = (None if mk is not None else rng.randint(0, 1)), j // 8, j % 8
        else:
            bit, g, p = None, j // 8, j % 8       # free: composer/random musical choice
        req[i] = (bit, mk, 'marker' if mk is not None else ('layer' if bit is not None else 'free'), k + 1, g, p)

    # compose
    notes = [rng.choice([50, 52, 53, 57, 62])]
    for i in range(total_intervals):
        prev = notes[-1]
        bit, mk = (None, None)
        if i in req:
            bit, mk = req[i][0], req[i][1]
        c = candidates(prev, bit, mk)
        if not c:
            sys.exit('no candidate at interval %d (prev %d, bit %s, marker %s)' % (i, prev, bit, mk))
        if i not in req:   # intro/outro: prefer small steps
            c = [m for m in c if abs(m - prev) <= 7] or c
        notes.append(choose(prev, c, rng))
    # final note: resolve to D if possible
    if notes[-1] != 50:
        notes[-1] = 50 if notes[-2] != 50 else 62

    n_int = len(notes) - 1
    durs = [1.0 if (i % 8 == 7 and rng.random() < 0.5) else 0.5 for i in range(len(notes))]
    durs[-1] = 2.0
    d = sc.intervals(notes)
    anchors = [R0 + 512 - 128 * k for k in range(5)]

    sc.write_midi(base + '.mid', notes, a.bpm)
    y, starts = sc.render(notes, durs, a.bpm, seed=a.seed)
    with open(base + '_notes.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['note_index', 'time_s', 'midi', 'name', 'pc', 'interval_index_out', 'signed_interval_out',
                    'interval_mod12', 'rune', 'cof_7x_mod12', 'bit', 'role', 'layer', 'group', 'pos_in_group',
                    'duration_beats'])
        for i, m in enumerate(notes):
            row = [i, '%.4f' % starts[i], m, sc.note_name(m), m % 12]
            if i < len(d):
                x = d[i]
                if i in req:
                    _, mk, role, lay, g, p = req[i]
                else:
                    role, lay, g, p = ('intro' if i < D0 else ('pre' if i < R0 else 'post')), '', '', ''
                row += [i, x, x % 12, sc.RUNES[x % 12], 7 * x % 12, sc.shed_bit(x), role, lay, g, p]
            else:
                row += ['', '', '', '', '', '', 'end', '', '', '']
            row.append(durs[i])
            w.writerow(row)

    import soundfile as sf
    if shutil.which('ffmpeg'):
        # MP3 only: the WAV is a temporary file that is deleted right after encoding
        fd, tmp = tempfile.mkstemp(suffix='.wav', prefix='shed_'); os.close(fd)
        try:
            sf.write(tmp, y, sc.SR, subtype='PCM_16')
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', tmp, '-c:a', 'libmp3lame', '-b:a', '192k',
                            base + '.mp3'], check=True)
        finally:
            os.remove(tmp)
    if not a.no_score and shutil.which('lilypond'):
        write_score(base, notes, durs, req, a.bpm, desc)

    print('mode:', desc)
    print('notes:', len(notes), ' intervals:', len(d))
    print('8-bit data block: intervals %d..%d; pre-marker span %d..%d' % (D0, D0 + DATA - 1, D0 + DATA, R0 - 1))
    print('markers (time order) at intervals %s -> runes %s' % ([R0 + o for o in MARKER_AT],
                                                               [sc.RUNES[d[R0 + o] % 12] for o in MARKER_AT]))
    print('backward-ONION anchors (top first): %s -> runes %s' % (anchors, [sc.RUNES[d[x] % 12] for x in anchors]))
    print('MIDI pitches:', ' '.join(map(str, notes)))
    for ext in ['.mid', '_notes.csv', '.mp3', '.ly', '.pdf', '.png']:
        if os.path.exists(base + ext):
            print('wrote', base + ext, os.path.getsize(base + ext), 'bytes')
    for fn in sorted(os.listdir(a.outdir)):
        if fn.startswith(prefix) and '-page' in fn:
            print('wrote', os.path.join(a.outdir, fn))


def musical_main(a, prefix, base, rng):
    import shed_musical as mu
    import shed_song as ss
    S = INTRO - 1
    D0 = S
    R0 = D0 + DATA + PRE
    total_intervals = R0 + LAYERS + 3
    req = {}
    if a.decoy:
        desc = 'decoy control: ONION markers kept, random bits, no message'
        data_bits = [rng.randint(0, 1) for _ in range(DATA)]
    elif a.mode == 'ascii':
        desc = '8-bit mode, message %r' % a.message
        data_bits = ascii_bits(a.message)
    else:
        desc = 'Base32 80-bit mode, id %r' % a.message.lower()
        data_bits = [None] * DATA
    for q in range(DATA):
        req[D0 + q] = (data_bits[q], None, 'data8' if data_bits[q] is not None else 'free', '', q // 8, q % 8)
    b32 = None
    if a.mode == 'base32' and not a.decoy:
        b32, rows = base32_layers(a.message, rng)
    for off in range(-PRE, LAYERS):
        i = R0 + off
        mk = MARKER_AT.get(off)
        k = 0; j = 0
        for kk in range(5):
            anc = 512 - 128 * kk
            if anc - 127 <= off <= anc:
                k = kk; j = anc - off
        if b32 is not None and off in b32:
            bit, k, g, p = b32[off]
        elif b32 is not None:
            bit = None
        elif a.decoy:
            bit, g, p = (None if mk is not None else rng.randint(0, 1)), j // 8, j % 8
        else:
            bit, g, p = None, j // 8, j % 8
        req[i] = (bit, mk, 'marker' if mk is not None else ('layer' if bit is not None else 'free'), k + 1, g, p)

    n_notes = total_intervals + 1
    durs, phrase_starts, half_ends, phrase_ends = mu.plan_rhythm(n_notes, rng)
    starts = mu.slot_positions(durs)
    notes, info = mu.compose_musical(n_notes, req, rng, durs, starts, half_ends, phrase_ends)
    chords = info['chords']
    d = sc.intervals(notes)
    anchors = [R0 + 512 - 128 * k for k in range(5)]
    bpm = a.bpm if a.bpm != 120.0 else 88.0

    vel = ss.melody_velocities(notes, starts, durs, phrase_ends, half_ends)
    acc = ss.make_accompaniment(notes, starts, durs, chords, phrase_ends, random.Random(a.seed + 1))
    total_beats = starts[-1] + durs[-1]
    tmap = ss.tempo_map(total_beats, rng, bpm)
    ss.write_song_midi(base + '.mid', notes, starts, durs, vel, acc, tmap, program=a.melody_program)
    mel_mid = base + '_melody_only.mid'
    ss.write_song_midi(mel_mid, notes, starts, durs, vel, [], tmap, program=a.melody_program)

    # note times in seconds from the tempo map (for the CSV)
    def beat_to_sec(b):
        t = 0.0; cb = 0.0; cbpm = tmap[0][1]
        for tb, tbpm in tmap[1:]:
            if tb >= b:
                break
            t += (tb - cb) * 60.0 / cbpm; cb = tb; cbpm = tbpm
        return t + (b - cb) * 60.0 / cbpm
    times = [beat_to_sec(s) for s in starts]

    with open(base + '_notes.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['note_index', 'time_s', 'beat', 'midi', 'name', 'pc', 'interval_index_out', 'signed_interval_out',
                    'interval_mod12', 'rune', 'cof_7x_mod12', 'bit', 'role', 'layer', 'group', 'pos_in_group',
                    'duration_beats', 'velocity', 'chord'])
        for i, m in enumerate(notes):
            row = [i, '%.4f' % times[i], '%.2f' % starts[i], m, sc.note_name(m), m % 12]
            if i < len(d):
                x = d[i]
                if i in req:
                    _, mk, role, lay, g, p = req[i]
                else:
                    role, lay, g, p = ('intro' if i < D0 else ('pre' if i < R0 else 'post')), '', '', ''
                row += [i, x, x % 12, sc.RUNES[x % 12], 7 * x % 12, sc.shed_bit(x), role, lay, g, p]
            else:
                row += ['', '', '', '', '', '', 'end', '', '', '']
            row += [durs[i], vel[i], chords[i]]
            w.writerow(row)
    with open(base + '_accompaniment.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['beat', 'time_s', 'duration_beats', 'midi', 'name', 'velocity'])
        for beat, du, m, v in acc:
            w.writerow(['%.2f' % beat, '%.4f' % beat_to_sec(beat), du, m, sc.note_name(m), v])

    sf2 = ss.find_soundfont()
    if sf2 and shutil.which('fluidsynth'):
        for src, tag in ((mel_mid, '_melody'), (base + '.mid', '_full')):
            with tempfile.TemporaryDirectory(prefix='shed_song_') as td:      # WAVs are temporary only
                raw = os.path.join(td, 'raw.wav')
                ss.render_fluidsynth(src, raw, sf2)
                ss.finish_audio(raw, os.path.join(td, 'finished.wav'), base + tag + '.mp3')
        os.remove(mel_mid)
        print('soundfont:', sf2)
    else:
        print('fluidsynth or soundfont not found; audio not rendered')
    if not a.no_score and shutil.which('lilypond'):
        write_song_score(base, notes, durs, req, acc, bpm, desc + ', musical style')

    print('mode:', desc, '| style: musical | tempo', bpm, 'BPM (quarter note), with gentle rubato')
    print('notes:', len(notes), ' intervals:', len(d), ' accompaniment events:', len(acc))
    print('markers (time order) at intervals %s -> runes %s' % ([R0 + o for o in MARKER_AT],
                                                               [sc.RUNES[d[R0 + o] % 12] for o in MARKER_AT]))
    print('backward-ONION anchors (top first): %s -> runes %s' % (anchors, [sc.RUNES[d[x] % 12] for x in anchors]))
    print('composer scores: pass1 %.1f pass2 %.1f' % (info['score1'], info['score2']))
    print('MIDI pitches:', ' '.join(map(str, notes)))
    for ext in ['.mid', '_notes.csv', '_accompaniment.csv', '_melody.mp3', '_full.mp3',
                '.ly', '.pdf']:
        if os.path.exists(base + ext):
            print('wrote', base + ext, os.path.getsize(base + ext), 'bytes')


def tied(head, du, rest=False):
    """LilyPond tokens for duration du (beats); splits into tied pieces (or separate rests) when needed."""
    vals = [4.0, 3.0, 2.0, 1.5, 1.0, 0.75, 0.5, 0.25]
    du = round(du * 4) / 4
    pieces = []
    while du > 1e-6:
        step = max(v for v in vals if v <= du + 1e-9)
        pieces.append(step); du -= step
    out = []
    for k, p in enumerate(pieces):
        tok = ('r' if rest else head) + ly_dur(p)
        if not rest and k < len(pieces) - 1:
            tok += '~'
        out.append(tok)
    return out


def ly_dur(q):
    table = {0.25: '16', 0.5: '8', 0.75: '8.', 1.0: '4', 1.5: '4.', 2.0: '2', 2.5: '2.', 3.0: '2.', 4.0: '1'}
    return table[round(q * 4) / 4]


def write_song_score(base, notes, durs, req, acc, bpm, desc):
    S = INTRO - 1
    mel = []
    for i, (m, q) in enumerate(zip(notes, durs)):
        tok = ly_pitch(m) + ly_dur(q)
        if i in req and req[i][1] is not None:
            tok += r'^\markup \bold "%s"' % sc.RUNES[req[i][1]]
        mel.append(tok)
    # accompaniment voice: build a beat grid; emit chord notes grouped by onset
    total = sum(durs)
    by_beat = {}
    for beat, du, m, v in acc:
        by_beat.setdefault(round(beat * 4) / 4, []).append((m, du))
    accly = []
    b = 0.0
    while b < total - 1e-6:
        if round(b * 4) / 4 in by_beat:
            grp = by_beat[round(b * 4) / 4]
            nxt = min([x for x in by_beat if x > b + 1e-6] + [total])
            du = min(max(g[1] for g in grp), nxt - b)
            pitches = ' '.join(ly_pitch(g[0]) for g in sorted(grp))
            head = ('<%s>' % pitches if len(grp) > 1 else pitches)
            accly.extend(tied(head, du))
            b += du
        else:
            nxt = min([x for x in by_beat if x > b + 1e-6] + [total])
            du = nxt - b
            # split rests into quarters
            while du > 1e-6:
                step = 1.0 if du >= 1.0 else du
                accly.extend(tied('', step, rest=True)); du -= step
            b = nxt
    bs = chr(92)
    ly = (bs + 'version "2.24.0"\n' + bs + 'header { title = "Shed Cipher song" subtitle = "%s" tagline = ##f }\n'
          + bs + 'score {\n  <<\n    ' + bs + 'new Staff ' + bs + 'with { midiInstrument = "acoustic guitar (nylon)" } {\n'
          + '      ' + bs + 'clef "treble_8" ' + bs + 'key d ' + bs + 'minor ' + bs + 'time 4/4 ' + bs + 'tempo 4 = %d\n      %s\n      ' + bs + 'bar "|."\n    }\n'
          + '    ' + bs + 'new Staff ' + bs + 'with { midiInstrument = "acoustic guitar (nylon)" } {\n'
          + '      ' + bs + 'clef "treble_8" ' + bs + 'key d ' + bs + 'minor ' + bs + 'time 4/4\n      %s\n      ' + bs + 'bar "|."\n    }\n  >>\n  ' + bs + 'layout { }\n}\n'
          ) % (desc.replace('"', "'"), int(bpm), ' '.join(mel), ' '.join(accly))
    open(base + '.ly', 'w').write(ly)
    subprocess.run(['lilypond', '-s', '-dno-point-and-click', '-o', base, base + '.ly'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(['lilypond', '-s', '-dno-point-and-click', '--png', '-dresolution=120', '-o', base + '_score', base + '.ly'],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


LY_NAMES = ['c', 'cis', 'd', 'dis', 'e', 'f', 'fis', 'g', 'gis', 'a', 'ais', 'b']


def ly_pitch(m):
    o = m // 12 - 1
    s = LY_NAMES[m % 12]
    return s + ("'" * (o - 3) if o > 3 else "," * (3 - o))


def write_score(base, notes, durs, req, bpm, desc):
    dur_ly = {0.5: '8', 1.0: '4', 2.0: '2'}
    body = []
    S = INTRO - 1
    for i, (m, q) in enumerate(zip(notes, durs)):
        tok = ly_pitch(m) + dur_ly[q]
        # annotate the note that STARTS a special interval i (interval i goes from note i to note i+1)
        if i == S:
            tok += r'^\markup \bold "data start"'
        if i in req and req[i][1] is not None:
            tok += r'^\markup \bold "%s"' % sc.RUNES[req[i][1]]
        if i == S + DATA + LAYERS:
            tok += r'^\markup \bold "end"'
        body.append(tok)
        if (i + 1) % 8 == 0:
            body.append('|')
    ly = r'''\version "2.24.0"
\header { title = "Shed Cipher test" subtitle = "%s" tagline = ##f }
\score {
  \new Staff \with { midiInstrument = "acoustic guitar (nylon)" } {
    \clef "treble_8" \key d \minor \time 4/4 \tempo 4 = %d
    %s
    \bar "|."
  }
  \layout { }
}
''' % (desc.replace('"', "'"), int(bpm), ' '.join(body))
    ly = ly.replace(chr(92)*2, chr(92))
    open(base + '.ly', 'w').write(ly)
    subprocess.run(['lilypond', '-s', '-dno-point-and-click', '-o', base, base + '.ly'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(['lilypond', '-s', '-dno-point-and-click', '--png', '-dresolution=120', '-o', base + '_score', base + '.ly'],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
