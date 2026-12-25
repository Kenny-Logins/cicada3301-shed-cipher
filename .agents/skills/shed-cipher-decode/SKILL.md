---
name: shed-cipher-decode
description: Use when reading a hidden Shed Cipher message out of music or notes - an MP3/WAV, a MIDI file, or a CSV with a midi column (such as data/interconnectedness_notes.csv) - with shed_cipher/shed_extract.py.
---

# Decode the Shed Cipher

Run from the repo root. Input is chosen by extension: `.mid`/`.midi` (MIDI, exact), `.csv` with a `midi`
(or `pitch_midi`) column, anything else is treated as audio (needs ffmpeg).

```bash
python3 shed_cipher/shed_extract.py examples/shed_yougotit.mp3 --quiet-notes
python3 shed_cipher/shed_extract.py examples/shed_yougotit.mid --quiet-notes
python3 shed_cipher/shed_extract.py data/interconnectedness_notes.csv --quiet-notes
```

Expected summary lines:

- `examples/shed_yougotit.mid`: `anchor 774 ... Base32 mode backward: yougotitgreatjob  forward: gbwuupnf2pd7px7x`
- `data/interconnectedness_notes.csv`: `anchor 804 ... Base32 mode backward: nojwij3laqodjr6e  forward: fmyus4fesuixnnwr`

## Options

```bash
python3 shed_cipher/shed_extract.py data/interconnectedness_notes.csv --scan --quiet-notes   # every backward-ONION chain
python3 shed_cipher/shed_extract.py data/interconnectedness_notes.csv --anchor 804 --quiet-notes
python3 shed_cipher/shed_extract.py examples/shed_yougotit.mp3 --audio-method legacy --quiet-notes   # auto | model | legacy | sampled | mix
```

Without `--quiet-notes` the full list of MIDI pitches, note names and interval-mod-12 runes is printed.

## How the reading works

- Interval `x` = next MIDI note minus previous. `f = 7x mod 12`. If `f` is 0 or 6: rising = 1, falling = 0.
  Otherwise 1 if `f < 6`, else 0.
- A backward-ONION chain: intervals a, a-128, a-256, a-384, a-512 have mod 12 = 3 9 10 3 9 (O N I O N backwards).
- 8-bit mode: the 128 intervals before the lowest backward layer, 8 bits per byte, MSB first, 16 bytes.
- Base32 mode: 5 layers of 128 bits, XOR of each group of 8, read by columns, 16 chars of `a-z2-7`.

If no ONION chain is found it prints `No ONION marker chain found; nothing to read.` Report the full
output, including both Base32 directions and the 8-bit payload, and do not drop a reading because it
looks meaningless.
