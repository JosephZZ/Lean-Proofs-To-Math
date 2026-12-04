"""Apply the drafted edits to the materials (scoped: per unit; edits of a cited entry are applied to that whole entry
wherever the identical entry occurs), then rerun receiver (medium) + judge (high) on the given units.
  apply_run.py ROUND [units...]     materials from mat/<round-1> (round 1: nodefs_test/out_all), fixes from fix<round>/"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, re, sys, shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, f'{WORK}/journal_pilot')
import pilot as P  # noqa
W = WORK; H = W / 'nodefs_fix'; BASE = W / 'nodefs_test' / 'out_all'
ROUND = int(sys.argv[1])
PREV = BASE if ROUND == 1 else H / 'mat' / f'r{ROUND - 1}'
CUR = H / 'mat' / f'r{ROUND}'; CUR.mkdir(parents=True, exist_ok=True)
FIX = H / ('fix' if ROUND == 1 else f'fix{ROUND}')
ALL = sorted(p.name[:-len('.receiver.prompt.md')] for p in BASE.glob('*.receiver.prompt.md'))

def block(t):
    return t[t.index('## Statement'):].rstrip()

def entry_of(blk, name):
    """Full text of the cited entry '- [name] ...' (up to the next entry or end)."""
    m = re.search(r'(?ms)^- \[' + re.escape(name.strip('[]')) + r'\].*?(?=^- \[|\Z)', blk)
    return m.group(0).rstrip('\n') if m else None

mats = {u: block((PREV / f'{u}.receiver.prompt.md').read_text()) for u in ALL}
new = dict(mats)
log = json.loads((H / 'changes.json').read_text()) if (H / 'changes.json').is_file() else []
entry_edits = {}   # old entry text -> new entry text
for f in sorted(FIX.glob('U*.json')):
    if '.prompt' in f.name or '.err' in f.name:
        continue
    u = f.stem; o = json.loads(f.read_text())
    for e in o['edits']:
        rec = dict(round=ROUND, unit=u, gaps=e.get('gaps'), fix_type=e['type'], where=e['section'], entry=e.get('entry'),
                   old=e.get('old'), new=e['new'], lean_evidence=e.get('lean_evidence'))
        if e['section'] == 'cited_add':
            b = new[u]
            if e['new'].strip() in b:
                rec['status'] = 'already present'
            else:
                k = b.find('\n## ', b.index('## Child units'))
                ins = '\n' + e['new'].strip()
                new[u] = (b + ins) if k < 0 else (b[:k] + ins + b[k:])
                rec['status'] = 'added'
        elif e['section'] == 'cited_edit':
            ent = entry_of(mats[u], e['entry']) or next((x for x in [entry_of(mats[u], n) for n in re.findall(r'\[([^\]]+)\]', mats[u])] if x and e['old'] in x), None)
            assert ent and e['old'] in ent, (u, e['entry'])
            ne = ent.replace(e['old'], e['new'], 1)
            if ent in entry_edits and entry_edits[ent] != ne:
                ne = entry_edits[ent].replace(e['old'], e['new'], 1) if e['old'] in entry_edits[ent] else entry_edits[ent]
                rec['status'] = 'merged with another unit edit of the same entry'
            entry_edits[ent] = ne
            rec.update(entry_old=ent, entry_new=ne)
        else:   # core / unit_precise: within this unit only
            assert new[u].count(e['old']) == 1, (u, e['old'][:60])
            new[u] = new[u].replace(e['old'], e['new'], 1)
            rec['status'] = 'applied'
        log.append(rec)
# cited-entry edits: everywhere the identical entry occurs
for old, ne in entry_edits.items():
    hits = [u for u in ALL if old in new[u]]
    for u in hits:
        new[u] = new[u].replace(old, ne)
    for r in log:
        if r.get('entry_old') == old and r['round'] == ROUND:
            r['applied_in'] = hits
for u in ALL:
    for kind in ('receiver', 'judge'):
        t = (PREV / f'{u}.{kind}.prompt.md').read_text()
        if kind == 'judge' and '# RECEIVER OUTPUT (skeleton + unfilled steps)' in t:
            t = t[:t.index('# RECEIVER OUTPUT (skeleton + unfilled steps)')]
        b = mats[u]
        assert t.count(b) == 1, (u, kind)
        (CUR / f'{u}.{kind}.prompt.md').write_text(t.replace(b, new[u]))
(H / 'changes.json').write_text(json.dumps(log, ensure_ascii=False, indent=1))
changed = [u for u in ALL if new[u] != mats[u]]
print('changed materials', len(changed), flush=True)

def run(u):
    OUT = H / f'r{ROUND}'
    rp = (CUR / f'{u}.receiver.prompt.md').read_text()
    rec = P.codex(OUT / f'{u}.receiver.json', rp,
                  lambda o: isinstance(o.get('skeleton'), str) and o['skeleton'].strip() and isinstance(o.get('unfilled'), list), 'medium')
    jp = (CUR / f'{u}.judge.prompt.md').read_text() + '# RECEIVER OUTPUT (skeleton + unfilled steps)\n\n```json\n' + json.dumps(rec, ensure_ascii=False, indent=1) + '\n```\n'
    gr = P.codex(OUT / f'{u}.judge.json', jp,
                 lambda o: o.get('verdict') in ('sufficient', 'partial', 'insufficient') and isinstance(o.get('missing_substantive'), list), 'high')
    print(u, gr['verdict'], flush=True)
    return dict(unit=u, verdict=gr['verdict'], missing=gr['missing_substantive'])

units = sys.argv[2:]
if units == ['changed']:
    units = changed
RUN_ONLY = '--no-apply' in sys.argv
prev = {r['unit']: r for r in json.loads((W / 'nodefs_test' / 'summary_all.json').read_text())}
if ROUND > 1:
    for k in range(1, ROUND):
        f = H / f'summary_r{k}.json'
        if f.is_file():
            prev.update({r['unit']: r for r in json.loads(f.read_text())})
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(run, units))
(H / f'summary_r{ROUND}.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
prev.update({r['unit']: r for r in res})
from collections import Counter
print('overall', Counter(r['verdict'] for r in prev.values()), flush=True)
