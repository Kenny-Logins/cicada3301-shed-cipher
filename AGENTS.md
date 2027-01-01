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
| `requirements.txt` | numpy, scipy, soundfile, mido, Pillow |
| `shed_cipher/shed_extract.py` | Reads MP3/WAV, MIDI or a CSV with a `midi` column, finds the backward-ONION chains, prints the 8-bit and Base32 readings |
| `shed_cipher/shed_embed.py` | Writes a 16-character message into a new song (MIDI, notes CSV, MP3, score) |
| `shed_cipher/shed_common.py` | Bit rule, ONION marker search, readings, audio/MIDI I/O |
| `shed_cipher/shed_pitch*.py` | Trained pitch reader used for audio input |
| `shed_cipher/shed_genre.py`, `shed_musical.py`, `shed_song.py` | Genre/vibe arrangements for the embedder |
| `examples/` | Songs with `yougotitgreatjob` hidden in the notes (MP3, MIDI, score PDF) |
| `data/` | `master.txt` (Liber Primus rune transcription), word list, `ngrams.npz`, `interconnectedness_notes.csv` (Jon's 942-note transcription) |
| `lpknife/lpknife.py` | lpknife command line: `run`, `list`, `log`, `ui`, `wizard`, `selftest`, `replay`, `stack`, `crib`, `seqid`, `modelfit`, `search`, `runkey`, `cluster` |
| `lpknife/tried_log.json` | Persistent tried-methods log shared by CLI (`--skip-tried`, `log`) and Workbench UI |
| `lpknife/user_presets.json` | Server-side user-saved chain presets for the Workbench UI (separate from `tried_log.json`) |
| `workbench/` | Local LPKnife Workbench web UI (`server.py`, `static/{index.html,style.css,app.js,logo.png}`) |
| `transparent_pages/` | 75 RGBA PNGs (`00.png`–`74.png`) of the Liber Primus scans with paper made clear |
| `workbench/make_transparent_pages.py` | Rebuilds `transparent_pages/` from the JPG scans |
| `lpknife/lpk/` | lpknife library (steps, engine, scoring, near-miss IoC flag, sweeps, wizard, selftest, per-loop skip stack) |
| `lpknife/lpk/stack.py` | Public API: `per_loop_skip_stack`, `rank_per_loop_skip_stack` |
| `lpknife/lpk/crib.py` | Crib dragging and key forensics (`crib_drag_pages`, `drag_crib`) |
| `lpknife/lpk/seqid.py` | Sequence identifier (`identify`); OEIS subset in `lpknife/data/` (CC BY-SA 4.0) |
| `lpknife/lpk/search.py` | Unknown-key search: hill climbing / simulated annealing, null comparison |
| `lpknife/lpk/search_spaces.py` | Pluggable key spaces for search |
| `lpknife/lpk/search_score.py` | Fast quadgram fitness for search |
| `lpknife/lpk/search_cli.py` | `search` CLI subcommand |
| `lpknife/stack_synth_test.py` | Tests for the per-loop skip stack |
| `lpknife/crib_synth_test.py` | Tests for crib dragging, key forensics and seqid |
| `lpknife/lpk/fingerprint.py`, `lpk/models.py`, `lpk/modelfit.py` | Cipher-model fit tests: fingerprints, synthetic cipher models, percentile/z fit |
| `lpknife/modelfit_synth_test.py` | Tests for cipher-model fit |
| `lpknife/search_synth_test.py` | Tests for unknown-key search |
| `lpknife/runkey_texts/` | Public-domain running-key texts; drop a `.txt` to add one |
| `lpknife/lpk/runkey.py`, `runkey_lib.py`, `continue_key.py`, `cluster.py` | Running-key sweep, library, cross-page continuation, page clustering |
| `lpknife/lpk/nearmiss_stats.py` | Near-miss counts, null expected counts, Poisson/Bonferroni comparison |
| `lpknife/runkey_synth_test.py` | Tests for running keys, continuation and clustering |
| `lpknife/nearmiss_count_synth_test.py` | Tests for near-miss counts, chance expectation and the solved-page guard |
| `lpknife/presets/` | JSON presets |
| `lpknife/plugins/` | Auto-loaded plugins, listed below |
| `lpknife/plugins/example_plugin.py` | Template plugin (step `mirror_pairs`) |
| `lpknife/plugins/unwrap_image.py` | Carves forward, reversed and inverted JPEGs (step `unwrap_jpeg`) |
| `lpknife/plugins/comprehensive_music.py` | Maps runes to musical values and uses scales as keys (steps `dyad`, `prime_interval`, `midi_map`, `harmonic_pair`, `scale_key`, `rune_scale`) |
| `lpknife/plugins/music_analysis.py` | Analyses note transcriptions: pitch sets, scale events, motifs, tritones, controls and transcription stability |
| `lpknife/plugins/scale_degrees.py` | Loads note CSVs and converts notes to musical scale degrees (steps `notes_csv`, `scale_fit`, `scale_degrees`, `radix_pack`) |
| `lpknife/music_synth_test.py` | Synthetic test for the music analysis plugin |
| `lpknife/scale_synth_test.py` | Synthetic test for the scale degrees plugin |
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
python3 lpknife.py run --pages 70-74 --step atbash --include-solved   # opt in to already-solved pages
python3 lpknife.py run --pages 37 --step reverse --near-miss         # print near-miss outputs in full

# per-loop skip multi-key stack (keys/modes/offsets joined with +)
python3 lpknife.py run --pages 37 --step "stack:keys=SHEDOUROWN+SHEDOUROWN;modes=sub+add;offsets=0+3;policy=every;r=0" --near-miss
python3 lpknife.py stack --pages 65 --keys SHEDOUROWN+SHEDOUROWN --modes sub+add --offsets 0+3 --policy every --r 0 --baseline 200 --seed 3301
python3 stack_synth_test.py                 # must end with: SYNTHETIC PASS

# crib dragging, key forensics, sequence identifier
python3 lpknife.py crib --pages 37 --crib WELCOME --modes sub --baseline 200 --seed 3301
python3 lpknife.py seqid 2 3 5 7 11 13 17
python3 lpknife.py crib --pages 4 --crib WISDOM --include-solved
python3 crib_synth_test.py                  # must end with: SYNTHETIC PASS

# cipher-model fit tests (fingerprint + synthetic models; solved pages stay guarded)
python3 lpknife.py modelfit --pages unsolved --samples 80 --seed 3301
python3 lpknife.py modelfit --pages 37 --fingerprint-only
python3 lpknife.py modelfit --pages unsolved --samples 80 --seed 3301 --leak-samples 24
python3 modelfit_synth_test.py              # must end with: SYNTHETIC PASS

# unknown-key search (hill climbing / simulated annealing)
python3 lpknife.py search --pages 16-20 --space vigenere --length 7 --mode sub --restarts 16 --iters 2000 --seed 3301 --nulls 8
python3 lpknife.py search --profile --space vigenere --length 7
python3 search_synth_test.py                # must end with: SYNTHETIC PASS

# running-key library, continuation, clustering
python3 lpknife.py runkey --list
python3 lpknife.py runkey --pages 37 --texts liber_al --modes sub --skip none --baseline 4 --stride 20
python3 lpknife.py runkey --pages 69 --texts kjv_genesis --baseline 0 --near-miss-top 20 --near-miss-nulls 4096 --near-miss-min-null-hits 20 --near-miss-nulls-max 262144 --seed 3301
python3 lpknife.py cluster --pages unsolved
python3 lpknife.py run --pages 16+17 --continue-key --step "vigenere:key=DIVINITY;op=sub"
python3 runkey_synth_test.py                # must end with: SYNTHETIC PASS
python3 nearmiss_count_synth_test.py        # must end with: SYNTHETIC PASS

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
`"unsolved,!37"`, `lp2:21`. Page numbers are `master.txt` numbers.

Page numbering: master = image − 1 and LP2 page = image − 17 (so LP2 page = master − 16), where image is the number of the full scan NN.jpg. For example, image 38.jpg is master 37 and LP2 page 21. Master 1 is the exception: its text is printed on image 01.jpg (00.jpg is the cover and 02.jpg is the chapter title).

Solved master pages (1–15, 72 and 73) are excluded by default from runs, sweeps, the wizard, page listing, replay and the Workbench, with a notice naming the excluded pages. Pass `--include-solved` to `run`, `replay`, `wizard` or `list`, or check **Include solved pages** in the Workbench, to include them. The selftest opts in explicitly to verify known solutions. Solved pages may still be used as keys. See [lpknife/README.md](lpknife/README.md#solved-page-guard).

The Workbench uses the first existing image folder in this order: `LPKNIFE_IMAGES`, `../images/scream314/assets/2014/liber-primus-complete` (relative to the repository root), then `<repo>/images/liber-primus-complete/`. If none exists, it downloads the images into `<repo>/images/liber-primus-complete/` (gitignored).

Add `--concat`, `--runes 0:128`,
`--lines 2-4`, `--section 1`.

Output: each run writes a folder under `lpknife/lpk_runs/` (or `--out DIR`) with `summary.md`,
`results.jsonl` (every output when `--log all`), `top.json`, `config.json`; sweeps write `sweep.jsonl`.
Large runs ask first; `--dry-run` prints the estimate, `--yes` skips the question.

**Near-miss flag.** Every scored output is checked for garbled text (quad below −6.20) whose IoC still looks English. Matching rows are tagged `NEAR-MISS ioc=…` with a hint (`transposition`, `substitution`, or `polyalphabetic`). The English band is calibrated from solved Liber Primus plaintext and Gutenberg letter counts; that calibration is not a scan of solved pages, and the solved-page guard is unchanged. Length below 50 is not flagged. Bits are packed, hex is decoded, and non-letter bytes use byte-level IoC/entropy against an English-ASCII calibration. Offset sweeps (`--sweep`) are scored the same way. `--near-miss` prints every flagged output in full; the run always prints the count. Nothing is dropped. Workbench results show the same badge and a **Near-misses only** filter. The CLI and Workbench share `lpk.engine.execute_and_score`.

**Readable.** `score()`, the near-miss detector, `--sweep`, `runkey`, `stack` and `search` all use `lpk.nearmiss.is_readable`. Length ≥ 100: quad ≥ −6.20 **and** English-like IoC (`|z_english| ≤ 3` and `z_random ≥ 3`). Length 50–99: the same IoC gate **and** quad ≥ −6.10. Length < 50: the length-aware quad threshold in `lpk.nearmiss` (calibrated so random streams of that length pass < 1e-4). `quad_pass` is the separate quad-only count (quad ≥ −6.20). A readable output is not a near-miss.

**Running-key near-miss counts.** `runkey` counts every near-miss per page, text, mode and skip, split into polyalphabetic vs other. `--near-miss-top N` (default 20; 0 = all) prints and saves that many flagged decrypts in full. `--near-miss-nulls N` (default 4096; 0 = skip) is the starting shuffled-ciphertext sample **per (mode, skip) variant**. Each variant uses that exact mode and skip handling. Sampling continues until `--near-miss-min-null-hits` (default 20) or `--near-miss-nulls-max` (default 262144), seed `--seed` (default 3301). The `all` row expected count is the sum of the per-variant expected counts. The all-row decision is a parametric bootstrap over each variant's own Beta posterior, not a pooled binomial. The table reports observed count, expected count, ratio, raw p-value, and Bonferroni-corrected p-value. Bonferroni covers every page/text pair, every mode/skip variant, and the combined all row (alpha 0.05). Labels are `consistent with chance` or `above chance`. If the cap is reached with 0 null hits, the 95% upper-bound logic is kept and the report says the cap was reached. `--out` writes `near_miss_report.json` and `near_miss_report.tsv`. Motivation: page 69 × KJV Genesis printed one near-miss while 259 of 848,307 outputs were flagged. See `lpknife/README.md`.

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
`"step"` is a reserved parameter name. A step name that duplicates an existing step raises `ValueError`; loading stops and the original step is kept. To reuse another plugin's helpers, use `lpk.core.load_plugin('name')`, which loads each plugin only once. Then check `python3 lpknife.py list steps mystep` and run it.

## Testing before commit

All of these must pass before any commit that touches code:

```bash
cd lpknife && python3 lpknife.py selftest && python3 unwrap_synth_test.py && python3 music_synth_test.py && python3 scale_synth_test.py && python3 stack_synth_test.py && python3 crib_synth_test.py && python3 modelfit_synth_test.py && python3 search_synth_test.py && python3 runkey_synth_test.py && python3 nearmiss_count_synth_test.py
```
Also run `python3 workbench/test_overlay_export.py`, `python3 workbench/test_overlay_layers.py` and `python3 workbench/test_transparent_pages.py` from the repo root.

From the repo root, `python3 run_all_tests.py` runs the selftest plus every `*_synth_test.py` and `test_*.py` it finds (CI uses the same runner).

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
