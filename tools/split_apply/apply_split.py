"""Item 1: new child unit U0.4.1.1.1.5.4 "The link-pairing estimate" (§3.1-3.3 of U0.4.1.1.1.5), registered in TR3.

No Lean run (user decision): the unit is marked passed by inheritance from the parent's verified reconstruction,
which re-proves this material in its rec_* lemmas. Texts come from work/child.json (Opus editor output, checked:
moved text verbatim apart from renumbering and two connecting sentences)."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import copy, json, re, sqlite3, sys
from datetime import datetime, timezone
sys.path.insert(0, f'{WORK}/split_apply')
from apply_lib import REPO, LOG, locked, load, save, write_paper, insert_after

RUN, PARENT, CHILD = 'TR3', 'U0.4.1.1.1.5', 'U0.4.1.1.1.5.4'
TARGET, MINOR = 'Filling.exists_link_split_le_classGauge', 'Filling.minorNorm_sq_le_linkDiscSq_mul'
W = f'{WORK}/split_apply/work'
child = json.load(open(f'{W}/child.json'))
cr = json.load(open(f'{W}/child_rows.json'))
S = json.load(open(f'{WORK}/split_apply/sentences.json'))
REFS = re.compile(r'A\.(\d+)')
NOW = datetime.now(timezone.utc).isoformat()

INHERITED = dict(
    how='passed by inheritance from the parent U0.4.1.1.1.5 (user decision 2026-11-29); no separate Lean run was made',
    parent_reconstruction=str(REPO / 'runs/TR3/units/U0.4.1.1.1.5/reconstructed.lean'),
    parent_report='runs/TR3/units/U0.4.1.1.1.5/lean-report-2.json (passed, 0 sorries, 0 errors)',
    carried_by={
        'Proposition 2.3 (splitting a link against another; target Filling.exists_link_split_le_classGauge)':
            'rec_one_order (reconstructed.lean:943), with rec_common_lattice (:859), rec_common_gram (:817), '
            'rec_common_span (:834), rec_common_leftInv (:848), rec_gauge_assemble (:922), rec_linkDisc_nonneg (:941)',
        'Proposition 2.2 (minor bound; Filling.minorNorm_sq_le_linkDiscSq_mul)':
            'rec_complement_bound (:737), rec_complement_gram (:668), rec_lift_minor (:593), '
            'rec_independent_minor (:636), rec_finAdele_det_unit (:658), rec_submatrix_product (:662), '
            'rec_norm_nat/rec_norm_star/rec_disc_norm_sq (:729-735), rec_z_rows_zero (:801)',
        'Lemma 2.1 (test vectors)': 'rec_swap_link (:378), rec_two_vectors (:472), rec_z_vectors (:544), '
            'rec_pair_det_formula (:537), rec_coeff_gram (:499), rec_top_z_dimension (:575), '
            'rec_z_pair_diag/rec_metric_diagonal/rec_form_diagonal/rec_metric_link_operator (:433-455)'},
    note='The parent reconstruction re-proves this material from the prose as private rec_* lemmas; it does not cite '
         'the original declaration by name. rec_one_order is used by rec_pair_invariant (:1233, Proposition 3.4), '
         'which the parent proof uses at :1332. The original project proves the same statement as '
         'Filling.exists_link_split_le_classGauge (LinkPairing.lean:234-278), used by the parent theorem at '
         'CrudeEnergy.lean:133 and by Filling.pairInvariant_mul_le.')


def refs(text):
    return {int(x) for x in REFS.findall(text)}


def closure(start, app):
    out, todo = set(), list(start)
    while todo:
        k = todo.pop()
        if k in out or not 1 <= k <= len(app):
            continue
        out.add(k)
        e = app[k - 1]
        todo += refs(e['statement'] + e['proof'] + e['reason'])
    return out


def relabel(text, m):
    return REFS.sub(lambda x: f'A.{m[int(x.group(1))]}' if int(x.group(1)) in m else x.group(0), text)


def renumber(paper, app, keep):
    keep = sorted(keep)
    m = {old: new for new, old in enumerate(keep, 1)}
    new_app = []
    for old in keep:
        e = dict(app[old - 1])
        for k in ('statement', 'proof', 'reason'):
            e[k] = relabel(e[k], m)
        new_app.append(e)
    return relabel(paper, m), new_app, m


def main():
    with locked(RUN):
        ps = load(RUN, PARENT)
        if 'split_apply' in ps:
            sys.exit('already applied')
        ped = ps['closing']['confirmed']['editor']
        assert ped == ps['confirmed']['editor']
        paper, app = ped['paper'], ped['appendix']
        i31, i34 = paper.index('### 3.1. Test vectors'), paper.index('### 3.4. The pair inequality')
        new_parent = paper[:i31] + child['parent_replacement'].rstrip() + '\n\n' + paper[i34:]
        rm = new_parent.index('**Remarks.** At the top level')
        new_parent = new_parent[:rm] + child['parent_remark_fix'].strip() + '\n'
        assert paper[paper.index('**Remarks.** At the top level'):].count('\n\n') == 0
        # appendix: the child copies what its text needs; the parent keeps what its remaining text needs
        child_keep = closure(refs(child['paper']), app)
        parent_keep = closure(refs(new_parent), app)
        moved = sorted(set(range(1, len(app) + 1)) - parent_keep)
        c_paper, c_app, c_map = renumber(child['paper'], app, child_keep)
        p_paper, p_app, p_map = renumber(new_parent, app, parent_keep)
        # ---- child unit
        corr = child['correspondence']
        c_editor = dict(statement=child['statement'], precise_statement=child['precise_statement'],
                        core_idea=child['core_idea'], key_formulas=child['key_formulas'], paper=c_paper,
                        insights='', importance=2, child_grades=[], correspondence=corr, library=[],
                        appendix=c_app, report_handled=True, report_response='')
        outline = child['proof_outline']
        s1c = S['S1'].replace('X', 'x').replace('Liouville inequality of (b)', 'Liouville inequality of Step 2')
        outline = insert_after(outline, 'This is the factor x′ = x in Step 2; otherwise the index is ≥ 1.', s1c,
                               'child outline')
        rows = cr['rows']
        for r in rows:
            if r.get('destination') is None or r['name'] in ('Filling.framePair_last_eq_zFormPair_mul', 'genIndex_algebraMap'):
                pass
        names = {r['name'] for r in rows}
        for n, d in (('Filling.framePair_last_eq_zFormPair_mul', 'theorem_library'),
                     ('genIndex_algebraMap', 'theorem_library'), ('latMiddleGram', 'definition_library')):
            if n not in names:
                rows.append(dict(name=n, destination=d) | ({'automatic': True} if d == 'definition_library' else {}))
        references = sorted({r['name'] for r in rows if r['destination'] in ('theorem_library', 'definition_library', 'bookkeeping')})
        c_plan = dict(statement=child['statement'], precise_statement=child['precise_statement'],
                      core_idea=child['core_idea'], proof_outline=outline, children=[], existing=[],
                      references=references, rows=rows, library=[])
        closing = dict(confirmed=dict(editor=c_editor, plan=c_plan),
                       reconstructed=None, alternative=None, fidelity=None,
                       report=dict(passed=True, sorries=0, errors=[], inherited=INHERITED))
        state = dict(stage='done', outcome='passed', inherited_pass=INHERITED, scheduler_started=True,
                     write_plan=c_plan, skeleton=cr['skeleton'], confirmed=copy.deepcopy(closing['confirmed']),
                     closing=closing, lean=0, sent={}, retries={}, sessions={}, translations={},
                     translation_errors=[], editor_errors=[],
                     split_apply=dict(time=NOW, from_unit=PARENT, from_sections='§3.1-3.3',
                                      appendix_from_parent={str(k): c_map[k] for k in sorted(child_keep)}))
        save(RUN, CHILD, state)
        write_paper(RUN, CHILD, c_editor)
        # ---- parent texts (editor in confirmed and closing; plan core idea, outline sentence S1, children, rows)
        child_entry = dict(name=TARGET, statement=child['statement'], precise_statement=child['precise_statement'],
                           role='(a) The link-pairing estimate: splits the link of γ against the link of γ′ and bounds '
                                'the transverse complement by the class gauge (test vectors, minor bound, lifting '
                                'lemma); Proposition 3.4 applies it to both orders of the pair.', importance=2)
        for holder in (ps['confirmed'], ps['closing']['confirmed']):
            e = holder['editor']
            e['paper'], e['appendix'] = p_paper, p_app
            e['correspondence'] = [c for c in e['correspondence']]
            p = holder['plan']
            p['core_idea'] = insert_after(p['core_idea'], 'The comparison is the link-pairing estimate',
                                          ' (its splitting of one link against another is proved in its own section)',
                                          'parent core')
            p['proof_outline'] = insert_after(p['proof_outline'],
                                              'This is the factor x′ = X in (b); otherwise the index is ≥ 1.',
                                              S['S1'], 'parent outline')
            if not any(c['name'] == TARGET for c in p['children']):
                p['children'].append(child_entry)
            for r in p['rows']:
                if r['name'] in (TARGET, MINOR):
                    r['destination'] = 'child_unit'
                    r['target'] = TARGET
            # editor-side relabel of appendix references in the correspondence (A.34 etc.)
            e['correspondence'] = [dict(c, human=relabel(c['human'], p_map)) for c in e['correspondence']]
        ps['split_apply'] = dict(time=NOW, child=CHILD, moved_sections='§3.1-3.3', appendix_removed=moved,
                                 appendix_renumber={str(k): v for k, v in p_map.items()},
                                 lean='parent Lean proof not redone; its reconstruction already re-proves the child '
                                      'material (rec_one_order etc.); the child target is now marked child_unit in '
                                      'the parent rows')
        save(RUN, PARENT, ps)
        write_paper(RUN, PARENT, ps['closing']['confirmed']['editor'])
        # ---- store (TR3 = tree store)
        db = sqlite3.connect(REPO / 'runs' / RUN / 'store.sqlite', timeout=600)
        import store as _s  # noqa
        prec = json.loads(db.execute('SELECT record FROM units WHERE id=?', (PARENT,)).fetchone()[0])
        pe, pp = ps['closing']['confirmed']['editor'], ps['closing']['confirmed']['plan']
        prec.update(core_idea=pp['core_idea'], proof_outline=pp['proof_outline'], children=pp['children'],
                    rows=pp['rows'], coverage=pp['rows'], paper_proof=pe['paper'],
                    used_units=sorted(set(prec.get('used_units') or []) | {CHILD}))
        db.execute('UPDATE units SET record=? WHERE id=?', (json.dumps(prec, ensure_ascii=False), PARENT))
        rec = dict(_s.FIELDS) | dict(module=TARGET, statement=child['statement'], parent_role=child_entry['role'],
                                    importance=2, precise_statement=child['precise_statement'],
                                    core_idea=child['core_idea'], proof_outline=outline, references=references,
                                    key_formulas=child['key_formulas'], paper_proof=c_paper, coverage=rows, rows=rows,
                                    author={k: c_editor[k] for k in ('statement', 'precise_statement', 'core_idea')},
                                    lean_report=dict(passed=True, inherited=INHERITED), theorems=[TARGET])
        db.execute('INSERT INTO units VALUES (?,?,?,?)', (CHILD, PARENT, 'passed', json.dumps(rec, ensure_ascii=False)))
        db.execute('INSERT INTO unit_names VALUES (?,?)', (TARGET, CHILD))
        db.execute('INSERT INTO edges VALUES (?,?,?)', (PARENT, CHILD, child_entry['role']))
        for k in sorted(set(range(1, len(app) + 1)) - parent_keep):
            db.execute('DELETE FROM appendix_results WHERE name=? AND unit=?', (app[k - 1]['name'], PARENT))
        for e in c_app:
            db.execute('INSERT OR REPLACE INTO appendix_results VALUES (?,?,?,?,?,?,?,?,?)',
                       (e['name'], CHILD, e['level'], int(bool(e.get('key'))), e['statement'], e.get('proof') or '',
                        e['reason'], 'unreviewed', NOW))
        db.commit()
        db.close()
    with open(LOG, 'a') as fh:
        fh.write(json.dumps(dict(run=RUN, unit=CHILD, note='item 1: new child unit (inherited pass)',
                                 child_appendix=sorted(child_keep), parent_removed=moved), ensure_ascii=False) + '\n')
    print('child appendix (old labels):', sorted(child_keep))
    print('parent removed:', moved)
    print('parent map:', p_map)


if __name__ == '__main__':
    sys.path.insert(0, str(REPO / 'py'))
    main()
