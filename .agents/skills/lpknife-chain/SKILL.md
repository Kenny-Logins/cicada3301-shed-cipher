---
name: lpknife-chain
description: Use when building, running, sweeping or replaying lpknife transform chains on Liber Primus pages, XORing page bytes against the Cicada MP3s or other key files, or ranking outputs with a scorer such as magic.
---

# lpknife chains

Run from `lpknife/`.

```bash
python3 lpknife.py list steps                 # every step, parameters and accepted input kind
python3 lpknife.py list steps xor
python3 lpknife.py list presets
python3 lpknife.py run --preset shed_notes --pages 37
python3 lpknife.py run --pages 37 --step "notes:of=index,prime" --step "intervals:style=raw,near" --step shed_bits --step "pack:offset=0..7" --controls 20
python3 lpknife.py run --pages 37 --step atbash --step "stream:source=totient;start=0..28;op=sub,add;fskip=none,all"
python3 lpknife.py replay lpk_runs/<folder> <id>
```

## Syntax

- Repeat `--step`; order = order of operations.
- `name:param=value;param=value` - `:` starts parameters, `;` separates them. **Quote** any step with `;`.
- A value is fixed (`b=3`), a comma list (`of=index,prime`) or a range (`0..28`, `0..100/5`). Comma lists
  and ranges are swept; all combinations run.
- `+` joins choices inside one value where the step supports it (`kinds=forward+reversed`,
  `--letters gp+EO=IO`, `combine:other=61+29`, `--pages "61+29+37"`). It is not a sweep.
- Pages: `--pages 37 | 16-71 | 17,29,37 | all | solved | unsolved | primes | "unsolved&primes" | lp2:21`.
- Page numbering: master = image − 1 and LP2 page = image − 17 (so LP2 page = master − 16), where image is the number of the full scan NN.jpg. For example, image 38.jpg is master 37 and LP2 page 21. Master 1 is the exception: its text is printed on image 01.jpg (00.jpg is the cover and 02.jpg is the chapter title).
- Solved master pages (1–15, 72, 73) are excluded by default, with a notice. Add `--include-solved` to `run`, `replay`, `wizard` or `list` only when the user wants to include them. In the Workbench, use **Include solved pages**. Using solved pages as keys remains allowed.

## XOR against files and offset sweeps

```bash
python3 lpknife.py run --pages 37 --step bytes:enc=translit_ascii --step "xor:file=761;offset=0..20"
python3 lpknife.py run --pages 37 --step bytes:enc=index_hex_text --sweep interconnectedness --sweep-offsets 3759000:3761000
python3 lpknife.py run --preset xor_mp3 --dry-run        # both MP3s, 13 encodings, every offset: long
```

`xor` takes `file=` (`761`, `interconnectedness`, `hex:...`, or a path), `offset=`, `op=` (xor, add, sub),
`stride=`, `reverse=`. `--sweep` scans a key at every offset (`--sweep-op xor|add|sub|mod29_sub|mod29_add`).

## Scoring

`--rank quad|qstrict|words|cribs|printable|ioc|low_entropy|magic`. `magic` ranks by file signatures found
in the output bytes (longer signatures weigh more); `magic_list` in `results.jsonl` lists them.

```bash
python3 lpknife.py run --pages 29 --step bytes:enc=index_hex_text --step "xor:file=interconnectedness;offset=3759392" --rank magic --log all
```

`--controls N` adds shuffled-page controls as chance information.

Near-miss: garbled output whose IoC still looks English is tagged `NEAR-MISS`. `--near-miss` prints those outputs in full. The flag never drops a result. See `lpknife/README.md`.

## Output

A folder under `lpk_runs/` (or `--out DIR`): `summary.md`, `results.jsonl` (all outputs with `--log all`),
`top.json`, `config.json`; sweeps write `sweep.jsonl`. Use `--log all` when every output must be kept.
Report outputs in full; scores and chance comparisons are information only, never a reason to discard a result.
