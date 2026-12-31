"""Stream type, step registry, parameter scanning."""
import itertools, importlib, importlib.util, os, re
from dataclasses import dataclass, replace
from .data import ROOT


@dataclass
class Stream:
    kind: str                 # 'num' | 'bytes' | 'bits' | 'text'
    data: object              # list[int] | bytes | list[int 0/1] | str
    mod: int = None           # alphabet size for num streams (29 runes, 12 notes, ...)
    seps: list = None         # page delimiters aligned to data, if still aligned
    tag: str = 'rune'         # 'rune' | 'note' | 'interval' | 'value' | ...
    page: int = None          # first page of the unit (used by rowmode=page)

    def but(self, **kw):
        return replace(self, **kw)


@dataclass
class StepDef:
    name: str
    group: str
    fn: object
    params: dict              # name -> (default, help)
    accepts: tuple
    doc: str
    fan: bool = False         # returns a list of (extra_params, Stream)


STEPS = {}


def step(name, group, accepts=('num',), params=None, fan=False):
    """Register a pipeline step. Plugin authors: decorate a function fn(stream, **params)."""
    def deco(fn):
        if 'step' in (params or {}):
            raise ValueError(f'step {name}: "step" is a reserved parameter name')
        if name in STEPS:
            old = STEPS[name]
            raise ValueError(
                f"ERROR: duplicate step name {name!r}: {fn.__module__} tried to register it, "
                f"but it is already registered by {old.fn.__module__}. "
                f"The original step was kept; rename the new step.")
        STEPS[name] = StepDef(name, group, fn, params or {}, tuple(accepts), (fn.__doc__ or '').strip(), fan)
        return fn
    return deco


_loaded = False
_PLUGINS = {}


def load_plugin(name):
    """Load plugins/<name>.py once; helper imports and tests reuse the same module."""
    stem = name[:-3] if name.endswith('.py') else name
    if stem in _PLUGINS:
        return _PLUGINS[stem]
    path = os.path.join(ROOT, 'plugins', stem + '.py')
    modname = 'lpk_plugin_' + stem
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        # Remove steps that this failed plugin registered before the error.
        for n in [n for n, sd in STEPS.items() if sd.fn.__module__ == modname]:
            del STEPS[n]
        raise
    _PLUGINS[stem] = mod
    return mod


def load_all():
    """Import built-in steps and every plugins/*.py file."""
    global _loaded
    if _loaded:
        return
    for m in ('steps_rep', 'steps_transform', 'steps_key', 'steps_stack', 'steps_runkey', 'steps_reading', 'steps_bits', 'steps_primes', 'steps_text', 'steps_crib'):
        importlib.import_module('lpk.' + m)
    pdir = os.path.join(ROOT, 'plugins')
    if os.path.isdir(pdir):
        for f in sorted(os.listdir(pdir)):
            if f.endswith('.py') and not f.startswith('_'):
                load_plugin(f)
    _loaded = True


# ------------------------------------------------------------ parameter values
def _scalar(s):
    if not isinstance(s, str):
        return s
    t = s.strip()
    if re.fullmatch(r'-?\d+', t):
        if len(t) > 1 and t.startswith('0'):
            return t          # leading zero: keep as text (a literal bit string such as 001011110101)
        return int(t)
    if t.lower() in ('true', 'false'):
        return t.lower() == 'true'
    if t.lower() in ('none', 'null'):
        return None
    return t


def expand_values(v):
    """A scan spec -> list of concrete values.
    fixed: 3 | 'DIVINITY'     list: [1,3,5] or '1,3,5'     range: '0..28', '0..100/5' (inclusive)
    or {'range':[start,stop,step]} (inclusive)."""
    if isinstance(v, dict):
        if 'range' in v:
            r = v['range']; a, b = r[0], r[1]; s = r[2] if len(r) > 2 else 1
            return list(range(a, b + (1 if s > 0 else -1), s))
        return list(v['values'])
    if isinstance(v, (list, tuple)):
        return [x for item in v for x in expand_values(item)]
    if isinstance(v, str):
        if ',' in v and '=' not in v:          # 'V=U,K=C' is one letter table, not a scan list
            return [x for item in v.split(',') if item.strip() for x in expand_values(item)]
        m = re.fullmatch(r'\s*(-?\d+)\.\.(-?\d+)(?:/(-?\d+))?\s*', v)
        if m:
            a, b = int(m.group(1)), int(m.group(2)); s = int(m.group(3) or (1 if b >= a else -1))
            return list(range(a, b + (1 if s > 0 else -1), s))
    return [_scalar(v)]


def parse_step(spec):
    """'name' or 'name:p=v;q=0..5'  (or an already-built dict {'name':..., p:...})."""
    if isinstance(spec, dict):
        d = dict(spec); name = d.pop('step', None) or d.pop('name')
        return name, d
    name, _, rest = spec.partition(':')
    params = {}
    for kv in filter(None, (x.strip() for x in rest.split(';'))):
        k, eq, v = kv.partition('=')
        if not eq:
            raise ValueError(f'bad parameter {kv!r} in step {spec!r} (use name:key=value;key=value)')
        params[k.strip()] = v.strip()
    return name.strip(), params


def compile_steps(specs):
    """-> list of (StepDef, {param: [values]})."""
    load_all()
    out = []
    for spec in specs:
        name, params = parse_step(spec)
        if name not in STEPS:
            raise ValueError(f'unknown step {name!r}; see: lpknife.py list steps')
        sd = STEPS[name]
        bad = set(params) - set(sd.params)
        if bad:
            raise ValueError(f'step {name}: unknown parameter(s) {sorted(bad)}; known: {sorted(sd.params)}')
        out.append((sd, {k: expand_values(params.get(k, d)) for k, (d, _) in sd.params.items()}))
    return out


def combos(compiled):
    n = 1
    for _, grid in compiled:
        for vals in grid.values():
            n *= len(vals)
    return n


def apply_step(sd, stream, params):
    if stream.kind not in sd.accepts:
        raise ValueError(f'step {sd.name} takes {"/".join(sd.accepts)} input but got {stream.kind}')
    out = sd.fn(stream, **params)
    return out if sd.fan else [({}, out)]


def execute(compiled, stream, errors=None):
    """Depth-first cartesian product. Yields (list of concrete step dicts, output Stream)."""
    def rec(i, s, done):
        if i == len(compiled):
            yield done, s
            return
        sd, grid = compiled[i]
        keys = list(grid)
        for vals in itertools.product(*(grid[k] for k in keys)):
            p = dict(zip(keys, vals))
            try:
                outs = apply_step(sd, s, p)
            except (ValueError, ZeroDivisionError, KeyError, IndexError, FileNotFoundError, OverflowError) as e:
                if errors is not None:
                    msg = f'{sd.name} {p}: {e}'
                    errors[msg] = errors.get(msg, 0) + 1
                continue
            for extra, o in outs:
                yield from rec(i + 1, o, done + [dict(step=sd.name, **{**p, **extra})])
    yield from rec(0, stream, [])
