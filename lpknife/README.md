# lpknife: a Liber Primus solving Swiss Army knife

Pick pages, chain steps in the order you want, scan any setting over a list or range, and get every output back in full.

## Setup

    pip install numpy pillow   # pyyaml too, only if you want YAML presets
    cd lpknife
    python lpknife.py selftest # solved pages must come out rank 1
    python lpknife.py wizard   # menu driven, saves your choices as a preset
    python ../run_all_tests.py # selftest plus every *_synth_test.py and test_*.py

The wordlist, quadgram table and master.txt are read from ../data (the repo's data folder), or set LPKNIFE_DATA.
The MP3 key files are in lpknife/audio/ (761.MP3 and Interconnectedness.mp3; or set LPKNIFE_AUDIO). Their sha256 is checked before use.

## Page 37, all options

    python lpknife.py run --preset page37_deep                      # about 2,100 outputs plus 10 shuffles; add --yes to skip the question
    python lpknife.py run --preset xor_mp3 --yes                    # both MP3s, 13 byte encodings, every offset (roughly 25-30 min on one core)
    python lpknife.py run --preset mod29_mp3 --yes                  # runes +/- MP3 bytes mod 29, every offset
    python lpknife.py run --preset mod29_mp3 --sweep-op mod29_add --yes
    python lpknife.py run --preset shed_layers_concat               # the 5 x 128 reading needs 640+ intervals, so pages are joined

page37_deep does not include the MP3 sweeps or the joined-page layered reading; that is why they are separate lines.

## Choosing pages

    --pages 37            one page
    --pages 16-71         range
    --pages 17,29,37      list
    --pages unsolved      also: all, solved, primes, "unsolved&primes", "unsolved,!37"
    --pages lp2:21        by LP2 page number (LP2 page = image − 17; LP2 page 0 = image 17 = master 16)
    --concat              join the selected pages into one stream
    --runes 0:128         rune slice;  --lines 2-4;  --section 1

Page numbers are master.txt page numbers. master = image − 1 and LP2 page = image − 17 (so LP2 page = master − 16), where image is the number of the full scan NN.jpg. For example, image 38.jpg is master 37 and LP2 page 21. Master 1 is the exception: its text is printed on image 01.jpg (00.jpg is the cover and 02.jpg is the chapter title).

### Solved-page guard

Solved master pages (1–15, 72 and 73) are excluded by default from every page selection: `all`, `solved`, `primes`, ranges, exclusion lists such as `!37`, explicit lists and joined pages. This applies to `run` (including presets, dry runs and offset sweeps), `list pages`, the wizard, `replay` and Workbench runs, including Rune Select input. Excluded pages are named in a one-line notice.

    python lpknife.py run --pages 70-74 --step atbash --include-solved
    python lpknife.py replay lpk_runs/<folder> <id> --include-solved

Add `--include-solved` to include them for that command. The Workbench has an **Include solved pages** checkbox, off by default (API field `"include_solved": true`). The wizard asks whether to include excluded solved pages and defaults to no. The opt-in is not saved by the wizard, and saved presets or earlier runs do not enable it: pass the flag each time. If no pages remain, nothing is run and the command says so (the CLI exits with status 1). Replaying a recorded result that contains any solved page requires the opt-in, because removing pages would change that result.

Using a solved page's text **as a key** remains allowed, for example `stream:source=page;key=72` or `combine:other=72`. The guard only concerns the pages being scanned or decrypted. Browsing pages in the Workbench and reading previously saved logs are also still possible. The selftest explicitly opts in to verify known solutions.

## Building a chain

Repeat --step; the order is the order of operations. A value can be fixed (b=3), a list (b=1,5,7) or a range (b=0..28, b=0..100/5).
Several scanned settings multiply.

    python lpknife.py run --pages 37 --step "notes:of=index,prime" --step "intervals:style=raw,near" --step shed_bits --step "pack:offset=0..7" --controls 20
    python lpknife.py run --pages 37 --step atbash --step "stream:source=totient;start=0..28;op=sub,add;fskip=none,all"
    python lpknife.py run --pages 17 --step "vigenere:key=DIVINITY,INSTAR;fskip=beam"
    python lpknife.py run --pages 37 --step bytes:enc=translit_ascii --step "xor:file=761;offset=0..2000"
    python lpknife.py run --pages 37 --step bytes:enc=index_hex_text --sweep interconnectedness --sweep-offsets 3759000:3761000
    python lpknife.py list steps             # every step and its parameters
    python lpknife.py list readings          # or transforms, scorers, presets, pages

## Mask, filter, regroup and read

The chain *page runes -> mask or filter -> regroup and read* is two order steps.

* `mask` keeps part of the stream. `mask` is an integer read as a `width`-bit pattern, leftmost bit first (757 = `001011110101`),
  a literal bit string (`001011110101` or `bits:101`), `primes` (keep prime positions, 1-based) or `list:3-5-7` (explicit 1-based positions).
  `phase` (0..width-1) shifts where the pattern starts, `keep=1|0` picks which bit value is kept (for `primes`/`list`, `keep=0` keeps the others),
  `reverse_bits=true` reverses the pattern (2228 <-> 721), and `unit=rune|word|line` puts one mask bit on each rune, word or line.
  Word and line breaks are carried across dropped runes, so later steps still see them.
* `group` regroups what is left for reading: `size=N` (fixed blocks), `by=word|line` (the original word or line breaks over the kept runes),
  or `columns=N` with `read=rows|cols` (write into a grid, read it back by rows or columns). The output text shows the group breaks.

Mask and phase can be scanned like any other setting (`mask=757,721,2228,3301`, `phase=0..11`). Both steps appear in the wizard's step list.

    python lpknife.py run --pages 65 --step "mask:mask=757;phase=10;keep=0" --step "stream:source=prime_minus_1;op=add" --step "group:by=word"
    # 29 runes kept; text: EA P REA T THEOANG S OEN IAN EOF MEO OE NG NIAD E R GOEUS
    python lpknife.py run --pages unsolved --step "mask:mask=757,721,2228,3301;phase=0..11;keep=0,1" --step "stream:source=prime_minus_1;op=add,sub"

## Where bits go in the chain

A chain has up to five stages: **numbers** (runes 0..28, primes or notes) -> **mix** (keys, XOR, combine) ->
**bits** -> **regroup** -> **read** (runes, ASCII, notes, or a text encoding). Bit width steps go after the mixing and before
the reading. regroup writes every item with w_in bits, joins them, and cuts the string into w_out-bit numbers (1 to 32).
w_in is 5 for runes, 4 for notes and 8 for bytes unless you set it. Every setting can be a list or range.

    # 1. runes -> 5-bit -> 7-bit ASCII
    python lpknife.py run --pages 37 --step "regroup:w_in=5;w_out=7;offset=0..6;out=bytes"
    # 2. runes XOR a song -> 12-bit numbers -> notes -> intervals
    python lpknife.py run --pages 37 --step "xor:file=761;offset=0..200;m=29" --step "regroup:w_in=5;w_out=12" --step "xmody:y=12" --step intervals
    # 3. runes -> 6,7,8-bit numbers -> back to runes (mod 29)
    python lpknife.py run --pages 37 --step "regroup:w_in=5;w_out=6,7,8;offset=0..4;out_order=msb,lsb" --step "xmody:y=29" --step runes
    # 4. runes -> notes -> Shed bits -> every final encoding
    python lpknife.py run --pages 37 --step notes --step intervals --step shed_bits --step "textenc:encoding=base32,base64,ascii85,b85,hex,raw;offset=0..7"

Other depth and width controls: pack (width, offset, msb, invert), blk (size, width, msb), bits (width) and
shed_layers (layers = depth, size = layer length, group = bits XORed into one, direction, order, spacing, width, encoding).

## Final text encodings

textenc and shed_layers take encoding=base32 (default, onion alphabet), base64, ascii85 (Adobe style), b85 (RFC 1924,
the git alphabet), hex or raw. The grouping follows the choice: 5 bits per base32 character, 6 per base64, 4 per hex.
Both base85 forms first make bytes, then turn each 4 bytes into 5 characters; a short last block gives fewer. A final group
that is too short is dropped (no padding). The 80-bit layered Shed result is 16 base32, 13 base64, 13 base85 characters,
20 hex digits or 10 bytes. textdecode reads any of them (except raw, which is already bytes) back into bytes.

    python lpknife.py run --preset shed_notes                       # all encodings, bit offsets 0-7
    python lpknife.py run --preset shed_layers_concat --yes         # base32; add more after encoding= in the preset

## Letter swaps (V/U, K/C, ...)

The runes have one sign for several spellings. Two ways to handle it:

* **For matching words** (changes scores, not text): --letters gp, placed conceptually right before scoring. Dictionary words,
  Cicada vocabulary and output are all rewritten the same way first, so DIUINITY counts as DIVINITY. quad is not changed.
* **As a chain step** (changes the text): --step "letterswap:pairs=V=U,K=C" (mode=swap exchanges both ways). It outputs text, so put it at the
  end of the chain.
* **In a key word**: vigenere has keyswap=, for example keyswap=ING=NG or IO=IA, applied before the word becomes runes.

Named tables: uv (V=U), kc (K=C, Q=C), zs (Z=S), ng (ING=NG), io (IO=IA), eo (EO=IO), gp (all of these except eo), all.
Join with +, e.g. gp+EO=IO. Pairs apply left to right, so put EO=IO before IO=IA.

## Combining pages and streams

Was DIVINITY used by combining pages? No. On pages 2-3 (03.jpg and 04.jpg) the word DIVINITY is a Vigenere key
(shifts 6,19,28,19,20,19,13,3), with plaintext F left unenciphered. Pages 13-14 (14.jpg-15.jpg) use the word
FIRFUMFERENFE the same way. No solved page in the table this repo uses is solved by mixing two pages. lpknife can try it:

    --pages "61+29+37"                                  join pages in the order written, then run the chain
    --step "combine:other=29;mode=sub"                  this page minus page 29, rune by rune (page as key)
    --step "combine:other=29;mode=add,sub,beaufort,xor"
    --step "combine:other=29;mode=interleave;block=1..5"
    --step "combine:other=61+29;mode=concat"            also prepend
    --step "stream:source=page;key=29;op=sub;fskip=all" page as key, with F-skip and resets

other can be a page number (scan 16..71), pages joined with +, file:761, file:interconnectedness, file:path or hex:...
offset= starts further into the other stream. Put more steps after combine to mix the result with something else:

    # two pages, then a song at one offset, or at every offset
    python lpknife.py run --pages 37 --step "combine:other=29;mode=add" --step "xor:file=761;offset=1000;op=sub"
    python lpknife.py run --pages 37 --step "combine:other=29;mode=add" --sweep 761,interconnectedness --sweep-op mod29_sub --yes
    python lpknife.py run --pages 37 --step bytes:enc=translit_ascii --step "combine:other=29;mode=xor" --sweep 761 --yes

In shuffled controls only the starting page is shuffled; the other page or file stays as it is.

## Primes up to 3301

There are exactly 464 primes up to 3301 (3301 is the 464th), and 464 = 16 x 29, so they fill a table of 16 rows by 29
columns. The selftest checks the count. That the table fits is arithmetic; whether it was meant as a key is what these
steps let you test. Everything below can be done with the written table by hand, and each says whether it can be reversed.

| step | what you do by hand | reversible |
|---|---|---|
| primegrid | a row is the key: subtract, add or Beaufort, mod 29 (or 12, 256). rowmode: fixed, cycle, diag, line, word, page | yes |
| primesub | sort a row's 29 primes (by mod 29, mod 12, last digit or gap): a shuffled rune alphabet | yes |
| primeperm | the same sort order shuffles positions (blocks of 29, or 29 columns) | yes |
| primelookup | rune v picks the v-th prime of a row, reduced mod m | no (runes collide) |
| stream source=primes3301 / primes3301_rev / gaps3301 | the whole list as a running key, any start | yes |
| primeoffset | primes are positions in a file: use those bytes as key, take them, or book (rune picks the prime) | add/sub/xor yes |

layout=16x29 (rows of 29), 29x16 (rows of 16 written left to right) or columns (the 16x29 table turned on its side).
value=value, gap or index. primesub and primeperm use 16x29 only. F-skip for primegrid is none or all; for a beam search use
stream source=primes3301 with start=29*row (it runs on into the next row).

    python lpknife.py run --preset prime3301 --pages 29,37,61 --yes
    python lpknife.py run --preset bit_widths --pages 37

## Presets

| name | what it scans |
|---|---|
| circle_of_fifths_scan | k*x+b mod 29 (k = 7, 5, 17, 12), mod 12 on notes, fifths-based Shed bits |
| xmody_scan | (a*x+b) mod y on index and prime values |
| shed_notes | runes to notes, intervals, Shed rule, bit offsets 0-7, every final encoding |
| shed_layers_concat | full layered Shed reading at every anchor over the joined unsolved pages |
| vigenere_totient | word keys and totient / prime keystreams, F-skip variants |
| xor_mp3 | 13 byte encodings XOR both MP3s at every offset |
| mod29_mp3 | rune values minus MP3 bytes mod 29 at every offset |
| prime3301 | the 16 x 29 prime table: rows as keys, alphabets, lookups, shuffles, running key, file positions |
| bit_widths | re-cut runes into other bit widths, read as runes, ASCII, notes or prime-table input |
| page37_deep | 17 chains: affine, Atbash+shift, word keys, keystreams, autokey, order tricks, Shed readings, hex keys |

Use a preset on other pages with --pages, for example --preset page37_deep --pages 17,29,37. Copy a JSON file in presets/ to make your own.

## Output

Each run makes a folder under lpk_runs/ with:

* summary.md: top results per scorer, with full text and hex
* results.jsonl: every output with its exact settings (sweeps: sweep.jsonl)
* top.json, config.json

Recompute any hit: python lpknife.py replay lpk_runs/<folder> <id>

Logs stop at 200 MB (--max-log-mb to raise it, --log top to skip the full log). Large runs ask before starting;
--dry-run only prints the estimate. In a sweep, signature COUNTS are complete and every 4+ byte signature hit is stored
(up to 5,000 per type), while 2-3 byte signatures store the first 100 to 200 hits (--max-hits).

## Reading the scores

Scores only sort results; nothing is thrown away. --controls N shuffles the page's runes N times and runs the same scan,
so you can see how often chance does as well, both for the same settings and for the best of all settings.
With many settings, something will always look a bit English. A dictionary word here and there is common.

### Near-miss flag (English-like IoC, garbled text)

IoC does not change under transposition or monoalphabetic substitution. If an output is still garbled (quadgram score below the lead line, −6.20) but its IoC looks like English, the chain may be one step short. LPKnife tags that pattern `NEAR-MISS`. The tag is a hint, not a verdict, and it never hides or drops an output.

The English IoC band is measured, not guessed:

* **29-rune Gematria Primus:** decrypted plaintext of the known solved pages (used only as calibration data). Combined IoC is about 1.78; windowed spread is measured at length 80 and scaled by `1/sqrt(n)`.
* **Latin letters:** IoC from the Gutenberg unigram counts already stored in `data/ngrams.npz` (about 1.74). Spread comes from the same solved-page plaintext after Gematria Primus transliteration.
* **Random baseline:** IoC 1.0, with spread measured on random streams of the same alphabet.

A flag requires length at least 50, IoC at least 3 random-spreads above 1.0, IoC within 3 English spreads of the calibrated mean, and a poor quadgram score. Readable English is not a near-miss. Each flagged row also reports `z_random` and `z_english`. Hints (labelled as hints): matching unigrams → transposition; English-like IoC with a mismatched labelled profile → substitution or shift; English-like IoC by column at a small period → leftover polyalphabetic layer.

Bits, hex and raw bytes are covered where that is meaningful. Bit streams are packed to bytes and hex is decoded first. If the payload is letter-like, the Latin detector runs on those letters. Otherwise byte-level IoC and entropy are compared with an English-ASCII calibration measured from solved-page Latin (and Gutenberg letter counts mapped onto A–Z bytes). Offset sweeps (`--sweep`) score every candidate offset the same way and report `Near-misses: N`, split into polyalphabetic and other hints; `--near-miss` prints the stored sweep hits in full. Running-key sweeps count every near-miss and compare the count with a shuffled-ciphertext null; see [Running-key near-miss counts versus chance](#running-key-near-miss-counts-versus-chance).

```bash
python3 lpknife.py run --pages 37 --step reverse --near-miss
python3 lpknife.py log list --near-miss
```

Every run prints `Near-misses: N`. `--near-miss` prints every flagged output in full. `results.jsonl`, `sweep.jsonl`, `summary.md` and `replay` carry the same tag. Near-miss recipes are also written to the tried log with `near_miss: true`, distinct from LEAD/DEAD; the verdict is unchanged. Using solved pages as calibration data does not change the solved-page guard: solved master pages 1–15, 72 and 73 stay excluded from runs unless `--include-solved` is passed.

Composer plausibility: a good candidate is a method a composer or puzzle maker could actually use to hide the message, and that
a solver could reasonably find from clues. A long stack of arbitrary steps that only works with one odd setting is worth less
than a short rule, even if its score is higher.

## Per-loop skip multi-key stack

A stack applies keyed loops in sequence: key 1 turns the page into out1, key 2 turns out1 into out2, and so on.
Each loop has its own mode (`sub` = c−k, `add` = c+k, `beaufort` = k−c, all mod 29), its own rotation offset, and its own key.
Keys may repeat, for example a self-stack of `SHEDOUROWN` twice.

Skip rule: one rune value `r` (any of the 29). Whenever a loop's **own input** rune equals `r`, that rune is copied unchanged
and that loop's key does not advance. The test is fresh on each loop, so a skipping stack cannot be collapsed into one key.
Policies: `none`, `every` (every loop), `first` (loop 1 only), `last` (last loop only).

Optional transform before loop 1: `atbash` (28−x) or `caesar` shift `s`. `--new-index0` sets `r` to the rune that maps to
index 0 after that transform (0 with no transform, 28 after Atbash, (−s) mod 29 after Caesar `s`). Skip still compares each
loop's input to that `r`.

Public Python API (from `lpknife/`):

```python
from lpk.stack import per_loop_skip_stack, rank_per_loop_skip_stack

result = per_loop_skip_stack(
    runes, keys, modes='sub', offsets=0, skip_rune=0, policy='every',
    transform='none', caesar=0, new_index0=False, seps=None,
)
# result['final'], result['stages'], result['iocs'] (IoC ×29 of every stage),
# result['quad'], result['score'] (full LPKnife score, including NEAR-MISS)

ranked = rank_per_loop_skip_stack(
    runes, keys, modes='sub', offsets=0, policy='every', transform='none',
    caesar=0, new_index0=False, skip_runes=None, trials=1000, seed=3301, page=None, seps=None,
)
# ranked['stat'] is max quad over r; ranked['z'] and ranked['percentile'] compare that
# statistic with random keys of the same lengths, modes, policy and transform.
```

Chain step (Workbench palette, group **key**):

```bash
python3 lpknife.py run --pages 37 --step "stack:keys=SHEDOUROWN+SHEDOUROWN;modes=sub+add;offsets=0+3;policy=every;r=0..28" --near-miss
```

Join loop values with `+`. A comma still sweeps, so `keys=FIND,DIVINITY` tries two separate one-key stacks.
The step returns the final runes, so `--rank`, the usual scorers and the NEAR-MISS flag apply.

Dedicated sweep with intermediate IoC, full raw text, and a random-key baseline:

```bash
python3 lpknife.py stack --pages 65 --keys SHEDOUROWN+SHEDOUROWN --modes sub+add --offsets 0+3 --policy every --r 0 --baseline 200 --seed 3301
python3 lpknife.py stack --pages 65,71 --keys DIVINITY+FIND --modes sub+sub --policy every --r all --baseline 1000 --seed 3301 --rank z
```

`--r all` prints every skip rune in full. `--baseline N` (default 1000) draws N random stacks matched in key lengths, modes,
skip policy and first transform; each random stack is scored with the same max-over-r rule as the real keys. Ranking uses
the per-page z-score or percentile, because short pages have a wider random spread. `--seed` makes the baseline reproducible.
The solved-page guard still applies: masters 1–15, 72 and 73 are excluded unless `--include-solved` is passed.
Chance baselines are information only. Nothing is dropped.

```bash
python3 stack_synth_test.py    # must end with: SYNTHETIC PASS
```

## Crib dragging, key forensics, and sequence identification

Slide a crib across a page (or a set of pages). At each position and mode (`sub` = c−k, `add` = c+k, `beaufort` = k−c, mod 29) LPKnife derives the key segment the crib implies. Word separators can be ignored (`--align any`), used as start positions (`--align word`), or required to match the crib's spaces (`--phrase`). `--fskip all` treats `--skip-rune` (default 0 = F) as a pass-through that does not advance the key.

Default cribs: A WARNING, WELCOME, PILGRIM, INSTAR, DIVINITY, CIRCUMFERENCE, PRIMES, TOTIENT, KOAN, PARABLE, EMERGE, SACRED, WISDOM, THE. Supply your own with `--crib`.

Each derived key is scored for constant / repeating / arithmetic structure, sequence-identifier hits, English-ness and prime-value readings, and agreement with neighbouring placements. Ranking uses a z-score and p-value against random keys of the **same length**, so a long crib is not favoured just for being long. Scores never drop a placement.

The solved-page guard applies: masters 1–15, 72 and 73 stay excluded unless `--include-solved` is passed. Solved plaintext may still be used as test data.

```bash
python3 lpknife.py crib --pages 37 --crib WELCOME --modes sub,add,beaufort --baseline 400 --seed 3301
python3 lpknife.py crib --pages unsolved --cribs default --fskip none,all --out /tmp/crib_unsolved
python3 lpknife.py crib --pages 4 --crib WISDOM --include-solved
python3 lpknife.py seqid 2 3 5 7 11 13 17
python3 lpknife.py seqid --mod 29 1 2 4 6 10 12 16
python3 lpknife.py run --pages 37 --step "crib_drag:crib=WELCOME;mode=sub;pos=0"
```

Python API (from `lpknife/`):

```python
from lpk.crib import crib_drag_pages, drag_crib, DEFAULT_CRIBS
from lpk.seqid import identify

result = crib_drag_pages('37', cribs=['WELCOME'], modes=['sub'], baseline_trials=400, seed=3301)
# result['placements'] every placement; result['ranked'] by surprise_z; nothing dropped
print(identify([2, 3, 5, 7, 11, 13])['matches'][0])
```

`seqid` matches offsets, mod m, first differences and ratios against primes, prime gaps, φ(n), φ(p), primes−1, Fibonacci/Lucas, squares/triangulars, GP prime values and running sums, digits of π/e/φ/√2, and a bundled OEIS subset (`lpknife/data/oeis_subset.txt.gz`, CC BY-SA 4.0; see `lpknife/data/README.md`).

```bash
python3 crib_synth_test.py    # must end with: SYNTHETIC PASS
```

## Cipher-model fit tests

Rule a cipher hypothesis in or out without knowing the key, by comparing statistics. The real ciphertext is fingerprinted (IoC ×29, doublet rate, difference rates, periodic IoC for periods 1–30, Kasiski repeat spacings, unigram flatness, word lengths). Each model then encrypts English, transliterated to Gematria Primus, at the same length and page structure, many times with a seed. The report gives, per statistic, the real page's percentile and z-score in that model's distribution, a combined fit score, and flags when a model cannot reproduce a key feature such as the doublet rate. Scores and flags are information only; every model and every number is kept.

Solved Liber Primus plaintext is used only as calibration / test English, not as a scan. Page sweeps go through the solved-page guard: masters 1–15, 72 and 73 stay excluded unless `--include-solved` is passed.

```bash
python3 lpknife.py modelfit --pages unsolved --samples 80 --seed 3301
python3 lpknife.py modelfit --pages 37 --fingerprint-only
python3 lpknife.py modelfit --pages unsolved --models otp,vigenere_p1,stack --samples 40 --seed 3301
python3 lpknife.py modelfit --pages 37 --step atbash --samples 40
python3 modelfit_synth_test.py    # must end with: SYNTHETIC PASS
```

Python API (from `lpknife/`):

```python
from lpk.fingerprint import fingerprint
from lpk.modelfit import run_modelfit
from lpk.models import register_model, english_corpus

fp = fingerprint(runes, seps=seps, page=37)
report = run_modelfit(pages='unsolved', samples=80, seed=3301)
```

`--plaintext solved|words|both` chooses the English source (`solved` = decrypted solved-page plaintext; `words` = `data/american-english` transliterated with `key_to_indices`). `--step` adds a chain model that applies those LPKnife steps to the plaintext as the encipher. `--per-page` fits every selected page as well as the pooled corpus. `--out DIR` writes `modelfit.json` and `modelfit.txt`.

Doublet-avoiding models start from OTP, prime, totient or ciphertext-autokey streams and then apply collision skip, collision increment (+1 or a random nonzero shift), or forbidden-key generation. Partial versions leak a would-be doublet with probability `leak`; `--leak-samples` sweeps the leak grid and estimates the best-fitting leak. Playfair-style no-double digrams and Enigma-style derangements are included as literature comparisons (Playfair: Wikipedia / Army polygraphic manual; Enigma: reflector never maps a letter to itself). The report also lists every surviving doublet with neighbours, separators and boundaries, null tests, and near-doublet rates (difference ±1 and lag-2 equality). `--fingerprint-only` still prints the anatomy. `--no-leak-sweep` skips the leak search.

## Unknown-key search (hill climbing / simulated annealing)

Today a chain can only try keys from lists. `search` looks for keys LPKnife does not already have. It hill-climbs (random restarts) or anneals a fitness built from the quadgram scorer, with optional crib and word bonuses. Ranking, NEAR-MISS flags and null comparisons are information only; every kept plaintext is printed in full.

Key spaces: `vigenere` (periodic, modes `sub`/`add`/`beaufort`/`all`), `substitution` (monoalphabetic over the 29 runes), `columnar` (key length or range), `sub_trans` (substitution then columnar), `autokey` (unknown primer), `stack` (per-loop skip stack with unknown short keys; `--r all` searches the skip rune).

```bash
python3 lpknife.py search --pages 16-20 --space vigenere --length 7 --mode sub --restarts 16 --iters 2000 --seed 3301 --nulls 8
python3 lpknife.py search --pages 16-20 --space substitution --method sa --word-bonus 0.001 --restarts 20 --iters 8000 --seed 3301
python3 lpknife.py search --pages 16 --space columnar --length 4..8 --restarts 16 --iters 800 --seed 3301
python3 lpknife.py search --pages 16 --space autokey --length 5 --source cipher --mode sub
python3 lpknife.py search --pages 16 --space stack --length 3 --loops 1 --policy every --r all
python3 lpknife.py search --profile --space vigenere --length 7
python3 lpknife.py search --list-spaces
```

`--length` may be a range (`4..8`). `--method hc` is hill climbing; `--method sa` is simulated annealing (`--schedule geometric|linear`, `--t0`, `--tmin`, `--alpha`). `--workers` splits independent restarts across processes. `--time` is an optional seconds budget per restart. `--seed` makes a run reproducible. `--nulls N` reruns the same search on N shuffles of the ciphertext and reports z and percentile for the best real fitness. The solved-page guard still applies: masters 1–15, 72 and 73 are excluded unless `--include-solved` is passed.

Each run writes `lpk_runs/search-TIMESTAMP/` (`config.json`, `results.jsonl` with every restart best, `top.json`, `summary.md`) and logs the kept solutions to the tried log.

Python API (from `lpknife/`):

```python
from lpk.search import search_runes, search_pages, profile_search

result = search_runes(runes, space='vigenere', length=7, mode='sub', method='hc',
                      restarts=16, iters=2000, seed=3301, top_k=5)
pages = search_pages(pages='16-20', space='substitution', method='sa', seed=3301, nulls=8)
print(profile_search('vigenere', length=7)['keys_per_second'])
```

```bash
python3 search_synth_test.py    # must end with: SYNTHETIC PASS
```

## Running-key library, key continuation, and page clustering

Public-domain texts live in `runkey_texts/`. Each file is transliterated to Gematria Primus indices. Drop another `.txt` in that folder to add a key. `lp_solved` is the known solved Liber Primus plaintext, used only as a key source. Cicada 2012-2014 puzzle messages are omitted because they are not clearly public domain. Source and licence notes are in `runkey_texts/catalog.json`.

```bash
python3 lpknife.py runkey --list
python3 lpknife.py runkey --pages unsolved --texts all --modes sub,add,beaufort --skip none,f --stride 1 --baseline 20 --seed 3301 --workers 4
python3 lpknife.py runkey --pages 37 --texts liber_al --modes sub --skip none --baseline 4
python3 lpknife.py run --pages 37 --step "runkey:text=emerson_self_reliance;offset=0..50;op=sub;skip=none"
python3 lpknife.py run --pages 16+17+18 --continue-key --step "runkey:text=liber_al;offset=0;op=sub"
python3 lpknife.py stack --pages 16+17 --keys DIVINITY --modes sub --policy none --continue-key
python3 lpknife.py cluster --pages unsolved
python3 runkey_synth_test.py    # must end with: SYNTHETIC PASS
```

The sweep scores every offset (or every `--stride` offsets) for each text, mode and skip setting. `--skip f` leaves ciphertext F unchanged and does not advance the key. Ranking uses a shuffled copy of the same key, same length, same max-over-sweep rule, and reports a per-page z-score and percentile. Baselines are information only. Every scored offset is kept in the sweep arrays; the CLI prints the top decrypts in full.

### Running-key near-miss counts versus chance

A single top near-miss hid how common the flag is. On master page 69 against KJV Genesis, one printed near-miss (Beaufort, offset 111836, quad −6.5593, IoC 1.0467, period-3 column IoC 1.394, polyalphabetic hint) sat among 259 flagged outputs out of 848,307 decrypts for that page/text pair. An earlier offline all-pages scan reported 0 readable decrypts because that scan never passed quadgram scores into its classifier (`quads=None`, so every output was treated as garbled). That 0 is not a result from this scorer. Per-page flag rates ran from about 5×10⁻⁶ (page 51) to about 8×10⁻³ (pages 65, 67 and 71). Those short pages raise 20–28k non-polyalphabetic flags against every text, which tracks the page's own rune statistics. Per text the rate is flat at about 0.08%.

`runkey` now counts every near-miss, not only the top-scoring one.

```bash
python3 lpknife.py runkey --pages 69 --texts kjv_genesis --modes sub,add,beaufort --skip none,f --baseline 0 --near-miss-top 20 --near-miss-nulls 4096 --seed 3301 --out /tmp/rk69
```

* `--near-miss-top N` prints and saves the top N near-miss decrypts per page and text, ranked by quadgram (default 20). `0` keeps every flagged decrypt. Counts are always complete.
* `--near-miss-nulls N` is the starting null sample **per (mode, skip) variant** (default 4096, seed `--seed`, default 3301). `0` skips the null sample. Each variant is sampled with that exact mode and skip handling (same active-rune mask / F handling, same length scoring). Sampling continues in seeded batches until that variant's null near-miss hit count reaches `--near-miss-min-null-hits` (default 20) or the sample reaches `--near-miss-nulls-max` (default 262144). Shuffle batches are shared across variants that are still sampling. The report prints each variant's final `n`, null hits, and whether the cap was reached.
* Readable, everywhere in LPKnife (`score()`, the near-miss detector, `--sweep`, `runkey`, `stack` and `search`), is `lpk.nearmiss.is_readable`. Length at least 100 needs **both** quad ≥ −6.20 **and** English-like IoC (`|z_english| ≤ 3` and `z_random ≥ 3`; byte streams also need English-like entropy). Length 50 to 99 needs the same IoC gate **and** quad ≥ −6.10. Lengths shorter than 50 use the length-aware quad thresholds, calibrated so uniform random streams of that length pass less than 1 in 10,000. GP thresholds run from −3.712752 at length 8 to −5.972669 at length 49; Latin thresholds run from −4.205675 at length 8 to −7.032917 at length 49. Lengths below 8 have no quadgram score and are not readable. `quad_pass` is the old quad-only count (quad ≥ −6.20) and stays visible beside readable. Skip-F decrypts are scored at the full page length, including the copied F runes. A readable output is not a near-miss.
* Counts are split by hint: `poly` is the polyalphabetic hint; `other` is transposition, substitution or unknown.
* The table reports, for each page/text pair and each mode/skip variant: outputs, `quad_pass`, readable decrypts, near-miss counts, that variant's null sample size and null hits, expected count = variant_null_rate × variant_outputs, the decision expected count, ratio = observed / expected, the raw decision p-value, and the Bonferroni-corrected p-value. Readable is compared with the same per-variant nulls.
* The per-variant decision test is the conditional binomial test: given the total hits in the sweep and that variant's null sample, and assuming one shared rate, the observed count is binomial with success probability `outputs / (outputs + null_n)`. That accounts for uncertainty in the estimated null rate. The Poisson tail is printed as information and treats the expected count as known.
* The `all` row expected count is the **sum of the per-variant expected counts**. The all-row decision is a parametric bootstrap: each variant's null rate is drawn from its own Beta(hits+1, n−hits+1) posterior, then a Poisson count is drawn for that variant's output count. The p-value is the share of 20,000 seeded draws whose simulated total is at least the observed total. The all row does not pool null hits across unequal sample sizes.
* Bonferroni covers every test in the run: each page/text pair, each mode/skip variant, and the combined all row. Alpha is 0.05. A row is labelled `above chance` only when observed exceeds expected and the corrected p-value is below 0.05. Otherwise it is labelled `consistent with chance`. If sampling hits the cap with 0 null hits, the point expected count is 0 and the significance decision uses a 95% upper bound on the null rate (`expected_decision`); the report says the cap was reached.
* Cost: each variant draws its own adaptive null sample, so a run with 3 modes and 2 skips does about 6 times the null work of one shared sample. Shared shuffle batches keep the extra cost to the decrypt-and-score step. A variant whose null flag rate already reaches 20 hits inside the starting 4096 stops there. A rarer rate continues up to 262,144 decrypts for that variant.
* `--out DIR` writes `near_miss_report.json`, `near_miss_report.tsv` and `near_misses.jsonl` with every count and the kept decrypts in full.

Chance figures are information only. Raw decrypts stay in the report. The reusable counters and expectation rows live in `lpk.nearmiss_stats` for the generic `--sweep` command, stack ranking and unknown-key search. Generic `--sweep` now also splits its near-miss count into polyalphabetic and other; a per-page null rate for `--sweep` is not wired yet (TODO). Stack and search still flag kept results and can call the same helpers.

`--continue-key` joins the selected pages in order and lets the keystream continue instead of restarting on each page. Separators stay on their pages. A skip rune still does not consume a key symbol after the join. `run --continue-key` does the same for keyed chain steps. `stack --continue-key` continues each loop key across the join.

`cluster` groups pages by IoC, periodic IoC, doublet rate, unigram and difference profiles, plus pairwise cross-IoC / Friedman-style comparisons. It prints the assignments, the full pairwise matrix, and a short report.

Solved master pages 1-15, 72 and 73 stay excluded from `runkey` and `cluster` unless `--include-solved` is passed. Using solved plaintext as a key is allowed.

## Adding your own step

Drop a .py file in plugins/ (see plugins/example_plugin.py):

    from lpk.core import step

    @step('mystep', 'substitution', params={'n': (1, 'amount')})
    def mystep(s, n):
        """What it does."""
        return s.but(data=[(v + n) % 29 for v in s.data])

Step names must be unique. Registering a step whose name is already used raises a `ValueError`, stops loading and keeps the original step. Any steps registered earlier by that failing plugin are removed. Rename the new step to fix the conflict. Plugins that reuse another plugin should load it with `lpk.core.load_plugin('name')`, which loads each plugin only once.

## Unwrapping hidden images (plugin unwrap_image.py)

plugins/unwrap_image.py adds the step unwrap_jpeg (bytes input). It cuts out JPEGs the way the 2014 Cicada dump had to be unwrapped:

* forward: FF D8 FF ... FF D9
* reversed: D9 FF ... FF D8 FF, then the segment is reversed
* inverted: 00 27 00 ... 00 26, then every bit of the segment is flipped
* boundary: the 2014 boundary FF D9 FF D8 FF, its reverse FF D8 FF D9 FF, and its inverse 00 26 00 27 00

Each carved segment is walked marker by marker (defined markers C0-C2, C4, DB, DD, DA, FE, E0-EF; whether each
declared length fits; whether it reaches SOS) and tried with PIL. The step fans out one output per segment,
already unwrapped, and its tag says kind@start-end, length, valid and opens.

    python lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text \
        --step "xor:file=interconnectedness;offset=0..1000" --step unwrap_jpeg --log all

Parameters: kinds=all (default; or boundary, or e.g. forward+reversed), ends=first (nearest end) | all (every end),
min_len=4, keep=segments | report (report leaves the input unchanged and lists the records in the tag).
From Python: carve(data, kinds, ends) returns the records (kind, start, end, length, raw_hex, hex, walk, valid, opens).
Synthetic check: python unwrap_synth_test.py

4-byte pairs: a footer can share the header's last FF, giving FF D8 FF D9 (stored as D9 FF D8 FF when reversed,
00 27 00 26 when inverted). These 4-byte pairs are carved too, and min_len=4 keeps them. When such a pair is the
nearest end of a header and a later footer follows, ends=first also keeps the segment up to that later footer, so
nothing carved before is lost. On range options: start=after leaves only the last byte (D9), and start=after with
stop=before_footer, or stop=before_footer alone (FF D8), leaves less than min_len, so those cuts are dropped unless
min_len is lowered. start=-N, stop=len:N past the pair, and stop=eof work as for any other segment.
Boundaries are unchanged. Note that the boundary FF D9 FF D8 FF contains D9 FF D8 FF (a reversed 4-byte pair) in its
last 4 bytes, and FF D8 FF D9 FF contains FF D8 FF D9 in its first 4, so with kinds=all+boundary those spots give the
boundary record plus one 4-byte segment record. The inverted boundary 00 26 00 27 00 adds no segment.

### Ranges: start and stop somewhere other than the header and footer

By default each segment runs from its header through its footer. The range options let you cut out only part of
that, or keep reading past the footer, so you can grab data between markers without taking all of it.

* start=header (default, the header is included)
* start=after: begin right after the 3-byte header (FF D8 FF, or 00 27 00 when inverted)
* start=+N or start=-N: N bytes after or before the header start (start=5 means +5)
* start=abs:N: begin at absolute position N
* stop=footer (default, the footer is included)
* stop=before_footer: end just before the 2-byte footer
* stop=len:N: take exactly N bytes from the start point
* stop=bytes:HEX: end at the first occurrence of these bytes at or after the start point. The match is left out
  by default; add :include to keep it (stop=bytes:FFD9:include). If the bytes never occur, the cut runs to the end.
* stop=abs:N: end before absolute position N; stop=abs:N:include ends after it
* stop=eof: everything from the start point to the end of the stream
* stop=next_header: end just before the next header of the same kind (or the end of the stream if there is none)
* skip=N: move the start point N more bytes forward
* max_len=N: keep at most N bytes

Orientation: all offsets are counted in the unwrapped view, read the way the image reads. For forward segments
that is the input as is. For inverted segments it is the input with every bit flipped, which has the same
positions. For reversed segments it is the whole input reversed, so positions run from the end of the input:
unwrapped position u = length - 1 - input position, and "forward" means toward the start of the input.

Records: start/end are the span in the input that the cut came from (start inclusive, end exclusive), as before.
ustart/uend are the cut in unwrapped coordinates. seg_start/seg_end and useg_start/useg_end are the full
header-to-footer segment in input and unwrapped coordinates. stop_found is false when a bytes: or next_header
stop was not found. With any range option set, each output tag adds seg<start>-<end> and u<ustart>-<uend>.
A cut shorter than min_len is dropped. Range options do not change boundary records.
Values can be swept with commas, as usual:

    python lpknife.py run --pages 29 --step bytes:enc=index_hex_text \
        --step xor:file=interconnectedness;offset=0..1000 --step unwrap_jpeg:start=after;stop=bytes:FFD9 --log all
    ... --step unwrap_jpeg:start=after;stop=eof
    ... --step unwrap_jpeg:stop=len:16,len:32,len:64
    ... --step unwrap_jpeg:kinds=reversed;start=-4;stop=next_header
    ... --step unwrap_jpeg:start=after;stop=before_footer;keep=report

## Limits

* Page transcription is only as good as master.txt.
* fskip=beam is a search that picks the most English-like F choices, so it can flatter a wrong key. Compare with controls.
* quad uses only the first letter of multi-letter runes (TH = T).
* reset=word and reverse word units break at word marks; a line break alone does not end a word for reset=word.
* Signatures of 2-3 bytes (gzip, ID3, BZh, JPEG) appear constantly by chance; the summary shows the expected count beside each.
* The words score on rune text counts overlapping sub-words. ioc and low_entropy rankings are topped by degenerate outputs such as all F.
* Shuffled controls do not apply to sweeps (the expected-by-chance column is the comparison there).
* Runs keep one page's outputs in memory; very large scans are better split by page.
* Unknown-key search can overfit: a high quadgram score on a short page is not a solve. Compare with the shuffled-ciphertext null. First-letter quadgrams cannot tell N from NG or O from OE; `--word-bonus` helps with that. Rare runes (appearing once or twice) may stay ambiguous.

## Workbench Web UI

LPKnife includes a local, offline-first web front end in `../workbench/` backed directly by the `lpk` Python package (no extra dependencies beyond Python 3.10+ stdlib and `numpy`).

Launch with one command from the repository root:

```bash
python lpknife/lpknife.py ui
```

(Or `python workbench/server.py`.) Open **http://127.0.0.1:3301**.

What it provides:
- **Visual Module Chain Builder & Sweep Runner** with a searchable, drag-and-drop module palette (plus 1-tap `+` and `↑`/`↓` controls for phones), flow connectors, live per-stage output previews, and a categorized **Preset Library** (7 verified Known Solves, Theoretical chains, Tried-Log Leads, and User Saved presets persisted in `lpknife/user_presets.json` with save/rename/delete/export/import).
- **Bundled Runic Font (Zero Boxes):** Ships **Noto Sans Runic** (SIL OFL 1.1, `workbench/static/fonts/OFL.txt`), verified to cover all 29/29 Gematria Primus runes across every rune view.
- **Quadgram Score Calibration Bar** marking Random (−7.45) and Solved p72 (−5.62) alongside the run's best score, plus CSV/JSON export.
- **Near-miss badge and filter** for garbled outputs whose IoC still looks English (hint only; every output stays listed).
- **Full Raw Output Inspector** with side-by-side **Rune · Latin · Gematria Prime Value** views preserving word and line breaks, plus step-by-step chain traces.
- **Page Explorer**, **CLI Run Viewer**, **Research Notebook**, and an interactive **Gematria Primus Calculator**.

Interactive UI sweeps are capped at 5,000 combinations per request; use the CLI for larger scans.

## Persistent Tried-Methods Log (`tried_log.json`)

Both the CLI and Workbench share a single persistent tried-methods log at `lpknife/tried_log.json` (override with `LPKNIFE_TRIED_LOG` or `--tried-log`).

### Design & Format

Each evaluated recipe is normalized to a canonical JSON structure (ordered pages, ordered steps with sorted parameters and defaults filled, plus slice/letter options) and hashed with SHA-256 (16-char hex ID). Each entry in `tried_log.json` stores:

- `hash`: deterministic 16-char SHA-256 ID of the canonical recipe
- `recipe`: canonical `{pages, steps, ...}` object
- `recipe_cli`: copy-pasteable `lpknife.py run ...` command
- `first_tried`, `last_tried`, `runs`: ISO-8601 timestamps and run count
- `best_score`, `metric`, `scores`: quadgram and auxiliary metrics
- `top_plaintext`: complete raw plaintext output (never truncated or deleted)
- `verdict` (`lead` | `dead` | `untested`), `verdict_source` (`auto` | `user`), `notes`

Auto verdicts use the calibration scale (information only):
- `lead`: `quad >= -6.20` or any Cicada crib / file signature hit
- `dead`: `quad < -6.80` with no crib/signature hits and few dictionary words
- `untested`: borderline scores between `-6.80` and `-6.20`

Manual verdicts set by the user are never overwritten by future auto-runs. Nothing is ever deleted: `dead` only marks a recipe as skippable while preserving its full raw output.

Both the CLI and the Workbench run previously logged recipes again by default. Skipping recipes logged as dead is optional in both (`--skip-tried` in the CLI, **Skip tried (dead)** in the Workbench).

### CLI Usage

```bash
# Skip recipes already logged as dead
python lpknife.py run --pages 65 --step "mask:mask=757,721;phase=0..11;keep=0,1" --step "stream:source=prime_minus_1;op=add" --skip-tried

# Inspect, filter, re-tag, or export the tried log
python lpknife.py log stats
python lpknife.py log list --verdict lead --page 65
python lpknife.py log set <hash> --verdict dead --notes "checked against controls"
python lpknife.py log export --format csv --out tried_export.csv
```

## Comprehensive Analysis music steps (plugin `plugins/comprehensive_music.py`)

Steps for the musical-scale and prime-mapping ideas (section 3.2 and the four theories in 3.4). They show up in the Workbench palette under the **music** group.

| Step | What it does | Main parameters |
|------|--------------|-----------------|
| `dyad` | Rune pairs -> dyad value. The doc's example: F-U decimals 0,1 -> interval 1; primes 2,3 -> product 6 | `measure` index_diff, index_sum, index_circle12, prime_diff, prime_sum, prime_product, prime_ratio_cents, prime_ratio_semitones; `pair` slide/block; `within` all/word/line; `lag`; `direction` fwd/back; `abs`; `out_mod` (29) |
| `harmonic_pair` | Rune pair -> ratio of GP primes -> nearest just interval (1:1, 16:15, 9:8, 6:5, 5:4, 4:3, 45:32, 3:2, 8:5, 5:3, 9:5, 15:8, 2:1) | `octave` reduce/keep; `out` semitones, ratio_num, ratio_den, octaves; pair/within/lag as above |
| `prime_interval` | Rune -> GP prime -> interval | `mode` ordinal (doc table = rune index), prime_index, prime_value, prime_minus_2, totient; `mod` (12 or 0); `base`; `out_mod` |
| `midi_map` | MIDI = base + (prime-2) mod 12 | `mode` formula, example (doc's worked example = rune index mod 12), prime_mod12; `base`; `out` pc/midi |
| `scale_key` | Ian Ring scale bits / pitch classes / steps as a repeating key | `scale` (757...), `root`, `source` bits, bits_rooted, pcs, degrees, steps; `bit_order` lsb/msb; `phase`; `op` sub/add/beaufort/xor/key; `advance` rune/word |
| `rune_scale` | Rune -> pitch class -> degree in a scale | `pitch` index_mod12, prime_formula, prime_mod12; `scale`; `root`; `oos` nearest/keep/mark; `out` degree/pc/shift |

Where the document is ambiguous, the alternatives are parameters (see each step's docstring: `python lpknife.py list steps`).

Presets `presets/ca_*.json` (category `comprehensive`) appear in the Workbench preset library under **Comprehensive Analysis**:

```bash
python lpknife.py run --preset ca_s32_dyad_interval --pages 16-71
python lpknife.py run --pages 16-71 --step "dyad:measure=index_diff,prime_product;pair=slide,block" --step "stream:source=prime_minus_1;op=add"
```

Some presets are narrowed so they stay under the Workbench sweep cap of 5,000 combinations. Their `cli_full_sweep` field gives the full range for the CLI.

### Rune Select and Page Overlay (Workbench step 1)

Two extra sidebar tabs:

- **07 Rune Select** shows one master page line by line from the transcription. Each rune is clickable (hover shows line:position, page position, Latin, GP index and prime). Select with click, click-drag, Shift-click (extend), Ctrl/Cmd-click (add/remove), line labels, or the typed range box (`L3:5-L4:12`, `L8-L9`, `#17-#20`, comma lists, `P49:` prefix for another master page). The selection is kept when switching pages, so it can span pages, and it is remembered in the browser. The readout gives rune count, runes, Latin, indices, primes, index sum and prime sum (★ if prime) and distinct runes. **Use as input** makes the selection the Chain Builder's input stream (sent as `input_items` to `/api/run`; original separators kept between neighbouring runes, `-` between non-neighbours, `&` at page changes; such runs are not written to the tried log). **Use as key** writes the selection's Latin into the `key` of vigenere/beaufort steps, the `key` of stream steps (setting `source=word`), and the `primer` of autokey steps, or adds a vigenere step if the chain has none of those. Copy buttons export runes, Latin and indices.
- **08 Page Overlay** stacks 2+ page images as layers on a canvas. Each layer has a page picker (image and master numbers), show/hide, lock, opacity, rotation (any angle, ±90/180 buttons, or the canvas rotate handle), flip horizontal/vertical, uniform or non-uniform scale (numeric inputs or corner/edge handles), x/y (`dx`/`dy`) in full-resolution pixels (drag the selected layer, numeric inputs, arrow-key nudge), blend mode (normal, multiply, difference, screen) and layer order. **Use pre-made transparent page** loads `transparent_pages/NN.png`. **Remove paper** is the live matte on the JPG: it makes the white/off-white background clear so opacity affects only the ink; **Paper threshold** and **Edge softness** tune the matte. **Colours** can stay original or recolour that page's black ink and red ink separately, with either paper option. Wheel zooms, Shift/right/middle drag pans, and the cursor readout gives each layer's source pixel. Named presets are saved in localStorage and can be exported/imported as JSON. Older JSON that only stores offsets still loads. The built-in preset reproduces image 66 shifted dx −762, dy +564 onto image 49 at the same scale.

New endpoints: `/api/layout/<master page>` (line/rune structure), `/api/images` (list), `/api/images/NN.jpg` and `/api/images/NN.jpg?size=half` (half-size copies cached in `/tmp/lpknife_workbench_imgcache` with Pillow when available; otherwise full images are served). `/api/images/NN.png` serves the matching file from `transparent_pages/`. Only `NN.jpg` names inside the images folder and `NN.png` names inside `transparent_pages/` are served. The Workbench uses the first existing image folder in this order: `LPKNIFE_IMAGES`, `../images/scream314/assets/2014/liber-primus-complete` (relative to the repository root), then `<repo>/images/liber-primus-complete/`. If none exists, it downloads the images into `<repo>/images/liber-primus-complete/` (gitignored).

Page numbering: master = image − 1 and LP2 page = image − 17 (so LP2 page = master − 16), where image is the number of the full scan NN.jpg. For example, image 38.jpg is master 37 and LP2 page 21. Master 1 is the exception: its text is printed on image 01.jpg (00.jpg is the cover and 02.jpg is the chapter title). Line numbers in Rune Select are the physical `/`-lines of master.txt. On master 67 the nine base-60 lines before the first rune are not counted by LPKnife's `--lines`, so its first rune line is `--lines` 1 but Rune Select L10; that label shows `=1`.
