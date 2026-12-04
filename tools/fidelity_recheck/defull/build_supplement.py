"""Step 3a: write rh-work/longpaper/appendix_d_supplement.json from the verified entries.

{lean_name: {human_name, notation, text, first_unit, status, rounds, replaces_existing, was_appendix_d}}
first_unit: the existing Appendix D placement, else the first unit (paper order) whose correspondence table names the
object, else the first unit of an entry that uses it.
replaces_existing: an existing Appendix D entry whose text was revised after it failed the check.
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_inputs as BI  # noqa: E402

IN = json.loads((HERE / 'entries_in.json').read_text())
OUT = Path(f'{WORK}/longpaper/appendix_d_supplement.json')


def main():
    st = {p.stem: json.loads(p.read_text()) for p in (HERE / 'v_status').glob('*.json')}
    first = {n: e['first_unit'] for n, e in IN.items() if e['first_unit'] in BI.UPOS}
    # named only in units merged into their parents: the nearest final ancestor
    corr = BI.correspondence()
    for n in IN:
        if n in first:
            continue
        anc = []
        for u in corr.get(n, {}):
            v = u
            while v and v not in BI.UPOS:
                v = v.rsplit('.', 1)[0] if '.' in v else None
            if v:
                anc.append(v)
        if anc:
            first[n] = min(anc, key=lambda u: BI.UPOS[u])
    # entries without a placement: first unit of an entry that uses them (iterate: users may be unplaced too)
    users = {}
    for n, e in IN.items():
        for x in e['lower']:
            users.setdefault(x, []).append(n)
    # a new entry goes to the earliest unit where it, or an entry that uses it directly, is first named
    own = dict(first)
    for n in IN:
        if IN[n]['appendix_d'] and n in own:
            continue
        cands = [own[u] for u in users.get(n, []) if u in own and n in IN[u]['direct_lower']] + \
            ([own[n]] if n in own else [])
        if cands:
            first[n] = min(cands, key=lambda u: BI.UPOS[u])
    for _ in range(40):   # still unplaced: the first unit of any user
        changed = False
        for n in IN:
            if n not in first:
                cands = [first[u] for u in users.get(n, []) if u in first]
                if cands:
                    first[n] = min(cands, key=lambda u: BI.UPOS[u])
                    changed = True
        if not changed:
            break
    out, missing = {}, []
    for n, e in IN.items():
        s = st.get(n)
        if not s:
            missing.append(n)
            continue
        revised = any(r['round'] > 0 for r in s['rounds']) or str(s.get('source', '')).startswith('revision')
        label = 'passed_direct' if len(s['rounds']) == 1 else 'passed_after_prose_fix'
        kind = None
        f = HERE / 'f_status' / f'{n}.json'
        if s['status'] != 'passed' and f.exists():      # certified by fix_all.py
            fs = json.loads(f.read_text())
            s = dict(s, text=fs['text'], human_name=fs.get('human_name') or s.get('human_name'),
                     notation=fs.get('notation') or s.get('notation'))
            revised = revised or fs['revised']
            label, kind = fs['label'], fs.get('kind')
            if fs['label'] in ('passed_direct', 'passed_iso') and revised and not fs['revised']:
                label = 'passed_after_prose_fix'
        elif s['status'] != 'passed':
            label = 'uncertified'
        out[n] = dict(human_name=s.get('human_name') or (e['appendix_d'] or {}).get('human') or n,
                      notation=s.get('notation') or '', text=' '.join(s['text'].split()), first_unit=first.get(n),
                      status=label, certification=kind, first_status=s['status'], rounds=len(s['rounds']),
                      was_appendix_d=bool(e['appendix_d']), replaces_existing=bool(e['appendix_d']) and revised)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print('supplement', len(out), 'without status', len(missing), 'unplaced', sum(1 for v in out.values() if not v['first_unit']),
          'replaces existing', sum(v['replaces_existing'] for v in out.values()))


if __name__ == '__main__':
    main()
