# LPKnife Workbench

Local Cicada 3301 themed web front end (black, charcoal, gray, and phosphor green palette) backed directly by the `lpk` Python engine. Offline-first with zero external CDN dependencies and no extra Python packages beyond LPKnife's own requirements (`numpy`).

## Launch (one command)

From the repository root:

```bash
python lpknife/lpknife.py ui
```

Or directly:

```bash
python workbench/server.py
```

Open **http://127.0.0.1:3301** in your browser. Press `Ctrl+C` to stop.

Environment overrides:
- `LP_BIND` (default `127.0.0.1`)
- `LP_PORT` (default `3301`)
- `LPKNIFE_TRIED_LOG` (default `lpknife/tried_log.json`)
- `LPKNIFE_USER_PRESETS` (default `lpknife/user_presets.json`)

Docker:

```bash
docker compose -f workbench/compose.yaml up -d
```

## Features

- **Bundled Liber Primus Runes (Zero Placeholder Boxes):** Bundles **Noto Sans Runic** (`workbench/static/fonts/NotoSansRunic-Regular.ttf`, SIL Open Font License 1.1) served via `@font-face`, verified with `fontTools` to cover all 29/29 Gematria Primus runes. Applied across the rune ticker, side-by-side rune tiles, Page Explorer, frequency chart, and Gematria Primus reference/calculator.
- **Visual Module Chain Builder:** Searchable, category-grouped palette of all 66+ LPKnife modules. Drag modules onto the visual chain rail (or tap `+` on phone/touch), drag stages to reorder (with `↑`/`↓` mobile buttons), inspect visual flow connectors, edit parameters inline, toggle/duplicate/remove stages, and view live per-stage output previews on single-combo runs.
- **Categorized Preset Library:**
  - **Known Solves:** 7 verified Liber Primus solved-page recipes (Page 1 Atbash, Pages 2–3 DIVINITY, Page 4 Plain, Pages 5–8 Atbash+Shift 3, Pages 13–14 FIRFUMFERENFE, Page 72 / LP2 p56 An End Totient, Page 73 Parable).
  - **Theoretical:** Page 65 Scale-757 Mask Lead A (`-5.1246`), 96-combo Mask Sweep (`757/721/2228/3301`), Word-Unit Scale-757 + Totient, plus all `lpknife/presets/*.json`.
  - **Tried-Log Leads:** Live leads from `lpknife/tried_log.json`.
  - **User Saved:** Persisted server-side in `lpknife/user_presets.json` (separate from `tried_log.json`) with Save, Rename, Delete, Export JSON, and Import JSON.
- **Persistent Tried-Methods Log:** Shares `lpknife/tried_log.json` with the CLI. Dead recipes are flagged and skippable (with an Override toggle), while every raw plaintext stays preserved and viewable.
- **Page Explorer, CLI Run Viewer, Notebook & Gematria Primus:** Side-by-side Rune · Latin · Prime Value views preserving word & line breaks, rune frequency charts, local scan previews, past CLI run viewer, IndexedDB research notebook, and interactive Gematria Primus prime-sum calculator.

## Font Attribution & License

- **Noto Sans Runic** (`workbench/static/fonts/NotoSansRunic-Regular.ttf`) is licensed under the **SIL Open Font License 1.1** (see `workbench/static/fonts/OFL.txt`). Copyright © Google Noto Fonts contributors.

## Local security

Keep the server bound to loopback (`127.0.0.1`). It has no authentication and runs local LPKnife pipelines on trusted repository data.

## Comprehensive Analysis presets and music modules

The preset library has a **Comprehensive Analysis** tab. It holds `lpknife/presets/ca_*.json`, the presets whose `"category"` is `"comprehensive"`. The palette group **music** contains the new steps `dyad`, `harmonic_pair`, `prime_interval`, `midi_map`, `scale_key` and `rune_scale` (see `lpknife/README.md`).
