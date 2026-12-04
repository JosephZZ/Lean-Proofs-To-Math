"""Apply refine merges bottom-up until nothing is left to fold.

Each round takes the deepest parents that still have children proposed for merge, folds them (refine.py
apply-merge, 4 in parallel), then re-judges every rewritten parent that is itself proposed for merge
(its text changed, so the old judgment is stale) and recomputes the proposals.
usage: python3 -B lean_stage/refine_rollout.py [--jobs 4]
"""
import argparse, json, os, sqlite3, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'py'))
from rhconfig import cfg  # noqa: E402
HERE = Path(__file__).resolve().parent
RUNS = Path(cfg('RH_RUNS'))
TREE = os.environ.get('RH_REFINE_TREE', 'TR3')
OUT = Path(cfg('RH_WORK')) / 'lean_stage' / 'refine'


def refine(*args):
    r = subprocess.run([sys.executable, '-B', str(HERE / 'refine.py'), *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


def pending():
    rows = json.load(open(OUT / 'proposals.json'))
    db = sqlite3.connect(f'file:{RUNS / TREE / "store.sqlite"}?mode=ro', uri=True)
    par = {i: p for i, p in db.execute('SELECT id, parent FROM units')}
    status = {i: s for i, s in db.execute('SELECT id, status FROM units')}
    merges = {r['id'][5:] for r in rows if r['action'] == 'merge' and status.get(r['id'][5:]) not in ('merged', 'withdrawn')}
    return {par[u] for u in merges if par.get(u)}, merges


ap = argparse.ArgumentParser(); ap.add_argument('--jobs', type=int, default=4)
args = ap.parse_args()
while True:
    parents, merges = pending()
    if not parents:
        print('ROLLOUT_DONE', flush=True); break
    deepest = max(p.count('.') for p in parents)
    batch = sorted(p for p in parents if p.count('.') == deepest)
    print(f'== round: depth {deepest}: {batch}', flush=True)
    with ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda p: (p, *refine('apply-merge', p)), batch))
    for p, rc, out in results:
        print(p, 'rc', rc, out.splitlines()[-1] if out else '', flush=True)
    failed = [p for p, rc, _ in results if rc]
    rejudge = [p for p, rc, _ in results if not rc and p in merges]
    if rejudge:
        print('re-judging rewritten parents that were proposed for merge:', rejudge, flush=True)
        refine('judge', '--force', '--units', *rejudge)
        print(refine('propose')[1].splitlines()[-1], flush=True)
    if failed:
        print('STOP: failed parents', failed, flush=True); break
