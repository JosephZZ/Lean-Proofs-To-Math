"""Re-score not-proved results whose final prover file was rejected only because `#print axioms` printed
Classical.choice as `choice` (harness bug, fixed 2026-12-02 with pp.fullNames). Usage: rescore.py <results dir>..."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
args = sys.argv[1:]
sys.argv = sys.argv[:1]
import recheck as R  # noqa: E402

ITEMS = {i['id']: i for i in json.loads((HERE / 'items.json').read_text())}


def orig_id(rid):
    if rid.startswith('FIX__'):
        return rid[5:].rsplit('.r', 1)[0]
    if rid.startswith('RERUN__'):
        return rid[7:]
    return rid


def one(p):
    r = json.loads(p.read_text())
    if r.get('proved') or 'error' in r:
        return None
    base = p.parent.parent
    f = base / 'lean' / r['id'] / 'fidelity_final.lean'
    if not f.exists():
        return (r['id'], 'no final file')
    d = dict(ITEMS[orig_id(r['id'])], id=r['id'], english=r['english'])
    R.HERE = base
    it = R.Item(d)
    it.fid = R.fidelity_skeleton(r['attempts'][-1]['translation'], it.skel)
    res = it.check_fidelity(f.read_text(), final=True)
    if res['proved']:
        r['proved'], r['by'] = True, 'prover'
        r['rescored'] = ('accepted after the axiom-name fix (Classical.choice was printed as choice); axioms '
                         + ', '.join(res['axioms']))
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1))
    return (r['id'], 'NOW PROVED' if res['proved'] else 'still not proved: ' + '; '.join(res['errors'])[:150])


paths = [p for d in args for p in sorted(Path(d).resolve().glob('*.json'))]
with ThreadPoolExecutor(1) as pool:  # R.HERE is a module global: one directory at a time
    for x in pool.map(one, paths):
        if x:
            print(*x, flush=True)
