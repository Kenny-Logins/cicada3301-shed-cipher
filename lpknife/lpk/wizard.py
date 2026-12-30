"""Interactive menu: pick pages, chain steps, set scans, save as a preset, run."""
import json, os, sys
from .core import STEPS, load_all, compile_steps, combos
from .score import METRICS
from . import engine, data


def ask(q, default=''):
    a = input(f'{q} [{default}]: ').strip()
    return a if a else str(default)


def build_pipeline():
    steps = []
    groups = {}
    for n, sd in STEPS.items():
        groups.setdefault(sd.group, []).append(n)
    names = [n for g in groups for n in groups[g]]
    while True:
        print('\nSteps (the order you add them is the order of operations):')
        for g, ns in groups.items():
            print(f'  {g}: ' + ', '.join(f'{names.index(n) + 1}={n}' for n in ns))
        print('Current:', ' | '.join(steps) or '(plain runes)')
        a = input('Add step (number or name), "u" to undo, Enter when done: ').strip()
        if not a:
            return steps
        if a == 'u':
            steps = steps[:-1]; continue
        name = names[int(a) - 1] if a.isdigit() and 0 < int(a) <= len(names) else a
        if name not in STEPS:
            print('unknown step'); continue
        sd = STEPS[name]
        print(f'{name}: {sd.doc}')
        print('Values: fixed (7), list (1,5,7), range (0..28 or 0..100/5). Enter keeps the default.')
        ps = []
        for k, (d, h) in sd.params.items():
            v = input(f'  {k} - {h} [{d}]: ').strip()
            if v:
                ps.append(f'{k}={v}')
        spec = name + (':' + ';'.join(ps) if ps else '')
        try:
            compile_steps([spec])
        except ValueError as e:
            print('error:', e); continue
        steps.append(spec)


def run(include_solved=False):
    load_all()
    print('lpknife wizard')
    while True:
        pages = ask('Pages (37 | 16-71 | 17,29,37 | 61+29 joined in that order | unsolved | solved | primes | all | lp2:21)', '37')
        try:
            groups, excluded = engine.select_groups(pages)
            if not groups and not excluded:
                raise ValueError(f'page spec {pages!r} selects no pages with runes')
        except ValueError as e:
            print(e)
            continue
        include = include_solved is True
        if excluded and not include:
            print(data.solved_notice(excluded), file=sys.stderr, flush=True)
            include = ask('Include these solved pages in this session only? y/n', 'n').lower() == 'y'
            if not include and not groups:
                print(data.no_pages_message(pages))
                continue
        break
    cfg = dict(pages=pages)
    cfg['concat'] = ask('Join the pages into one stream? y/n', 'n').lower() == 'y'
    for k, q in (('runes', 'Rune slice start:end'), ('lines', 'Lines, e.g. 2-4'), ('section', 'Sections, e.g. 1')):
        v = input(f'{q} (Enter = all): ').strip()
        if v:
            cfg[k] = v
    pipes = []
    while True:
        steps = build_pipeline()
        pipes.append(dict(name=ask('Name for this chain', f'chain{len(pipes) + 1}'), steps=steps))
        print(f'combinations in this chain: {combos(compile_steps(steps)):,}')
        if ask('Add another chain? y/n', 'n').lower() != 'y':
            break
    cfg['pipelines'] = pipes
    key = input('Sweep the chain output against every offset of a key file? (761, interconnectedness, path; Enter = no): ').strip()
    if key:
        cfg['sweep'] = dict(key=key, op=ask('xor | add | sub | mod29_sub | mod29_add', 'xor'), offsets=ask('offsets all or start:end', 'all'))
    else:
        cfg['controls'] = int(ask('Shuffled controls (0 = none)', 0))
        v = input('Count spellings as equal for words (gp, uv, V=U,K=C; Enter = no): ').strip()
        if v:
            cfg['letters'] = v
        cfg['rank'] = ask('Rank by ' + ' | '.join(METRICS), 'quad')
    cfg['top'] = int(ask('How many top results', 10))
    cfg['name'] = ask('Preset name', 'my_scan')
    os.makedirs('presets_user', exist_ok=True)
    path = os.path.join('presets_user', cfg['name'] + '.json')
    json.dump(cfg, open(path, 'w'), indent=2)
    print(f'Saved {path}. Run it again with: python lpknife.py run --preset {path}')
    if ask('Run now? y/n', 'y').lower() == 'y':
        engine.run(dict(cfg, include_solved=include))
