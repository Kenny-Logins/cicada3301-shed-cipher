import argparse, json, os, sys
from .core import STEPS, load_all
from .data import ROOT, select_pages, status, load_unit
from .score import METRICS, MAGICS
from . import engine
from .banner import BANNER


def load_preset(name):
    for p in (name, os.path.join(ROOT, 'presets', name), os.path.join(ROOT, 'presets', name + '.json'),
              os.path.join(ROOT, 'presets', name + '.yaml'), os.path.join('presets_user', name + '.json')):
        if os.path.isfile(p):
            text = open(p, encoding='utf-8').read()
            if p.endswith(('.yaml', '.yml')):
                try:
                    import yaml
                except ImportError:
                    sys.exit('YAML presets need: pip install pyyaml (JSON presets need nothing)')
                return yaml.safe_load(text)
            return json.loads(text)
    sys.exit(f'preset {name!r} not found; see: lpknife.py list presets')


def listing(what, name):
    load_all()
    if what == 'presets':
        for f in sorted(os.listdir(os.path.join(ROOT, 'presets'))):
            p = load_preset(os.path.join(ROOT, 'presets', f))
            print(f"{f.rsplit('.', 1)[0]:24s} pages={p.get('pages')}  {p.get('description', '')}")
    elif what in ('steps', 'transforms', 'readings'):
        groups = {'transforms': ('substitution', 'order', 'key', 'xor', 'primes', 'combine', 'letters'), 'readings': ('reading', 'representation', 'letters')}.get(what)
        for n, sd in STEPS.items():
            if (groups and sd.group not in groups) or (name and n != name):
                continue
            print(f'\n{n}  [{sd.group}; input: {"/".join(sd.accepts)}]\n  {sd.doc}')
            for k, (d, h) in sd.params.items():
                print(f'    {k} (default {d}): {h}')
    elif what == 'scorers':
        print('Rank metrics: ' + ', '.join(METRICS))
        print('quad = English four-letter score over letters only; qstrict = same but non-letters count against;\n'
              'words = total length of dictionary words; cribs = Cicada vocabulary; printable; ioc (1.0 = random);\n'
              'low_entropy; magic = file signatures at any position (longer signatures weigh more).')
        print('File signatures: ' + ', '.join(n for n, _ in MAGICS))
    elif what == 'pages':
        for n in select_pages(name or 'all'):
            v, _ = load_unit([n])
            print(f'{n:3d}  {status(n):8s} {len(v):4d} runes' + (f'  (LP2 image {n - 16})' if n >= 16 else ''))


def main(argv=None):
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, 'reconfigure'):
            st.reconfigure(errors='replace')

    # display startup banner
    if sys.stdout.isatty():
        print(BANNER)
        print()
        
    ap = argparse.ArgumentParser(prog='lpknife.py', description='Liber Primus solving Swiss Army knife')
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run', help='run a preset and/or a chain of --step')
    r.add_argument('--preset')
    r.add_argument('--pages', help='37 | 16-71 | 17,29,37 | all | solved | unsolved | primes | unsolved&primes | lp2:21 | !5')
    r.add_argument('--concat', action='store_true', default=None, help='join the pages into one stream')
    r.add_argument('--runes', help='rune slice start:end'); r.add_argument('--lines'); r.add_argument('--section')
    r.add_argument('--step', action='append', help='name:param=value;param=0..28  (repeat, in order)')
    r.add_argument('--name')
    r.add_argument('--controls', type=int, help='shuffled controls (chance information)')
    r.add_argument('--seed', type=int)
    r.add_argument('--rank', choices=METRICS)
    r.add_argument('--top', type=int)
    r.add_argument('--log', choices=('all', 'top', 'none'), help='all = every output to results.jsonl')
    r.add_argument('--max-log-mb', type=float, dest='max_log_mb')
    r.add_argument('--min-word', type=int, dest='min_word')
    r.add_argument('--workers', type=int, help='1-4 (splits the work by page)')
    r.add_argument('--letters', help='treat spellings as equal when matching words: gp, uv, V=U,K=C, ...')
    r.add_argument('--out', help='output folder')
    r.add_argument('--sweep', help='key(s) to sweep at every offset: 761,interconnectedness,path')
    r.add_argument('--sweep-op', choices=('xor', 'add', 'sub', 'mod29_sub', 'mod29_add'))
    r.add_argument('--sweep-offsets', help='all or start:end')
    r.add_argument('--max-hits', type=int, help='stored hits per signature in a sweep (counts are always complete)')
    r.add_argument('--yes', action='store_true', help='do not ask before a large run')
    r.add_argument('--dry-run', action='store_true', help='show the size estimate only')
    l = sub.add_parser('list', help='list steps | transforms | readings | scorers | presets | pages')
    l.add_argument('what', choices=('steps', 'transforms', 'readings', 'scorers', 'presets', 'pages'))
    l.add_argument('name', nargs='?')
    sub.add_parser('wizard', help='interactive menu')
    sub.add_parser('selftest', help='validate on solved pages')
    p = sub.add_parser('replay', help='recompute a logged result'); p.add_argument('rundir'); p.add_argument('id', type=int)
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'list':
            listing(a.what, a.name)
        elif a.cmd == 'wizard':
            from . import wizard
            wizard.run()
        elif a.cmd == 'selftest':
            from . import selftest
            sys.exit(0 if selftest.run() else 1)
        elif a.cmd == 'replay':
            engine.replay(a.rundir, a.id)
        else:
            cfg = load_preset(a.preset) if a.preset else {}
            for k in ('pages', 'concat', 'runes', 'lines', 'section', 'name', 'controls', 'seed', 'rank', 'top', 'log',
                      'max_log_mb', 'min_word', 'workers', 'out', 'letters'):
                if getattr(a, k) is not None:
                    cfg[k] = getattr(a, k)
            if a.step:
                cfg.pop('pipelines', None); cfg['steps'] = a.step
            if a.sweep or a.sweep_op or a.sweep_offsets or a.max_hits:
                s = dict(cfg.get('sweep') or {})
                for k, v in (('key', a.sweep), ('op', a.sweep_op), ('offsets', a.sweep_offsets), ('max_hits', a.max_hits)):
                    if v is not None:
                        s[k] = v
                if 'key' not in s:
                    sys.exit('a sweep needs --sweep KEY')
                cfg['sweep'] = s
            if not cfg:
                sys.exit('give --preset and/or --step (or use: lpknife.py wizard)')
            engine.run(cfg, yes=a.yes, dry=a.dry_run)
    except (ValueError, FileNotFoundError) as e:
        sys.exit(f'error: {e}')
    except (KeyboardInterrupt, EOFError):
        sys.exit('\nstopped')
