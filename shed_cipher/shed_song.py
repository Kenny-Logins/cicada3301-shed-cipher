"""
Song rendering for --style musical: accompaniment, multi-track MIDI, FluidSynth + FluidR3_GM guitar, reverb, MP3.
"""
import os, random, shutil, subprocess
import numpy as np
import shed_musical as mu

SF2_CANDIDATES = ['/usr/share/sounds/sf2/FluidR3_GM.sf2', '/usr/share/sounds/sf2/default-GM.sf2',
                  '/usr/share/sounds/sf2/TimGM6mb.sf2']
TPB = 480


def find_soundfont():
    for p in SF2_CANDIDATES:
        if os.path.exists(p):
            return os.path.realpath(p)
    return None


def make_accompaniment(notes, starts, durs, chords, phrase_ends, rng):
    """Soft DADGAD-style bed. Every accompaniment onset coincides with a melody onset, and every accompaniment
    pitch is <= D3 (50), below the melody range (E3..E5), so the melody is always the top voice at each onset.
    Returns list of (beat, dur_beats, midi, velocity)."""
    onset_at = {}
    for i, s in enumerate(starts):
        onset_at.setdefault(round(s * 4) / 4, i)       # keyed by beat position (sixteenth grid)
    total_beats = starts[-1] + durs[-1]
    events = []
    n_bars = int(np.ceil(total_beats / 4.0))
    mel_index_at = {}
    for i, s in enumerate(starts):
        mel_index_at[round(s * 4)] = i
    for bar in range(n_bars):
        b0 = bar * 4.0
        # chord of this bar: from the melody note sounding at the bar start (or the next one)
        idx = None
        for i, s in enumerate(starts):
            if s >= b0 - 1e-6:
                idx = i; break
        if idx is None:
            idx = len(notes) - 1
        ch = chords[min(idx, len(chords) - 1)]
        root = mu.CHORDS[ch][1]
        fifth = root + 7
        if fifth > 50:
            fifth -= 12
        last_bar = bar >= n_bars - 2
        # candidate beat positions inside the bar where a melody note starts
        def mel_starts_at(beat):
            return round(beat * 4) in mel_index_at
        plan = [(b0, root, 2.0, 58), (b0 + 2.0, fifth if fifth <= 50 else root, 2.0, 48)]
        # sparse inner chord tones on beat 2 and 4 (quarter positions 1 and 3), quiet
        pcs = sorted(mu.CHORDS[ch][0])
        inner = []
        for pc in pcs:
            for m in range(45, 51):
                if m % 12 == pc and m != root and m != fifth:
                    inner.append(m)
        inner = sorted(set(inner))
        if inner and not last_bar:
            plan.append((b0 + 1.0, inner[0], 1.0, 38))
            if len(inner) > 1 and rng.random() < 0.7:
                plan.append((b0 + 3.0, inner[-1], 1.0, 36))
            elif rng.random() < 0.5:
                plan.append((b0 + 3.5, inner[0], 0.5, 32))
        for beat, m, du, vel in plan:
            if beat >= total_beats - 1e-6:
                continue
            if not mel_starts_at(beat):
                # snap to the nearest melody onset within half a beat, else skip
                cands = [s for s in starts if abs(s - beat) <= 0.5 + 1e-6]
                if not cands:
                    continue
                beat = min(cands, key=lambda s: abs(s - beat))
            # don't extend past the next bar start too far
            events.append((beat, min(du, total_beats - beat), int(m), vel))
    # final chord: low D2 + A2 + D3 under the last melody note
    events.append((starts[-1], durs[-1] + 2.0, 38, 56))
    events.append((starts[-1], durs[-1] + 2.0, 45, 46))
    events.append((starts[-1], durs[-1] + 2.0, 50, 42))
    # dedupe same pitch at same beat
    seen = set(); out = []
    for e in sorted(events):
        k = (round(e[0] * 4), e[2])
        if k in seen:
            continue
        seen.add(k); out.append(e)
    return out


def melody_velocities(notes, starts, durs, phrase_ends, half_ends):
    vel = []
    for i, s in enumerate(starts):
        v = 84
        beat_in_bar = s % 4.0
        if abs(beat_in_bar) < 1e-6:
            v += 8
        elif abs(beat_in_bar - round(beat_in_bar)) > 1e-6:
            v -= 6
        # phrase arc: a little louder toward the middle of each 16-beat phrase
        frac = (s % 16.0) / 16.0
        v += int(round(6 * np.sin(np.pi * frac)))
        if i in phrase_ends:
            v -= 4
        vel.append(int(max(40, min(120, v))))
    return vel


def tempo_map(total_beats, rng, base_bpm):
    """Gentle rubato: small tempo changes at 4-bar phrase boundaries (+/-3%), and a ritardando at the end.
    Returns list of (beat, bpm)."""
    out = [(0.0, base_bpm * 0.97)]
    b = 16.0
    k = 0
    while b < total_beats - 16:
        k += 1
        out.append((b, base_bpm * (1.0 + 0.03 * np.sin(k * 1.3))))
        b += 16.0
    out.append((max(0.0, total_beats - 8.0), base_bpm * 0.93))
    out.append((max(0.0, total_beats - 3.0), base_bpm * 0.84))
    return out


def _tempo_events(tmap):
    return [(int(round(b * TPB)), int(round(60e6 / bpm))) for b, bpm in tmap]


def write_song_midi(path, notes, starts, durs, vel, acc, tmap, program=24, acc_program=24, lead_beats=0.0):
    import mido
    mid = mido.MidiFile(type=1, ticks_per_beat=TPB)
    meta = mido.MidiTrack(); mid.tracks.append(meta)
    meta.append(mido.MetaMessage('track_name', name='Shed Cipher song', time=0))
    meta.append(mido.MetaMessage('time_signature', numerator=4, denominator=4, time=0))
    evs = [(t, mido.MetaMessage('set_tempo', tempo=tempo)) for t, tempo in _tempo_events(tmap)]
    last = 0
    for t, msg in sorted(evs, key=lambda e: e[0]):
        msg.time = t - last; last = t
        meta.append(msg)
    meta.append(mido.MetaMessage('end_of_track', time=0))

    def track(name, program, channel, evlist):
        tr = mido.MidiTrack(); mid.tracks.append(tr)
        tr.append(mido.MetaMessage('track_name', name=name, time=0))
        tr.append(mido.Message('program_change', program=program, channel=channel, time=0))
        allev = []
        for beat, du, m, v in evlist:
            on = int(round((beat + lead_beats) * TPB))
            off = int(round((beat + lead_beats + du) * TPB))
            allev.append((on, 1, mido.Message('note_on', note=int(m), velocity=int(v), channel=channel)))
            allev.append((off, 0, mido.Message('note_off', note=int(m), velocity=0, channel=channel)))
        allev.sort(key=lambda e: (e[0], e[1]))
        last = 0
        for t, _, msg in allev:
            msg.time = t - last; last = t
            tr.append(msg)
        tr.append(mido.MetaMessage('end_of_track', time=0))
        return tr

    mel = [(starts[i], durs[i] * 0.98, notes[i], vel[i]) for i in range(len(notes))]
    track('Melody', program, 0, mel)
    if acc:
        track('Accompaniment (DADGAD bed)', acc_program, 1, acc)
    mid.save(path)


def render_fluidsynth(mid_path, wav_path, sf2, reverb=True):
    cmd = ['fluidsynth', '-ni', '-r', '44100', '-g', '0.6',
           '-o', 'synth.reverb.active=%d' % (1 if reverb else 0),
           '-o', 'synth.reverb.room-size=0.55', '-o', 'synth.reverb.damp=0.4',
           '-o', 'synth.reverb.width=0.8', '-o', 'synth.reverb.level=0.7',
           '-o', 'synth.chorus.active=0',
           '-F', wav_path, sf2, mid_path]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def finish_audio(wav_in, wav_out, mp3_out, tail_pad=0.0):
    """Widen stereo slightly, normalize to about -1 dBFS peak, 44.1 kHz stereo 16-bit WAV, 256 kbps MP3."""
    import soundfile as sf
    y, sr = sf.read(wav_in, dtype='float32', always_2d=True)
    # gentle stereo widening of the (mostly centred) reverb image: side *= 2.0
    if y.shape[1] == 2:
        mid = (y[:, 0] + y[:, 1]) / 2.0
        side = (y[:, 0] - y[:, 1]) / 2.0 * 2.0
        y = np.stack([mid + side, mid - side], axis=1)
    peak = float(np.abs(y).max()) or 1.0
    y = y * (0.89 / peak)
    # trim long silent tail, keep 2.5 s
    env = np.abs(y).max(axis=1)
    nz = np.where(env > 0.002)[0]
    if len(nz):
        end = min(len(y), nz[-1] + int(2.5 * sr))
        y = y[:end]
    sf.write(wav_out, y, sr, subtype='PCM_16')
    if shutil.which('ffmpeg'):
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', wav_out, '-c:a', 'libmp3lame', '-b:a', '256k', mp3_out],
                       check=True)
    return len(y) / sr
