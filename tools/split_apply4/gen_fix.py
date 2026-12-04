"""Later rounds: revise the (current, overlay-applied) core idea of units still not sufficient. The editor sees the real proof
outline, the missing steps (judge + decider fix) and the unit's appendix entries the judge pointed to; it may name a substantive
appendix lemma as a proposition (promotion) or sharpen the core idea. Output work/core_<tag>/<u>.json + work/promote_<tag>.json.
Usage: gen_fix.py TAG ROUNDDIR"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import RH_TMP, WORK  # machine paths: py/rhpaths.py
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, f'{WORK}/summarytest_nolemma')
import build_nl as B
TAG, RD = sys.argv[1], sys.argv[2]
W = f'{WORK}/split_apply4/work/core_{TAG}'; os.makedirs(W, exist_ok=True)
S = json.load(open(f'{RD}/summary.json'))
env = dict(os.environ); env.pop('ANTHROPIC_API_KEY', None); env['TMPDIR'] = str(RH_TMP); env['DISABLE_AUTOUPDATER'] = '1'
P = """You are the author of a proof unit in a large formalised proof and revise its CORE IDEA (the short summary of the proof).
A reader receives ONLY: the statement, the precise statement, the core idea, the precise statements of child units and of NAMED results the unit cites (other units' theorems and named propositions), and definitions. The reader does NOT get the proof outline, the paper, or the unit's unnamed lemmas (the appendix lemmas listed below, unless you name one as a proposition). An independent check found the reader could not reconstruct the steps under STEPS FOUND MISSING.

Fix this with a minimal, natural edit of the CURRENT core idea:
- If a missing step is exactly one of the unit's APPENDIX LEMMAS below that is marked PROMOTABLE (the check judged it a substantive lemma), you may promote it to a named proposition: give it a short human name (2-5 words) and name it in the core idea as e.g. "the balance identity (Proposition [Lean.name])", saying in a few words what it supplies; the reader will then get its precise statement. Promote only what is needed.
- Otherwise sharpen the core idea: state the missing construction, choice, intermediate claim or mechanism precisely and briefly at the place it is used (take it from the proof outline; do not invent).
- Keep the route, notation and existing wording as far as possible. Do not change any mathematical claim.
- Sentence count: at most {maxs} sentences (the current one has {olds}); work additions into existing sentences (semicolons/parentheses allowed) but keep it readable.

Return ONE JSON object in a ```json block: {{"promote": {{"<Lean name>": "<short name>", ...}}, "new_core_idea": "..."}}  ("promote" may be empty; only names marked PROMOTABLE). Lemmas not marked PROMOTABLE (routine lemmas, cited literature results) must not be promoted: put the needed content (statement or mechanism) into the core idea instead, briefly.

STATEMENT (precise):
{st}

CURRENT CORE IDEA:
{core}

STEPS FOUND MISSING (judge; decider's suggested fix where available):
{steps}

APPENDIX LEMMAS the check pointed to (level 1 = routine lemma, 0 = cited result, 2 = already a named proposition, shown to the reader):
{lemmas}

REAL PROOF OUTLINE (not shown to the reader):
{outline}
"""
def nsent(t): return len(re.findall(r'[.!?](\s+[A-Z(\[]|$)', t))
def parse(t):
    for c in reversed(re.findall(r'```json\s*(.*?)```', t or '', re.S) or [t]):
        try: return json.loads(c)
        except Exception: pass
todo = [u for u, v in S.items() if v['verdict'] != 'sufficient']
if len(sys.argv) > 3: todo = [u for u in todo if u in sys.argv[3:]]
PR = {}
def job(u):
    out = f'{W}/{u}.json'
    if os.path.exists(out): return
    pl, app = B.load(u)[1], B.load(u)[2]; core = pl['core_idea']; olds = nsent(core); maxs = max(2, olds)
    appd = {a['name']: a for a in app}
    steps, lem, prom = [], {}, set()
    for m in S[u]['missing']:
        steps.append(f"- {m['step']} (cause: {m['cause']}; why: {m.get('why')})" + (f"\n  Decider fix: {m['fix']}" if m.get('fix') else ''))
        for n in appd:
            if m.get('lemma') and re.search(r'(?<![\w.])' + re.escape(n) + r'(?![\w.])', m['lemma']):
                lem[n] = appd[n]
                if m.get('kind') == 'substantive' and appd[n]['level'] >= 1: prom.add(n)
    LEV = B.global_level()
    lemmas = '\n'.join(f"- [{n}] level {LEV.get(n, a['level'])}{' PROMOTABLE' if n in prom and LEV.get(n, 0) < 2 else ''}: {' '.join(a['statement'].split())}" for n, a in lem.items()) or '(none)'
    prompt = P.format(st=pl['precise_statement'], core=core, steps='\n'.join(steps), lemmas=lemmas, outline=pl['proof_outline'], maxs=maxs, olds=olds)
    for a in range(3):
        r = subprocess.run(['claude', '-p', '--model', 'claude-opus-5-5', '--effort', 'high', '--tools', '', '--setting-sources', '', '--strict-mcp-config',
                            '--mcp-config', '{"mcpServers":{}}', '--output-format', 'json'], input=prompt, capture_output=True, text=True, env=env,
                           cwd=str(RH_TMP), timeout=1800)
        try: d = parse(json.loads(r.stdout)['result'])
        except Exception: d = None
        if d and d.get('new_core_idea') and nsent(d['new_core_idea']) <= maxs:
            pr = {k.strip().strip('[]'): v for k, v in (d.get('promote') or {}).items() if k.strip().strip('[]') in prom}
            json.dump(dict(unit=u, old=core, new=d['new_core_idea'], names=pr, promote=list(pr), olds=olds, news=nsent(d['new_core_idea'])),
                      open(out, 'w'), ensure_ascii=False, indent=1)
            print('ok', u, list(pr), flush=True); return
        prompt += f"\n\n(Previous attempt invalid: {('too many sentences: ' + str(nsent(d['new_core_idea']))) if d and d.get('new_core_idea') else 'no JSON'}. Retry.)"
    print('FAIL', u, flush=True)
with ThreadPoolExecutor(32) as ex: list(ex.map(job, todo))
import glob
pr = {}
for f in glob.glob(f'{W}/*.json'):
    d = json.load(open(f))
    for n in d.get('promote') or []:
        if B.global_level().get(n, 0) < 2: pr.setdefault(n, []).append(d['unit'])
json.dump(pr, open(f'{WORK}/split_apply4/work/promote_{TAG}.json', 'w'), indent=1)
print('promote', pr)
