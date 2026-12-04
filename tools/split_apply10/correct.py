"""split_apply10: carry the Lean-verified statement corrections (split_apply8/stmt_report.json + split_apply7/fixes.json)
into the published exposition sources, as a separate corrections layer (read by the builders only when
RH_EXPOSITION_CORRECTIONS points at split_apply10/corrections). Read-only on runs/ and on every .lean file.

  prepare  -> corrections/<key>/{original.json, issues.json, prompt.md}
  run      -> local Codex CLI (gpt-6.2-sol, high, read-only sandbox in product/) returns exact-substring edits;
              raw CLI logs in corrections/<key>/raw/; result in corrections/<key>/codex.json
  apply    -> corrections/<key>/{corrected.json, changes.json} and the hook files read by the builders:
              corrections/<unit>/paper.md, editor_precise_statement.txt, precise_statement.txt, statement.txt, appendix.json,
              plan.json (plan-level precise statement + child statements, for the record)
Keys: unit id (section body + editor statement) or P__<lean name> (appendix entry: statement + proof).
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, RH_CODEX_BIN  # machine paths: py/rhpaths.py
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

HERE = Path(__file__).resolve().parent
W = HERE.parent
C = HERE / 'corrections'
sys.path.insert(0, str(W / 'split_apply8'))
sys.path.insert(0, str(W / 'split_apply7'))
import stmt_check as S  # noqa: E402
L = S.L
B = L.B
RUNS = [('TR1', REPO / 'runs/TR1'), ('TR2', REPO / 'runs/TR2'), ('TR3', REPO / 'runs/TR3')]
PRODUCT = W / 'product'
BIN = RH_CODEX_BIN
REPORT = json.loads((W / 'split_apply8/stmt_report.json').read_text())
EARLY = L.FIXES   # split_apply7/fixes.json, applied before the stmt_report fixes (whose fix_old is post-fixes.json wording)
# earlier fixes -> units whose statement (own, or restated child) they concern
EARLY_UNITS = {'U0.5.2.1.1.1.1.1.1': [0, 1, 2, 7, 8], 'U0.5.2.1.1.1.1.1': [0, 1, 2, 7, 8], 'U0.5.3.2.3.1.1.1': [3],
               'U0.5.1.3.2.2.2.2.1': [4, 5, 6], 'U0.5.1.3.2.2.2.2.1.1': [4], 'U0.5.1.3.2.2.2.2.1.2': [5, 6]}


def final_paper(uid):
    """As longpaper/assemble_final.py: newest passed paper.md over TR1..TR3."""
    best = None
    for run, root in RUNS:
        d = root / 'units' / uid
        p = d / 'paper.md'
        if not p.is_file() or not (d / 'state.json').is_file():
            continue
        st = json.loads((d / 'state.json').read_text())
        if st.get('stage') != 'done' or st.get('outcome') != 'passed':
            continue
        t = p.read_text()
        if t.lstrip().startswith('PLACEHOLDER') or not t.strip():
            continue
        if best is None or p.stat().st_mtime > best[3]:
            best = (run, d, st, p.stat().st_mtime)
    return best


def split_body(paper):
    m = None
    for m in re.finditer(r'^## Appendix\s*$', paper, re.M):
        pass
    if m and re.search(r'^### A\.1\b', paper[m.end():], re.M):
        return paper[:m.start()].rstrip()
    return paper.rstrip()


def editor_of(st):
    return ((st.get('closing') or {}).get('confirmed') or {}).get('editor') or (st.get('confirmed') or {}).get('editor') or {}


def lean_quotes(key):
    p = W / 'split_apply8/check' / f'{key}.json'
    if not p.is_file():
        return {}
    return {i.get('fix_old'): i.get('lean') for i in json.loads(p.read_text()).get('issues', [])}


def items():
    """key -> dict(kind, unit, lean, lean_location, issues, fields)."""
    owner = {i['key']: i.get('unit', i['key']) for i in S.items()}
    out = {}
    for r in REPORT:
        if not r['confirmed']:
            continue
        lq = lean_quotes(r['key'])
        iss = [dict(what=c['what'], severity=c['severity'], reason=c['reason'], fix_old=c['fix_old'], fix_new=c['fix_new'],
                    lean=lq.get(c['fix_old']) or '', source='split_apply8/stmt_report.json') for c in r['confirmed']]
        out[r['key']] = dict(kind=r['kind'], unit=owner[r['key']], lean=r['lean'], lean_location=r.get('lean_location'), issues=iss)
    for u, idx in EARLY_UNITS.items():
        it = out.setdefault(u, dict(kind='unit', unit=u, lean=(B.load(u)[4].get('skeleton') or {}).get('original', ''),
                                    lean_location=None, issues=[]))
        for i in idx:
            f = EARLY[i]
            it['issues'].append(dict(what=f.get('unit_of_origin') or 'continuation of the previous earlier fix', severity='A_wrong',
                                     reason='earlier confirmed fix (split_apply7/fixes.json): ' + (f.get('unit_of_origin') or ''),
                                     fix_old=f['old'], fix_new=f['new'], lean='', source=f'split_apply7/fixes.json#{i}'))
    EXTRA = json.loads((W / 'split_apply9/fixes_extra.json').read_text())['fixes']
    for u, i in (('U0.5.2.1.1.1.1', 0), ('U0.5.2.1.1.1.1.1.1.1', 1)):
        it = out.setdefault(u, dict(kind='unit', unit=u, lean=(B.load(u)[4].get('skeleton') or {}).get('original', ''),
                                    lean_location=None, issues=[]))
        f = EXTRA[i]
        it['issues'].append(dict(what=f['unit_of_origin'], severity='A_wrong', reason='confirmed against Lean (split_apply9/fixes_extra.json)',
                                 fix_old=f['old'], fix_new=f['new'], lean='', source=f'split_apply9/fixes_extra.json#{i}'))
    for k, it in out.items():
        run, d, st, _ = final_paper(it['unit'])
        it['run'], it['dir'] = run, str(d)
        if it['kind'] == 'unit':
            it['fields'] = {'body': split_body((d / 'paper.md').read_text()),
                            'editor_precise_statement': editor_of(st).get('precise_statement') or ''}
            it['plan_precise'] = B.load(it['unit'])[1]['precise_statement']
        else:
            a = {x['name']: x for x in json.loads((d / 'appendix.json').read_text())}[it['lean']]
            it['fields'] = {'statement': a.get('statement') or '', 'proof': a.get('proof') or ''}
    # other live units' copies of a corrected proposition with their own wording: separate keys P__<name>@<unit>
    for k, it in list(out.items()):
        if it['kind'] != 'proposition':
            continue
        for u, d in unit_dirs().items():
            if u == it['unit'] or not (d / 'appendix.json').is_file():
                continue
            a = {x['name']: x for x in json.loads((d / 'appendix.json').read_text())}.get(it['lean'])
            if a and ((a.get('statement') or '') != it['fields']['statement'] or (a.get('proof') or '') != it['fields']['proof']):
                out[f'{k}@{u}'] = dict(it, unit=u, run=d.parent.parent.name, dir=str(d),
                                       fields={'statement': a.get('statement') or '', 'proof': a.get('proof') or ''})
    return out


PROMPT = """# Task: correct one published section of a mathematical exposition so that its statements match Lean

You have read-only shell access to the Lean repository in the current directory (use rg/grep/sed; do not modify files).
The exposition translates a Lean proof. An independent two-pass check against Lean CONFIRMED the issues listed below in
the statement of {what} (Lean declaration `{lean}`{loc}).
The issues were found in a different wording of the statement (the "plan wording"; each issue gives fix_old -> fix_new in
that wording). The PUBLISHED TEXTS below use their own wording and notation. Your job is to make MINIMAL edits to the
published texts so that:
1. every statement of this result in the texts (the main statement and any restatement of it, e.g. a summary line or an
   "editor" statement) says what Lean says, as corrected by the confirmed issues (add the missing hypothesis, fix the wrong
   object/sign/inverse/quantifier/constant/conclusion);
2. any proof sentence that relied on the wrong form is adjusted to the corrected form (e.g. it used psi^{{-1}} where Lean
   has psi, or used the wrong component/space). A newly added hypothesis needs only to be carried where the proof uses it.
Do NOT change mathematics beyond the confirmed issues. Do not touch other results' statements, style, references, labels,
or notation you are not correcting. Keep the published notation and house wording (markdown, LaTeX, Unicode as written).
Before editing, check each issue in the Lean source yourself (grep the declaration; follow section variables).
If a published text never states the clause concerned (e.g. it only refers to the result), make no edit for it and list it
under "unresolved" with the reason.

## Confirmed issues
{issues}

{plan}## Published texts (fields)
{fields}

## Output
Return one JSON object in a ```json fenced block:
{{"edits": [{{"field": one of {fnames}, "old": EXACT substring of that field (copy verbatim; it must occur exactly once in
             that field, so include enough context, but keep it short: a clause or a sentence),
             "new": its replacement, "kind": "statement" | "proof", "issues": [issue numbers], "why": one line}}],
 "unresolved": [{{"issue": number, "why": one line}}],
 "notes": one line}}
Edits apply in order and must not overlap.
"""


def build_prompt(k, it, feedback=''):
    iss = '\n'.join(f"{n}. [{i['severity']}] {i['what']}\n   Reason: {i['reason']}\n"
                    + (f"   Lean: {i['lean']}\n" if i['lean'] else '')
                    + f"   Plan wording fix: {json.dumps(i['fix_old'], ensure_ascii=False)}\n"
                      f"               ->  {json.dumps(i['fix_new'], ensure_ascii=False)}"
                    for n, i in enumerate(it['issues'], 1))
    plan = ''
    if it['kind'] == 'unit':
        plan = (f"## Plan wording of the precise statement (before -> after the fixes), for reference only\nBEFORE:\n{it['plan_precise']}\n\n"
                f"AFTER:\n{plan_fix(it['plan_precise'], it['issues'])}\n\n")
    fields = '\n\n'.join(f'<<<FIELD {f}>>>\n{t}\n<<<END {f}>>>' for f, t in it['fields'].items() if t.strip())
    what = (f"the main result of section unit {it['unit']}" if it['kind'] == 'unit'
            else f"a named proposition proved in the appendix of unit {it['unit']}")
    return PROMPT.format(what=what, lean=it['lean'], loc=f", at {it['lean_location']}" if it['lean_location'] else '', issues=iss,
                         plan=plan, fields=fields, fnames=' | '.join(f for f, t in it['fields'].items() if t.strip())) + feedback


def plan_fix(text, issues):
    for f in EARLY:
        text = text.replace(f['old'], f['new'])
    for i in issues:
        if i['source'].startswith('split_apply8'):
            text = text.replace(i['fix_old'], i['fix_new'])
    return text


def apply_edits(fields, edits):
    out, bad = dict(fields), []
    for e in edits:
        f, o = e.get('field'), e.get('old') or ''
        if f not in out or not o:
            bad.append((e, 'unknown field or empty old'))
            continue
        n = out[f].count(o)
        if n != 1:
            bad.append((e, f'old occurs {n} times'))
            continue
        out[f] = out[f].replace(o, e.get('new') or '')
    return out, bad


def codex(prompt, raw):
    cmd = [BIN, '-a', 'never', 'exec', '--sandbox', 'read-only', '--ephemeral', '--ignore-user-config', '--ignore-rules',
           '--skip-git-repo-check', '-m', 'gpt-6.2-sol', '--json', '-c', 'web_search="disabled"', '-c', 'mcp_servers={}',
           '-c', 'project_doc_max_bytes=0', '-c', 'model_reasoning_effort="high"', '-']
    env = dict(os.environ)
    env.pop('OPENAI_API_KEY', None)
    done = subprocess.run(cmd, cwd=PRODUCT, env=env, input=prompt, capture_output=True, text=True, timeout=3600)
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(done.stdout + ('\n# STDERR\n' + done.stderr[-4000:] if done.stderr else ''))
    events = [json.loads(x) for x in done.stdout.splitlines() if x.strip().startswith('{')]
    assert done.returncode == 0, f'exit {done.returncode}: {done.stderr[-300:]}'
    texts = [e['item']['text'] for e in events if e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message']
    assert texts, 'no agent message'
    m = re.search(r'```(?:json)?\s*(.+?)```', texts[-1], re.S)
    out = json.loads(m[1] if m else texts[-1])
    assert isinstance(out.get('edits'), list)
    return out


def run_one(k, it):
    d = C / k
    tgt = d / 'codex.json'
    if tgt.is_file():
        return k, 'cached'
    fb, last = '', None
    for attempt in range(3):
        prompt = build_prompt(k, it, fb)
        (d / f'prompt.{attempt}.md').write_text(prompt)
        try:
            out = codex(prompt, d / 'raw' / f'cli.{attempt}.jsonl')
        except (AssertionError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            last = f'error: {exc}'
            continue
        _, bad = apply_edits(it['fields'], out['edits'])
        if not bad:
            out['attempt'] = attempt
            L.save(tgt, out)
            return k, f'ok ({len(out["edits"])} edits, attempt {attempt})'
        last = f'{len(bad)} bad edits'
        fb = ('\n\n## Feedback on your previous answer\nThese edits could not be applied (their "old" is not an exact, unique '
              'substring of the field). Return the COMPLETE corrected edit list again, with exact unique "old" strings:\n```json\n'
              + json.dumps([dict(e, problem=p) for e, p in bad], ensure_ascii=False, indent=1) + '\n```\n'
              + 'Your previous complete answer was:\n```json\n' + json.dumps(out, ensure_ascii=False, indent=1) + '\n```\n')
    L.save(d / 'failed.json', {'last': last})
    return k, 'FAILED ' + last


def unit_dirs():
    out = {}
    for u in B.LIVE:
        f = final_paper(u)
        if f:
            out[u] = f[1]
    return out


def apply_all(its):
    """corrected.json/changes.json per key, then the builder-facing hook files per unit."""
    summary = {}
    for k, it in its.items():
        d = C / k
        cj = d / 'codex.json'
        if not cj.is_file():
            summary[k] = 'not run'
            continue
        out = L.load(cj)
        corr, bad = apply_edits(it['fields'], out['edits'])
        assert not bad, (k, bad)
        L.save(d / 'corrected.json', corr)
        L.save(d / 'changes.json', {'key': k, 'unit': it['unit'], 'lean': it['lean'], 'edits': out['edits'],
                                    'unresolved': out.get('unresolved') or [], 'notes': out.get('notes'),
                                    'touches_proof': any(e.get('kind') == 'proof' for e in out['edits'])})
        summary[k] = len(out['edits'])
    # hook files
    dirs = unit_dirs()
    store = sqlite3.connect(f'file:{B.R}/TR3/store.sqlite?mode=ro', uri=True)
    rec = {u: json.loads(r) for u, r in store.execute('select id, record from units')}
    by_unit_props, copies = {}, {}
    for k, it in its.items():
        if it['kind'] == 'proposition' and (C / k / 'corrected.json').is_file():
            v = (it, L.load(C / k / 'corrected.json'), L.load(C / k / 'codex.json'))
            if '@' in k:
                copies[(it['lean'], it['unit'])] = v
            else:
                by_unit_props.setdefault(it['lean'], v)
    written = []
    for k, it in its.items():
        if it['kind'] != 'unit':
            continue
        u, d = it['unit'], C / it['unit']
        # plan-level precise statement (string fixes on the plan/store wording)
        pre = (rec.get(u) or {}).get('precise_statement') or ''
        new = plan_fix(pre, it['issues'])
        if new != pre:
            (d / 'precise_statement.txt').write_text(new); written.append(f'{u}/precise_statement.txt')
        st = (rec.get(u) or {}).get('statement') or ''
        new = plan_fix(st, it['issues'])
        if new != st:
            (d / 'statement.txt').write_text(new); written.append(f'{u}/statement.txt')
        if not (d / 'corrected.json').is_file():
            continue
        corr = L.load(d / 'corrected.json')
        if corr['body'] != it['fields']['body']:
            full = (Path(it['dir']) / 'paper.md').read_text()
            assert full.startswith(it['fields']['body'])
            (d / 'paper.md').write_text(corr['body'] + full[len(it['fields']['body']):]); written.append(f'{u}/paper.md')
        if corr.get('editor_precise_statement', '') != it['fields']['editor_precise_statement']:
            (d / 'editor_precise_statement.txt').write_text(corr['editor_precise_statement']); written.append(f'{u}/editor_precise_statement.txt')
    # plan.json: plan-level precise statement + child statements of every live unit touched by any fix (record only)
    all_iss = {k: it['issues'] for k, it in its.items() if it['kind'] == 'unit'}
    for u in B.LIVE:
        pl = B.load(u)[1]
        new_pre = plan_fix(pl['precise_statement'], all_iss.get(u, []))
        new_ch = []
        for c in pl.get('children') or []:
            iss = next((its[x]['issues'] for x in all_iss if its[x]['lean'] == c['name']), [])
            new_ch.append(dict(name=c['name'], precise_statement=plan_fix(c.get('precise_statement') or '', iss),
                               original=c.get('precise_statement') or ''))
        changed_ch = [c for c in new_ch if c['precise_statement'] != c['original']]
        if new_pre != pl['precise_statement'] or changed_ch:
            (C / u).mkdir(parents=True, exist_ok=True)
            L.save(C / u / 'plan.json', {'unit': u, 'precise_statement': new_pre, 'precise_statement_original': pl['precise_statement'],
                                         'children_changed': changed_ch})
    # appendix.json per unit: every live unit whose appendix lists a corrected proposition
    app_report = []
    for u, d in dirs.items():
        app = json.loads((d / 'appendix.json').read_text()) if (d / 'appendix.json').is_file() else []
        hit = False
        for e in app:
            if e['name'] not in by_unit_props:
                continue
            it, corr, cx = copies.get((e['name'], u)) or by_unit_props[e['name']]
            orig = it['fields']
            if (e.get('statement') or '') == orig['statement'] and (e.get('proof') or '') == orig['proof']:
                e['statement'], e['proof'] = corr['statement'], corr['proof']
                if 'proof' not in e and not corr['proof']:
                    e.pop('proof', None)
                hit = True
                app_report.append((u, e['name'], 'exact'))
            else:   # another unit's copy with its own wording: apply the statement edits that fit, else report
                fl = {'statement': e.get('statement') or '', 'proof': e.get('proof') or ''}
                new, bad = apply_edits(fl, cx['edits'])
                if not bad and new != fl:
                    e['statement'] = new['statement']
                    if e.get('proof') is not None:
                        e['proof'] = new['proof']
                    hit = True
                    app_report.append((u, e['name'], 'edits applied to a differing copy'))
                else:
                    app_report.append((u, e['name'], f'DIFFERING COPY NOT CORRECTED ({len(bad)} edits do not fit)'))
        if hit:
            (C / u).mkdir(parents=True, exist_ok=True)
            (C / u / 'appendix.json').write_text(json.dumps(app, ensure_ascii=False, indent=1))
            written.append(f'{u}/appendix.json')
    L.save(HERE / 'apply_summary.json', {'per_key_edits': summary, 'hook_files': written, 'appendix_copies': app_report})
    print('keys', len(summary), 'hook files', len(written), 'appendix copies', len(app_report))
    for r in app_report:
        if 'NOT' in r[2]:
            print('  ', r)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['prepare', 'run', 'apply'])
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--keys', nargs='+')
    a = ap.parse_args()
    its = items()
    if a.keys:
        its = {k: v for k, v in its.items() if k in a.keys}
    if a.stage == 'prepare':
        for k, it in its.items():
            L.save(C / k / 'original.json', it['fields'])
            L.save(C / k / 'issues.json', {x: it[x] for x in ('kind', 'unit', 'lean', 'lean_location', 'run', 'dir', 'issues')})
            (C / k / 'prompt.md').write_text(build_prompt(k, it))
        print('prepared', len(its), 'units', sum(it['kind'] == 'unit' for it in its.values()),
              'propositions', sum(it['kind'] == 'proposition' for it in its.values()),
              'issues', sum(len(it['issues']) for it in its.values()), 'prompt chars', sum(len(build_prompt(k, it)) for k, it in its.items()))
    elif a.stage == 'run':
        with ThreadPoolExecutor(a.workers) as pool:
            for k, msg in pool.map(lambda kv: run_one(*kv), sorted(its.items(), key=lambda kv: -len(kv[1]['fields'].get('body', '')))):
                print(k, msg, flush=True)
    else:
        apply_all(its)


if __name__ == '__main__':
    main()
