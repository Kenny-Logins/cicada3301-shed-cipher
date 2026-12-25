---
name: lpknife-unwrap-images
description: Use when cutting out (carving) forward, byte-reversed or bit-inverted JPEGs from lpknife byte output with the unwrap_jpeg plugin, including its kinds, ends, start, stop, skip, max_len and min_len range options.
---

# Unwrap hidden images with unwrap_jpeg

`lpknife/plugins/unwrap_image.py` adds `unwrap_jpeg` (bytes input). Run from `lpknife/`.

Kinds:

- forward: `FF D8 FF ... FF D9`
- reversed: `D9 FF ... FF D8 FF`, segment reversed
- inverted: `00 27 00 ... 00 26`, every bit flipped
- boundary: `FF D9 FF D8 FF`, `FF D8 FF D9 FF`, `00 26 00 27 00` (only with `kinds=boundary` or `all+boundary`)

```bash
python3 lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text --step "xor:file=761;offset=935953" --step unwrap_jpeg --log all
python3 lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text --step "xor:file=761;offset=935953" --step "unwrap_jpeg:start=after;stop=bytes:FFD9" --log all
python3 lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text --step "xor:file=761;offset=935953" --step "unwrap_jpeg:start=after;stop=eof" --log all
python3 lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text --step "xor:file=761;offset=935953" --step "unwrap_jpeg:stop=len:16,len:32,len:64" --log all
python3 lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text --step "xor:file=761;offset=935953" --step "unwrap_jpeg:kinds=reversed;start=-4;stop=next_header" --log all
python3 lpknife.py run --pages 29 --step atbash --step bytes:enc=index_hex_text --step "xor:file=761;offset=935953" --step "unwrap_jpeg:start=after;stop=before_footer;keep=report" --log all
python3 unwrap_synth_test.py      # SYNTHETIC PASS
```

The README example with `--step "xor:file=interconnectedness;offset=0..1000"` runs, but finds no segments in
that offset range (`found=0`).

## Options

| Option | Values |
|---|---|
| `kinds` | `all` (default), `boundary`, or a `+` list such as `forward+reversed`, `all+boundary` |
| `ends` | `first` (nearest end, default), `all` (every end) |
| `min_len` | shortest cut kept, default 4 |
| `keep` | `segments` (default, one output per cut) or `report` (input unchanged, records in the tag) |
| `start` | `header` (default), `after`, `+N`/`-N`/`N` from the header start, `abs:N` |
| `stop` | `footer` (default), `before_footer`, `len:N`, `bytes:HEX[:include]`, `abs:N[:include]`, `eof`, `next_header` |
| `skip` | move the start this many more bytes forward |
| `max_len` | cap the cut length |

Comma lists sweep, e.g. `stop=len:16,len:32,len:64`.

## Orientation

Offsets are counted in the unwrapped view, read the way the image reads. Forward: the input as is.
Inverted: every bit flipped, same positions. Reversed: the whole input reversed, so unwrapped position
`u = length - 1 - input position`, and "forward" means toward the start of the input.
Records give `start`/`end` in input coordinates, `ustart`/`uend` in unwrapped coordinates, and the full
header-to-footer span (`seg_*`, `useg_*`). `stop_found` is false when a `bytes:` or `next_header` stop was not found.
With a range option set, output tags add `seg<start>-<end>` and `u<ustart>-<uend>`.

## 4-byte pairs

`FF D8 FF D9` (reversed `D9 FF D8 FF`, inverted `00 27 00 26`) is carved; `min_len=4` keeps it.
`start=after` leaves one byte, and `stop=before_footer` leaves `FF D8`; both are below `min_len=4`, so set
`min_len=0` to see them. A boundary such as `FF D9 FF D8 FF` contains a reversed 4-byte pair, so
`kinds=all+boundary` reports both records there.

From Python: `carve(data, kinds, ends, min_len, start=..., stop=..., skip=..., max_len=...)` returns record dicts.
Report every carved segment, including ones that are not valid or do not open.
