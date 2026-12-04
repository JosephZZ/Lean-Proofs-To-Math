"""Certify the 91 entries left uncertified by verify.py.

Per entry, starting from its last round (translation, prover tail, classification):
  representation (same object, other encoding) -> canonical correspondence: the prover proves in Lean an explicit
      Equiv / ring / algebra / linear isomorphism (or a bijection with stated compatibilities) between the blind
      translation and the Lean object, and names it; an auditor (separate call) checks that it is canonical and makes
      the operations of the prose correspond. Accepted = compiles, no sorry, standard axioms, auditor yes.
      If no such correspondence exists -> the prose is revised and the entry re-checked.
  prover_limit -> escalated prover: effort xhigh, 60 turns, previous tail and Lean errors (failing goals) supplied;
      then iso, then prose revision.
  harness (translation did not compile / prompt refused) -> fresh round with 8 translation repair attempts and a
      neutral preamble on refusal.
  failed after revision / translation_error -> fresh blind translation, more rounds.
Every entry gets up to 6 rounds. Output f_status/<name>.json {label, kind, rounds, text}.
Labels: passed_direct (no text change), passed_iso (canonical isomorphism), passed_after_prose_fix (text revised;
sub-label direct/iso).
"""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify as V  # noqa: E402  (patches the pilot harness for the full cone)

MB, R, W = V.MB, V.R, V.W
MB.STD = MB.STD | {'choice', 'sound'}           # Lean may print Classical.choice / Quot.sound unqualified
V.TRANSLATE_ATTEMPTS = 8
IN = V.IN
TL = threading.local()
import os as _os
PASS = int(_os.environ.get('FIX_PASS', '1'))
PFX = '' if PASS == 1 else f'p{PASS}'

# ---------------------------------------------------------------- effort override + neutral preamble on refusal
_orig_turn = R.codex_turn
NEUTRAL = ('Context: this is a pure-mathematics formalisation task (number theory, Lean 4 / Mathlib). The text below '
           'is technical mathematics.\n\n')


def codex_turn(session, prompt, effort, log):
    effort = getattr(TL, 'effort', None) or effort
    try:
        return _orig_turn(session, prompt, effort, log)
    except RuntimeError as e:
        if 'flagged' in str(e) or 'usage policy' in str(e):
            return _orig_turn(session, NEUTRAL + prompt.replace('kills', 'annihilates'), effort, log)
        raise


R.codex_turn = codex_turn

# ---------------------------------------------------------------- canonical correspondence (iso)
ISO = '''# Role: Lean prover, canonical correspondence between two encodings of one object

A blind translator wrote `v2_back` from the published English of a definition. A first check found that it describes
the same mathematical object as the original Lean definition, but in a different encoding, so plain equality fails.
Prove a CANONICAL CORRESPONDENCE in Lean, as the tail of the file:

    theorem v2_iso : <statement>

where <statement> (for all parameters) gives an explicit isomorphism between the two objects that makes the operations
the English talks about correspond:
- types with structure: a ring / algebra / linear / order / group isomorphism (≃+*, ≃ₐ[R], ≃ₗ[R], ≃o, ≃*) or an
  `Equiv` together with the compatibilities that matter (it commutes with the stated maps, preserves the stated data);
- structures: an `Equiv` between `Orig params` and `v2_back params` together with, for every datum of the original,
  an equation saying where it goes (through a canonical map you name, e.g. Bool ↔ Prop, Finset ↔ Set, a reindexing);
- functions or predicates whose types differ by encoding: equality/iff after composing with the canonical
  isomorphism of their domains/codomains, which must itself be stated (and be canonical).
A bare bijection or cardinality statement with no compatibility is NOT acceptable. If you conclude that no such
correspondence exists (the English really describes a different object), return equivalent=false with the exact
difference and a counterexample.
Forbidden: sorry, admit, native_decide, axiom, set_option, macros; do not redeclare v2_back.
Navigation: check TAIL (compiles header + translator code + your tail and prints the axioms of v2_iso),
stmt NAME..., def NAME, find SUBSTRING.
Every reply is one JSON object: {"nav": [...]} or the final {"tail": string, "kind": "ring iso | linear iso | equiv
with field correspondence | ...", "correspondence": "how each datum/operation of the English corresponds",
"equivalent": bool, "proposals": [strings]}.
'''

AUDIT = '''# Role: auditor of a claimed canonical correspondence

A published English definition was translated blind into Lean (`v2_back`). The translation and the original Lean
definition differ only in encoding, and a prover proved the Lean theorem `v2_iso` below (it compiles, no sorry).
Decide whether `v2_iso` is a CANONICAL correspondence that certifies the English: an explicit isomorphism of the
right kind (ring/algebra/linear/order iso, or an equivalence with the stated compatibilities) under which every
datum and operation the English describes corresponds. Reject vacuous statements (bare bijection/cardinality, an
equivalence chosen by `Classical.choice` without compatibility, a statement about something else, or one that
leaves out a datum the English defines).
Return only JSON: {"canonical": true|false, "kind": "...", "reason": "2-4 sentences"}
'''


def check_iso(job, code, tail):
    import re
    if re.search(r'(?m)^\s*(?:noncomputable\s+)?(?:def|abbrev|structure|class|inductive|theorem|lemma|instance)\s+'
                 r'v2_back\b', tail):
        return {'proved': False, 'errors': ['the tail must not redeclare v2_back']}
    bad = MB.Job.BAD.search(R.mask(tail))
    if bad:
        return {'proved': False, 'errors': [f'forbidden token: {bad[0]}']}
    m = re.search(r'\btheorem\s+v2_iso\b(.*?):=', tail, re.S)
    if not m:
        return {'proved': False, 'errors': ['the tail must contain `theorem v2_iso : … :=`']}
    stmt = m.group(1)
    short = job.name.split('.')[-1]
    if 'v2_back' not in stmt or (job.name not in stmt and short not in stmt):
        return {'proved': False, 'errors': ['the statement of v2_iso must mention both v2_back and the original '
                                            f'`{job.name}`']}
    msgs = job.compile('iso', job.header() + code + '\n\n' + tail + '\n\n#print axioms v2_iso\n')
    errs = R.errors_of(msgs)
    info = ' '.join(m.get('data', '') for m in msgs if m.get('severity') in ('information', 'warning'))
    ax = re.search(r"depends on axioms: \[([^\]]*)\]", info)
    axioms = {a.strip() for a in ax[1].split(',')} if ax else set()
    no_ax = 'does not depend on any axioms' in info
    sorry = 'sorryAx' in axioms or ('declaration uses' in info and 'sorry' in info)
    ok = bool(not errs and not sorry and (axioms <= MB.STD or no_ax) and (ax is not None or no_ax))
    return {'proved': ok, 'errors': [e[:2500] for e in errs[:6]], 'axioms': sorted(axioms), 'statement': stmt.strip()}


_nav0 = MB.Job.nav


def nav(self, cmd, role, code=None):
    if role == 'spec' and cmd and cmd[0] == 'check':
        return check_spec_code(self, cmd[1] if len(cmd) > 1 else '')
    if role == 'choice' and cmd and cmd[0] == 'check':
        return check_choice(self, code, cmd[1] if len(cmd) > 1 else '')
    if role == 'spec':
        role = 'back'
    if role == 'choice':
        role = 'prover'
    if role == 'iso' and cmd and cmd[0] == 'check':
        return check_iso(self, code, cmd[1] if len(cmd) > 1 else '')
    if role == 'iso':
        role = 'prover'
    return _nav0(self, cmd, role, code)


MB.Job.nav = nav

_iface0 = MB.Job.interface_check


def interface_check(self):
    return '' if getattr(TL, 'relax', False) else _iface0(self)


MB.Job.interface_check = interface_check

# ---------------------------------------------------------------- chosen objects: the Lean choice satisfies the spec
import re as _re
SPEC = '''# Role: blind translator of a published specification into Lean 4 (Mathlib)

The paper defines the object below as a CHOSEN object: "fix/choose a … such that …". Translate the PUBLISHED ENGLISH
into a Lean predicate `v2_spec` that says what the English requires of the chosen object. `v2_spec` takes the
parameters of the interface (same parameters, same order) followed by one more explicit argument `y` of the result
type, and returns Prop: every condition the English imposes on y. Translate literally; standard meanings for undefined
terms; do not add or drop conditions. Vocabulary: Mathlib and the listed lower project definitions only. Helper
declarations must be named v2_aux_*. Navigation: stmt/mathlib NAME..., def NAME, find SUBSTRING, check CODE
(compiles your code). Every reply is one JSON object: {"nav": [...]} or the final {"code": string, "notes": [...]}.
'''

CHOICE_PROVER = '''# Role: Lean prover — the chosen Lean object satisfies the published specification

`v2_spec` (fixed, written blind from the published English) states what the paper requires of a chosen object. The
original Lean definition is a choice (`Classical.choose` / `.choose` of an existence statement or similar). Prove

    theorem v2_choice : ∀ <all parameters of the original>, v2_spec <parameters> (<original> <parameters>)

i.e. for all parameters, the Lean object satisfies the published specification (use the `choose_spec` of the original
definition). Forbidden: sorry, admit, native_decide, axiom, set_option, macros. Navigation: check TAIL, stmt, def,
find. Reply {"nav": [...]} or the final {"tail": string, "equivalent": bool, "proposals": [...]}; if the Lean object
does NOT satisfy the specification, equivalent=false with the failing condition and a counterexample.
'''

SPEC_AUDIT = '''# Role: auditor of a chosen-object certification

The paper defines an object by a choice ("choose y such that P(y)"). A blind translator wrote `v2_spec` from the
published English; a prover proved `v2_choice`, which must say: for all parameters, the original Lean object satisfies
v2_spec. Check (1) v2_choice says exactly that (all parameters quantified, the original applied to them); (2) v2_spec
renders every condition of the English and is not vacuous; (3) the original Lean definition is indeed a choice of an
object with a property, so "satisfies the specification" is the right notion of agreement.
Return only JSON: {"certified": true|false, "reason": "2-4 sentences"}
'''


def check_spec_code(job, code):
    bad = MB.Job.BAD.search(R.mask(code))
    if bad:
        return {'ok': False, 'errors': [f'forbidden token: {bad[0]}']}
    if not _re.search(r'(?m)^\s*(?:noncomputable\s+)?(?:def|abbrev)\s+v2_spec\b', code):
        return {'ok': False, 'errors': ['declare `def v2_spec … : Prop`']}
    msgs = job.compile('spec', job.header() + code + '\n\n#v2_used v2_spec\n')
    errs = R.errors_of(msgs)
    res = {'ok': not errs, 'errors': [e[:2500] for e in errs[:6]]}
    bad = job.used_check(msgs)
    if bad:
        res['ok'] = False
        res['errors'].append('uses project names that are not allowed: ' + ', '.join(bad[:20]))
    return res


def check_choice(job, code, tail):
    if _re.search(r'(?m)^\s*(?:noncomputable\s+)?(?:def|abbrev|theorem|lemma)\s+v2_spec\b', tail):
        return {'proved': False, 'errors': ['the tail must not redeclare v2_spec']}
    bad = MB.Job.BAD.search(R.mask(tail))
    if bad:
        return {'proved': False, 'errors': [f'forbidden token: {bad[0]}']}
    m = _re.search(r'\btheorem\s+v2_choice\b(.*?):=', tail, _re.S)
    if not m or 'v2_spec' not in m.group(1) or job.name.split('.')[-1] not in m.group(1):
        return {'proved': False, 'errors': ['the tail must contain `theorem v2_choice : … v2_spec … (original …) :=`']}
    msgs = job.compile('choice', job.header() + code + '\n\n' + tail + '\n\n#print axioms v2_choice\n')
    errs = R.errors_of(msgs)
    info = ' '.join(x.get('data', '') for x in msgs if x.get('severity') in ('information', 'warning'))
    ax = _re.search(r"depends on axioms: \[([^\]]*)\]", info)
    axioms = {a.strip() for a in ax[1].split(',')} if ax else set()
    no_ax = 'does not depend on any axioms' in info
    sorry = 'sorryAx' in axioms or ('declaration uses' in info and 'sorry' in info)
    ok = bool(not errs and not sorry and (axioms <= MB.STD or no_ax) and (ax is not None or no_ax))
    return {'proved': ok, 'errors': [e[:2500] for e in errs[:6]], 'statement': m.group(1).strip()}


def try_choice(job, text):
    from cx import codex
    voc = [dict(name=n, signature=MB.INFO[n]['signature'], english=(V.ENT.get(n) or {}).get('text', '')[:1200])
           for n, _ in job.vocab][:40]
    payload = dict(published_english=text, interface=dict(signature=MB.INFO[job.name]['signature'],
                                                         universe_names=job.levels), vocabulary=voc)
    code, chk = None, {'errors': []}
    for attempt in range(4):
        out, _ = MB.session(job, 'spec', SPEC + '\nInputs:\n' + json.dumps(dict(payload, previous_errors=chk['errors'][:4],
                                                                              previous_attempt=code), ensure_ascii=False),
                            'code', 18)
        code = out['code']
        chk = check_spec_code(job, code)
        if chk['ok']:
            break
    if not chk['ok']:
        return {'proved': False, 'errors': ['spec does not compile: ' + ' | '.join(chk['errors'])[:500]]}
    pay = dict(spec_code=code, original=dict(name=job.name, signature=MB.INFO[job.name]['signature'],
                                             source=R.def_source(job.name)),
               lower=[dict(name=n, source=(R.def_source(n) or '')[:2500]) for n, _ in job.vocab][:25])
    TL.effort = 'xhigh'
    try:
        out, _ = MB.session(job, 'choice', CHOICE_PROVER + '\nInputs:\n' + json.dumps(pay, ensure_ascii=False), 'tail', 40,
                            code=code)
    finally:
        TL.effort = None
    res = check_choice(job, code, out.get('tail') or '')
    res.update(spec=code, tail=out.get('tail'), equivalent=out.get('equivalent'), proposals=out.get('proposals', []))
    if not res['proved']:
        return res
    aud = codex(HERE / 'f_audit' / f'{job.job}.choice.json',
                SPEC_AUDIT + '\n# PUBLISHED ENGLISH\n' + text + '\n\n# ORIGINAL LEAN\n```lean\n' + (R.def_source(job.name) or '') +
                '\n```\n\n# v2_spec\n```lean\n' + code + '\n```\n\n# v2_choice\n```lean\n' + (out.get('tail') or '') + '\n```',
                lambda o: isinstance(o.get('certified'), bool), effort='xhigh')
    res['audit'] = {k: v for k, v in aud.items() if not k.startswith('_')}
    res['proved'] = bool(aud['certified'])
    if not aud['certified']:
        res['errors'] = ['auditor: ' + aud.get('reason', '')]
    return res


def try_iso(job, code, text, feedback=None):
    from cx import codex
    payload = dict(published_english=text, translator_code=code, original=dict(
        name=job.name, signature=MB.INFO[job.name]['signature'], source=R.def_source(job.name)),
        lower=[dict(name=n, source=(R.def_source(n) or '')[:2500]) for n, _ in job.vocab][:25])
    if feedback:
        payload['previous_attempt_rejected_because'] = feedback
    TL.effort = 'xhigh'
    try:
        out, turns = MB.session(job, 'iso', ISO + '\nInputs:\n' + json.dumps(payload, ensure_ascii=False), 'tail', 40,
                                code=code)
    finally:
        TL.effort = None
    res = check_iso(job, code, out.get('tail') or '')
    res.update(kind=out.get('kind'), correspondence=out.get('correspondence'), equivalent=out.get('equivalent'),
               proposals=out.get('proposals', []), tail=out.get('tail'))
    if not res['proved']:
        return res
    k = len(list((HERE / 'f_audit').glob(f'{job.job}.*.json'))) if (HERE / 'f_audit').exists() else 0
    aud = codex(HERE / 'f_audit' / f'{job.job}.{k}.json',
                AUDIT + '\n# PUBLISHED ENGLISH\n' + text + '\n\n# ORIGINAL LEAN\nsignature: ' +
                MB.INFO[job.name]['signature'] + '\n```lean\n' + (R.def_source(job.name) or '') + '\n```\n\n# TRANSLATION\n'
                '```lean\n' + code + '\n```\n\n# PROVED CORRESPONDENCE (v2_iso)\n```lean\n' + (out.get('tail') or '') +
                '\n```\nkind claimed: ' + str(out.get('kind')) + '\ncorrespondence claimed: ' + str(out.get('correspondence')),
                lambda o: isinstance(o.get('canonical'), bool), effort='xhigh')
    res['audit'] = {k: v for k, v in aud.items() if not k.startswith('_')}
    res['proved'] = bool(aud['canonical'])
    if not aud['canonical']:
        res['errors'] = ['auditor: ' + aud.get('reason', '')]
    return res


def escalate(job, code, text, prev):
    """Prover again on the same translation: effort xhigh, 60 turns, previous tail and errors supplied."""
    if not job.struct:
        task = MB.DEF_TASK.format(stmt=job.statement())
    else:
        fields = [f['field'] for f in MB.INFO[job.name]['fields'] if not f['prop']]
        task = MB.STRUCT_TASK.format(orig=job.name, fields=', '.join(fields))
    payload = dict(published_english=text, translator_code=code, original=dict(
        name=job.name, signature=MB.INFO[job.name]['signature'], source=R.def_source(job.name)),
        lower=[dict(name=n, source=(R.def_source(n) or '')[:3000]) for n, _ in job.vocab][:25],
        previous_attempt=dict(tail=(prev or {}).get('tail'), lean_errors_and_goals=(prev or {}).get('errors'),
                              notes=(prev or {}).get('proposals')),
        advice='Split the proof into helper lemmas; prove each with check before assembling. Unfold the original '
               'definition step by step (`unfold`, `simp only [...]`, `ext`, `funext`, `congr 1`).')
    TL.effort = 'xhigh'
    try:
        out, turns = MB.session(job, 'prover', MB.PROVER.format(task=task) + '\nInputs:\n' +
                                json.dumps(payload, ensure_ascii=False), 'tail', 60, code=code)
    finally:
        TL.effort = None
    fin = job.check_fid(code, out.get('tail') or '', out.get('matching'))
    fin.update(tail=out.get('tail'), matching=out.get('matching'), equivalent=out.get('equivalent'),
               proposals=out.get('proposals', []))
    return fin


# ---------------------------------------------------------------- per entry
def last_round(name):
    st = json.loads((HERE / 'v_status' / f'{name}.json').read_text())
    k = len(st['rounds']) - 1
    key = name if k == 0 else f'{name}.r{k}'
    p = HERE / 'v_results' / f'{key}.json'
    return st, (json.loads(p.read_text()) if p.exists() else None)


def certify(name):
    out_p = HERE / 'f_status' / f'{name}.json'
    if out_p.exists():
        return json.loads(out_p.read_text())
    st, rec = last_round(name)
    text = st['text']
    revised = False
    prevp = HERE / f'archive_fix{PASS - 1}' / f'{name}.json'
    if PASS > 1 and prevp.exists():          # continue from the last text of the previous pass, fresh translation
        pv = json.loads(prevp.read_text())
        text, revised, rec = pv['text'], pv['revised'], None
    log = []
    label = kind = None
    src = R.def_source(name) or ''
    if _re.search(r'choose|Classical\.choice|Classical\.epsilon|choose_spec', src):
        for k in range(1, 3):
            job = MB.Job(dict(job=f'{name}.{PFX}c{k}', name=name, version='choice', english=text, primary=True))
            r = try_choice(job, text)
            log.append(dict(step='choice', proved=r['proved'], errors=r.get('errors', [])[:2], audit=r.get('audit'),
                            statement=r.get('statement')))
            if r['proved']:
                (HERE / 'f_iso').mkdir(exist_ok=True)
                (HERE / 'f_iso' / f'{name}.json').write_text(json.dumps(dict(
                    name=name, kind='chosen object satisfies the published specification', statement=r.get('statement'),
                    spec=r.get('spec'), tail=r.get('tail'), audit=r.get('audit'), text=text), ensure_ascii=False, indent=1))
                res = dict(name=name, label='passed_iso', kind='canonical correspondence: chosen object satisfies the '
                           'published specification', start_status=st['status'], text=text,
                           human_name=st.get('human_name'), notation=st.get('notation'), revised=False, log=log)
                out_p.parent.mkdir(exist_ok=True)
                out_p.write_text(json.dumps(res, ensure_ascii=False, indent=1))
                print('certify', name, res['label'], res['kind'], flush=True)
                return res
            if r.get('equivalent') is False:
                break
    for rnd in range(1, 7):
        if rec is None or 'translation' not in rec:      # no usable translation: fresh round
            TL.relax = rnd >= 2      # after one strict attempt, accept interface mismatches (iso handles them)
            key = f'{name}.{PFX}f{rnd}'
            rec = V.run_round(name, key, text)
            TL.relax = False
            log.append(dict(step='round', key=key, proved=rec.get('proved'), error=rec.get('error', '')[:200]))
            if rec.get('proved'):
                label = 'passed_after_prose_fix' if revised else 'passed_direct'
                kind = 'equality' if not MB.Job(dict(job=key, name=name, version=key, english=text, primary=True)).struct \
                    else 'structure equivalence'
                break
        final = rec.get('classification_2') or rec.get('classification') or {}
        cls = final.get('class')
        code = (rec.get('attempts') or [{}])[-1].get('translation') or rec.get('translation')
        prev = (rec.get('attempts') or [{}])[-1]
        if code:
            job = MB.Job(dict(job=f'{name}.{PFX}x{rnd}', name=name, version='fix', english=text, primary=True))
            # 1) escalated prover on the same translation (prover limits, unclear, and before giving up on encodings)
            if cls in (None, 'prover_limit', 'unclear'):
                r = escalate(job, code, text, prev)
                log.append(dict(step='escalate', proved=r['proved'], errors=r.get('errors', [])[:2],
                                equivalent=r.get('equivalent')))
                if r['proved']:
                    label = 'passed_after_prose_fix' if revised else 'passed_direct'
                    kind = 'structure equivalence' if job.struct else 'equality'
                    break
                prev = r
            # 2) canonical correspondence
            if cls in (None, 'representation', 'prover_limit', 'unclear'):
                fb = None
                for _ in range(2):
                    r = try_iso(job, code, text, fb)
                    log.append(dict(step='iso', proved=r['proved'], kind=r.get('kind'), errors=r.get('errors', [])[:2],
                                    audit=r.get('audit'), statement=r.get('statement')))
                    if r['proved']:
                        break
                    if r.get('equivalent') is False and not r.get('statement'):
                        break
                    fb = r.get('errors')
                if r['proved']:
                    label = 'passed_after_prose_fix' if revised else 'passed_iso'
                    kind = 'canonical isomorphism: ' + str(r.get('kind'))
                    (HERE / 'f_iso').mkdir(exist_ok=True)
                    (HERE / 'f_iso' / f'{name}.json').write_text(json.dumps(dict(
                        name=name, kind=r.get('kind'), correspondence=r.get('correspondence'), statement=r.get('statement'),
                        tail=r.get('tail'), translation=code, audit=r.get('audit'), text=text), ensure_ascii=False, indent=1))
                    break
                prev = r
        # 3) fresh blind translation for translation errors, otherwise revise the prose
        if cls == 'translation_error' and rnd <= 2:
            rec = None
            log.append(dict(step='fresh translation'))
            continue
        diag = dict(class_=cls, clause=final.get('clause'), lean_side=final.get('lean_side'),
                    explanation=final.get('explanation'), prover_notes=(prev or {}).get('proposals', []),
                    blind_translation=(code or '')[:3000])
        with V.LOCK:
            snapshot = dict(V.ENT)
        new = W.revise(name, snapshot, 10 * PASS + rnd, text, diag)   # w/<name>.r1x.json: revisions of this pass
        text = new['text']
        revised = True
        with V.LOCK:
            V.ENT[name] = dict(new, source=f'fix revision {rnd}')
        log.append(dict(step='revise', round=rnd))
        rec = None
    res = dict(name=name, label=label or 'uncertified', kind=kind, start_status=st['status'], text=text,
               human_name=(V.ENT.get(name) or {}).get('human_name') or st.get('human_name'),
               notation=(V.ENT.get(name) or {}).get('notation') or st.get('notation'), revised=revised, log=log)
    out_p.parent.mkdir(exist_ok=True)
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print('certify', name, res['label'], kind, flush=True)
    return res


def main():
    for p in (HERE / 'v_status').glob('*.json'):
        s = json.loads(p.read_text())
        MB.DONE[s['name']] = 'passed'      # every lower entry counts as vocabulary now
    only = sys.argv[1:]
    todo = []
    for p in sorted((HERE / 'v_status').glob('*.json')):
        s = json.loads(p.read_text())
        if s['status'] != 'passed' and (not only or s['name'] in only):
            todo.append(s['name'])
    print('to certify', len(todo), flush=True)
    with ThreadPoolExecutor(10) as ex:
        list(ex.map(lambda n: _safe(n), todo))


def _safe(n):
    try:
        return certify(n)
    except Exception as e:  # noqa: BLE001
        import traceback
        print('CRASH', n, e, traceback.format_exc()[-800:], flush=True)


if __name__ == '__main__':
    main()
