"""split_apply10 corrections, second batch (2026-12-01):
 - split_apply15/extra2.json: 4 Lean fixes found from persistent receiver failures (U0.5.2.1.1.1.1.1, U0.5.1.3.2.2.2.2.3.1, U0.3.1.3 x2)
 - split_apply14/child_stmts.json: 17 inline results (plan children that are not units, proved inside their parent's
   section) whose statements failed the two-pass Lean check; attached to the parent section's key.
Same stages as correct.py; keys whose issue list grows are rerun (their old codex.json moved to codex.batch1.json)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import correct as K

W = K.W
EX2 = json.loads((W / 'split_apply15/extra2.json').read_text())['fixes']
EX2_UNIT = {0: 'U0.5.2.1.1.1.1.1', 1: 'U0.5.1.3.2.2.2.2.3.1', 2: 'U0.3.1.3', 3: 'U0.3.1.3'}
CH = json.loads((W / 'split_apply14/child_stmts.json').read_text())
rows = json.loads((W / 'split_apply13/childcheck.json').read_text())
parent = {n: u for u, n, k, _ in rows if k == 'NO-UNIT'}
_items0 = K.items
NEW = set()


def unit_item(out, u):
    if u not in out:
        run, d, st, _ = K.final_paper(u)
        out[u] = dict(kind='unit', unit=u, lean=(K.B.load(u)[4].get('skeleton') or {}).get('original', ''), lean_location=None,
                      issues=[], run=run, dir=str(d),
                      fields={'body': K.split_body((d / 'paper.md').read_text()),
                              'editor_precise_statement': K.editor_of(st).get('precise_statement') or ''},
                      plan_precise=K.B.load(u)[1]['precise_statement'])
    return out[u]


def items():
    out = _items0()
    for i, f in enumerate(EX2):
        it = unit_item(out, EX2_UNIT[i])
        it['issues'].append(dict(what=f['unit_of_origin'], severity='A_wrong' if i != 1 else 'C_special_case (blocks the parent)',
                                 reason='confirmed against Lean (split_apply15/extra2.json)', fix_old=f['old'], fix_new=f['new'],
                                 lean='', source=f'split_apply15/extra2.json#{i}'))
        NEW.add(EX2_UNIT[i])
    for n, v in CH.items():
        conf = [c for c in v['confirmed'] if c.get('severity') in ('A_wrong', 'B_missing_hypothesis')]
        if not conf:
            continue
        u = parent[n]
        it = unit_item(out, u)
        for c in conf:
            it['issues'].append(dict(what=f'[inline result `{n}` proved inside this section, NOT the section main result] ' + c['what'],
                                     severity=c['severity'], reason=c.get('reason', ''), fix_old=c['fix_old'], fix_new=c['fix_new'],
                                     lean='', source='split_apply14/child_stmts.json'))
        NEW.add(u)
    return out


K.items = items
_bp0 = K.build_prompt


def build_prompt(k, it, feedback=''):
    note = ''
    if any('inline result' in i['what'] for i in it['issues']):
        note = ('\n\n## Note on inline results\nSome issues concern a result that is proved INSIDE this section (an inline '
                'theorem/lemma/step, named in the issue), not the section main result. Their "plan wording" is that inline '
                "result's own statement. Correct the published statement of that inline result (and proof sentences relying on "
                'the wrong form) in the same minimal way.\n')
    return _bp0(k, it, note + feedback)


K.build_prompt = build_prompt

if __name__ == '__main__':
    if sys.argv[1] == 'apply' and '--force' not in sys.argv:
        sys.exit('REFUSED: apply regenerates corrections/<unit>/paper.md and appendix.json from runs/ and would drop the '
                 '2026-12-01 merge-fix proofs written into those files (longpaper/proof_drafts_20261201). After any apply, '
                 'rerun split_apply15/mergefix_replay (see its README). Pass --force only if you will do that.')
    sys.argv = [a for a in sys.argv if a != '--force']
    its = items()
    print('keys with new issues:', sorted(NEW))
    if sys.argv[1] == 'reset':
        for k in sorted(NEW):
            cj = K.C / k / 'codex.json'
            if cj.is_file():
                cj.rename(K.C / k / 'codex.batch1.json')
                print('moved', k)
    else:
        K.main()
