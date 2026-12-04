"""Step 2: method B on every Appendix D entry, bottom-up, with revision of failed entries (up to 3 rounds).

Reuses the pilot harness (defpilot/method_b.py: trusted interface check, `#v2_used` vocabulary check, trusted
equivalence statements, prover and classifier sessions) with the full-cone data and the extended structure check
(prelude.lean.txt here: one side may keep extra data fields determined by the matched ones when the other side is fully
matched; Bool fields match Prop fields via `b = true`).
Per entry: B on the current text (existing Appendix D text or the written entry). On failure (anything but a prover
limit or a harness error) the writer revises the entry from the diagnosis and counterexample; B runs again.
An entry starts when every lower entry has finished. Outputs: v_results/<job>.json, v_status/<name>.json.
"""
import json
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / 'defpilot'))
sys.path.insert(0, str(HERE))
import recheck as R  # noqa: E402
import method_b as MB  # noqa: E402
import writer as W  # noqa: E402

SUF = W.SUF
IN = json.loads((HERE / f'entries_in{SUF}.json').read_text())
_CODEX = str(HERE.parent / 'bin' / 'codex')   # newest installed release, resolved per call
R.BIN = _CODEX
import cx as _cx  # noqa: E402
_cx.BIN = _CODEX
MB.HERE = HERE
MB.INFO = {x['name']: x for x in json.loads((HERE / f'info{SUF}.json').read_text())}
MB.LEVELS = json.loads((HERE / f'levels{SUF}.json').read_text())
MB.CONE = {l.split('\t')[0]: l.split('\t') for l in (HERE / f'cone{SUF}.tsv').read_text().splitlines()}
MB.PRELUDE = (HERE / 'prelude.lean.txt').read_text()
MB.PROJECT_NAMES = set(MB.CONE) | set(R.INDEX)
MB.DAG = {n: IN[n]['lower'] for n in IN}
MB.STRUCT_TASK = MB.STRUCT_TASK.replace(
    'every data field of {orig} matched to a data field of v2_back of the same type and vice\nversa.',
    'every data field of {orig} matched to a data field of v2_back of the same type (or a Bool field to a\n'
    'Prop-valued field, compared as `b = true`); alternatively every data field of v2_back matched, extra fields of\n'
    '{orig} then being determined by the matched ones.')
MB.EN = {n: dict(cat=IN[n]['cat'], status='entry', human_names=IN[n]['human_names']) for n in IN}

LOCK = threading.Lock()
ENT = W.current_entries()
MAX_REV = 3
TRANSLATE_ATTEMPTS = 3


def translate(job, text, feedback=None, previous=None):
    voc = []
    for n, st in job.vocab:
        e = ENT.get(n)
        if not e:
            continue
        voc.append(dict(name=n, signature=MB.INFO[n]['signature'], notation=e.get('notation', ''),
                        english=f"{e.get('human_name', '')}: {e['text']}"[:1400]))
    direct = set(IN[job.name]['direct_lower'])
    voc.sort(key=lambda v: (v['name'] not in direct, v['name']))
    payload = dict(published_english=text, human_names=IN[job.name]['human_names'][:8],
                   interface=dict(signature=MB.INFO[job.name]['signature'], universe_names=job.levels,
                                  kind='structure' if job.struct else (
                                      'Prop-structure' if MB.INFO[job.name]['structure'] else 'definition')),
                   vocabulary=voc[:40])
    if feedback:
        payload.update(previous_attempt=previous, audit_feedback=feedback)
    prompt = MB.TRANSLATE + '\nInputs:\n' + json.dumps(payload, ensure_ascii=False)
    chk = {'errors': ['no attempt']}
    for attempt in range(TRANSLATE_ATTEMPTS):
        out, turns = MB.session(job, 'back' if not feedback else 'back2', prompt, 'code', 18)
        chk = job.check_translation(out['code'])
        if chk['ok']:
            return out['code'], out.get('notes', [])
        prompt = MB.TRANSLATE + '\nInputs:\n' + json.dumps(dict(payload, previous_attempt=out['code'],
                                                                previous_errors=chk['errors'][:5]), ensure_ascii=False)
    raise RuntimeError('translation does not compile / uses forbidden names: ' + ' | '.join(chk['errors'])[:800])


def run_round(name, key, text):
    out_path = HERE / 'v_results' / f'{key}.json'
    if out_path.exists():
        return json.loads(out_path.read_text())
    job = MB.Job(dict(job=key, name=name, version=key, english=text, primary=True))
    rec = dict(job=key, name=name, english=text, cat=IN[name]['cat'], vocabulary=[v for v, _ in job.vocab],
               conditional_on=job.conditional, t0=time.time())
    try:
        code, notes = translate(job, text)
        rec.update(translation=code, translator_notes=notes)
        res = MB.prove(job, code)
        rec['attempts'] = [dict(translation=code, **res)]
        if not res['proved']:
            c = MB.classify(job, code, res)
            rec['classification'] = c
            if c.get('class') == 'translation_error' and c.get('feedback_for_translator'):
                code2, notes2 = translate(job, text, feedback=c['feedback_for_translator'], previous=code)
                res = MB.prove(job, code2)
                rec['attempts'].append(dict(translation=code2, translator_notes=notes2, **res))
                if not res['proved']:
                    rec['classification_2'] = MB.classify(job, code2, res)
        rec['proved'] = res['proved']
        rec['by'] = res.get('by')
    except Exception as e:  # noqa: BLE001
        import traceback
        rec['error'] = str(e)[:2000]
        rec['traceback'] = traceback.format_exc()[-2500:]
        rec['proved'] = False
    rec['seconds'] = round(time.time() - rec['t0'])
    rec['lean_seconds'] = round(job.t_lean)
    rec['lean_compiles'] = job.n_lean
    rec['tokens'] = MB.tokens_of(job)
    out_path.parent.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    return rec


def run_entry(name):
    st_path = HERE / 'v_status' / f'{name}.json'
    if st_path.exists():
        st = json.loads(st_path.read_text())
        with LOCK:
            MB.DONE[name] = 'passed' if st['status'] == 'passed' else 'failed'
        return st
    with LOCK:
        cur = dict(ENT[name])
    rounds = []
    status = None
    for k in range(MAX_REV + 1):
        key = name if k == 0 else f'{name}.r{k}'
        rec = run_round(name, key, cur['text'])
        final = rec.get('classification_2') or rec.get('classification') or {}
        rounds.append(dict(round=k, proved=rec.get('proved'), cls=final.get('class'), error=rec.get('error', '')[:300],
                           seconds=rec['seconds']))
        if rec.get('proved'):
            status = 'passed'
            break
        if 'error' in rec and "declare `v2_back`" not in rec['error']:
            status = 'harness_error'
            break
        if final.get('class') == 'prover_limit':
            status = 'unproved_prover_limit'
            break
        if final.get('class') == 'representation':
            # same mathematical object in a different encoding (classifier); revising the entry towards the Lean
            # encoding would make it less readable without changing the mathematics
            status = 'same_object_other_encoding'
            break
        if k == MAX_REV:
            status = 'failed_after_revision'
            break
        att = (rec.get('attempts') or [{}])[-1]
        if 'error' in rec:   # the blind reader could not write the object at all
            final = dict(class_='untranslatable', explanation='A blind reader could not write any Lean object from '
                         'this entry (the entry does not define the object, or misses its type/data).')
        diag = dict(class_=final.get('class'), clause=final.get('clause'), lean_side=final.get('lean_side'),
                    explanation=final.get('explanation'), prover_notes=att.get('proposals', []),
                    blind_translation=att.get('translation', '')[:3000])
        with LOCK:
            snapshot = dict(ENT)
        new = W.revise(name, snapshot, k + 1, cur['text'], diag)
        cur = dict(new, source=f'revision {k + 1}')
        with LOCK:
            ENT[name] = cur
    st = dict(name=name, status=status, rounds=rounds, text=cur['text'], human_name=cur.get('human_name'),
              notation=cur.get('notation'), source=cur.get('source', 'appendix_d' if IN[name]['appendix_d'] and
                                                        not any(r['round'] for r in rounds) else 'written'),
              was_appendix_d=bool(IN[name]['appendix_d']), revised=len(rounds) - 1 if status == 'passed' else len(rounds) - 1)
    st_path.parent.mkdir(exist_ok=True)
    st_path.write_text(json.dumps(st, ensure_ascii=False, indent=1))
    with LOCK:
        MB.DONE[name] = 'passed' if status == 'passed' else 'failed'
    print('entry', name, status, 'rounds', len(rounds), flush=True)
    return st


def main():
    only = sys.argv[1:]
    names = [n for n in IN if n in ENT and (not only or n in only)]
    missing = [n for n in IN if n not in ENT]
    print('entries', len(names), 'without text (writer failed)', len(missing), flush=True)
    for p in (HERE / 'v_status').glob('*.json') if (HERE / 'v_status').exists() else []:
        st = json.loads(p.read_text())
        MB.DONE[st['name']] = 'passed' if st['status'] == 'passed' else 'failed'
    pending = {n: set(IN[n]['lower']) & set(names) - {n} for n in names}
    running = {}
    with ThreadPoolExecutor(14) as ex:
        while pending or running:
            for n in list(running):
                if running[n].done():
                    try:
                        running.pop(n).result()
                    except Exception as e:  # noqa: BLE001
                        print('ENTRY CRASH', n, e, flush=True)
                        with LOCK:
                            MB.DONE[n] = 'failed'
            with LOCK:
                done = set(MB.DONE)
            for n in sorted(pending, key=lambda n: IN[n]['layer']):
                if len(running) >= 14:
                    break
                if pending[n] <= done:
                    pending.pop(n)
                    running[n] = ex.submit(run_entry, n)
            if pending and not running:
                with LOCK:   # dependency cycle or crash: release the lowest layer
                    n = min(pending, key=lambda n: (IN[n]['layer'], len(pending[n] - done)))
                    for d in pending[n] - done:
                        MB.DONE.setdefault(d, 'failed')
            time.sleep(3)
    print('all done', flush=True)



# ---------------------------------------------------------------- name lookups: cached, batched (fewer Lean compiles)
NAME_CACHE = {}
NC_LOCK = threading.Lock()
_orig_nav = MB.Job.nav


def _lookup(job, names, refuse):
    out, todo = {}, []
    for x in names:
        n = x.removeprefix('@').removeprefix('_root_.')
        if refuse and n in MB.PROJECT_NAMES and not (n in job.allowed or any(n.startswith(a + '.') for a in job.allowed)):
            out[x] = 'refused: not an allowed name'
            continue
        with NC_LOCK:
            hit = NAME_CACHE.get(n)
        if hit is None and n in MB.INFO:
            hit = f'{n} : {MB.INFO[n]["signature"]}'
        if hit is not None:
            out[x] = hit
        else:
            todo.append(x)
    if todo:
        body = '\n'.join(f'#check @{MB.lname(x)}' for x in todo)
        msgs = job.compile('names', job.header() + body + '\n')
        base = len(job.header().split('\n'))
        lines = {}
        for m in msgs:
            lines.setdefault((m.get('pos') or {}).get('line'), []).append(m.get('data', ''))
        for i, x in enumerate(todo):
            got = lines.get(base + i)
            txt = '\n'.join(got) if got else 'unknown identifier'
            out[x] = txt
            if got and 'unknown' not in txt.lower() and 'error' not in txt.lower():
                with NC_LOCK:
                    NAME_CACHE[x.removeprefix('@').removeprefix('_root_.')] = txt
    return out


def _nav(self, cmd, role, code=None):
    if cmd and cmd[0] in ('stmt', 'mathlib'):
        return _lookup(self, [str(a) for a in cmd[1:]], role in ('back', 'back2'))
    return _orig_nav(self, cmd, role, code)


def _prefetch(self, cmds, role):
    names = [str(a) for c in cmds if isinstance(c, list) and c and c[0] in ('stmt', 'mathlib') for a in c[1:]]
    if len(names) > 1:
        _lookup(self, names, role in ('back', 'back2'))


MB.Job.nav = _nav
MB.Job.prefetch = _prefetch


# ---------------------------------------------------------------- compiles: kill the whole process group on timeout
import os as _os
import signal as _signal
import subprocess as _sp


def compile_lean(path, timeout=300):
    timeout = min(timeout, 300)
    with R.COMPILE:
        env = dict(_os.environ, PATH=R.LEANBIN + ':' + _os.environ['PATH'], TMPDIR=str(path.parent))
        proc = _sp.Popen(['lake', 'env', 'lean', '--json', '--tstack=400000', str(path)], cwd=R.PROJECT, env=env,
                         text=True, stdout=_sp.PIPE, stderr=_sp.PIPE, start_new_session=True)
        try:
            out, err = proc.communicate(timeout=timeout)
        except _sp.TimeoutExpired:
            try:
                _os.killpg(proc.pid, _signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            return [dict(severity='error', data=f'Lean timeout after {timeout}s (elaboration too slow or looping)')], 1
    msgs = []
    for line in out.splitlines():
        try:
            msgs.append(json.loads(line))
        except ValueError:
            pass
    if proc.returncode and not any(m.get('severity') == 'error' for m in msgs):
        msgs.append(dict(severity='error', data=(err or out)[-3000:] or f'exit {proc.returncode}'))
    return msgs, proc.returncode


R.compile_lean = compile_lean
MB.R.compile_lean = compile_lean


# ---------------------------------------------------------------- vocabulary check: implicit elaboration is not a leak
import re as _re
_SCOPE = set(IN)
_last_code = threading.local()
_orig_check_translation = MB.Job.check_translation


def _check_translation(self, code):
    _last_code.code = code
    return _orig_check_translation(self, code)


def _used_check(self, msgs):
    info = ' '.join(m.get('data', '') for m in msgs if m.get('severity') == 'information')
    m = _re.search(r'V2_USED \[(.*?)\]', info, _re.S)
    if not m:
        return None
    code = getattr(_last_code, 'code', '') or ''
    written = set(_re.findall(r"[A-Za-z_\u00c0-\U0001ffff][\w.'\u00c0-\U0001ffff]*", code))
    bad = []
    for u in (x.strip() for x in m.group(1).split(',')):
        if not u:
            continue
        if u == self.name or u.startswith(self.name + '.'):
            bad.append(u)
            continue
        ok = u in self.allowed or any(u.startswith(a + '.') for a in self.allowed)
        if ok:
            continue
        top = u if u in _SCOPE else next((a for a in _SCOPE if u.startswith(a + '.')), None)
        if top is not None and top not in self.allowed:
            bad.append(u)          # an entry that is not (yet) verified vocabulary
        elif u in written or u.split('.')[-1] in written and len(u.split('.')[-1]) > 3 and '.' in u:
            bad.append(u)          # a project name the translator wrote explicitly
    return bad


MB.Job.check_translation = _check_translation
MB.Job.used_check = _used_check

if __name__ == '__main__':
    main()
