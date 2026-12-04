"""Collect per-unit numbers of the ablation runs and of the original first Lean pass -> per_unit.csv, summary.json."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO  # machine paths: py/rhpaths.py
import csv
import json
import re
from pathlib import Path

H = Path(__file__).resolve().parent
ORIG = {x['unit']: x for x in json.load(open(H / 'orig_all.json'))}
LIB = ('theorem_library', 'definition_library', 'bookkeeping', 'lib_background')


def tokens_of(path):
    return set(re.findall(r"[A-Za-z_][\w.'₀-₉]*", path.read_text())) if path.exists() else set()


def used(name, toks):
    short = name.split('.')[-1]
    return name in toks or any(t == short or t.endswith('.' + short) for t in toks)


def tool_usage(run, uid, rec_file):
    od = REPO / 'runs' / run / 'units' / uid
    tf = od / 'standard-tools.json'
    if not tf.exists():
        return None
    tools = json.load(open(tf))['tools']
    toks = tokens_of(rec_file)
    lib = [t['name'] for t in tools if t.get('origin') in LIB]
    ml = [t['name'] for t in tools if t.get('origin') == 'mathlib']
    return dict(lib_total=len(lib), lib_used=sum(used(n, toks) for n in lib),
                mathlib_total=len(ml), mathlib_used=sum(used(n, toks) for n in ml))


def events_stats(ud):
    ev = [json.loads(l) for l in open(ud / 'events.jsonl')]
    nav = [e for e in ev if e.get('action') == 'nav' and e.get('role') == 'lean_prover']
    tok = {}
    for e in ev:
        if e.get('role') == 'lean_prover':
            for k, v in (e.get('tokens') or {}).items():
                if isinstance(v, (int, float)): tok[k] = tok.get(k, 0) + v
    return dict(nav=len(nav), check_patch=sum((e.get('args') or [''])[0] in ('check', 'patch') for e in nav),
                input_tokens=tok.get('input_tokens', 0), output_tokens=tok.get('output_tokens', 0),
                pauses=sum(e.get('action') == 'pause' for e in ev),
                idle=sum(e.get('action') == 'limit' and e.get('kind') in ('nav_idle',) for e in ev))


def main():
    rows = []
    for rf in sorted(H.glob('runs/*/units/*/result.json')):
        r = json.loads(rf.read_text())
        ud = rf.parent
        lean = r.get('lean_rounds') or 1
        rec = ud / f'reconstructed-{lean}.lean'
        o = ORIG.get(r['unit'], {})
        orig_rec = REPO / 'runs' / r['run'] / 'units' / r['unit'] / 'reconstructed-1.lean'
        e = events_stats(ud)
        tu = tool_usage(r['run'], r['unit'], rec) or {}
        tu0 = tool_usage(r['run'], r['unit'], orig_rec) or {}
        rows.append(dict(
            unit=r['unit'], run=r['run'], tier=o.get('tier'), variant=r['variant'], passed=r['passed'],
            escalated=r['escalated'], status=r['status'], wall_min=r['wall_min'], resumes=r['resumes'],
            nav=e['nav'], check_patch=e['check_patch'], input_Mtok=round(e['input_tokens'] / 1e6, 2),
            output_ktok=round(e['output_tokens'] / 1e3, 1), plan_gaps=len(r['plan_gaps']),
            lib_tools_used=tu.get('lib_used'), lib_tools_total=tu.get('lib_total'),
            mathlib_tools_used=tu.get('mathlib_used'), mathlib_tools_total=tu.get('mathlib_total'),
            rec_lines=len(rec.read_text().splitlines()) if rec.exists() else None,
            orig_passed=o.get('outcome') == 'passed', orig_escalated=o.get('escalated_final'), orig_wall_min=o.get('wall_min'),
            orig_nav=o.get('nav'), orig_check_patch=o.get('check_patch'),
            orig_input_Mtok=round(o.get('input_tokens', 0) / 1e6, 2), orig_output_ktok=round(o.get('output_tokens', 0) / 1e3, 1),
            orig_plan_gaps=o.get('plan_gaps'), orig_lib_tools_used=tu0.get('lib_used'),
            orig_mathlib_tools_used=tu0.get('mathlib_used'),
            orig_rec_lines=len(orig_rec.read_text().splitlines()) if orig_rec.exists() else None,
            payload_diffs=';'.join(r.get('first_payload_diffs_vs_original') or [])))
    if rows:
        with open(H / 'per_unit.csv', 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    summ = {}
    for v in ('notools', 'tools'):
        R = [x for x in rows if x['variant'] == v]
        if R:
            summ[v] = dict(n=len(R), passed=sum(x['passed'] for x in R), escalated=sum(x['escalated'] for x in R),
                           passed_without_escalation=sum(x['passed'] and not x['escalated'] for x in R))
    (H / 'summary.json').write_text(json.dumps(dict(summary=summ, rows=rows), ensure_ascii=False, indent=1))
    for x in rows:
        print(x['variant'], x['unit'], x['passed'], x['escalated'], x['wall_min'], x['nav'], x['input_Mtok'], '|orig', x['orig_nav'], x['orig_input_Mtok'],
              '| lib', x['lib_tools_used'], '/', x['lib_tools_total'], 'orig', x['orig_lib_tools_used'], '| gaps', x['plan_gaps'], x['orig_plan_gaps'])
    print(json.dumps(summ))


if __name__ == '__main__':
    main()
