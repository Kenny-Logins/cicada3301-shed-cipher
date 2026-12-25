"""
Shed Cipher shared core: bit rule, readings, audio render, audio note recovery, MIDI I/O.
Pure Python 3 + numpy (+ soundfile for audio). Used by shed_embed.py and shed_extract.py.
"""
import numpy as np

RUNES = ['F', 'U', 'TH', 'O', 'R', 'C', 'G', 'W', 'H', 'N', 'I', 'J']
B32 = 'abcdefghijklmnopqrstuvwxyz234567'          # onion alphabet (a=0 ... 7=31)
B32_RFC = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
ONION_BACK = [3, 9, 10, 3, 9]                       # O N I O N read backwards, interval mod 12
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
LO, HI = 50, 74          # composer range D3..D5 (DADGAD-friendly)
CENTER = 62              # D4


def note_name(m):
    return '%s%d' % (NAMES[m % 12], m // 12 - 1)


# ---------------------------------------------------------------- the bit rule
def shed_bit(x):
    """The Shed bit rule (reproduces nojwij3laqodjr6e / fmyus4fesuixnnwr).
    x = signed interval in semitones (next MIDI note - previous MIDI note), x != 0."""
    f = 7 * x % 12
    return int(x > 0) if f in (0, 6) else int(f < 6)


def shed_bit_of_rune(r):
    """Bit carried by an interval whose mod-12 value is r (None if the rune allows both, i.e. 0 or 6)."""
    s = set(shed_bit(x) for x in range(-36, 37) if x and x % 12 == r)
    return s.pop() if len(s) == 1 else None


def cof_coord(x):
    """Circle-of-fifths coordinate of interval x, signed to -5..+6 (number of fifths, + = sharpward)."""
    f = 7 * x % 12
    return f - 12 if f > 6 else f


# ---------------------------------------------------------------- readings
def intervals(notes):
    return [b - a for a, b in zip(notes, notes[1:])]


def find_marker_chains(d):
    """Interval indices a (0-based) where intervals a, a-128, a-256, a-384, a-512 spell O N I O N
    (mod 12 = 3 9 10 3 9) and the backward layers fit (a-512-127 >= 0)."""
    out = []
    for a in range(len(d)):
        idx = [a - 128 * k for k in range(5)]
        if idx[-1] - 127 < 0:
            continue
        if [d[i] % 12 for i in idx] == ONION_BACK:
            out.append(a)
    return out


def layer_bits(d, anchors, step):
    return [[shed_bit(d[a + step * j]) for j in range(128)] for a in anchors]


def bits_to_bytes(bits):
    return bytes(int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits) - 7, 8))


def read_ascii(d, anchors, step):
    """8-bit mode: each layer's 128 interval bits, 8 per byte MSB first -> 16 bytes per layer."""
    return [bits_to_bytes(b) for b in layer_bits(d, anchors, step)]


def read_base32(d, anchors, step):
    """The 80-bit Base32 mode: XOR of each group of 8, columns across 5 layers."""
    raw = layer_bits(d, anchors, step)
    rows = [[sum(r[j:j + 8]) % 2 for j in range(0, 128, 8)] for r in raw]
    bits = ''.join(str(rows[k][j]) for j in range(16) for k in range(5))
    txt = ''.join(B32[int(bits[i:i + 5], 2)] for i in range(0, 80, 5))
    return txt, bits, rows, raw


def show_bytes(b):
    try:
        s = b.decode('ascii')
        if all(32 <= c < 127 for c in b):
            return repr(s)
    except UnicodeDecodeError:
        pass
    return 'hex ' + b.hex()


# ---------------------------------------------------------------- MIDI
def write_midi(path, notes, bpm=120.0, program=24):
    import mido
    tpb = 480
    mid = mido.MidiFile(ticks_per_beat=tpb)
    tr = mido.MidiTrack(); mid.tracks.append(tr)
    tr.append(mido.MetaMessage('track_name', name='Shed Cipher test', time=0))
    tr.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(bpm), time=0))
    tr.append(mido.MetaMessage('time_signature', numerator=4, denominator=4, time=0))
    tr.append(mido.Message('program_change', program=program, channel=0, time=0))
    step = tpb // 2  # eighth notes
    for i, m in enumerate(notes):
        tr.append(mido.Message('note_on', note=int(m), velocity=84, channel=0, time=(step // 4 if i else 0)))
        tr.append(mido.Message('note_off', note=int(m), velocity=0, channel=0, time=step - step // 4))
    tr.append(mido.MetaMessage('end_of_track', time=0))
    mid.save(path)


def read_midi(path):
    import mido
    mid = mido.MidiFile(path)
    tempo = 500000; t = 0.0; on = {}; ev = []
    for msg in mido.merge_tracks(mid.tracks):
        t += mido.tick2second(msg.time, mid.ticks_per_beat, tempo)
        if msg.type == 'set_tempo':
            tempo = msg.tempo
        elif msg.type == 'note_on' and msg.velocity > 0:
            on.setdefault((msg.channel, msg.note), []).append(t)
        elif msg.type in ('note_off', 'note_on'):
            k = (msg.channel, msg.note)
            if on.get(k):
                ev.append((on[k].pop(0), t, msg.note))
    ev.sort()
    return ev  # (start, end, midi)


def skyline(ev, group=0.06):
    """Same reduction as the 942-note Interconnectedness pipeline: notes starting within 60 ms of the
    group's first note -> keep highest MIDI; drop if same MIDI as previous kept note."""
    ev = sorted(ev); out = []; i = 0
    while i < len(ev):
        j = i + 1
        while j < len(ev) and ev[j][0] - ev[i][0] <= group:
            j += 1
        b = max(ev[i:j], key=lambda r: r[2])
        if not (out and out[-1][1] == b[2]):
            out.append((b[0], b[2]))
        i = j
    return out


# ---------------------------------------------------------------- synthesis (Karplus-Strong plucked string)
SR = 22050


def pluck(m, dur, rng, sr=SR):
    """Plucked-string tone: additive harmonics (exactly tuned) with per-harmonic decay, short pick noise."""
    f = 440.0 * 2 ** ((m - 69) / 12.0)
    n = int(dur * sr); t = np.arange(n) / sr
    out = np.zeros(n)
    h = 1
    while f * h < 0.45 * sr and h <= 14:
        amp = (1.0 / h ** 1.2) * (0.85 + 0.3 * rng.random())
        if h % 2 == 0:
            amp *= 0.7
        out += amp * np.sin(2 * np.pi * f * h * t + rng.uniform(0, 2 * np.pi)) * np.exp(-t * (1.2 + 1.1 * h))
        h += 1
    pick = rng.normal(0, 1, n) * np.exp(-t / 0.004) * 0.25
    out += pick
    a = min(int(0.002 * sr), n); out[:a] *= np.linspace(0, 1, a)
    fade = min(int(0.02 * sr), n); out[-fade:] *= np.linspace(1, 0, fade)
    return out


def render(notes, durs, bpm=120.0, seed=3301, lead=0.5, tail=1.5):
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    starts = []; t = lead
    for q in durs:
        starts.append(t); t += q * beat
    total = t + tail
    y = np.zeros(int(total * SR))
    for m, s, q in zip(notes, starts, durs):
        ring = q * beat * 0.95
        w = pluck(m, ring, rng) * 0.5
        k = int(s * SR); y[k:k + len(w)] += w[:len(y) - k]
    y = y / max(1e-9, np.abs(y).max()) * 0.89
    return y, starts


# ---------------------------------------------------------------- audio -> notes (self-contained)
def load_audio(path):
    import subprocess, os, tempfile
    import soundfile as sf
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.wav', '.flac', '.ogg', '.aiff', '.aif'):
        y, sr = sf.read(path, dtype='float32', always_2d=True)
    else:
        tmp = tempfile.mktemp(suffix='.wav')
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', path, '-ac', '1', '-ar', str(SR), tmp], check=True)
        y, sr = sf.read(tmp, dtype='float32', always_2d=True); os.remove(tmp)
    y = y.mean(axis=1)
    if sr != SR:
        n = int(round(len(y) * SR / sr))
        y = np.interp(np.linspace(0, len(y) - 1, n), np.arange(len(y)), y).astype('float32')
    return y


def detect_onsets(y, sr=SR, hop=128, nfft=1024):
    win = np.hanning(nfft)
    frames = range(0, len(y) - nfft, hop)
    S = np.array([np.abs(np.fft.rfft(y[i:i + nfft] * win)) for i in frames])
    L = np.log1p(10 * S)
    flux = np.maximum(0, np.diff(L, axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    # adaptive threshold: local median + offset
    k = int(0.15 * sr / hop)
    thr = np.array([np.median(flux[max(0, i - k):i + k + 1]) for i in range(len(flux))])
    thr = thr * 1.6 + 0.08 * flux.max()
    peaks = []
    minsep = int(0.08 * sr / hop)
    for i in range(1, len(flux) - 1):
        if flux[i] > thr[i] and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]:
            if peaks and i - peaks[-1] < minsep:
                if flux[i] > flux[peaks[-1]]:
                    peaks[-1] = i
                continue
            peaks.append(i)
    # refine onset time: first sample where short-time energy rises sharply is not needed; use frame time
    return [p * hop / sr for p in peaks], S, hop


def yin_pitch(seg, sr=SR, fmin=70.0, fmax=1200.0, thresh=0.15):
    seg = seg - seg.mean()
    W = len(seg) // 2
    tau_min = max(2, int(sr / fmax)); tau_max = min(W - 1, int(sr / fmin))
    x = seg[:2 * W]
    # difference function via FFT autocorrelation
    n = 1 << int(np.ceil(np.log2(2 * W)))
    X = np.fft.rfft(x[:W], n); Y = np.fft.rfft(x, n)
    acf = np.fft.irfft(Y * np.conj(X))[:tau_max + 1]
    energy = np.cumsum(x ** 2)
    e0 = energy[W - 1]
    d = np.empty(tau_max + 1)
    for tau in range(tau_max + 1):
        e_tau = energy[tau + W - 1] - (energy[tau - 1] if tau > 0 else 0)
        d[tau] = e0 + e_tau - 2 * acf[tau]
    cmnd = np.ones_like(d); run = 0.0
    for tau in range(1, tau_max + 1):
        run += d[tau]
        cmnd[tau] = d[tau] * tau / run if run > 0 else 1.0
    best = None
    for tau in range(tau_min, tau_max):
        if cmnd[tau] < thresh:
            while tau + 1 <= tau_max and cmnd[tau + 1] < cmnd[tau]:
                tau += 1
            best = tau; break
    if best is None:
        best = tau_min + int(np.argmin(cmnd[tau_min:tau_max]))
    # parabolic interpolation
    if 0 < best < tau_max:
        a, b, c = cmnd[best - 1], cmnd[best], cmnd[best + 1]
        den = a - 2 * b + c
        if den != 0:
            best = best + 0.5 * (a - c) / den
    return sr / best


def audio_to_notes(path, verbose=False):
    y = load_audio(path)
    onsets, S, hop = detect_onsets(y)
    # drop very weak onsets (e.g. tail noise): require energy after onset
    notes = []
    for i, t in enumerate(onsets):
        nxt = onsets[i + 1] if i + 1 < len(onsets) else t + 0.5
        s = int((t + 0.025) * SR)
        e = int(min(t + 0.025 + 0.18, nxt + 0.05, len(y) / SR) * SR)
        if e - s < int(0.05 * SR):
            e = min(len(y), s + int(0.06 * SR))
        seg = y[s:e]
        if len(seg) < 256 or np.sqrt(np.mean(seg ** 2)) < 0.005:
            continue
        f = yin_pitch(seg)
        m = int(round(69 + 12 * np.log2(f / 440.0)))
        notes.append((t, m, f))
    # drop immediate repeats of identical pitch (same rule as the 942-note skyline pipeline)
    out = []
    for t, m, f in notes:
        if out and out[-1][1] == m:
            continue
        out.append((t, m, f))
    return out


# ---------------------------------------------------------------------------
# Sampled-instrument audio path (added for --style musical songs).
# Sampled guitar notes ring into the next note, and two ringing notes whose
# frequencies are in a small ratio (e.g. 220 Hz + 330 Hz) share a long common
# period, so YIN can lock onto that common period instead of either note.
# This path uses spectral-peak onsets (with RMS-rise refinement and a leading
# note at t=0) and harmonic salience of the spectrum, combined with the
# spectral novelty versus the previous note (what changed at this onset).
# ---------------------------------------------------------------------------
_NF = 4096


def detect_onsets_refined(y, sr=SR, hop=64, nfft=1024, rel=0.08):
    from scipy.ndimage import median_filter
    win = np.hanning(nfft)
    S = np.array([np.abs(np.fft.rfft(y[i:i + nfft] * win)) for i in range(0, len(y) - nfft, hop)])
    L = np.log1p(10 * S)
    flux = np.maximum(0, np.diff(L, axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    k = int(0.15 * sr / hop)
    thr = median_filter(flux, size=2 * k + 1, mode='nearest') * 1.6 + rel * flux.max()
    peaks = []
    minsep = int(0.08 * sr / hop)
    for i in range(1, len(flux) - 1):
        if flux[i] > thr[i] and flux[i] >= flux[i - 1] and flux[i] >= flux[i + 1]:
            if peaks and i - peaks[-1] < minsep:
                if flux[i] > flux[peaks[-1]]:
                    peaks[-1] = i
                continue
            peaks.append(i)
    rms_hop = 32
    wl = int(0.010 * sr)
    env = np.array([np.sqrt(np.mean(y[j:j + wl] ** 2)) for j in range(0, len(y) - wl, rms_hop)])
    out = []
    for p in peaks:
        t0 = p * hop / sr
        a = max(0, int((t0 - 0.045) / rms_hop))
        b = min(len(env) - 1, int((t0 + 0.075) / rms_hop))
        if b <= a + 1:
            out.append(t0); continue
        j = int(np.argmax(np.diff(env[a:b + 1])))
        out.append((a + j + 1) * rms_hop / sr)
    # a piece that starts directly with a note (no leading silence) has no onset at t=0
    e_start = np.sqrt(np.mean(y[:int(0.05 * sr)] ** 2))
    e_all = np.sqrt(np.mean(y ** 2))
    if out and out[0] > 0.1 and e_start > 0.05 * e_all:
        out = [0.0] + out
    return out


def _logspec(y, t, ln, sr=SR):
    freqs_n = _NF // 2 + 1
    s = int(t * sr); e = s + int(ln * sr)
    seg = y[max(0, s):min(len(y), e)]
    if len(seg) < 256:
        return np.zeros(freqs_n)
    return np.log1p(20 * np.abs(np.fft.rfft(seg * np.hanning(len(seg)), _NF)))


def _salience(S, lo, hi, sr=SR, nh=8):
    df = sr / _NF
    out = {}
    for m in range(lo, hi + 1):
        f0 = 440.0 * 2 ** ((m - 69) / 12.0)
        v = 0.0
        for h in range(1, nh + 1):
            f = f0 * h
            if f > sr / 2 - 50:
                break
            i = f / df
            d = max(1, int(i * 0.015))
            v += S[max(0, int(round(i)) - d):int(round(i)) + d + 1].max() / np.sqrt(h)
        out[m] = v
    return out


def audio_to_notes_sampled(path, lo=50, hi=88, off=0.08, ln=0.12, novw=0.45, alpha=0.8, verbose=False):
    """Returns [(time_s, midi, freq)] like audio_to_notes. lo = lowest melody pitch candidate."""
    y = load_audio(path)
    on = detect_onsets_refined(y)
    notes = []
    for i, t in enumerate(on):
        nxt = on[i + 1] if i + 1 < len(on) else t + 0.5
        L = min(ln, max(0.07, nxt - t - 0.02))
        Sa = _logspec(y, t + off, L)
        sal = _salience(Sa, lo, hi)
        best = max(sal, key=sal.get)
        if novw and i > 0:
            Sb = _logspec(y, on[i - 1] + off, L)
            sd = _salience(np.maximum(0, Sa - alpha * Sb), lo, hi)
            ma = max(sal.values()) or 1.0
            md = max(sd.values()) or 1.0
            comb = {m: sal[m] / ma + novw * sd[m] / md for m in sal}
            best = max(comb, key=comb.get)
        seg = y[int((t + off) * SR):int((t + off + L) * SR)]
        if len(seg) < 256 or np.sqrt(np.mean(seg ** 2)) < 0.004:
            continue
        notes.append((t, best, 440.0 * 2 ** ((best - 69) / 12.0)))
    out = []
    for n in notes:
        if out and out[-1][1] == n[1]:
            continue
        out.append(n)
    return out
