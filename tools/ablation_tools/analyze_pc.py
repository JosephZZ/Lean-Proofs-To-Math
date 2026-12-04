"""papercited runs vs notools vs original -> per_unit_papercited.csv, summary_papercited.json.

main_ok / fid_ok as in analyze_ext.py. Dropped dependencies the rebuild used anyway (found by search or knowledge):
counted by name in the final reconstructed file, separately for dropped library entries (theorem_library / bookkeeping /
shell) and dropped Mathlib entries; the same names are counted in the original and the notools reconstructions.
"""
import csv
import glob
import json
import statistics
from pathlib import Path

import analyze as A
import analyze_ext as X

H = Path(__file__).resolve().parent
REPO = A.REPO


def final_rec(ud, res):
    return ud / f"reconstructed-{res['lean_rounds']}.lean"


def notools_run(uid):
    best = None
    for rf in glob.glob(str(H / f'runs/notools*/units/{uid}/result.json')):
        r = json.load(open(rf))
        mode = r.get('prompt_mode') or 'current'
        if best is None or mode == 'original':
            best = (Path(rf).parent, r)
    return best


def main():
    rows = []
    for rf in sorted(H.glob('runs/papercited-*/units/*/result.json')):
        r = json.loads(rf.read_text())
        ud, uid = rf.parent, r['unit']
        audit = json.load(open(H / 'papercited' / f'{uid}.audit.json'))
        dl = [e['name'] for e in audit['entries'] if not e['keep'] and e['destination'] != 'mathlib']
        dm = [e['name'] for e in audit['entries'] if not e['keep'] and e['destination'] == 'mathlib']
        flagged = sum(1 for e in audit['entries'] if e.get('flag'))
        R, O = X.reports(ud), X.reports(REPO / 'runs' / r['run'] / 'units' / uid)
        o = A.ORIG.get(uid, {})
        e = A.events_stats(ud)
        nt = notools_run(uid)
        toks = A.tokens_of(final_rec(ud, r))
        otoks = A.tokens_of(REPO / 'runs' / r['run'] / 'units' / uid / 'reconstructed-1.lean')
        ntoks = A.tokens_of(final_rec(*nt)) if nt else set()
        nR = X.reports(nt[0]) if nt else []
        ne = A.events_stats(nt[0]) if nt else {}
        rows.append(dict(
            unit=uid, run=r['run'], depth=uid.count('.'), tier=o.get('tier'),
            main_ok_first=X.ok_main(R[0]) if R else None, main_ok_any=any(X.ok_main(x) for x in R),
            fid_ok_first=X.ok_fid(R[0]) if R else None, fid_ok_final=X.ok_fid(R[-1]) if R else None,
            passed=r['passed'], escalated=r['escalated'], status=r['status'],
            notools_main_ok_any=any(X.ok_main(x) for x in nR) if nt else None, notools_fid_ok_final=X.ok_fid(nR[-1]) if nR else None,
            notools_escalated=nt[1]['escalated'] if nt else None,
            orig_main_ok_first=X.ok_main(O[0]) if O else None, orig_main_ok_any=any(X.ok_main(x) for x in O),
            orig_fid_ok_first=X.ok_fid(O[0]) if O else None, orig_escalated=o.get('escalated_final'),
            wall_min=r['wall_min'], notools_wall_min=nt[1]['wall_min'] if nt else None,
            input_Mtok=round(e['input_tokens'] / 1e6, 2), notools_input_Mtok=round(ne.get('input_tokens', 0) / 1e6, 2),
            orig_input_Mtok=round(o.get('input_tokens', 0) / 1e6, 2),
            nav=e['nav'], notools_nav=ne.get('nav'), orig_nav=o.get('nav'),
            deps_total=len(audit['entries']), deps_kept=sum(x['keep'] for x in audit['entries']), deps_flagged_kept=flagged,
            dropped_lib=len(dl), dropped_lib_used=sum(A.used(n, toks) for n in dl),
            dropped_lib_used_orig=sum(A.used(n, otoks) for n in dl), dropped_lib_used_notools=sum(A.used(n, ntoks) for n in dl),
            dropped_mathlib=len(dm), dropped_mathlib_used=sum(A.used(n, toks) for n in dm),
            dropped_mathlib_used_orig=sum(A.used(n, otoks) for n in dm), dropped_mathlib_used_notools=sum(A.used(n, ntoks) for n in dm),
            plan_gaps=len(r['plan_gaps']), payload_diffs=';'.join(r.get('first_payload_diffs_vs_original') or [])))
    with open(H / 'per_unit_papercited.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    s = lambda k: sum(x[k] for x in rows if x[k] is not None)
    rat = lambda a, b: [x[a] / x[b] for x in rows if x[b]]
    summ = dict(
        n=len(rows),
        papercited=dict(main_ok_any=s('main_ok_any'), main_ok_first=s('main_ok_first'), fid_ok_final=s('fid_ok_final'),
                        passed=s('passed'), escalated=s('escalated'),
                        fid_fail_also_in_orig_first=sum((not x['fid_ok_final']) and x['orig_fid_ok_first'] is False for x in rows),
                        main_fail=[x['unit'] for x in rows if not x['main_ok_any']]),
        notools_same_units=dict(main_ok_any=s('notools_main_ok_any'), fid_ok_final=s('notools_fid_ok_final'), escalated=s('notools_escalated')),
        original_same_units=dict(main_ok_first=s('orig_main_ok_first'), main_ok_any=s('orig_main_ok_any'), fid_ok_first=s('orig_fid_ok_first')),
        tokens_ratio_vs_orig_median=round(statistics.median(rat('input_Mtok', 'orig_input_Mtok')), 2),
        tokens_ratio_vs_notools_median=round(statistics.median(rat('input_Mtok', 'notools_input_Mtok')), 2),
        wall_ratio_vs_notools_median=round(statistics.median(rat('wall_min', 'notools_wall_min')), 2),
        deps=dict(total=s('deps_total'), kept=s('deps_kept'), flagged_kept=s('deps_flagged_kept')),
        dropped_lib=dict(total=s('dropped_lib'), used_papercited=s('dropped_lib_used'), used_orig=s('dropped_lib_used_orig'),
                         used_notools=s('dropped_lib_used_notools')),
        dropped_mathlib=dict(total=s('dropped_mathlib'), used_papercited=s('dropped_mathlib_used'),
                             used_orig=s('dropped_mathlib_used_orig'), used_notools=s('dropped_mathlib_used_notools')),
        notes=['Replay uses first-call inputs (pre-fix statements): fidelity failures also present in the original first pass are not '
               'attributable to the input change.',
               'theorem_library entries: all kept in these units because the paper cites each one (correspondence row, appendix '
               'label such as (A16), or name); dropped library entries are bookkeeping glue (rewriting, structure projections, '
               'size calculus, instances).'])
    (H / 'summary_papercited.json').write_text(json.dumps(dict(summary=summ, rows=rows), ensure_ascii=False, indent=1))
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
