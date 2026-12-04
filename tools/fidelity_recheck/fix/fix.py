"""Fix published English statements that disagree with Lean, verify each fix blind, apply only passing fixes.

  plan   : one fixer call per item (gpt-6.2-sol, read-only sandbox, may read files) -> proposals/<id>.r<k>.json
  verify : recheck.run_item on the new wording (blind back-translation + equivalence proof), ids FIX__<id>.r<k>
  apply  : edits written to split_apply10/corrections (backups *.bak-statementfix-20261202), one line per edited file
           appended to split_apply15/mergefix_replay/README.md
Spurious/unclear items: RERUN__<id> (same wording, second blind translation), no text change.
Everything (lean/, sessions/, results/) lives under fidelity_recheck/fix/.
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import LEAN_PROJECT, WORK  # machine paths: py/rhpaths.py
import argparse
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
RC = HERE.parent
RW = RC.parent
sys.path.insert(0, str(RC))
sys.argv_saved = sys.argv
import recheck as R  # noqa: E402

R.HERE = HERE  # lean/, sessions/, results/, tmp/ of the verification runs go under fix/
CORR = RW / 'split_apply10' / 'corrections'
REPLAY = RW / 'split_apply15' / 'mergefix_replay' / 'README.md'
BAK = '.bak-statementfix-20261202'
SOURCES = json.loads((HERE / 'sources.json').read_text())
ITEMS = {i['id']: i for i in json.loads((RC / 'items.json').read_text())}
APPLY = threading.Lock()

SPURIOUS = []  # both judged-spurious items pass after the axiom-name fix (rescore.py)

FIXER = f'''# Role: fix one published mathematical statement so that it says exactly what its Lean statement says

You are working in {WORK} (read-only; you may read any file with shell commands, e.g. grep, sed, cat,
python3 -I -c). Nothing you write to disk is kept: return your answer as JSON.

A blind fidelity check found that the published English precise statement below does not match the Lean theorem it
transcribes (the auditor's verdict and the prover's notes are given). Your job:

1. Read the Lean statement (given; the Lean source is at the given path under {LEAN_PROJECT}/src,
   read definitions there if needed) and decide precisely how the English differs.
   The auditor can be wrong: if after reading the Lean definitions you find that the English already says exactly
   what Lean says, return decision "no_change_needed" and explain.
2. Rewrite the English with the SMALLEST change, in the notation of the section, so that it says exactly what Lean says.
   - Where the English is WIDER than Lean (claims more): add the missing hypothesis / restriction.
   - Where it is NARROWER than Lean (claims less): generalise it to the Lean statement ONLY IF the proof text in the
     section (or the appendix entry's proof) visibly covers the general case. If it does not, return decision
     "skip_narrow_proof" and explain (quote the proof text that covers only the narrow case). If the English is both
     wider in one clause and narrower in another, fix both or skip (same rule for the narrower part).
   - Do not mention Lean names in the English. Do not change anything else.
3. Find every place in the published sources that states the same result with the same faulty clause, and give an
   exact-substring edit for each: the primary statement; the section's own theorem block and "What this section
   proves" summary; the parent section's restatement of this result; other restatements (e.g. "For V, V′, V″ ..."
   forms, copies of the same appendix entry in other units' appendix.json). Search the effective sources listed in
   sources.json (key: unit id; "paper": effective paper.md; "appendix": effective appendix.json; "eps": effective
   editor precise statement file, or null when the precise statement still lives in the run's state.json, in which
   case use kind "eps" anyway with old/new against the precise statement text given in the packet when the unit
   matches) and longpaper/long_paper.md (the assembled paper; "*Source: unit U...*" lines tell which unit a section
   comes from; appendix entries have "*Lean: `name`*" lines). Edits are applied to the source files, not to
   long_paper.md. Only edit places that restate THIS result (not results that merely cite it).

Edit kinds: {{"unit": U, "kind": "paper", "old": s, "new": t}} edits that unit's effective paper.md;
{{"unit": U, "kind": "appendix", "entry": lean name, "field": "statement", "old": s, "new": t}} edits one field of the
entry with that name in that unit's effective appendix.json; {{"unit": U, "kind": "eps", "old": s, "new": t}} edits that
unit's precise statement. "old" must occur EXACTLY ONCE in its target (file / field) and be copied character for character.

Also return "verify": the location of the primary statement, i.e. the published statement that the check will
translate again: {{"unit": U, "kind": "eps"}} for a unit's precise statement, {{"unit": U, "kind": "appendix", "entry":
name}} for an appendix entry (use the unit whose entry is the published one, see owners.json / long_paper.md), or
{{"unit": U, "kind": "paper", "statement": the full text of the statement block after your edits}} for a result stated
in a section body.

Return one JSON object in a ```json fenced block:
{{"decision": "fix" | "skip_narrow_proof" | "no_change_needed",
 "direction": "english_wider" | "english_narrower" | "both" | "none",
 "reason": string (one paragraph: what differs, and for skips why the proof text covers only the narrow case),
 "clause_before": string, "clause_after": string,
 "verify": {{...}}, "edits": [ ... ]}}
'''


def lean_statement(item):
    it = R.Item(dict(item, id='_lean_' + item['id']))
    return it.check_names([item['lean']], refuse=False)[item['lean']]


def packet(item, res, feedback=None):
    row = R.INDEX.get(item['lean']) or {}
    p = dict(id=item['id'], kind=item['cls'], unit=item.get('unit'), lean_name=item['lean'],
             lean_statement=lean_statement(item),
             lean_source=f"{row.get('original_file')}:{row.get('original_line')}",
             published_english_checked=item['english'],
             context_of_statement=item.get('context') or '',
             auditor=res.get('classification_2') or res.get('classification'),
             blind_translation=res.get('translation'),
             prover_notes=[a.get('proposals') for a in res.get('attempts', [])],
             files=dict(sources='fidelity_recheck/fix/sources.json', owners='fidelity_recheck/fix/owners.json',
                        long_paper='longpaper/long_paper.md'))
    if item['cls'] in ('theorem_eps', 'theorem_body'):
        p['unit_sources'] = SOURCES.get(item['unit'])
    if feedback:
        p['previous_attempt_failed'] = feedback
    return p


def run_fixer(item, res, rnd, feedback=None):
    out = HERE / 'proposals' / f"{item['id']}.r{rnd}.json"
    if out.exists():
        return json.loads(out.read_text())
    out.parent.mkdir(exist_ok=True)
    pk = packet(item, res, feedback)
    (HERE / 'packets').mkdir(exist_ok=True)
    (HERE / 'packets' / f"{item['id']}.r{rnd}.json").write_text(json.dumps(pk, ensure_ascii=False, indent=1))
    prompt = FIXER + '\n# Packet\n\n' + json.dumps(pk, ensure_ascii=False, indent=1)
    cmd = [R.BIN, '-a', 'never', 'exec', '--sandbox', 'read-only', '--ephemeral', '-C', str(RW),
           '--ignore-user-config', '--ignore-rules', '--skip-git-repo-check', '-m', R.MODEL, '--json',
           '-c', 'web_search="disabled"', '-c', 'mcp_servers={}', '-c', 'project_doc_max_bytes=0',
           '-c', 'model_reasoning_effort="high"', '-']
    env = dict(os.environ)
    env.pop('OPENAI_API_KEY', None)
    last = None
    for attempt in range(3):
        try:
            r = subprocess.run(cmd, env=env, input=prompt, capture_output=True, text=True, timeout=3600)
            (HERE / 'proposals' / f"{item['id']}.r{rnd}.{attempt}.jsonl").write_text(r.stdout)
            ev = [json.loads(l) for l in r.stdout.splitlines() if l.strip().startswith('{')]
            if r.returncode:
                raise RuntimeError(str([e for e in ev if e.get('type') in ('error', 'turn.failed')])[:500] or r.stderr[-500:])
            texts = [e['item']['text'] for e in ev if e.get('type') == 'item.completed'
                     and e['item'].get('type') == 'agent_message']
            t = texts[-1]
            m = re.search(r'```(?:json)?\s*(.+?)```', t, re.S)
            ans = json.loads(m[1] if m else t[t.find('{'):t.rfind('}') + 1])
            assert ans.get('decision') in ('fix', 'skip_narrow_proof', 'no_change_needed')
            out.write_text(json.dumps(ans, ensure_ascii=False, indent=1))
            return ans
        except Exception as e:  # noqa: BLE001
            last = e
            if 'usage limit' in str(e).lower():
                raise RuntimeError('CODEX_QUOTA: ' + str(e))
            time.sleep(5)
    raise RuntimeError(f'fixer: {last}')


# ------------------------------------------------------------------ targets
def editor_eps(unit):
    st = json.loads((Path(SOURCES[unit]['run_dir']) / 'state.json').read_text())
    ed = ((st.get('closing') or {}).get('confirmed') or {}).get('editor') or (st.get('confirmed') or {}).get('editor') or {}
    return ed.get('precise_statement')


def current(unit, kind):
    """(text, target path in corrections, exists in corrections) of a unit's effective source."""
    s = SOURCES[unit]
    if kind == 'paper':
        tgt = CORR / unit / 'paper.md'
        return (tgt.read_text() if tgt.is_file() else Path(s['paper']).read_text()), tgt
    if kind == 'appendix':
        tgt = CORR / unit / 'appendix.json'
        if tgt.is_file():
            return tgt.read_text(), tgt
        if s['appendix']:
            return Path(s['appendix']).read_text(), tgt
        raise ValueError(f'{unit}: appendix embedded in state.json, not supported')
    if kind == 'eps':
        tgt = CORR / unit / 'editor_precise_statement.txt'
        return (tgt.read_text() if tgt.is_file() else editor_eps(unit)), tgt
    raise ValueError(kind)


def apply_edits(edits, texts=None):
    """Apply edits to in-memory copies. texts: {(unit, kind): (text, target)}. Returns texts and errors."""
    texts = {} if texts is None else texts
    errors = []
    for e in edits:
        key = (e.get('unit'), e.get('kind'))
        if key[0] not in SOURCES:
            errors.append(f'unknown unit {key[0]}')
            continue
        try:
            if key not in texts:
                texts[key] = current(*key)
        except (ValueError, OSError, TypeError) as x:
            errors.append(str(x))
            continue
        text, tgt = texts[key]
        old, new = e.get('old', ''), e.get('new', '')
        if key[1] == 'appendix':
            data = json.loads(text)
            hits = [x for x in data if x.get('name') == e.get('entry')]
            field = e.get('field') or 'statement'
            if not hits:
                errors.append(f"{key}: no entry {e.get('entry')}")
                continue
            bad = False
            for x in hits:  # an appendix may list the same entry twice: edit every copy that has the clause
                if (x.get(field) or '').count(old) > 1:
                    bad = True
            n = sum((x.get(field) or '').count(old) for x in hits)
            if bad or n == 0 or not old:
                errors.append(f"{key} {e.get('entry')}.{field}: old occurs {n} times")
                continue
            for x in hits:
                if old in (x.get(field) or ''):
                    x[field] = x[field].replace(old, new)
            texts[key] = (json.dumps(data, ensure_ascii=False, indent=1), tgt)
        else:
            n = text.count(old) if old else 0
            if n != 1:
                errors.append(f'{key}: old occurs {n} times: {old[:80]!r}')
                continue
            texts[key] = (text.replace(old, new), tgt)
    return texts, errors


def verify_text(ans, texts):
    v = ans.get('verify') or {}
    key = (v.get('unit'), v.get('kind'))
    if key not in texts:
        texts2, err = apply_edits([], dict(texts))
        try:
            texts[key] = current(*key)
        except Exception as x:  # noqa: BLE001
            return None, f'verify target: {x}'
    text = texts[key][0]
    if key[1] == 'eps':
        return text.strip(), None
    if key[1] == 'appendix':
        hits = [x for x in json.loads(text) if x.get('name') == v.get('entry')]
        return (hits[0]['statement'], None) if hits else (None, 'verify entry missing')
    st = v.get('statement') or ''
    if st and st in text:
        return st, None
    return None, 'verify statement is not a substring of the edited paper'


def verify(item, ans, rnd):
    texts, errors = apply_edits(ans.get('edits') or [])
    if errors:
        return dict(ok=False, stage='edits', errors=errors)
    st, err = verify_text(ans, texts)
    if err:
        return dict(ok=False, stage='verify_target', errors=[err])
    d = copy.deepcopy(item)
    d['id'] = f"FIX__{item['id']}.r{rnd}"
    d['english'] = st
    v = ans['verify']
    if v.get('kind') == 'paper':
        body = texts[(v['unit'], 'paper')][0]
        d['context'] = ' '.join(body[:body.find(st)].split()[-2500:])
    rec = R.run_item(d)
    return dict(ok=bool(rec.get('proved')), stage='recheck', result_id=d['id'], english=st,
                by=rec.get('by'), error=rec.get('error'),
                auditor=rec.get('classification_2') or rec.get('classification'),
                translation=rec.get('translation'),
                proposals=[a.get('proposals') for a in rec.get('attempts', [])])


def write_files(item_id, edits):
    with APPLY:
        texts, errors = apply_edits(edits)
        if errors:
            return [], errors
        written = []
        for (unit, kind), (text, tgt) in texts.items():
            tgt.parent.mkdir(parents=True, exist_ok=True)
            bak = tgt.with_name(tgt.name + BAK)
            if tgt.is_file():
                if not bak.exists():
                    shutil.copy2(tgt, bak)
            else:
                # new corrections copy: record that it did not exist before
                if not bak.exists():
                    bak.write_text('')
                    (tgt.parent / (tgt.name + BAK + '.ABSENT')).write_text('file did not exist before the statement fix\n')
            tgt.write_text(text if kind != 'eps' else text)
            written.append(str(tgt))
            with open(REPLAY, 'a') as fh:
                fh.write(f'\n2026-12-02 statement fix ({item_id}): edited `{tgt.relative_to(RW)}` '
                         f'(backup `{tgt.name + BAK}`; log fidelity_recheck/STATEMENT_FIXES.md).')
        return written, []


def run_fix(item_id):
    out = HERE / 'outcomes' / f'{item_id}.json'
    if out.exists():
        return json.loads(out.read_text())
    out.parent.mkdir(exist_ok=True)
    item = ITEMS[item_id]
    res = json.loads((RC / 'results' / f'{item_id}.json').read_text())
    rec = dict(id=item_id, cls=item['cls'], lean=item['lean'], english_before=item['english'], rounds=[])
    feedback = None
    try:
        for rnd in (1, 2):
            ans = run_fixer(item, res, rnd, feedback)
            r = dict(round=rnd, proposal=ans)
            rec['rounds'].append(r)
            if ans['decision'] != 'fix':
                if ans['decision'] == 'no_change_needed':
                    d = copy.deepcopy(item)
                    d['id'] = f'RERUN__{item_id}'
                    rr = R.run_item(d)
                    r['rerun'] = dict(proved=bool(rr.get('proved')), by=rr.get('by'), error=rr.get('error'),
                                      auditor=rr.get('classification_2') or rr.get('classification'))
                    rec['outcome'] = 'no_change_needed_rerun_' + ('passed' if rr.get('proved') else 'failed')
                else:
                    rec['outcome'] = ans['decision']
                break
            v = verify(item, ans, rnd)
            r['verify'] = v
            if v['ok']:
                written, errors = write_files(item_id, ans['edits'])
                r['written'], r['write_errors'] = written, errors
                rec['outcome'] = 'applied' if written and not errors else 'verified_not_written'
                rec['english_after'] = v['english']
                break
            feedback = dict(stage=v['stage'], errors=v.get('errors'), auditor=v.get('auditor'),
                            blind_translation=v.get('translation'), prover_notes=v.get('proposals'),
                            your_previous_answer=ans)
            rec['outcome'] = 'fix_not_verified'
    except Exception as e:  # noqa: BLE001
        rec['error'] = str(e)[:1500]
        rec['outcome'] = 'error'
        if 'CODEX_QUOTA' in str(e):
            print('QUOTA', item_id, flush=True)
            return rec
    out.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print('outcome', item_id, rec['outcome'], flush=True)
    return rec


def run_rerun(item_id):
    out = HERE / 'outcomes' / f'RERUN__{item_id}.json'
    if out.exists():
        return
    out.parent.mkdir(exist_ok=True)
    d = copy.deepcopy(ITEMS[item_id])
    d['id'] = f'RERUN__{item_id}'
    rr = R.run_item(d)
    rec = dict(id=item_id, outcome='rerun_passed' if rr.get('proved') else 'rerun_failed', by=rr.get('by'),
               error=rr.get('error'), auditor=rr.get('classification_2') or rr.get('classification'))
    out.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print('rerun', item_id, rec['outcome'], flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--workers', type=int, default=6)
    a = ap.parse_args(sys.argv_saved[1:])
    fixes, reruns = [], []
    for p in sorted((RC / 'results').glob('*.json')):
        r = json.loads(p.read_text())
        if r.get('proved') or 'error' in r:
            continue
        c = (r.get('classification_2') or r.get('classification') or {}).get('class')
        if r['id'] in SPURIOUS or c == 'unclear':
            reruns.append(r['id'])
        elif c in ('prose_mismatch', 'both'):
            fixes.append(r['id'])
    if a.only:
        fixes = [x for x in fixes if x in a.only]
        reruns = [x for x in reruns if x in a.only]
    print('fixes', len(fixes), 'reruns', len(reruns), flush=True)
    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(lambda f: f[0](f[1]), [(run_fix, x) for x in fixes] + [(run_rerun, x) for x in reruns]))


if __name__ == '__main__':
    main()
