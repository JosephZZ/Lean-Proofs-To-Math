"""REVIEW_TASK steps 2-3: re-check each written unit's level-2 appendix entries in its own editor
session (forked from the session id, account $RH_ACCOUNT), with each entry's code size.

Units written before the refined level rules (55ff2b2: TR1, TR2 before its restart) get a full
re-check; units written with the refined rules (TR3, TR2 after restart) a quick confirmation.
Results: lean_stage/reviews/<unit>.json, merged into lean_stage/appendix_reviews.json (read by
appendix_writeback.py, which writes the reviewed levels into the TR2/TR3 theorem libraries), and a
REVIEWED line under the unit's block in v2c/lean_stage/BOUNDARY_FINDINGS.md.
usage: python3 -B lean_stage/review_levels.py [--loop SECONDS] [--jobs N]
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'py'))
from rhconfig import CODE, cfg  # noqa: E402  config.env (paths, accounts)
B = cfg('RH_WORK')  # campaign state: lean_stage/ state files, run logs
RUNS_DIR = cfg('RH_RUNS')
ACCOUNT = cfg('RH_ACCOUNT')
OUT = f'{B}/lean_stage/reviews'
REVIEWS = f'{B}/lean_stage/appendix_reviews.json'
FIND = f"{cfg('RH_REPORTS')}/BOUNDARY_FINDINGS.md"
LOG = f'{B}/lean_stage/review_levels.log'
# run dir, code tree, refined rules from the start?
RUNS = [(f'{RUNS_DIR}/TR2', CODE), (f'{RUNS_DIR}/TR3', CODE), (f'{RUNS_DIR}/TR1', CODE)]
TR2_RESTART = f'{B}/lean_stage/drain_TR2.log'
RULES = open(f'{CODE}/prompts/editor.md').read()
RULES = RULES[RULES.index('3. **级别与理由**'):RULES.index('## Lean 回路')].strip()


def log(text):
    with open(LOG, 'a') as f:
        f.write(f'{time.strftime("%m-%d %H:%M:%S")} {text}\n')


def read(path):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return None


def refined(run, uid, state):
    """Was the unit's editor run with the refined level rules (prompt at/after 55ff2b2)?"""
    if run.endswith('/TR3'):
        return True
    if run.endswith('/TR2'):
        relaunched = os.path.exists(TR2_RESTART) and 'relaunched' in open(TR2_RESTART).read()
        return relaunched and _started_after(f'{run}/units/{uid}/events.jsonl', TR2_RESTART)
    return False


def _started_after(events, marker):
    lines = [json.loads(l) for l in open(events) if l.strip()]
    starts = [e for e in lines if e.get('role') == 'editor']
    if not starts:
        return False
    from datetime import datetime
    first = datetime.fromisoformat(starts[0]['time']).timestamp()
    return first > os.path.getmtime(marker) - 60


def pending():
    done = {os.path.basename(p)[:-5] for p in glob.glob(f'{OUT}/*.json')}
    seen, todo = set(), []
    for run, tree in RUNS:
        for path in sorted(glob.glob(f'{run}/units/*/state.json')):
            uid = path.split('/')[-2]
            s = read(path) or {}
            appendix = ((s.get('confirmed') or {}).get('editor') or {}).get('appendix')
            if not appendix or uid in seen or s.get('stage') not in ('paused', 'done', 'back', 'close'):
                continue
            seen.add(uid)
            if uid not in done:
                todo.append((run, tree, uid, s))
    return todo


def code_sizes(run, tree, state):
    code = ('import json,sys,pipeline;s=json.load(sys.stdin);'
            'print(json.dumps({i["name"]:i["code_lines"] for i in pipeline.appendix_scope(s)}))')
    env = {**os.environ, 'RH_V2_TARGET': cfg('RH_V2_TARGET'), 'RH_V2_RUN_STORE': f'{run}/store.sqlite',
           'RH_V2_RUN_MAP': f'{run}/map'}
    plan = state['confirmed']['plan']
    try:
        out = subprocess.run([sys.executable, '-B', '-c', code], input=json.dumps(plan), capture_output=True,
                             text=True, cwd=f'{tree}/py', env=env, timeout=600)
        return json.loads(out.stdout.strip().splitlines()[-1])
    except Exception as error:
        log(f'code sizes failed {run} : {error!r}')
        return {}


def prompt(entries, sizes, quick):
    listed = '\n'.join(
        f'- {e["name"]} (code size: {sizes.get(e["name"], "?")} lines of project code reachable only through it)\n'
        f'  statement: {e["statement"]}\n  your reason: {e["reason"]}' for e in entries)
    head = ('Quick confirmation of your appendix levels (you already used the rules below). '
            if quick else
            'Review of your appendix levels. The level rules have been refined since you wrote the appendix; '
            'the current rules are below. ')
    return (head + 'Do not change the paper or any other field. For each level-2 entry listed below, re-check '
            'its level under the rules, using its code size as a guide to how much it hides: standard facts are '
            'never promoted; applying a known theorem is not an idea; key literature results are level 0 with '
            'key=true (not level 2). Keep level 2 only if (a) this unit\'s core idea should name it, or (b) its '
            'proof has an idea a qualified PhD student would not guess.\n\n'
            f'Rules:\n{RULES}\n\nYour level-2 entries:\n{listed}\n\n'
            'Answer with only one JSON code block: {"entries": [{"name": str, "level": 0|1|2, "key": bool, '
            '"outcome": "kept"|"demoted", "reason": one sentence (for kept: (a) which step of this unit relies '
            'on it, or (b) the unexpected step; for demoted: why)}]}, one item per listed entry.')


def ask(cwd, session, text):
    os.makedirs(cwd, exist_ok=True)
    command = ['claude', '-p', '--model', 'claude-opus-5-5', '--effort', 'high', '--tools', '',
               '--setting-sources', '', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
               '--output-format', 'json', '--resume', session, '--fork-session']
    env = {**os.environ, 'CLAUDE_CONFIG_DIR': ACCOUNT}
    out = subprocess.run(command, input=text, capture_output=True, text=True, cwd=cwd, env=env, timeout=3600)
    result = json.loads(out.stdout)
    reply = result.get('result') or ''
    block = re.search(r'```(?:json)?\s*(\{.*\})\s*```', reply, re.S) or re.search(r'(\{.*\})', reply, re.S)
    return json.loads(block.group(1)), result.get('total_cost_usd'), result.get('session_id'), reply


def session_cwd(session):
    hits = glob.glob(f'{ACCOUNT}/projects/*/{session}.jsonl') or glob.glob(
        cfg('RH_ACCOUNT_SPARE') + f'/projects/*/{session}.jsonl')
    if not hits:
        return None
    project = os.path.dirname(hits[0])
    if not project.startswith(ACCOUNT):
        dest = f'{ACCOUNT}/projects/{os.path.basename(project)}'
        os.makedirs(dest, exist_ok=True)
        subprocess.run(['cp', '-n', hits[0], dest])
    for line in open(hits[0]):
        cwd = (json.loads(line) if line.strip() else {}).get('cwd')
        if cwd:
            return cwd
    return None


def last_editor_session(directory):
    """Sessions are cleared from state.json when a role's prompt changes; the call records keep them."""
    calls = []
    for path in glob.glob(f'{directory}/call-*-editor-*.json'):
        m = re.search(r'call-(\d+)-editor-(\d+)\.json$', path)
        calls.append((int(m[1]), int(m[2]), path))
    for *_, path in sorted(calls, reverse=True):
        session = (read(path) or {}).get('session')
        if session:
            return session
    return None


def review(item):
    run, tree, uid, s = item
    appendix = s['confirmed']['editor']['appendix']
    level2 = [e for e in appendix if e['level'] == 2]
    quick = refined(run, uid, s)
    record = dict(unit=uid, run=run, mode='confirm' if quick else 'full', time=time.strftime('%Y-%m-%d %H:%M'),
                  entries={}, cost=0)
    if level2:
        sizes = code_sizes(run, tree, s)
        record['code_lines'] = {e['name']: sizes.get(e['name']) for e in level2}
        session = (s.get('sessions') or {}).get('editor') or last_editor_session(f'{run}/units/{uid}')
        cwd = session and session_cwd(session)
        if not cwd:
            log(f'SKIP {uid}: editor session {session} not found')
            return None
        try:
            answer, cost, fork, reply = ask(cwd, session, prompt(level2, sizes, quick))
        except Exception as error:
            log(f'FAIL {uid}: {error!r}')
            return None
        record.update(cost=cost, session=fork, reply=reply)
        names = {e['name'] for e in level2}
        for entry in answer.get('entries', []):
            if entry.get('name') in names:
                level = int(entry.get('level', 2))
                key = bool(entry.get('key')) and level == 0
                record['entries'][entry['name']] = dict(
                    level=level, key=key, reason=entry.get('reason', ''),
                    outcome='kept' if level == 2 else 'demoted', old_level=2)
    os.makedirs(OUT, exist_ok=True)
    with open(f'{OUT}/{uid}.json', 'w') as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
    merge(record)
    mark(record)
    kept = sum(e['outcome'] == 'kept' for e in record['entries'].values())
    log(f'REVIEWED {uid} {record["mode"]} level2={len(level2)} kept={kept} '
        f'demoted={len(record["entries"]) - kept} ${record["cost"] or 0:.2f}')
    return record


def merge(record):
    reviews = read(REVIEWS) or {}
    reviews[record['unit']] = dict(run=record['run'], mode=record['mode'],
                                   entries={n: {k: e[k] for k in ('level', 'key', 'reason')}
                                            for n, e in record['entries'].items()})
    tmp = REVIEWS + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(reviews, f, ensure_ascii=False, indent=1)
    os.replace(tmp, REVIEWS)


def mark(record):
    lines = [f'**REVIEWED** ({record["mode"]}, {record["time"]})' + (
        ': no level-2 entries.' if not record['entries'] else ':')]
    for name, e in record['entries'].items():
        size = (record.get('code_lines') or {}).get(name)
        lines.append(f'- {"kept 2" if e["outcome"] == "kept" else "demoted 2→" + str(e["level"]) + ("*" if e["key"] else "")}'
                     f' `{name}` ({size} lines): {e["reason"]}')
    text = '\n'.join(lines) + '\n'
    for _ in range(5):
        before = os.path.getsize(FIND)
        body = open(FIND).read()
        heads = list(re.finditer(rf'^## {re.escape(record["unit"])}  \(.*$', body, re.M))
        if not heads:
            with open(FIND, 'a') as f:
                f.write(f'\n## {record["unit"]} (review)\n{text}')
            return
        head = heads[-1]
        nxt = re.compile(r'^## ', re.M).search(body, head.end())
        at = nxt.start() if nxt else len(body)
        new = body[:at].rstrip('\n') + '\n\n' + text + '\n' + body[at:]
        tmp = FIND + '.rev.tmp'
        open(tmp, 'w').write(new)
        if os.path.getsize(FIND) == before:
            os.replace(tmp, FIND)
            return
        time.sleep(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--loop', type=int, default=0)
    parser.add_argument('--jobs', type=int, default=4)
    parser.add_argument('--only', nargs='*')
    args = parser.parse_args()
    while True:
        todo = [t for t in pending() if not args.only or t[2] in args.only]
        if todo:
            log(f'{len(todo)} units to review')
            with ThreadPoolExecutor(args.jobs) as pool:
                list(pool.map(review, todo))
        if not args.loop:
            break
        time.sleep(args.loop)
