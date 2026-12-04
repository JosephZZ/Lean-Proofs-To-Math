"""refine (after strict transcription): put each result where it belongs (design note not included in this repository).

Criterion, the same at every depth: is this layer's own argument a section's worth? Two independent judges
(fresh `claude -p` sessions, prompts/refine_judge.md) decide; a change is made only when both agree,
otherwise the current state is kept (and logged).

  refine.py judge [--units U...] [--models opus,sonnet]   judge units (own layer) and level-2 appendix entries
  refine.py propose                                       proposals.json/.md from the two judges
  refine.py apply-merge PARENT [--dry-run]                fold PARENT's children proposed for merge into PARENT:
                                                          tree via restructure (merged; their children move up),
                                                          then the editor rewrites PARENT (prompts/editor.md, refine mode)

Tree changes go to the tree run (RH_REFINE_TREE, default TR3); a rewritten paper is saved in the run where the
unit's transcription lives. Afterwards run appendix_writeback.py, pin_level2.py and assemble.py as usual.
"""
import argparse, collections, fcntl, json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'py'))
from rhconfig import CODE, cfg  # noqa: E402
RUNS_DIR = Path(cfg('RH_RUNS'))
TREE = os.environ.get('RH_REFINE_TREE', 'TR3')
WRITERS = ['TR1', 'TR2', 'TR3']
OUT = Path(cfg('RH_WORK')) / 'lean_stage' / 'refine'
MODELS = {'opus': 'claude-opus-5-5', 'sonnet': 'claude-sonnet-5-5'}
NONUNIT = {'named_lemma', 'appendix', 'definition'}


def log(text):
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / 'refine.log', 'a') as f:
        f.write(f'{time.strftime("%m-%d %H:%M:%S")} {text}\n')


def tree_db():
    import sqlite3
    return sqlite3.connect(f'file:{RUNS_DIR / TREE / "store.sqlite"}?mode=ro', uri=True)


def transcription(uid):
    """(run, state path, state) of the latest transcription of uid over the writer runs (as assemble.py)."""
    best = None
    for run in WRITERS:
        path = RUNS_DIR / run / 'units' / uid / 'state.json'
        if not path.is_file():
            continue
        state = json.loads(path.read_text())
        editor = (state.get('confirmed') or {}).get('editor') or {}
        if 'appendix' in editor and (editor.get('paper') or '').strip():
            if best is None or path.stat().st_mtime > best[1].stat().st_mtime:
                best = (run, path, state)
    return best


def claude(model, text, timeout=3600):
    env = {k: v for k, v in os.environ.items() if k != 'ANTHROPIC_API_KEY'}
    env['DISABLE_AUTOUPDATER'] = '1'
    cmd = ['claude', '-p', '--model', model, '--effort', 'high', '--tools', '', '--setting-sources', '',
           '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--output-format', 'json']
    last = ''
    for _ in range(3):
        p = subprocess.run(cmd, input=text, capture_output=True, text=True, env=env, cwd='/tmp', timeout=timeout)
        try:
            body = json.loads(p.stdout).get('result', '')
            match = re.search(r'\{.*\}', body, re.S)
            try:
                return json.loads(match.group(0))
            except ValueError:
                from json_repair import repair_json
                return json.loads(repair_json(match.group(0)))
        except Exception as error:  # retry on CLI or parse failure
            last = f'{error!r} {p.stdout[-300:]} {p.stderr[-300:]}'
    raise RuntimeError(f'claude {model} failed: {last}')


# ---------------------------------------------------------------- judge
def items(only=None):
    db = tree_db()
    rec = {i: json.loads(r) for i, r in db.execute('SELECT id, record FROM units')}
    par = {i: p for i, p in db.execute('SELECT id, parent FROM units')}
    status = {i: s for i, s in db.execute('SELECT id, status FROM units')}
    core = lambda u: ((transcription(u) or (0, 0, {}))[2].get('confirmed', {}).get('editor', {}).get('core_idea')
                      or rec.get(u, {}).get('core_idea') or '')
    out = []
    for uid in rec:
        if not par.get(uid) or status[uid] in ('merged', 'withdrawn', 'deduped') or (only and uid not in only):
            continue
        found = transcription(uid)
        if not found:
            continue
        editor = found[2]['confirmed']['editor']
        out.append(dict(id=f'unit:{uid}', statement=editor.get('precise_statement') or editor.get('statement'),
                        proof=editor['paper'], parent_core=core(par[uid])))
        for entry in editor.get('appendix') or []:
            if entry.get('level') == 2 and (entry.get('proof') or '').strip():
                out.append(dict(id=f'entry:{uid}:{entry["name"]}', statement=entry.get('statement'),
                                proof=entry['proof'], parent_core=editor.get('core_idea') or ''))
    return out


def judge(args):
    prompt = (CODE / 'prompts' / 'refine_judge.md').read_text()
    todo = items(set(args.units) if args.units else None)
    for name in args.models.split(','):
        path = OUT / f'judgments_{name}.jsonl'
        OUT.mkdir(parents=True, exist_ok=True)
        if args.force and args.units and path.exists():   # rewritten units: drop their old judgments, judge anew
            stale = {f'unit:{u}' for u in args.units}
            keep = [l for l in open(path) if json.loads(l)['id'] not in stale]
            path.write_text(''.join(keep))
        done = {json.loads(l)['id'] for l in open(path)} if path.exists() else set()
        pending = [i for i in todo if i['id'] not in done]

        def one(item):
            text = (prompt + '\n\n## 所在那一节的核心思路\n' + (item['parent_core'] or '(无)') + '\n\n## 结论的命题\n'
                    + (item['statement'] or '') + '\n\n## 证明\n' + (item['proof'] or '(未给出)'))
            try:
                return dict(id=item['id'], model=MODELS[name], **claude(MODELS[name], text, 900))
            except RuntimeError as error:
                return dict(id=item['id'], model=MODELS[name], error=str(error)[:300])
        with ThreadPoolExecutor(args.jobs) as pool, open(path, 'a') as f:
            for r in pool.map(one, pending):
                f.write(json.dumps(r, ensure_ascii=False) + '\n'); f.flush()
        log(f'judged {len(pending)} items with {name}')


# ---------------------------------------------------------------- propose
def propose(args):
    def load(name):
        path = OUT / f'judgments_{name}.jsonl'
        return {r['id']: r for r in map(json.loads, open(path)) if 'verdict' in r} if path.exists() else {}
    a, b = load('opus'), load('sonnet')
    rows = []
    for iid in sorted(set(a) & set(b)):
        x, y = a[iid]['verdict'], b[iid]['verdict']
        if iid.startswith('unit:'):
            action = 'merge' if x in NONUNIT and y in NONUNIT else 'keep'
        else:
            action = {'unit': 'promote', 'named_lemma': 'named_lemma', 'appendix': 'demote_appendix',
                      'definition': 'to_definition'}[x] if x == y else 'keep'
        rows.append(dict(id=iid, action=action, opus=x, sonnet=y, reason_opus=a[iid].get('reason', ''),
                         reason_sonnet=b[iid].get('reason', ''), own_core_idea=a[iid].get('own_core_idea', '')))
    units = {r['id'][5:] for r in rows if r['action'] == 'merge'}
    for r in rows:   # swap: a merged unit whose own appendix lemma is promoted
        if r['action'] == 'promote' and r['id'].split(':')[1] in units:
            r['swap'] = True
    json.dump(rows, open(OUT / 'proposals.json', 'w'), ensure_ascii=False, indent=1)
    print(dict(collections.Counter(r['action'] for r in rows)))


# ---------------------------------------------------------------- apply-merge
def save_state(path, state):
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
    tmp.replace(path)


def apply_merge(args):
    parent = args.parent
    proposals = json.load(open(OUT / 'proposals.json'))
    db = tree_db()
    children = [c for c, in db.execute("SELECT id FROM units WHERE parent=? AND status NOT IN ('merged','withdrawn')",
                                       (parent,))]
    absorb = [c for c in children if any(r['id'] == f'unit:{c}' and r['action'] == 'merge' for r in proposals)]
    promote = [r['id'].split(':', 2)[2] for r in proposals if r['action'] == 'promote' and r['id'].split(':')[1] == parent]
    to_def = [r['id'].split(':', 2)[2] for r in proposals if r['action'] == 'to_definition' and r['id'].split(':')[1] == parent]
    if not absorb and not to_def:
        print('nothing to fold into', parent); return
    found = transcription(parent)
    if not found:
        raise SystemExit(f'{parent} has no transcription')
    run, path, state = found
    editor = state['confirmed']['editor']
    payload = dict(refine=dict(absorb=[], promote=promote, to_definition=to_def),
                   current=dict(precise_statement=editor.get('precise_statement'), core_idea=editor.get('core_idea'),
                                paper=editor['paper'], appendix=editor.get('appendix')))
    for child in absorb:
        c = transcription(child)
        if not c:
            raise SystemExit(f'{child} has no transcription')
        ce = c[2]['confirmed']['editor']
        payload['refine']['absorb'].append(dict(unit=child, statement=ce.get('statement'),
                                                precise_statement=ce.get('precise_statement'),
                                                paper=ce['paper'], appendix=ce.get('appendix')))
    print(f'{parent} (paper in {run}): absorb {absorb}, promote {promote}, to_definition {to_def}')
    if args.dry_run:
        return
    # 1. Tree: merged, their children move up (restructure: journaled, revertible, skips live units).
    os.environ.setdefault('RH_V2_TARGET', 'compact')
    import restructure
    from pipeline import configure
    tree_run = RUNS_DIR / TREE
    configure(tree_run)
    ctx = restructure.Context(tree_run)
    for child in absorb:
        why = next(r for r in proposals if r['id'] == f'unit:{child}')
        action = dict(id=f'refine:{child}', op_id=f'refine:{child}', op='merge', unit=child, dest=parent,
                      audit='refine', reason=f'two judges: {why["opus"]}/{why["sonnet"]}. '
                                             f'opus: {why["reason_opus"]} sonnet: {why["reason_sonnet"]}')
        outcome, detail = restructure.run_action(ctx, action, [action], 2, False)
        log(f'merge {child} -> {parent}: {outcome} {detail}')
        if outcome != 'applied':
            raise SystemExit(f'merge {child}: {outcome} {detail}')
    # 2. Editor rewrites the parent section (refine mode of prompts/editor.md).
    text = ((CODE / 'prompts' / 'editor.md').read_text() + '\n\nHuman-language output language = en\nInputs:\n'
            + json.dumps(payload, ensure_ascii=False))
    answer = claude(MODELS['opus'], text)
    if not (answer.get('paper') or '').strip() or not isinstance(answer.get('appendix'), list):
        raise SystemExit(f'editor answer incomplete: {list(answer)}')
    with open(path.parent.parent.parent / 'dispatch.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_text())
        old = state['confirmed']['editor']
        state.setdefault('refine_history', []).append(dict(time=time.strftime('%Y-%m-%dT%H:%M:%S'), absorbed=absorb,
                                                           promoted=promote, to_definition=to_def, previous=old,
                                                           notes=answer.get('refine_notes', '')))
        new = dict(old, paper=answer['paper'], appendix=answer['appendix'],
                   core_idea=answer.get('core_idea') or old.get('core_idea'))
        state['confirmed']['editor'] = new
        save_state(path, state)
    log(f'rewrote {parent} in {run}: {len(old["paper"].split())} -> {len(new["paper"].split())} words, '
        f'appendix {len(old.get("appendix") or [])} -> {len(new["appendix"])}; {answer.get("refine_notes", "")[:200]}')
    print('rewritten', parent, len(new['paper'].split()), 'words')


# ---------------------------------------------------------------- apply-promote
def live_units():
    db = tree_db()
    return [i for i, s in db.execute('SELECT id, status FROM units')
            if s not in ('merged', 'withdrawn', 'deduped', 'claimed_known')]


def current_host(name):
    """The live unit whose appendix proves `name` now (merges move entries up): the longest proof wins."""
    best = None
    for uid in live_units():
        found = transcription(uid)
        for entry in ((found or (0, 0, {}))[2].get('confirmed', {}).get('editor', {}).get('appendix') or []):
            if entry.get('name') == name:
                words = len((entry.get('proof') or '').split())
                if best is None or words > best[1]:
                    best = (uid, words, entry)
    return best


def create_promoted(host, entry, proposal):
    """Insert `entry` as an active sub-unit of `host` in the tree store (like a child activated at its parent's
    close), with the map pin it already has from pin_level2. Returns the new id, or None if it is a unit already."""
    import sqlite3
    os.environ.setdefault('RH_V2_TARGET', 'compact')
    from pipeline import configure
    configure(RUNS_DIR / TREE)
    import store
    repo = store.Store()
    name = entry['name']
    with repo.connect() as db:
        if db.execute('SELECT 1 FROM unit_names WHERE name=?', (name,)).fetchone():
            return None
        taken = {i for i, in db.execute('SELECT id FROM units WHERE parent=?', (host,))}
        k = 1
        while f'{host}.{k}' in taken:
            k += 1
        uid = f'{host}.{k}'
        fields = dict(statement=entry.get('statement', '')[:400], precise_statement=entry.get('statement', ''),
                      importance=2, core_idea=proposal.get('own_core_idea', ''), module=name,
                      parent_role=(entry.get('reason') or '')[:600])
        repo._insert_unit(db, uid, [name], 'active', fields)
        record = json.loads(db.execute('SELECT record FROM units WHERE id=?', (host,)).fetchone()[0])
        for key in ('coverage', 'rows'):
            for row in record.get(key) or []:
                if row.get('name') == name:
                    row.update(destination='child_unit', target=name)
        db.execute('UPDATE units SET record=? WHERE id=?', (json.dumps(record), host))
    mapdb = sqlite3.connect(f'file:{RUNS_DIR / TREE / "map" / "index.sqlite"}?mode=ro', uri=True)
    node = mapdb.execute('SELECT id FROM decl WHERE name=?', (name,)).fetchone()
    pinned = node and mapdb.execute('SELECT 1 FROM forced_exit WHERE id=?', node).fetchone()
    log(f'promoted {name} -> {uid} under {host}' + ('' if pinned else ' (not yet pinned in the map)'))
    return uid


def apply_promote(args):
    proposals = json.load(open(OUT / 'proposals.json'))
    groups = collections.defaultdict(lambda: dict(promote=[], to_definition=[]))
    for r in proposals:
        if r['action'] in ('promote', 'to_definition') and r['id'].startswith('entry:'):
            name = r['id'].split(':', 2)[2]
            found = current_host(name)
            if not found:
                log(f'skip {name}: no live host'); continue
            groups[found[0]][r['action']].append((name, found[2], r))
    hosts = sorted(groups) if not args.hosts else [h for h in sorted(groups) if h in args.hosts]
    for host in hosts:
        g = groups[host]
        print(host, 'promote', [n for n, _, _ in g['promote']], 'to_definition', [n for n, _, _ in g['to_definition']])
    if args.dry_run:
        return

    def one(host):
        g = groups[host]
        made = [n for n, e, r in g['promote'] if create_promoted(host, e, r)]
        found = transcription(host)
        run, path, state = found
        editor = state['confirmed']['editor']
        payload = dict(refine=dict(absorb=[], promote=made, to_definition=[n for n, _, _ in g['to_definition']]),
                       current=dict(precise_statement=editor.get('precise_statement'), core_idea=editor.get('core_idea'),
                                    paper=editor['paper'], appendix=editor.get('appendix')))
        if not payload['refine']['promote'] and not payload['refine']['to_definition']:
            return host, 'nothing to rewrite'
        text = ((CODE / 'prompts' / 'editor.md').read_text() + '\n\nHuman-language output language = en\nInputs:\n'
                + json.dumps(payload, ensure_ascii=False))
        answer = claude(MODELS['opus'], text)
        if not (answer.get('paper') or '').strip() or not isinstance(answer.get('appendix'), list):
            return host, f'editor answer incomplete: {list(answer)}'
        with open(path.parent.parent.parent / 'dispatch.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = json.loads(path.read_text())
            old = state['confirmed']['editor']
            state.setdefault('refine_history', []).append(dict(time=time.strftime('%Y-%m-%dT%H:%M:%S'), absorbed=[],
                                                               promoted=made, to_definition=payload['refine']['to_definition'],
                                                               previous=old, notes=answer.get('refine_notes', '')))
            state['confirmed']['editor'] = dict(old, paper=answer['paper'], appendix=answer['appendix'],
                                                core_idea=answer.get('core_idea') or old.get('core_idea'))
            save_state(path, state)
        log(f'rewrote {host} in {run} for promote {made} / to_definition {payload["refine"]["to_definition"]}: '
            f'{answer.get("refine_notes", "")[:200]}')
        return host, f'promoted {made}'
    with ThreadPoolExecutor(args.jobs) as pool:
        for host, outcome in pool.map(one, hosts):
            print(host, outcome, flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd', required=True)
    j = sub.add_parser('judge'); j.add_argument('--units', nargs='*'); j.add_argument('--models', default='opus,sonnet')
    j.add_argument('--jobs', type=int, default=4)
    j.add_argument('--force', action='store_true', help='re-judge --units even if judged before (after a rewrite)')
    sub.add_parser('propose')
    m = sub.add_parser('apply-merge'); m.add_argument('parent'); m.add_argument('--dry-run', action='store_true')
    pr = sub.add_parser('apply-promote'); pr.add_argument('--hosts', nargs='*'); pr.add_argument('--dry-run', action='store_true')
    pr.add_argument('--jobs', type=int, default=4)
    args = ap.parse_args()
    {'judge': judge, 'propose': propose, 'apply-merge': apply_merge, 'apply-promote': apply_promote}[args.cmd](args)
