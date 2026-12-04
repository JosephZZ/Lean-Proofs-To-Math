"""All ablation runs (first batch + extension) -> per_unit_ext.csv, summary_ext.json.

Scores proof success separately from the statement-equivalence (fidelity) check:
  main_ok    reconstruction compiled, no error (whitelist, imports/scope, original statement), no sorry, nothing offending
  fid_ok     fidelity file compiled with no error and no sorry
Original: `orig_first_*` = its first Lean report (pre-fix statement, the same inputs the replay uses);
`orig_main_ok_any` = some original report has a complete main proof; `orig_fid_final` = its last report (after any
statement fix). Rerun: first report and final report of the rerun (escalation included).
"""
import csv
import glob
import json
import re
import statistics
from pathlib import Path

import analyze as A

H = Path(__file__).resolve().parent
REPO = A.REPO
CURRENT_PROMPT = (H / 'runs/notools-TR3/units/U0.5.1.1.1/orig_prompt.md').read_text()   # equals the current prompt


def ok_main(rep):
    rr = rep.get('reconstruction_result') or rep
    return bool(rr.get('compiled', True)) and not rr.get('errors') and not rr.get('sorries') and not rr.get('offending')


def ok_fid(rep):
    fr = rep.get('fidelity_result') or {}
    return not fr.get('errors') and not fr.get('sorries')


def reports(d):
    fs = sorted(glob.glob(str(d / 'lean-report-*.json')), key=lambda p: int(re.search(r'-(\d+)\.json$', p).group(1)))
    return [json.load(open(f)) for f in fs]


def main():
    rows = []
    for rf in sorted(H.glob('runs/*/units/*/result.json')):
        r = json.loads(rf.read_text())
        ud = rf.parent
        od = REPO / 'runs' / r['run'] / 'units' / r['unit']
        R, O = reports(ud), reports(od)
        o = A.ORIG.get(r['unit'], {})
        e = A.events_stats(ud)
        mode = r.get('prompt_mode') or ('current=original' if (ud / 'orig_prompt.md').read_text() == CURRENT_PROMPT
                                        else 'current!=original')
        variant = 'notools' if r['variant'].startswith('notools') else r['variant']
        rows.append(dict(
            unit=r['unit'], run=r['run'], depth=r['unit'].count('.'), tier=o.get('tier'), variant=variant, batch=r['variant'],
            prompt=mode, main_ok_first=ok_main(R[0]) if R else None, fid_ok_first=ok_fid(R[0]) if R else None,
            main_ok_any=any(ok_main(x) for x in R), fid_ok_final=ok_fid(R[-1]) if R else None,
            passed=r['passed'], escalated=r['escalated'], status=r['status'],
            orig_main_ok_first=ok_main(O[0]) if O else None, orig_fid_ok_first=ok_fid(O[0]) if O else None,
            orig_main_ok_any=any(ok_main(x) for x in O), orig_fid_ok_final=ok_fid(O[-1]) if O else None,
            orig_escalated=o.get('escalated_final'), orig_final_patch=o.get('final_patch'),
            wall_min=r['wall_min'], nav=e['nav'], check_patch=e['check_patch'],
            input_Mtok=round(e['input_tokens'] / 1e6, 2), output_ktok=round(e['output_tokens'] / 1e3, 1),
            orig_nav=o.get('nav'), orig_input_Mtok=round(o.get('input_tokens', 0) / 1e6, 2),
            plan_gaps=len(r['plan_gaps']), orig_plan_gaps=o.get('plan_gaps'),
            rec_lines=len((ud / f"reconstructed-{r['lean_rounds']}.lean").read_text().splitlines())
            if (ud / f"reconstructed-{r['lean_rounds']}.lean").exists() else None,
            orig_rec_lines=o.get('rec_lines')))
    with open(H / 'per_unit_ext.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    def agg(R):
        if not R:
            return {}
        ratio = [x['input_Mtok'] / x['orig_input_Mtok'] for x in R if x['orig_input_Mtok']]
        return dict(n=len(R), units=len({x['unit'] for x in R}),
                    main_ok_first=sum(bool(x['main_ok_first']) for x in R), main_ok_any=sum(x['main_ok_any'] for x in R),
                    fid_ok_first=sum(bool(x['fid_ok_first']) for x in R), fid_ok_final=sum(bool(x['fid_ok_final']) for x in R),
                    passed=sum(x['passed'] for x in R), escalated=sum(x['escalated'] for x in R),
                    fid_fail_also_in_orig_first=sum((not x['fid_ok_final']) and x['orig_fid_ok_first'] is False for x in R),
                    fid_fail_new=[x['unit'] for x in R if not x['fid_ok_final'] and x['orig_fid_ok_first'] is not False],
                    main_fail=[x['unit'] for x in R if not x['main_ok_any']],
                    orig_main_ok_first=sum(bool(x['orig_main_ok_first']) for x in R),
                    orig_main_ok_any=sum(x['orig_main_ok_any'] for x in R),
                    orig_fid_ok_first=sum(bool(x['orig_fid_ok_first']) for x in R),
                    tokens_vs_orig_median=round(statistics.median(ratio), 2) if ratio else None,
                    nav_median=statistics.median(x['nav'] for x in R),
                    orig_nav_median=statistics.median(x['orig_nav'] for x in R if x['orig_nav'] is not None))
    N = [x for x in rows if x['variant'] == 'notools']
    T = [x for x in rows if x['variant'] == 'tools']
    Np = [x for x in N if x['prompt'] != 'current!=original']   # replayed with the original prompt
    pairs = []
    for t in T:
        for n in N:
            if n['unit'] == t['unit'] and (n['prompt'] == 'current!=original') == (t['prompt'] == 'current!=original'):
                pairs.append(dict(unit=t['unit'], tokens_ratio=round(n['input_Mtok'] / t['input_Mtok'], 2) if t['input_Mtok'] else None,
                                  wall_ratio=round(n['wall_min'] / t['wall_min'], 2) if t['wall_min'] else None,
                                  notools_main=n['main_ok_any'], tools_main=t['main_ok_any'],
                                  notools_fid=n['fid_ok_final'], tools_fid=t['fid_ok_final']))
    best = {}
    for x in N:   # one run per unit: the original-prompt replay where it exists
        if x['unit'] not in best or best[x['unit']]['prompt'] == 'current!=original':
            best[x['unit']] = x
    summ = dict(notools_per_unit=agg(list(best.values())), notools_all_runs=agg(N), notools_original_prompt=agg(Np), tools=agg(T), pairs=pairs,
                by_tier={k: agg([x for x in Np if x['tier'] == k]) for k in ('KEY', 'TECHNICAL', 'ROUTINE')},
                notes=['Replay uses the first Lean call inputs, i.e. pre-fix statements: a fidelity failure the original also had '
                       'on its first pass is not attributable to the hint.',
                       "prompt 'current!=original': first-batch runs that used the current prompt where the original run used an "
                       'older prompt version; those units were rerun with the original prompt (batch notools2).',
                       'Units U0, U0.3, U0.4, U0.4.1, U0.5, U0.5.1, U0.3.3.3.1.3.1: original sessions not on this machine, not replayable.'])
    (H / 'summary_ext.json').write_text(json.dumps(dict(summary=summ, rows=rows), ensure_ascii=False, indent=1))
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
