"""Cheap validation on solved pages: the known cipher must rank first among a small candidate set."""
import csv, os
from .core import Stream, compile_steps, execute, load_all, STEPS
from . import data
from .score import score

F_DIVINITY = 'DIVINITY'
CASES = [
    ('page 1 (A WARNING): reversed Gematria', [1], 'atbash', 'WARNNG'),
    ('pages 2-3: Vigenere DIVINITY', [2, 3], 'vigenere(key=DIVINITY, op=sub, fskip=beam)', 'WELCOME'),
    ('page 4 (SOME WISDOM): plain', [4], 'plain', 'WISDOM'),
    ('pages 5-8: reversed Gematria + shift', [5, 6, 7, 8], 'atbash+shift', ''),
    ('pages 9-12: plain', [9, 10, 11, 12], 'plain', ''),
    ('pages 13-14: Vigenere FIRFUMFERENFE', [13, 14], 'vigenere(key=FIRFUMFERENFE, op=sub, fskip=beam)', ''),
    ('page 72 (AN END): prime-1 keystream', [72], 'stream(prime_minus_1, op=sub, fskip=beam)', 'END'),
    ('page 73 (PARABLE): plain', [73], 'plain', 'PARABLE'),
]

CANDIDATES = [
    ('plain', []),
    ('atbash', ['atbash']),
    ('shift', ['shift:b=1..28']),
    ('atbash+shift', ['atbash', 'shift:b=1..28']),
    ('vig', ['vigenere:key=DIVINITY,FIRFUMFERENFE;op=sub,add;fskip=beam;beam=60']),
    ('stream', ['stream:source=prime_minus_1,primes;op=sub,add;fskip=beam;beam=60']),
]


def label(kind, steps):
    if kind in ('plain', 'atbash', 'atbash+shift', 'shift'):
        return kind
    s = steps[-1]
    if kind == 'vig':
        return f"vigenere(key={s['key']}, op={s['op']}, fskip={s['fskip']})"
    return f"stream({s['source']}, op={s['op']}, fskip={s['fskip']})"


def run():
    load_all()
    ok_all = True
    print(f'{len(STEPS)} steps registered')
    for title, pages, expect, phrase in CASES:
        # Explicit opt-in: the selftest verifies the known solutions of solved pages.
        vals, seps = data.load_unit(pages, include_solved=True)
        start = Stream('num', vals, mod=29, seps=seps)
        rows = []
        for kind, specs in CANDIDATES:
            for steps, out in execute(compile_steps(specs), start):
                sc = score(out)
                rows.append((sc['quad'] if sc['quad'] is not None else -99, label(kind, steps), sc['text']))
        rows.sort(reverse=True)
        q, got, text = rows[0]
        flat = ''.join(ch for ch in text.upper() if ch.isalpha())
        ok = got == expect and phrase in flat
        ok_all &= ok
        print(f"{'PASS' if ok else 'FAIL'}  {title}: rank 1 of {len(rows)} = {got}  quad {q:.3f} (next {rows[1][0]:.3f})")
        print('      ' + text[:90].replace('\n', ' '))

    # Shed bit reading against a known result (page 37, index mod 12, raw intervals, bit offset 3)
    vals, seps = data.load_unit([37])
    comp = compile_steps(['notes:of=index', 'intervals:style=raw', 'shed_bits', 'pack:offset=3'])
    hx = next(execute(comp, Stream('num', vals, mod=29, seps=seps)))[1].data.hex()
    ok = hx == '3c2b95e9ab334f7c1ee14c538520fd01b2049f20e2740bd4696e4f0c9d37de63c9'
    ok_all &= ok
    print(f"{'PASS' if ok else 'FAIL'}  Shed bit reading reproduces the known page 37 bytes")

    # layered Base32 reading against the Interconnectedness transcription
    table = data.find_file('interconnectedness_notes.csv')
    m = [int(r['midi']) for r in csv.DictReader(open(table))]
    comp = compile_steps(['intervals:style=raw', 'shed_bits', 'shed_layers:anchor=804;direction=back,forward'])
    got = [o.data for _, o in execute(comp, Stream('num', m, mod=None, tag='note'))]
    ok = got == ['nojwij3laqodjr6e', 'fmyus4fesuixnnwr']
    ok_all &= ok
    print(f"{'PASS' if ok else 'FAIL'}  5-layer Base32 reading (back, forward) = {got}")
    ok_all &= new_features()
    ok_all &= mask_group_features()
    ok_all &= tried_log_features()
    ok_all &= guard_features()
    ok_all &= near_miss_features()
    print('SELFTEST', 'PASSED' if ok_all else 'FAILED')
    return ok_all


def new_features():
    """Round trips and known values for regroup, combine, bit widths and the prime-table schemes."""
    from .primes import primes_to_3301, grid
    from .score import views
    vals, seps = data.load_unit([37])
    base = Stream('num', vals, mod=29, seps=seps, page=37)

    def run_(steps, s=base):
        return next(execute(compile_steps(steps), s))[1]

    ok_all = True

    def check(name, cond):
        nonlocal ok_all
        ok_all &= bool(cond)
        print(f"{'PASS' if cond else 'FAIL'}  {name}")

    ps = primes_to_3301()
    check(f'primes up to 3301: {len(ps)} of them, last {ps[-1]}, 16 x 29 = {16 * 29}',
          len(ps) == 464 == 16 * 29 and ps[-1] == 3301 and [len(grid(l)) for l in ('16x29', '29x16', 'columns')] == [16, 29, 29]
          and grid('columns')[0][1] == grid('16x29')[1][0])
    ok = True
    for w in (1, 5, 7, 12, 17, 32):
        for o in ('msb', 'lsb'):
            a = run_([f'regroup:w_out={w};pad=zero;out_order={o}'])
            back = run_([f'regroup:w_in={w};w_out=5;in_order={o}'], a)
            ok &= back.data[:len(vals)] == vals
    check('regroup 5 -> 1,5,7,12,17,32 bits -> 5 gets the runes back (both bit orders)', ok)
    text = Stream('bytes', b'CICADA 3301')
    seven = run_(['regroup:w_in=7;w_out=8;pad=zero;out=bytes'], text)          # pack the text as 7-bit
    check('7-bit ASCII pack then unpack returns the text', run_(['regroup:w_out=7;out=bytes'], seven).data[:11] == text.data)
    for other in ('29', '61+29', 'file:761', 'hex:958d914cd55ca54cee292aaab5aa2acb'):
        a = run_([f'combine:other={other};mode=add', f'combine:other={other};mode=sub'])
        check(f'combine add then sub with {other[:20]} returns the page', a.data == vals)
    tr = Stream('bytes', bytes(vals), tag='index_byte')
    check('combine xor twice (bytes) returns the input', run_(['combine:other=29;mode=xor', 'combine:other=29;mode=xor'], tr).data == bytes(vals))
    n29 = len(data.load_unit([29])[0])
    m = min(len(vals), n29)
    check('interleave with page 29 then take every 2nd returns this page',
          run_(['combine:other=29;mode=interleave', 'skip:every=2']).data[:m] == vals[:m])
    check('concat / prepend lengths', len(run_(['combine:other=29;mode=concat']).data) == len(vals) + n29
          and run_(['combine:other=29;mode=prepend']).data[n29:] == vals)
    check('page as key: combine sub = stream source=page', run_(['combine:other=29;mode=sub']).data ==
          run_(['stream:source=page;key=29;op=sub']).data)
    check("pages '61+29' keeps the written order", data.ordered_groups('61+29,37') == [[61, 29], [37]])
    ok = True
    for mode in ('fixed', 'cycle', 'diag', 'line', 'word', 'page'):
        a = run_([f'primegrid:rowmode={mode};row=3;op=add', f'primegrid:rowmode={mode};row=3;op=sub'])
        ok &= a.data == vals
        b = run_([f'primegrid:rowmode={mode};row=3;op=beaufort', f'primegrid:rowmode={mode};row=3;op=beaufort'])
        ok &= b.data == vals
    check('primegrid: add/sub and beaufort twice round trip for all six row rules', ok)
    ok = all(run_([f'primesub:row={r};by={by};direction=encrypt', f'primesub:row={r};by={by};direction=decrypt']).data == vals
             for r in range(16) for by in ('mod29', 'mod12', 'last_digit', 'gap'))
    check('primesub: encrypt then decrypt, all 16 rows, 4 sort rules', ok)
    ok = all(run_([f'primeperm:row={r};kind={k};mode=apply', f'primeperm:row={r};kind={k};mode=undo']).data == vals
             for r in range(16) for k in ('block', 'columnar'))
    check('primeperm: apply then undo, all rows', ok)
    g = grid('16x29')
    check('primelookup: rune v -> v-th prime of the row', run_(['primelookup:row=2;m=29']).data == [g[2][v] % 29 for v in vals])
    check('prime streams: first key values',
          run_(['stream:source=primes3301;op=add'], Stream('num', [0] * 5, mod=29)).data == [2, 3, 5, 7, 11]
          and run_(['stream:source=gaps3301;op=add'], Stream('num', [0] * 5, mod=29)).data == [2, 1, 2, 2, 4])
    hexkey = 'hex:' + bytes(range(256)).hex() * 15
    check('primeoffset take reads the key at prime positions',
          run_([f'primeoffset:file={hexkey};op=take'], Stream('num', [0] * 5, mod=29)).data == bytes([2, 3, 5, 7, 11]))
    s = Stream('bits', [i % 3 == 0 for i in range(800)])
    s.data = [int(x) for x in s.data]
    a = list(execute(compile_steps(['shed_layers:layers=2,3;size=64,128;group=4,8;width=5,7']), s))
    check(f'shed_layers depth / length / group / width scan: {len(a)} of 16 settings ran', len(a) == 16)
    import base64 as b64m
    msg = bytes(range(65, 125))          # 60 bytes = whole groups for every encoding
    bits = Stream('bytes', msg)
    ok = all(run_([f'textenc:encoding={e}', f'textdecode:encoding={e}'], bits).data == msg
             for e in ('base32', 'base64', 'ascii85', 'b85', 'hex'))
    check('textenc then textdecode returns the bytes (base32, base64, ascii85, b85, hex)',
          ok and run_(['textenc:encoding=raw'], bits).data == msg
          and run_(['textenc:encoding=ascii85'], bits).data == b64m.a85encode(msg).decode()
          and run_(['textenc:encoding=b85'], bits).data == b64m.b85encode(msg).decode())
    out = [o.data for _, o in execute(compile_steps(['shed_layers:layers=5;size=128;encoding=base32,base64,ascii85,b85,hex,raw']), s)]
    check(f'80-bit layered reading in 6 encodings, lengths {[len(x) for x in out]}', [len(x) for x in out] == [16, 13, 13, 13, 20, 10])
    from .score import score as sc_
    word = Stream('text', 'DIUINITY')
    check('letter table: DIUINITY counts as DIVINITY only when V=U is on',
          'DIVINITY' in sc_(word, 4, 'V=U')['crib_list'] and 'DIVINITY' not in sc_(word)['crib_list']
          and 'DIVINITY' in sc_(word, 4, 'gp')['word_list'] + list(sc_(word, 4, 'gp')['crib_list']))
    check('letterswap replace and swap', run_(['letterswap:pairs=V=U,K=C'], Stream('text', 'VOK')).data == 'UOC'
          and run_(['letterswap:pairs=V=U;mode=swap'], Stream('text', 'UVA')).data == 'VUA')
    check('keyswap: ING=NG changes the key runes', run_(['vigenere:key=KING;keyswap=ING=NG']).data
          == run_(['vigenere:key=KNG']).data != run_(['vigenere:key=KING']).data)
    return ok_all


def mask_group_features():
    """mask (filter) and group (regroup) chaining, checked against the seven-method analysis run."""
    from .score import views
    ok_all = True

    def check(name, cond):
        nonlocal ok_all
        ok_all &= bool(cond)
        print(f"{'PASS' if cond else 'FAIL'}  {name}")

    def run_(steps, s):
        return next(execute(compile_steps(steps), s))[1]

    def flat(s):
        return ''.join(ch for ch in views(s)[0].upper() if ch.isalpha())

    vals, seps = data.load_unit([65])
    p65 = Stream('num', vals, mod=29, seps=seps, page=65)
    m = run_(['mask:mask=757;phase=10;keep=0'], p65)
    t = run_(['stream:source=prime_minus_1;op=add'], m)
    check(f'page 65 mask 757 phase 10 keep 0 keeps 29 runes ({len(m.data)})',
          len(m.data) == 29 and flat(t) == 'EAPREATTHEOANGSOENIANEOFMEOOENGNIADERGOEUS')
    check('mask 757 = literal bits 001011110101', run_(['mask:mask=001011110101;phase=10;keep=0'], p65).data == m.data
          and run_(['mask:mask=bits:001011110101;phase=10;keep=0'], p65).data == m.data)
    check('reverse_bits: 2228 reversed = 721', run_(['mask:mask=2228;reverse_bits=true'], p65).data == run_(['mask:mask=721'], p65).data)
    k1 = run_(['mask:mask=757;phase=10;keep=1'], p65)
    check('keep 1 and keep 0 split the page', len(k1.data) + len(m.data) == len(vals))
    check('mask=primes = primepos', run_(['mask:mask=primes'], p65).data == run_(['primepos'], p65).data)
    check('mask=list:3-5-7 keeps positions 3, 5, 7', run_(['mask:mask=list:3-5-7'], p65).data == [vals[2], vals[4], vals[6]])
    n = len(list(execute(compile_steps(['mask:mask=757,721,2228,3301;phase=0..11;keep=0,1']), p65)))
    check(f'mask/phase/keep scan enumerates 4 x 12 x 2 = {n}', n == 96)
    wm = run_(['mask:mask=757;unit=word'], p65)
    lm = run_(['mask:mask=757;unit=line'], p65)
    check(f'unit=word / unit=line keep whole words / lines ({len(wm.data)}, {len(lm.data)} runes)',
          0 < len(lm.data) <= len(wm.data) < len(vals) and wm.seps is not None)
    g = run_(['group:by=word'], t)
    gw = views(g)[0]
    check(f'group by=word shows the word breaks: {gw!r}'.replace('\n', ' '), g.data == t.data and ' ' in gw.strip())
    gsz = run_(['group:size=5'], m)
    gseps = [i for i, x in enumerate(gsz.seps) if x]
    check(f'group size=5 breaks after items {gseps}', gsz.data == m.data and gseps == [4, 9, 14, 19, 24])
    gr = run_(['group:columns=5;read=rows'], m)
    gc = run_(['group:columns=5;read=cols'], m)
    check('group grid: rows keeps order, cols reads down the columns',
          gr.data == m.data and gc.data == [m.data[r * 5 + c] for c in range(5) for r in range(6) if r * 5 + c < 29])
    b = Stream('bytes', bytes(range(24)))
    check('mask accepts bytes', len(run_(['mask:mask=757;keep=0'], b).data) < 24)
    return ok_all


def tried_log_features():
    """Persistent tried-methods log: canonical hashing, auto/user verdicts, persistence, skip-tried, export."""
    import os, tempfile
    from . import engine
    from .tried import TriedLog, canonical_recipe, recipe_hash
    ok_all = True

    def check(name, cond):
        nonlocal ok_all
        ok_all &= bool(cond)
        print(f"{'PASS' if cond else 'FAIL'}  {name}")

    r1 = canonical_recipe([65], [{'step': 'mask', 'mask': 757, 'phase': 10, 'keep': 0}])
    r2 = canonical_recipe([65], [{'step': 'mask', 'keep': 0, 'phase': 10, 'mask': 757}])
    check('canonical recipe hash is independent of parameter order', recipe_hash(r1) == recipe_hash(r2))

    with tempfile.TemporaryDirectory() as td:
        lp = os.path.join(td, 'tried_log.json')
        tl = TriedLog(lp)
        e_lead = tl.record(r1, {'quad': -5.1246, 'words': 4, 'cribs': 0}, plaintext='EA P REA T THEOANG')
        check('auto verdict flags strong score (-5.1246) as lead', e_lead['verdict'] == 'lead')

        r_dead = canonical_recipe([65], [{'step': 'atbash'}])
        e_dead = tl.record(r_dead, {'quad': -7.65, 'words': 0, 'cribs': 0}, plaintext='XYZQWERTY')
        check('auto verdict flags random-range score (-7.65) as dead while preserving plaintext',
              e_dead['verdict'] == 'dead' and e_dead['top_plaintext'] == 'XYZQWERTY')

        # Persistence across reload
        tl2 = TriedLog(lp)
        check('tried log persists across reload', tl2.is_dead(e_dead['hash']) and not tl2.is_dead(e_lead['hash']))

        # User verdict override survives re-run
        tl2.set_verdict(e_dead['hash'], verdict='lead', notes='keep watching')
        e_again = tl2.record(r_dead, {'quad': -7.65, 'words': 0, 'cribs': 0}, plaintext='XYZQWERTY')
        check('user verdict override is preserved across re-runs',
              e_again['verdict'] == 'lead' and e_again['verdict_source'] == 'user' and e_again['runs'] == 2)

        # Skip-tried in engine.run
        tl2.set_verdict(e_dead['hash'], verdict='dead')
        res = engine.run(dict(pages='65', steps=['atbash'], skip_tried=True, log_tried=False,
                              tried_log=lp, log='none', out=os.path.join(td, 'out')), yes=True, quiet=True)
        check('engine.run --skip-tried skips dead recipe', res['n'] == 0 and res['skipped_dead'] == 1)

        csv_out = tl2.export_csv()
        check('tried log exports valid CSV and JSON', e_lead['hash'] in csv_out and 'EA P REA T THEOANG' in csv_out
              and e_lead['hash'] in tl2.export_json())

    return ok_all


def guard_features():
    """Solved-page guard, duplicate step names and Workbench defaults."""
    import contextlib, importlib.util, io, json, tempfile
    from unittest import mock
    from . import engine, cli, core, wizard
    ok_all = True

    def check(name, cond):
        nonlocal ok_all
        ok_all &= bool(cond)
        print(f"{'PASS' if cond else 'FAIL'}  {name}")

    def capture(fn, *args, **kw):
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                res = fn(*args, **kw)
            except SystemExit as e:
                res, code = None, e.code
        return res, out.getvalue(), err.getvalue(), code

    def records(folder):
        with open(os.path.join(folder, 'results.jsonl'), encoding='utf-8') as f:
            return [p for line in f for p in json.loads(line)['pages']]

    expected = ('Notice: excluded solved master page(s) 72, 73; '
                'use --include-solved (Workbench: Include solved pages) to include them.')
    with tempfile.TemporaryDirectory() as td:
        log = os.path.join(td, 'tried.json')
        base = dict(steps=['atbash'], log='all', log_tried=False, tried_log=log, out=os.path.join(td, 'run'))

        for spec in ('all', 'primes', '70-74', '!37', '15,37,72', '72+37+73', 'lp2:55-57'):
            chosen, _, err, _ = capture(lambda: [n for g in engine.select_groups(spec)[0] for n in g])
            selected = capture(data.select_pages, spec)[0] if '+' not in spec else capture(data.ordered_groups, spec)[0]
            flat = [n for g in selected for n in (g if isinstance(g, list) else [g])]
            included = [n for g in engine.select_groups(spec, include_solved=True)[0] for n in g]
            check(f'solved-page guard: {spec} excludes solved pages by default and opt-in includes them',
                  not (set(chosen) & data.SOLVED) and not (set(flat) & data.SOLVED)
                  and bool(set(included) & data.SOLVED))

        res, out, err, _ = capture(engine.run, dict(base, pages='70-74'), yes=True, quiet=True)
        check('engine excludes solved pages and prints one notice',
              records(base['out']) == [70, 71] and err.strip().splitlines() == [expected])
        res, out, err, _ = capture(engine.run, dict(base, pages='70-74', include_solved=True), yes=True, quiet=True)
        check('engine include_solved=True includes solved pages without a notice',
              records(base['out']) == [70, 71, 72, 73] and not err)

        none_dir = os.path.join(td, 'none')
        res, out, err, _ = capture(engine.run, dict(base, pages='72', out=none_dir), yes=True, quiet=True)
        check('only solved pages: nothing runs and the reason is printed',
              res['n'] == 0 and not os.path.exists(none_dir) and 'excluded solved master page(s) 72;' in err
              and 'nothing was run' in err)

        # Replay of the opted-in run still requires a new opt-in.
        rep, _, err, _ = capture(engine.replay, base['out'], 3)
        rep2, _, err2, _ = capture(engine.replay, base['out'], 3, include_solved=True)
        rep3, _, _, _ = capture(engine.replay, base['out'], 1)
        check('replay excludes solved pages unless opted in again',
              rep is None and 'excluded solved master page(s) 72;' in err and rep2 is not None and rep3 is not None)

        # CLI flag, and a saved preset cannot enable the opt-in by itself.
        with mock.patch.object(engine, 'run') as mocked:
            preset = os.path.join(td, 'preset.json')
            with open(preset, 'w') as f:
                json.dump(dict(pages='72,37', steps=['atbash'], include_solved=True), f)
            mocked.return_value = None
            cli.main(['run', '--preset', preset, '--dry-run'])
            default_flag = mocked.call_args[0][0]['include_solved']
            cli.main(['run', '--preset', preset, '--dry-run', '--include-solved'])
            opted_flag = mocked.call_args[0][0]['include_solved']
        check('CLI --include-solved is required for each run', default_flag is False and opted_flag is True)

        try:
            data.load_unit([72])
            refused = False
        except ValueError:
            refused = True
        check('direct page loading refuses solved pages by default', refused)

        v, seps = data.load_unit([37], runes='0:8')
        key_out = next(execute(compile_steps(['stream:source=page;key=72;op=add']), Stream('num', v, mod=29, seps=seps)))[1]
        check('solved page text remains usable as a key', len(key_out.data) == 8)

        sw = dict(base, pages='71,72', runes='0:8', steps=[], out=os.path.join(td, 'sweep'),
                  sweep=dict(key='hex:' + '00' * 600, op='mod29_sub', offsets='0:1'))
        capture(engine.run, sw, yes=True, quiet=True)
        with open(os.path.join(td, 'sweep', 'sweep.jsonl'), encoding='utf-8') as f:
            swept = [json.loads(line)['pages'] for line in f]
        check('offset sweep excludes solved pages by default', swept == [[71]])

        cwd = os.getcwd()
        try:
            os.chdir(td)
            prompts = []
            def answer(prompt=''):
                prompts.append(prompt)
                if prompt.startswith('Pages ('):
                    return '72,37'
                return ''
            with mock.patch('builtins.input', side_effect=answer), \
                 mock.patch.object(wizard, 'build_pipeline', return_value=['atbash']), \
                 mock.patch.object(engine, 'run') as mocked:
                _, out, err, _ = capture(wizard.run)
                wcfg = mocked.call_args[0][0] if mocked.call_args else {}
            with open(os.path.join(td, 'presets_user', 'my_scan.json')) as f:
                saved = json.load(f)
            check('wizard excludes solved pages by default, prints the notice and does not save an opt-in',
                  wcfg.get('include_solved') is False and err.strip() ==
                  'Notice: excluded solved master page(s) 72; use --include-solved (Workbench: Include solved pages) to include them.'
                  and 'include_solved' not in saved)
        finally:
            os.chdir(cwd)

        # Collision: a plugin defining one new step and then a duplicate must fail completely.
        pdir = os.path.join(td, 'fake', 'plugins')
        os.makedirs(pdir)
        with open(os.path.join(pdir, 'collision.py'), 'w') as f:
            f.write("from lpk.core import step\n"
                    "@step('_guard_test_new', 'order')\n"
                    "def first(s):\n    return s\n"
                    "@step('atbash', 'order')\n"
                    "def duplicate(s):\n    return s\n")
        original = core.STEPS['atbash']
        error = ''
        try:
            with mock.patch.object(core, 'ROOT', os.path.join(td, 'fake')):
                core.load_plugin('collision')
        except ValueError as e:
            error = str(e)
        check('duplicate step name raises an error and keeps the original step',
              "duplicate step name 'atbash'" in error and core.STEPS['atbash'] is original
              and '_guard_test_new' not in core.STEPS and 'collision' not in core._PLUGINS)

        server_path = os.path.join(os.path.dirname(data.ROOT), 'workbench', 'server.py')
        if os.path.isfile(server_path):
            with mock.patch.dict(os.environ, {'LPKNIFE_TRIED_LOG': log}):
                spec = importlib.util.spec_from_file_location('lpknife_selftest_workbench', server_path)
                wb = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(wb)
                payload = dict(pages='70-74', runes='0:5', steps=['atbash'], log_tried=False)
                w1, _, err, _ = capture(wb._run_chain, payload)
                w2, _, _, _ = capture(wb._run_chain, dict(payload, include_solved=True))
                w3, _, _, _ = capture(wb._run_chain, dict(payload, pages='72'))
                w4, _, _, _ = capture(wb._run_chain, dict(payload, pages='37',
                                    input_items=[{'page': 72, 'n': 1}, {'page': 37, 'n': 1}]))
                pages_of = lambda w: sorted(p for r in w['results'] for p in r['pages'])
                check('Workbench excludes solved pages by default and returns the notice',
                      pages_of(w1) == [70, 71] and w1['summary']['notice'] == expected
                      and w3['results'] == [] and 'nothing was run' in (w3['summary']['message'] or ''))
                check('Workbench include_solved option includes solved pages',
                      pages_of(w2) == [70, 71, 72, 73] and w2['summary']['notice'] is None)
                check('Workbench custom rune selection excludes solved pages by default', pages_of(w4) == [37])

                from .tried import TriedLog
                tl = TriedLog(log)
                p2 = dict(pages='37', runes='0:5', steps=['atbash'])
                first, _, _, _ = capture(wb._run_chain, p2)
                tl.set_verdict(first['results'][0]['hash'], verdict='dead')
                again, _, _, _ = capture(wb._run_chain, p2)
                skipped, _, _, _ = capture(wb._run_chain, dict(p2, skip_tried=True))
                check('Workbench and CLI both rerun logged-dead recipes unless skip-tried is enabled',
                      again['summary']['executed'] == 1 and skipped['summary']['skipped_dead'] == 1
                      and engine.DEFAULTS['skip_tried'] is False)
    return ok_all


def near_miss_features():
    """Near-miss flag: calibration, length gate, transposition, substitution, random, readable English."""
    import os, random, tempfile
    from .core import Stream
    from .score import score
    from .nearmiss import calibration, MIN_LEN
    from . import engine
    from .data import LAT, key_to_indices
    ok_all = True

    def check(name, cond):
        nonlocal ok_all
        ok_all &= bool(cond)
        print(f"{'PASS' if cond else 'FAIL'}  {name}")

    cal = calibration()
    gp = cal['gp29']
    latin = cal['latin26']
    check(f"calibration uses solved plaintext ({gp['n']} GP runes), not a guessed IoC constant",
          gp['n'] >= 2000 and 1.6 < gp['mean'] < 1.95 and gp['window']['sd'] > 0
          and gp['random_window']['mean'] > 0.9 and gp['random_window']['mean'] < 1.1)
    check(f"Latin IoC is derived from Gutenberg unigrams ({latin['mean']:.3f}) with a measured spread",
          1.6 < latin['mean'] < 1.9 and latin['window']['sd'] > 0 and latin['n'] >= 2000)
    check('solved-page guard set is unchanged (calibration is not a scan)',
          data.SOLVED == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 72, 73})

    # Rebuild the same solved plaintext the calibrator uses.
    runes = []
    recipes = (
        ([1], ['atbash']),
        ([2, 3], ['vigenere:key=DIVINITY;op=sub;fskip=beam;beam=60']),
        ([4], []),
        ([5, 6, 7, 8], ['atbash', 'shift:b=3']),
        ([9, 10, 11, 12], []),
        ([13, 14], ['vigenere:key=FIRFUMFERENFE;op=sub;fskip=beam;beam=60']),
        ([15], []),
        ([72], ['stream:source=prime_minus_1;op=sub;fskip=beam;beam=60']),
        ([73], []),
    )
    for pages, steps in recipes:
        vals, seps = data.load_unit(pages, include_solved=True)
        start = Stream('num', vals, mod=29, seps=seps)
        out = start if not steps else next(execute(compile_steps(steps), start))[1]
        runes.extend(out.data)
    sample = runes[:400]

    plain = score(Stream('num', sample, mod=29))
    check('real English is not called a near-miss (quad already readable)',
          plain['near_miss'] is False and plain['quad'] is not None and plain['quad'] >= -6.20
          and plain['near_miss_info']['english_like'] is True
          and plain.get('readable') is True and plain.get('quad_pass') is True)

    rev = score(Stream('num', list(reversed(sample)), mod=29))
    check('transposed English flags as a near-miss with a transposition hint',
          rev['near_miss'] is True and rev['near_miss_info']['hint_kind'] == 'transposition'
          and rev['quad'] < -6.20)

    w = 8
    rows = [sample[i:i + w] for i in range(0, len(sample), w)]
    trans = [row[c] for c in range(w) for row in rows if c < len(row)]
    col = score(Stream('num', trans, mod=29))
    check('columnar transposition flags as a near-miss with a transposition hint',
          col['near_miss'] is True and col['near_miss_info']['hint_kind'] == 'transposition')

    shifted = score(Stream('num', [(x + 7) % 29 for x in sample], mod=29))
    check('Caesar-shifted English flags as a near-miss with a substitution hint',
          shifted['near_miss'] is True and shifted['near_miss_info']['hint_kind'] == 'substitution')

    rng = random.Random(3301)
    perm = list(range(29)); rng.shuffle(perm)
    mono = score(Stream('num', [perm[x] for x in sample], mod=29))
    check('monoalphabetic-substituted English flags as a near-miss with a substitution hint',
          mono['near_miss'] is True and mono['near_miss_info']['hint_kind'] == 'substitution')

    rnd = score(Stream('num', [rng.randrange(29) for _ in range(400)], mod=29))
    check('random text is not flagged as a near-miss',
          rnd['near_miss'] is False and rnd['near_miss_info']['english_like'] is False)

    short = score(Stream('num', list(reversed(sample[:30])), mod=29))
    check(f'short output (n=30 < {MIN_LEN}) is not flagged',
          short['near_miss'] is False and short['near_miss_info']['too_short'] is True)

    text = ''.join(LAT[v] for v in sample)
    lat_plain = score(Stream('text', text))
    lat_rev = score(Stream('text', text[::-1]))
    lat_shift = score(Stream('text', ''.join(chr((ord(ch) - 65 + 5) % 26 + 65) for ch in text)))
    check('Latin readable English is not a near-miss; reversed Latin flags as transposition',
          lat_plain['near_miss'] is False and lat_rev['near_miss'] is True
          and lat_rev['near_miss_info']['hint_kind'] == 'transposition')
    check('Latin Caesar shift flags as a near-miss with a substitution hint',
          lat_shift['near_miss'] is True and lat_shift['near_miss_info']['hint_kind'] == 'substitution')

    key = key_to_indices('DIVINITY')
    vig = [(sample[i] + key[i % len(key)]) % 29 for i in range(len(sample))]
    vig_sc = score(Stream('num', vig, mod=29))
    check('leftover Vigenere flags as a near-miss with a polyalphabetic hint',
          vig_sc['near_miss'] is True and vig_sc['near_miss_info']['hint_kind'] == 'polyalphabetic')

    # Guard still excludes solved pages; near-miss does not change that.
    kept, excluded = data.filter_solved([4, 37, 72], include_solved=False)
    check('solved-page guard still excludes solved pages by default',
          kept == [37] and excluded == [4, 72])

    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, 'run')
        res = engine.run(dict(pages='37', steps=['reverse'], log='all', log_tried=False,
                              out=out, near_miss=True, top=5), yes=True, quiet=True)
        recs = [__import__('json').loads(line) for line in open(os.path.join(out, 'results.jsonl'), encoding='utf-8')]
        check('engine keeps every output and records near_miss on each scored row',
              res['n'] == len(recs) == 1 and 'near_miss' in recs[0] and recs[0]['text'])
        summary = open(os.path.join(out, 'summary.md'), encoding='utf-8').read()
        check('summary.md reports the near-miss count', 'Near-misses:' in summary)

        # Workbench returns the flag and a near-miss list without dropping ranked rows.
        import importlib.util
        server_path = os.path.join(os.path.dirname(data.ROOT), 'workbench', 'server.py')
        spec = importlib.util.spec_from_file_location('lpknife_nearmiss_workbench', server_path)
        wb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(wb)
        w = wb._run_chain(dict(pages='37', steps=['reverse'], log_tried=False, top=5))
        check('Workbench results carry the near-miss flag and keep the full output text',
              w['results'] and 'near_miss' in w['results'][0] and w['results'][0]['text']
              and 'near_miss_count' in w['summary'] and 'near_misses' in w)

    return ok_all
