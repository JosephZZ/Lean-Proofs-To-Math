"""Write new core ideas naming the propositions (Opus). Input work/todo_core.json {unit: {props:[{name,statement,kind}], steps:[...]}}.
Output work/core_<tag>/<unit>.json. Usage: gen_core.py TAG"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import RH_TMP, WORK  # machine paths: py/rhpaths.py
import json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, f'{WORK}/summarytest_nolemma')
import build_nl as B
TAG = sys.argv[1]
W = f'{WORK}/split_apply4/work/core_{TAG}'; os.makedirs(W, exist_ok=True)
TODO = json.load(open(f'{WORK}/split_apply4/work/todo_{TAG}.json'))
env = dict(os.environ); env.pop('ANTHROPIC_API_KEY', None); env['TMPDIR'] = str(RH_TMP); env['DISABLE_AUTOUPDATER'] = '1'
P = """You edit the one-to-two-sentence CORE IDEA of a proof unit in a large formalised proof, so that it NAMES the propositions listed below at the place where the proof uses them.
A reader of the core idea will also receive the precise statement of each listed proposition (by its bracketed Lean name), the unit's statement, its child units' statements and definitions, but NOT the proof outline, paper, or unnamed lemmas. An independent check found that a reader could not reconstruct the steps listed under STEPS FOUND MISSING from the old core idea.

Rules:
- For each proposition give a short human name (2-5 words, lower case except proper names, e.g. "near-lines step", "balance identity"). If KIND is "theorem of another unit", do not name it; just cite it by bracketed name.
- New core idea: a minimal, natural edit of the old one. Keep its route, notation and wording as far as possible; name each proposition where it is used, written as e.g. "the near-lines step (Proposition [Grading.HasNearLines.step])" and say in a few words what it supplies, so that the missing steps become recoverable{extra}.
- Sentence count: the new core idea must have at most {maxs} sentences (the old one has {olds}). Do not add new sentences; work the names into existing ones (semicolons and parentheses are fine, but keep it readable).
- Do not change any mathematical claim, statement, or notation beyond adding the names and what each proposition supplies. Do not invent facts not in the proposition statements or the old core idea / steps below.

Return ONE JSON object in a ```json block: {{"names": {{"<Lean name>": "<short name>", ...}}, "new_core_idea": "..."}}

UNIT STATEMENT (precise):
{st}

OLD CORE IDEA:
{core}

PROPOSITIONS TO NAME:
{props}

STEPS FOUND MISSING (from the check):
{steps}
"""
def nsent(t): return len(re.findall(r'[.!?](\s+[A-Z(\[]|$)', t))
def parse(t):
    for c in reversed(re.findall(r'```json\s*(.*?)```', t or '', re.S) or [t]):
        try: return json.loads(c)
        except Exception: pass
def job(u):
    out = f'{W}/{u}.json'
    if os.path.exists(out): return
    x = TODO[u]; pl = B.load(u)[1]; core = pl['core_idea']; olds = nsent(core); maxs = max(2, olds) if olds > 2 else 2
    props = '\n'.join(f"- [{p['name']}] KIND: {p['kind']}. Statement: {' '.join(p['statement'].split())}" for p in x['props'])
    steps = '\n'.join(f"- {s}" for s in x['steps'])
    prompt = P.format(st=pl['precise_statement'], core=core, props=props, steps=steps, maxs=maxs, olds=olds, extra=x.get('extra', ''))
    for a in range(3):
        r = subprocess.run(['claude', '-p', '--model', 'claude-opus-5-5', '--effort', 'high', '--tools', '', '--setting-sources', '', '--strict-mcp-config',
                            '--mcp-config', '{"mcpServers":{}}', '--output-format', 'json'], input=prompt, capture_output=True, text=True, env=env,
                           cwd=str(RH_TMP), timeout=1800)
        try: d = parse(json.loads(r.stdout)['result'])
        except Exception: d = None
        if d and d.get('new_core_idea') and nsent(d['new_core_idea']) <= maxs:
            json.dump(dict(unit=u, old=core, new=d['new_core_idea'], names=d.get('names', {}), olds=olds, news=nsent(d['new_core_idea'])), open(out, 'w'), ensure_ascii=False, indent=1)
            print('ok', u, flush=True); return
        prompt += f"\n\n(Previous attempt invalid: {('too many sentences: ' + str(nsent(d['new_core_idea']))) if d and d.get('new_core_idea') else 'no JSON'}. Retry.)"
    print('FAIL', u, flush=True)
with ThreadPoolExecutor(32) as ex: list(ex.map(job, list(TODO)))
