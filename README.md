# 🦗 The Shed Cipher

[![CI](https://github.com/Kenny-Logins/cicada3301-shed-cipher/actions/workflows/ci.yml/badge.svg)](https://github.com/Kenny-Logins/cicada3301-shed-cipher/actions/workflows/ci.yml)

**A proof of concept, not a solution to Liber Primus.** I haven't solved it.

I've been chewing on this since 2019. Cicada 3301 gave us Liber Primus and also an original guitar piece, *Interconnectedness*. Why compose new music when any audio file can hide data? What if the composition itself is part of the puzzle?

So I tried to think like a composer. Before claiming someone *could* hide a message in the notes, I had to prove it: write one in by hand-doable rules, keep it sounding like music, and pull it back out. If the message lives in the notes, it survives a new instrument, a new file format, or being written down on paper.

## How it works

1. **Intervals.** Take each step between two notes, in semitones. Mod 12, that's one of the first 12 runes (F to J).
2. **Bits.** `f = (7 × interval) mod 12`, which is the circle of fifths. If `f` is 0 or 6, rising = 1 and falling = 0. Otherwise `f < 6` = 1, else 0. Octave jumps don't change the bit, so you can *shed* them. 😉
3. **ONION markers.** Five intervals, 128 apart, spell **O N I O N** reading backwards. Each one starts a 128-interval layer.
4. **Layered reading.** Split each of the 5 layers into 16 groups of 8 bits, XOR each group to 1 bit, and read down the layers: 16 Base32 characters. There's also an 8-bit mode for plain ASCII (my own extension, for testing). lpknife can read the same layers as Base64 or Base85 too.

On my transcription of *Interconnectedness*, this reads `nojwij3laqodjr6e` backward and `fmyus4fesuixnnwr` forward. I don't know that those mean anything. Challenge my transcription and my assumptions.

AI agents: see [AGENTS.md](AGENTS.md) for commands, testing and conventions.

## What's here

| Folder | What's in it |
|---|---|
| `shed_cipher/` | Embedder (`shed_embed.py`), extractor (`shed_extract.py`) and the composer code behind them |
| `examples/` | Songs with `yougotitgreatjob` hidden in the notes (MP3, MIDI, score) |
| `lpknife/` | A Swiss Army knife for testing ideas against the Liber Primus pages. [Its README](lpknife/README.md) |
| `workbench/` | Local Cicada 3301 web UI for LPKnife with visual chain builder and persistent tried-methods log. [Its README](workbench/README.md) |
| `data/` | Rune transcription, word list, letter frequencies, my note transcription. [Credits](data/README.md) |
| `transparent_pages/` | RGBA PNGs of the 75 Liber Primus scans with the paper made clear, used by the Workbench overlay |

## Quick start

You need Python 3, and `ffmpeg` for MP3s. Run these from the repo folder.

```bash
pip install -r requirements.txt

# pull the message out of the example song
python3 shed_cipher/shed_extract.py examples/shed_yougotit.mp3      # look for: yougotitgreatjob

# hide your own (16 characters, a-z and 2-7), then read it back
python3 shed_cipher/shed_embed.py --mode base32 --message yougotitgreatjob --prefix mine
python3 shed_cipher/shed_extract.py shed_out/mine.mp3

# the Interconnectedness reading
python3 shed_cipher/shed_extract.py data/interconnectedness_notes.csv

# Liber Primus toolkit
python3 lpknife/lpknife.py selftest
python3 lpknife/lpknife.py ui      # launch local web workbench at http://127.0.0.1:3301
python3 lpknife/lpknife.py wizard
python3 lpknife/lpknife.py run --preset shed_notes --pages 37
```

Add `--genre classical --vibe sad` to `shed_embed.py` for a real arrangement. That needs `fluidsynth` with the FluidR3_GM soundfont, plus `lilypond` if you want the score.

The audio reader is tuned to this kit's own renders. Live recordings are untested, and there's no checksum, so one misread note can change the output. MIDI reads exactly.

## Liber Primus page numbers

Page numbering: master = image − 1 and LP2 page = image − 17 (so LP2 page = master − 16), where image is the number of the full scan NN.jpg. For example, image 38.jpg is master 37 and LP2 page 21. Master 1 is the exception: its text is printed on image 01.jpg (00.jpg is the cover and 02.jpg is the chapter title).

The Workbench uses the first existing image folder in this order: `LPKNIFE_IMAGES`, `../images/scream314/assets/2014/liber-primus-complete` (relative to the repository root), then `<repo>/images/liber-primus-complete/`. If none exists, it downloads the images into `<repo>/images/liber-primus-complete/` (gitignored).

Solved master pages (1–15, 72, 73) are excluded from LPKnife runs unless you pass `--include-solved` or check **Include solved pages** in the Workbench. See [lpknife/README.md](lpknife/README.md#solved-page-guard).

## Credits and further reading

*761.MP3* and *Interconnectedness.mp3* in `lpknife/audio/` are Cicada 3301's work, not mine. They're included so results can be reproduced.

My SHED CIPHER thread: https://x.com/_luke_slytalker/status/2136017138011754974

## License

Code is MIT licensed (see [LICENSE](LICENSE)). The two Cicada 3301 MP3s and the data files keep their own terms.
