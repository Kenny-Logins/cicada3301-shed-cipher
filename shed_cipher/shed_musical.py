"""
Musical composer for the Shed Cipher kit (--style musical).

The cipher only constrains, for some intervals, the bit (bit rule) and/or the marker rune (interval mod 12).
Everything else is free. This module chooses the free melody notes with a Viterbi search over pitches that
maximises a musicality score:
  - D natural minor (D E F G A Bb C) preferred; chromatic notes only when a constraint forces them, and then
    resolved by step
  - stepwise motion and small leaps preferred; leaps larger than a fifth penalised; large leaps resolved by step
    in the opposite direction; no long runs in one direction
  - chord tones of the current harmony rewarded (harmony plan in D minor, one chord per bar)
  - 4-bar phrases (two 2-bar halves): phrase/half-phrase endings prefer chord tones and longer notes,
    phrase endings prefer D, A or F; contour arc (rise through the first half of a phrase, settle in the second)
  - motivic repetition: the interval pattern (interval mod 12) of the previous 2-bar half is rewarded when reused,
    and a transposed repeat of the opening half-phrase is rewarded at the recapitulation
  - register kept inside a comfortable guitar range, pulled gently toward a phrase-dependent centre
Rhythm is planned on a fixed 4/4 grid of eighth-note slots (120 slots per 4-bar phrase -> 15 notes per phrase,
the last note of each 2-bar half held), with a second eighth-note pattern inside phrases.
"""
import math
import numpy as np

DMIN = {2, 4, 5, 7, 9, 10, 0}          # D E F G A Bb C
LO, HI = 52, 76                        # E3 .. E5 melody range

# harmony plan: one chord per bar, 4-bar phrases; (name, pitch classes, bass midi)
CHORDS = {
    'Dm': ({2, 5, 9}, 38),
    'Bb': ({10, 2, 5}, 46),
    'Gm': ({7, 10, 2}, 43),
    'C':  ({0, 4, 7}, 48),
    'A':  ({9, 1, 4}, 45),
    'F':  ({5, 9, 0}, 41),
    'Am': ({9, 0, 4}, 45),
}
PROGRESSIONS = [
    ['Dm', 'Bb', 'Gm', 'A'],
    ['Dm', 'C', 'Bb', 'A'],
    ['Gm', 'Dm', 'Bb', 'A'],
    ['Bb', 'C', 'Dm', 'A'],
    ['Dm', 'F', 'C', 'A'],
    ['Dm', 'Bb', 'A', 'Dm'],
]


def plan_rhythm(n_notes, rng):
    """Return durations in beats (quarter = 1) for n_notes melody notes on a 4/4 grid.
    Phrase = 16 beats = 32 eighth slots. Pattern per phrase (in eighths), 15 notes:
      half 1: 1 1 1 1 1 1 2      (7 notes, 8 eighths)
      half 2: 1 1 2 1 1 1 1 4?  -> use 1 1 1 1 1 1 2 + ... designed below
    Variants alternate."""
    # durations in eighth-note units (0.5 = sixteenth); each phrase = 32 eighths = 4 bars of 4/4;
    # halves split at 16 eighths. Mostly eighths, dotted-eighth + sixteenth figures, some quarters,
    # quarter holds at half-phrase ends and phrase ends.
    E, S, DE, Q = 1, 0.5, 1.5, 2
    # each half = 16 eighths and 16 notes, ending on a held quarter note (phrase-end / half-phrase hold);
    # the other 15 notes share 14 eighths: mostly eighths, with dotted-eighth + sixteenth figures and
    # sixteenth pairs, so the holds do not lengthen the piece.
    halves_pool = [
        [1, 1, 1.5, 0.5, 1, 1, 0.5, 0.5, 1, 1, 1, 1, 1, 1, 1, 2],
        [1, 1.5, 0.5, 1, 1, 1, 1, 1.5, 0.5, 1, 0.5, 0.5, 1, 1, 1, 2],
        [1, 1, 1, 1, 1.5, 0.5, 1, 1, 1, 0.5, 0.5, 1, 1, 1.5, 0.5, 2],
        [1.5, 0.5, 1, 1, 1, 1, 1, 1, 0.5, 0.5, 1, 1, 1.5, 0.5, 1, 2],
        [1, 1, 1, 0.5, 0.5, 1, 1.5, 0.5, 1, 1, 1, 1, 1, 1.5, 0.5, 2],
        [1, 1, 1.5, 0.5, 0.5, 0.5, 1, 1, 1, 1, 1, 1.5, 0.5, 1, 1, 2],
    ]
    for h in halves_pool:
        assert sum(h) == 16 and len(h) == 16, h
    order = list(range(len(halves_pool)))
    rng.shuffle(order)
    phrase_variants = [halves_pool[order[(2 * k) % len(order)]] + halves_pool[order[(2 * k + 1) % len(order)]]
                       for k in range(len(order))]
    for v in phrase_variants:
        assert sum(v) == 32, v
    durs = []          # eighth units
    phrase_starts = []
    half_ends = set()
    phrase_ends = set()
    # intro: upbeat of 4 eighths? keep simple: start with a phrase boundary
    vi = 0
    while len(durs) < n_notes:
        v = phrase_variants[vi % len(phrase_variants)]
        vi += 1
        phrase_starts.append(len(durs))
        acc = 0
        for q in v:
            if len(durs) >= n_notes:
                break
            durs.append(q)
            acc += q
            if acc == 16:
                half_ends.add(len(durs) - 1)
        phrase_ends.add(len(durs) - 1)
    durs = durs[:n_notes]
    durs[-1] = 8
    return [q / 2.0 for q in durs], phrase_starts, half_ends, phrase_ends


def slot_positions(durs):
    """Start position of each note in beats."""
    t = []; s = 0.0
    for q in durs:
        t.append(s); s += q
    return t


def compose_musical(n_notes, req, rng, durs, starts, half_ends, phrase_ends, seed=0):
    """req: dict interval index -> (bit or None, marker rune or None). Interval i goes from note i to note i+1."""
    P = list(range(LO, HI + 1))
    nP = len(P)
    # bar / chord per note
    def chord_at(i):
        bar = int(starts[i] // 4)
        ph = bar // 4
        prog = PROGRESSIONS[ph % len(PROGRESSIONS)]
        if i >= n_notes - 3:
            return 'Dm'
        return prog[bar % 4]
    chords = [chord_at(i) for i in range(n_notes)]
    phrase_len_beats = 16.0

    # candidate lists: cand[i][a] = list of pitches reachable from P[a] as note i (i>=1) via interval i-1
    def allowed(prev, i_interval):
        bit, mk = (None, None)
        if i_interval in req:
            bit, mk = req[i_interval][0], req[i_interval][1]
        out = []
        for m in P:
            x = m - prev
            if x == 0:
                continue
            if mk is not None and x % 12 != mk:
                continue
            if bit is not None and sc_shed_bit(x) != bit:
                continue
            out.append(m)
        return out

    # opening note: D4/A3/F4
    first_allowed = [m for m in (50, 53, 57, 62, 65, 69) if LO <= m <= HI]

    # state: (pitch index, prev interval bucket) -> keep small: state = pitch
    NEG = -1e18
    score = np.full(nP, NEG)
    back = []
    for m in first_allowed:
        score[m - LO] = 0.0 if m % 12 in (2, 9) else -0.5
    hist_iv = [dict() for _ in range(n_notes)]    # back pointers: for each note i, chosen pitch -> previous pitch
    prev_iv_of = [dict() for _ in range(n_notes)]
    best_path_iv = {}

    # For motif repetition we need interval history; approximate with a second-order state (prev pitch, current pitch).
    # State = (prev pitch, pitch). Transition depends on interval history only through stored backtrace, so motif
    # reward uses the best path's history approximately: do two passes. Pass 1 without motif, pass 2 with motif targets
    # derived from pass 1.
    def run(motif_targets=None):
        S = {}
        for a in P:
            for m in first_allowed:
                pass
        # state key: (prev_pitch, pitch) for note i
        cur = {}
        for m in first_allowed:
            cur[(None, m)] = (0.0 if m % 12 in (2, 9) else -0.5, None, [])
        backs = []
        for i in range(1, n_notes):
            nxt = {}
            pos_in_phrase = starts[i] % phrase_len_beats
            ch = chords[i]
            ctones = CHORDS[ch][0]
            end_half = (i in half_ends)
            end_phrase = (i in phrase_ends)
            # contour target: arc within phrase
            frac = pos_in_phrase / phrase_len_beats
            centre = 62 + 4.0 * math.sin(math.pi * min(1.0, frac * 1.0)) - 1.0
            for (pp, p), (s, _, ivhist) in cur.items():
                for m in allowed(p, i - 1):
                    x = m - p
                    ax = abs(x)
                    v = s
                    # motion
                    v += {1: 1.6, 2: 1.7, 3: 1.5, 4: 1.3, 5: 1.0, 6: -0.6, 7: 0.7}.get(ax, -0.35 * (ax - 7) - 0.6 if ax < 12 else -3.0 - 0.3 * (ax - 12))
                    # scale
                    if m % 12 in DMIN:
                        v += 1.2
                    else:
                        v -= 2.2
                    if p % 12 not in DMIN:
                        # resolve chromatic: step to a scale tone
                        if ax <= 2 and m % 12 in DMIN:
                            v += 1.8
                        else:
                            v -= 1.0
                    # harmony
                    if m % 12 in ctones:
                        v += 0.7
                        if end_half:
                            v += 1.2
                    elif end_half:
                        v -= 0.6
                    if end_phrase:
                        if m % 12 in (2, 9, 5):
                            v += 1.0
                        if m % 12 == 2:
                            v += 0.8
                    # strong beat: chord tone
                    if abs(starts[i] - round(starts[i])) < 1e-6 and int(round(starts[i])) % 2 == 0 and m % 12 in ctones:
                        v += 0.4
                    # register / contour centre
                    v -= 0.05 * abs(m - centre)
                    if m > HI - 2 or m < LO + 2:
                        v -= 0.6
                    # direction runs and leap resolution
                    if ivhist:
                        li = ivhist[-1]
                        if abs(li) >= 5 and (li > 0) != (x > 0) and ax <= 2:
                            v += 0.8
                        if abs(li) >= 7 and (li > 0) == (x > 0):
                            v -= 0.8
                        if len(ivhist) >= 3:
                            signs = [np.sign(z) for z in ivhist[-3:]] + [np.sign(x)]
                            if all(z == signs[0] for z in signs):
                                v -= 0.7
                            if ivhist[-1] == -x:
                                v -= 1.6       # immediate reversal (rocking back and forth)
                        if len(ivhist) >= 2 and ivhist[-1] == -x and ivhist[-2] == x:
                            v -= 1.2       # rocking back and forth
                        if (ivhist[-1] > 0) == (x > 0) and abs(ivhist[-1]) <= 4 and ax <= 4:
                            v += 0.35      # short stepwise runs in one direction
                    # motif repetition (second pass)
                    if motif_targets is not None and i in motif_targets:
                        tgt = motif_targets[i]
                        if x % 12 == tgt:
                            v += 1.3
                    key = (p, m)
                    if key not in nxt or v > nxt[key][0]:
                        nxt[key] = (v, (pp, p), (ivhist + [x])[-4:])
            cur = nxt
        # best end: prefer ending on D
        best = None
        for k, (s, bk, h) in cur.items():
            v = s + (2.0 if k[1] % 12 == 2 else 0.0)
            if best is None or v > best[0]:
                best = (v, k)
        # backtrace: need stored backs -> rerun storing
        return best

    # We need backpointers per step; implement full storage.
    def viterbi(motif_targets=None):
        cur = {}
        for m in first_allowed:
            cur[(None, m)] = 0.0 if m % 12 in (2, 9) else -0.5
        hist = {(None, m): [] for m in first_allowed}
        bp = []
        for i in range(1, n_notes):
            nxt = {}; nhist = {}; back = {}
            pos_in_phrase = starts[i] % phrase_len_beats
            ctones = CHORDS[chords[i]][0]
            end_half = i in half_ends
            end_phrase = i in phrase_ends
            frac = pos_in_phrase / phrase_len_beats
            centre = 61 + 4.0 * math.sin(math.pi * frac)
            # precompute allowed per p
            for (pp, p), s in cur.items():
                ivhist = hist[(pp, p)]
                for m in allowed(p, i - 1):
                    x = m - p
                    ax = abs(x)
                    v = s
                    v += {1: 1.6, 2: 1.7, 3: 1.5, 4: 1.3, 5: 1.0, 6: -0.6, 7: 0.7}.get(
                        ax, (-0.35 * (ax - 7) - 0.6) if ax < 12 else (-3.0 - 0.3 * (ax - 12)))
                    if m % 12 in DMIN:
                        v += 1.2
                    else:
                        v -= 2.2
                    if p % 12 not in DMIN:
                        v += 1.8 if (ax <= 2 and m % 12 in DMIN) else -1.0
                    if m % 12 in ctones:
                        v += 0.7 + (1.2 if end_half else 0.0)
                    elif end_half:
                        v -= 0.6
                    if end_phrase:
                        if m % 12 in (2, 9, 5):
                            v += 1.0
                        if m % 12 == 2:
                            v += 0.8
                    if abs(starts[i] - round(starts[i])) < 1e-6 and int(round(starts[i])) % 2 == 0 and m % 12 in ctones:
                        v += 0.4
                    v -= 0.05 * abs(m - centre)
                    if m > HI - 2 or m < LO + 2:
                        v -= 0.6
                    if ivhist:
                        li = ivhist[-1]
                        if abs(li) >= 5 and (li > 0) != (x > 0) and ax <= 2:
                            v += 0.8
                        if abs(li) >= 7 and (li > 0) == (x > 0):
                            v -= 0.8
                        if len(ivhist) >= 3:
                            signs = [np.sign(z) for z in ivhist[-3:]] + [np.sign(x)]
                            if all(z == signs[0] for z in signs):
                                v -= 0.7
                            if ivhist[-1] == -x and ivhist[-2] == x:
                                v -= 1.2
                    if ivhist:
                        if ivhist[-1] == -x:
                            v -= 1.6       # immediate reversal (rocking back and forth)
                        elif (ivhist[-1] > 0) == (x > 0) and abs(ivhist[-1]) <= 4 and abs(x) <= 4:
                            v += 0.35      # short stepwise runs in one direction
                    if motif_targets is not None and i in motif_targets:
                        if x % 12 == motif_targets[i]:
                            v += 1.3
                    key = (p, m)
                    if key not in nxt or v > nxt[key]:
                        nxt[key] = v
                        back[key] = (pp, p)
                        nhist[key] = (ivhist + [x])[-4:]
            cur = nxt; hist = nhist
            bp.append(back)
        best = None
        for k, s in cur.items():
            v = s + (2.0 if k[1] % 12 == 2 else 0.0)
            if best is None or v > best[0]:
                best = (v, k)
        k = best[1]
        notes = [k[1]]
        for back in reversed(bp):
            k = back[k]
            notes.append(k[1])
        notes.reverse()
        return notes, best[0]

    notes, s1 = viterbi(None)
    # motif targets: repeat the previous 2-bar half's interval pattern (mod 12) and recapitulate the first half
    ivs = [b - a for a, b in zip(notes, notes[1:])]
    halves = []   # list of note-index ranges [start, end] inclusive of notes
    st = 0
    cuts = sorted(half_ends)
    for c in cuts:
        halves.append((st, c)); st = c
    if st < n_notes - 1:
        halves.append((st, n_notes - 1))
    targets = {}
    for h in range(1, len(halves)):
        a0, a1 = halves[h]
        src = halves[0] if (h >= len(halves) - 3 and h % 2 == 0) else halves[h - 1]
        b0, b1 = src
        for off in range(0, a1 - a0):
            i = a0 + off            # note index
            j = b0 + off
            if j < b1 and i - 1 >= 0 and j - 1 >= 0 and j < len(ivs) + 1:
                # interval leading into note i is interval i-1; source interval leading into note j is j-1
                if i - 1 < len(ivs) and j - 1 < len(ivs):
                    targets[i] = ivs[j - 1] % 12
    notes2, s2 = viterbi(targets)
    return notes2, dict(chords=chords, halves=halves, score1=s1, score2=s2)


def sc_shed_bit(x):
    f = 7 * x % 12
    return int(x > 0) if f in (0, 6) else int(f < 6)
