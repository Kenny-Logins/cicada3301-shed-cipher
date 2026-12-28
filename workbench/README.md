# LPKnife Workbench

Local Cicada 3301 themed web front end backed directly by the `lpk` Python engine. Zero external CDN dependencies and no extra Python packages beyond LPKnife's own requirements (`numpy`).

## Launch (one command)

From the repository root:

```bash
python lpknife/lpknife.py ui
```

Or directly:

```bash
python workbench/server.py
```

Then open **http://127.0.0.1:3301** in your browser. Press `Ctrl+C` to stop.

Environment overrides:
- `LP_BIND` (default `127.0.0.1`)
- `LP_PORT` (default `3301`)
- `LPKNIFE_TRIED_LOG` (default `lpknife/tried_log.json`)

Docker:

```bash
docker compose -f workbench/compose.yaml up -d
```

## Features

- **Chain Workbench**: Visual step-chain builder supporting all registered LPKnife steps (including `mask`, `group`, `stream`, substitutions, primes, bits, and plugins), parameter sweeps (e.g. `mask:mask=757,721,2228,3301;phase=0..11;keep=0,1`), visual page picker with rune counts, live CLI command preview, score calibration bar (**Random −7.45** vs **Solved p72 −5.62**), step-by-step chain trace, full raw output inspector, side-by-side **Rune · Latin · Gematria Prime Value** view preserving word & line breaks, and CSV/JSON export.
- **Persistent Tried-Methods Log**: Shares `lpknife/tried_log.json` with the CLI. Every evaluated recipe is canonicalized and SHA-256 hashed, storing full raw plaintext, scores, timestamps, run count, and verdict (`lead` / `dead` / `untested`). Recipes flagged `dead` are automatically skipped when **Skip tried (dead)** is enabled, with an **Override / force rerun** toggle right beside it. Nothing is ever deleted; full outputs stay viewable and editable.
- **Page Explorer**: Browse all Liber Primus pages with rune/word/line counts, GP prime sum, side-by-side Rune/Latin/Prime view, rune frequency chart, and local scan image preview.
- **Results & CLI Runs**: Inspect saved CLI runs from `lpknife/lpk_runs/` or import local JSON/JSONL/TSV reports with sorting, filtering, and bar charts.
- **Notebook & Gematria Primus**: Browser IndexedDB research notebook (with JSON backup/restore) plus an interactive 29-rune Gematria Primus reference and prime-sum calculator.

## Local security

Keep the server bound to loopback (`127.0.0.1`). It has no authentication and executes local LPKnife pipelines on trusted repository data. No telemetry or external runtime scripts are loaded.
