"""Items 2 and 3 (except the U0.4.1.1.1.5 outline sentence, applied with the split): normalized-frame naming and
the inserted sentences. Idempotent: an anchor that already carries its insertion is skipped."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, sqlite3, sys
sys.path.insert(0, f'{WORK}/split_apply')
from apply_lib import REPO, edit_unit, insert_after, locked, LOG

S = json.load(open(f'{WORK}/split_apply/sentences.json'))


def ins(field, anchor, new):
    def f(d):
        if new in d[field]:
            return
        d[field] = insert_after(d[field], anchor, new, field)
    return f


def chain(*fs):
    def f(d):
        for g in fs:
            g(d)
    return f


# --- item 2: U0.5.2.1.1.1.1.1 Lemma 1 (normalized frame), plus contested sentence S8 in the core idea
U = 'U0.5.2.1.1.1.1.1'
edit_unit('TR3', U, plan_fn=chain(
    ins('core_idea', 'are Weil translates of the product datum v ⊠ v₁', S['lemma1_core']),
    ins('core_idea', 'on every slice with proportionality factor λ(v₁).', ' ' + S['S8'])),
    note='item 2 Lemma 1 core-idea phrase; item 3 S8 (contested) core idea')


def name_lemma(e):
    if '**Lemma 1** (normalized frame).' not in e['paper']:
        assert e['paper'].count('**Lemma 1.**') == 1
        e['paper'] = e['paper'].replace('**Lemma 1.**', '**Lemma 1** (normalized frame).', 1)
    anchor = 'Sl_D(Φ; x) = τ(z(x), x) for every x ∈ 𝕄.'
    if S['lemma1_step4'] not in e['paper']:
        e['paper'] = insert_after(e['paper'], anchor, ' ' + S['lemma1_step4'], 'paper')


edit_unit('TR3', U, editor_fn=name_lemma, note='item 2: paper Steps 1 and 4 named Lemma 1 (normalized frame)')

# --- item 3
edit_unit('TR2', 'U0.4.1.1.1', plan_fn=ins(
    'core_idea', 'each link block unfolds on the open cell into coset amplitudes.', ' ' + S['S7']),
    note='S7 (contested C1) core idea')
edit_unit('TR2', 'U0.4.1.1.1', plan_fn=ins(
    'proof_outline', 'by Step 5 (the masses), and by integrality off T.', ' ' + S['S3']), note='S3 (C4) outline Step 6')


def sieve_child(p):
    c = next(x for x in p['children'] if x['name'] == 'Filling.IsFillingLevel.exists_finite_sieveSystem')
    if S['S2'] not in c['precise_statement']:
        c['precise_statement'] = c['precise_statement'].rstrip() + ' ' + S['S2']


edit_unit('TR2', 'U0.4.1.1.1', plan_fn=sieve_child, note='S2 (C3) sieve-system child statement')
edit_unit('TR3', 'U0.5.2.1', plan_fn=ins(
    'core_idea', 'into pairings against descents along the opposite-side edges', ' ' + S['S6']), note='S6 (C2) core idea')

# definition entries: a new version (status draft) appended in both stores
for name, key, unit in (('IsRow', 'S4', 'U0.5.1.3'), ('IsPrimeTriangle', 'S5', 'U0.5.1.3.2')):
    for run in ('TR2', 'TR3'):
        with locked(run):
            db = sqlite3.connect(REPO / 'runs' / run / 'store.sqlite', timeout=600)
            v, text = db.execute('SELECT version,text FROM definitions WHERE name=? ORDER BY version DESC LIMIT 1',
                                 (name,)).fetchone()
            if S[key] not in text:
                db.execute('INSERT INTO definitions VALUES (?,?,?,?,?)',
                           (name, v + 1, unit, 'draft', text.rstrip() + ' ' + S[key]))
                db.commit()
                with open(LOG, 'a') as fh:
                    fh.write(json.dumps(dict(run=run, definition=name, version=v + 1, note=key)) + '\n')
            db.close()
print('done')
