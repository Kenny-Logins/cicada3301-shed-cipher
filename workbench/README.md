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
  - **Known Solves:** 7 verified Liber Primus solved-page recipes (Page 1 Atbash, Pages 2–3 DIVINITY, Page 4 Plain, Pages 5–8 Atbash+Shift 3, Pages 13–14 FIRFUMFERENFE, Page 72 / LP2 page 56 An End Totient, Page 73 Parable).
  - **Theoretical:** Page 65 Scale-757 Mask Lead A (`-5.1246`), 96-combo Mask Sweep (`757/721/2228/3301`), Word-Unit Scale-757 + Totient, plus all `lpknife/presets/*.json`.
  - **Tried-Log Leads:** Live leads from `lpknife/tried_log.json`.
  - **User Saved:** Persisted server-side in `lpknife/user_presets.json` (separate from `tried_log.json`) with Save, Rename, Delete, Export JSON, and Import JSON.
- **Persistent Tried-Methods Log:** Shares `lpknife/tried_log.json` with the CLI. Dead recipes are flagged and skippable (with an Override toggle), while every raw plaintext stays preserved and viewable.
- **Near-miss badge and filter:** Outputs that are still garbled but whose IoC looks English are tagged `NEAR-MISS` in the results table and inspector, with a hint (`transposition`, `substitution`, or `polyalphabetic`). The results pane shows a near-miss count and a **Near-misses only** filter. The filter only changes the view; every output stays available. The tried-log tab has a matching **NEAR-MISS** filter. See `lpknife/README.md` for the calibration and length gate.
- **Page Explorer, CLI Run Viewer, Notebook & Gematria Primus:** Side-by-side Rune · Latin · Prime Value views preserving word & line breaks, rune frequency charts, local scan previews, past CLI run viewer, IndexedDB research notebook, and interactive Gematria Primus prime-sum calculator.

## Font Attribution & License

- **Noto Sans Runic** (`workbench/static/fonts/NotoSansRunic-Regular.ttf`) is licensed under the **SIL Open Font License 1.1** (see `workbench/static/fonts/OFL.txt`). Copyright © Google Noto Fonts contributors.

## Solved pages and skipped recipes

Solved master pages (1–15, 72 and 73) are excluded by default from chain runs and custom Rune Select input. The results show which pages were excluded. Check **Include solved pages** (off by default) to include them; this corresponds to the CLI flag `--include-solved`. Known Solves presets therefore need this checkbox. A solved page can still be used as a key, and the Page Explorer can still display it.

**Skip tried (dead)** is off by default in both the Workbench and the CLI; enable it to skip recipes logged as dead. The Workbench and the CLI share one execute-and-score core (`lpk.engine.execute_and_score`), including custom Rune Select input, per-step traces, the NEAR-MISS flag and the solved-page guard.

## Local security

Keep the server bound to loopback (`127.0.0.1`). It has no authentication and runs local LPKnife pipelines on trusted repository data.

## Comprehensive Analysis presets and music modules

The preset library has a **Comprehensive Analysis** tab. It holds `lpknife/presets/ca_*.json`, the presets whose `"category"` is `"comprehensive"`. The palette group **music** contains the new steps `dyad`, `harmonic_pair`, `prime_interval`, `midi_map`, `scale_key` and `rune_scale` (see `lpknife/README.md`).

## Rune Select and Page Overlay (step 1)

- **07 Rune Select**: click, drag, Shift-click, Ctrl/Cmd-click or type ranges (`L3:5-L4:12`, `L8-L9`, `#17`, `P49:` prefix) to pick runes from the transcription, across pages. Live readout of counts, Latin, indices, primes and sums. **Use as input** / **Use as key** send the selection to the Chain Builder; copy buttons for runes, Latin and indices.
- **08 Page Overlay**: layer view of 2+ page images with opacity, rotation, flips, uniform or non-uniform scale, x/y (`dx`/`dy`) in full-resolution pixels (drag, handles, numeric inputs, arrow-key nudge), blend modes, order, lock, zoom/pan, per-layer cursor coordinates, and saved/exported JSON presets. Each layer can use the pre-made transparent page, or the live **Remove paper** matte, and can recolour black ink and red ink separately. Built-in preset: image 66 shifted (−762, +564) onto image 49.
- Endpoints: `/api/layout/<master>`, `/api/images`, `/api/images/NN.jpg[?size=half]`, `/api/images/NN.png[?size=half]`. The Workbench uses the first existing image folder in this order: `LPKNIFE_IMAGES`, `../images/scream314/assets/2014/liber-primus-complete` (relative to the repository root), then `<repo>/images/liber-primus-complete/`. If none exists, it downloads the images into `<repo>/images/liber-primus-complete/` (gitignored). Transparent pages are served from `<repo>/transparent_pages/`.


## Image Rune Selection, Fix Mode & Overlapping Runes (Steps 2–3)

- **Rune boxes (`data/rune_boxes/<master>.json`):** Pre-computed bounding boxes for all 72 rune-bearing pages (full-resolution 2400×3600 px coordinates), served merged with manual overrides via `GET /api/boxes/<master>`.
- **07 Rune Select (image view):** Toggle between **Side-by-side**, **Image**, and **Text** views. Select runes directly on the page image by **click**, **rectangle drag**, or **freehand lasso** (with Shift/Ctrl/Add-mode modifiers), synced live with the transcription view, readout, *Use as input*, and *Use as key*. Unmatched lines render as orange hatched bands and remain selectable from the text view.
- **Fix Mode:** Click **Fix mode** in Rune Select to click any matched or unmatched raw box (or draw a new box) and click its target rune in the text view (or mark *Not a rune*). Corrections save to `data/rune_boxes_overrides.json` via `POST /api/boxes/<master>/override` and take precedence over auto boxes.
- **08 Page Overlay — Overlapping Runes:** Pick any two rune-bearing layers, choose *Centre inside box* or *Any box intersect*, and click **Find overlaps** to list overlapping rune pairs under the active layer transforms, highlight them on the canvas, and send either or both sets straight to Rune Select.

## Page images
The 75 page images (00.jpg–74.jpg) are not stored in this repo. On first start, the Workbench downloads them once (about 50 MB) from the public scream314/cicada3301 archive into `images/liber-primus-complete/` (gitignored) and checks each file's SHA-256. To fetch manually: `python workbench/fetch_images.py`. To use your own copy, set `LPKNIFE_IMAGES=/path/to/folder`. The Workbench uses the first existing image folder in this order: `LPKNIFE_IMAGES`, `../images/scream314/assets/2014/liber-primus-complete` (relative to the repository root), then `<repo>/images/liber-primus-complete/`. If none exists, it downloads the images into `<repo>/images/liber-primus-complete/` (gitignored).

## Transparent pages
`transparent_pages/00.png`–`74.png` are RGBA copies of those scans with the paper made clear. Image numbering is unchanged (master = image − 1, LP2 page = image − 17). Rebuild them from the JPGs with:

```bash
python3 workbench/fetch_images.py
python3 workbench/make_transparent_pages.py
```

The script uses a soft matte: alpha comes from `min(R,G,B)` darkness relative to the paper level at the 90th percentile, so black and red ink stay and white/off-white paper becomes clear.

Page numbering: master = image − 1 and LP2 page = image − 17 (so LP2 page = master − 16), where image is the number of the full scan NN.jpg. For example, image 38.jpg is master 37 and LP2 page 21. Master 1 is the exception: its text is printed on image 01.jpg (00.jpg is the cover and 02.jpg is the chapter title).

## Page Overlay rune selection

In **08 Page Overlay**, choose **Select: Box / Click** or **Select: Lasso**, then choose an active layer or **All visible layers**. Click a rune, drag a rectangle, or draw a lasso. Shift and **Add mode** add runes; Ctrl/Cmd toggles them. **Pan view** moves the view, and **Move layer** restores the original layer dragging. On a touch screen, two fingers pan and zoom.

The **Overlay selection** panel below the canvas has typed ranges and a readout for each layer, plus interleaved-overlap, A-then-B and B-then-A combined views. Each view can be used as input or key, copied, sent to Rune Select, or cleared. Clicking a pair in **Find overlaps** selects that pair.

## Page Overlay image export

**08 Page Overlay** can export the overlay you built as a PNG. Overlay viewing and export are not decryption, so the solved-page guard does not apply.

1. Add layers, set each page, paper removal, black/red ink colours, opacity, blend, scale, rotation, flips and `x`/`y`.
2. Optionally set a per-layer **Tint** (`ink` colours the dark strokes and drops the paper; `multiply` tints the whole page) and a legend label. New layers use **Remove paper** and the black/red colour pickers instead.
3. Optionally fill **Title** / **Subtitle** and turn on **Show legend**.
4. Optionally open **Optional extras** to add generic horizontal or vertical guide lines and labelled markers. A staff-style five-line preset is nested there and is never added unless you choose it.
5. Click **Export image**. The dialog shows a preview of the file that will be saved.
6. Choose scale (`0.5×`, `1×` full resolution, `2×`, or custom), crop (**Content** or **Full canvas**), background (white, match overlay, gray, black, transparent, or custom), and toggles for title, legend, selections, guides and markers.
7. Click **Download PNG**. The default filename lists the visible image numbers, for example `lpknife_overlay_img24-40-50.png`.

The export is drawn from the full-resolution page images, not from a screenshot of the viewport, and it keeps the on-screen layer order, paper removal, ink colours, tints, opacity, transforms, selections and any extras you added. Title, subtitle, legend and optional guide/marker labels are sized from the exported image width, with minimum and maximum sizes, so they stay readable at any scale or crop. The legend sits beside the overlay with padding and a gap. Half-size viewing does not reduce export resolution. If the output would exceed this browser's canvas limit, the Workbench clamps the size and says so. Missing or slow images stop the export with a clear message.

**Save current** / **Export JSON** store layers, paper removal, ink colours, offsets, title, legend, guides and markers, so the same figure can be reloaded later. Older overlay JSON that only has `dx`/`dy` offsets still loads: missing paper-removal and colour fields keep the original page look. `POST /api/overlay/plan` sanitises overlay JSON and returns the default filename, a canvas-size plan, and the export text sizes for that width.

```bash
python3 workbench/test_overlay_export.py
python3 workbench/test_overlay_layers.py
python3 workbench/test_transparent_pages.py
```

## Page Overlay layer tools

New overlay layers start with **Use pre-made transparent page** on, which loads `transparent_pages/NN.png`. **Remove paper** is the live matte on the JPG: a luminance threshold (default 188) plus a softness band (default 36) turns off-white and JPEG-noisy paper fully transparent and keeps anti-aliased rune edges. Opacity then affects only the remaining ink. Raise the threshold to clear darker paper; lower it to keep more of the page. Recolouring and transforms work with either paper option.

**Colours** can stay **original**, or **recolour ink** with separate pickers for that page's black ink and red header/accent ink. Each new layer takes the next pair from a built-in palette. Exports keep these colours.

Layer tools: click a layer to select it; drag to move; corner handles scale uniformly (edge handles appear in **Non-uniform scale**); the round handle above the page rotates; arrow keys nudge by 1 px (Shift: 10 px); flip horizontal/vertical; reorder up/down; show/hide; lock; **Reset transform**. Numeric fields for `x`, `y`, scale, scale X/Y and rotation make alignments reproducible.
