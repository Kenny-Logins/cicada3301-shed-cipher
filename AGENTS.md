# AGENTS.md

Instructions for AI coding agents (and humans) working in this repository.

## What this project is

**The Shed Cipher** is Jon's (GitHub: Kenny-Logins) proof of concept that a message can be hidden in the
notes of a piece of music, using hand-doable rules, and read back out. It is a proof of concept, **not a
solution to Liber Primus**. The idea: Cicada 3301 released original music (*Interconnectedness*), so the
composition itself might carry part of the puzzle.

The Shed rule, applied to each signed interval `x` in semitones between consecutive melody notes (`x != 0`):

1. `f = (7 * x) mod 12` (the circle of fifths).
2. If `f` is 0 or 6, the bit is the direction: rising (`x > 0`) = 1, falling = 0.
3. Otherwise the bit is 1 if `f < 6`, else 0.

Octave jumps do not change the bit. Five intervals spaced 128 apart spell **O N I O N** read backwards
(interval mod 12 = 3 9 10 3 9); each starts a 128-interval layer. The 5 layers are split into 16 groups of
8 bits, each group XORed to 1 bit, and read down the layers to give 16 Base32 characters (onion alphabet
`a-z2-7`). There is also an 8-bit mode (16 ASCII bytes) that the embedder uses for testing.

**lpknife** (`lpknife/`) is a separate Swiss Army knife for testing ideas against the Liber Primus pages:
pick pages, chain transform steps, sweep settings and key offsets, score outputs, and log every output.

License: code is MIT (see `LICENSE`). The data files keep their own terms (see `data/README.md`).

### Audio files

The two Cicada 3301 MP3s, `lpknife/audio/761.MP3` and `lpknife/audio/Interconnectedness.mp3`, are tracked
in this repo so results can be reproduced; they are Cicada 3301's work, not covered by the MIT license.
Do not add, replace, re-encode or duplicate them, and do not commit any other MP3, WAV or large binary.
Generated audio goes to `shed_out/` (git-ignored) or a folder outside the repo.

## Repo map

| Path | What it is |
|---|---|
| `README.md` | Human overview and quick start |
| `requirements.txt` | numpy, scipy, soundfile, mido |
| `shed_cipher/shed_extract.py` | Reads MP3/WAV, MIDI or a CSV with a `midi` column, finds the backward-ONION chains, prints the 8-bit and Base32 readings |
| `shed_cipher/shed_embed.py` | Writes a 16-character message into a new song (MIDI, notes CSV, MP3, score) |
| `shed_cipher/shed_common.py` | Bit rule, ONION marker search, readings, audio/MIDI I/O |
| `shed_cipher/shed_pitch*.py` | Trained pitch reader used for audio input |
| `shed_cipher/shed_genre.py`, `shed_musical.py`, `shed_song.py` | Genre/vibe arrangements for the embedder |
| `examples/` | Songs with `yougotitgreatjob` hidden in the notes (MP3, MIDI, score PDF) |
| `data/` | `master.txt` (Liber Primus rune transcription), word list, `ngrams.npz`, `interconnectedness_notes.csv` (Jon's 942-note transcription) |
| `lpknife/lpknife.py` | lpknife command line: `run`, `list`, `log`, `ui`, `wizard`, `selftest`, `replay` |
| `lpknife/tried_log.json` | Persistent tried-methods log shared by CLI (`--skip-tried`, `log`) and Workbench UI |
| `lpknife/user_presets.json` | Server-side user-saved chain presets for the Workbench UI (separate from `tried_log.json`) |
| `workbench/` | Local LPKnife Workbench web UI (`server.py`, `static/{index.html,style.css,app.js,logo.png}`) |
| `lpknife/lpk/` | lpknife library (steps, engine, scoring, sweeps, wizard, selftest) |
| `lpknife/presets/` | JSON presets |
| `lpknife/plugins/` | Auto-loaded plugins: `example_plugin.py` (template), `unwrap_image.py` (step `unwrap_jpeg`) |
| `lpknife/unwrap_synth_test.py` | Synthetic test for the unwrap plugin |
| `lpknife/audio/` | The two Cicada MP3s used as key files |

External tools: `ffmpeg` (MP3 output/reading); `fluidsynth` + FluidR3_GM soundfont and `lilypond` only for
genre arrangements and scores. `pillow` is used by the unwrap plugin to try opening carved images.

## Setup

```bash
pip install -r requirements.txt
```

Run commands from the repo root unless a step says `cd lpknife`. lpknife reads `data/` from the repo
(override with `LPKNIFE_DATA`) and the MP3s from `lpknife/audio/` (override with `LPKNIFE_AUDIO`); their
sha256 is checked before use.

## Verified commands

### Shed cipher

```bash
# read the message out of the example song (MP3, MIDI) -> Base32 mode backward: yougotitgreatjob
python3 shed_cipher/shed_extract.py examples/shed_yougotit.mp3
python3 shed_cipher/shed_extract.py examples/shed_yougotit.mid --quiet-notes

# Jon's Interconnectedness transcription -> backward: nojwij3laqodjr6e  forward: fmyus4fesuixnnwr
python3 shed_cipher/shed_extract.py data/interconnectedness_notes.csv --quiet-notes

# every backward-ONION stride-128 chain, and a forced anchor
python3 shed_cipher/shed_extract.py data/interconnectedness_notes.csv --scan --quiet-notes
python3 shed_cipher/shed_extract.py data/interconnectedness_notes.csv --anchor 804 --quiet-notes

# hide a message (exactly 16 chars a-z and 2-7 in base32 mode), then read it back
python3 shed_cipher/shed_embed.py --mode base32 --message yougotitgreatjob --prefix mine
python3 shed_cipher/shed_extract.py shed_out/mine.mp3 --quiet-notes

# 8-bit ASCII mode (exactly 16 latin-1 chars); default message is @_Luke_Slytalker
python3 shed_cipher/shed_embed.py --mode ascii --message ABCDEFGHIJKLMNOP --prefix asc
python3 shed_cipher/shed_extract.py shed_out/asc.mid --quiet-notes

# arrangement in a genre; --outdir picks the output folder; --no-score skips lilypond
python3 shed_cipher/shed_embed.py --genre classical --vibe sad --mode base32 --message yougotitgreatjob --prefix mus --no-score
python3 shed_cipher/shed_embed.py --list-genres
python3 shed_cipher/shed_embed.py --list-presets folk
python3 shed_cipher/shed_embed.py --decoy --prefix decoy      # ONION markers kept, random bits
```

Genre arrangements write `<prefix>_melody.mp3` and `<prefix>_full.mp3` instead of `<prefix>.mp3`.
MIDI and CSV input read exactly; the audio reader is tuned to this kit's own renders.

### lpknife

```bash
cd lpknife
python3 lpknife.py --help
python3 lpknife.py run --help
python3 lpknife.py selftest                 # must end with: SELFTEST PASSED
python3 lpknife.py list steps               # every step and its parameters
python3 lpknife.py list steps xor           # one step
python3 lpknife.py list presets             # also: transforms, readings, scorers, pages
python3 lpknife.py wizard                   # interactive; saves to presets_user/<name>.json

python3 lpknife.py run --preset shed_notes --pages 37
python3 lpknife.py run --pages 37 --step "notes:of=index,prime" --step "intervals:style=raw,near" --step shed_bits --step "pack:offset=0..7" --controls 20
python3 lpknife.py run --pages 37 --step bytes:enc=translit_ascii --step "xor:file=761;offset=0..20"
python3 lpknife.py run --pages 37 --step bytes:enc=index_hex_text --sweep interconnectedness --sweep-offsets 3759000:3761000
python3 lpknife.py run --pages 29 --step bytes:enc=index_hex_text --step "xor:file=interconnectedness;offset=3759392" --rank magic
python3 lpknife.py replay lpk_runs/<folder> <id>      # recompute one logged result; prints "replay matches log: True"

# unwrap plugin (page 29 atbash, 761 at offset 935953 has a forward segment)
python3 lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text --step "xor:file=761;offset=935953" --step unwrap_jpeg --log all
python3 unwrap_synth_test.py                # must end with: SYNTHETIC PASS
```

Always quote a `--step` that contains `;`, otherwise the shell splits the command.

**Chain syntax.** Repeat `--step`; the order is the order of operations. Inside a step, `:` starts the
parameters and `;` separates them: `xor:file=761;offset=0..20`. A value is fixed (`b=3`), a comma list
(`of=index,prime`) or a range (`b=0..28`, `b=0..100/5`, inclusive). Comma lists and ranges are **swept**:
every combination is run, and several swept settings multiply. `+` joins several choices **inside one
value** where a step accepts it, for example `unwrap_jpeg:kinds=forward+reversed`, `kinds=all+boundary`,
`--letters gp+EO=IO`, `combine:other=61+29`, `--pages "61+29+37"`; it does not create a sweep.

Pages: `--pages 37`, `16-71`, `17,29,37`, `all`, `solved`, `unsolved`, `primes`, `"unsolved&primes"`,
`"unsolved,!37"`, `lp2:21`. Page numbers are `master.txt` numbers. Add `--concat`, `--runes 0:128`,
`--lines 2-4`, `--section 1`.

Output: each run writes a folder under `lpknife/lpk_runs/` (or `--out DIR`) with `summary.md`,
`results.jsonl` (every output when `--log all`), `top.json`, `config.json`; sweeps write `sweep.jsonl`.
Large runs ask first; `--dry-run` prints the estimate, `--yes` skips the question.

## Adding an lpknife step or plugin

Drop a `.py` file in `lpknife/plugins/`. Every `*.py` there not starting with `_` is imported automatically.
Follow `plugins/example_plugin.py`:

```python
from lpk.core import step

@step('mystep', 'substitution', params={'n': (1, 'amount')})
def mystep(s, n):
    """What it does."""
    return s.but(data=[(v + n) % 29 for v in s.data])
```

`step(name, group, accepts=('num',), params=None, fan=False)`. `accepts` lists input kinds
(`'num'`, `'bytes'`, `'bits'`, `'text'`). `params` maps each name to `(default, help)`. The function gets a
`Stream` (`kind`, `data`, `mod`, `seps`, `tag`, `page`) and returns a new one, usually `s.but(...)`.
With `fan=True` it returns a list of `(extra_params, Stream)`, one output per item (see `unwrap_jpeg`).
`"step"` is a reserved parameter name. Then check `python3 lpknife.py list steps mystep` and run it.

## Testing before commit

Both must pass before any commit that touches code:

```bash
cd lpknife && python3 lpknife.py selftest && python3 unwrap_synth_test.py
```

Also run the Shed extractor on an example and check the round trip if you touched `shed_cipher/`:

```bash
python3 shed_cipher/shed_extract.py examples/shed_yougotit.mid --quiet-notes   # Base32 mode backward: yougotitgreatjob
```

## Conventions

- Keep the repo lean. Do not add large binaries, WAVs, MP3s, rendered audio, run folders (`lpk_runs/`,
  `shed_out/`) or caches. `.gitignore` already covers `__pycache__/`, `*.pyc`, `shed_out/`, `lpk_runs/`,
  `presets_user/`.
- Do not add copies of the Cicada MP3s or change the ones in `lpknife/audio/`.
- Research notes, pass logs and analysis write-ups belong in the private research repo
  (Kenny-Logins/cicada3301-research), not here. This repo holds code, docs, data and examples.
- Keep README claims accurate: this is a proof of concept, not a Liber Primus solution.
- Commit as the repo owner does; do not force-push or delete history.

## Analysis rules (from Jon)

- Report raw outputs, strings and artifacts **in full**. Do not shorten, omit or hide them.
- Give chance baselines and shuffled-control comparisons **only as information**.
- Never discard or dismiss a result as worthless. A key can be anything; Jon decides what matters.
- Composer plausibility: any proposed encoding must be something a composer or puzzle maker could
  realistically create, and something a solver could reasonably find from the clues. It must be
  round-trippable: embeddable by the maker and recoverable by a solver. Prefer a short rule over a long
  stack of arbitrary steps that only works at one odd setting.
