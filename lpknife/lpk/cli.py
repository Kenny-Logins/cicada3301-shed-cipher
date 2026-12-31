import argparse, json, os, sys
from .core import STEPS, load_all
from .data import ROOT, select_pages, status, load_unit, no_pages_message
from .score import METRICS, MAGICS
from . import engine
from .tried import TriedLog, VERDICTS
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


def listing(what, name, include_solved=False):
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
              'low_entropy; magic = file signatures at any position (longer signatures weigh more).\n'
              'near-miss = garbled text whose IoC still looks English (hint only; nothing is dropped).\n'
              'Bits, hex and raw bytes are scored too: bits are packed, hex is decoded, then letter IoC\n'
              'or byte-level IoC/entropy is compared with an English-ASCII calibration.')
        print('File signatures: ' + ', '.join(n for n, _ in MAGICS))
    elif what == 'pages':
        nums = select_pages(name or 'all', include_solved=include_solved)
        for n in nums:
            # Counts only; solved pages still require the opt-in.
            v, _ = load_unit([n], include_solved=include_solved)
            image = 1 if n == 1 else n + 1
            print(f'{n:3d}  {status(n):8s} {len(v):4d} runes  (image {image:02d})' + (f'  (LP2 page {n - 16})' if n >= 16 else ''))
        if not nums:
            print(no_pages_message(name), file=sys.stderr)


def handle_log(a):
    tlog = TriedLog(a.tried_log)
    if a.log_cmd == 'stats':
        st = tlog.stats()
        print(f"Tried log: {tlog.path}")
        print(f"  total:    {st['total']}")
        print(f"  lead:     {st['lead']}")
        print(f"  dead:     {st['dead']}")
        print(f"  untested: {st['untested']}")
        print(f"  near-miss:{st.get('near_miss', 0)}")
    elif a.log_cmd == 'list':
        rows = tlog.list_entries(verdict=a.verdict, page=a.page, q=a.q, sort=a.sort, limit=a.limit,
                                 near_miss=True if a.near_miss else None)
        if not rows:
            print('No matching entries in tried log.')
            return
        for e in rows:
            sc = f"{e['best_score']:.4f}" if isinstance(e.get('best_score'), (int, float)) else 'n/a'
            pages = '+'.join(map(str, e.get('recipe', {}).get('pages') or []))
            nm = '  NEAR-MISS' if e.get('near_miss') else ''
            print(f"{e['hash']}  [{e['verdict']:8s}]  {e.get('metric','quad')}={sc:>8s}  p{pages}  runs={e.get('runs',1)}  {e.get('last_tried','')}{nm}")
            print(f"  cli:  {e.get('recipe_cli','')}")
            print(f"  text: {e.get('top_plaintext','')}")
            if e.get('near_miss') and e.get('near_miss_info'):
                info = e['near_miss_info']
                print(f"  near-miss hint: {info.get('hint_kind')} ioc={info.get('ioc')} ({info.get('hint')})")
            if e.get('notes'):
                print(f"  note: {e['notes']}")
    elif a.log_cmd == 'set':
        if a.verdict is None and a.notes is None:
            sys.exit('provide --verdict and/or --notes')
        e = tlog.set_verdict(a.hash, verdict=a.verdict, notes=a.notes)
        print(f"Updated {e['hash']}: verdict={e['verdict']} ({e['verdict_source']}) notes={e.get('notes', '')!r}")
    elif a.log_cmd == 'export':
        out = tlog.export_csv() if a.format == 'csv' else tlog.export_json()
        if a.out:
            with open(a.out, 'w', encoding='utf-8') as f:
                f.write(out)
            print(f"Exported tried log ({a.format}) to {a.out}")
        else:
            print(out)


def handle_ui(a):
    repo_root = os.path.abspath(os.path.join(ROOT, '..'))
    srv_path = os.path.join(repo_root, 'workbench', 'server.py')
    if not os.path.isfile(srv_path):
        sys.exit(f'Workbench server not found at {srv_path}')
    import importlib.util
    spec = importlib.util.spec_from_file_location('lpknife_workbench_server', srv_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.serve(host=a.host, port=a.port)


def main(argv=None):
    for st in (sys.stdout, sys.stderr):
        if hasattr(st, 'reconfigure'):
            st.reconfigure(errors='replace')

    if sys.stdout.isatty():
        print(BANNER)
        print()

    ap = argparse.ArgumentParser(prog='lpknife.py', description='Liber Primus solving Swiss Army knife')
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('run', help='run a preset and/or a chain of --step')
    r.add_argument('--preset')
    r.add_argument('--pages', help='37 | 16-71 | 17,29,37 | all | solved | unsolved | primes | unsolved&primes | lp2:21 | !5')
    r.add_argument('--include-solved', action='store_true',
                   help='also run on already-solved master pages (1-15, 72, 73); excluded by default')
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
    r.add_argument('--max-hits', type=int, help='stored hits per signature in a sweep (counts are always complete; near-miss offsets use the same cap, at least 5000)')
    r.add_argument('--skip-tried', action='store_true', default=None, help='skip recipes already logged as dead in tried_log.json')
    r.add_argument('--no-log-tried', action='store_true', help='do not write this run to tried_log.json')
    r.add_argument('--tried-log', help='path to tried_log.json (default: lpknife/tried_log.json)')
    r.add_argument('--yes', action='store_true', help='do not ask before a large run')
    r.add_argument('--dry-run', action='store_true', help='show the size estimate only')
    r.add_argument('--near-miss', action='store_true', dest='near_miss',
                   help='print every near-miss output in full (garbled text with English-like IoC; also applies to --sweep)')
    r.add_argument('--continue-key', action='store_true', dest='continue_key',
                   help='continue keyed steps across the selected pages in order instead of restarting each page')

    l = sub.add_parser('list', help='list steps | transforms | readings | scorers | presets | pages')
    l.add_argument('what', choices=('steps', 'transforms', 'readings', 'scorers', 'presets', 'pages'))
    l.add_argument('name', nargs='?')
    l.add_argument('--include-solved', action='store_true', help='include already-solved pages when listing pages')

    lg = sub.add_parser('log', help='inspect, tag, or export the persistent tried-methods log')
    lg.add_argument('--tried-log', help='path to tried_log.json')
    lg_sub = lg.add_subparsers(dest='log_cmd', required=True)
    lg_list = lg_sub.add_parser('list', help='list tried recipes')
    lg_list.add_argument('--verdict', choices=('all',) + VERDICTS, default='all')
    lg_list.add_argument('--page', type=int)
    lg_list.add_argument('--q', help='search hash, CLI, plaintext or notes')
    lg_list.add_argument('--sort', choices=('last_tried', 'first_tried', 'best_score', 'runs'), default='last_tried')
    lg_list.add_argument('--limit', type=int, default=50)
    lg_list.add_argument('--near-miss', action='store_true', help='only entries flagged as near-miss')
    lg_set = lg_sub.add_parser('set', help='set verdict or notes on a logged recipe')
    lg_set.add_argument('hash')
    lg_set.add_argument('--verdict', choices=VERDICTS)
    lg_set.add_argument('--notes')
    lg_sub.add_parser('stats', help='show tried-log counts')
    lg_exp = lg_sub.add_parser('export', help='export tried log to JSON or CSV')
    lg_exp.add_argument('--format', choices=('json', 'csv'), default='json')
    lg_exp.add_argument('--out')

    ui = sub.add_parser('ui', help='launch the LPKnife Workbench web UI')
    ui.add_argument('--host', default=os.getenv('LP_BIND', '127.0.0.1'))
    ui.add_argument('--port', type=int, default=int(os.getenv('LP_PORT', '3301')))

    wz = sub.add_parser('wizard', help='interactive menu')
    wz.add_argument('--include-solved', action='store_true', help='include already-solved pages in this wizard session')
    sub.add_parser('selftest', help='validate on solved pages')
    p = sub.add_parser('replay', help='recompute a logged result'); p.add_argument('rundir'); p.add_argument('id', type=int)
    p.add_argument('--include-solved', action='store_true', help='allow replaying a result on already-solved pages')
    from .stack_cli import add_stack_parser
    add_stack_parser(sub)
    from .crib_cli import add_crib_parsers
    add_crib_parsers(sub)
    from .modelfit_cli import add_modelfit_parser
    add_modelfit_parser(sub)
    from .search_cli import add_search_parser
    add_search_parser(sub)
    from .runkey_cli import add_runkey_parser
    add_runkey_parser(sub)
    from .cluster_cli import add_cluster_parser
    add_cluster_parser(sub)
    a = ap.parse_args(argv)
    try:
        if a.cmd == 'list':
            listing(a.what, a.name, a.include_solved)
        elif a.cmd == 'log':
            handle_log(a)
        elif a.cmd == 'stack':
            from .stack_cli import handle_stack
            rc = handle_stack(a)
            if rc:
                sys.exit(rc)
        elif a.cmd == 'crib':
            from .crib_cli import handle_crib
            rc = handle_crib(a)
            if rc:
                sys.exit(rc)
        elif a.cmd == 'seqid':
            from .crib_cli import handle_seqid
            rc = handle_seqid(a)
            if rc:
                sys.exit(rc)
        elif a.cmd == 'modelfit':
            from .modelfit_cli import handle_modelfit
            rc = handle_modelfit(a)
            if rc:
                sys.exit(rc)
        elif a.cmd == 'search':
            from .search_cli import handle_search
            rc = handle_search(a)
            if rc:
                sys.exit(rc)
        elif a.cmd == 'runkey':
            from .runkey_cli import handle_runkey
            rc = handle_runkey(a)
            if rc:
                sys.exit(rc)
        elif a.cmd == 'cluster':
            from .cluster_cli import handle_cluster
            rc = handle_cluster(a)
            if rc:
                sys.exit(rc)
        elif a.cmd == 'ui':
            handle_ui(a)
        elif a.cmd == 'wizard':
            from . import wizard
            wizard.run(include_solved=a.include_solved)
        elif a.cmd == 'selftest':
            from . import selftest
            sys.exit(0 if selftest.run() else 1)
        elif a.cmd == 'replay':
            if engine.replay(a.rundir, a.id, include_solved=a.include_solved) is None:
                sys.exit(1)
        else:
            cfg = load_preset(a.preset) if a.preset else {}
            for k in ('pages', 'concat', 'runes', 'lines', 'section', 'name', 'controls', 'seed', 'rank', 'top', 'log',
                      'max_log_mb', 'min_word', 'workers', 'out', 'letters', 'skip_tried', 'tried_log', 'near_miss'):
                if getattr(a, k) is not None:
                    cfg[k] = getattr(a, k)
            if a.no_log_tried:
                cfg['log_tried'] = False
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
            # The opt-in applies to this invocation only; presets and saved configs cannot enable it.
            cfg['include_solved'] = bool(a.include_solved)
            if getattr(a, 'continue_key', False):
                from .continue_cli import handle_continue_run
                rc = handle_continue_run(cfg, include_solved=bool(a.include_solved))
                if rc:
                    sys.exit(rc)
                return
            res = engine.run(cfg, yes=a.yes, dry=a.dry_run)
            if res and res.get('excluded_solved') and res.get('dir') is None:
                sys.exit(1)
    except (ValueError, FileNotFoundError, KeyError) as e:
        sys.exit(f'error: {e}')
    except (KeyboardInterrupt, EOFError):
        sys.exit('\nstopped')
