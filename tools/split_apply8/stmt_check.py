"""Statement fidelity re-check against Lean (2026-11-30).

Items: every live unit's precise statement (as shown to readers, after split_apply7/fixes.json), and every promoted
proposition's statement (v7 final promotions + published overlay promotions).
Two passes, both gpt-6.2-sol (high) via local Codex CLI with read-only shell access to the product repo:
  check  -> verdict match/mismatch/unclear + exact replacement fixes
  confirm (only for mismatch) -> an independent checker sees the claimed issue and must confirm or reject it from Lean.
Only confirmed fixes are exported (fixes_confirmed.json); nothing is edited elsewhere.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys

OUT = Path(__file__).resolve().parent
WORK = OUT.parent
sys.path.insert(0, str(WORK / 'split_apply7'))
import loop as L  # noqa: E402  (build_nl + fixes + codex helpers)

PRODUCT = WORK / 'product'
BIN = L.BIN
CHECK = """# Task: check that an English mathematical statement is faithful to its Lean declaration

You have read-only shell access to the Lean repository in the current directory (use rg/grep/sed; do not modify files).
Find the Lean declaration named below (search `units/**/Proof.lean` first, then the whole repo; follow definitions and
section `variable`s as needed: hypotheses can come from section variables and instance arguments).

Compare the ENGLISH statement with the Lean statement clause by clause: objects and their types/spaces (which space is
split, real vs finite vs adelic components, which group), quantifiers and their ranges, hypotheses (including omitted
ones), exponents and signs (inverse vs direct characters), constants, and the conclusion.
Ignore pure notation choices, harmless renaming, and omissions of hypotheses that are implied by the setting already stated.
Report only real discrepancies that change the mathematical meaning or omit a needed hypothesis.


Classify every issue by severity:
- "A_wrong": the English asserts something different from Lean (wrong object/space/component, wrong sign or inverse,
  wrong quantifier or range, wrong constant, wrong conclusion).
- "B_missing_hypothesis": Lean has a hypothesis the English omits, so the English claims MORE than Lean proves.
- "C_special_case": the English is more restrictive than Lean (proves less); still true. Harmless.
- "D_underspecified": the English leaves a definition/normalisation implicit or names a notion without spelling it out.
Report every A and B issue. Report C and D only briefly and never propose long rewrites for them. A fix must be minimal:
change only the wrong words; never transcribe whole definitions into the statement.

Return a single JSON object in a ```json fenced block:
{"lean_location": "file:line", "verdict": "match"|"mismatch"|"unclear",
 "issues": [{"severity": "A_wrong"|"B_missing_hypothesis"|"C_special_case"|"D_underspecified", "what": one line, "lean": quoted Lean, "english": quoted English,
             "fix_old": EXACT substring of the ENGLISH text to replace (copy verbatim), "fix_new": corrected English}],
 "note": one line}
"""
CONFIRM = """# Task: independently verify a claimed discrepancy between an English statement and its Lean declaration

You have read-only shell access to the Lean repository in the current directory. Another checker claims the ENGLISH
statement below misstates its Lean declaration. Verify each claimed issue yourself from the Lean source (follow section
variables and definitions). Be skeptical: the other checker over-reports. Reject a claim unless you see the discrepancy in the Lean source yourself, and reject it if the English is merely less detailed, a harmless special case, or equivalent under the stated setting. Re-assess the severity (A_wrong, B_missing_hypothesis, C_special_case, D_underspecified; same meanings as: A English asserts something different, B English omits a Lean hypothesis so claims more, C English proves less, D English leaves a notion implicit). For each, answer confirmed or rejected, and if confirmed check that fix_new is correct
(you may correct it; fix_old must stay an exact substring of the English).

Return a single JSON object in a ```json fenced block:
{"issues": [{"what": string, "status": "confirmed"|"rejected", "severity": string, "reason": one line, "fix_old": string, "fix_new": string}]}
"""


def run(role, key, prompt, valid):
    target = OUT / role / f'{key}.json'
    if target.is_file():
        return L.load(target)
    cmd = [BIN, '-a', 'never', 'exec', '--sandbox', 'read-only', '--ephemeral', '--ignore-user-config', '--ignore-rules',
           '--skip-git-repo-check', '-m', 'gpt-6.2-sol', '--json', '-c', 'web_search="disabled"', '-c', 'mcp_servers={}',
           '-c', 'project_doc_max_bytes=0', '-c', 'model_reasoning_effort="high"', '-']
    env = dict(os.environ)
    env.pop('OPENAI_API_KEY', None)
    last = None
    for attempt in range(3):
        try:
            done = subprocess.run(cmd, cwd=PRODUCT, env=env, input=prompt, capture_output=True, text=True, timeout=1800)
            raw = OUT / 'cli' / f'{key}.{role}.{attempt}.jsonl'
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_text(done.stdout)
            events = [json.loads(l) for l in done.stdout.splitlines() if l.strip()]
            assert done.returncode == 0, f'exit {done.returncode}: {done.stderr[-300:]}'
            texts = [e['item']['text'] for e in events if e['type'] == 'item.completed' and e['item']['type'] == 'agent_message']
            assert texts
            m = re.search(r'```(?:json)?\s*(.+?)```', texts[-1], re.S)
            out = json.loads(m[1] if m else texts[-1])
            assert valid(out)
            L.save(target, out)
            return out
        except (AssertionError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            last = exc
    raise RuntimeError(f'{role} {key}: {last}')


def items():
    out = []
    for u in L.B.LIVE:
        pl = L.B.load(u)[1]
        T = (L.B.load(u)[4].get('skeleton') or {}).get('original', '')
        out.append({'key': u, 'kind': 'unit', 'lean': T, 'english': L.fix(pl['precise_statement'])})
    final = json.loads((WORK / 'split_apply7' / 'final.json').read_text())
    promos = {}
    for u, r in final.items():
        for p in r['promotions']:
            promos.setdefault(p['lean_name'], u)
    for n, meta in L.B.OV.get('promote', {}).items():
        promos.setdefault(n, (meta.get('units') or [None])[0])
    for n, u in promos.items():
        app = {a['name']: a for a in L.B.material_app(u)} if u in L.B.LIVE else {}
        st = (app.get(n) or {}).get('statement', '')
        if st:
            out.append({'key': 'P__' + n, 'kind': 'proposition', 'unit': u, 'lean': n, 'english': L.fix(st)})
    return out


def task(it):
    head = (f"Lean declaration: `{it['lean']}`\n\nENGLISH statement:\n\n{it['english']}\n")
    ok = lambda o: o.get('verdict') in ('match', 'mismatch', 'unclear') and isinstance(o.get('issues'), list)
    res = run('check', it['key'], CHECK + '\n\n' + head, ok)
    conf = None
    serious = [i for i in res['issues'] if i.get('severity') in ('A_wrong', 'B_missing_hypothesis')]
    if serious:
        conf = run('confirm', it['key'], CONFIRM + '\n\n' + head + '\n\nCLAIMED ISSUES:\n```json\n'
                   + json.dumps(serious, ensure_ascii=False, indent=1) + '\n```\n',
                   lambda o: isinstance(o.get('issues'), list))
    print(it['key'], res['verdict'], '' if conf is None else
          f"confirmed {sum(i.get('status') == 'confirmed' and i.get('severity') in ('A_wrong','B_missing_hypothesis') for i in conf['issues'])}/{len(conf['issues'])}", flush=True)
    return it, res, conf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--workers', type=int, default=10)
    ap.add_argument('--keys', nargs='+')
    a = ap.parse_args()
    its = items()
    if a.keys:
        its = [i for i in its if i['key'] in a.keys]
    print('items', len(its), flush=True)

    def safe(it):
        try:
            return task(it)
        except Exception as exc:
            print('ERROR', it['key'], str(exc)[:300], flush=True)
    with ThreadPoolExecutor(a.workers) as pool:
        results = [r for r in pool.map(safe, its) if r]
    fixes, report = [], []
    for it, res, conf in results:
        row = {'key': it['key'], 'kind': it['kind'], 'lean': it['lean'], 'verdict': res['verdict'],
               'lean_location': res.get('lean_location'), 'note': res.get('note'), 'confirmed': []}
        for iss in (conf or {}).get('issues', []):
            if iss.get('status') == 'confirmed' and iss.get('severity') in ('A_wrong', 'B_missing_hypothesis'):
                ok = iss.get('fix_old') and iss['fix_old'] in it['english']
                row['confirmed'].append(dict(iss, applies=bool(ok)))
                if ok:
                    fixes.append({'unit_of_origin': f"{it['key']} ({it['lean']}): {iss['what']}",
                                  'old': iss['fix_old'], 'new': iss['fix_new']})
        report.append(row)
    L.save(OUT / 'stmt_report.json', report)
    L.save(OUT / 'fixes_confirmed.json', {'fixes': fixes})
    import collections
    print('verdicts', collections.Counter(r['verdict'] for r in report), '| confirmed fixes', len(fixes),
          '| items with confirmed issues', sum(bool(r['confirmed']) for r in report), flush=True)


if __name__ == '__main__':
    main()
