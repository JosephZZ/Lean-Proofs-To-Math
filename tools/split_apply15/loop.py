"""Receiver-test repair loop v12 = v9 with at most 3 sentences enforced in code at every step; start from v9 final / v9 3-sentence compressor drafts. Base: v9 = v7 + Lean re-check fixes + compression pass. Base: v7 (v6 + Lean-checked statement fixes, judge consistency rule, summary lint) (all 113 units, local Codex CLI, every role gpt-6.2-sol).

Receiver material (build_nl.material): statement, precise statement, core idea, precise statements of child units and of
results NAMED elsewhere in the tree (other units' theorems, named propositions), definitions/notation.
NOT shown: the unit's appendix lemmas and the known-results library (judge only).
Pass = judge verdict 'sufficient'. On failure one editor revises the core idea under a hard length cap (it may name an
existing child/named result or promote one of the unit's own appendix lemmas; the promoted lemma's statement is then shown
like any named proposition), a fidelity check follows, and the next round re-tests. No gap-classification judges.
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import RH_CODEX_BIN, RH_TMP  # machine paths: py/rhpaths.py
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

OUT = Path(__file__).resolve().parent
WORK = OUT.parent
sys.path.insert(0, str(WORK / 'summarytest_nolemma'))
import build_nl as B  # noqa: E402

BIN = RH_CODEX_BIN
MODEL = 'gpt-6.2-sol'
FEATURES = ('shell_tool', 'unified_exec', 'apps', 'plugins', 'remote_plugin', 'multi_agent', 'view_image', 'goals', 'memories')
RECEIVER = (WORK / 'summarytest_nolemma/prompt_receiver.md').read_text()
JUDGE = (WORK / 'summarytest_nolemma/prompt_judge.md').read_text()
CONSISTENCY = (
    'Consistency rule for the verdict: the verdict is "partial" only if at least one item in missing_substantive has '
    'cause "summary_gap" AND is a substantive idea (a construction, intermediate claim, key estimate or case split that '
    'the material does not supply and a post-qualifying PhD student would not supply unaided). Do NOT put in '
    'missing_substantive, and do not let affect the verdict: (i) steps the material already supplies but the receiver '
    'failed to use (record them in receiver_errors); (ii) routine work: condition checks, hypothesis verification of a '
    'cited named result, explicit constants or parameter values, standard estimates and bookkeeping. '
    'This is a proof SKETCH test.\n\n')
assert JUDGE.count('Return a single JSON object') == 1
JUDGE = JUDGE.replace('Return a single JSON object', CONSISTENCY + 'Return a single JSON object')
FIXES = (json.loads((WORK / 'split_apply7' / 'fixes.json').read_text())['fixes']
         + json.loads((WORK / 'split_apply8' / 'fixes_confirmed.json').read_text())['fixes']
         + json.loads((WORK / 'split_apply9' / 'fixes_extra.json').read_text())['fixes'])
OLD_FIXES = []  # every unit retested
TARGET, HARD = 150, 200


def sentences(t):
    return len([x for x in re.split(r'(?<=[.!?])\s+(?=[A-Z\[(])', t.strip()) if x.strip()])


def long(t):
    return words(t) > TARGET or sentences(t) > 3


COMPRESS = '''# Role: compress one unit's core idea (summary-sufficiency test)

The core idea below passed a test: a post-qualifying PhD student who sees only the statement, this core idea, the
precise statements of child units and named results, and the definitions could sketch the proof. It is too long.
Rewrite it as a real core idea: at most {target} words and at most 3 sentences, saying WHY the theorem holds: the
decisive construction or trick, and which named results (bracketed names) carry the argument, each with a short phrase
on what it supplies. Delete: notation definitions (supplied separately), hypothesis lists, constants, parameter values,
inequality chains, routine verifications, step-by-step proof text, restatements of named results. Keep every bracketed
name that carries a decisive step. Do not change the mathematics or the route. Never mention the paper, the outline,
the appendix or its numbering, the judge, the receiver or the reader.

Return a single JSON object in a ```json fenced block: {{"core_idea": string, "notes": [strings]}}
'''

LINT = re.compile(r"\b(paper|paper's|paper’s|judge|receiver|outline|appendix|A\.\d+)\b", re.I)


sys.path.insert(0, str(WORK / 'split_apply13'))
import fixer as _SC  # noqa: E402
_EX2 = json.loads((OUT / 'extra2.json').read_text())['fixes']


def fix(text):
    text = _SC.fix(text)
    for f in _EX2:
        text = text.replace(f['old'], f['new'])
    return text


def lint(core):
    """Words pointing at material the reader never sees (paper, appendix numbering) or at the test itself."""
    return sorted({m.group(0) for m in LINT.finditer(core)})
SLACK = 30  # words a revision may add over the published core idea (room for a few names)

EDIT = """# Role: editor of one unit's core idea (summary-sufficiency test)

A receiver (post-qualifying PhD student) saw ONLY the "UNIT MATERIAL (what the receiver saw)": the statement, the core idea,
the precise statements of child units and of results already named in the tree, and the definitions. It tried to sketch the
proof; a judge who saw the real proof found substantive gaps (below). Revise the CORE IDEA so a fresh receiver can follow the
real route.

What a core idea is: one to two sentences (three at most) saying WHY the theorem holds: the decisive construction or trick,
and which named results carry the argument. It is read next to the children's precise statements and the definitions,
which the reader already has.

Allowed fixes:
1. Name the decisive idea the reader missed in a short phrase (a construction, choice, identity or estimate), with what it buys.
2. Point to an existing child unit or named result by its bracketed name, with a phrase on what it supplies here.
3. Promote one of THIS unit's own appendix lemmas (listed under "Library of this unit (NOT shown to the receiver)") to a named
   proposition when it carries a genuine idea the argument needs. Give its exact bracketed name and a 2-5 word human name;
   its precise statement will then be shown to the reader like any named result, so do NOT restate it in the core idea.
   Never promote routine computations or external literature.

Forbidden: defining notation (definitions are supplied), listing hypotheses or constants, parameter values, inequality chains,
step-by-step proof text, restating statements of named results. HARD LIMIT: at most 3 sentences and at most {limit} words (the current core idea has
{current} words). A longer core idea is rejected. If the judge's gaps are receiver failures (material already sufficient),
keep the core idea essentially unchanged.

Make the SMALLEST change: keep the current wording and sentence structure, and only insert or replace the phrases that
address the judge's gaps. Do not rewrite or reorganise the core idea.

Never mention the paper, the reference, the outline, the appendix or appendix numbering (A.n), the judge, the receiver or the reader; cite results only by their bracketed names (a promoted lemma by its bracketed Lean name).

Preserve mathematical truth: do not change what is proved, the direction of inequalities, or the actual route.

Return a single JSON object in a ```json fenced block:
{{"core_idea": string, "promotions": [{{"lean_name": exact appendix name, "name": short human name, "why": one line}}],
  "notes": [one line per judge gap: how it is addressed]}}
"""

VERIFY = """# Role: fidelity check of a revised core idea

Check the proposed core idea against the unit's real proof outline and paper. It must be mathematically correct (no false
claims, reversed inequalities, changed hypotheses, invented results), describe the actual route, and stay a short core idea
(not proof text). Check each proposed promotion: it must be one of this unit's appendix lemmas and carry a genuine idea that
the core idea uses. Never mention the paper, the reference, the outline, the appendix or appendix numbering (A.n), the judge, the receiver or the reader; cite results only by their bracketed names (a promoted lemma by its bracketed Lean name). Correct the core idea minimally if needed (never make it longer than {limit} words or more than 3 sentences; do not split sentences), or keep it.

Return a single JSON object in a ```json fenced block:
{{"core_idea": string, "accepted_promotions": [exact lean names], "notes": [strings]}}
"""


def load(p):
    return json.loads(Path(p).read_text())


def save(p, v):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(v, ensure_ascii=False, indent=1))


def words(s):
    return len(s.split())


def codex(rnd, unit, role, effort, prompt, valid):
    target = rnd / role / f'{unit}.json'
    if target.is_file():
        return load(target)
    (rnd / 'prompts').mkdir(parents=True, exist_ok=True)
    (rnd / 'prompts' / f'{unit}.{role}.md').write_text(prompt)
    cmd = [BIN, '-a', 'never', 'exec', '--sandbox', 'read-only', '--ephemeral', '--ignore-user-config', '--ignore-rules',
           '--skip-git-repo-check', '-m', MODEL, '--json', '-c', 'web_search="disabled"', '-c', 'mcp_servers={}',
           '-c', 'project_doc_max_bytes=0', '-c', f'model_reasoning_effort="{effort}"']
    for f in FEATURES:
        cmd += ['-c', f'features.{f}=false']
    cmd.append('-')
    env = dict(os.environ)
    env.pop('OPENAI_API_KEY', None)
    last = None
    for attempt in range(3):
        try:
            with tempfile.TemporaryDirectory(prefix='rh-v6-', dir=str(RH_TMP)) as scratch:
                done = subprocess.run(cmd, cwd=scratch, env=env, input=prompt, capture_output=True, text=True, timeout=1200)
            raw = rnd / 'cli' / f'{unit}.{role}.{attempt}.jsonl'
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_text(done.stdout)
            raw.with_suffix('.stderr').write_text(done.stderr[-20000:])
            events = [json.loads(l) for l in done.stdout.splitlines() if l.strip()]
            if done.returncode != 0:
                raise RuntimeError(' / '.join(str(e.get('message', e.get('error', ''))) for e in events
                                              if e['type'] in ('error', 'turn.failed'))[:400] or f'exit {done.returncode}')
            texts = []
            for e in events:
                if e['type'].startswith('item.'):
                    assert e['item']['type'] in ('agent_message', 'reasoning', 'error'), f"tool use: {e['item']['type']}"
                    if e['type'] == 'item.completed' and e['item']['type'] == 'agent_message':
                        texts.append(e['item']['text'])
            assert texts and any(e['type'] == 'turn.completed' for e in events)
            m = re.search(r'```(?:json)?\s*(.+?)```', texts[-1], re.S)
            out = json.loads(m[1] if m else texts[-1])
            assert valid(out), 'invalid output'
            save(target, out)
            return out
        except (RuntimeError, ValueError, AssertionError, KeyError, subprocess.TimeoutExpired) as exc:
            last = exc
    raise RuntimeError(f'{role}: {last}')


OWN_CHILD = True
_CHILD = json.loads((OUT / 'child_stmts.json').read_text())
_OWN = {}
for _u in B.LIVE:
    _t = (B.load(_u)[4].get('skeleton') or {}).get('original', '')
    _OWN[_t] = (B.load(_u)[1]['statement'], B.load(_u)[1]['precise_statement'])
_lists0 = B.lists


def _lists(pl, app, run):
    if OWN_CHILD:
        for c in pl.get('children') or []:
            if c['name'] in _OWN:
                c['statement'], c['precise_statement'] = _OWN[c['name']]
            elif c['name'] in _CHILD:
                c['statement'] = B.exmap()[c['name']][0]
                c['precise_statement'] = _CHILD[c['name']]['corrected']
    return _lists0(pl, app, run)


B.lists = _lists


def build(unit, state):
    """Receiver head + judge-only part for the unit's current core idea and promotions (sequential: touches B globals)."""
    B.OV['core_idea'][unit] = {'new': state['core_idea']}
    for p in state['promotions']:
        B.OV['promote'][p['lean_name']] = {'name': p['name']}
    B._LEV = None
    _, head, real, _ = B.material(unit)
    return fix(head), fix(real)


def unit_round(rnd, unit, state, head, real, base_words):
    rec = codex(rnd, unit, 'receiver', 'medium', RECEIVER + '\n\n# MATERIAL\n\n' + head,
                lambda o: isinstance(o.get('skeleton'), str) and o['skeleton'].strip() and isinstance(o.get('unfilled'), list))
    jhead = JUDGE + '\n\n# UNIT MATERIAL (what the receiver saw)\n\n' + head + '\n\n' + real
    grade = codex(rnd, unit, 'judge', 'high',
                  jhead + '\n\n# RECEIVER OUTPUT (skeleton + unfilled steps)\n\n```json\n' + json.dumps(rec, ensure_ascii=False, indent=1) + '\n```\n',
                  lambda o: o.get('verdict') in ('sufficient', 'partial', 'insufficient') and isinstance(o.get('missing_substantive'), list))
    issues = lint(state['core_idea'])
    print(rnd.name, unit, grade['verdict'], ('LINT ' + ','.join(issues)) if issues else '', flush=True)
    if grade['verdict'] == 'sufficient' and not issues:
        return grade['verdict'], None
    limit = HARD
    ctx = ('# UNIT MATERIAL (what the receiver saw)\n\n' + head + '\n\n' + real +
           '\n\n# RECEIVER OUTPUT\n\n```json\n' + json.dumps(rec, ensure_ascii=False, indent=1) + '\n```\n'
           '\n# JUDGE OUTPUT\n\n```json\n' + json.dumps(grade, ensure_ascii=False, indent=1) + '\n```\n' +
           ('\n# MUST ALSO FIX\n\nThe core idea refers to material the reader never sees or to the test itself (' + ', '.join(issues) +
            '). Rewrite those phrases using bracketed names of results shown in the material or plain mathematics. '
            'Never mention the paper, the reference, the outline, the appendix or its numbering, the judge, the receiver or the reader.\n'
            if issues else ''))
    ok = lambda o: isinstance(o.get('core_idea'), str) and 0 < words(o['core_idea']) <= limit and sentences(o['core_idea']) <= 3 and not lint(o['core_idea'])
    draft = codex(rnd, unit, 'edit', 'high', EDIT.format(limit=limit, current=words(state['core_idea'])) + '\n\n' + ctx, ok)
    app = {a['name'] for a in B.material_app(unit) if a.get('level', 1) >= 1}  # never promote cited literature (level 0)
    proposed = [p for p in draft.get('promotions', []) if isinstance(p, dict) and p.get('lean_name') in app and p.get('name')]
    checked = codex(rnd, unit, 'verify', 'high', VERIFY.format(limit=limit) + '\n\n' + ctx +
                    '\n\n# PROPOSED CORE IDEA\n\n' + draft['core_idea'] +
                    '\n\n# PROPOSED PROMOTIONS\n\n```json\n' + json.dumps(proposed, ensure_ascii=False, indent=1) + '\n```\n', ok)
    acc = set(checked.get('accepted_promotions', []))
    promos = {p['lean_name']: p for p in state['promotions']}
    promos.update({p['lean_name']: p for p in proposed if p['lean_name'] in acc})
    return grade['verdict'], {'core_idea': checked['core_idea'].strip(), 'promotions': list(promos.values()),
                              'compressed': state.get('compressed', False), 'fallback': state.get('fallback'),
                              'edit_notes': draft.get('notes', []), 'verify_notes': checked.get('notes', [])}


V7 = {**json.loads((WORK / 'split_apply13' / 'final.json').read_text()), **json.loads((WORK / 'split_apply14' / 'final.json').read_text())}  # name kept: previous final


def changed(u):
    """Receiver material differs between parent-plan child statements (v13) and the children's own statements (v14)."""
    global OWN_CHILD
    st = {'core_idea': V7[u]['core_idea'], 'promotions': V7[u]['promotions']}
    OWN_CHILD = False
    old = build(u, st)[0]
    OWN_CHILD = True
    return build(u, st)[0] != old or V7[u]['verdict'] != 'sufficient'


def compress(u, head, real):
    """Compressed draft + fidelity check (cached in c0/)."""
    rnd = OUT / 'c0'
    import shutil
    cached = WORK / 'split_apply9' / 'c0' / 'compress' / f'{u}.json'
    if cached.is_file() and not (rnd / 'compress' / f'{u}.json').exists():
        d = load(cached)
        if sentences(d['core_idea']) <= 3 and words(d['core_idea']) <= TARGET and not lint(d['core_idea']):
            save(rnd / 'compress' / f'{u}.json', d)
    ctx = '# UNIT MATERIAL (what the receiver saw)\n\n' + head + '\n\n' + real
    ok = lambda o: isinstance(o.get('core_idea'), str) and 0 < words(o['core_idea']) <= TARGET and sentences(o['core_idea']) <= 3 and not lint(o['core_idea'])
    draft = codex(rnd, u, 'compress', 'high', COMPRESS.format(target=TARGET) + '\n\n' + ctx, ok)
    checked = codex(rnd, u, 'verify', 'high', VERIFY.format(limit=TARGET) + '\n\n' + ctx +
                    '\n\n# PROPOSED CORE IDEA\n\n' + draft['core_idea'] + '\n\n# PROPOSED PROMOTIONS\n\n```json\n[]\n```\n', ok)
    return checked['core_idea'].strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=4)
    ap.add_argument('--workers', type=int, default=10)
    ap.add_argument('--units', nargs='+')
    a = ap.parse_args()
    base = {u: B.load(u)[1]['core_idea'] for u in B.LIVE}
    sel = {}
    for u in (a.units or list(B.LIVE)):
        lg, ch = False, changed(u)
        if lg or ch:
            sel[u] = {'long': lg, 'changed': ch}
    save(OUT / 'selection.json', sel)
    print('selected', len(sel), 'long', sum(v['long'] for v in sel.values()), 'changed', sum(v['changed'] for v in sel.values()), flush=True)
    units = list(sel)

    def start(u):
        if (OUT / 'r1' / 'state' / f'{u}.json').exists():
            return
        st = {'core_idea': V7[u]['core_idea'], 'promotions': V7[u]['promotions'], 'from': 'split_apply14 final', 'compressed': True}
        if sel[u]['long']:
            try:
                st = dict(st, core_idea=compress(u, *mats[u]), compressed=True, fallback=V7[u]['core_idea'])
            except Exception as exc:
                print('COMPRESS-ERROR', u, str(exc)[:200], flush=True)
                st = dict(st, compressed=False, compress_error=str(exc)[:300])
        save(OUT / 'r1' / 'state' / f'{u}.json', st)
    mats = {u: build(u, {'core_idea': V7[u]['core_idea'], 'promotions': V7[u]['promotions']})
            for u in units if sel[u]['long']}  # build() touches globals: sequential
    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(start, units))
    for k in range(1, a.rounds + 1):
        rnd = OUT / f'r{k}'
        todo = [u for u in units if (rnd / 'state' / f'{u}.json').exists()]
        if not todo:
            break
        packs = {}
        for u in todo:
            st = load(rnd / 'state' / f'{u}.json')
            packs[u] = (st, *build(u, st))
        def run(u):
            try:
                st, head, real = packs[u]
                verdict, nxt = unit_round(rnd, u, st, head, real, words(base[u]))
                if nxt and verdict == 'sufficient':
                    verdict = 'sufficient-but-lint'
                if nxt:
                    save(OUT / f'r{k + 1}' / 'state' / f'{u}.json', nxt)
                return verdict
            except Exception as exc:
                save(rnd / 'errors' / f'{u}.json', {'error': str(exc)[:700]})
                print(rnd.name, u, 'ERROR', str(exc)[:300], flush=True)
        with ThreadPoolExecutor(a.workers) as pool:
            res = list(pool.map(run, todo))
        print(f'== r{k}: {len(todo)} units, sufficient {res.count("sufficient")}, lint-fix {res.count("sufficient-but-lint")}, partial {res.count("partial")}, '
              f'insufficient {res.count("insufficient")}, errors {res.count(None)}', flush=True)


if __name__ == '__main__':
    main()
