"""No-lemma condition: copy of s5/run_s3.py (same models, efforts, procedure); only prompts/material differ. Concurrency raised."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import RH_TMP, WORK  # machine paths: py/rhpaths.py
"""Stage-3 receiver check, simplified procedure (METHOD.md 3.2.3): receiver (Sonnet) -> judge (Opus);
for each summary gap: two judges (Opus + Sonnet) locate + classify -> one decider (Opus) with Lean size.
<=6 claude processes (one unit per worker, stages sequential). Read-only on runs; outputs only under s3/."""
import json, os, re, subprocess, sys, traceback
from concurrent.futures import ThreadPoolExecutor
OUT = os.environ.get('NL_OUT', f'{WORK}/summarytest_nolemma')
sys.path.insert(0, f'{WORK}/summarytest_nolemma')
sys.path.insert(0, OUT); sys.path.insert(0, f'{WORK}/summarytest')
env = dict(os.environ); env.pop('ANTHROPIC_API_KEY', None); env['TMPDIR'] = str(RH_TMP); env['DISABLE_AUTOUPDATER'] = '1'
M = {'sonnet': 'claude-sonnet-5-5', 'opus': 'claude-opus-5-5'}
def parse(t):
    m = re.findall(r'```json\s*(.*?)```', t or '', re.S)
    for c in reversed(m or [t]):
        try: return json.loads(c)
        except Exception: pass
    return None
def call(tag, model, effort, prompt):
    raw = f'{OUT}/raw/{tag}.json'
    if os.path.exists(raw):
        d = json.load(open(raw))
        if not d.get('is_error') and parse(d.get('result', '')) is not None: return d
    open(f'{OUT}/prompts/{tag}.prompt.md', 'w').write(prompt)
    for attempt in range(3):
        try:
            r = subprocess.run(['claude', '-p', '--model', M[model], '--effort', effort, '--tools', '', '--setting-sources', '',
                '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}', '--output-format', 'json'],
                input=prompt, capture_output=True, text=True, timeout=3600, env=env, cwd=str(RH_TMP))
            try: d = json.loads(r.stdout)
            except Exception: d = {'is_error': True, 'result': r.stdout[-2000:], 'stderr': r.stderr[-2000:]}
        except subprocess.TimeoutExpired: d = {'is_error': True, 'result': 'timeout'}
        json.dump(d, open(raw, 'w'), indent=1)
        if not d.get('is_error') and parse(d.get('result', '')) is not None: return d
        print('retry', tag, attempt, str(d.get('result'))[:200], flush=True)
    return d
P = lambda d: parse(d.get('result', '')) or {}
_thick = None
import threading; _TL = threading.Lock()
def thickness(u, names):
    global _thick
    with _TL:
        try:
            if _thick is None:
                import thick, build_nl as build_s3, sqlite3
                thick.g.update(build_s3.g)
                thick.db = sqlite3.connect(f'file:{thick.MAP}/index.sqlite?mode=ro', uri=True, check_same_thread=False)
                _thick = thick
            if not names:
                T, _, dest = _thick.unit_info(u)
                layer = [T] + [n for n, d in dest.items() if d == 'shell']
                own = sum(_thick.OWN.get(_thick.rid(n), 0) for n in layer)
                return {'note': "no separate declaration named: the step lives inside the unit's own proof layer",
                        'original_theorem': T, 'own_layer_lines': own, 'own_layer_decls': len(layer)}
            ok = []
            for n in names:
                try: _thick.rid(n); ok.append(n)
                except KeyError: pass
            if not ok: return {'error': 'no names found in map', 'names': names}
            m = _thick.measure(u, ok)
            return {k: m[k] for k in ('decls', 'destination', 'excl_region_lines', 'excl_region_decls', 'excl_offchain_lines', 'excl_total_lines',
                                      'x_own_lines', 'parent_region_lines', 'own_layer_lines', 'child_units_under_X', 'interface_users')}
        except Exception as e:
            return {'error': repr(e)[:300], 'names': names}
CLS = open(OUT + '/prompt_classify.md').read(); DEC = open(OUT + '/prompt_decide.md').read()
def unit(u):
    try:
        rec = P(call(f'{u}.receiver', 'sonnet', 'medium', open(f'{OUT}/prompts/{u}.receiver.md').read()))
        jp = open(f'{OUT}/prompts/{u}.judge.head.md').read() + '\n\n# RECEIVER OUTPUT (skeleton + unfilled steps)\n\n```json\n' + json.dumps(rec, ensure_ascii=False, indent=1) + '\n```\n'
        j = P(call(f'{u}.judge', 'opus', 'high', jp))
        mat = open(f'{OUT}/prompts/{u}.material.md').read()
        gaps = [m for m in j.get('missing_substantive') or [] if m.get('cause') == 'summary_gap']
        dec = []
        for i, m in enumerate(gaps, 1):
            step = json.dumps(m, ensure_ascii=False, indent=1)
            cp = (CLS + '\n\n' + mat + '\n\n# RECEIVER\'S UNFILLED STEPS\n\n```json\n' + json.dumps(rec.get('unfilled', []), ensure_ascii=False, indent=1)
                  + '\n```\n\n# STEP THE SUMMARY LACKS (from the comparison judge)\n\n```json\n' + step + '\n```\n')
            a = P(call(f'{u}.G{i}.cls_opus', 'opus', 'high', cp)); b = P(call(f'{u}.G{i}.cls_sonnet', 'sonnet', 'high', cp))
            names = list(dict.fromkeys((a.get('decls') or []) + (b.get('decls') or [])))
            th = thickness(u, names)
            dp = (DEC + '\n\n' + mat + '\n\n# STEP THE SUMMARY LACKS (from the comparison judge)\n\n```json\n' + step + '\n```\n\n# JUDGE 1 (Opus)\n\n```json\n'
                  + json.dumps(a, ensure_ascii=False, indent=1) + '\n```\n\n# JUDGE 2 (Sonnet)\n\n```json\n' + json.dumps(b, ensure_ascii=False, indent=1)
                  + '\n```\n\n# LEAN SIZE (program, for the union of the judges\' declarations)\n\n```json\n' + json.dumps(th, ensure_ascii=False, indent=1) + '\n```\n')
            d = P(call(f'{u}.G{i}.decide', 'opus', 'high', dp))
            dec.append(dict(gap=f'G{i}', step=m, judge_opus=a, judge_sonnet=b, lean_size=th, decision=d))
        res = dict(unit=u, receiver=rec, judge=j, gaps=dec)
        json.dump(res, open(f'{OUT}/raw/{u}.result.json', 'w'), ensure_ascii=False, indent=1)
        print('DONE', u, j.get('verdict'), len(gaps), flush=True)
    except Exception:
        print('FAIL', u, traceback.format_exc(), flush=True)
if __name__ == '__main__':
    todo = [m['unit'] for m in json.load(open(OUT + '/units.json'))['todo']]
    if len(sys.argv) > 1: todo = [u for u in todo if u in sys.argv[1:]]
    with ThreadPoolExecutor(int(os.environ.get('NW', '32'))) as ex: list(ex.map(unit, todo))
    print('ALL DONE', flush=True)
