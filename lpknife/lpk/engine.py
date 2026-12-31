"""Run a configuration: estimate, confirm, scan, control shuffles, logs, summary, replay."""
import os, sys, json, time, random, heapq, itertools
from . import data
from .core import Stream, compile_steps, combos, execute, load_all, apply_step
from .score import score, METRICS, views
from . import sweep as sweepmod
from .tried import TriedLog, canonical_recipe, recipe_hash
from .nearmiss import tag as near_miss_tag, format_info as near_miss_format

DEFAULTS = dict(name='run', pages='37', concat=False, runes=None, lines=None, section=None, controls=0, seed=3301,
                rank='quad', top=10, log='all', max_log_mb=200, min_word=4, confirm_above=20000, workers=1,
                sweep=None, out=None, letters=None, skip_tried=False, log_tried=True, tried_log=None,
                include_solved=False, near_miss=False)


def normalise(cfg):
    c = {**DEFAULTS, **{k: v for k, v in cfg.items() if v is not None}}
    if 'pipelines' not in c:
        c['pipelines'] = [dict(name=c['name'], steps=c.pop('steps', []))]
    c.pop('steps', None)
    c['pipelines'] = [dict(name=p.get('name', f'p{i}'), steps=p['steps']) if isinstance(p, dict) else dict(name=f'p{i}', steps=p)
                      for i, p in enumerate(c['pipelines'])]
    if c['rank'] not in METRICS:
        raise ValueError(f'rank must be one of {METRICS}')
    return c


def select_groups(spec, concat=False, include_solved=False):
    # Shared page selection for the CLI, wizard and Workbench -> (groups, excluded solved pages).
    if '+' in str(spec):
        groups = data.ordered_groups(spec, include_solved=True)   # '61+29,37' = pages joined in the order written
    else:
        nums = data.select_pages(spec, include_solved=True)
        groups = [nums] if concat else [[n] for n in nums]
    out, excluded = [], set()
    for g in groups:
        kept, ex = data.filter_solved(g, include_solved)
        excluded.update(ex)
        if kept:
            out.append(kept)
    return out, sorted(excluded)


def units(c):
    include = c.get('include_solved') is True
    groups, excluded = select_groups(c['pages'], c['concat'], include)
    if excluded:
        print(data.solved_notice(excluded), file=sys.stderr, flush=True)
    out = []
    for g in groups:
        vals, seps = data.load_unit(g, c['runes'], c['lines'], c['section'], include_solved=include)
        if vals:
            label = str(g[0]) if len(g) == 1 else ('+'.join(map(str, g)) if len(g) <= 6 else f'{g[0]}-{g[-1]} ({len(g)} pages joined)')
            out.append(dict(pages=g, label=label, vals=vals, seps=seps))
    return out


def selection_text(items):
    """Rune Select items [{'page': p, 'n': n}] -> rune text.

    Original separators stay between neighbouring runes on the same page;
    '-' joins non-neighbours; '&' marks a page change.
    """
    raw_pages = data.pages()
    cache = {}
    out = []
    prev = None
    for it in items:
        p = int(it['page']); n = int(it['n'])
        if p not in raw_pages:
            raise ValueError(f'page {p} has no transcription')
        if p not in cache:
            cache[p] = data.parse_runes(raw_pages[p])
        vals, seps = cache[p][0], cache[p][1]
        if not 1 <= n <= len(vals):
            raise ValueError(f'page {p} has no rune #{n}')
        if prev is not None:
            pp, pn = prev
            if pp != p:
                out.append('&')
            elif n == pn + 1:
                out.append(seps[pn - 1] if pn - 1 < len(seps) else '')
            else:
                out.append('-')
        out.append(data.RUNES[vals[n - 1]])
        prev = (p, n)
    return ''.join(out)


def units_from_selection(items, include_solved=False):
    """Custom rune selection -> (units, excluded solved pages, selection text or None).

    Solved pages in the selection are dropped unless include_solved is True.
    """
    if not isinstance(items, list):
        raise ValueError('input_items must be a list of {page, n}')
    src_pages = sorted({int(it['page']) for it in items})
    kept_pages, excluded = data.filter_solved(src_pages, include_solved)
    if excluded:
        print(data.solved_notice(excluded), file=sys.stderr, flush=True)
    kept_items = [it for it in items if int(it['page']) in kept_pages]
    if not kept_items:
        return [], excluded, None
    text = selection_text(kept_items)
    vals, seps, _, _ = data.parse_runes(text)
    unit = dict(pages=kept_pages, label='selection', vals=vals, seps=seps, custom=True)
    return [unit], excluded, text


def _as_pipelines(pipelines):
    if not pipelines:
        return [dict(name='run', steps=[])]
    if isinstance(pipelines[0], dict) and 'steps' in pipelines[0]:
        return [dict(name=p.get('name', f'p{i}'), steps=p['steps']) for i, p in enumerate(pipelines)]
    return [dict(name='run', steps=list(pipelines))]


def trace_pipeline(compiled, start):
    """Per-step views of one compiled chain. Fan-out steps keep the first output, as the Workbench did."""
    cur = start
    trace = [dict(index=0, step='input', kind=cur.kind, length=len(cur.data), text=views(cur)[0])]
    for idx, (sd, grid) in enumerate(compiled, 1):
        params = {k: v[0] for k, v in grid.items()}
        try:
            outs = apply_step(sd, cur, params)
            cur = outs[0][1] if outs else cur
            trace.append(dict(index=idx, step=sd.name, params=params, kind=cur.kind,
                              length=len(cur.data), text=views(cur)[0]))
        except Exception as exc:
            trace.append(dict(index=idx, step=sd.name, error=str(exc)))
            break
    return trace


def execute_and_score(units, pipelines, *, min_word=4, letters=None, skip_hashes=None,
                      recipe_kw=None, shuffle_seed=None, errors=None, traces=False):
    """Execute pipelines on units and score every output.

    Pure with respect to run folders and the tried log: it neither writes nor reads them.
    skip_hashes, when given, drops matching recipe hashes (skip-tried). Custom rune
    selections and per-step traces are supported so the CLI and the Workbench share this path.

    Returns dict(rows, errors, skipped, skipped_hashes, traces).
    Each row has key, pages, unit, pipeline, steps, stream, scores, recipe, hash.
    """
    load_all()
    errors = errors if errors is not None else {}
    recipe_kw = recipe_kw or {}
    pipes = _as_pipelines(pipelines)
    compiled = [(p, compile_steps(p['steps'])) for p in pipes]
    skip_hashes = skip_hashes or set()
    rows, skipped_hashes = [], []
    skipped = 0
    n_combos = sum(combos(comp) for _, comp in compiled)
    want_trace = bool(traces) and len(units) == 1 and n_combos == 1
    trace = None
    for u in units:
        vals = u['vals']
        if shuffle_seed is not None:
            vals = vals[:]
            random.Random(shuffle_seed).shuffle(vals)
        start = Stream('num', vals, mod=29, seps=u['seps'], tag='rune',
                       page=(u['pages'][0] if u['pages'] else None))
        if want_trace and compiled:
            trace = trace_pipeline(compiled[0][1], start)
            if trace:
                trace[0]['step'] = f"Page {u.get('label', '')} (input runes)"
        for pi, (p, comp) in enumerate(compiled):
            for k, (steps, out) in enumerate(execute(comp, start, errors)):
                crec = canonical_recipe(
                    u['pages'], steps,
                    runes=recipe_kw.get('runes'), lines=recipe_kw.get('lines'),
                    section=recipe_kw.get('section'), letters=recipe_kw.get('letters', letters),
                    concat=recipe_kw.get('concat'),
                )
                h = recipe_hash(crec)
                if skip_hashes and h in skip_hashes:
                    skipped += 1
                    skipped_hashes.append(h)
                    continue
                sc = score(out, min_word, letters)
                rows.append(dict(
                    key=(u['label'], pi, k), pages=u['pages'], unit=u['label'],
                    pipeline=p['name'], steps=steps, stream=out, scores=sc,
                    recipe=crec, hash=h,
                ))
    if want_trace and len(rows) != 1:
        trace = None
    return dict(rows=rows, errors=errors, skipped=skipped, skipped_hashes=skipped_hashes, traces=trace)


def estimate(c, us):
    """Rough count of outputs, bytes to be logged, and sweep byte-operations."""
    total = size = sweep_ops = 0
    for p in c['pipelines']:
        comp = compile_steps(p['steps'])
        n = combos(comp)
        for u in us:
            L = len(u['vals'])
            fan = 1
            for sd, grid in comp:
                if sd.fan and 'all' in grid.get('anchor', []):
                    fan *= max(1, L - (min(grid.get('layers', [1])) * min(grid.get('size', [128]))) + 1)
            total += n * fan
            if c['sweep']:
                for cfg in sweep_cfgs(c):
                    off = sweepmod.sweep_size(L, cfg)
                    sweep_ops += n * off * L
                    size += n * 250_000
            elif c['log'] == 'all':
                size += n * fan * (600 + 8 * L)
    return dict(outputs=total, runs_with_controls=total * (1 + c['controls']), log_mb=size / 1e6, sweep_byte_ops=sweep_ops)


def sweep_cfgs(c):
    s = c['sweep']
    keys = s['key'] if isinstance(s['key'], list) else str(s['key']).split(',')
    return [{**s, 'key': k.strip()} for k in keys]


def confirm(c, est, yes):
    print(f"Estimate: {est['outputs']:,} outputs ({est['runs_with_controls']:,} with {c['controls']} shuffled controls), "
          f"log about {est['log_mb']:.1f} MB" + (f", sweep {est['sweep_byte_ops']:.2e} byte operations" if c['sweep'] else ''))
    big = (est['runs_with_controls'] > c['confirm_above'] or est['log_mb'] > c['max_log_mb'] or est['sweep_byte_ops'] > 3e9)
    if est['log_mb'] > c['max_log_mb']:
        print(f"WARNING: estimated log is over the {c['max_log_mb']} MB cap. Logging stops at the cap (top results are "
              "always saved). Raise it with --max-log-mb, or use --log top.")
    if big and not yes:
        if not sys.stdin.isatty():
            sys.exit('Large run. Add --yes to run it (or --dry-run to only see the estimate).')
        if input('This is a large run. Continue? [y/N] ').strip().lower() != 'y':
            sys.exit('Cancelled.')


class Capped:
    def __init__(self, path, max_mb):
        self.f = open(path, 'w', encoding='utf-8')
        self.left = max_mb * 1e6
        self.written = self.omitted = 0

    def add(self, rec):
        line = json.dumps(rec, ensure_ascii=False) + '\n'
        n = len(line.encode())
        if n <= self.left:
            self.f.write(line); self.left -= n; self.written += 1
        else:
            self.omitted += 1; self.left = 0


def unit_records(c, u, errors, shuffle_seed=None):
    vals = u['vals']
    if shuffle_seed is not None:
        vals = vals[:]
        random.Random(shuffle_seed).shuffle(vals)
    start = Stream('num', vals, mod=29, seps=u['seps'], tag='rune', page=u['pages'][0])
    for pi, p in enumerate(c['pipelines']):
        for k, (steps, out) in enumerate(execute(compile_steps(p['steps']), start, errors)):
            yield (u['label'], pi, k), p['name'], steps, out


def _metric(sc, m):
    v = sc.get(m)
    return float('-inf') if v is None else float(v)


def _job(args):
    c, u, seed, dead = args
    load_all()
    errors = {}
    scored = execute_and_score(
        [u], c['pipelines'],
        min_word=c['min_word'], letters=c.get('letters'),
        skip_hashes=dead if seed is None else None,
        recipe_kw=dict(runes=c.get('runes'), lines=c.get('lines'),
                       section=c.get('section'), letters=c.get('letters'),
                       concat=c.get('concat')),
        shuffle_seed=seed, errors=errors,
    )
    out = []
    if seed is None:
        for row in scored['rows']:
            out.append((row['key'], row['pipeline'], row['steps'], row['scores']))
    else:
        for row in scored['rows']:
            out.append((row['key'], {m: _metric(row['scores'], m) for m in METRICS}))
    return u, out, scored['errors'], scored['skipped']


def _map(c, jobs):
    if c['workers'] > 1:
        import multiprocessing as mp
        with mp.Pool(min(4, c['workers'])) as pool:
            yield from pool.imap(_job, jobs)
    else:
        for j in jobs:
            yield _job(j)


def run(cfg, yes=False, dry=False, quiet=False):
    load_all()
    c = normalise(cfg)
    us = units(c)
    if not us:
        _, excluded = select_groups(c['pages'], c['concat'], c.get('include_solved') is True)
        if excluded:
            print(data.no_pages_message(c['pages']), file=sys.stderr, flush=True)
            return dict(dir=None, n=0, skipped_dead=0, tops={m: [] for m in METRICS}, errors={},
                        excluded_solved=excluded, near_misses=[], near_miss_count=0)
    for p in c['pipelines']:
        compile_steps(p['steps'])
    est = estimate(c, us)
    if dry:
        print(f"{len(us)} unit(s), {len(c['pipelines'])} pipeline(s)"); print(est); return None
    if not quiet or est['runs_with_controls'] > c['confirm_above']:
        confirm(c, est, yes)
    outdir = c['out'] or os.path.join('lpk_runs', f"{c['name']}-{time.strftime('%Y%m%d-%H%M%S')}")
    os.makedirs(outdir, exist_ok=True)
    json.dump(c, open(os.path.join(outdir, 'config.json'), 'w'), indent=1)
    if c['sweep']:
        return run_sweep(c, us, outdir, quiet)

    tlog = TriedLog(c.get('tried_log')) if (c.get('skip_tried') or c.get('log_tried')) else None
    dead = tlog.dead_hashes() if (tlog and c.get('skip_tried')) else set()
    log = Capped(os.path.join(outdir, 'results.jsonl'), c['max_log_mb']) if c['log'] == 'all' else None
    heaps = {m: [] for m in METRICS}
    errors, rid, skipped_dead, seen = {}, 0, 0, itertools.count()
    tried_batch = []
    near_misses = []
    for u, recs, err, sk in _map(c, [(c, u, None, dead) for u in us]):
        skipped_dead += sk
        for k, v in err.items():
            errors[k] = errors.get(k, 0) + v
        for key, pname, steps, sc in recs:
            rid += 1
            rec = dict(id=rid, pages=u['pages'], unit=u['label'], pipeline=pname, steps=steps, **sc)
            if log:
                log.add(rec)
            if sc.get('near_miss'):
                near_misses.append(rec)
            if tlog and c.get('log_tried') and (len(tried_batch) <= 500 or sc.get('near_miss')):
                crec = canonical_recipe(u['pages'], steps, runes=c.get('runes'), lines=c.get('lines'),
                                        section=c.get('section'), letters=c.get('letters'), concat=c.get('concat'))
                tried_batch.append(dict(recipe=crec, scores=sc, plaintext=sc.get('text', ''), metric=c['rank']))
            for m in METRICS:
                v = _metric(sc, m)
                if v == float('-inf') or (m in ('words', 'cribs', 'magic') and v == 0):
                    continue
                item = (v, -next(seen), key, rec)
                h = heaps[m]
                if len(h) < c['top']:
                    heapq.heappush(h, item)
                elif item[:2] > h[0][:2]:
                    heapq.heapreplace(h, item)
        del recs

    # shuffled controls: chance comparisons, information only
    controls = None
    if c['controls']:
        wanted = {it[2] for h in heaps.values() for it in h}
        best = {m: [] for m in METRICS}
        same = {k: [] for k in wanted}
        for i in range(c['controls']):
            mx = {m: float('-inf') for m in METRICS}
            for u, recs, _, _ in _map(c, [(c, u, c['seed'] + 1000 * i + j, set()) for j, u in enumerate(us)]):
                for key, vals in recs:
                    for m in METRICS:
                        mx[m] = max(mx[m], vals[m])
                    if key in same:
                        same[key].append(vals)
            for m in METRICS:
                best[m].append(mx[m])
        controls = (best, same)

    tops = {}
    for m, h in heaps.items():
        tops[m] = []
        for v, _, key, rec in sorted(h, reverse=True, key=lambda x: x[:2]):
            r = dict(rec)
            if controls:
                best, same = controls
                r['chance'] = dict(metric=m, n=c['controls'],
                                   shuffles_whose_best_of_all_settings_reached_it=sum(x >= v for x in best[m]),
                                   shuffles_reaching_it_with_same_settings=sum(x[m] >= v for x in same[key]))
            tops[m].append(r)
    if tlog and c.get('log_tried'):
        if rid <= 500:
            tlog.record_many(tried_batch)
        else:
            top_items = []
            for r in (tops.get(c['rank']) or []):
                crec = canonical_recipe(r['pages'], r['steps'], runes=c.get('runes'), lines=c.get('lines'),
                                        section=c.get('section'), letters=c.get('letters'), concat=c.get('concat'))
                top_items.append(dict(recipe=crec, scores=r, plaintext=r.get('text', ''), metric=c['rank']))
            tlog.record_many(top_items)
        # Near-misses stay distinct from LEAD/DEAD: log them even when the run is large.
        logged = {recipe_hash(it['recipe']) for it in (tried_batch if rid <= 500 else top_items)}
        extra = []
        for rec in near_misses:
            crec = canonical_recipe(rec['pages'], rec['steps'], runes=c.get('runes'), lines=c.get('lines'),
                                    section=c.get('section'), letters=c.get('letters'), concat=c.get('concat'))
            if recipe_hash(crec) not in logged:
                extra.append(dict(recipe=crec, scores=rec, plaintext=rec.get('text', ''), metric=c['rank']))
                logged.add(recipe_hash(crec))
        if extra:
            tlog.record_many(extra)
    json.dump(tops, open(os.path.join(outdir, 'top.json'), 'w'), ensure_ascii=False, indent=1)
    write_summary(c, outdir, tops, rid, log, errors, near_misses)
    if not quiet:
        print_top(tops[c['rank']] or tops['printable'], c['rank'], min(c['top'], 5))
        print_near_misses(near_misses, show_all=bool(c.get('near_miss')))
        sk_msg = f"  ({skipped_dead:,} skipped: logged dead)" if skipped_dead else ''
        print(f"\n{rid:,} outputs.{sk_msg} Folder: {outdir}" + (f"  ({log.omitted:,} not logged: size cap)" if log and log.omitted else ''))
        if errors:
            print(f'{len(errors)} step errors (first 3):', *list(errors)[:3], sep='\n  ')
    return dict(dir=outdir, n=rid, skipped_dead=skipped_dead, tops=tops, errors=errors,
                near_misses=near_misses, near_miss_count=len(near_misses))


def chain(steps):
    return ' | '.join(s['step'] + ('(' + ', '.join(f'{k}={v}' for k, v in s.items() if k != 'step' and v is not None) + ')' if len(s) > 1 else '')
                      for s in steps) or '(plain runes)'


def fmt_rec(r, m):
    v = r.get(m)
    nm_tag = near_miss_tag(r)
    lines = [f"#{r['id']}  page {r['unit']}  [{r['pipeline']}]  {m}={v if not isinstance(v, float) else round(v, 4)}"
             + (f"  {nm_tag}" if nm_tag else ''),
             f"  steps: {chain(r['steps'])}",
             f"  quad={_r(r['quad'])} qstrict={_r(r['qstrict'])} printable={r['printable']:.3f} ioc={r['ioc']:.3f} "
             f"entropy={r['entropy']:.2f} len={r['length']} letters={r['letters']}"]
    if r['word_list']:
        lines.append('  words: ' + ' '.join(r['word_list'][:60]))
    if r['crib_list']:
        lines.append(f"  cribs: {r['crib_list']}")
    if r['magic_list']:
        lines.append(f"  file signatures [name, position]: {r['magic_list'][:40]}")
    nm = near_miss_format(r)
    if nm:
        lines.append(nm)
    elif r.get('near_miss_info'):
        info = r['near_miss_info']
        if info.get('too_short'):
            lines.append(f"  near-miss: not flagged (length {info.get('n')} below minimum)")
    if 'chance' in r:
        ch = r['chance']
        lines.append(f"  chance info: best-of-all-settings reached this in {ch['shuffles_whose_best_of_all_settings_reached_it']}/{ch['n']} shuffles; "
                     f"same settings in {ch['shuffles_reaching_it_with_same_settings']}/{ch['n']}")
    lines += ['  text: ' + r['text'].replace('\n', '\n        '), '  hex:  ' + r['hex']]
    return '\n'.join(lines)


def _r(x):
    return 'n/a' if x is None else f'{x:.3f}'


def print_top(rows, metric, n):
    print(f'\nTop {min(n, len(rows))} by {metric}:')
    for r in rows[:n]:
        print(fmt_rec(r, metric))


def print_near_misses(rows, show_all=False):
    print(f'\nNear-misses: {len(rows)} (garbled text with English-like IoC; hint only, nothing dropped)')
    if not rows:
        return
    if show_all or len(rows) <= 10:
        for r in rows:
            print(fmt_rec(r, 'quad'))
    else:
        print('Pass --near-miss to print every near-miss output in full. First 10:')
        for r in rows[:10]:
            print(fmt_rec(r, 'quad'))


def write_summary(c, outdir, tops, n, log, errors, near_misses=None):
    near_misses = near_misses or []
    out = [f"# lpknife run: {c['name']}", '',
           f"Pages: {c['pages']}{' (joined)' if c['concat'] else ''}. Outputs: {n:,}. Controls: {c['controls']}.",
           f"Near-misses: {len(near_misses)} (garbled text with English-like IoC; hint only, nothing dropped).",
           'Scores are sorting aids and chance figures are information only. Every output is in results.jsonl'
           + (f' except {log.omitted:,} over the {c["max_log_mb"]} MB cap' if log and log.omitted else '' if log else ' only if --log all') + '.', '']
    if near_misses:
        out += ['## Near-misses', '']
        for r in near_misses:
            out += ['~~~', fmt_rec(r, 'quad'), '~~~', '']
    order = [c['rank']] + [m for m in METRICS if m != c['rank']]
    for m in order:
        if not tops[m]:
            continue
        out += [f'## Top by {m}', '']
        for r in tops[m][:c['top'] if m == c['rank'] else 3]:
            out += ['~~~', fmt_rec(r, m), '~~~', '']
    if errors:
        out += ['## Settings that could not run', ''] + [f'- {k} (x{v})' for k, v in list(errors.items())[:50]]
    open(os.path.join(outdir, 'summary.md'), 'w', encoding='utf-8').write('\n'.join(out) + '\n')


def run_sweep(c, us, outdir, quiet):
    log = Capped(os.path.join(outdir, 'sweep.jsonl'), c['max_log_mb'])
    md = [f"# lpknife sweep: {c['name']}", '', 'Counts are complete. Stored hits per signature are limited by max_hits; chance figures are information only.', '']
    errors, rid = {}, 0
    near_misses = []
    near_miss_count = 0
    for u in us:
        for key, pname, steps, stream in unit_records(c, u, errors):
            for cfg in sweep_cfgs(c):
                try:
                    res = sweepmod.sweep(stream, cfg)
                except ValueError as e:
                    errors[str(e)] = errors.get(str(e), 0) + 1
                    continue
                rid += 1
                rec = dict(id=rid, pages=u['pages'], unit=u['label'], pipeline=pname, steps=steps, sweep=cfg, **res)
                log.add(rec)
                n_nm = int(res.get('near_miss_count') or 0)
                near_miss_count += n_nm
                for hit in res.get('near_misses') or []:
                    near_misses.append(dict(hit, id=rid, pages=u['pages'], unit=u['label'],
                                            pipeline=pname, steps=steps, sweep=cfg))
                md += [f"## #{rid} page {u['label']} {chain(steps)} {res['op']} {res['key']} offsets {res['offsets'][0]}:{res['offsets'][1]} ({res['length']} bytes)", '',
                       f"Near-misses: {n_nm} (polyalphabetic {int(res.get('near_miss_polyalphabetic') or 0)}, "
                       f"other {int(res.get('near_miss_other') or 0)}; garbled output with English-like IoC; "
                       f"hint only, nothing dropped).",
                       '| signature | found (any position) | expected by chance |', '|---|---|---|']
                md += [f"| {n} | {v['count']:,} | {v['expected_by_chance']:.3g} |" for n, v in res['magic'].items() if v['count']]
                for n, v in res['magic'].items():
                    if v['hits']:
                        md += ['', f"{n}: first {min(5, v['kept'])} of {v['count']:,} hits ({v['kept']} stored in sweep.jsonl, in offset order)", '~~~']
                        md += [f"offset {h['offset']} position {h['pos']}\n{h['text']}\n{h['hex']}" for h in v['hits'][:5]]
                        md += ['~~~']
                md += ['', 'Best English-like outputs:', '~~~']
                md += [f"offset {x['offset']} score {x['score']:.3f}\n{x['text']}\n{x['hex']}" for x in res['best_english'][:5]]
                md += ['~~~']
                stored_nm = res.get('near_misses') or []
                if stored_nm:
                    kept = res.get('near_miss_kept', len(stored_nm))
                    md += ['', f"Near-miss offsets: {n_nm} found, {kept} stored in sweep.jsonl (full text and hex)", '~~~']
                    show = stored_nm if (c.get('near_miss') or len(stored_nm) <= 10) else stored_nm[:10]
                    for h in show:
                        info = h.get('near_miss_info') or {}
                        md += [f"offset {h['offset']} {near_miss_tag(h)}\n{h['text']}\n{h['hex']}"]
                        if info.get('hint'):
                            md += [f"hint: {info['hint']}"]
                    md += ['~~~']
                if res['longest_printable']:
                    md += ['Longest printable runs:', '~~~']
                    md += [f"offset {x['offset']} run {x['run']}\n{x['text']}\n{x['hex']}" for x in res['longest_printable'][:5]]
                    md += ['~~~']
                md.append('')
                if not quiet:
                    b = res['best_english'][0]
                    found = {n: v['count'] for n, v in res['magic'].items() if v['count']}
                    first = [(n, h['offset'], h['pos']) for n, v in res['magic'].items() for h in v['hits'][:3]]
                    if first:
                        print('signature hits [name, key offset, position] (all stored ones are in sweep.jsonl):', first)
                    print(f"page {u['label']} {chain(steps)} {res['op']} {res['key']}: signatures {found}\n  best offset {b['offset']} score {b['score']:.3f}\n  text {b['text']}\n  hex  {b['hex']}")
                    print(f"  Near-misses: {n_nm} (polyalphabetic {int(res.get('near_miss_polyalphabetic') or 0)}, "
                          f"other {int(res.get('near_miss_other') or 0)})")
                    if stored_nm and (c.get('near_miss') or n_nm <= 10):
                        for h in stored_nm:
                            print(f"  offset {h['offset']} {near_miss_tag(h)}\n  text {h['text']}\n  hex  {h['hex']}")
                    elif stored_nm:
                        print('  Pass --near-miss to print every stored near-miss sweep output in full. First 10:')
                        for h in stored_nm[:10]:
                            print(f"  offset {h['offset']} {near_miss_tag(h)}\n  text {h['text']}\n  hex  {h['hex']}")
    md.insert(3, f"Near-misses: {near_miss_count} (garbled output with English-like IoC; hint only, nothing dropped).")
    # TODO: generic --sweep does not yet estimate a per-page null near-miss rate.
    # The reusable observed-vs-expected helpers live in lpk.nearmiss_stats; the
    # running-key sweep already reports them. Stack ranking and unknown-key
    # search can call the same helpers.
    if errors:
        md += ['## Errors'] + [f'- {k} (x{v})' for k, v in errors.items()]
        print('errors:', errors)
    open(os.path.join(outdir, 'summary.md'), 'w', encoding='utf-8').write('\n'.join(md) + '\n')
    if not quiet:
        print(f'\nNear-misses: {near_miss_count} (garbled output with English-like IoC; hint only, nothing dropped)')
        print(f'\n{rid} sweeps. Folder: {outdir}' + (f'  ({log.omitted} not logged: size cap)' if log.omitted else ''))
    return dict(dir=outdir, n=rid, errors=errors, near_misses=near_misses, near_miss_count=near_miss_count)


def replay(rundir, rid, include_solved=False):
    """Recompute one logged result from its parameters and check the bytes match."""
    load_all()
    c = json.load(open(os.path.join(rundir, 'config.json')))
    rec = None
    for fn in ('results.jsonl', 'sweep.jsonl'):
        p = os.path.join(rundir, fn)
        if os.path.exists(p):
            for line in open(p, encoding='utf-8'):
                r = json.loads(line)
                if r['id'] == rid:
                    rec = r
    if rec is None and os.path.exists(os.path.join(rundir, 'top.json')):
        for rows in json.load(open(os.path.join(rundir, 'top.json'))).values():
            rec = next((r for r in rows if r['id'] == rid), rec)
    if rec is None:
        sys.exit(f'id {rid} not found in {rundir}')
    # A previous run's opt-in is not reused: replay needs its own explicit opt-in.
    _, excluded = data.filter_solved(rec['pages'], include_solved)
    if excluded:
        print(data.solved_notice(excluded), file=sys.stderr, flush=True)
        print(f'Replay #{rid} not run because this recorded result includes solved page(s).', file=sys.stderr, flush=True)
        return None
    if 'sweep' in rec:
        print(json.dumps(rec, indent=1, ensure_ascii=False)); return rec
    vals, seps = data.load_unit(rec['pages'], c['runes'], c['lines'], c['section'], include_solved=include_solved)
    start = Stream('num', vals, mod=29, seps=seps, tag='rune', page=rec['pages'][0])
    specs = [dict(s) for s in rec['steps']]
    for _, out in execute(compile_steps(specs), start):
        sc = score(out, c['min_word'], c.get('letters'))
        print(fmt_rec(dict(rec, **sc), 'quad'))
        print('replay matches log:', sc['hex'] == rec['hex'])
        if sc.get('near_miss'):
            print(near_miss_tag(sc))
        return sc
    sys.exit('replay produced no output')
