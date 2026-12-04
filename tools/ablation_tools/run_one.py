"""Rerun the Lean-prover stage of one unit in an isolated copy of its run, with or without `standard_tools`.

  run_one.py VARIANT RUN UNIT        VARIANT = notools | tools

Copies (never touches runs/): manifest.json, store.sqlite and map/ of runs/RUN into
ablation_tools/runs/VARIANT-RUN/, and a fresh units/UNIT/ whose state.json is the original state reset to the
start of the first Lean pass (pre-patch confirmed editor, original fidelity skeleton, lean=1, no sessions).
The first Lean-prover call receives exactly the original call's Inputs (from its Codex session), minus
`standard_tools` for VARIANT=notools; escalation calls are built by the pipeline as in the original one-pass flow
(standard_tools() returns [] for notools). VARIANT=notools also uses prompts_notools/ (the standard_tools bullet removed).
Stops when the unit leaves the Lean pass (lean_editor / close). Pauses from the run monitor are resumed as
--resume-paused would (at most 3 times). Writes result.json in the unit directory.
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO  # machine paths: py/rhpaths.py
import argparse
import json
import shutil
import sys
import time
from pathlib import Path

H = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO / 'py'))
sys.path.insert(0, str(H))
import extract  # noqa: E402
import pipeline  # noqa: E402
import model_client  # noqa: E402
import lean_verify  # noqa: E402
from watch import records  # noqa: E402

DROP = ('report', 'last_checked', 'last_verified', 'additions', 'final_patch', 'pre_patch_verified', 'closing',
        'outcome', 'lean_answer', 'escalated', 'escalation_cause', 'idle_nudges', 'idle_waived', 'reopen_note',
        'resume_stage', 'editor_only')


def prepare(variant, run, uid):
    src = REPO / 'runs' / run
    dst = H / 'runs' / f'{variant}-{run}'
    if not (dst / 'store.sqlite').exists():
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / 'manifest.json', dst / 'manifest.json')
        shutil.copy2(src / 'store.sqlite', dst / 'store.sqlite')
        shutil.copytree(src / 'map', dst / 'map')
    ud = dst / 'units' / uid
    if ud.exists():
        return dst, ud, json.loads((ud / 'orig_inputs.json').read_text())
    ud.mkdir(parents=True)
    orig = src / 'units' / uid
    serial, sid, prompt, inputs = extract.message(run, uid)
    (ud / 'orig_inputs.json').write_text(json.dumps(inputs, ensure_ascii=False))
    (ud / 'orig_prompt.md').write_text(prompt)
    s = json.loads((orig / 'state.json').read_text())
    if s.get('pre_patch_verified'):
        s['confirmed'] = s['pre_patch_verified']['confirmed']
    fs = s.get('fidelity_skeleton')
    if inputs.get('fidelity_skeleton') and fs and fs.get('text') != inputs['fidelity_skeleton']:
        found = None
        for prop in (s.get('translations') or {}).values():
            try:
                cand = lean_verify.fidelity_skeleton(prop, s['skeleton'])
            except ValueError:
                continue
            if cand['text'] == inputs['fidelity_skeleton']:
                found = cand
                break
        if not found:
            raise SystemExit(f'{uid}: original fidelity skeleton not reconstructible')
        s['fidelity_skeleton'] = found
    s['translation_errors'] = []
    for k in DROP:
        s.pop(k, None)
    s.update(stage='lean', lean=1, sessions={}, sent={}, retries={}, stale=0, acknowledged=0, serial=serial)
    if variant == 'tools' and (orig / 'standard-tools.json').exists():
        shutil.copy2(orig / 'standard-tools.json', ud / 'standard-tools.json')   # same toolbox, not recomputed
    (ud / 'state.json').write_text(json.dumps(s, ensure_ascii=False))
    return dst, ud, inputs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('variant', choices=('notools', 'tools', 'notools2', 'papercited'))
    ap.add_argument('run')
    ap.add_argument('unit')
    a = ap.parse_args()
    run, ud, inputs = prepare(a.variant, a.run, a.unit)
    notools = a.variant.startswith('notools') or a.variant == 'papercited'
    if a.variant == 'papercited':
        # Only the dependencies our text cites (papercited.py; audit in papercited/<unit>.audit.json).
        inputs = json.loads((H / 'papercited' / f'{a.unit}.inputs.json').read_text())
        kept = {d['name'] for d in inputs['dependencies']}
        orig_lri = pipeline.Unit.lean_role_inputs

        def lean_role_inputs(self, plan, editor):   # escalation rounds: the same filter
            deps, defs = orig_lri(self, plan, editor)
            return [d for d in deps if d['name'] in kept or d.get('destination') in {'child_unit', 'existing_unit', 'definition_library'}], defs
        pipeline.Unit.lean_role_inputs = lean_role_inputs
    if notools:
        inputs = {k: v for k, v in inputs.items() if k != 'standard_tools'}
        model_client.PROMPTS = H / 'prompts_notools'
        pipeline.Unit.standard_tools = lambda self, plan, dependencies, definitions=(): []
    # Replay the unit's ORIGINAL prompt (older runs used older prompt versions): swap it in at the CLI boundary
    # for every fresh lean_prover session; for notools the standard_tools bullet is removed from it.
    oprompt = (ud / 'orig_prompt.md').read_text()
    if notools:
        oprompt = '\n'.join(l for l in oprompt.split('\n') if not l.startswith('- `standard_tools`：'))
    real_run = model_client.subprocess.run
    swaps = []

    def run_swap(cmd, *rest, **kw):
        msg = kw.get('input')
        if isinstance(msg, str) and 'codex' in cmd and '\nInputs:\n' in msg:
            head, tail = msg.split('\nInputs:\n', 1)
            if head.startswith('# 角色：Lean 证明者'):
                kw['input'] = oprompt + '\nInputs:\n' + tail
                swaps.append(head == oprompt)
        return real_run(cmd, *rest, **kw)
    model_client.subprocess.run = run_swap
    orig_model = pipeline.Unit.model
    diffs = {}

    def model(self, role, payload):
        if role == 'lean_prover' and not self.state.get('escalated'):
            diffs.update({k: 'differs' for k in set(payload) | set(inputs) if payload.get(k) != inputs.get(k)})
            payload = dict(inputs)
        return orig_model(self, role, payload)
    pipeline.Unit.model = model

    env = pipeline.configure(run)
    args = argparse.Namespace(stage='write', lang='en', lean_rounds=False, editor_only=False, crash_after=None,
                              transcribe=True)
    unit = pipeline.Unit(run, a.unit, args, env, None)
    t0, resumes, status = time.time(), 0, None
    while True:
        st = unit.state['stage']
        if st in ('lean_editor', 'close'):
            break
        if st == 'paused':
            if resumes >= 3:
                status = 'paused_3x'
                break
            resumes += 1
            unit.state.update(stage=unit.state['resume_stage'], retries={}, acknowledged=sum(
                al['unit'] == a.unit for al in records(run / 'alarms.jsonl')))
            pipeline.save(unit.path, unit.state)
            continue
        try:
            unit.step()
        except pipeline.Paused:
            continue
    s = unit.state
    rep = s.get('report') or {}
    res = dict(variant=a.variant, run=a.run, unit=a.unit, wall_min=round((time.time() - t0) / 60, 1), resumes=resumes,
               status=status or s['stage'], passed=bool(rep.get('passed')), errors=len(rep.get('errors') or []),
               sorries=rep.get('sorries'), plan_gaps=[g['name'] for g in rep.get('plan_gaps') or []],
               escalated=bool(s.get('escalated')), lean_rounds=s.get('lean'), outcome=s.get('outcome'),
               first_payload_diffs_vs_original=sorted(diffs), prompt_mode='original', prompt_swaps=len(swaps),
               current_prompt_already_equal=all(swaps) if swaps else None)
    (ud / 'result.json').write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False))


if __name__ == '__main__':
    main()
