"""Re-run the Lean statement-equivalence (fidelity) check on the precise statements corrected on 2026-12-01.

For each corrected statement (unit theorem / appendix proposition / inline child):
  1. back-translation: gpt-6.2-sol (local Codex CLI, read-only, resumable session) translates the corrected English
     statement into one closed Lean Prop. It gets the English statement, the lean_context (scope commands), and the
     Lean statements / sources of the project objects in the target's type (definitions only, no theorems). It can
     navigate (stmt / def / find / mathlib / check), but never the target or its helpers. It is told to translate
     what the English says, without repairing it.
  2. fidelity file = the original pipeline's trusted prefix (`(translation) ↔ v2_original_type`), automatic tactic
     first (`first | rfl | (simp; done) | (constructor <;> intro h <;> assumption)`).
  3. if that fails: the Lean prover (gpt-6.2-sol, resumable session, check/stmt/def/find/mathlib) proves the
     equivalence, changing only the proof of v2_fidelity. Accepted only if the file compiles with no error, no
     sorry and standard axioms.
  4. if still not proved: a classifier (sees English, translation, original Lean statement, prover notes) says whether
     the translation or the published English is at fault (clause). A translation fault gets one more translation
     round with English-only feedback, then steps 2-3 again.
Outputs: results/<id>.json, sessions/, lean/<id>/ (every compiled file), REPORT.md (via report.py).
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import LEAN_BIN_DIR, LEAN_PROJECT, REPO, RH_CODEX_BIN, path_with  # machine paths: py/rhpaths.py
import argparse
import ast
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
W = HERE.parent
PROJECT = LEAN_PROJECT
LEANBIN = LEAN_BIN_DIR   # Lean toolchain bin prepended to PATH (None: PATH as is)
BIN = RH_CODEX_BIN
MODEL = 'gpt-6.2-sol'
FEATURES = ('shell_tool', 'unified_exec', 'apps', 'plugins', 'remote_plugin', 'multi_agent', 'view_image', 'goals', 'memories')
CORR = W / 'split_apply10' / 'corrections'
sys.path.insert(0, str(REPO / 'py'))
from lean_syntax import IDENT, mask  # noqa: E402
import lean_patch  # noqa: E402

COMPILE = threading.Semaphore(4)
STD_AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}

# ---------------------------------------------------------------- trusted pieces copied from the original pipeline
_src = (REPO / 'py' / 'lean_verify.py').read_text()
_tree = ast.parse(_src)
_ns = {'re': re, 'json': json, 'mask': mask, 'IDENT': IDENT}


def _grab(name):
    node = next(n for n in _tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module([node], []), 'lean_verify.py', 'exec'), _ns)
    return _ns[name]


fidelity_skeleton = _grab('fidelity_skeleton')
fidelity_candidate = _grab('fidelity_candidate')
_ns['FIDELITY_THEOREM'] = re.compile(r'(?m)^theorem\s+_root_\.v2_fidelity\b')


def _lean_name(name):
    parts = re.findall(r'«[^»\r\n]*»|[^.«»\r\n]+', name)
    return '_root_.' + '.'.join(p if p.startswith('«') else f'«{p}»' for p in parts)


_ns['lean_name'] = _lean_name
_ns['source_lines'] = lambda file: (PROJECT / 'src' / file).read_bytes().decode().split('\n')
_ns['original_name'] = lambda source, theorem: theorem
_skeleton = _grab('skeleton')


class _Src:
    def __init__(self, file, line):
        self.file, self.span = file, (line - 1, 0, line - 1, 0)
        self.signature = 'theorem placeholder : True :='


def skeleton_for(name, file, line):
    """The original pipeline's skeleton (scope commands up to the declaration) for a declaration at file:line."""
    return _skeleton(_Src(file, line), name)


BACK = re.search(r"BACK = \((.*?)\)\nGAP_PREFIX", (REPO / 'py' / 'model_client.py').read_text(), re.S)[1]
BACK = ast.literal_eval('(' + BACK + ')')
FIDELITY_TASK = ast.literal_eval(re.search(r'FIDELITY_TASK = (\(.*?\))\n', (REPO / 'py' / 'pipeline.py').read_text(), re.S)[1])

BACK_EXTRA = (
    '\nThis is an audit of the published human statement. Translate exactly what the human statement says: its '
    'hypotheses, quantifiers, ranges and conclusion as written. Do not add, drop, strengthen or weaken anything to make '
    'it fit what you believe the Lean development proves; if the statement looks incomplete or wrong, translate it as '
    'written and say so in notes. You have no tools: no shell, no files. Every reply is exactly one JSON object: either '
    '{"nav": [["command", "argument", ...], ...]} (several commands may be batched; the runner answers in this session) '
    'or the final {"proposition": string, "notes": [strings]}. Commands: stmt NAME... (Lean signature by #check), '
    'def NAME (source of a project definition), find SUBSTRING (project declaration names containing it), '
    'mathlib NAME... (signature of a Mathlib or other declaration), check PROPOSITION (elaborates the candidate alone '
    'in lean_context and returns the errors). The theorem being translated and its helpers are refused. Check your '
    'proposition before answering.')

PROVER = (
    '# Role: Lean prover for one statement-equivalence (fidelity) file\n\n' + FIDELITY_TASK + '\n\n'
    'You have no tools: no shell, no files. Every reply is exactly one JSON object: either {"nav": [[...], ...]} or the '
    'final {"fidelity": string (the whole file), "equivalent": bool, "proposals": [strings]}. Commands: check FILE (the '
    'whole fidelity file as one argument; returns Lean errors and goals; the runner keeps the trusted prefix), '
    'stmt NAME..., def NAME, find SUBSTRING, mathlib NAME.... Forbidden in the proof: sorry, admit, native_decide, '
    'axioms, set_option, run_tac/elab/macro. If after honest effort the two sides are not equivalent (one is strictly '
    'stronger, a hypothesis or quantifier differs), return equivalent=false, leave `sorry` in the proof, and state in '
    'proposals exactly which clause differs and in which direction.')

CLASSIFY = (
    '# Role: auditor of a failed statement-equivalence check\n\n'
    'A published human-language precise statement was translated into Lean by an independent translator (who never saw '
    'the original Lean statement), and a prover could not prove the translation equivalent to the original Lean '
    'statement. Decide why.\n'
    '- translation_error: the human statement, read carefully, does match the Lean statement, but the translation '
    'deviates from the human statement.\n'
    '- prose_mismatch: the human statement itself says something different from the Lean statement (missing or extra '
    'hypothesis, wrong range, quantifier, constant, conclusion). Quote the clause of the human statement and the Lean '
    'side.\n- both / unclear.\n'
    'Also write feedback_for_translator: for translation_error only, a description of the mistranslated clause that '
    'refers ONLY to the human statement (never to the Lean statement), else "".\n\n'
    'Return one JSON object in a ```json fenced block: {"class": "translation_error"|"prose_mismatch"|"both"|"unclear", '
    '"clause": string, "lean_side": string, "explanation": string, "feedback_for_translator": string}')


# ---------------------------------------------------------------- index of project declarations
INDEX = {}
with open(W / 'product' / 'index.tsv') as fh:
    for row in csv.DictReader(fh, delimiter='\t'):
        INDEX.setdefault(row['declaration'], row)
NAMES = sorted(INDEX)


def module_of(name):
    row = INDEX.get(name)
    if not row or not row['original_file'].endswith('.lean'):
        return None
    return row['original_file'][:-5].replace('/', '.')


def forbidden(target):
    return {target, target + '_rec'}


def is_forbidden(name, names):
    name = (name or '').split('@')[0].removeprefix('_root_.')
    if name.startswith('_private.'):
        name = re.sub(r'^_private\.(?:[^.]+\.)*?0\.', '', name)
    return any(name == t or name.startswith(t + '.') or name == t + '_rec' or name.startswith(t + '._') for t in names)


def def_source(name, limit=6000):
    row = INDEX.get(name)
    if not row:
        return None
    lines = (PROJECT / 'src' / row['original_file']).read_text().split('\n')
    start = int(row['original_line']) - 1
    code = '\n'.join(lines[start:start + 400])
    segs = lean_patch.segments(code)
    text = code[:segs[0][1]] if segs else code
    return text[:limit]


# ---------------------------------------------------------------- Lean
def compile_lean(path, timeout=900):
    with COMPILE:
        env = dict(os.environ, PATH=path_with(LEANBIN), TMPDIR=str(path.parent))
        try:
            r = subprocess.run(['lake', 'env', 'lean', '--json', '--tstack=400000', str(path)], cwd=PROJECT, env=env,
                               text=True, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return [dict(severity='error', data=f'Lean timeout after {timeout}s')], 1
    msgs = []
    for line in r.stdout.splitlines():
        try:
            msgs.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    if r.returncode and not any(m.get('severity') == 'error' for m in msgs):
        msgs.append(dict(severity='error', data=(r.stderr or r.stdout)[-3000:] or f'exit {r.returncode}'))
    return msgs, r.returncode


def errors_of(msgs):
    return [m.get('data', '') for m in msgs if m.get('severity') == 'error']


class Item:
    def __init__(self, d):
        self.__dict__.update(d)
        self.dir = HERE / 'lean' / self.id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.n = 0
        self.header = self.skel['text'].partition('\n\n')[0]
        self.forb = forbidden(self.lean)

    def file(self, stem, text):
        self.n += 1
        p = self.dir / f'{self.n:03d}-{stem}.lean'
        p.write_text(text)
        return p

    def env_file(self, body):
        return self.header + '\n\n' + self.skel['fidelity_scope'] + '\n' + body + '\n' + self.skel['closing'] + '\n'

    def check_names(self, names, refuse=True):
        out, ok = {}, []
        for n in names:
            if refuse and is_forbidden(n, self.forb):
                out[n] = 'refused: this is the theorem being translated or one of its helpers'
            else:
                ok.append(n)
        if ok:
            body = '\n'.join(f'#check @{_lean_name(n)}' for n in ok)
            msgs, _ = compile_lean(self.file('names', self.env_file(body)))
            lines = {}
            for m in msgs:
                ln = (m.get('pos') or {}).get('line')
                lines.setdefault(ln, []).append(m.get('data', ''))
            base = len((self.header + '\n\n' + self.skel['fidelity_scope'] + '\n').split('\n'))
            for i, n in enumerate(ok):
                got = lines.get(base + i)
                out[n] = '\n'.join(got) if got else 'unknown identifier'
        return out

    def nav(self, cmd, role):
        op, args = cmd[0], [str(a) for a in cmd[1:]]
        refuse = role == 'back'
        if op in ('stmt', 'mathlib'):
            return self.check_names(args, refuse=refuse)
        if op == 'def':
            res = {}
            for n in args:
                if refuse and is_forbidden(n, self.forb):
                    res[n] = 'refused'
                    continue
                src = def_source(n)
                if src is None:
                    res[n] = self.check_names([n], refuse)[n] + '\n(no project source; #print not available)'
                else:
                    res[n] = src
            return res
        if op == 'find':
            s = args[0] if args else ''
            hits = [n for n in NAMES if s and s in n and not (refuse and is_forbidden(n, self.forb))]
            return {'matches': hits[:60], 'total': len(hits)}
        if op == 'check':
            text = args[0] if args else ''
            if role == 'back':
                return self.check_prop(text)
            return self.check_fidelity(text)
        return f'unknown command {op}'

    def check_prop(self, prop):
        try:
            fidelity_skeleton(prop, self.skel)
        except ValueError as e:
            return {'errors': [str(e)], 'elaborated': False}
        msgs, _ = compile_lean(self.file('prop', self.env_file('def _root_.v2_back_check : Prop := (' + prop + '\n)')))
        errs = errors_of(msgs)
        return {'errors': [e[:3000] for e in errs[:6]], 'elaborated': not errs}

    def check_fidelity(self, code, final=False):
        cand = fidelity_candidate(code, self.fid)
        if cand is None:
            return {'compiled': False, 'errors': ['not a fidelity file: keep `theorem _root_.v2_fidelity` and the prefix']}
        tail = cand[cand.index('theorem _root_.v2_fidelity'):]
        bad = re.search(r'\b(?:sorry|admit|native_decide|axiom|set_option|run_tac|run_elab|run_cmd|elab|macro|import)\b',
                        mask(tail))
        msgs, _ = compile_lean(self.file('fid', cand + '\nset_option pp.fullNames true in\n#print axioms _root_.v2_fidelity\n'))
        errs = errors_of(msgs)
        info = ' '.join(m.get('data', '') for m in msgs if m.get('severity') in ('information', 'warning'))
        ax = re.search(r"depends on axioms: \[([^\]]*)\]", info)
        axioms = {a.strip() for a in ax[1].split(',')} if ax else set()
        sorry = 'sorryAx' in info or 'declaration uses' in info and 'sorry' in info
        ok = not errs and not bad and not sorry and axioms <= STD_AXIOMS
        res = {'compiled': not errs, 'errors': [e[:3000] for e in errs[:6]], 'proved': ok}
        if bad:
            res['errors'].append(f'forbidden token in proof: {bad[0]}')
        if sorry:
            res['errors'].append('proof uses sorry')
        if final:
            res['file'] = cand
            res['axioms'] = sorted(axioms)
        return res


# ---------------------------------------------------------------- Codex sessions
def codex_turn(session, prompt, effort, log):
    cmd = [BIN, '-a', 'never', 'exec', '--sandbox', 'read-only']
    if session:
        cmd += ['resume']
    cmd += ['--ignore-user-config', '--ignore-rules', '--skip-git-repo-check', '-m', MODEL, '--json',
            '-c', 'web_search="disabled"', '-c', 'mcp_servers={}', '-c', 'project_doc_max_bytes=0',
            '-c', f'model_reasoning_effort="{effort}"']
    for f in FEATURES:
        cmd += ['-c', f'features.{f}=false']
    if session:
        cmd.append(session)
    cmd.append('-')
    env = dict(os.environ)
    env.pop('OPENAI_API_KEY', None)
    last = None
    for attempt in range(3):
        try:
            scratch = HERE / 'tmp' / 'cx'
            scratch.mkdir(parents=True, exist_ok=True)
            r = subprocess.run(cmd, cwd=scratch, env=env, input=prompt, capture_output=True, text=True, timeout=3000)
            ev = [json.loads(l) for l in r.stdout.splitlines() if l.strip().startswith('{')]
            with open(log, 'a') as fh:
                fh.write(json.dumps({'t': time.time(), 'prompt': prompt[:200000], 'events': ev[-6:], 'rc': r.returncode},
                                    ensure_ascii=False) + '\n')
            if r.returncode != 0:
                raise RuntimeError(' / '.join(str(e.get('message', e.get('error', ''))) for e in ev
                                              if e.get('type') in ('error', 'turn.failed'))[:500] or r.stderr[-500:])
            sid = session or next((e['thread_id'] for e in ev if e.get('type') == 'thread.started'), None)
            texts = [e['item']['text'] for e in ev if e.get('type') == 'item.completed'
                     and e['item'].get('type') == 'agent_message']
            assert texts, 'no message'
            t = texts[-1]
            m = re.search(r'```(?:json)?\s*(.+?)```', t, re.S)
            raw = m[1] if m else t[t.find('{'):]
            return sid, json.JSONDecoder().raw_decode(raw.strip())[0]
        except (RuntimeError, ValueError, AssertionError, subprocess.TimeoutExpired) as e:
            last = e
            if 'usage limit' in str(e).lower() or 'quota' in str(e).lower():
                raise RuntimeError('CODEX_QUOTA: ' + str(e))
            time.sleep(5)
    raise RuntimeError(f'codex: {last}')


def session_loop(item, role, first_prompt, effort, final_key, max_turns):
    log = HERE / 'sessions' / f'{item.id}.{role}.jsonl'
    log.parent.mkdir(exist_ok=True)
    sid, out = codex_turn(None, first_prompt, effort, log)
    seen = []
    for turn in range(max_turns):
        if isinstance(out, dict) and final_key in out:
            return out, turn
        cmds = out.get('nav') if isinstance(out, dict) else None
        if not cmds:
            msg = {'runner': f'Reply with one JSON object: {{"nav": [...]}} or the final object with "{final_key}".'}
        else:
            key = json.dumps(cmds, sort_keys=True)
            seen.append(key)
            if turn >= max_turns - 3:
                msg = {'runner': 'Turn limit reached. Give your final answer now (with the best file you have; '
                                 'for the prover, equivalent=false and proposals if not proved).',
                       'results': [{'command': c[:1] + [str(a)[:200] for a in c[1:]], 'output': item.nav(c, role)}
                                   for c in cmds[:12]]}
            elif seen.count(key) >= 3:
                msg = {'runner': 'The same commands were sent three times. Give your final answer now.'}
            else:
                msg = {'results': [{'command': c[:1] + [str(a)[:200] for a in c[1:]], 'output': item.nav(c, role)}
                                   for c in cmds[:12]]}
        sid, out = codex_turn(sid, json.dumps(msg, ensure_ascii=False)[:150000], effort, log)
    if isinstance(out, dict) and final_key in out:
        return out, max_turns
    raise RuntimeError(f'{role}: no final answer after {max_turns} turns')


# ---------------------------------------------------------------- one item
def back_translate(item, feedback=None, previous=None):
    payload = dict(precise_statement=item.english, correspondence=item.correspondence,
                   lean_context=item.skel['fidelity_scope'], dependencies=item.deps, definitions=item.defs)
    if item.context:
        payload['context_of_statement'] = item.context
    if feedback:
        payload['previous_attempt'] = previous
        payload['audit_feedback'] = feedback
    prompt = BACK + BACK_EXTRA + '\nInputs:\n' + json.dumps(payload, ensure_ascii=False)
    for attempt in range(3):
        out, turns = session_loop(item, 'back', prompt, 'high', 'proposition', 20)
        prop = out['proposition']
        chk = item.check_prop(prop)
        if chk['elaborated']:
            return prop, out.get('notes', [])
        prompt = (BACK + BACK_EXTRA + '\nInputs:\n' + json.dumps(dict(payload, previous_attempt=prop,
                                                                       previous_errors=chk['errors'][:5]),
                                                                  ensure_ascii=False))
    raise RuntimeError('back-translation does not elaborate: ' + ' | '.join(chk['errors'])[:800])


def prove(item, prop):
    item.fid = fidelity_skeleton(prop, item.skel)
    auto = item.check_fidelity(item.fid['text'], final=True)
    if auto['proved']:
        return dict(proved=True, by='auto', file=auto['file'], axioms=auto['axioms'])
    payload = dict(fidelity_skeleton=item.fid['text'], automatic_attempt_errors=auto['errors'],
                   human_statement=item.english, dependencies=item.deps, definitions=item.defs)
    out, turns = session_loop(item, 'prover', PROVER + '\nInputs:\n' + json.dumps(payload, ensure_ascii=False),
                              'high', 'fidelity', 30)
    fin = item.check_fidelity(out.get('fidelity') or '', final=True)
    if fin['proved']:
        return dict(proved=True, by='prover', file=fin['file'], axioms=fin['axioms'], prover_turns=turns)
    return dict(proved=False, prover_equivalent=out.get('equivalent'), proposals=out.get('proposals', []),
                errors=fin['errors'], prover_turns=turns, file=fin.get('file'))


def classify(item, prop, res):
    orig = item.check_names([item.lean], refuse=False)[item.lean]
    prompt = (CLASSIFY + '\n\n# HUMAN PRECISE STATEMENT\n\n' + item.english +
              ('\n\n# CONTEXT OF THE STATEMENT\n\n' + item.context if item.context else '') +
              '\n\n# TRANSLATION\n\n' + prop + '\n\n# ORIGINAL LEAN STATEMENT\n\n' + orig +
              '\n\n# PROVER NOTES\n\n' + json.dumps(res.get('proposals', []), ensure_ascii=False) +
              '\n\n# LAST LEAN ERRORS\n\n' + '\n'.join(res.get('errors', []))[:6000])
    log = HERE / 'sessions' / f'{item.id}.classify.jsonl'
    _, out = codex_turn(None, prompt, 'high', log)
    return out


def run_item(d):
    out_path = HERE / 'results' / f"{d['id']}.json"
    if out_path.exists():
        return json.loads(out_path.read_text())
    item = Item(d)
    rec = dict(id=item.id, cls=item.cls, unit=item.unit, lean=item.lean, english=item.english, t0=time.time())
    try:
        prop, notes = back_translate(item)
        rec.update(translation=prop, translator_notes=notes)
        res = prove(item, prop)
        rec['attempts'] = [dict(translation=prop, **{k: v for k, v in res.items() if k != 'file'})]
        if not res['proved']:
            c = classify(item, prop, res)
            rec['classification'] = c
            if c.get('class') in ('translation_error', 'both') and c.get('feedback_for_translator'):
                prop2, notes2 = back_translate(item, feedback=c['feedback_for_translator'], previous=prop)
                res2 = prove(item, prop2)
                rec['attempts'].append(dict(translation=prop2, translator_notes=notes2,
                                            **{k: v for k, v in res2.items() if k != 'file'}))
                if res2['proved']:
                    res = res2
                else:
                    rec['classification_2'] = classify(item, prop2, res2)
                    res = res2
        rec['proved'] = res['proved']
        rec['by'] = res.get('by')
        if res.get('file'):
            (item.dir / 'fidelity_final.lean').write_text(res['file'])
    except Exception as e:  # noqa: BLE001
        rec['error'] = str(e)[:2000]
        if 'CODEX_QUOTA' in str(e):
            print('QUOTA', item.id, flush=True)
            return rec  # not saved: rerun later
    rec['seconds'] = round(time.time() - rec['t0'])
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    print('done', item.id, 'proved' if rec.get('proved') else ('ERROR ' + rec['error'][:120] if 'error' in rec else
          'FAILED ' + str((rec.get('classification_2') or rec.get('classification') or {}).get('class'))), flush=True)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--items', default=str(HERE / 'items.json'))
    ap.add_argument('--only', nargs='*')
    ap.add_argument('--limit', type=int)
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    items = json.loads(Path(a.items).read_text())
    if a.only:
        items = [i for i in items if i['id'] in a.only]
    if a.limit:
        items = items[:a.limit]
    print('items', len(items), flush=True)
    with ThreadPoolExecutor(a.workers) as pool:
        list(pool.map(run_item, items))


if __name__ == '__main__':
    main()
