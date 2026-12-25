#!/usr/bin/env python3
"""
Genre / vibe composer for the Shed Cipher embedder.

  python shed_embed.py --list-genres
  python shed_embed.py --list-presets blues
  python shed_embed.py --mode base32 --message yougotitgreatjob --genre blues --vibe somber --out demo_blues
  python shed_embed.py --mode base32 --message yougotitgreatjob --suggest

The bit rule and the marker layout are unchanged: every interval keeps the bit (or marker rune) that the
message requires, and the composer only chooses among the intervals that satisfy it (interval class and octave).
"""
import math, os, tempfile
import random
import numpy as np

NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']

SCALES = {
    'major':            [0, 2, 4, 5, 7, 9, 11],
    'minor':            [0, 2, 3, 5, 7, 8, 10],
    'harmonic minor':   [0, 2, 3, 5, 7, 8, 11],
    'dorian':           [0, 2, 3, 5, 7, 9, 10],
    'mixolydian':       [0, 2, 4, 5, 7, 9, 10],
    'major pentatonic': [0, 2, 4, 7, 9],
    'minor pentatonic': [0, 3, 5, 7, 10],
    'blues':            [0, 3, 5, 6, 7, 10],
}

QUALITY = {
    '':     [0, 4, 7],
    'm':    [0, 3, 7],
    '7':    [0, 4, 7, 10],
    'm7':   [0, 3, 7, 10],
    'maj7': [0, 4, 7, 11],
    'dim':  [0, 3, 6],
    'm7b5': [0, 3, 6, 10],
}


class Chord:
    def __init__(self, label, root_semi, quality):
        self.label = label
        self.root = root_semi % 12
        self.quality = quality
        self.pcs = {(self.root + q) % 12 for q in QUALITY[quality]}
        self.triad = {(self.root + q) % 12 for q in QUALITY[quality][:3]}

    def __repr__(self):
        return self.label


def C(label, root, q=''):
    return Chord(label, root, q)


def bars(*chords):
    return list(chords)


def blues_std():
    return bars(C('I7', 0, '7'), C('I7', 0, '7'), C('I7', 0, '7'), C('I7', 0, '7'),
                C('IV7', 5, '7'), C('IV7', 5, '7'), C('I7', 0, '7'), C('I7', 0, '7'),
                C('V7', 7, '7'), C('IV7', 5, '7'), C('I7', 0, '7'), C('I7', 0, '7'))


def jazz_blues():
    return bars(C('I7', 0, '7'), C('IV7', 5, '7'), C('I7', 0, '7'), C('I7', 0, '7'), C('IV7', 5, '7'), C('IV7', 5, '7'),
                C('I7', 0, '7'), C('VI7', 9, '7'), C('ii7', 2, 'm7'), C('V7', 7, '7'), C('I7', 0, '7'), C('V7', 7, '7'))


PROGRESSIONS = {
    'pop-axis':        dict(genre='pop', name='Pop: Axis I–V–vi–IV', chords=bars(C('I', 0), C('V', 7), C('vi', 9, 'm'), C('IV', 5)), mode='major'),
    'pop-doowop':      dict(genre='pop', name='Pop: Doo-wop I–vi–IV–V', chords=bars(C('I', 0), C('vi', 9, 'm'), C('IV', 5), C('V', 7)), mode='major'),
    'pop-sensitive':   dict(genre='pop', name='Pop: Sensitive vi–IV–I–V', chords=bars(C('vi', 9, 'm'), C('IV', 5), C('I', 0), C('V', 7)), mode='major'),
    'pop-hopscotch':   dict(genre='pop', name='Pop: Hopscotch IV–V–vi–I', chords=bars(C('IV', 5), C('V', 7), C('vi', 9, 'm'), C('I', 0)), mode='major'),
    'classical-pachelbel': dict(genre='classical', name='Classical: Pachelbel I–V–vi–iii–IV–I–IV–V',
                                chords=bars(C('I', 0), C('V', 7), C('vi', 9, 'm'), C('iii', 4, 'm'), C('IV', 5), C('I', 0), C('IV', 5), C('V', 7)), mode='major'),
    'classical-minor': dict(genre='classical', name='Classical: Minor lament i–iv–V–i',
                            chords=bars(C('i', 0, 'm'), C('iv', 5, 'm'), C('V', 7), C('i', 0, 'm')), mode='harmonic minor'),
    'classical-circle': dict(genre='classical', name='Classical: Circle of fifths i–iv–VII–III–VI–ii°–V–i',
                             chords=bars(C('i', 0, 'm'), C('iv', 5, 'm'), C('VII', 10), C('III', 3), C('VI', 8), C('ii°', 2, 'dim'), C('V', 7), C('i', 0, 'm')), mode='harmonic minor'),
    'classical-andalusian': dict(genre='classical', name='Classical: Andalusian i–VII–VI–V',
                                 chords=bars(C('i', 0, 'm'), C('VII', 10), C('VI', 8), C('V', 7)), mode='harmonic minor'),
    'country-three-chord': dict(genre='country', name='Country: Three-chord I–IV–V–I', chords=bars(C('I', 0), C('IV', 5), C('V', 7), C('I', 0)), mode='major'),
    'country-ballad':  dict(genre='country', name='Country: Ballad I–vi–IV–V', chords=bars(C('I', 0), C('vi', 9, 'm'), C('IV', 5), C('V', 7)), mode='major'),
    'country-pop':     dict(genre='country', name='Country: Country-pop I–V–vi–IV', chords=bars(C('I', 0), C('V', 7), C('vi', 9, 'm'), C('IV', 5)), mode='major'),
    'country-rolling': dict(genre='country', name='Country: Rolling I–IV–V–IV', chords=bars(C('I', 0), C('IV', 5), C('V', 7), C('IV', 5)), mode='major'),
    'blues-12-bar':    dict(genre='blues', name='Blues: 12-bar blues I7–IV7–V7', chords=blues_std(), mode='mixolydian', blues=True),
    'blues-quick-change': dict(genre='blues', name='Blues: Quick-change 12-bar',
                               chords=bars(C('I7', 0, '7'), C('IV7', 5, '7'), C('I7', 0, '7'), C('I7', 0, '7'), C('IV7', 5, '7'), C('IV7', 5, '7'),
                                           C('I7', 0, '7'), C('I7', 0, '7'), C('V7', 7, '7'), C('IV7', 5, '7'), C('I7', 0, '7'), C('I7', 0, '7')), mode='mixolydian', blues=True),
    'blues-minor':     dict(genre='blues', name='Blues: Minor 12-bar blues',
                            chords=bars(C('i7', 0, 'm7'), C('i7', 0, 'm7'), C('i7', 0, 'm7'), C('i7', 0, 'm7'), C('iv7', 5, 'm7'), C('iv7', 5, 'm7'),
                                        C('i7', 0, 'm7'), C('i7', 0, 'm7'), C('v7', 7, 'm7'), C('iv7', 5, 'm7'), C('i7', 0, 'm7'), C('i7', 0, 'm7')), mode='dorian', blues=True),
    'blues-jazz':      dict(genre='blues', name='Blues: Jazz blues turnaround ii7–V7', chords=jazz_blues(), mode='mixolydian', blues=True),
    'jazz-251':        dict(genre='jazz', name='Jazz: ii–V–I (ii7–V7–Imaj7)', chords=bars(C('ii7', 2, 'm7'), C('V7', 7, '7'), C('Imaj7', 0, 'maj7'), C('Imaj7', 0, 'maj7')), mode='major'),
    'jazz-turnaround': dict(genre='jazz', name='Jazz: Turnaround Imaj7–vi7–ii7–V7', chords=bars(C('Imaj7', 0, 'maj7'), C('vi7', 9, 'm7'), C('ii7', 2, 'm7'), C('V7', 7, '7')), mode='major'),
    'jazz-minor-251':  dict(genre='jazz', name='Jazz: Minor ii–V–i (iiø7–V7–i7)', chords=bars(C('iiø7', 2, 'm7b5'), C('V7', 7, '7'), C('i7', 0, 'm7'), C('i7', 0, 'm7')), mode='minor'),
    'jazz-blues':      dict(genre='jazz', name='Jazz: Jazz blues (12-bar with ii–V turnaround)', chords=jazz_blues(), mode='mixolydian', blues=True),
    'rock-power':      dict(genre='rock', name='Rock: Power I–IV–V–IV', chords=bars(C('I', 0), C('IV', 5), C('V', 7), C('IV', 5)), mode='major'),
    'rock-mixolydian': dict(genre='rock', name='Rock: Mixolydian I–bVII–IV', chords=bars(C('I', 0), C('bVII', 10), C('IV', 5), C('I', 0)), mode='mixolydian'),
    'rock-anthem':     dict(genre='rock', name='Rock: Anthem I–V–bVII–IV', chords=bars(C('I', 0), C('V', 7), C('bVII', 10), C('IV', 5)), mode='mixolydian'),
    'rock-minor':      dict(genre='rock', name='Rock: Minor rock i–bVI–bVII', chords=bars(C('i', 0, 'm'), C('bVI', 8), C('bVII', 10), C('i', 0, 'm')), mode='minor'),
    'folk-three-chord': dict(genre='folk', name='Folk: Three-chord I–IV–V', chords=bars(C('I', 0), C('IV', 5), C('V', 7), C('I', 0)), mode='major'),
    'folk-dorian':     dict(genre='folk', name='Folk: Dorian i–IV', chords=bars(C('i', 0, 'm'), C('IV', 5), C('i', 0, 'm'), C('IV', 5)), mode='dorian'),
    'folk-mixolydian': dict(genre='folk', name='Folk: Mixolydian I–bVII', chords=bars(C('I', 0), C('bVII', 10), C('I', 0), C('bVII', 10)), mode='mixolydian'),
    'folk-ballad':     dict(genre='folk', name='Folk: Ballad I–V–vi–IV', chords=bars(C('I', 0), C('V', 7), C('vi', 9, 'm'), C('IV', 5)), mode='major'),
    'rnb-soul-turnaround': dict(genre='rnb', name='R&B/Soul: Soul turnaround Imaj7–vi7–ii7–V7', chords=bars(C('Imaj7', 0, 'maj7'), C('vi7', 9, 'm7'), C('ii7', 2, 'm7'), C('V7', 7, '7')), mode='major'),
    'rnb-251':         dict(genre='rnb', name='R&B/Soul: ii–V–I with 7ths', chords=bars(C('ii7', 2, 'm7'), C('V7', 7, '7'), C('Imaj7', 0, 'maj7'), C('Imaj7', 0, 'maj7')), mode='major'),
    'rnb-gospel':      dict(genre='rnb', name='R&B/Soul: Gospel IV–I', chords=bars(C('IVmaj7', 5, 'maj7'), C('I', 0), C('IVmaj7', 5, 'maj7'), C('I', 0)), mode='major'),
    'rnb-minor-soul':  dict(genre='rnb', name='R&B/Soul: Minor soul i7–iv7–VII7–III7', chords=bars(C('i7', 0, 'm7'), C('iv7', 5, 'm7'), C('VII7', 10, '7'), C('III7', 3, '7')), mode='dorian'),
}

MOTIFS = {
    'pop-hook':         dict(genre='pop', name='Pop: stepwise hook down-up', ivs=[-2, -2, 2, 3]),
    'pop-leap-fall':    dict(genre='pop', name='Pop: rising fourth, falling step', ivs=[5, -2, -1]),
    'pop-three-note':   dict(genre='pop', name='Pop: three-note rise', ivs=[2, 2, -1]),
    'classical-alberti': dict(genre='classical', name='Classical: broken-chord turn', ivs=[4, -2, 3, -2]),
    'classical-sigh':   dict(genre='classical', name='Classical: sigh (falling step) and answer', ivs=[-1, -2, 2]),
    'classical-scale':  dict(genre='classical', name='Classical: rising scale fragment', ivs=[2, 2, 1, 2]),
    'country-pentatonic': dict(genre='country', name='Country: pentatonic skip', ivs=[3, 2, -3]),
    'country-roll':     dict(genre='country', name='Country: rolling thirds', ivs=[-3, 2, 3, -2]),
    'country-lift':     dict(genre='country', name='Country: pickup lift', ivs=[5, 2, -2]),
    'blues-lick':       dict(genre='blues', name='Blues: minor-pentatonic lick', ivs=[-3, 2, -2, -3]),
    'blues-blue-note':  dict(genre='blues', name='Blues: blue-note slide b5 to 5', ivs=[1, -3, -2]),
    'blues-call':       dict(genre='blues', name='Blues: call and answer', ivs=[3, -3, -2, 3]),
    'jazz-enclosure':   dict(genre='jazz', name='Jazz: enclosure', ivs=[1, -2, 2]),
    'jazz-guide-tone':  dict(genre='jazz', name='Jazz: guide-tone line', ivs=[-1, -2, -1]),
    'jazz-bebop':       dict(genre='jazz', name='Jazz: bebop arpeggio', ivs=[3, 4, -3, -2]),
    'rock-riff':        dict(genre='rock', name='Rock: riff with fourths', ivs=[5, -2, -3]),
    'rock-pentatonic':  dict(genre='rock', name='Rock: pentatonic descent', ivs=[-3, -2, -2]),
    'rock-anthem':      dict(genre='rock', name='Rock: rising anthem', ivs=[2, 3, 2]),
    'folk-tune':        dict(genre='folk', name='Folk: fiddle-tune turn', ivs=[2, 2, -2, -2]),
    'folk-modal':       dict(genre='folk', name='Folk: modal rocking figure', ivs=[-2, 3, -3, 2]),
    'folk-drone-rise':  dict(genre='folk', name='Folk: rise from the drone', ivs=[5, 2, 2, -2]),
    'rnb-riff':         dict(genre='rnb', name='R&B/Soul: soul riff', ivs=[-2, 3, -1]),
    'rnb-gospel-climb': dict(genre='rnb', name='R&B/Soul: gospel climb', ivs=[3, 2, 2, -3]),
    'rnb-melisma':      dict(genre='rnb', name='R&B/Soul: melisma turn', ivs=[2, -1, -2, 1]),
}

GENRES = {
    'pop': dict(name='Pop', tonic=2, mode='major', bpm=104, swing=0.0, feel='straight eighths',
                melody_program=25, melody_name='Acoustic Guitar (steel)', acc_program=0, acc_name='Acoustic Grand Piano',
                acc_style='pop piano (bass on 1 and 3, chord on 2 and 4)', rhythm='pop',
                progressions=['pop-axis', 'pop-doowop', 'pop-sensitive', 'pop-hopscotch'],
                motifs=['pop-hook', 'pop-leap-fall', 'pop-three-note'], default_progression='pop-axis', default_motif='pop-hook'),
    'classical': dict(name='Classical', tonic=2, mode='major', bpm=80, swing=0.0, feel='straight, flowing eighths',
                      melody_program=24, melody_name='Acoustic Guitar (nylon)', acc_program=24, acc_name='Acoustic Guitar (nylon), arpeggiated',
                      acc_style='arpeggio (bass, chord tones rising)', rhythm='classical',
                      progressions=['classical-pachelbel', 'classical-minor', 'classical-circle', 'classical-andalusian'],
                      motifs=['classical-alberti', 'classical-sigh', 'classical-scale'], default_progression='classical-pachelbel', default_motif='classical-alberti'),
    'country': dict(name='Country', tonic=2, mode='major', bpm=112, swing=0.0, feel='straight, boom-chick',
                    melody_program=25, melody_name='Acoustic Guitar (steel)', acc_program=25, acc_name='Acoustic Guitar (steel), boom-chick',
                    acc_style='boom-chick (bass on 1 and 3, chord on 2 and 4)', rhythm='country',
                    progressions=['country-three-chord', 'country-ballad', 'country-pop', 'country-rolling'],
                    motifs=['country-pentatonic', 'country-roll', 'country-lift'], default_progression='country-three-chord', default_motif='country-pentatonic'),
    'blues': dict(name='Blues', tonic=2, mode='mixolydian', bpm=76, swing=0.62, feel='shuffle (swung eighths)',
                  melody_program=26, melody_name='Electric Guitar (jazz)', acc_program=26, acc_name='Electric Guitar (jazz), shuffle',
                  acc_style='shuffle bass (root-fifth-sixth) with chord tones on the off-beat', rhythm='blues',
                  progressions=['blues-12-bar', 'blues-quick-change', 'blues-minor', 'blues-jazz'],
                  motifs=['blues-lick', 'blues-blue-note', 'blues-call'], default_progression='blues-12-bar', default_motif='blues-lick'),
    'jazz': dict(name='Jazz', tonic=2, mode='major', bpm=112, swing=0.60, feel='swing',
                 melody_program=26, melody_name='Electric Guitar (jazz)', acc_program=32, acc_name='Acoustic Bass (walking)',
                 acc_style='walking bass in quarters + low chord tones on 2 and 4', rhythm='jazz',
                 progressions=['jazz-251', 'jazz-turnaround', 'jazz-minor-251', 'jazz-blues'],
                 motifs=['jazz-enclosure', 'jazz-guide-tone', 'jazz-bebop'], default_progression='jazz-251', default_motif='jazz-enclosure'),
    'rock': dict(name='Rock', tonic=2, mode='major', bpm=116, swing=0.0, feel='straight eighths',
                 melody_program=27, melody_name='Electric Guitar (clean)', acc_program=27, acc_name='Electric Guitar (clean), strummed',
                 acc_style='strummed root-fifth on every beat', rhythm='rock',
                 progressions=['rock-power', 'rock-mixolydian', 'rock-anthem', 'rock-minor'],
                 motifs=['rock-riff', 'rock-pentatonic', 'rock-anthem'], default_progression='rock-mixolydian', default_motif='rock-riff'),
    'folk': dict(name='Folk', tonic=2, mode='major', bpm=92, swing=0.0, feel='straight, fingerpicked',
                 melody_program=24, melody_name='Acoustic Guitar (nylon)', acc_program=24, acc_name='Acoustic Guitar (nylon), fingerpicked with D/A drone',
                 acc_style='fingerpicked drone (D2/A2) and chord tones', rhythm='folk',
                 progressions=['folk-three-chord', 'folk-dorian', 'folk-mixolydian', 'folk-ballad'],
                 motifs=['folk-tune', 'folk-modal', 'folk-drone-rise'], default_progression='folk-three-chord', default_motif='folk-tune'),
    'rnb': dict(name='R&B/Soul', tonic=2, mode='major', bpm=84, swing=0.0, feel='laid-back straight eighths with light syncopation',
                melody_program=4, melody_name='Electric Piano 1', acc_program=4, acc_name='Electric Piano 1, 7th-chord voicings',
                acc_style='electric-piano 7th chords on 1 and the and-of-2, bass roots', rhythm='rnb',
                progressions=['rnb-soul-turnaround', 'rnb-251', 'rnb-gospel', 'rnb-minor-soul'],
                motifs=['rnb-riff', 'rnb-gospel-climb', 'rnb-melisma'], default_progression='rnb-soul-turnaround', default_motif='rnb-riff'),
}
GENRE_ALIASES = {'r&b': 'rnb', 'rnb/soul': 'rnb', 'soul': 'rnb', 'r&b/soul': 'rnb', 'rhythm and blues': 'rnb',
                 'classic': 'classical', 'rock and roll': 'rock', 'rock & roll': 'rock'}

VIBES = {
    'happy':      dict(name='happy / upbeat', mode='major', tempo=1.12, register=+2, contour=0.0, density='busy', dyn=+6, leap=0.3, prefer_minor=False),
    'upbeat':     dict(name='upbeat', mode='major', tempo=1.15, register=+2, contour=+0.5, density='busy', dyn=+6, leap=0.3, prefer_minor=False),
    'sad':        dict(name='sad / somber', mode='minor', tempo=0.85, register=-2, contour=-0.5, density='sparse', dyn=-8, leap=-0.2, prefer_minor=True),
    'somber':     dict(name='somber', mode='minor', tempo=0.85, register=-2, contour=-0.5, density='sparse', dyn=-8, leap=-0.2, prefer_minor=True),
    'tense':      dict(name='tense', mode='minor', tempo=1.0, register=-1, contour=0.0, density='normal', dyn=+2, leap=0.0, prefer_minor=True, chromatic_ok=True),
    'dark':       dict(name='dark', mode='minor', tempo=0.92, register=-3, contour=-0.3, density='normal', dyn=+0, leap=0.0, prefer_minor=True, chromatic_ok=True),
    'dreamy':     dict(name='dreamy', mode=None, tempo=0.85, register=+1, contour=0.0, density='sparse', dyn=-6, leap=-0.1, prefer_minor=False),
    'calm':       dict(name='calm', mode=None, tempo=0.88, register=0, contour=0.0, density='sparse', dyn=-6, leap=-0.2, prefer_minor=False),
    'triumphant': dict(name='triumphant', mode='major', tempo=1.05, register=+3, contour=+0.8, density='normal', dyn=+10, leap=0.6, prefer_minor=False),
    'ascending':  dict(name='ascending', mode=None, tempo=1.0, register=0, contour=+1.0, density='normal', dyn=+2, leap=0.2, prefer_minor=False),
    'descending': dict(name='descending', mode=None, tempo=0.95, register=0, contour=-1.0, density='normal', dyn=-2, leap=0.0, prefer_minor=False),
    'neutral':    dict(name='neutral', mode=None, tempo=1.0, register=0, contour=0.0, density='normal', dyn=0, leap=0.0, prefer_minor=False),
}
VIBE_ALIASES = {'melancholy': 'sad', 'melancholic': 'sad', 'sombre': 'somber', 'bright': 'happy', 'joyful': 'happy',
                'energetic': 'upbeat', 'peaceful': 'calm', 'epic': 'triumphant', 'rising': 'ascending', 'falling': 'descending',
                'mysterious': 'dark'}


def norm_genre(g):
    if g is None:
        return None
    k = g.strip().lower()
    k = GENRE_ALIASES.get(k, k)
    if k not in GENRES:
        raise SystemExit('unknown genre %r; choose from: %s' % (g, ', '.join(GENRES)))
    return k


def norm_vibe(v):
    if v is None:
        return 'neutral'
    k = v.strip().lower()
    k = VIBE_ALIASES.get(k, k)
    if k not in VIBES:
        raise SystemExit('unknown vibe %r; choose from: %s' % (v, ', '.join(VIBES)))
    return k


def prog_is_minor(pid):
    return PROGRESSIONS[pid]['mode'] in ('minor', 'harmonic minor', 'dorian')


def choose_progression(genre, vibe, progression=None):
    g = GENRES[genre]
    if progression:
        p = progression.strip().lower()
        if p in PROGRESSIONS:
            return p
        for pid, pd in PROGRESSIONS.items():
            if pd['name'].lower() == p or pd['name'].lower().split(': ', 1)[-1] == p:
                return pid
        raise SystemExit('unknown progression %r; use --list-presets %s' % (progression, genre))
    v = VIBES[vibe]
    cands = g['progressions']
    if v['prefer_minor']:
        minor = [p for p in cands if prog_is_minor(p)]
        if minor:
            return minor[0]
    elif v['mode'] == 'major':
        major = [p for p in cands if not prog_is_minor(p)]
        if major:
            return g['default_progression'] if g['default_progression'] in major else major[0]
    return g['default_progression']


def resolve_motif(genre, motif=None):
    g = GENRES[genre]
    if motif is None:
        return g['default_motif']
    m = motif.strip().lower()
    if m in ('none', 'off'):
        return None
    if m in MOTIFS:
        return m
    if m.isdigit() and 1 <= int(m) <= len(g['motifs']):
        return g['motifs'][int(m) - 1]
    for mid, md in MOTIFS.items():
        if md['name'].lower() == m:
            return mid
    raise SystemExit('unknown motif %r; use --list-presets %s' % (motif, genre))


# ============================================================================= rhythm
# halves: 16 eighth-units; straight/busy/shuffle halves have 16 notes, sparse halves 12 notes.
# every half ends on a held quarter (half-phrase / phrase-end hold)
HALVES = {
    'straight': [
        [1, 1, 1.5, 0.5, 1, 1, 0.5, 0.5, 1, 1, 1, 1, 1, 1, 1, 2],
        [1, 1.5, 0.5, 1, 1, 1, 1, 1.5, 0.5, 1, 0.5, 0.5, 1, 1, 1, 2],
        [1, 1, 1, 1, 1.5, 0.5, 1, 1, 1, 0.5, 0.5, 1, 1, 1.5, 0.5, 2],
        [1.5, 0.5, 1, 1, 1, 1, 1, 1, 0.5, 0.5, 1, 1, 1.5, 0.5, 1, 2],
    ],
    'busy': [
        [1, 0.5, 0.5, 1, 1, 1.5, 0.5, 1, 0.5, 0.5, 1, 1, 1, 1, 2, 2],
        [0.5, 0.5, 1, 1, 1, 1, 0.5, 0.5, 1.5, 0.5, 1, 1, 1, 1, 2, 2],
        [1, 1, 0.5, 0.5, 0.5, 0.5, 1, 1, 1, 1.5, 0.5, 1, 1, 1, 2, 2],
    ],
    'sparse': [
        [1, 1, 1, 1, 2, 1, 1, 1, 2, 1, 2, 2],
        [2, 1, 1, 1, 1, 1, 1, 1, 2, 1, 2, 2],
        [1, 1, 2, 1, 1, 1, 1, 2, 1, 1, 2, 2],
    ],
    'shuffle': [   # swung pairs written as 2/3 + 1/3 of an eighth (triplet feel), quarter notes, held endings
        [2/3, 1/3, 1, 1, 2/3, 1/3, 2, 1, 2/3, 1/3, 1, 1, 2, 1, 1, 2],
        [1, 2/3, 1/3, 1, 2/3, 1/3, 1, 2, 1, 2/3, 1/3, 1, 2/3, 1/3, 2, 3],
        [2/3, 1/3, 2, 1, 2/3, 1/3, 1, 1, 2/3, 1/3, 2, 1, 1, 1, 1, 2],
    ],
}


def rhythm_pool(genre, vibe):
    g = GENRES[genre]
    dens = VIBES[vibe]['density']
    if g['swing'] > 0:
        return HALVES['shuffle']
    if dens == 'busy':
        return HALVES['straight'][:2] + HALVES['busy']
    if dens == 'sparse':
        # note count is fixed by the cipher, so a sparse feel comes from tempo and articulation, not from fewer notes;
        # use the straight halves but prefer the ones without sixteenth pairs
        return [HALVES['straight'][0], HALVES['straight'][3], HALVES['straight'][1]]
    return HALVES['straight']


def plan_rhythm(n_notes, genre, vibe, rng):
    pool = rhythm_pool(genre, vibe)
    for h in pool:
        assert abs(sum(h) - 16) < 1e-9, h
    order = list(range(len(pool)))
    rng.shuffle(order)
    durs_e = []
    half_ends, phrase_ends = set(), set()
    k = 0
    while len(durs_e) < n_notes:
        h = pool[order[k % len(order)]]
        k += 1
        for q in h:
            if len(durs_e) >= n_notes:
                break
            durs_e.append(q)
        if k % 2 == 0:
            phrase_ends.add(len(durs_e) - 1)
        else:
            half_ends.add(len(durs_e) - 1)
    durs_e = durs_e[:n_notes]
    durs = [q / 2.0 for q in durs_e]
    durs[-1] = 4.0
    starts = []
    s = 0.0
    for q in durs:
        starts.append(s); s += q
    phrase_ends = {p for p in phrase_ends if p < n_notes - 1}
    half_ends = {p for p in half_ends if p < n_notes - 1}
    return durs, starts, half_ends, phrase_ends


# ============================================================================= harmony plan
def build_harmony(starts, prog_id):
    """Chord for each melody note (the chord sounding at its onset), and per-bar chord list."""
    prog = PROGRESSIONS[prog_id]['chords']
    total = starts[-1]
    n_bars = int(math.ceil((total + 1e-9) / 4.0))
    bar_chords = [prog[b % len(prog)] for b in range(n_bars)]
    tonic_chord = None
    for c in prog:
        if c.root == 0:
            tonic_chord = c; break
    if tonic_chord is None:
        tonic_chord = prog[0]
    bar_chords[-1] = tonic_chord
    note_chords = []
    for s in starts:
        b = min(n_bars - 1, int((s + 1e-6) // 4))
        note_chords.append(bar_chords[b])
    return bar_chords, note_chords, tonic_chord


def phrase_starts_of(starts):
    return [i for i, s in enumerate(starts) if abs(s % 16.0) < 1e-6]


# ============================================================================= composer
LO, HI = 55, 76          # G3 .. E5 ; accompaniment stays at or below D3 (50)


def shed_bit(x):
    f = 7 * x % 12
    return int(x > 0) if f in (0, 6) else int(f < 6)


def compose(n_notes, req, rng, genre, vibe, prog_id, motif_id, durs, starts, half_ends, phrase_ends):
    g = GENRES[genre]
    v = VIBES[vibe]
    tonic = g['tonic']
    pmode = PROGRESSIONS[prog_id]['mode']
    is_blues = bool(PROGRESSIONS[prog_id].get('blues'))
    scale_pcs = {(tonic + s) % 12 for s in SCALES[pmode]}
    if is_blues:
        scale_pcs |= {(tonic + s) % 12 for s in SCALES['minor pentatonic']} | {(tonic + s) % 12 for s in SCALES['major pentatonic']}
    blue_pc = (tonic + 6) % 12
    bar_chords, nchord, tonic_chord = build_harmony(starts, prog_id)
    P = list(range(LO, HI + 1))
    motif = MOTIFS[motif_id]['ivs'] if motif_id else None

    def is_strong(i):
        s = starts[i]
        return abs(s - round(s)) < 1e-6 and (int(round(s % 4.0)) % 2 == 0)

    def allowed(prev, ii):
        bit, mk = None, None
        if ii in req:
            bit, mk = req[ii][0], req[ii][1]
        out = []
        for m in P:
            x = m - prev
            if x == 0:
                continue
            if mk is not None and x % 12 != mk:
                continue
            if bit is not None and shed_bit(x) != bit:
                continue
            out.append(m)
        return out

    total_beats = starts[-1] + durs[-1]

    def centre(i):
        frac = (starts[i] % 16.0) / 16.0
        base = 64 + v['register']
        arc = 3.0 * math.sin(math.pi * frac)
        shape = v['contour'] * 7.0 * (frac - 0.5) + (0.4 * arc if abs(v['contour']) >= 0.5 else arc)
        drift = 0.0
        if abs(v['contour']) >= 1.0:
            drift = v['contour'] * 3.0 * (starts[i] / total_beats - 0.5) * 2
        return base + shape + drift

    first_allowed = [m for m in P if (m - tonic) % 12 in (0, 7, 4, 3) and 60 <= m <= 70]

    def viterbi(targets):
        cur = {(None, m): 0.0 for m in first_allowed}
        hist = {(None, m): [] for m in first_allowed}
        bps = []
        for i in range(1, n_notes):
            nxt, nhist, back = {}, {}, {}
            ch = nchord[i]
            ct = {(tonic + p) % 12 for p in ch.pcs}
            prev_ct = {(tonic + p) % 12 for p in nchord[i - 1].pcs}
            strong = is_strong(i)
            end_half = i in half_ends
            end_phrase = i in phrase_ends
            last = (i == n_notes - 1)
            cen = centre(i)
            tgt = targets.get(i)
            for (pp, p), s in cur.items():
                ivh = hist[(pp, p)]
                for m in allowed(p, i - 1):
                    x = m - p
                    ax = abs(x)
                    val = s
                    val += {1: 1.6, 2: 1.7, 3: 1.5, 4: 1.3, 5: 1.0 + v['leap'], 6: -0.8, 7: 0.7 + v['leap']}.get(
                        ax, (-0.4 * (ax - 7) - 0.6) if ax < 12 else (-3.0 - 0.3 * (ax - 12)))
                    pc = m % 12
                    in_scale = pc in scale_pcs
                    chord_tone = pc in ct
                    if chord_tone:
                        val += 1.0 + (1.4 if strong else 0.0) + (1.4 if (end_half or end_phrase) else 0.0)
                    elif in_scale:
                        val += 0.9 if not strong else -0.3
                        if not strong and ax <= 2:
                            val += 0.5
                    else:
                        val += -1.2 if v.get('chromatic_ok') else -2.4
                        if is_blues and pc == blue_pc and not strong:
                            val += 1.6
                    if p % 12 not in scale_pcs and p % 12 not in prev_ct:
                        val += 1.6 if (ax <= 2 and (in_scale or chord_tone)) else -0.8
                    if end_phrase:
                        tonic_triad = {(tonic + q) % 12 for q in tonic_chord.triad}
                        if pc in tonic_triad:
                            val += 0.8
                        if pc == tonic:
                            val += 0.8
                    if last:
                        val += 4.0 if pc == tonic else (-2.0 if pc not in ct else 0.0)
                    val -= 0.07 * abs(m - cen)
                    if m > HI - 2 or m < LO + 1:
                        val -= 0.6
                    if ivh:
                        li = ivh[-1]
                        if abs(li) >= 5 and (li > 0) != (x > 0) and ax <= 2:
                            val += 0.8
                        if abs(li) >= 7 and (li > 0) == (x > 0):
                            val -= 0.8
                        if li == -x:
                            val -= 1.6
                            if len(ivh) >= 2 and ivh[-2] == x:
                                val -= 1.2
                        elif (li > 0) == (x > 0) and abs(li) <= 4 and ax <= 4:
                            val += 0.35
                        if len(ivh) >= 3 and all((z > 0) == (ivh[-1] > 0) for z in ivh[-3:]) and (x > 0) == (ivh[-1] > 0):
                            val -= 0.7
                    if tgt is not None and x == tgt:
                        val += 1.5
                    key = (p, m)
                    if key not in nxt or val > nxt[key]:
                        nxt[key] = val
                        back[key] = (pp, p)
                        nhist[key] = (ivh + [x])[-4:]
            cur, hist = nxt, nhist
            bps.append(back)
        best = max(cur.items(), key=lambda kv: kv[1])
        k = best[0]
        notes = [k[1]]
        for back in reversed(bps):
            k = back[k]
            notes.append(k[1])
        notes.reverse()
        return notes, best[1]

    pstarts = phrase_starts_of(starts)
    notes1, s1 = viterbi({})
    ivs1 = [b - a for a, b in zip(notes1, notes1[1:])]
    targets = {}
    # motif: opens the piece and returns at the start of every other 4-bar phrase (8-bar period)
    if motif:
        for k, ps in enumerate(pstarts):
            if k % 2 == 0:
                for q, iv in enumerate(motif):
                    i = ps + 1 + q
                    if 1 <= i < n_notes:
                        targets[i] = iv
    # sequence: the other phrases copy the previous phrase's intervals (from pass 1), for up to 12 notes
    bounds = pstarts + [n_notes]
    for k in range(1, len(bounds) - 1):
        if motif and k % 2 == 0:
            continue
        a0, a1 = bounds[k], bounds[k + 1]
        b0 = bounds[k - 1]
        for off in range(0, min(a1 - a0, 12)):
            i = a0 + off
            j = b0 + off
            if 1 <= i < n_notes and 1 <= j < n_notes:
                targets.setdefault(i, ivs1[j - 1])
    notes2, s2 = viterbi(targets)
    info = dict(score1=s1, score2=s2, scale_pcs=scale_pcs, bar_chords=bar_chords, note_chords=nchord,
                tonic=tonic, tonic_chord=tonic_chord, scale_name=pmode, targets=targets, is_blues=is_blues)
    return notes2, info


# ============================================================================= accompaniment
def _bass_pitch(pc_abs, lo=36, hi=47):
    m = lo + ((pc_abs - lo) % 12)
    while m > hi:
        m -= 12
    return m


def _voicing(pcs_abs, lo=45, hi=50, exclude=()):
    out = []
    for pc in pcs_abs:
        for m in range(lo, hi + 1):
            if m % 12 == pc and m not in exclude:
                out.append(m)
    return sorted(set(out))


def make_accompaniment(notes, starts, durs, genre, info, rng):
    """Genre accompaniment that plays the actual progression.
    Every accompaniment onset coincides with a melody onset (snapped to the nearest melody onset within half a beat,
    otherwise skipped), and every accompaniment pitch is <= D3 (50), below the melody (>= G3, 55).
    Returns list of (beat, dur_beats, midi, velocity)."""
    g = GENRES[genre]
    tonic = info['tonic']
    bar_chords = info['bar_chords']
    swing = g['swing']
    total = starts[-1] + durs[-1]
    mel_onsets = sorted(starts)

    def snap(beat):
        best = min(mel_onsets, key=lambda s: abs(s - beat))
        return best if abs(best - beat) <= 0.5 + 1e-6 else None

    def offbeat(b0, beat_in_bar):
        # position of the swung "and" after a beat
        if swing:
            return b0 + beat_in_bar + 2.0 * swing / (1.0 + swing) * 0 + (2.0 / 3.0)
        return b0 + beat_in_bar + 0.5

    events = []
    n_bars = len(bar_chords)
    style = g['rhythm']
    for bar in range(n_bars):
        b0 = bar * 4.0
        if b0 >= starts[-1] - 1e-6:
            break
        ch = bar_chords[bar]
        nxt = bar_chords[(bar + 1) % n_bars]
        root_pc = (tonic + ch.root) % 12
        fifth_pc = (root_pc + 7) % 12
        third_pcs = [(tonic + p) % 12 for p in ch.pcs]
        root = _bass_pitch(root_pc)
        fifth = _bass_pitch(fifth_pc, 36, 47)
        chord_pcs = third_pcs
        inner = _voicing(chord_pcs, 45, 50, exclude=(root,))
        plan = []   # (beat, [pitches], dur, vel)
        if style in ('pop',):
            plan.append((b0, [root], 2.0, 60))
            plan.append((b0 + 2.0, [fifth], 2.0, 52))
            if inner:
                plan.append((b0 + 1.0, inner[:3], 1.0, 44))
                plan.append((b0 + 3.0, inner[:3], 1.0, 42))
        elif style == 'classical':
            arp = [root] + inner[:2]
            seq = [0, 1, 2, 1, 0, 1, 2, 1]
            for k in range(8):
                p = arp[seq[k] % len(arp)]
                plan.append((b0 + 0.5 * k, [p], 0.5, 50 if k % 4 == 0 else 40))
        elif style == 'country':
            plan.append((b0, [root], 1.0, 62))
            plan.append((b0 + 2.0, [fifth], 1.0, 56))
            if inner:
                plan.append((b0 + 1.0, inner[:3], 1.0, 44))
                plan.append((b0 + 3.0, inner[:3], 1.0, 44))
        elif style == 'blues':
            sixth_pc = (root_pc + 9) % 12
            sixth = _bass_pitch(sixth_pc, 36, 47)
            pattern = [root, fifth, sixth, fifth]
            for k in range(4):
                plan.append((b0 + k, [pattern[k]], 2.0 / 3.0, 60))
                plan.append((offbeat(b0, k), [pattern[k] if k % 2 else fifth], 1.0 / 3.0, 46))
        elif style == 'jazz':
            # walking bass: root, chord tone, chord tone, approach note to next root
            walk = [root]
            ct = sorted({_bass_pitch(pc, 36, 47) for pc in chord_pcs})
            walk.append(ct[len(ct) // 2] if ct else fifth)
            walk.append(fifth if fifth != walk[-1] else root)
            target = _bass_pitch((tonic + nxt.root) % 12)
            approach = target + 1 if rng.random() < 0.5 else target - 1
            if approach > 47:
                approach -= 12
            if approach < 34:
                approach += 12
            walk.append(approach)
            for k in range(4):
                plan.append((b0 + k, [walk[k]], 1.0, 58))
            if inner and bar % 2 == 1:
                plan.append((offbeat(b0, 1), inner[:3], 0.5, 38))
        elif style == 'rock':
            for k in range(4):
                plan.append((b0 + k, [root, fifth if fifth != root else root + 7 if root + 7 <= 50 else root], 1.0, 60 if k % 2 == 0 else 52))
        elif style == 'folk':
            drone = 38 if root_pc != 2 or True else 38
            arp = [inner[0]] + inner[1:3] if inner else [fifth]
            plan.append((b0, [38], 2.0, 54))
            plan.append((b0 + 0.5, [arp[0]], 0.5, 38))
            plan.append((b0 + 1.0, [arp[-1]], 0.5, 40))
            plan.append((b0 + 2.0, [45 if root_pc != 9 else 50], 1.5, 48))
            plan.append((b0 + 2.5, [arp[0]], 0.5, 38))
            plan.append((b0 + 3.0, [arp[-1]], 0.5, 40))
            plan.append((b0 + 3.5, [arp[0]], 0.5, 36))
        elif style == 'rnb':
            plan.append((b0, [root], 2.0, 58))
            if inner:
                plan.append((b0, inner[:4], 1.5, 44))
                plan.append((b0 + 1.5, inner[:4], 1.0, 40))
                plan.append((b0 + 3.0, inner[:4], 1.0, 40))
            plan.append((b0 + 2.5, [fifth], 1.0, 46))
        for beat, ps, du, vel in plan:
            if beat >= starts[-1] - 1e-6:
                continue
            sb = snap(beat)
            if sb is None:
                continue
            for p in ps:
                p = int(p)
                while p > 50:
                    p -= 12
                events.append((sb, min(du, total - sb + 0.5), p, vel))
    # final tonic chord under the last melody note
    tc = info['tonic_chord']
    troot = _bass_pitch((tonic + tc.root) % 12)
    fin = [troot, _bass_pitch((tonic + tc.root + 7) % 12, 40, 50)]
    inner = _voicing([(tonic + p) % 12 for p in tc.triad], 45, 50, exclude=tuple(fin))
    if inner:
        fin.append(inner[0])
    for p in sorted(set(fin)):
        events.append((starts[-1], durs[-1] + 1.0, int(p), 54))
    seen = set(); out = []
    for e in sorted(events):
        k = (round(e[0] * 12), e[2])
        if k in seen:
            continue
        seen.add(k); out.append(e)
    return out


def melody_velocities(notes, starts, durs, phrase_ends, half_ends, vibe):
    v = VIBES[vibe]
    out = []
    for i, s in enumerate(starts):
        vel = 82 + v['dyn']
        b = s % 4.0
        if abs(s - round(s)) < 1e-6 and int(round(b)) % 2 == 0:
            vel += 7
        elif abs(s - round(s)) > 1e-6:
            vel -= 5
        frac = (s % 16.0) / 16.0
        vel += int(round(5 * math.sin(math.pi * frac)))
        if i in phrase_ends:
            vel -= 4
        out.append(int(max(35, min(120, vel))))
    return out


# ============================================================================= analysis metrics
def metrics(notes, starts, durs, info, targets=None):
    tonic = info['tonic']
    scale = set(info['scale_pcs'])
    ct_sets = [{(tonic + p) % 12 for p in c.pcs} for c in info['note_chords']]
    blue = (tonic + 6) % 12
    in_scale = 0
    in_scale_or_chord = 0
    for i, m in enumerate(notes):
        if m % 12 in scale:
            in_scale += 1
        if m % 12 in scale or m % 12 in ct_sets[i]:
            in_scale_or_chord += 1
    strong = [i for i, s in enumerate(starts) if abs(s - round(s)) < 1e-6 and int(round(s % 4.0)) % 2 == 0]
    strong_ct = sum(1 for i in strong if notes[i] % 12 in ct_sets[i])
    all_ct = sum(1 for i, m in enumerate(notes) if m % 12 in ct_sets[i])
    weak = [i for i in range(len(notes)) if i not in set(strong)]
    ivs = [b - a for a, b in zip(notes, notes[1:])]
    chrom = [i for i, m in enumerate(notes) if m % 12 not in scale and m % 12 not in ct_sets[i]]
    blue_notes = sum(1 for i in chrom if info.get('is_blues') and notes[i] % 12 == blue)
    leaps = [abs(x) for x in ivs]
    step = sum(1 for x in leaps if x <= 2)
    motif_hits = None
    if targets:
        motif_hits = (sum(1 for i, t in targets.items() if i < len(notes) and notes[i] - notes[i - 1] == t), len(targets))
    res = {
        'notes': len(notes),
        'pct_in_scale': 100.0 * in_scale / len(notes),
        'pct_in_scale_or_chord': 100.0 * in_scale_or_chord / len(notes),
        'strong_beat_notes': len(strong),
        'pct_chord_tone_strong_beats': 100.0 * strong_ct / max(1, len(strong)),
        'pct_chord_tone_all': 100.0 * all_ct / len(notes),
        'max_leap': max(leaps),
        'pct_steps': 100.0 * step / len(leaps),
        'chromatic_notes': len(chrom),
        'blue_notes_among_chromatic': blue_notes,
        'immediate_reversals': sum(1 for k in range(len(ivs) - 1) if ivs[k] == -ivs[k + 1]),
        'range': (min(notes), max(notes)),
        'final_note': notes[-1],
        'motif_or_sequence_targets_hit': motif_hits,
    }
    return res


# ============================================================================= listing, suggestion, CLI
def list_genres():
    print('Genres (use --genre NAME):')
    for gid, g in GENRES.items():
        print('  %-10s %-10s default %d BPM, %s, melody: %s, accompaniment: %s' % (
            gid, g['name'], g['bpm'], g['feel'], g['melody_name'], g['acc_name']))
    print('\nVibes (use --vibe NAME):')
    for vid, v in VIBES.items():
        print('  %-11s %-16s tempo x%.2f, register %+d, contour %+.1f, density %s, dynamics %+d' % (
            vid, v['name'], v['tempo'], v['register'], v['contour'], v['density'], v['dyn']))
    print('  aliases: ' + ', '.join('%s=%s' % kv for kv in VIBE_ALIASES.items()))
    print('\nUse --list-presets <genre> to see progressions and motifs.')


def chord_names(pid, tonic=2):
    out = []
    for c in PROGRESSIONS[pid]['chords']:
        nm = NOTE_NAMES[(tonic + c.root) % 12]
        q = c.quality
        out.append(nm + {'': '', 'm': 'm', '7': '7', 'm7': 'm7', 'maj7': 'maj7', 'dim': 'dim', 'm7b5': 'm7b5'}[q] + ' (%s)' % c.label)
    return ' | '.join(out)


def list_presets(genre):
    gid = norm_genre(genre)
    g = GENRES[gid]
    print('%s presets' % g['name'])
    print('  default tempo: %d BPM (quarter note); feel: %s' % (g['bpm'], g['feel']))
    print('  default mode: D %s; scale tones: %s' % (g['mode'], ' '.join(NOTE_NAMES[(2 + s) % 12] for s in SCALES[g['mode']])))
    print('  melody instrument: GM %d %s' % (g['melody_program'], g['melody_name']))
    print('  accompaniment: GM %d %s; style: %s' % (g['acc_program'], g['acc_name'], g['acc_style']))
    print('  progressions (--progression ID), chords in D:')
    for pid in g['progressions']:
        pd = PROGRESSIONS[pid]
        print('    %-22s %-52s mode %-14s %s%s' % (pid, pd['name'], pd['mode'], chord_names(pid),
                                               '  [default]' if pid == g['default_progression'] else ''))
    print('  motifs (--motif ID or number), signed semitone intervals:')
    for k, mid in enumerate(g['motifs']):
        md = MOTIFS[mid]
        print('    %d  %-20s %-48s %s%s' % (k + 1, mid, md['name'], ' '.join('%+d' % x for x in md['ivs']),
                                         '  [default]' if mid == g['default_motif'] else ''))


def _suggest_one(args):
    req, n_notes, seed, gid, vid, pid = args
    rng = random.Random(seed)
    durs, starts, he, pe = plan_rhythm(n_notes, gid, vid, random.Random(seed))
    mid = resolve_motif(gid)
    notes, info = compose(n_notes, req, rng, gid, vid, pid, mid, durs, starts, he, pe)
    m = metrics(notes, starts, durs, info, info['targets'])
    forced_idx = [i + 1 for i in range(n_notes - 1) if i in req and (req[i][0] is not None or req[i][1] is not None)]
    tonic = info['tonic']
    f_ct = f_sc = f_ch = 0
    for i in forced_idx:
        pc = notes[i] % 12
        ct = {(tonic + p) % 12 for p in info['note_chords'][i].pcs}
        if pc in ct:
            f_ct += 1
        if pc in info['scale_pcs']:
            f_sc += 1
        if pc not in info['scale_pcs'] and pc not in ct:
            f_ch += 1
    nf = max(1, len(forced_idx))
    score = (0.35 * m['pct_in_scale'] + 0.35 * m['pct_chord_tone_strong_beats'] + 0.15 * m['pct_steps']
             + 0.15 * 100.0 * f_ct / nf - 1.5 * max(0, m['max_leap'] - 7) - 0.5 * m['immediate_reversals'])
    return dict(genre=gid, vibe=vid, progression=pid, motif=mid, score=score, m=m,
                forced=len(forced_idx), forced_chord_tone=100.0 * f_ct / nf,
                forced_in_scale=100.0 * f_sc / nf, forced_chromatic=f_ch)


def suggest(req, n_notes, seed=3301, top=12, genres=None, vibes=None, jobs=None):
    """Compose every genre x vibe x progression combination for this message and measure how well the forced
    intervals fit its harmony and scale. The decoder is not involved: every candidate satisfies the same bits."""
    genres = genres or list(GENRES)
    vibes = vibes or ['happy', 'sad', 'tense', 'dreamy', 'triumphant', 'ascending', 'descending', 'neutral']
    jobs_list = [(req, n_notes, seed, gid, vid, pid) for gid in genres for vid in vibes for pid in GENRES[gid]['progressions']]
    jobs = jobs or min(8, os.cpu_count() or 1)
    if jobs > 1 and len(jobs_list) > 1:
        import multiprocessing as mp
        with mp.get_context('fork').Pool(jobs) as pool:
            rows = pool.map(_suggest_one, jobs_list)
    else:
        rows = [_suggest_one(j) for j in jobs_list]
    rows.sort(key=lambda r: (-r['score'], r['genre'], r['vibe'], r['progression']))
    return rows


def print_suggestions(rows, message, top=12, show_all=False):
    print('Message-aware suggestions for %r: %d combinations composed (genre x vibe x progression).' % (message, len(rows)))
    print('forced = notes reached through an interval whose bit or marker rune is fixed by the message/layout.')
    print('score = 0.35*%%in scale + 0.35*%%chord tones on strong beats + 0.15*%%steps + 0.15*%%forced notes on chord tones'
          ' - penalties for leaps over a fifth and immediate reversals.')
    hdr = '%-4s %-10s %-11s %-22s %-20s %6s %8s %8s %8s %8s %7s %6s %8s' % (
        'rank', 'genre', 'vibe', 'progression', 'motif', 'score', 'inscale%', 'strongCT%', 'forced', 'f.chord%', 'f.scl%', 'f.chr', 'maxleap')
    print(hdr)
    sel = rows if show_all else rows[:top]
    for k, r in enumerate(sel):
        m = r['m']
        print('%-4d %-10s %-11s %-22s %-20s %6.2f %8.1f %8.1f %8d %8.1f %7.1f %6d %8d' % (
            k + 1, GENRES[r['genre']]['name'], r['vibe'], r['progression'], r['motif'] or '-', r['score'],
            m['pct_in_scale'], m['pct_chord_tone_strong_beats'], r['forced'], r['forced_chord_tone'],
            r['forced_in_scale'], r['forced_chromatic'], m['max_leap']))
    print('\nBest per genre:')
    seen = set()
    for r in rows:
        if r['genre'] in seen:
            continue
        seen.add(r['genre'])
        print('  %-10s vibe %-11s progression %-22s motif %-20s score %.2f   -> --genre %s --vibe %s --progression %s' % (
            GENRES[r['genre']]['name'], r['vibe'], r['progression'], r['motif'] or '-', r['score'], r['genre'], r['vibe'], r['progression']))


def key_signature(tonic, mode):
    """LilyPond key name for the key signature (minor signature for minor-type modes)."""
    names = ['c', 'cis', 'd', 'ees', 'e', 'f', 'fis', 'g', 'aes', 'a', 'bes', 'b']
    minorish = mode in ('minor', 'harmonic minor', 'dorian')
    if mode == 'dorian':
        # dorian on D has the key signature of C major (no accidentals)
        rel = (tonic + 10) % 12
        return names[rel], '\\major'
    if minorish:
        return names[tonic], '\\minor'
    return names[tonic], '\\major'


def genre_main(a, embed):
    import csv, os, shutil, subprocess, tempfile
    import shed_common as sc
    import shed_song as ss
    se = embed
    if a.list_genres:
        list_genres(); return
    if a.list_presets:
        list_presets(a.list_presets); return
    rng = random.Random(a.seed)
    # ---- requirements, identical to the other styles
    S = se.INTRO - 1
    D0 = S
    R0 = D0 + se.DATA + se.PRE
    total_intervals = R0 + se.LAYERS + 3
    req = {}
    if a.decoy:
        desc = 'decoy control: ONION markers kept, random bits, no message'
        data_bits = [rng.randint(0, 1) for _ in range(se.DATA)]
    elif a.mode == 'ascii':
        desc = '8-bit mode, message %r' % a.message
        data_bits = se.ascii_bits(a.message)
    else:
        desc = 'Base32 80-bit mode, id %r' % a.message.lower()
        data_bits = [None] * se.DATA
    for q in range(se.DATA):
        req[D0 + q] = (data_bits[q], None, 'data8' if data_bits[q] is not None else 'free', '', q // 8, q % 8)
    b32 = None
    if a.mode == 'base32' and not a.decoy:
        b32, rows = se.base32_layers(a.message, rng)
    for off in range(-se.PRE, se.LAYERS):
        i = R0 + off
        mk = se.MARKER_AT.get(off)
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

    if a.suggest:
        gl = [norm_genre(x) for x in a.suggest_genres.split(',')] if a.suggest_genres else None
        vl = [norm_vibe(x) for x in a.suggest_vibes.split(',')] if a.suggest_vibes else None
        rows = suggest(req, n_notes, seed=a.seed, top=a.top, genres=gl, vibes=vl)
        print('mode:', desc)
        print_suggestions(rows, a.message, top=a.top, show_all=a.suggest_all)
        return

    genre = norm_genre(a.genre) if a.genre else 'pop'
    vibe = norm_vibe(a.vibe)
    pid = choose_progression(genre, vibe, a.progression)
    if PROGRESSIONS[pid]['genre'] != genre and a.progression:
        print('note: progression %s belongs to %s' % (pid, PROGRESSIONS[pid]['genre']))
    motif = resolve_motif(genre, a.motif)
    g = GENRES[genre]
    prefix = a.out or a.prefix or ('demo_%s_%s' % (genre, vibe))
    base = os.path.join(a.outdir, prefix)

    durs, starts, half_ends, phrase_ends = plan_rhythm(n_notes, genre, vibe, random.Random(a.seed))
    notes, info = compose(n_notes, req, rng, genre, vibe, pid, motif, durs, starts, half_ends, phrase_ends)
    d = sc.intervals(notes)
    anchors = [R0 + 512 - 128 * k for k in range(5)]
    bpm = a.bpm if a.bpm != 120.0 else round(g['bpm'] * VIBES[vibe]['tempo'])
    vel = melody_velocities(notes, starts, durs, phrase_ends, half_ends, vibe)
    acc = make_accompaniment(notes, starts, durs, genre, info, random.Random(a.seed + 1))
    total_beats = starts[-1] + durs[-1]
    tmap = ss.tempo_map(total_beats, rng, bpm)
    mel_prog = a.melody_program if a.melody_program != 24 else g['melody_program']
    ss.write_song_midi(base + '.mid', notes, starts, durs, vel, acc, tmap, program=mel_prog, acc_program=g['acc_program'])
    mel_mid = base + '_melody_only.mid'
    ss.write_song_midi(mel_mid, notes, starts, durs, vel, [], tmap, program=mel_prog)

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
                    'duration_beats', 'velocity', 'chord', 'strong_beat'])
        for i, m in enumerate(notes):
            row = [i, '%.4f' % times[i], '%.3f' % starts[i], m, sc.note_name(m), m % 12]
            if i < len(d):
                x = d[i]
                if i in req:
                    _, mk, role, lay, gg, p = req[i]
                else:
                    role, lay, gg, p = ('intro' if i < D0 else ('pre' if i < R0 else 'post')), '', '', ''
                row += [i, x, x % 12, sc.RUNES[x % 12], 7 * x % 12, sc.shed_bit(x), role, lay, gg, p]
            else:
                row += ['', '', '', '', '', '', 'end', '', '', '']
            strong = abs(starts[i] - round(starts[i])) < 1e-6 and int(round(starts[i] % 4.0)) % 2 == 0
            row += ['%.3f' % durs[i], vel[i], info['note_chords'][i].label, int(strong)]
            w.writerow(row)
    with open(base + '_accompaniment.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['beat', 'time_s', 'duration_beats', 'midi', 'name', 'velocity'])
        for beat, du, m, v in acc:
            w.writerow(['%.3f' % beat, '%.4f' % beat_to_sec(beat), '%.3f' % du, m, sc.note_name(m), v])

    # audio: MP3 only. FluidSynth writes a temporary WAV which is converted and deleted immediately.
    sf2 = ss.find_soundfont()
    if sf2 and shutil.which('fluidsynth') and shutil.which('ffmpeg'):
        for src, tag in ((mel_mid, '_melody'), (base + '.mid', '_full')):
            fd, tmp = tempfile.mkstemp(suffix='.wav', prefix='shed_genre_'); os.close(fd)
            try:
                ss.render_fluidsynth(src, tmp, sf2)
                finish_to_mp3(tmp, base + tag + '.mp3')
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        os.remove(mel_mid)
        print('soundfont:', sf2)
    else:
        print('fluidsynth, soundfont or ffmpeg not found; audio not rendered')
        if os.path.exists(mel_mid):
            os.remove(mel_mid)
    subtitle = '%s, %s, vibe %s, %s' % (desc, g['name'], VIBES[vibe]['name'], PROGRESSIONS[pid]['name'])
    if not a.no_score and shutil.which('lilypond'):
        write_genre_score(base, notes, durs, req, acc, bpm, subtitle, info, se)

    mt = metrics(notes, starts, durs, info, info['targets'])
    print('mode:', desc)
    print('genre: %s | vibe: %s | progression: %s | motif: %s' % (
        g['name'], VIBES[vibe]['name'], PROGRESSIONS[pid]['name'], MOTIFS[motif]['name'] if motif else 'none'))
    print('tempo: %d BPM (quarter note), %s; key: D %s' % (bpm, g['feel'], info['scale_name']))
    print('instruments: melody GM %d %s; accompaniment GM %d %s' % (mel_prog, g['melody_name'], g['acc_program'], g['acc_name']))
    print('notes:', len(notes), ' intervals:', len(d), ' accompaniment events:', len(acc),
          ' duration beats: %.1f' % total_beats)
    print('markers (time order) at intervals %s -> runes %s' % ([R0 + o for o in se.MARKER_AT],
                                                               [sc.RUNES[d[R0 + o] % 12] for o in MARKER_AT_SAFE(se)]))
    print('backward-ONION anchors (top first): %s -> runes %s' % (anchors, [sc.RUNES[d[x] % 12] for x in anchors]))
    print('composer scores: pass1 %.1f pass2 %.1f' % (info['score1'], info['score2']))
    print('metrics: ' + '  '.join('%s=%s' % (k, ('%.1f' % v if isinstance(v, float) else v)) for k, v in mt.items()))
    print('MIDI pitches:', ' '.join(map(str, notes)))
    for ext in ['.mid', '_notes.csv', '_accompaniment.csv', '_melody.mp3', '_full.mp3', '.ly', '.pdf']:
        if os.path.exists(base + ext):
            print('wrote', base + ext, os.path.getsize(base + ext), 'bytes')


def MARKER_AT_SAFE(se):
    return sorted(se.MARKER_AT)


def finish_to_mp3(wav_in, mp3_out):
    """Widen stereo slightly, normalize to about -1 dBFS peak, trim the silent tail, encode 256 kbps MP3."""
    import soundfile as sf
    import subprocess
    y, sr = sf.read(wav_in, dtype='float32', always_2d=True)
    # 0.6 s of leading silence, so the first note has a detectable onset (as in the earlier test files)
    y = np.concatenate([np.zeros((int(0.6 * sr), y.shape[1]), dtype='float32'), y])
    if y.shape[1] == 2:
        mid = (y[:, 0] + y[:, 1]) / 2.0
        side = (y[:, 0] - y[:, 1]) / 2.0 * 2.0
        y = np.stack([mid + side, mid - side], axis=1)
    peak = float(np.abs(y).max()) or 1.0
    y = y * (0.89 / peak)
    env = np.abs(y).max(axis=1)
    nz = np.where(env > 0.002)[0]
    if len(nz):
        y = y[:min(len(y), nz[-1] + int(2.5 * sr))]
    fd, tmp2 = tempfile.mkstemp(suffix='.wav', prefix='shed_genre_fin_'); os.close(fd)
    try:
        sf.write(tmp2, y, sr, subtype='PCM_16')
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', tmp2, '-c:a', 'libmp3lame', '-b:a', '256k', mp3_out], check=True)
    finally:
        if os.path.exists(tmp2):
            os.remove(tmp2)
    return len(y) / sr


def write_genre_score(base, notes, durs, req, acc, bpm, desc, info, se):
    import subprocess
    import shed_common as sc
    LY = ['c', 'cis', 'd', 'dis', 'e', 'f', 'fis', 'g', 'gis', 'a', 'ais', 'b']

    def ly_pitch(m):
        n = LY[m % 12]
        o = m // 12 - 1
        return n + ("'" * (o - 3) if o >= 3 else ',' * (3 - o))

    def ly_dur(q):
        q = round(q * 6) / 6
        table = [(4.0, '1'), (3.0, '2.'), (2.0, '2'), (1.5, '4.'), (4 / 3, '4*2/3'), (1.0, '4'), (0.75, '8.'),
                 (2 / 3, '8*2/3'), (0.5, '8'), (1 / 3, '8*1/3'), (0.25, '16')]
        for v, t in table:
            if abs(q - v) < 0.02:
                return t
        return '8'

    mel = []
    for i, (m, q) in enumerate(zip(notes, durs)):
        tok = ly_pitch(m) + ly_dur(q)
        if i in req and req[i][1] is not None:
            tok += r'^\markup \bold "%s"' % sc.RUNES[req[i][1]]
        mel.append(tok)
    # accompaniment: quantize onsets to the eighth grid for notation
    total = sum(durs)
    by = {}
    for beat, du, m, v in acc:
        by.setdefault(round(beat * 2) / 2, []).append(m)
    accly = []
    b = 0.0
    keys = sorted(by)
    while b < total - 1e-6:
        if b in by:
            nxt = min([x for x in keys if x > b + 1e-6] + [total])
            ps = sorted(set(by[b]))
            head = '<%s>' % ' '.join(ly_pitch(p) for p in ps) if len(ps) > 1 else ly_pitch(ps[0])
            accly.append(head + ly_dur(min(nxt - b, 4.0)))
            b = b + min(nxt - b, 4.0) if nxt - b > 4.0 else nxt
        else:
            nxt = min([x for x in keys if x > b + 1e-6] + [total])
            step = min(1.0, nxt - b)
            accly.append('r' + ly_dur(step))
            b += step
    kn, km = key_signature(info['tonic'], info['scale_name'])
    bs = chr(92)
    km = km.replace('\\\\', bs)
    ly = (bs + 'version "2.24.0"\n' + bs + 'header { title = "Shed Cipher genre demo" subtitle = "%s" tagline = ##f }\n'
          + bs + 'score {\n  <<\n    ' + bs + 'new Staff {\n'
          + '      ' + bs + 'clef "treble_8" ' + bs + 'key %s %s ' + bs + 'time 4/4 ' + bs + 'tempo 4 = %d\n      %s\n      ' + bs + 'bar "|."\n    }\n'
          + '    ' + bs + 'new Staff {\n'
          + '      ' + bs + 'clef "treble_8" ' + bs + 'key %s %s ' + bs + 'time 4/4\n      %s\n      ' + bs + 'bar "|."\n    }\n  >>\n  ' + bs + 'layout { }\n}\n'
          ) % (desc.replace('"', "'"), kn, km, int(bpm), ' '.join(mel), kn, km, ' '.join(accly))
    open(base + '.ly', 'w').write(ly)
    subprocess.run(['lilypond', '-s', '-dno-point-and-click', '-o', base, base + '.ly'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
