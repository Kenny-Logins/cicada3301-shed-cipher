#!/usr/bin/env python3
"""
Shed Cipher EXTRACTOR.

  python shed_extract.py shed_test.mp3      # audio (wav/mp3/...) -> notes -> Shed read
  python shed_extract.py shed_test.wav
  python shed_extract.py shed_test.mid      # MIDI -> notes -> Shed read
  python shed_extract.py table.csv          # CSV with a 'midi' column (e.g. ../data/interconnectedness_notes.csv)
  python shed_extract.py X.mid --scan       # report every stride-128 backward-ONION chain

For each backward-ONION marker chain (top anchor a; markers a, a-128, a-256, a-384, a-512 = O N I O N) it prints:
  - 8-bit mode: the 128 intervals immediately before the lowest backward layer (intervals a-767 .. a-640),
    one bit per interval in time order, 8 bits per byte MSB first -> 16 bytes
  - Base32 80-bit mode : backward and forward from each anchor,
    XOR of each group of 8 interval bits, 5 layers read by columns -> 16 Base32 chars
"""
import argparse, csv, os, sys
from collections import Counter
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shed_common as sc


AUDIO_METHOD = 'auto'      # set from the command line in main()


def load_notes(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in ('.mid', '.midi'):
        return [(t, m) for t, m in sc.skyline(sc.read_midi(path))], 'MIDI'
    if ext == '.csv':
        rows = list(csv.DictReader(open(path)))
        key = 'midi' if 'midi' in rows[0] else 'pitch_midi'
        tkey = 'time_s' if 'time_s' in rows[0] else ('start_s' if 'start_s' in rows[0] else None)
        return [(float(r[tkey]) if tkey else float(i), int(round(float(r[key])))) for i, r in enumerate(rows)], 'CSV'
    if AUDIO_METHOD in ('auto', 'model'):
        # default: trained pitch reader (shed_pitch.py); the older detectors are fallbacks if it finds no ONION chain
        import shed_pitch
        notes = [(t, m) for t, m, f in shed_pitch.audio_to_notes_model(path)]
        if AUDIO_METHOD == 'model' or sc.find_marker_chains(sc.intervals([m for _, m in notes])):
            return notes, 'audio (pitch model)'
    if AUDIO_METHOD == 'legacy':
        return [(t, m) for t, m, f in sc.audio_to_notes(path)], 'audio (legacy YIN)'
    if AUDIO_METHOD == 'sampled':
        return [(t, m) for t, m, f in sc.audio_to_notes_sampled(path, lo=50)], 'audio (sampled-guitar detector)'
    if AUDIO_METHOD == 'mix':
        return [(t, m) for t, m, f in sc.audio_to_notes_sampled(path, lo=52)], 'audio (sampled-guitar detector, mix)'
    notes = [(t, m) for t, m, f in sc.audio_to_notes(path)]
    if sc.find_marker_chains(sc.intervals([m for _, m in notes])):
        return notes, 'audio (legacy YIN)'
    # fallback for sampled-instrument renders (ringing notes defeat YIN)
    alt = [(t, m) for t, m, f in sc.audio_to_notes_sampled(path, lo=50)]
    # melody+accompaniment mix: accompaniment notes (<= D3 = 50) can be picked up as melody notes.
    # --style musical keeps the melody at E3 (52) or above, so recovered notes <= D#3 indicate a mix;
    # retry with the melody floor at E3.
    if any(m <= 51 for _, m in alt):
        mix = [(t, m) for t, m, f in sc.audio_to_notes_sampled(path, lo=52)]
        if sc.find_marker_chains(sc.intervals([m for _, m in mix])):
            return mix, 'audio (sampled-guitar detector, mix mode: melody floor E3; legacy YIN found no ONION chain)'
    if sc.find_marker_chains(sc.intervals([m for _, m in alt])):
        return alt, 'audio (sampled-guitar detector; legacy YIN found no ONION chain)'
    return notes, 'audio (legacy YIN; no detector found an ONION chain)'


def read_block8(d, a):
    lo = a - 767
    if lo < 0:
        return None, None, None
    idx = list(range(lo, a - 640 + 1))
    bits = [sc.shed_bit(d[i]) for i in idx]
    return idx, bits, sc.bits_to_bytes(bits)


def report_chain(d, a):
    anchors = [a - 128 * k for k in range(5)]
    print('\n=== chain: top anchor interval %d; anchors %s; runes %s' % (
        a, anchors, ' '.join(sc.RUNES[d[x] % 12] for x in anchors)))
    idx, bits, by = read_block8(d, a)
    block = None
    if by is None:
        print('  8-bit mode: not enough intervals before the lowest layer (needs interval %d >= 0)' % (a - 767))
    else:
        print('  8-bit mode: data block = intervals %d..%d (the 128 intervals before the lowest backward layer, which starts at %d)' % (
            idx[0], idx[-1], a - 639))
        print('    bits  %s' % ''.join(map(str, bits)))
        for g in range(16):
            b = bits[8 * g:8 * g + 8]
            print('    byte %2d  %s  0x%02x  %s' % (g, ''.join(map(str, b)), by[g], sc.show_bytes(by[g:g + 1])))
        print('    bytes %s  -> %s' % (by.hex(), sc.show_bytes(by)))
        block = by
    b32 = {}
    for step, dname in [(-1, 'backward'), (1, 'forward')]:
        if step == 1 and anchors[0] + 127 >= len(d):
            print('  Base32 mode %s: not enough intervals after the top anchor' % dname); continue
        txt, bits80, rows, raw = sc.read_base32(d, anchors, step)
        print('  Base32 mode, read %s from each anchor:' % dname)
        for k, (anc, r) in enumerate(zip(anchors, raw)):
            print('    layer %d anchor %3d bits %s' % (k + 1, anc, ''.join(map(str, r))))
        print('    XOR-of-8 matrix (rows = layers 1..5):')
        for r in rows:
            print('      %s' % ' '.join(map(str, r)))
        print('    80 bits column order: %s' % bits80)
        print('    Base32 id (%s): %s   hex %s' % (dname, txt, hex(int(bits80, 2))[2:].zfill(20)))
        b32[dname] = txt
    return block, b32


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('input')
    ap.add_argument('--scan', action='store_true', help='report every backward-ONION stride-128 chain found')
    ap.add_argument('--anchor', type=int, default=None, help='force the top anchor interval index')
    ap.add_argument('--quiet-notes', action='store_true')
    ap.add_argument('--audio-method', choices=['auto', 'model', 'legacy', 'sampled', 'mix'], default='auto',
                    help='audio note detection: auto = trained pitch reader (shed_pitch.py), then legacy YIN and the '
                         'sampled-guitar detector only if it finds no ONION chain; model / legacy / sampled / mix = '
                         'force that one reader')
    a = ap.parse_args()
    global AUDIO_METHOD
    AUDIO_METHOD = a.audio_method
    notes_t, kind = load_notes(a.input)
    notes = [m for _, m in notes_t]
    d = sc.intervals(notes)
    print('input: %s (%s)' % (a.input, kind))
    print('notes recovered: %d   intervals: %d   zero intervals: %d' % (len(notes), len(d), sum(1 for x in d if x == 0)))
    if not a.quiet_notes:
        print('MIDI pitches: ' + ' '.join(map(str, notes)))
        print('note names:   ' + ' '.join(sc.note_name(m) for m in notes))
        print('interval mod 12 runes: ' + ' '.join(sc.RUNES[x % 12] for x in d))
    chains = sc.find_marker_chains(d)
    print('\nbackward-ONION marker chains (intervals a, a-128, a-256, a-384, a-512 = O N I O N; backward layers fit): top anchors %s'
          % (chains or 'none'))
    if a.anchor is not None:
        chains = [a.anchor]
    if not chains:
        print('No ONION marker chain found; nothing to read.')
        return
    todo = chains if a.scan else [chains[-1]]
    results = []
    for anc in todo:
        results.append((anc,) + report_chain(d, anc))
    print('\n=== SUMMARY ===')
    for anc, block, b32 in results:
        print('anchor %d  8-bit mode: %s  | Base32 mode backward: %s  forward: %s' % (
            anc, sc.show_bytes(block) if block is not None else 'n/a', b32.get('backward'), b32.get('forward')))
    if not a.scan and results[-1][1] is not None:
        print('\nPAYLOAD (8-bit mode): %s' % sc.show_bytes(results[-1][1]))


if __name__ == '__main__':
    main()
