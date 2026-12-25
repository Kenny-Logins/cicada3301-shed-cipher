"""
Shed Cipher pitch reader for sampled-instrument audio (used by shed_extract.py via shed_common).

At every note onset each candidate pitch is described by the energy at its partials (and half-partials, which
separate a note from the one an octave above or below it), before and after the onset. A small network
(shed_pitch_weights.py, plain numpy, trained on renders made by this kit) scores the candidates.
It only reads the audio; it is never told the message, the key or the notes file.
"""
import base64, io
import numpy as np
import shed_common as sc

LO, HI = 38, 88                       # candidate MIDI range
_NF = 8192
_PARTIALS = (0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8)


def _mag(y, a, b):
    seg = y[max(0, int(a * sc.SR)):min(len(y), int(b * sc.SR))]
    if len(seg) < 128:
        return np.zeros(_NF // 2 + 1)
    w = np.hanning(len(seg))
    return np.abs(np.fft.rfft(seg * w, _NF)) / w.sum()


def _bands():
    cand = np.arange(LO, HI + 1)
    f = 440.0 * 2 ** ((cand - 69) / 12.0)[:, None] * np.array(_PARTIALS)[None, :]
    i = f * _NF / sc.SR
    d = np.maximum(1, i * 0.018)
    lo = np.clip(np.round(i - d).astype(int), 0, _NF // 2)
    hi = np.clip(np.round(i + d).astype(int), 0, _NF // 2)
    return cand, lo, hi, f < sc.SR / 2 - 60


def features(y, onsets):
    """Yield (onset_time, array [candidates, features])."""
    cand, lo, hi, ok = _bands()
    width = int((hi - lo).max()) + 1
    idx = np.minimum(lo[..., None] + np.arange(width), hi[..., None])
    weight = np.array([1 / np.sqrt(h) if h == int(h) else 0 for h in _PARTIALS])
    for n, t in enumerate(onsets):
        nxt = onsets[n + 1] if n + 1 < len(onsets) else t + 0.5
        ln = min(0.14, max(0.07, nxt - t - 0.016))
        late = max(t + 0.012, min(t + 0.07, nxt - 0.09))
        A = _mag(y, t + 0.012, t + 0.012 + ln)
        B = _mag(y, late, min(late + 0.18, max(nxt - 0.004, late + 0.07)))
        P = _mag(y, t - 0.11, t - 0.006)
        top = A.max() or 1.0
        a, b, p = [np.where(ok, S[idx].max(axis=2) / top, 0.0) for S in (A, B, P)]
        new = np.maximum(a - p, 0)
        sa = (np.sqrt(a) * weight).sum(axis=1)
        sn = (np.sqrt(new) * weight).sum(axis=1)
        yield t, np.concatenate([np.sqrt(a), np.sqrt(b), np.sqrt(p), np.sqrt(new),
                                 ((cand - 62) / 24.0)[:, None], (sa / (sa.max() or 1.0))[:, None],
                                 (sn / (sn.max() or 1.0))[:, None]], axis=1)


def _load():
    import shed_pitch_weights as w
    z = np.load(io.BytesIO(base64.b64decode(w.DATA)))
    a = [z['arr_%d' % i].astype('float64') for i in range(len(z.files))]
    return a[0], a[1], a[2:5], a[5:8]


def audio_to_notes_model(path):
    """[(time_s, midi, freq)] from audio; consecutive identical pitches are merged, as in the other readers."""
    mu, sd, W, bias = _load()
    y = sc.load_audio(path)
    onsets = sc.detect_onsets_refined(y)
    level = []
    for t in onsets:
        seg = y[int((t + 0.02) * sc.SR):int((t + 0.12) * sc.SR)]
        level.append(float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0)
    floor = max(0.003, 0.08 * float(np.median(level))) if level else 0.003     # skip release / reverb-tail blips
    out = []
    for (t, F), lv in zip(features(y, onsets), level):
        if lv < floor:
            continue
        x = (F - mu) / sd
        for k in range(2):
            x = np.maximum(0, x @ W[k] + bias[k])
        m = LO + int(np.argmax(x @ W[2] + bias[2]))
        if not (out and out[-1][1] == m):
            out.append((t, m, 440.0 * 2 ** ((m - 69) / 12.0)))
    return out
