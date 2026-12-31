"""Vectorised sweep of one stream against EVERY offset of a key file.
Magic signatures are searched at every position of every output (not only the start)."""
import heapq
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view as swv
from .score import scorer, MAGICS, BYTE_SYM, PRINTABLE, GP_LETTER, show, score
from .steps_key import load_key_bytes
from .data import LAT
from .core import Stream
from .nearmiss import detect, calibration, MIN_LEN, MIN_COL_LEN, MAX_PERIOD, is_readable, is_quad_pass
from .nearmiss_stats import hint_bucket


def _range(spec, noff):
    if spec in (None, 'all'):
        return 0, noff
    a, _, b = str(spec).partition(':')
    return max(0, int(a or 0)), min(noff, int(b) if b else noff)


def _row_ioc(row, mod):
    L = len(row)
    if L < 2:
        return 0.0
    c = np.bincount(np.asarray(row, dtype=np.int64) % mod, minlength=mod)
    return float((c * (c - 1)).sum() / (L * (L - 1)) * mod)


def _ioc_candidate(ioc, n, alphabet):
    """Cheap prefilter: IoC clearly above the calibrated random band."""
    if n < MIN_LEN:
        return False
    cal = calibration()
    model = cal[alphabet]
    sd_r = model['random_window']['sd'] * (model['random_window']['n_ref'] / n) ** 0.5
    return (ioc - 1.0) >= 3.0 * (sd_r if sd_r else 1e-6)


def _periodic_candidate(row, mod, alphabet):
    """Keep leftover-polyalphabetic candidates whose overall IoC is still flat."""
    n = len(row)
    if n < MIN_LEN:
        return False
    for period in range(2, MAX_PERIOD + 1):
        if n // period < MIN_COL_LEN:
            continue
        cols = [row[i::period] for i in range(period)]
        vals = [_row_ioc(c, mod) for c in cols if len(c) > 1]
        if not vals:
            continue
        col_ioc = sum(vals) / len(vals)
        col_len = min(len(c) for c in cols)
        if _ioc_candidate(col_ioc, col_len, alphabet):
            return True
    return False


def _near_miss_stream(mod29, data):
    if mod29:
        return Stream('num', [int(v) for v in data], mod=29)
    return Stream('bytes', bytes(data))


def sweep_size(stream_len, cfg):
    kb = load_key_bytes(cfg['key'])
    noff = max(0, len(kb) - stream_len + 1)
    a, b = _range(cfg.get('offsets'), noff)
    return max(0, b - a)


def sweep(s, cfg):
    """s: bytes stream (op=xor/add/sub) or rune stream (op=mod29_sub/mod29_add).
    cfg: key, offsets ('all' or 'start:end'), op, top, max_hits (per signature type)."""
    S = scorer()
    op = cfg.get('op', 'xor')
    top_n = int(cfg.get('top', 10))
    max_hits = int(cfg.get('max_hits', 200))
    mod29 = op.startswith('mod29')
    if mod29:
        if s.kind != 'num':
            raise ValueError('mod29 sweep needs a rune stream as pipeline output')
        p = np.asarray([v % 29 for v in s.data], dtype=np.int16)
    else:
        if s.kind != 'bytes':
            raise ValueError('byte sweep needs a bytes stream; end the pipeline with bytes/translit/pack')
        p = np.frombuffer(bytes(s.data), dtype=np.uint8)
    key = np.frombuffer(load_key_bytes(cfg['key']), dtype=np.uint8)
    L = len(p)
    noff = len(key) - L + 1
    if L < 4 or noff < 1:
        raise ValueError('stream too short or longer than the key')
    lo, hi = _range(cfg.get('offsets'), noff)
    W = swv(key if not mod29 else (key % 29).astype(np.int16), L)
    counts = {n: 0 for n, m in MAGICS}
    hits = {n: [] for n, m in MAGICS}
    best, runs = [], []
    near_misses, near_miss_count = [], 0
    near_miss_poly = near_miss_other = 0
    readable_count = quad_pass_count = 0
    near_cap = max(max_hits, 5000)
    chunk = max(1, 4_000_000 // L)
    for s0 in range(lo, hi, chunk):
        w = W[s0:min(hi, s0 + chunk)]
        if mod29:
            out = (p - w) % 29 if op == 'mod29_sub' else (p + w) % 29
            sym = GP_LETTER[out]
        else:
            out = w ^ p if op == 'xor' else (p + w if op == 'add' else p - w)
            out = out.astype(np.uint8)
            sym = BYTE_SYM[out]
            for name, m in MAGICS:
                k = len(m)
                if k > L:
                    continue
                ok = out[:, :L - k + 1] == m[0]
                for j in range(1, k):
                    ok &= out[:, j:L - k + 1 + j] == m[j]
                c = int(ok.sum())
                if c:
                    counts[name] += c
                    room = (max(max_hits, 5000) if k >= 4 else max_hits) - len(hits[name])   # rare ones: keep all
                    if room > 0:
                        r, pos = np.nonzero(ok)
                        for i, q in zip(r[:room], pos[:room]):
                            hits[name].append(dict(offset=int(s0 + i), pos=int(q), hex=out[i].tobytes().hex(),
                                                   text=show(out[i].tobytes())))
            pr = PRINTABLE[out]
            cur = np.zeros(len(out), dtype=np.int32); mx = cur.copy()
            for j in range(L):
                cur = np.where(pr[:, j], cur + 1, 0)
                np.maximum(mx, cur, out=mx)
            for i in np.argsort(mx)[::-1][:top_n]:
                item = (int(mx[i]), int(s0 + i), out[i].tobytes())
                if len(runs) < top_n:
                    heapq.heappush(runs, item)
                elif item > runs[0]:
                    heapq.heapreplace(runs, item)
        idx = sym[:, :-3] * 19683 + sym[:, 1:-2] * 729 + sym[:, 2:-1] * 27 + sym[:, 3:]
        q = S.q27[idx].mean(1)
        for i in np.argsort(q)[::-1][:top_n]:
            data = out[i].astype(np.uint8).tobytes()
            item = (float(q[i]), int(s0 + i), data)
            if len(best) < top_n:
                heapq.heappush(best, item)
            elif item > best[0]:
                heapq.heapreplace(best, item)
        alphabet = 'gp29' if mod29 else 'bytes256'
        mod = 29 if mod29 else 256
        for i in range(len(out)):
            row = out[i]
            ioc = _row_ioc(row, mod)
            if mod29:
                letters = GP_LETTER[row.astype(np.int64)]
                cheap_quad = scorer().quadgram(letters) if len(letters) >= 8 else None
                if is_quad_pass(cheap_quad):
                    quad_pass_count += 1
                if is_readable(cheap_quad, n=L, ioc=ioc, alphabet='gp29'):
                    readable_count += 1
            else:
                # Byte rows use score(), the same readable rule as every other path.
                letters_b = [(int(c) - 65) if int(c) <= 90 else (int(c) - 97)
                             for c in row if 65 <= int(c) <= 90 or 97 <= int(c) <= 122]
                cheap_quad = scorer().quadgram(np.asarray(letters_b, dtype=np.int64)) if len(letters_b) >= 8 else None
                if is_quad_pass(cheap_quad) or is_quad_pass(float(q[i])):
                    scored_r = score(_near_miss_stream(False, row.astype(np.uint8).tobytes()))
                    if scored_r.get('quad_pass'):
                        quad_pass_count += 1
                    if scored_r.get('readable'):
                        readable_count += 1
            # Letter-like XOR outputs can flag on the latin26 path even when byte IoC is ordinary.
            if not mod29:
                letters = [int(c) for c in row if 65 <= int(c) <= 90 or 97 <= int(c) <= 122]
                letterish = len(letters) >= MIN_LEN and len(set((c - 65) if c <= 90 else (c - 97) for c in letters)) >= 12
            else:
                letterish = False
            if (not letterish and not _ioc_candidate(ioc, L if mod29 else L, alphabet)
                    and not (mod29 and _periodic_candidate(row, mod, alphabet))):
                continue
            payload = row.astype(np.uint8).tobytes() if not mod29 else bytes(int(v) & 0xFF for v in row)
            stream_i = _near_miss_stream(mod29, payload if not mod29 else [int(v) for v in row])
            sc = score(stream_i)
            info = detect(stream_i, sc)
            if info.get('near_miss'):
                near_miss_count += 1
                if hint_bucket(info.get('hint_kind')) == 'polyalphabetic':
                    near_miss_poly += 1
                else:
                    near_miss_other += 1
                if len(near_misses) < near_cap:
                    shown = (dict(text=''.join(LAT[int(v)] for v in row), hex=payload.hex())
                             if mod29 else dict(text=show(payload), hex=payload.hex()))
                    rec = dict(offset=int(s0 + i), **shown,
                               near_miss=True, near_miss_info={k: info[k] for k in (
                                   'alphabet', 'n', 'ioc', 'mean_english', 'z_english', 'z_random',
                                   'english_like', 'garbled', 'hint', 'hint_kind', 'periodic',
                                   'reason', 'view', 'entropy') if k in info},
                               quad=sc.get('quad'), ioc=sc.get('ioc'), entropy=sc.get('entropy'))
                    near_misses.append(rec)

    def fmt(data):
        if mod29:
            return dict(text=''.join(LAT[v] for v in data), hex=data.hex())
        return dict(text=show(data), hex=data.hex())
    n_off = max(0, hi - lo)
    magic = {}
    if not mod29:
        for name, m in MAGICS:
            if len(m) <= L:
                magic[name] = dict(count=counts[name], expected_by_chance=n_off * (L - len(m) + 1) / 256 ** len(m),
                                   kept=len(hits[name]), hits=hits[name])
    best_rows = []
    for sc, o, d in sorted(best, reverse=True):
        row = dict(score=sc, offset=o, **fmt(d))
        stream_i = _near_miss_stream(mod29, d if not mod29 else list(d))
        scored = score(stream_i)
        row['near_miss'] = bool(scored.get('near_miss'))
        row['near_miss_info'] = scored.get('near_miss_info') or {}
        row['readable'] = bool(scored.get('readable'))
        row['quad_pass'] = bool(scored.get('quad_pass'))
        best_rows.append(row)
    return dict(key=cfg['key'], op=op, offsets=[lo, hi], length=L, magic=magic,
                best_english=best_rows,
                longest_printable=[dict(run=r, offset=o, **fmt(d)) for r, o, d in sorted(runs, reverse=True)],
                near_miss_count=near_miss_count, near_miss_kept=len(near_misses), near_misses=near_misses,
                near_miss_polyalphabetic=near_miss_poly, near_miss_other=near_miss_other,
                readable_count=readable_count, quad_pass_count=quad_pass_count)
