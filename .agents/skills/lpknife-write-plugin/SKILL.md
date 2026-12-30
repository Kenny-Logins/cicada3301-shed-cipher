---
name: lpknife-write-plugin
description: Use when adding a new lpknife transform step or plugin, following lpknife/plugins/example_plugin.py and the @step decorator.
---

# Write an lpknife plugin

Any `lpknife/plugins/*.py` file whose name does not start with `_` is imported automatically.

```python
# lpknife/plugins/example_plugin.py
from lpk.core import step

@step('mirror_pairs', 'order', params={'keep': ('swap', 'swap: exchange each neighbouring pair')})
def mirror_pairs(s, keep):
    """Swap each neighbouring pair of runes (example of a user-added step)."""
    d = list(s.data)
    for i in range(0, len(d) - 1, 2):
        d[i], d[i + 1] = d[i + 1], d[i]
    return s.but(data=d)
```

`step(name, group, accepts=('num',), params=None, fan=False)` (in `lpk/core.py`):

- `accepts`: input kinds the step takes: `'num'`, `'bytes'`, `'bits'`, `'text'`.
- `params`: `{name: (default, help)}`. Defaults are used when the parameter is not given; comma lists and
  ranges in values are swept by the engine.
- The function receives a `Stream` (`kind`, `data`, `mod`, `seps`, `tag`, `page`) and returns a `Stream`;
  `s.but(data=..., kind=...)` copies it with changes.
- `fan=True`: return a list of `(extra_params_dict, Stream)` to produce several outputs (see `unwrap_image.py`).
- `"step"` is a reserved parameter name.
- Step names must be unique. A duplicate name raises `ValueError` and keeps the original step. Load another plugin's helpers with `lpk.core.load_plugin('name')`.

Check and test (from `lpknife/`):

```bash
python3 lpknife.py list steps mirror_pairs
python3 lpknife.py run --pages 37 --step mirror_pairs --log all
python3 lpknife.py selftest          # SELFTEST PASSED
python3 unwrap_synth_test.py         # SYNTHETIC PASS
python3 music_synth_test.py          # SYNTHETIC PASS
python3 scale_synth_test.py          # SYNTHETIC PASS
```

Add a synthetic test for non-trivial plugins, as `unwrap_synth_test.py` does. Keep plugins small; do not
commit output folders or large data.
