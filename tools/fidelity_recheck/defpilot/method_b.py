"""Method B: blind round trip of published English definitions, bottom-up on the definition DAG.

For each item of the pilot sub-DAG (dependency-closed; contains Space and TwistingData.letterMatrix / letterRep):
  1. translator (gpt-6.2-sol, resumable session, nav): writes `v2_back` from the published English (or, for an item
     the paper only names, from the human name as used, read with its standard meaning). It sees the target's
     signature (the interface: parameters and result type) and universe names, but never its body. Allowed vocabulary:
     Mathlib and the original Lean names of lower items already done (passed; failed ones are allowed too but the
     item is then marked conditional). Every other project name is refused by navigation and rejected after
     compilation (`#v2_used`, trusted).
  2. equivalence (trusted statement, written by the runner):
       definitions, predicates, Prop-structures:  theorem v2_def_fidelity : @v2_back.{..} = @Orig.{..}
       structures: an equivalence Orig params ≃ v2_back params carrying every data field of Orig to the matched data
       field of v2_back, the matching covering all data fields on both sides (`#v2_struct_check`, trusted elab).
     First `rfl` (definitions), then the prover (resumable session). Accepted only if the file compiles, the trusted
     check passes, no sorry, standard axioms only.
  3. failure: classifier (prose_mismatch / translation_error / representation / prover_limit / unclear); a translation
     error gets one more translation round with English-only feedback.
Items are scheduled on the DAG: an item starts when every lower item of the sub-DAG is done.
Outputs: b_results/<job>.json, b_sessions/, b_lean/<job>/
"""
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import recheck as R  # noqa: E402
from cx import usage_of  # noqa: E402

EN = json.loads((HERE / 'english.json').read_text())
DAG = json.loads((HERE / 'dag.json').read_text())
INFO = {x['name']: x for x in json.loads((HERE / 'info.json').read_text())}
LEVELS = json.loads((HERE / 'levels.json').read_text())
CONE = {l.split('\t')[0]: l.split('\t') for l in (HERE / 'cone.tsv').read_text().splitlines()}
PRELUDE = (HERE / 'prelude.lean.txt').read_text()
STD = {'propext', 'Classical.choice', 'Quot.sound'}
PROJECT_NAMES = set(CONE) | set(R.INDEX)

ROOTS = ['HeckeSizes', 'HasType', 'IndexDvd', 'twoBlock', 'TwistingData.depth', 'TwistingData.deepIndicator',
         'TwistingData.P', 'TwistingData.letterRep', 'parahoric', 'Grading']


def closure(roots):
    s, st = set(), list(roots)
    while st:
        x = st.pop()
        if x not in s:
            s.add(x)
            st += DAG[x]
    return s


SUB = closure(ROOTS)


def lname(n):
    parts = re.findall(r'«[^»\r\n]*»|[^.«»\r\n]+', n)
    return '.'.join(p if p.startswith('«') else (f'«{p}»' if not re.fullmatch(r"[A-Za-z_][\w']*", p) else p)
                    for p in parts)


def is_struct(n):
    x = INFO[n]
    return x['structure'] and not x['prop_valued']


def levels_str(n):
    lv = LEVELS.get(n, [])
    return '.{' + ', '.join(lv) + '}' if lv else ''


# ---------------------------------------------------------------- jobs
def lp_text():
    return (R.W / 'longpaper' / 'long_paper.md').read_text()


def make_jobs():
    text = lp_text()
    conv = text[text.index('**Standing convention (hermitian spaces).**'):].split('\n\n')[0]
    stmt212 = ('Theorem 2.1.2 (precise statement, first clause): "Let V, V′, V″ be hermitian spaces over E with gradings '
               '𝒴, 𝒴′, 𝒴″." A hermitian space over the CM field E has signs ε (its signature at the infinite places); '
               'Space E n ε is the type of hermitian spaces over E with basis indexed by n and signs ε.')
    jobs = {}
    for n in SUB:
        e = EN.get(n)
        if not e or e['status'] == 'internal':
            continue
        if e.get('appendix_d'):
            ver, txt = 'appendix_d', e['appendix_d']
        elif e.get('inline'):
            v = next((v for v in e['inline'] if v['unit'] in ('U0.3.3.3.1', 'U0.3.1.4')), e['inline'][0])
            ver, txt = f"inline:{v['unit']}", v['text']
        else:
            ver, txt = 'human_name', ('Not defined in the paper. The paper refers to it as: ' +
                                      ' | '.join(e['human_names'][:6]) + '. Read these terms with their standard meaning.')
        jobs[n] = dict(job=n, name=n, version=ver, english=txt, primary=True)
    jobs['Space'] = dict(job='Space', name='Space', version='thm2.1.2_without_convention', english=stmt212, primary=True)
    jobs['Space@conv'] = dict(job='Space@conv', name='Space', version='thm2.1.2_with_convention',
                              english=stmt212 + '\n\nThe paper also states, in its front matter: ' + conv, primary=False)
    lr = EN['TwistingData.letterRep']
    v = next((v for v in lr.get('inline', []) if v['unit'] == 'U0.3.3.3.1' and 'ι_s(g)' in v['text']), None)
    if v is None:
        sec = text[text.index('<a id="u-U0-3-3-3-1"></a>'):]
        line = next(l for l in sec.split('\n') if 'ρ(g) := ⊗_s Sym^n(ι_s(g))' in l)
        v = dict(unit='U0.3.3.3.1', text=line.strip())
    if jobs['TwistingData.letterRep']['english'] != v['text']:
        jobs['TwistingData.letterRep@U0.3.3.3.1'] = dict(job='TwistingData.letterRep@U0.3.3.3.1',
                                                         name='TwistingData.letterRep', version='inline:U0.3.3.3.1',
                                                         english=v['text'], primary=False)
    return jobs


# ---------------------------------------------------------------- state
LOCK = threading.Lock()
DONE = {}   # name -> 'passed' | 'failed' (primary jobs)


def vocabulary(name):
    """Lower items of the sub-DAG that are done (published or named; internal ones are not vocabulary)."""
    low = closure([name]) - {name}
    out = []
    with LOCK:
        for n in sorted(low):
            if n in DONE:
                out.append((n, DONE[n]))
    return out


def signature_consts(name):
    sig = INFO[name]['signature']
    return {n for n in PROJECT_NAMES if n != name and re.search(r'(?<![\w.])' + re.escape(n) + r'(?![\w])', sig)}


class Job:
    def __init__(self, d):
        self.__dict__.update(d)
        self.dir = HERE / 'b_lean' / self.job.replace('/', '_')
        self.dir.mkdir(parents=True, exist_ok=True)
        self.n = 0
        self.vocab = vocabulary(self.name)
        self.allowed = {v for v, _ in self.vocab} | signature_consts(self.name)
        self.conditional = [v for v, s in self.vocab if s != 'passed']
        self.module = CONE[self.name][4]
        self.struct = is_struct(self.name)
        self.levels = LEVELS.get(self.name, [])
        self.t_lean = 0.0
        self.n_lean = 0

    # ---------- Lean
    def header(self):
        return ('import Mathlib\nimport ' + self.module + '\nset_option autoImplicit false\n'
                'universe u_1 u_2 u_3 u_4 u_5 u_6 u_7 u_8\nnoncomputable section\n\n' + PRELUDE + '\n')

    def compile(self, stem, text):
        self.n += 1
        p = self.dir / f'{self.n:03d}-{stem}.lean'
        p.write_text(text)
        t = time.time()
        msgs, _ = R.compile_lean(p, timeout=600)
        self.t_lean += time.time() - t
        self.n_lean += 1
        return msgs

    def interface_check(self):
        if self.struct or INFO[self.name]['structure']:
            return (f'\nexample : (type_of% @v2_back{levels_str(self.name)}) = '
                    f'(type_of% @{lname(self.name)}{levels_str(self.name)}) := rfl\n')
        return (f'\nexample : (type_of% @v2_back{levels_str(self.name)}) = '
                f'(type_of% @{lname(self.name)}{levels_str(self.name)}) := rfl\n')

    BAD = re.compile(r'\b(?:sorry|admit|native_decide|axiom|opaque|set_option|run_tac|run_elab|run_cmd|elab|macro|syntax|'
                     r'import|initialize|implemented_by|extern)\b|#\s*(?:eval|exit)')

    def used_check(self, msgs):
        info = ' '.join(m.get('data', '') for m in msgs if m.get('severity') == 'information')
        m = re.search(r'V2_USED \[(.*?)\]', info, re.S)
        if not m:
            return None
        used = [u.strip() for u in m.group(1).split(',') if u.strip()]
        bad = []
        for u in used:
            if u in self.allowed or u == self.name and False:
                continue
            base = u
            ok = any(u.startswith(a + '.') for a in self.allowed) or re.match(r'(?:.*\.)?inst[A-Z]', u)
            if u == self.name or u.startswith(self.name + '.'):
                ok = False
            if not ok:
                bad.append(base)
        return bad

    def check_translation(self, code):
        bad = self.BAD.search(R.mask(code))
        if bad:
            return {'ok': False, 'errors': [f'forbidden token: {bad[0]}']}
        if not re.search(r'(?m)^\s*(?:@\[[^\]]*\]\s*)?(?:noncomputable\s+)?(?:def|abbrev|structure|class|inductive)\s+v2_back\b', code):
            return {'ok': False, 'errors': ['declare `v2_back` (def/abbrev/structure/class)']}
        msgs = self.compile('back', self.header() + code + '\n\n#v2_used v2_back\n' + self.interface_check())
        errs = R.errors_of(msgs)
        res = {'ok': not errs, 'errors': [e[:2500] for e in errs[:6]]}
        bad = self.used_check(msgs)
        if bad:
            res['ok'] = False
            res['errors'].append('uses project names that are not allowed (not lower items already checked): '
                                 + ', '.join(bad[:20]))
        return res

    def fid_file(self, code, tail, matching=None):
        if self.struct:
            pairs = ','.join(f'{a}:{b}' for a, b in (matching or {}).items())
            trusted = (f'\n#v2_struct_check {lname(self.name)} v2_back v2_struct_fidelity "{pairs}"\n'
                       '#print axioms v2_struct_fidelity\n')
        else:
            trusted = '\n#print axioms v2_def_fidelity\n'
        return self.header() + code + '\n\n' + tail + '\n' + trusted

    def statement(self):
        return (f'theorem v2_def_fidelity : @v2_back{levels_str(self.name)} = '
                f'@{lname(self.name)}{levels_str(self.name)} :=')

    def check_fid(self, code, tail, matching=None):
        if re.search(r'(?m)^\s*(?:noncomputable\s+)?(?:def|abbrev|structure|class|inductive|theorem|lemma|instance)\s+'
                     r'v2_back\b', tail):
            return {'proved': False, 'errors': ['the tail must not redeclare v2_back']}
        bad = self.BAD.search(R.mask(tail))
        if bad:
            return {'proved': False, 'errors': [f'forbidden token: {bad[0]}']}
        if not self.struct and self.statement() not in tail:
            return {'proved': False, 'errors': ['the tail must contain the trusted statement exactly: ' + self.statement()]}
        if self.struct and not re.search(r'\btheorem\s+v2_struct_fidelity\b', tail):
            return {'proved': False, 'errors': ['the tail must contain `theorem v2_struct_fidelity`']}
        msgs = self.compile('fid', self.fid_file(code, tail, matching))
        errs = R.errors_of(msgs)
        info = ' '.join(m.get('data', '') for m in msgs if m.get('severity') in ('information', 'warning'))
        ax = re.search(r"depends on axioms: \[([^\]]*)\]", info)
        axioms = {a.strip() for a in ax[1].split(',')} if ax else set()
        no_ax = 'does not depend on any axioms' in info
        sorry = 'sorryAx' in axioms or ('declaration uses' in info and 'sorry' in info)
        struct_ok = (not self.struct) or 'V2_STRUCT_OK' in info
        ok = bool(not errs and not sorry and (axioms <= STD or no_ax) and struct_ok and (ax is not None or no_ax))
        res = {'proved': ok, 'errors': [e[:2500] for e in errs[:6]], 'axioms': sorted(axioms)}
        if sorry:
            res['errors'].append('proof uses sorry')
        return res

    # ---------- navigation
    def nav(self, cmd, role, code=None):
        op = cmd[0]
        args = [_str(a) if isinstance(a, list) and op == 'check' else str(a) for a in cmd[1:]]
        refuse = role in ('back', 'back2')

        def allowed(n):
            n = n.removeprefix('_root_.').removeprefix('@')
            if n not in PROJECT_NAMES:
                return True
            return n in self.allowed or any(n.startswith(a + '.') for a in self.allowed)
        if op in ('stmt', 'mathlib'):
            out, ok = {}, []
            for n in args:
                (ok.append(n) if (not refuse or allowed(n)) else out.__setitem__(n, 'refused: not an allowed name'))
            if ok:
                body = '\n'.join(f'#check @{lname(x)}' for x in ok)
                msgs = self.compile('names', self.header() + body + '\n')
                base = len(self.header().split('\n'))
                lines = {}
                for m in msgs:
                    lines.setdefault((m.get('pos') or {}).get('line'), []).append(m.get('data', ''))
                for i, x in enumerate(ok):
                    out[x] = '\n'.join(lines.get(base + i, ['unknown identifier']))
            return out
        if op == 'def':
            return {n: ('refused' if refuse and (not allowed(n) or n in ('', self.name)) else
                        (R.def_source(n) or 'no project source (Mathlib: use mathlib NAME)')) for n in args}
        if op == 'find':
            s = args[0] if args else ''
            pool = sorted(self.allowed) if refuse else sorted(PROJECT_NAMES)
            hits = [n for n in pool if s and s in n]
            return {'matches': hits[:60], 'total': len(hits)}
        if op == 'check':
            if role in ('back', 'back2'):
                return self.check_translation(args[0] if args else '')
            m = {}
            if len(args) > 1:
                try:
                    m = json.loads(args[1])
                except ValueError:
                    m = {}
            return self.check_fid(code, args[0] if args else '', m)
        return f'unknown command {op}'


# ---------------------------------------------------------------- sessions
def _str(x):
    return '\n'.join(map(str, x)) if isinstance(x, list) else (x if isinstance(x, str) else '')


def session(job, role, prompt, final_key, max_turns, code=None):
    log = HERE / 'b_sessions' / f'{job.job}.{role}.jsonl'
    log.parent.mkdir(exist_ok=True)
    sid, out = R.codex_turn(None, prompt, 'high', log)
    seen = []
    for turn in range(max_turns):
        if isinstance(out, dict) and final_key in out:
            for k in ('code', 'tail'):
                if k in out:
                    out[k] = _str(out[k])
            return out, turn
        cmds = out.get('nav') if isinstance(out, dict) else None
        if not cmds:
            msg = {'runner': f'Reply with one JSON object: {{"nav": [...]}} or the final object with "{final_key}".'}
        else:
            norm = []
            for c in cmds if isinstance(cmds, list) else [cmds]:
                if isinstance(c, str):
                    op, _, rest = c.partition(' ')
                    c = [op] + ([rest] if rest else [])
                elif isinstance(c, dict):
                    c = [c.get('command') or c.get('op') or ''] + [v for k, v in c.items() if k not in ('command', 'op')]
                norm.append(list(c))
            cmds = norm
            if hasattr(job, 'prefetch'):
                job.prefetch(cmds[:10], role)
            key = json.dumps(cmds, sort_keys=True)
            seen.append(key)
            results = [{'command': c[:1] + [str(a)[:200] for a in c[1:]], 'output': job.nav(c, role, code)}
                       for c in cmds[:10]]
            if turn >= max_turns - 3:
                msg = {'runner': 'Turn limit reached. Give your final answer now.', 'results': results}
            elif seen.count(key) >= 3:
                msg = {'runner': 'The same commands were sent three times. Give your final answer now.'}
            else:
                msg = {'results': results}
        sid, out = R.codex_turn(sid, json.dumps(msg, ensure_ascii=False)[:150000], 'high', log)
    if isinstance(out, dict) and final_key in out:
        for k in ('code', 'tail'):
            if k in out:
                out[k] = _str(out[k])
        return out, max_turns
    raise RuntimeError(f'{role}: no final answer after {max_turns} turns')


TRANSLATE = '''# Role: blind translator of a published definition into Lean 4 (Mathlib)

You audit a human-readable mathematical text that translates a Lean development. Translate the PUBLISHED ENGLISH
definition below into Lean, as a careful mathematician reading only this English would understand it. Terms the
English does not define get their standard mathematical meaning. Translate literally: do not add, drop or repair
anything to make it fit what you think the Lean development does; if the English is ambiguous or incomplete, choose
the most natural reading and say so in notes.

Write Lean 4 code declaring `v2_back` with EXACTLY the interface given (same parameters, in the same order, with the
same binder kinds where possible, same universe names, same result type): `noncomputable def v2_back ... := ...`
(or `abbrev`) for a definition, `structure v2_back ... where ...` for a structure (choose your own field names; put
every datum and every condition the English requires), `class`/`structure` returning Prop for a Prop-structure. Helper
declarations must be named v2_aux_*. The file header (imports of Mathlib and the project module, `universe u_1 … u_8`,
`noncomputable section`) is fixed; you may use `open … in`.
Vocabulary: Mathlib, plus ONLY the listed lower project definitions (already checked; their published English is
given). Every other project name is refused. Navigation: stmt NAME... / mathlib NAME... (#check signature),
def NAME (source of an allowed project definition), find SUBSTRING (allowed project names), check CODE (compiles your
code, checks the interface and the names used). Check your code before answering.
Every reply is exactly one JSON object: {"nav": [["command", "arg", ...], ...]} or the final
{"code": string, "notes": [strings]}. No tools, no shell.
'''

PROVER = '''# Role: Lean prover for a definition round trip

A blind translator wrote `v2_back` from the published English of a definition. Prove that it is the same as the
original Lean definition, or establish that it is not.
{task}
The translator's code is fixed (it precedes your tail in the file). Your tail may contain helper lemmas (any names
except v2_back) and then the required theorem. Forbidden: sorry, admit, native_decide, axiom, set_option, macros.
Navigation: check TAIL [MATCHING_JSON] (compiles header + translator code + your tail + the trusted check; returns
errors), stmt NAME..., def NAME (any project source, including the original), find SUBSTRING.
Every reply is exactly one JSON object: {{"nav": [...]}} or the final {{"tail": string, "matching": object,
"equivalent": bool, "proposals": [strings]}}. If after honest effort the two are not the same object, return
equivalent=false and state in proposals exactly which part differs, with a concrete counterexample if you can.
'''

DEF_TASK = '''Required theorem (copy this statement exactly, then the proof):
    {stmt}
Unfold both sides (`funext`, `ext`, `simp [v2_back, …]`, `rfl`, `propext`/`Iff` for Prop-valued ones).'''

STRUCT_TASK = '''Both are structures with the same parameters. Required: `theorem v2_struct_fidelity` stating, for all
parameters, `∃ e : {orig} params ≃ v2_back params, ∀ s, (e.toFun s).<b1> = s.<a1> ∧ … ` over a MATCHING of data
fields (the non-Prop fields): every data field of {orig} matched to a data field of v2_back of the same type and vice
versa. Return the matching as {{"<field of {orig}>": "<field of v2_back>"}}; the runner appends
`#v2_struct_check {orig} v2_back v2_struct_fidelity "<a1>:<b1>,…"`, which checks that your statement is exactly this
one. If some data field has no counterpart (the English omits a datum, or adds one), the objects differ.
Data fields of {orig}: {fields}'''

CLASSIFY = '''# Role: auditor of a failed definition round trip

A published English definition was translated into Lean by a blind translator; a prover could not prove the
translation equal to the original Lean definition. Decide why:
- prose_mismatch: the English, read carefully with standard meanings, describes a different object than the Lean
  definition (missing/extra condition or datum, different formula or convention, a standard term whose standard
  meaning differs from the Lean object).
- translation_error: the English does describe the Lean object, but the translation deviates from the English.
- representation: the English and the Lean definition describe the same mathematical object, but encoded differently
  (e.g. an isomorphic but not equal type, a different but equivalent construction), so equality cannot be stated.
- prover_limit: the translation looks equal to the original, but the prover could not finish.
- unclear.
Return only JSON: {"class": "...", "clause": "the English clause at fault", "lean_side": "...", "explanation":
"2-4 sentences", "feedback_for_translator": "for translation_error only: what the English says that the translation
misses, referring ONLY to the English; else empty"}
'''


def translate(job, feedback=None, previous=None):
    voc = []
    for n, st in job.vocab:
        e = EN.get(n, {})
        eng = e.get('appendix_d') or (e.get('inline') or [{}])[0].get('text') or (
            'named: ' + '; '.join(e.get('human_names', [])[:3]) if e.get('human_names') else None)
        if eng is None:
            continue
        voc.append(dict(name=n, signature=INFO[n]['signature'], english=eng[:1500]))
    payload = dict(published_english=job.english, human_names=EN[job.name].get('human_names', [])[:8],
                   interface=dict(signature=INFO[job.name]['signature'], universe_names=job.levels,
                                  kind='structure' if job.struct else ('Prop-structure' if INFO[job.name]['structure']
                                                                       else 'definition')),
                   vocabulary=voc)
    if feedback:
        payload.update(previous_attempt=previous, audit_feedback=feedback)
    prompt = TRANSLATE + '\nInputs:\n' + json.dumps(payload, ensure_ascii=False)
    for attempt in range(3):
        out, turns = session(job, 'back' if not feedback else 'back2', prompt, 'code', 18)
        chk = job.check_translation(out['code'])
        if chk['ok']:
            return out['code'], out.get('notes', [])
        prompt = TRANSLATE + '\nInputs:\n' + json.dumps(dict(payload, previous_attempt=out['code'],
                                                             previous_errors=chk['errors'][:5]), ensure_ascii=False)
    raise RuntimeError('translation does not compile / uses forbidden names: ' + ' | '.join(chk['errors'])[:800])


def prove(job, code):
    if not job.struct:
        for tac in ('by first | rfl | (funext; rfl) | (unfold v2_back; rfl)',):
            r = job.check_fid(code, job.statement() + ' ' + tac)
            if r['proved']:
                return dict(proved=True, by='auto', tail=job.statement() + ' ' + tac)
        task = DEF_TASK.format(stmt=job.statement())
    else:
        fields = [f['field'] for f in INFO[job.name]['fields'] if not f['prop']]
        task = STRUCT_TASK.format(orig=job.name, fields=', '.join(fields))
    payload = dict(published_english=job.english, translator_code=code, original=dict(
        name=job.name, signature=INFO[job.name]['signature'], source=R.def_source(job.name)),
        lower=[dict(name=n, source=(R.def_source(n) or '')[:3000]) for n, _ in job.vocab][:25])
    out, turns = session(job, 'prover', PROVER.format(task=task) + '\nInputs:\n' + json.dumps(payload, ensure_ascii=False),
                         'tail', 26, code=code)
    fin = job.check_fid(code, out.get('tail') or '', out.get('matching'))
    if fin['proved']:
        return dict(proved=True, by='prover', tail=out['tail'], matching=out.get('matching'), prover_turns=turns)
    return dict(proved=False, prover_equivalent=out.get('equivalent'), proposals=out.get('proposals', []),
                errors=fin['errors'], prover_turns=turns, tail=out.get('tail'), matching=out.get('matching'))


def classify(job, code, res):
    from cx import codex
    prompt = (CLASSIFY + '\n# PUBLISHED ENGLISH\n' + job.english + '\n\n# TRANSLATION\n```lean\n' + code + '\n```\n\n'
              '# ORIGINAL LEAN\nsignature: ' + INFO[job.name]['signature'] + '\n```lean\n' + (R.def_source(job.name) or '')
              + '\n```\n\n# LOWER DEFINITIONS (sources)\n' + '\n'.join(f'## {n}\n{(R.def_source(n) or "")[:1500]}'
                                                                       for n, _ in job.vocab[:15]) +
              '\n\n# PROVER NOTES\n' + json.dumps(res.get('proposals', []), ensure_ascii=False) +
              '\n\n# LAST LEAN ERRORS\n' + '\n'.join(res.get('errors', []))[:5000])
    return codex(HERE / 'b_classify' / f'{job.job}.{len(list((HERE / "b_classify").glob(job.job + ".*")))}.json', prompt,
                 lambda o: o.get('class') in ('prose_mismatch', 'translation_error', 'representation', 'prover_limit',
                                              'unclear'))


def tokens_of(job):
    tot = {}
    for p in [HERE / 'b_sessions' / f'{job.job}.{r}.jsonl' for r in ('back', 'back2', 'prover')]:
        if not p.exists():
            continue
        for line in p.read_text().splitlines():
            try:
                ev = json.loads(line)['events']
            except (ValueError, KeyError):
                continue
            for k, v in usage_of(ev).items():
                tot[k] = tot.get(k, 0) + v
    for p in (HERE / 'b_classify').glob(f'{job.job}.[0-9]*.json'):
        if not p.name.endswith('.prompt.json'):
            try:
                for k, v in json.loads(p.read_text()).get('_usage', {}).items():
                    tot[k] = tot.get(k, 0) + v
            except ValueError:
                pass
    return tot


def run_job(d):
    out_path = HERE / 'b_results' / f"{d['job']}.json"
    if out_path.exists():
        rec = json.loads(out_path.read_text())
        if d['primary']:
            with LOCK:
                DONE[d['name']] = 'passed' if rec.get('proved') else 'failed'
        return rec
    job = Job(d)
    rec = dict(job=job.job, name=job.name, version=job.version, english=job.english, cat=EN[job.name]['cat'],
               status=EN[job.name]['status'], vocabulary=[v for v, _ in job.vocab], conditional_on=job.conditional,
               t0=time.time())
    try:
        code, notes = translate(job)
        rec.update(translation=code, translator_notes=notes)
        res = prove(job, code)
        rec['attempts'] = [dict(translation=code, **res)]
        if not res['proved']:
            c = classify(job, code, res)
            rec['classification'] = c
            if c.get('class') == 'translation_error' and c.get('feedback_for_translator'):
                code2, notes2 = translate(job, feedback=c['feedback_for_translator'], previous=code)
                res = prove(job, code2)
                rec['attempts'].append(dict(translation=code2, translator_notes=notes2, **res))
                if not res['proved']:
                    rec['classification_2'] = classify(job, code2, res)
        rec['proved'] = res['proved']
        rec['by'] = res.get('by')
    except Exception as e:  # noqa: BLE001
        import traceback
        rec['error'] = str(e)[:2000]
        rec['traceback'] = traceback.format_exc()[-3000:]
        rec['proved'] = False
    rec['seconds'] = round(time.time() - rec['t0'])
    rec['lean_seconds'] = round(job.t_lean)
    rec['lean_compiles'] = job.n_lean
    rec['tokens'] = tokens_of(job)
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    if d['primary']:
        with LOCK:
            DONE[d['name']] = 'passed' if rec['proved'] else 'failed'
    final = rec.get('classification_2') or rec.get('classification') or {}
    print('done', job.job, 'PASSED' if rec['proved'] else ('ERROR ' + rec['error'][:150] if 'error' in rec
                                                         else 'FAILED ' + str(final.get('class'))),
          f"{rec['seconds']}s", flush=True)
    return rec


def main():
    jobs = make_jobs()
    for d in jobs.values():   # results of earlier runs count as done
        p = HERE / 'b_results' / f"{d['job']}.json"
        if d['primary'] and p.exists():
            DONE[d['name']] = 'passed' if json.loads(p.read_text()).get('proved') else 'failed'
    only = sys.argv[1:]
    if only:
        jobs = {k: v for k, v in jobs.items() if k in only or v['name'] in only}
    # internal items of the sub-DAG are transparent: never vocabulary, never waited for
    internal = {n for n in SUB if not EN.get(n) or EN[n]['status'] == 'internal'}
    names = {v['name'] for v in jobs.values()}
    print('jobs', len(jobs), 'internal (transparent)', sorted(internal), flush=True)
    pending = dict(jobs)
    running = {}
    with ThreadPoolExecutor(6) as ex:
        while pending or running:
            for k in list(running):
                if running[k].done():
                    running.pop(k).result()
            for k, d in list(pending.items()):
                low = (closure([d['name']]) - {d['name']}) & names - internal
                with LOCK:
                    ready = all(n in DONE for n in low)
                if ready:
                    running[k] = ex.submit(run_job, pending.pop(k))
            if pending and not running:
                with LOCK:
                    missing = {k: sorted(((closure([d['name']]) - {d['name']}) & names - internal) - set(DONE))
                               for k, d in pending.items()}
                print('stuck', missing, flush=True)
                for k, d in list(pending.items()):   # lower items outside this run: treat as done
                    for n in missing[k]:
                        DONE.setdefault(n, 'not_run')
            time.sleep(2)
    res = [json.loads(p.read_text()) for p in sorted((HERE / 'b_results').glob('*.json'))]
    (HERE / 'method_b.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
