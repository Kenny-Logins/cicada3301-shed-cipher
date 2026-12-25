---
name: shed-cipher-encode
description: Use when hiding a 16-character message in a newly composed song with the Shed Cipher (shed_cipher/shed_embed.py) and checking the round trip with shed_extract.py.
---

# Encode with the Shed Cipher

`shed_embed.py` composes a song whose melody intervals carry the message, plus the backward-ONION markers.
Output goes to `./shed_out` by default (git-ignored) or `--outdir DIR`.

```bash
# Base32 mode: exactly 16 characters from a-z and 2-7
python3 shed_cipher/shed_embed.py --mode base32 --message yougotitgreatjob --prefix mine
python3 shed_cipher/shed_extract.py shed_out/mine.mid --quiet-notes    # Base32 mode backward: yougotitgreatjob

# 8-bit ASCII mode: exactly 16 latin-1 characters
python3 shed_cipher/shed_embed.py --mode ascii --message ABCDEFGHIJKLMNOP --prefix asc
python3 shed_cipher/shed_extract.py shed_out/asc.mid --quiet-notes      # 8-bit mode: 'ABCDEFGHIJKLMNOP'

# no --message: 8-bit mode with the default message @_Luke_Slytalker
python3 shed_cipher/shed_embed.py --prefix def

# control with the same markers and random bits
python3 shed_cipher/shed_embed.py --decoy --prefix decoy
```

A wrong length or alphabet stops with e.g. `base32 mode needs exactly 16 chars from a-z2-7`.

## Arrangements

```bash
python3 shed_cipher/shed_embed.py --list-genres
python3 shed_cipher/shed_embed.py --list-presets folk
python3 shed_cipher/shed_embed.py --suggest --suggest-genres folk --suggest-vibes calm --mode base32 --message yougotitgreatjob
python3 shed_cipher/shed_embed.py --genre classical --vibe sad --mode base32 --message yougotitgreatjob --prefix mus --no-score
python3 shed_cipher/shed_extract.py shed_out/mus_melody.mp3 --quiet-notes   # Base32 mode backward: yougotitgreatjob
```

`--genre`/`--vibe`/`--style musical` need fluidsynth with the FluidR3_GM soundfont; scores need lilypond
(`--no-score` skips them). Genre renders are `<prefix>_melody.mp3` and `<prefix>_full.mp3`.
Other options: `--seed`, `--bpm`, `--progression`, `--motif`, `--melody-program`.

Always read the result back with `shed_extract.py` and report both the embedded message and what came out.
Do not commit generated audio; `shed_out/` is git-ignored.
