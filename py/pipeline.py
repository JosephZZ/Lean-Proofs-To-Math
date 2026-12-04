from contextlib import ExitStack, closing, contextmanager
"""Resumable meaning-unit workflow with an isolated map and store per run."""
import target
import argparse
from copy import deepcopy
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import datetime
import difflib
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import threading
import time

from jsonschema import Draft202012Validator, ValidationError

import coverage
import coverage_progress
from dependency_stats import cached_summary, known_subtree
from lean_syntax import IDENT
import idle
import json_repair
import lean_inputs
import lean_patch
import lean_verify
import lean_repl
import model_client
import nav
from obs import observation, refresh_observation
import pin
import rhconfig
from rebuild import BASE, INDEX
from source import PROJECT, mathlib_check
import store
from watch import NAVIGATION_WARNINGS, append, inspect, records, stamp, sync_flags

DEST_LIBRARY = {'theorem_library': 'theorems', 'definition_library': 'definitions', 'bookkeeping': 'bookkeeping'}
LIBRARY_DEST = {library: destination for destination, library in DEST_LIBRARY.items()}
CLEAN_PATH = re.compile(r'^(?:top24|run2[5-8]|tree.*|rhmap_pinned|kexit_pinned|hyplib|gloss.*|'
                        r'navsteps|todo_.*\.json|grades_all[.]json|suff.*|decomp.*|anchor|explanation|pin)$')
LEAN_FILE = re.compile(r'\.(?:lean|ilean|olean)(?:\.(?:private|server|hash))?$')
SAFE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*')
UNIT_ID = re.compile(r'U0(?:\.i?[1-9][0-9]*)*')
QUOTED_LEAN = re.compile(rf'(?<!`)`(?:{IDENT}|«[^`\n»]+»)(?:@{IDENT})?`(?!`)')
LEAN_STAGES = {'lean', 'back', 'verify', 'lean_editor'}
# `withdrawn` is terminal (V2-U): the unit's branch is cited as a whole and its work stopped.
STAGES = LEAN_STAGES | {'arrive', 'split', 'coverage', 'plan_review', 'prover', 'editor',
                       'close', 'done', 'paused', 'withdrawn'}
TERMINAL_STAGES = {'done', 'paused', 'withdrawn'}
WITHDRAWN_PREV = 'state.withdrawn_prev.json'
DEFAULT_STAGE = 'skeleton'
QUEUE_STATUSES = {'active', 'skeleton', 'passed', 'lean_open'}
# Importance ≤ LEAF_GRADE on the global scale makes a unit a leaf: its splitter call runs in
# leaf mode, which forbids child units. A plan with children is rejected as a leaf violation.
LEAF_GRADE = 0  # user 2026-11-25: leafness is decided by the split, not by the grade; forced leaf mode is off
LEAF_NOTICE = ('This unit is a leaf (importance ≤ 2 on the global scale). Do not create child units: '
               '`children` must be empty and no row may use child_unit. Send every direct dependency to '
               'theorem_library, definition_library, bookkeeping, mathlib or existing_unit (wrapper layers '
               'of T stay shell) and write the whole argument into proof_outline.')
LEAF_OFF = 'Leaf mode no longer applies to this unit; child units are allowed again.'
LEAF_ERROR = ('Leaf violation: this unit has importance ≤ 2 and cannot create child units; move each '
              'child to theorem_library (with a one-sentence statement) and its steps into proof_outline')
DISPATCH_READY = 'dispatch-ready.lock'
FIDELITY_TASK = (
    'fidelity_skeleton is an independent Lean translation of the human statement, stated as '
    '`(translation) ↔ v2_original_type`, where v2_original_type is the type of the original theorem. '
    'Its closing tactic is only an automatic first attempt. If that attempt fails, prove the equivalence '
    'yourself: keep everything up to and including the `def _root_.v2_fidelity_type` line exactly as given, '
    'replace only the proof of `theorem _root_.v2_fidelity` (after `unfold v2_fidelity_type`, e.g. '
    '`constructor`, intro the hypotheses, and use the definitions; the same whitelist applies). Use `check` '
    'on the whole fidelity file (the runner recognises it and keeps its trusted prefix) and return it in '
    '`fidelity`. If the translation is genuinely not equivalent, leave `sorry` there and explain in proposals.')


def lean_input_mode():
    """LEAN_INPUTS (config.env or environment): what the Lean prover gets besides the paper.

    paper_cited (default): the dependencies our text cites (lean_inputs.paper_cited) and the definitions;
    nothing from the hidden original proof. all: every direct dependency of the plan plus the standard
    tools of the hidden original proof (STANDARD_TOOLS_NOTE), as in the reported runs."""
    mode = rhconfig.cfg('LEAN_INPUTS', 'paper_cited').strip() or 'paper_cited'
    if mode not in lean_inputs.LEAN_INPUT_MODES:
        raise ValueError(f'LEAN_INPUTS={mode!r}: expected one of {", ".join(lean_inputs.LEAN_INPUT_MODES)}')
    return mode


# Sent only with LEAN_INPUTS=all.
STANDARD_TOOLS_NOTE = (
    'standard tools the original proof uses: every citable declaration that occurs anywhere in the hidden '
    'original proof of the target (the target and its hidden helper declarations, which are not shown): '
    'theorem-library, definition-library and bookkeeping entries (`origin`, with the human statement `human`), '
    'Lib background results and definitions (`lib_background`), and Mathlib / Lean-core declarations '
    '(`mathlib`), each with its signature by #check in the skeleton environment and the number of hidden '
    'declarations using it; names already in `dependencies` or `definitions` are not repeated. These are '
    'hints, not obligations: follow the paper\'s route; library entries not named by the plan are still '
    'plan gaps when cited. Look up anything else with `mathlib` as before.')
PATCH_BASE = {'nav': 'prover-last-{}.lean', 'nav-fidelity': 'prover-last-fidelity-{}.lean'}  # per Lean round
# PIPE_TASK ADDENDUM 3: one Lean pass, no rounds. The prover completes the proof itself and summarises what it
# added; the editor patches the paper once from that summary. A prover that cannot finish is escalated once.
ESCALATION_TASK = (
    'Escalation: the previous Lean prover could not finish this proof. You take over the same task. '
    'validation_report is the runner\'s check of its last result (compilation, whitelist, fidelity); its last '
    'file is previous_reconstructed and is already the base of your `patch`. Continue from it, keep every '
    'finished lemma, do not start from scratch, and complete the proof in one pass.')
# PIPE_TASK ADDENDUM 4: an idle Lean prover or back-translation is never asked for a half-finished answer;
# the call is handed to the escalation model (model_client.ESCALATION), which continues from the current file.
IDLE_ESCALATION_ROLES = {'lean_prover', 'back_translation'}
IDLE_ESCALATION_TASK = (
    'Escalation: the previous Lean prover stopped making progress on this proof (idle navigation) and did not '
    'finish. You take over the same task. Its last checked file is previous_reconstructed and is already the '
    'base of your `patch` (likewise its last fidelity file, if any). Continue from it, keep every finished '
    'lemma, do not start from scratch, and complete the proof in one pass.')
BACK_ESCALATION_TASK = (
    'Escalation: the previous back-translator stopped making progress (idle navigation). You take over the '
    'same task; previous_attempt, if present, is its last checked proposition. Continue from it.')
FINAL_PATCH_TASK = (
    'One-pass Lean stage: the Lean proof of this unit is complete. The Lean prover\'s summary of what it had '
    'to add is in final_patch.additions. Patch the paper ONCE from it: write each missing mathematical step '
    '(math_steps) into the proof at its place, in mathematical language; Lean-level details (lean_details) go '
    'into correspondence only, not into the paper. Keep everything else; there is no further Lean round. '
    'Change precise_statement only if the summary shows that it is wrong. Set report_handled to true. '
    'final_patch.findings lists places where the original Lean content (a project definition, lemma or the '
    'original theorem) does not read as its name, notation or the paper suggests (conventions, normalisation, '
    'stronger or weaker statements, boundary values, vacuous or redundant parts). Where the paper states or uses '
    'such a node, say in one sentence at that place what the Lean content actually is; do not restructure.')
CALL_RETRIES = 6  # failed model calls in a row before a unit pauses
NUDGE_LIMIT = 4   # check-ins per call on the escalation model before an idle unit pauses
NUDGE_NOTICE = ('Check-in from the runner ({reason}): your recent steps have not increased the number of clean '
                'declarations. Check whether you are repeating yourself. If you are, change approach: split the '
                'heavy step into smaller lemmas, try a different tactic or decomposition, or work on the fidelity '
                'file. If you are making progress the counter does not see (e.g. on the fidelity equivalence), '
                'simply continue.')
BACK_RETRIES = 3  # back-translation attempts when the proposition does not elaborate (translation errors)


class RunnerCheck:
    """The Lean prover's `check` (whole file) with its incremental `patch`."""
    def __init__(self, check, patch):
        self.check, self.patch = check, patch

    def __call__(self, code):
        return self.check(code)


IDLE_NOTICE = ('Idle navigation detected. Return your final answer now as the JSON object of your '
               'deliverable, without more navigation.')


def scan(paths):
    """Check both resolved locations and the path spelling before reading."""
    for path in paths:
        for candidate in (Path(path).absolute(), Path(path).resolve()):
            compiled_lean = candidate.is_relative_to(PROJECT) and LEAN_FILE.search(candidate.name)
            parts = candidate.parts[:-1] if compiled_lean else candidate.parts
            if any(CLEAN_PATH.fullmatch(part) for part in parts):
                raise ValueError(f'Forbidden input path (§6.4): {candidate}')


def read(path):
    scan([path])
    return json.loads(path.read_text())


def save(path, data):
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def dispatch_lock(run):
    with (run / 'dispatch.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def scheduler_lock(run):
    with ExitStack() as lifetime:
        with dispatch_lock(run):
            lock = lifetime.enter_context((run / 'run.lock').open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            ready = lifetime.enter_context((run / DISPATCH_READY).open('a'))
            fcntl.flock(ready, fcntl.LOCK_EX)
        try:
            yield
        finally:
            # Keep run.lock held until any in-flight sweep transaction finishes.
            with dispatch_lock(run):
                lifetime.close()


def initial_state():
    return dict(stage='arrive', inner=1, lean=1, returns=0, stale=0, serial=0,
                sessions={}, acknowledged=0)


def park_known(run, uid, state, claim, reason, db):
    """Persist the claim under the dispatch lock, with the store as the queue authority."""
    repo = store.Store()
    unit = repo.unit(uid, db)
    if unit['status'] == 'withdrawn':
        raise store.UnitWithdrawn(uid)
    if unit['status'] != 'active' or unit['used_units']:
        raise ValueError(f'{uid} is not active without decomposition edges')
    fields = dict(known_claim=claim, known_claim_reason=reason)
    repo.update_unit(uid, db=db, suspected_known=False, **fields)
    repo.set_provisional_folds(uid, None, db)
    db.execute("UPDATE units SET status='claimed_known' WHERE id=?", (uid,))
    path = run / 'units' / uid / 'state.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    save(path, state | fields)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run_paths(run, fixture):
    paths = [PROJECT, *target.NOTES, run / 'map/index.sqlite',
             run / 'map/uses.bin', run / 'store.sqlite', *INDEX.glob('*'),
             *model_client.PROMPTS.glob('*.md'), *model_client.SCHEMAS.glob('*.json'),
             *run.rglob('*')]
    if fixture:
        paths.append(fixture)
    scan(paths)
    # Check indexed source locations and resolve symlinks in the source tree.
    pending = [PROJECT / 'src', PROJECT / '.lake/build/lib/lean']
    while pending:
        directory = pending.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_symlink() or CLEAN_PATH.fullmatch(entry.name) and (
                        entry.is_dir() or LEAN_FILE.search(entry.name)):
                    scan([Path(entry.path)])
                if entry.is_dir(follow_symlinks=False):
                    pending.append(entry.path)
    index = run / 'map/index.sqlite'
    if not index.exists():
        index = INDEX / 'index.sqlite'
    with sqlite3.connect(index.as_uri() + '?mode=ro', uri=True) as db:
        forbidden = db.execute("SELECT name FROM sqlite_master WHERE name IN ('anchor','explanation','pin')").fetchall()
        if forbidden:
            raise ValueError(f'Forbidden index tables (§6.4): {forbidden}')
        for file, in db.execute('SELECT DISTINCT file FROM sources WHERE file IS NOT NULL'):
            if Path(file).is_absolute() or '..' in Path(file).parts:
                raise ValueError(f'Invalid indexed source path: {file}')
            scan([PROJECT / 'src' / file, PROJECT / '.lake/build/lib/lean' / Path(file).with_suffix('.ilean')])


def configure(run):
    nav.INDEX = pin.INDEX = run / 'map'
    store.DB = run / 'store.sqlite'
    return {**os.environ, 'RH_V2_RUN_MAP': str(nav.INDEX), 'RH_V2_RUN_STORE': str(store.DB)}


def existing_run(run_name):
    if not SAFE_ID.fullmatch(run_name):
        raise ValueError('Invalid run identifier')
    run = BASE / 'runs' / run_name
    files = [run / entry for entry in ('manifest.json', 'store.sqlite', 'map/index.sqlite', 'map/uses.bin')]
    if run.resolve() != run or any(not path.is_file() or not path.resolve().is_relative_to(run) for path in files):
        raise ValueError(f'Unknown run {run_name}')
    return run


def migrate_known_units(run):
    """Upgrade V2-K unit records while leaving ordinary checkpoints in place."""
    repo = store.Store()
    with repo.connect() as db:
        upgraded = []
        rows = db.execute("""
            SELECT id FROM units WHERE status='known' OR (
                json_type(record,'$.known_verification_history') IS NULL
                AND (record->>'known_verification' IS NOT NULL
                     OR (status='active' AND record->>'known_claim' IS NOT NULL)))
        """).fetchall()
        for uid, in rows:
            unit = repo.unit(uid, db)
            status = unit['status']
            previous = unit['known_verification']
            if status == 'known':
                db.execute('DELETE FROM known_folds WHERE unit=?', (uid,))
                source = (previous or {}).get('source', {})
                if source.get('kind') in {'paper', 'book'} and not previous.get('web_search_events'):
                    logging.warning('%s needs fresh literature verification because its old record lacks web events.', uid)
                    status = 'claimed_known'
                else:
                    upgraded.append((uid, unit['theorems'][0]))
                    status = 'known_confirmed'
            elif status == 'active' and unit['known_claim']:
                status = 'claimed_known'
            repo.update_unit(uid, db=db, suspected_known=False,
                             known_verification_history=[previous | {'time': previous.get('time')}] if previous else [])
            db.execute('UPDATE units SET status=? WHERE id=?', (status, uid))
        if upgraded:
            with nav.open_map(allow_lean=False, index=run / 'map') as proof:
                for uid, name in upgraded:
                    names, protected = known_subtree(proof, db, name, run / 'dependency-statistics')
                    repo.set_known_fold(uid, names, db)
                    for other in protected:
                        logging.warning('%s sits inside known result %s. Its dominator branch has been kept visible.',
                                        other, name)


def unpark(run_name, uid):
    if not UNIT_ID.fullmatch(uid):
        raise ValueError('Invalid unit identifier')
    run = existing_run(run_name)
    with dispatch_lock(run), (run / 'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        configure(run)
        migrate_known_units(run)
        repo = store.Store()
        with repo.connect() as db:
            unit = repo.unit(uid, db)
            if unit['status'] not in ('claimed_known', 'deduped'):
                raise ValueError(f'{uid} is not a claimed-known or deduped unit')
            directory = run / 'units' / uid
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / 'state.json'
            restored = (unit['restructure'] or {}).get('restore_status')
            if unit['status'] == 'deduped':
                db.execute('''
                    UPDATE units SET status=?, record=json_remove(record, '$.duplicate_of', '$.restructure') WHERE id=?
                ''', (restored or 'active', uid))
                release_withdrawn(run, uid, db)
                stage = 'done' if restored == 'skeleton' else 'arrive'
                summary = 'Released the duplicate reference and returned its withdrawn descendants to the queue'
            elif unit['branch_claim']:
                db.execute('''
                    UPDATE units SET status=?, record=json_remove(record,
                        '$.branch_claim', '$.known_claim', '$.known_claim_reason', '$.restructure') WHERE id=?
                ''', (restored or 'skeleton', uid))
                release_withdrawn(run, uid, db)
                stage, summary = 'done', 'Restored the skeleton and returned its withdrawn descendants to the queue'
            else:
                if path.exists():
                    state = read(path)
                    before = state.copy()
                    resume = state.get('resume_stage') if state['stage'] == 'paused' else state['stage']
                    old_verifier = resume == 'verify' and 'lean_answer' not in state
                    if old_verifier or resume == 'done' and state.get('outcome') == 'known':
                        # V2-K called its literature stage verify and closed it as known.
                        state.update(stage='arrive', retries={}, sessions={})
                    serial = state.pop('self_claim_serial', None)
                    if serial is not None and serial == state['serial']:
                        state.update(serial=serial + 1, sessions={})
                    state.pop('known_claim', None)
                    state.pop('known_claim_reason', None)
                    if state != before:
                        save(path, state)
                db.execute("UPDATE units SET status='active', record=json_remove(record, '$.restructure') WHERE id=?",
                           (uid,))
                release_withdrawn(run, uid, db)
                stage, summary = 'arrive', 'Returned to the main queue'
        append(directory / 'events.jsonl', dict(time=stamp(), role='human', stage=stage, round=1,
                                                action='unpark', summary=summary, tokens={}))
    return run


def release_withdrawn(run, owner, db):
    """Return the units withdrawn by `owner` to the queue; a V2-U terminal checkpoint
    gets back the state it had when the branch was cited."""
    for uid, in db.execute("SELECT id FROM units WHERE status='withdrawn' AND record->>'withdrawn_by'=?",
                           (owner,)).fetchall():
        directory = run / 'units' / uid
        previous = directory / WITHDRAWN_PREV
        if previous.exists() and (directory / 'state.json').exists() \
                and read(directory / 'state.json').get('stage') == 'withdrawn':
            save(directory / 'state.json', read(previous))
            previous.unlink()
    db.execute('''
        UPDATE units SET status='active', record=json_remove(record, '$.withdrawn_by', '$.withdrawn_reason')
        WHERE status='withdrawn' AND record->>'withdrawn_by'=?
    ''', (owner,))


def restore_provisional_folds(run):
    """Repair the store from saved approvals, including pre-upgrade checkpoints."""
    repo = store.Store()
    with repo.connect() as db:
        db.execute('DELETE FROM provisional_folds')
        for uid, in db.execute("SELECT id FROM units WHERE status='active'"):
            path = run / 'units' / uid / 'state.json'
            if path.is_file() and (plan := read(path).get('approved_plan')):
                repo.set_provisional_folds(uid, plan, db)


def manifest(run, args):
    path = run / 'manifest.json'
    mode = getattr(args, 'stage', DEFAULT_STAGE)
    if path.exists():
        data = read(path)
        if set(data.get('stages', [])) != STAGES:
            raise ValueError('Resume requires the original pipeline stage set')
        old_mode = data.get('stage', 'full')
        promote = old_mode == 'skeleton' and mode == 'write'
        if old_mode != mode and not promote:
            raise ValueError('Resume requires the original --stage mode')
        if data['lang'] != args.lang or data['mock_sha256'] != (digest(args.mock) if args.mock else None):
            raise ValueError('Resume requires the original language and mock fixture')
        role_config = dict(models=model_client.MODELS, efforts=model_client.EFFORTS)
        old_role_config = {key: data.get(key) for key in role_config}
        added = role_config['models'].keys() - (old_role_config['models'] or {}).keys()
        add_roles = added and added <= {'claim', 'verifier'} and old_role_config == {
            key: {role: value for role, value in values.items() if role not in added}
            for key, values in role_config.items()}
        model_change = old_role_config != role_config and getattr(args, 'accept_model_change', False)
        if model_change:
            add_roles = True
            # Other CLIs (or another effort) cannot resume these sessions: clear those of the changed roles.
            changed = {role for key, values in role_config.items() for role in values
                       if (old_role_config[key] or {}).get(role) != values[role]}
            changed |= {'editor'} if changed & {'editor', 'plan_review'} else set()
            for state_file in (run / 'units').glob('*/state.json'):
                unit_state = read(state_file)
                sessions = unit_state.get('sessions') or {}
                if unit_state.get('stage') not in {'done', 'withdrawn'} and changed & sessions.keys():
                    unit_state['sessions'] = {role: value for role, value in sessions.items() if role not in changed}
                    save(state_file, unit_state)
        back_hash = hashlib.sha256(model_client.BACK.encode()).hexdigest()
        if old_role_config != role_config and not (add_roles and (model_change or getattr(args, 'accept_revisions', False))):
            raise ValueError('Resume requires the original model and translation prompt configuration')
        if data['back_translation_prompt_hash'] != back_hash:
            if not getattr(args, 'accept_revisions', False):
                raise ValueError('Resume requires the original model and translation prompt configuration')
            # back_translation keeps no session across calls, so no session needs clearing.
            data.setdefault('revisions', []).append(dict(
                time=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                field='back_translation_prompt_hash', old=data['back_translation_prompt_hash'], new=back_hash))
            data['back_translation_prompt_hash'] = back_hash
            save(path, data)
        for key, directory in (('prompt_hashes', model_client.PROMPTS), ('schema_hashes', model_client.SCHEMAS)):
            current = {p.name: digest(p) for p in directory.iterdir() if p.is_file()}
            if data[key] != current:
                if not getattr(args, 'accept_revisions', False):
                    raise ValueError(f'Resume requires the original {directory.name} (or --accept-revisions)')
                changed = {Path(name).stem for name in data[key].keys() | current.keys()
                           if data[key].get(name) != current.get(name)}
                data.setdefault('revisions', []).append(dict(
                    time=datetime.datetime.now(datetime.timezone.utc).isoformat(), field=key,
                    old=data[key], new=current))
                data[key] = current
                save(path, data)
                # Resumed sessions keep stale instructions: clear the sessions of the roles whose
                # prompt or schema changed (plan_review shares the editor's Claude session).
                stale = changed | ({'editor'} if 'plan_review' in changed else set())
                for state_file in (run / 'units').glob('*/state.json'):
                    unit_state = read(state_file)
                    if mode == 'write' and 'write_plan' not in unit_state:
                        continue
                    sessions = unit_state.get('sessions') or {}
                    if unit_state.get('stage') not in {'done', 'withdrawn'} and stale & sessions.keys():
                        unit_state['sessions'] = {role: value for role, value in sessions.items() if role not in stale}
                        save(state_file, unit_state)
        if add_roles:
            data.setdefault('revisions', []).append(dict(
                time=datetime.datetime.now(datetime.timezone.utc).isoformat(), field='role_configuration',
                old=old_role_config, new=role_config))
            data.update(role_config)
            save(path, data)
        if promote:
            data.setdefault('revisions', []).append(dict(time=stamp(), field='stage', old=old_mode, new=mode))
            data['stage'] = mode
            save(path, data)
        return data
    if mode == 'write':
        raise ValueError('--stage write requires an existing skeleton run')
    (run / 'map').mkdir(exist_ok=True)
    for name in ('index.sqlite', 'uses.bin'):
        temporary = run / 'map' / (name + '.tmp')
        shutil.copyfile(INDEX / name, temporary)
        temporary.replace(run / 'map' / name)
    data = dict(stage=mode, stages=sorted(STAGES), models=model_client.MODELS,
                efforts=model_client.EFFORTS, lang=args.lang,
                prompt_hashes={p.name: digest(p) for p in model_client.PROMPTS.glob('*.md')},
                schema_hashes={p.name: digest(p) for p in model_client.SCHEMAS.glob('*.json')},
                back_translation_prompt_hash=hashlib.sha256(model_client.BACK.encode()).hexdigest(),
                map_index_hash=digest(run / 'map/index.sqlite'), graph_hash=digest(run / 'map/uses.bin'),
                code_git_hash=subprocess.check_output(
                    ['git', 'rev-parse', 'HEAD'], cwd=BASE, text=True).strip(),
                mock_sha256=digest(args.mock) if args.mock else None,
                library_versions={}, pin_log=[], doors=[])
    save(path, data)
    return data


def refresh_manifest(run, data):
    with store.Store().connect() as db, nav.open_map() as proof:
        data['library_versions'] = {table: dict(db.execute(
            f'SELECT name,max(version) FROM {table} GROUP BY name')) for table in store.LIBRARIES}
        data['pin_log'] = pin.pin_history(proof)
        doors = {}
        for event in data['pin_log']:
            if event['kind'] == 'door' and event['action'] == 'pin':
                doors[event['name']] = event
            else:
                doors.pop(event['name'], None)
        data['doors'] = list(doors.values())
    data['sync_needed'] = sync_flags(run)
    save(run / 'manifest.json', data)


def remove_door(run_name, theorem):
    run = existing_run(run_name)
    with (run / 'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = read(run / 'manifest.json')
        configure(run)
        event = pin.unpin_door(theorem)
        refresh_manifest(run, data)
    return event


def review_plan(theorem, plan, grade, edited_library=(), *, external=(), shell_external=None,
                editor_unit=None, field_source=None, grades=(), allow_lean=True,
                advisory_notes=None, owner=None, previous_plan=None, leaf=False):
    """Normalize grades and check coverage, linked units, and library writes."""
    plan = deepcopy(plan)
    errors = []
    external_names = {item['name'] for item in external}
    external_names.update(item['name'] for items in (shell_external or {}).values() for item in items)
    with nav.open_map() as proof:
        def normalize(name, allow_external=False):
            if allow_external and name in external_names:
                return name  # A full library name: never suffix-match it against project short names.
            try:
                return proof.label(proof.resolve(name))
            except ValueError as error:
                if not allow_external or not str(error).startswith('Unknown declaration'):
                    errors.append(str(error))
                return name

        for key in ('children', 'existing'):
            for item in plan[key]:
                item['name'] = normalize(item['name'])
        plan['references'] = [normalize(name, True) for name in plan['references']]
        for entry in (*plan['library'], *edited_library):
            entry['name'] = normalize(entry['name'], True)
        for row in plan['rows']:
            row['name'] = normalize(row['name'], row['name'] in external_names)
            if 'target' in row:
                row['target'] = normalize(row['target'])
        grades_by_name = {normalize(item['name']): item['importance'] for item in grades}
        claims = {item['name']: item['known_claim'] for item in (previous_plan or {}).get('children', ())
                  if 'known_claim' in item}
        for child in plan['children']:
            child['importance'] = grades_by_name.get(child['name'], child['importance'])
            if child['name'] in claims:
                child.setdefault('known_claim', claims[child['name']])
    if errors:
        return plan, errors
    grade_one = {x['name']: x for x in plan['children'] if x['importance'] == 1}
    plan['children'] = [x for x in plan['children'] if x['name'] not in grade_one]
    plan['library'].extend(dict(name=n, library='theorems', text=x['precise_statement'])
                           for n, x in grade_one.items() if n not in {e['name'] for e in plan['library']})
    for row in plan['rows']:
        if row.get('target') in grade_one and row['destination'] == 'child_unit':
            row.update(destination='theorem_library')
            row.pop('target')
    names = [x['name'] for x in plan['children'] + plan['existing']]
    if (leaf or grade == LEAF_GRADE) and plan['children']:
        errors.append(LEAF_ERROR)
    if len(names) != len(set(names)):
        errors.append('Duplicate used unit')
    with store.Store().read() as db:
        active = {name for name, in db.execute('SELECT name FROM unit_names')}
        before = {name: lib for name, lib in db.execute('SELECT name,library FROM library_names')}
        repo = store.Store()
        existing_records = [repo.unit(row[0], db) for name in set(names) & active
                            if (row := db.execute('SELECT unit FROM unit_names WHERE name=?', (name,)).fetchone())]
        library_names = set(plan['references']) | {row['name'] for row in plan['rows']}
        stored_entries = [repo.history(name, db)[-1] for name in library_names & before.keys()]
        for entry in edited_library:
            if before.get(entry['name']) == entry['library']:
                current = repo.history(entry['name'], db)[-1]
                if entry.get('version') != current['version']:
                    errors.append(f'Library revision of {entry["name"]} requires version {current["version"]}')
                if current['status'] == 'needs_review' and current['unit'] != editor_unit:
                    errors.append(f'Unit {current["unit"]} owns the review of {entry["name"]}')
    for entry in (*plan['library'], *edited_library):
        name, library = entry['name'], entry['library']
        if library != 'definitions' and not (entry['text'] or '').strip():
            errors.append(f'Missing {library} text for {name}')
        if name in before and before[name] != library:
            errors.append(f'Library kind mismatch for {name}: stored in {before[name]}')
    for source in (plan, field_source or {}):
        for field in ('statement', 'precise_statement', 'core_idea', 'proof_outline'):
            if field in source:
                try:
                    human(source[field])
                except ValueError as error:
                    errors.append(f'{field}: {error}')
    for item in (*plan['children'], *existing_records, *plan['library'], *edited_library, *stored_entries):
        for field in ('statement', 'precise_statement', 'text', 'human_name'):
            try:
                human(item.get(field))
            except ValueError as error:
                errors.append(f'{item.get("name", item.get("id"))} {field}: {error}')
    # A competing parent may activate a draft during this unit.
    activated = [x for x in plan['children'] if x['name'] in active]
    if activated:
        found = {x['name'] for x in activated}
        plan['existing'].extend({k: x[k] for k in ('name', 'role')} for x in activated)
        plan['children'] = [x for x in plan['children'] if x['name'] not in found]
        for row in plan['rows']:
            if row.get('target') in found and row['destination'] == 'child_unit':
                row['destination'] = 'existing_unit'
    errors.extend(f'{x["name"]} is not an established unit yet (it may be a draft of another unit still in progress), '
                  'so it cannot be listed under existing. Make it a new child of this unit instead; if another parent '
                  'establishes it first, yours becomes a reference automatically.'
                  for x in plan['existing'] if x['name'] not in active)
    with nav.open_map() as proof:
        children = [x['name'] for x in plan['children']]
        existing = [x['name'] for x in plan['existing']]
        result = coverage.check(proof, theorem, dict(children=children, existing=existing, rows=plan['rows']),
                                external=external, shell_external=shell_external, owner=owner,
                                advisory=advisory_notes is not None)
        if advisory_notes is not None:
            advisory_notes.extend(result['notes'])
        errors.extend(result['errors'])
        root = proof.resolve(theorem)
        target_ids = {proof.resolve(name) for name in existing}
        reachable = coverage.reachable(proof, [root], target_ids) - {root}
        errors.extend(f'Existing unit outside the strict dependency closure of {theorem}: {proof.label(node)}'
                      for node in target_ids - reachable)
        allowed_names = {*plan['references'], *(e['name'] for e in (*plan['library'], *edited_library))}
        if missing_units := (set(plan['references']) & active) - set(existing):
            errors.extend(f'Reference to active unit must also be listed in existing: {name}'
                          for name in sorted(missing_units))
        allowed = lean_verify.admissible(proof, theorem, allowed_names, set())
        indexed_library = {name for name in allowed_names if proof.query(
            'SELECT 1 FROM decl WHERE name=? AND project=0', name).fetchone()}
        allowed.update(indexed_library)
        external_library = {name for name in allowed_names - allowed if not proof.query(
            'SELECT 1 FROM decl WHERE name=?', name).fetchone()}
        if external_library:
            allowed.update(external_library & external_names)
            if allow_lean:
                try:
                    allowed.update(mathlib_check(sorted(external_library - external_names)))
                except ValueError as error:
                    errors.append(f'Could not resolve library names: {str(error).splitlines()[0]}')
        errors.extend(f'Outside strict dependency closure: {name}' for name in sorted(allowed_names - allowed))
        shells = {row['name'] for row in result['rows'] if row['destination'] == 'shell'}
        proposals = {proof.resolve(name) for name in allowed - external_library - indexed_library}
        wrapped = coverage.wrappers(proof, target_ids | {proof.resolve(name) for name in children}, proposals)
        blocked = allowed_names & (shells | {proof.label(node) for node in wrapped})
        errors.extend(f'Shell cannot be used as a reference or library entry: {name}' for name in sorted(blocked))
    plan['rows'] = result['rows']
    library = before | {e['name']: e['library'] for e in (*plan['library'], *edited_library)}
    for row in plan['rows']:
        if row['destination'] in ('theorem_library', 'bookkeeping') and library.get(row['name']) != DEST_LIBRARY[row['destination']]:
            errors.append(f'Missing {row["destination"]} entry: {row["name"]}')
    return plan, errors


def human(text):
    # The prover schema carries no implementation metadata. Reject obvious fenced Lean.
    if re.search(r'```(?:lean|lean4)\b', text or '', re.I):
        raise ValueError('Lean source in a human-only field')
    return QUOTED_LEAN.sub('', text) if text else text


def definition_material(entry):
    text = human(entry['text'])
    name = human(entry.get('human_name'))
    if not name:
        # Older entries store their human name and meaning together, or have
        # just a description. Retain that description when there is no label.
        name = re.split(r'[:：]|是指|指的是| means | is ', text, maxsplit=1)[0].strip()
    return dict(name=name, definition=text)


def library_text(entry):
    name, text = entry.get('human_name'), entry['text']
    if name and entry['library'] == 'definitions' and text and definition_material(entry | {'human_name': None})['name'] != name:
        return f'{name}：{text}'
    return text


def literature_file(file):
    module = (file or '').removesuffix('.lean').replace('/', '.')
    return any(module.startswith(prefix) for prefix in target.LITERATURE_MODULES)


def references_by_file():
    """REFERENCES.md of the Lean project: module path (Lib/A/B) -> citations listed for it."""
    path = Path(PROJECT) / 'REFERENCES.md'
    table = {}
    if not path.is_file():
        return table
    for line in path.read_text().splitlines():
        cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
        if len(cells) != 3 or cells[0] in {'citation', ''} or set(cells[0]) <= {'-'}:
            continue
        for module in re.findall(r'`([^`]+)`', cells[2]):
            table.setdefault(module, []).append(f'{cells[0]} ({cells[1]})')
    return table


def own_code_sizes(proof, nodes):
    """Lines of src/New code reachable only through each node: the node and its dominator-tree
    descendants, stopping at units, other library entries, Lib and Mathlib (not counted)."""
    with store.Store().connect() as db:
        stop = {name for (name,) in db.execute('SELECT name FROM unit_names')}
        stop |= {name for (name,) in db.execute('SELECT name FROM library_names')}
    children, info = {}, {}
    for node, parent, own, name, file in proof.query(
            'SELECT dom.id,dom.parent,dom.own,decl.name,decl.file FROM dom JOIN decl USING(id)'):
        children.setdefault(parent, []).append(node)
        info[node] = (own or 0, name, file or '')
    sizes = {}
    for start in nodes:
        total, todo = 0, [start]
        while todo:
            node = todo.pop()
            own, name, file = info.get(node, (0, None, ''))
            if node != start and name in stop or not file.startswith('New/'):
                continue
            total += own
            todo.extend(children.get(node, ()))
        sizes[start] = total
    return sizes


def appendix_scope(plan):
    """Theorem-library entries the unit's proof cites, split by where their Lean code lives.

    Project-new code (outside target.LITERATURE_MODULES) gets an appendix statement + proof and a
    level 1/2; literature code is cited only (level 0) with its sources from REFERENCES.md.
    Units (sub-units, existing units) are never theorem-library rows, so they are excluded.
    """
    _, entries = related(plan)
    names = {row['name'] for row in plan['rows'] if row['destination'] == 'theorem_library'}
    names |= {name for name, entry in entries.items() if entry.get('library') == 'theorems'}
    names = {name for name in names if not re.search(r'\._(proof|simp)_\d', name)}
    citations = references_by_file()
    scope = []
    with nav.open_map() as proof:
        for name in sorted(names):
            try:
                node = proof.resolve(name)
            except ValueError:
                continue
            row = proof.query('SELECT s.file FROM sources s WHERE id=?', node).fetchone()
            file = row[0] if row else None
            if not file:
                continue  # Mathlib or generated: not a library entry with project code
            literature = literature_file(file)
            item = dict(name=name, source_file=file, kind='literature' if literature else 'new',
                        library_text=(entries.get(name) or {}).get('text'))
            if literature:
                item['citations'] = citations.get(file.removesuffix('.lean'), [])
            scope.append(item | dict(node=node))
        sizes = own_code_sizes(proof, [item['node'] for item in scope])
    for item in scope:
        item['code_lines'] = sizes[item.pop('node')]
    return scope


def mark_already_proved(scope, uid):
    """Scope items whose appendix proof another unit already wrote back to the theorem library
    (store.appendix_results) get `already_proved`: the writer cites them instead of re-proving.
    A reviewed level-2 entry is cited as a pending concept unit."""
    names = {item['name'] for item in scope}
    with store.Store().read() as db:
        try:
            done = store.Store().appendix_done(names, db, exclude_unit=uid)
        except sqlite3.OperationalError:  # store without the table yet
            done = {}
    marked = []
    for item in scope:
        if item['name'] in done and item['kind'] == 'new':
            proved = done[item['name']]
            item = item | dict(already_proved=dict(
                unit=proved['unit'], level=proved['level'], statement=proved['statement'],
                pending_concept_unit=proved['level'] == 2 and proved['review'] == 'reviewed'))
        marked.append(item)
    return marked


def render_appendix(appendix, lang='en'):
    """Entries in the editor's order, numbered A.1, A.2, ... over all entries (level 0 included),
    matching the Lemma A.n labels the editor uses in the paper (prompt: transcription mode)."""
    zh = lang == 'zh'
    parts = ['## ' + ('附录' if zh else 'Appendix')]
    for index, entry in enumerate(appendix, 1):
        head = (f'### A.{index} (level {entry["level"]}: {entry["reason"]})' if entry['level'] >= 1
                else f'### A.{index} (level 0, ' + ('引用' if zh else 'cited') + ')')
        tail = (f'*{"证明" if zh else "Proof"}.* {entry["proof"]}' if entry['level'] >= 1 and entry['proof'].strip()
                else f'*{"已证" if zh else "Proved elsewhere"}:* {entry["reason"]}' if entry['level'] >= 1
                else f'*{"引用" if zh else "Cited"}:* {entry["reason"]}')
        parts.append(f'{head}\n\n{entry["statement"]}\n\n{tail}')
    return '\n\n'.join(parts)


def related(plan, edited_library=()):
    with store.Store().connect() as db:
        uses = []
        for item in plan['existing']:
            row = db.execute('SELECT unit FROM unit_names WHERE name=?', (item['name'],)).fetchone()
            if row:
                uses.append(store.Store().unit(row[0], db))
        entries = {name: history[-1] for name in {
            *plan['references'], *(row['name'] for row in plan['rows'] if row['destination'] in DEST_LIBRARY)
        } if (history := store.Store().history(name, db))}
    entries.update({entry['name']: entry for entry in (*plan['library'], *edited_library)})
    return uses, entries


def merged_layer(uid):
    """Theorems of units whose layer was merged into this one, and the units they use.

    A merged unit keeps its Lean entry and edges. Its own layer now belongs to the unit it
    was merged into, so that unit may cite what the merged unit used.
    """
    repo = store.Store()
    names = set()
    with repo.read() as db:
        pending = [row for row, in db.execute(
            "SELECT id FROM units WHERE status='merged' AND record->>'merged_into'=?", (uid,))]
        seen = set(pending)
        while pending:
            merged = repo.unit(pending.pop(), db)
            names.add(merged['theorems'][0])
            for target in merged['used_units']:
                used = repo.unit(target, db)
                if used['kind'] == store.SECTION:
                    continue
                names.add(used['theorems'][0])
                if used['status'] == 'merged' and target not in seen:
                    seen.add(target)
                    pending.append(target)
    return names


def validate_answer(role, answer):
    if isinstance(answer, list) and (nav_answer := json_repair.as_nav(answer)):
        answer = nav_answer  # a bare command list instead of {"nav": [...]}
    if role == 'prover' and isinstance(answer, dict) and isinstance(answer.get('gaps'), list):
        answer = answer | {'gaps': [model_client.normalize_gap(gap) for gap in answer['gaps']]}
    answer = model_client.normalize_report(role, answer)
    try:
        Draft202012Validator(model_client.schema(role)).validate(answer)
    except ValidationError as error:
        if model_client.schema(role).get('oneOf'):
            # report the branch the reply aimed at, not whichever branch jsonschema ranks best
            raise ValidationError(model_client.describe_violation(role, answer, error)) from error
        raise
    return answer


class Unit:
    def __init__(self, run, uid, args, environment, fixture):
        self.run, self.uid, self.args, self.env, self.fixture = run, uid, args, environment, fixture
        self.directory = run / 'units' / uid
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path = self.directory / 'state.json'
        repo = store.Store()
        with repo.read() as db:
            self.unit = repo.unit(uid, db)
        self.state = read(self.path) if self.path.exists() else initial_state()
        self.theorem, = self.unit['theorems']

    @property
    def unit_stage(self):
        """The stage this unit runs in. A writing run is the furthest stage allowed: a unit that has no
        skeleton yet (created or reopened after the run moved to writing, e.g. by refine) builds its
        skeleton first; once it closes as `skeleton`, the next dispatch starts writing it."""
        stage = getattr(getattr(self, 'args', None), 'stage', DEFAULT_STAGE)
        unit, state = getattr(self, 'unit', None) or {}, getattr(self, 'state', None) or {}
        if stage == 'write' and 'write_plan' not in state and unit.get('status') == 'active':
            return 'skeleton'
        return stage

    @property
    def skeleton_mode(self):
        return self.unit_stage == 'skeleton'

    def after_prover(self):
        return 'close' if self.skeleton_mode else 'editor'

    @property
    def transcribe(self):
        return self.write_mode and bool(read(self.run / 'manifest.json').get('transcribe'))

    @property
    def one_pass(self):
        return not getattr(getattr(self, 'args', None), 'lean_rounds', False)

    @property
    def write_mode(self):
        return self.unit_stage == 'write'

    def start_writing(self):
        # The store has the accepted plan after any draft-to-existing rebinding at close.
        plan = {key: self.unit[key] for key in ('statement', 'precise_statement', 'core_idea',
                'proof_outline', 'children', 'existing', 'references', 'rows', 'library')}
        plan['rows'] = plan['rows'] or self.unit['coverage']
        with nav.open_map() as proof:
            _, original = proof.full_source(proof.resolve(self.theorem))
            skel = lean_verify.skeleton(original, self.theorem)
        if not (self.directory / 'observation.json').exists():
            self.writes('observation.json', observation(
                self.uid, stats_cache=self.run / 'dependency-statistics', role=None))
        inspect(self.run)
        previous_alarms = sum(alarm['unit'] == self.uid for alarm in records(self.run / 'alarms.jsonl'))
        self.checkpoint('editor', write_plan=plan, skeleton=skel, lean=1, stale=0,
                        sessions={}, sent={}, retries={}, scheduler_started=True, acknowledged=previous_alarms)
        # The unit's last model output is from the skeleton stage (hours old), so the monitor
        # flags it `silent` as soon as it is active again, before the first editor call starts.
        # That alarm describes the copied history, not this run: acknowledge it.
        inspect(self.run)
        self.checkpoint('editor', acknowledged=sum(alarm['unit'] == self.uid for alarm in records(self.run / 'alarms.jsonl')))

    def stage_round(self):
        stage = self.state['stage']
        if stage == 'plan_review':
            return self.state.get('review_round', 0) + 1
        return self.state['lean'] if stage in LEAN_STAGES else self.state['inner']

    def event(self, action, summary, role='program', tokens=None, **data):
        append(self.directory / 'events.jsonl', dict(time=stamp(), role=role, stage=self.state['stage'],
               round=self.stage_round(), action=action, summary=summary, tokens=tokens or {}, **data))

    def writes(self, name, value):
        path = self.directory / name
        if isinstance(value, str):
            temp = path.with_suffix(path.suffix + '.tmp')
            temp.write_text(value)
            temp.replace(path)
        else:
            save(path, value)
        self.event('write', f'Wrote {name}', path=name)
        return path

    def store_status(self):
        with store.Store().read() as db:
            row = db.execute('SELECT status FROM units WHERE id=?', (self.uid,)).fetchone()
        return row[0] if row else None

    def stop_if_withdrawn(self):
        """V2-U: the store is the authority. A unit withdrawn under a cited branch while this
        worker held it never writes another checkpoint over the withdrawal."""
        if self.store_status() == 'withdrawn':
            raise store.UnitWithdrawn(self.uid)

    def checkpoint(self, stage=None, **fields):
        if stage:
            fields['stage'] = stage
        approval_changed = ('approved_plan' in fields
                            and fields['approved_plan'] != self.state.get('approved_plan'))
        # Check and write under the dispatch lock, which the withdrawal also holds.
        with dispatch_lock(self.run):
            self.stop_if_withdrawn()
            self.state.update(fields)
            if approval_changed:
                repo = store.Store()
                with repo.connect() as db:
                    repo.set_provisional_folds(self.uid, fields['approved_plan'], db)
                    save(self.path, self.state)
            else:
                save(self.path, self.state)
        self.event('checkpoint', 'Wrote stage checkpoint', path='state.json')

    def navigate(self, role, args, serial, step, index):
        if self.write_mode and args[0] == 'door':
            return dict(args=args, output='Map exits are fixed during --stage write.')
        env = self.env
        if args[0] in {'note', 'door'}:
            env = self.env | dict(RH_V2_NAV_RUN=self.run.name, RH_V2_NAV_UNIT=self.uid,
                                  RH_V2_NAV_REQUEST=f'{role}:{serial}:{step}:{index}')
        if args[0] == 'door':
            env['RH_V2_NAV_STATE'] = str(self.path)
        if args[0] != 'note':
            log_args = (args if args[0] not in {'check', 'patch'} or len(args) < 2
                        else [args[0], hashlib.sha256(args[1].encode()).hexdigest()])
            self.event('nav', ' '.join(log_args), role, args=log_args)
        check = dict(lean_prover=self.check_lean, back_translation=self.check_proposition).get(role)
        if role == 'lean_prover':
            check = RunnerCheck(self.check_lean, self.patch_lean)
        refusal = self.target_refusal(role, args)
        try:
            if refusal:
                raise ValueError(refusal)
            result = model_client.navigate(role, args, env, check, self.lookup_names)
        except ValueError as error:
            result = dict(args=args, output=str(error))
        output = result['output']
        if role == 'back_translation' and args[0] == 'find' and not refusal:
            result['output'] = output = self.hide_target(output)
        if role == 'back_translation' and args[0] == 'mathlib' and isinstance(output, dict):
            # `#check` resolves short names through the scope's open namespaces: judge the result.
            hidden = self.hidden_names()
            result['output'] = output = {
                name: ('REFUSED: target theorem' if isinstance(text, str) and text.split()
                       and lean_inputs.is_forbidden(text.split()[0].split('.{')[0], hidden) else text)
                for name, text in output.items()}
        if isinstance(output, str) and output.startswith(('REFUSED:', 'Navigation request outside')):
            # A request for the target's own code or statement is an outside read; an unknown
            # command (a hallucinated bash or file tool) is only a refused navigation step.
            # (The back-translator is told why a target lookup is refused; that is not a read.)
            reading = args[0] == 'proof'
            if args[0] not in model_client.NAV | model_client.RUNNER_NAV:
                result['output'] = output = (output + f'. There is no `{args[0]}` tool: you have no tools and no '
                                             'files. Navigate only by replying {"nav": [["command", "argument"]]} '
                                             'with the commands listed in your instructions.')
            self.event('outside_read' if reading else 'nav_refused', 'Navigation refused', role,
                       path=' '.join(args)[:300])
        if args[0] == 'note' and isinstance(output, dict):
            note = output['note']
            if not any(event.get('note', {}).get('id') == note['id']
                       for event in records(self.directory / 'events.jsonl')):
                self.event('note', f'Noted {note["target"]}', role, note=note)
        return result

    def lookup_names(self, names):
        """Statements by #check in the skeleton's environment, cached per run (lean-checks.sqlite)."""
        skel = self.state.get('skeleton')
        if not skel or not names:
            return {}
        self.event('compile_start', 'Looking up statements with #check')
        found = lean_verify.check_names(self.directory, skel, names, self.run / 'lean-checks.sqlite')
        self.event('compile', 'Lean #check lookup', check='names', primary=False, first_error='',
                   errors=sum(value is None for value in found.values()), sorries=0, signature='')
        return found

    def hidden_names(self):
        return lean_inputs.forbidden(self.theorem, self.state.get('skeleton'))

    def target_refusal(self, role, args):
        """The back-translator must not read the target's Lean statement (nor its helpers)."""
        if role != 'back_translation' or args[0] not in {'stmt', 'def', 'find', 'mathlib'}:
            return None
        hidden = self.hidden_names()
        names = list(args[1:])
        if args[0] in {'stmt', 'def', 'mathlib'}:
            with nav.open_map() as proof:
                for name in args[1:]:
                    try:
                        names.append(proof.label(proof.resolve(name)))
                    except ValueError:
                        pass
        if args[0] == 'find':
            return None  # results are filtered instead
        if any(lean_inputs.is_forbidden(name, hidden) for name in names):
            return 'REFUSED: target theorem — its Lean statement is what you are translating independently'
        return None

    def hide_target(self, output):
        hidden = self.hidden_names()
        try:
            data = json.loads(output) if isinstance(output, str) else output
        except ValueError:
            return output
        if isinstance(data, list):
            data = [item for item in data
                    if not (isinstance(item, dict) and lean_inputs.is_forbidden(item.get('name'), hidden))]
            return json.dumps(data, ensure_ascii=False, indent=2)
        return output

    def lean_role_inputs(self, plan, editor):
        uses, entries = related(plan, editor['library'])
        with nav.open_map() as proof:
            dependencies, definitions = lean_inputs.dependencies(
                proof, self.theorem, plan, uses, entries, self.lookup_names, skel=self.state['skeleton'])
        # The exact signature in the project environment (section variables included) for every
        # dependency; the source header stays for project declarations whose text differs.
        checked = self.lookup_names([item['name'] for item in dependencies])
        for item in dependencies:
            statement = checked.get(item['name'])
            if statement and statement != item['lean_statement']:
                if not item['lean_statement'].startswith('UNAVAILABLE') and not item.get('source'):
                    item['source_statement'] = item['lean_statement']
                item['lean_statement'] = statement
        return dependencies, definitions

    def standard_tools(self, plan, dependencies, definitions=()):
        """The citable declarations used anywhere in the target's hidden original proof.

        The hidden region is the target and its hidden helper declarations (auxiliaries under its
        name, private declarations, shells). Listed are the declarations that region uses and the
        prover may cite: Mathlib / Lean core, library entries of the store (theorem, definition and
        bookkeeping libraries) and Lib background declarations (files under Lib/), each with its
        #check signature and, for library entries, the human statement. Computed once per unit
        (standard-tools.json). Hidden helpers themselves (names, statements, proof text) are never
        listed unless they are library entries."""
        path = self.directory / 'standard-tools.json'
        if path.exists():
            tools = read(path)['tools']
        else:
            shells = sorted({row['name'].split('@')[0] for row in plan['rows'] if row['destination'] == 'shell'})
            original = self.state['skeleton']['original']
            with store.Store().connect() as db:
                library = dict(db.execute('SELECT name,library FROM library_names'))
            # Library entries that would count as hidden helpers are citable: they stop the walk.
            stops = sorted(name for name in library
                           if name.startswith(original + '.') or name in shells)
            with nav.open_map() as proof:
                roots = lean_verify.project_roots(proof)
            self.event('compile_start', 'Collecting the standard tools of the hidden original proof')
            try:
                region, found, project = lean_verify.standard_tools(
                    self.directory, self.state['skeleton'], roots, shells=shells, stops=stops)
            except Exception as error:  # the toolbox is a hint: never let it stop the unit
                self.event('compile', 'Lean standard-tools collection', check='standard-tools', primary=False,
                           first_error=str(error)[:300], errors=1, sorries=0, signature='')
                return []
            citable = []
            with nav.open_map() as proof:
                for item in project:
                    row = proof.query('SELECT file FROM decl WHERE name=? AND project=1', item['name']).fetchone()
                    if item['name'] in library:
                        origin = LIBRARY_DEST.get(library[item['name']], 'library')
                    elif row and row[0] and row[0].startswith('Lib/'):
                        origin = 'lib_background'
                    else:
                        continue  # units, plan gaps and other project code: not a standard tool
                    citable.append(dict(item, origin=origin))
            with store.Store().connect() as db:
                for item in citable:
                    if item['name'] in library and (history := store.Store().history(item['name'], db)):
                        entry = history[-1]
                        if entry.get('text') or entry.get('human_name'):
                            item['human'] = lean_inputs.library_human(entry)
            found = [dict(item, origin='mathlib') for item in found]
            signatures = self.lookup_names([item['name'] for item in citable + found])
            rank = {'theorem_library': 0, 'definition_library': 1, 'bookkeeping': 2, 'library': 2,
                    'lib_background': 3, 'mathlib': 4}
            tools = [dict(name=item['name'], origin=item['origin'], kind=item['kind'], uses=item['uses'],
                          lean_statement=signatures[item['name']], **({'human': item['human']} if item.get('human') else {}))
                     for item in sorted(citable, key=lambda item: rank[item['origin']]) + found
                     if signatures.get(item['name'])]
            self.writes('standard-tools.json', dict(region_declarations=region, tools=tools))
            self.event('compile', 'Lean standard-tools collection', check='standard-tools', primary=False,
                       first_error='', errors=0, sorries=0, signature='')
        listed = {item['name'] for item in (*dependencies, *definitions)}
        hidden = self.hidden_names()
        # Defensive: a name under the target is only shown when it is a library entry.
        return [item for item in tools if item['name'] not in listed
                and (item['origin'] in LIBRARY_DEST.values() or not lean_inputs.is_forbidden(item['name'], hidden))]

    def model(self, role, payload):
        serial = self.state['serial']
        nav_payload = []
        limited_navigation = role not in {'splitter', 'plan_review'}
        claude = role in {'plan_review', 'editor'} and role in model_client.CLAUDE_ROLES
        session_role = 'editor' if claude else role
        session = self.state['sessions'].get(session_role)
        introduce_prompt = bool(session and claude and self.state.get('author_role') != role)
        fingerprints = {key: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
                        for key, value in payload.items()}
        sent = self.state.get('sent', {}).get(role, {})
        delta = {key: value for key, value in payload.items()
                 if not session or introduce_prompt or role == 'plan_review'
                 or key in {'plan_feedback', 'structural_gaps', 'coverage_notes'}
                 or sent.get(key) != fingerprints[key]}
        if session and role != 'plan_review':
            delta['update'] = dict(stage=self.state['stage'], inner=self.state['inner'], lean=self.state['lean'],
                                   retries=self.state.get('retries', {}))
        step = 0
        detector = idle.IdleDetector() if limited_navigation else None
        refused_after_notice = 0
        last_check = None
        while True:
            journal = self.directory / f'call-{serial}-{role}-{step}.json'
            if journal.exists():
                cached = read(journal)
                answer, session = cached['answer'], cached['session']
            else:
                self.event('start', f'{role} model call', role)
                if self.fixture is not None:
                    key = f'{self.uid}:{self.state["stage"]}:{role}'
                    if self.state.get('coverage_errors') and role == 'splitter':
                        key = f'{key}:retry' if f'{key}:retry' in self.fixture else key
                    elif role == 'splitter' and self.state.get('plan_feedback') is not None:
                        key = f'{key}:revision' if f'{key}:revision' in self.fixture else key
                    answer = self.fixture.get(f'{key}:nav:{step}')
                    if answer is None:
                        answer = self.fixture[key]
                    if isinstance(answer, list):
                        attempt = self.stage_round()
                        answer = answer[min(attempt - 1, len(answer) - 1)]
                    answer = validate_answer(role, answer)
                    session = session or f'mock-{self.uid}-{session_role}'
                    tokens = {}
                else:
                    sandbox = model_client.sandbox_path(self.run, self.uid, session_role)
                    format_error = None
                    for retry in range(CALL_RETRIES):
                        try:
                            self.event('call_start', f'{role} CLI started', role)
                            call_payload = delta if step == 0 else {'navigation_results': nav_payload}
                            if format_error and session:
                                call_payload = {'format_error': (
                                    'Your previous reply could not be accepted (' + format_error + '). '
                                    'Reply again with your COMPLETE result as ONE JSON object. '
                                    'Include every required field for the response type you choose. '
                                    'No prose, no code fences.')}
                            try:
                                answer, session, tokens = model_client.call(
                                    role, call_payload, session, sandbox, self.args.lang,
                                    lambda *a, **kw: self.event(*a, role=role, **kw),
                                    f'read-{serial}-{step}-{retry}.log', introduce_prompt=introduce_prompt and step == 0)
                            finally:
                                self.event('call_end', f'{role} CLI finished', role)
                            answer = validate_answer(role, answer)
                            break
                        except (RuntimeError, ValidationError, ValueError) as error:
                            message = str(error)
                            if isinstance(error, ValidationError):
                                from jsonschema.exceptions import best_match
                                if isinstance(error.__cause__, ValidationError):
                                    detail = error.message[:700]  # describe_violation named the fields
                                else:
                                    best = best_match([error, *error.context]) if error.context else error
                                    where = '/'.join(str(x) for x in best.absolute_path) or 'top level'
                                    detail = (best.message[:240] + ' at ' + where)
                                    if best.validator == 'additionalProperties' or 'required' in best.message:
                                        detail = best.message[:240]
                                format_error = 'schema violation: ' + detail
                                message = 'schema violation: ' + detail
                            self.event('retry', message.splitlines()[0][:500], role)
                            if 'could not be repaired as JSON' in message:
                                format_error = message.split('JSON:', 1)[-1].strip()[:300]
                                found = re.search(r'session ([^)\s]+)\)', message)
                                if found and found[1] != 'None':
                                    session = found[1]
                            inspect(self.run)
                            if self.pause_if_needed():
                                raise Paused
                            if retry == CALL_RETRIES - 1:
                                self.pause(f'Paused after {CALL_RETRIES} failed {role} calls: {message.splitlines()[0][:200]}')
                                raise Paused
                            time.sleep(min(2 ** retry * 5, 120))  # transient CLI/network failures usually clear
                self.writes(journal.name, dict(answer=answer, session=session, tokens=tokens))
                if 'nav' in answer:
                    self.event('result', f'{role} requested navigation', role, tokens)
                else:
                    counters = {}
                    if role == 'prover':
                        counters = {f'{kind}_gaps': sum(gap['kind'] == kind for gap in answer['gaps'])
                                    for kind in ('structural', 'detail')}
                    if role == 'plan_review':
                        counters['decision'] = answer['decision']
                    if (role == 'editor' and self.state.get('report', {}).get('passed')
                            and answer.get('report_handled')):
                        counters['successful_reconfirmation'] = True
                    self.event('output', f'{role} returned its deliverable', role, tokens,
                               digest=hashlib.sha256(json.dumps(answer, sort_keys=True).encode()).hexdigest(), **counters)
            if 'nav' not in answer:
                self.state['serial'] += 1
                if role not in {'prover', 'back_translation'}:
                    self.state['sessions'][session_role] = session
                    self.state.setdefault('sent', {})[role] = sent | fingerprints
                if claude:
                    self.state['author_role'] = role
                return answer
            nav_path = self.directory / f'nav-{serial}-{step}.json'
            commands = answer['nav']
            nav_payload = read(nav_path) if nav_path.exists() else None
            legacy_notice = not limited_navigation and nav_payload and 'notice' in nav_payload[-1]
            if limited_navigation and detector.reason:
                # Idle was detected and the final answer requested: navigation is no longer served.
                refused_after_notice += 1
                if nav_payload is None:
                    nav_payload = [{'notice': IDLE_NOTICE + ' Navigation is closed for this call.'}]
                    self.writes(nav_path.name, nav_payload)
                if refused_after_notice >= 3:
                    self.event('limit', 'Navigation continued after the idle notice', role,
                               kind='nav_idle_ignored', limit_id=serial)
                    inspect(self.run)
                    self.pause('Paused: navigation continued three times after the idle notice',
                               serial=serial + 1)
                    raise Paused
            elif nav_payload is None or legacy_notice:
                # A pre-V2-G checkpoint may hold only the results allowed by the old cap.
                nav_payload = nav_payload[:-1] if legacy_notice else []
                lookups = [name.strip().removeprefix('@') for command in commands[len(nav_payload):]
                           if command and command[0] == 'mathlib' and role in {'lean_prover', 'back_translation'}
                           for name in command[1:] if name.strip()]
                if len(lookups) > 1:
                    self.lookup_names(lookups)  # one Lean file for the step; each command then hits the cache
                for index in range(len(nav_payload), len(commands)):
                    nav_payload.append(self.navigate(role, commands[index], serial, step, index))
                if limited_navigation:
                    reason = detector.feed(commands, nav_payload)
                    if reason and role in IDLE_ESCALATION_ROLES:
                        self.writes(nav_path.name, nav_payload)
                    last_check = self.on_idle(role, reason, serial, step, commands, detector, last_check)
                    if detector.reason:
                        self.event('limit', f'Idle navigation ({reason}). Requested a final answer.', role,
                                   kind='nav_idle', limit_id=serial)
                        nav_payload.append({'notice': f'{IDLE_NOTICE} Reason: {reason}.'})
                    if getattr(self, 'pending_notice', None):
                        nav_payload.append({'notice': self.pending_notice})
                        self.pending_notice = None
                self.writes(nav_path.name, nav_payload)
            elif limited_navigation:
                detector.feed(commands, [item for item in nav_payload if 'notice' not in item])
                last_check = self.on_idle(role, detector.reason, serial, step, commands, detector, last_check)
            if limited_navigation and detector.runaway:
                self.event('limit', f'Runaway guard: {detector.steps} navigation steps in one call', role,
                           kind='nav_runaway', limit_id=serial)
                inspect(self.run)
                self.pause(f'Paused by the runaway guard after {detector.steps} navigation steps',
                           serial=serial + 1)
                raise Paused
            step += 1
            inspect(self.run)
            if self.pause_if_needed():
                raise Paused

    def on_idle(self, role, reason, serial, step, commands, detector, last_check):
        """ADDENDUM 4: an idle Lean prover / back-translation is escalated (IdleEscalation), never asked for
        a half-finished answer. Already on the escalation model it pauses the unit; on resume the
        navigation continues from that step with fresh idle evidence. Returns the last checked text."""
        last_check = next((command[1] for command in reversed(commands)
                           if len(command) > 1 and command[0] in {'check', 'patch'}), last_check)
        if not reason or role not in IDLE_ESCALATION_ROLES:
            return last_check
        if self.state.get('idle_waived', {}).get(str(serial)) == step:
            detector.waive()
            return last_check
        self.event('limit', f'Idle navigation ({reason}).', role, kind='nav_idle', limit_id=serial)
        if model_client.ESCALATION[role] != (model_client.MODELS[role], model_client.EFFORTS[role]):
            raise IdleEscalation(role, reason, last_check)
        # Already on the escalation model: do not stop. Insert a check-in into the conversation (is it looping?)
        # and let it continue with fresh idle evidence; pause only after NUDGE_LIMIT check-ins in one call.
        nudges = dict(self.state.get('idle_nudges', {}))
        if nudges.get(str(serial), 0) < NUDGE_LIMIT:
            nudges[str(serial)] = nudges.get(str(serial), 0) + 1
            self.checkpoint(idle_nudges=nudges)
            detector.waive()
            self.pending_notice = NUDGE_NOTICE.format(reason=reason)
            self.event('nudge', f'Check-in instead of pause ({reason})', role, kind='nav_nudge', limit_id=serial)
            return last_check
        inspect(self.run)
        waived = dict(self.state.get('idle_waived', {}), **{str(serial): step})
        self.pause(f'Paused: the escalated {role} went idle ({reason}) after {NUDGE_LIMIT} check-ins',
                   idle_waived=waived)
        raise Paused

    def pause_if_needed(self):
        alarms = [row for row in records(self.run / 'alarms.jsonl') if row['unit'] == self.uid]
        # The saved acknowledgment is a cursor in the unit's full alarm history.
        pending = alarms[self.state['acknowledged']:]
        if sum(row['kind'] not in NAVIGATION_WARNINGS for row in pending) >= 3:
            self.pause('Paused after three alarms')
            return True
        return False

    def pause(self, reason, *, resume_stage=None, **fields):
        self.checkpoint('paused', resume_stage=resume_stage or self.state['stage'], **fields)
        self.event('pause', reason)

    def retry_stage(self, kind, stage, **fields):
        counts = dict(self.state.get('retries', {}))
        counts[kind] = attempt = counts.get(kind, 0) + 1
        if attempt == 3:
            self.event('limit', f'{kind} failed three times', kind=f'{kind}_retry',
                       limit_id=self.state['serial'])
            inspect(self.run)
        self.checkpoint(stage, retries=counts, **fields)
        if attempt >= 5:
            self.pause(f'Paused after five {kind} retries')

    def reset_retries(self, *kinds):
        return {key: value for key, value in self.state.get('retries', {}).items() if key not in kinds}

    def observed(self):
        return refresh_observation(read(self.directory / 'observation.json'),
                                   stats_cache=self.run / 'dependency-statistics',
                                   allow_lean=not self.skeleton_mode)

    def observation_payload(self):
        obs = self.observed()
        return dict(observation=obs, original_proof=obs['rows']['4'])

    def plan_annotations(self, plan, notes):
        names = set(plan.get('references', ()))
        for key in ('children', 'existing', 'library', 'rows'):
            for item in plan.get(key, ()):
                names.add(item['name'])
                if item.get('target'):
                    names.add(item['target'])
        if not names:
            return notes
        repo = store.Store()
        with nav.open_map(allow_lean=False) as proof, repo.read() as db:
            markers = repo.binding_markers(db, proof, exclude_owner=self.uid)
            bindings = {}
            for name in sorted(names):
                try:
                    canonical = proof.label(proof.resolve(name))
                except ValueError:
                    continue
                if canonical in markers:
                    bindings[canonical] = markers[canonical]
        return notes | {'unit_bindings': bindings} if bindings else notes

    def current_importance(self):
        """The unit's importance now; a recalibration may have changed it since this unit started."""
        repo = store.Store()
        with repo.read() as db:
            self.unit = repo.unit(self.uid, db)
        return self.unit['importance']

    def plan_grade(self):
        """The grade the current plan was split under. A plan from before a recalibration (no
        split_grade checkpoint) keeps the grade it was made with."""
        s = self.state
        if s.get('split_grade') is not None:
            return s['split_grade']
        return self.unit.get('importance_prev') or self.unit['importance']

    def plan_review_payload(self):
        s = self.state
        value = dict(plan=s['plan'], coverage_notes=self.plan_annotations(s['plan'], s['coverage_notes']))
        if s.get('leaf_mode'):
            value['leaf_mode'] = LEAF_NOTICE
        if not s['sessions'].get('editor'):
            value.update(self.observation_payload())
        return value

    def editor_payload(self):
        s = self.state
        baseline = s['write_plan'] if self.write_mode else s['plan']
        value = {}
        if s['stage'] == 'editor':
            draft = self.unit['prover_paper'] if self.write_mode else s['draft']['paper']
            gaps = [model_client.normalize_gap(gap) for gap in self.unit['gaps']] if self.write_mode else ()
            detail = [gap for gap in gaps if gap['kind'] == 'detail'] if self.write_mode else s['detail_gaps']
            value['inner'] = dict(split=baseline, proof={'paper': draft},
                                  detail_gaps=detail, coverage_notes=self.plan_annotations(
                                      baseline, s.get('coverage_notes', {})))
            value.update(self.observation_payload())
            if self.write_mode:
                uses, _ = related(baseline)
                value['inner']['existing_units'] = [
                    {k: unit[k] for k in ('id', 'theorems', 'statement', 'precise_statement',
                                         'status', 'known_claim', 'known_verification')} for unit in uses]
                value['inner']['plan_review_history'] = self.unit['plan_review_history']
        if self.write_mode:
            value['write_constraints'] = (
                'The established plan, coverage, grades, children, and map are fixed. '
                'Return a complete paper with child_grades empty and omit replacement. '
                'If a structural gap remains, explain it in report_response and write the argument '
                'as far as the established results allow. Use only existing library entries for revisions. '
                'Use correspondence to map mathematical objects and cited results to Lean identifiers. '
                'Keep source excerpts, proof terms, and line-by-line Lean proof instructions out of correspondence.')
        if self.transcribe:
            if 'appendix_scope' not in s or any('code_lines' not in item for item in s['appendix_scope']):
                self.checkpoint(appendix_scope=appendix_scope(baseline))
            value['transcription'] = dict(
                mode='Full rigorous transcription (see the prompt section on transcription).',
                appendix_scope=mark_already_proved(s['appendix_scope'], self.uid))
        if self.state.get('report'):
            value['lean_report'] = self.state['report']
        if s['stage'] == 'lean_editor' and self.one_pass and s.get('additions'):
            value['final_patch'] = dict(task=FINAL_PATCH_TASK, additions={
                kind: s['additions'][kind] for kind in ('lean_details', 'math_steps')},
                findings=((s.get('report') or {}).get('model_report') or {}).get('findings', []))
            if s.get('reopen_note'):
                value['final_patch']['statement_fix'] = s['reopen_note']
        if self.state.get('editor_errors'):
            value['diagnostics'] = self.state['editor_errors']
        plan = s.get('confirmed', {}).get('plan', baseline) if s['stage'] == 'lean_editor' else baseline
        _, entries = related(plan)
        with store.Store().connect() as db:
            names = entries.keys() | set(s.get('report', {}).get('library_review', []))
            value['library_entries'] = [history[-1] for name in sorted(names)
                                        if (history := store.Store().history(name, db))]
        return value

    def review(self, plan, grade, **kwargs):
        if self.skeleton_mode:
            plan, errors = review_plan(self.theorem, plan, grade, allow_lean=False, **kwargs)
            if any(child['importance'] > grade for child in plan['children']):
                errors.append('A new child’s provisional grade exceeds its creating parent’s grade')
            return plan, errors
        cache = dict(self.state.get('shell_external', {}))
        with nav.open_map() as proof:
            candidates = set()
            for row in plan['rows']:
                if row['destination'] == 'shell':
                    try:
                        candidates.add(proof.resolve(row['name']))
                    except ValueError:
                        continue  # review_plan returns the name diagnostic.
            declarations = {}
            errors = []
            root = proof.resolve(self.theorem)
            for node in coverage.reachable(proof, [root], candidates) - {root}:
                name = proof.label(node)
                if name not in cache:
                    try:
                        declarations[name] = (lean_verify.original_name(proof.full_source(node)[1], name)
                                              if '@' in name else name)
                    except ValueError as error:
                        errors.append(str(error))
            if declarations:
                self.event('compile_start', 'Reading external dependencies of shells')
                compile_errors, edges = lean_verify.library_dependencies(
                    self.directory, self.state['skeleton'], declarations, lean_verify.project_roots(proof))
                self.compile_event('library-dependencies', dict(errors=compile_errors, sorries=0))
                errors.extend(compile_errors)
                if not compile_errors:
                    cache.update(edges)
                    self.state['shell_external'] = cache
        plan, issues = review_plan(self.theorem, plan, grade, external=self.state['external'],
                                   shell_external=cache, **kwargs)
        return plan, issues + errors

    def confirm(self, editor):
        baseline = self.state['confirmed']['plan'] if self.state['stage'] == 'lean_editor' else self.state['plan']
        plan = editor.get('replacement', baseline)
        plan, errors = self.review(plan, editor['importance'], edited_library=editor['library'],
                                   grades=editor['child_grades'], editor_unit=self.uid, field_source=editor,
                                   previous_plan=baseline)
        with store.Store().connect() as db:
            parent_grades = [store.Store().unit(parent, db)['importance'] for parent, in db.execute(
                'SELECT source FROM edges WHERE target=?', (self.uid,))]
        if (self.uid == 'U0' and editor['importance'] != 5) or (
                parent_grades and editor['importance'] > max(parent_grades)):
            errors.append('Final grade exceeds the maximum over the parents, or U0 is not grade 5')
        if any(child['importance'] > editor['importance'] for child in plan['children']):
            errors.append('A new child’s provisional grade exceeds its creating parent’s grade')
        reviewed = {entry['name'] for entry in editor['library']}
        requested = set(self.state.get('report', {}).get('library_review', []))
        errors.extend(f'Library review must be resolved: {name}' for name in sorted(requested - reviewed))
        for row in plan['rows']:
            if row.get('status') == 'needs_review' and row['name'] not in reviewed:
                errors.append(f'Editor review required for {row["name"]}')
        return plan, errors

    def confirm_writing(self, editor):
        plan = self.state['write_plan']
        errors = []
        if 'replacement' in editor:
            errors.append('The established plan is fixed. Omit replacement.')
        for field in ('statement', 'precise_statement', 'core_idea', 'paper', 'alternative', 'insights'):
            try:
                human(editor.get(field))
            except ValueError as error:
                errors.append(f'{field}: {error}')
        _, entries = related(plan)
        reviewed = {entry['name'] for entry in editor['library']}
        requested = set(self.state.get('report', {}).get('library_review', ()))
        errors.extend(f'Library review must be resolved: {name}' for name in sorted(requested - reviewed))
        repo = store.Store()
        with repo.read() as db:
            for entry in editor['library']:
                name = entry['name']
                if name not in entries:
                    errors.append(f'{name} is outside the established library scope')
                    continue
                history = repo.history(name, db)
                if not history or history[-1]['library'] != entry['library']:
                    errors.append(f'{name} must retain its established library kind')
                    continue
                current = history[-1]
                if entry.get('version') != current['version']:
                    errors.append(f'Library revision of {name} requires version {current["version"]}')
                if current['status'] == 'needs_review' and current['unit'] != self.uid:
                    errors.append(f'Unit {current["unit"]} owns the review of {name}')
                if entry['library'] != 'definitions' and not (entry['text'] or '').strip():
                    errors.append(f'Missing {entry["library"]} text for {name}')
        if self.transcribe:
            errors.extend(self.check_appendix(editor.get('appendix')))
        return plan, errors

    def check_appendix(self, appendix):
        if appendix is None:
            return ['Transcription mode: supply appendix (one entry per item of transcription.appendix_scope).']
        errors = []
        scope = {item['name']: item for item in mark_already_proved(self.state.get('appendix_scope', ()), self.uid)}
        seen = set()
        for entry in appendix:
            name, level = entry['name'], entry['level']
            if name in seen:
                errors.append(f'Appendix entry {name} appears twice')
            seen.add(name)
            for field in ('statement', 'proof', 'reason'):
                try:
                    human(entry.get(field))
                except ValueError as error:
                    errors.append(f'appendix {name} {field}: {error}')
            item = scope.get(name)
            if item and item['kind'] == 'literature' and level != 0:
                errors.append(f'{name} is literature ({item["source_file"]}): level 0, cite it, no proof')
            if item and item['kind'] == 'new' and level == 0:
                errors.append(f'{name} is project-new code ({item["source_file"]}): give a proof and level 1 or 2')
            if level == 0 and entry['proof'].strip():
                errors.append(f'{name}: a level-0 (cited) entry has no proof; put the citation in reason')
            if level >= 1 and not entry['proof'].strip() and not (item and item.get('already_proved')):
                errors.append(f'{name}: level {level} needs a complete proof')
            if level == 0 and not item:
                errors.append(f'{name}: level 0 is only for literature entries of appendix_scope')
        errors.extend(f'Appendix entry missing for {name}' for name in sorted(scope.keys() - seen))
        return errors

    def return_structure(self, editor):
        if self.write_mode:
            self.retry_stage('structure', self.state['stage'], editor_errors=[
                'The established plan is fixed. Return a complete paper and describe the structural gap '
                'in report_response: ' + editor['structure_suggestion']])
            return
        if self.state['returns'] >= 2:
            self.retry_stage('structure', self.state['stage'],
                             editor_errors=['Structure return limit reached; supply a final edit.'])
            return
        self.checkpoint('split', returns=self.state['returns'] + 1,
                        inner=1, suggestion=editor['structure_suggestion'], editor_errors=[],
                        approved_plan=None, structural_gaps=[], coverage_errors=[],
                        retries=self.reset_retries('editor_check', 'coverage'))

    def verification_scope(self):
        editor, plan = (self.state['confirmed'][key] for key in ('editor', 'plan'))
        uses, entries = related(plan, editor['library'])
        units = {*(x['name'] for x in plan['children']), *(x['theorems'][0] for x in uses)}
        units |= merged_layer(self.uid)
        shells = {row['name'] for row in plan['rows'] if row['destination'] == 'shell'}
        used = ({*plan['references'], *entries} | units) - shells
        return entries, used, dict(shells=shells, units=units)

    def prover_payload(self):
        plan = self.state['plan']
        uses, entries = related(plan)
        return dict(
            statement=human(plan['statement']), precise_statement=human(plan['precise_statement']),
            core_idea=human(plan['core_idea']),
            proof_outline=human(plan.get('proof_outline') or plan['core_idea']),
            child_statements=[human(x['precise_statement']) for x in plan['children']],
            citable_statements=[human(x['precise_statement'] or x['statement']) for x in uses],
            library=[human(x['text']) for x in entries.values() if x['library'] == 'theorems' and x['text']],
            definitions=[definition_material(x) for x in entries.values()
                         if x['library'] == 'definitions' and x['text']])

    def check_lean(self, code):
        if code.strip() == 'LAST_CHECK':
            # The placeholder names the last checked file; it must never overwrite that file (the patch base).
            last = self.directory / PATCH_BASE['nav'].format(self.state.get('lean', 0))
            if not last.exists():
                return dict(compiled=False, errors=['LAST_CHECK: no checked file in this round yet; send the full file'],
                            goals=[], sorries=0, offending=[])
            code = last.read_text()
        _, used, scope = self.verification_scope()
        skel = self.state['skeleton']
        fidelity = self.state.get('fidelity_skeleton')
        if fidelity:
            fidelity = dict(statement_of=skel['original']) | fidelity
        label = 'nav'
        if fidelity and (candidate := lean_verify.fidelity_candidate(code, fidelity)) is not None:
            skel, code, label = fidelity, candidate, 'nav-fidelity'
        # The base of a later `patch`: the prover's last checked file of each kind. A file that does not start
        # with the skeleton's import header is rejected by the check anyway; it must not replace a good base.
        header = '\n'.join(line for line in skel['text'].splitlines() if line.startswith('import '))
        base_path = self.directory / PATCH_BASE[label].format(self.state.get('lean', 0))
        if code.lstrip().startswith(header) or not base_path.exists():
            self.writes(base_path.name, code)
        self.event('compile_start', 'Checking Lean navigation candidate')
        with nav.open_map() as proof:
            result = lean_verify.verify(self.directory, code, skel, proof, self.theorem, used, label, **scope)
        self.compile_event(label, result)
        return result

    def patch_lean(self, text):
        """`patch`: apply full replacement texts of named declarations (or new ones) to the last
        checked file and check the result like `check`. The fidelity file is patched when the patch
        names `v2_fidelity`, or names only declarations of the last fidelity file."""
        paths = {label: self.directory / path.format(self.state.get('lean', 0)) for label, path in PATCH_BASE.items()}
        fidelity = self.state.get('fidelity_skeleton')
        # Before the first check of this Lean round the base is the given skeleton.
        bases = dict(nav=paths['nav'].read_text() if paths['nav'].exists() else self.state['skeleton']['text'],
                     **{'nav-fidelity': paths['nav-fidelity'].read_text() if paths['nav-fidelity'].exists()
                        else fidelity['text'] if fidelity else None})
        try:
            names = {name for _, _, name in lean_patch.segments(text) if name}
            declared = {label: {name for _, _, name in lean_patch.segments(base or '') if name}
                        for label, base in bases.items()}
            in_fidelity = bool(bases['nav-fidelity'] and names and (
                'v2_fidelity' in names or (names <= declared['nav-fidelity'] and not names & declared['nav'])))
            label = 'nav-fidelity' if in_fidelity else 'nav'
            target = 'v2_fidelity' if in_fidelity else self.state['skeleton'].get('reconstructed_name')
            code, summary = lean_patch.apply(bases[label], text, target)
        except ValueError as error:
            return dict(compiled=False, errors=[f'patch not applied: {error}'], goals=[], sorries=0, offending=[])
        result = self.check_lean(code)
        return dict(result, file='fidelity' if label == 'nav-fidelity' else 'reconstruction', patch=summary)

    def check_proposition(self, proposition):
        """Back-translation check: does the proposition elaborate in the target's scope?"""
        self.event('compile_start', 'Checking a back-translation candidate')
        result = lean_verify.check_proposition(self.directory, self.state['skeleton'], proposition)
        self.compile_event('proposition', dict(errors=result['errors'], sorries=0))
        return result

    def step(self):
        s = self.state
        match s['stage']:
            case 'arrive':
                obs = observation(self.uid, stats_cache=self.run / 'dependency-statistics',
                                  allow_lean=not self.skeleton_mode, role=None)
                if self.skeleton_mode:
                    self.writes('observation.json', obs)
                    self.checkpoint('split')
                    return
                with nav.open_map() as proof:
                    _, original = proof.full_source(proof.resolve(self.theorem))
                    skel = lean_verify.skeleton(original, self.theorem)
                    roots = lean_verify.project_roots(proof)
                self.event('compile_start', 'Reading direct library dependencies from Lean')
                errors, edges = lean_verify.library_dependencies(
                    self.directory, skel, {self.theorem: skel['original']}, roots)
                self.compile_event('library-dependencies', dict(errors=errors, sorries=0))
                if errors:
                    raise RuntimeError('Could not extract library dependencies: ' + errors[0])
                external = edges[self.theorem]
                project_names = {row['name'] for row in obs['rows']['6']}
                obs['rows']['6'].extend(dict(row, annotation='未翻译') for row in external
                                        if row['name'] not in project_names)
                self.writes('observation.json', obs)
                self.checkpoint('split', skeleton=skel, external=external)
            case 'split':
                # Leaf mode is decided at each splitter call from the unit's current importance.
                grade = self.current_importance()
                leaf = grade is not None and grade <= LEAF_GRADE
                payload = {} if s['sessions'].get('splitter') else dict(observation=self.observed())
                if leaf:
                    payload['leaf_mode'] = LEAF_NOTICE
                elif s.get('leaf_mode'):
                    payload['leaf_mode'] = LEAF_OFF
                for key in ('structural_gaps', 'suggestion', 'coverage_errors'):
                    if s.get(key):
                        payload[key] = s[key]
                if s.get('plan_feedback') is not None:
                    payload['plan_feedback'] = s['plan_feedback']
                previous = s.get('candidate') if s.get('coverage_errors') else s.get('plan')
                notes = {'duplicate_notes': s['coverage_duplicate_notes']} if s.get('coverage_duplicate_notes') else {}
                notes = self.plan_annotations(previous or {}, notes)
                if notes:
                    payload['coverage_notes'] = notes
                candidate = self.model('splitter', payload)
                if 'self_known_claim' in candidate:
                    # Preserve the journal cursor until the store commits. An interrupted
                    # transaction can then replay the claim, while unpark can skip it.
                    serial = s['serial'] - 1
                    state = s | dict(serial=serial, self_claim_serial=serial)
                    with dispatch_lock(self.run), store.Store().connect() as db:
                        park_known(self.run, self.uid, state, candidate['self_known_claim'], candidate['reason'], db)
                    self.event('park', 'Splitter claimed this result is known', role='splitter',
                               known_claim=candidate['self_known_claim'], reason=candidate['reason'])
                    return 'claimed_known'
                self.checkpoint('coverage', candidate=candidate, leaf_mode=leaf, split_grade=grade)
            case 'coverage':
                duplicates = []
                plan, errors = self.review(s['candidate'], self.plan_grade(),
                                           advisory_notes=duplicates, owner=self.uid,
                                           previous_plan=s.get('plan') if s.get('plan_feedback') is not None else None,
                                           leaf=s.get('leaf_mode', False))
                self.writes(f'coverage-{s["serial"]}.json', dict(rows=plan['rows'], errors=errors, notes=duplicates))
                if errors:
                    self.retry_stage('coverage', 'split', coverage_errors=errors, coverage_duplicate_notes=duplicates)
                else:
                    uses, _ = related(plan)
                    children = plan['children'] + uses
                    near = len(children) == 1 and difflib.SequenceMatcher(
                        None, ''.join(plan['precise_statement'].split()),
                        ''.join((children[0]['precise_statement'] or children[0]['statement']).split())).ratio() >= .85
                    notes = dict(errors=errors, near_identical_child=near,
                                 automatic_rows=[row['name'] for row in plan['rows'] if row.get('automatic')],
                                 needs_review=[row['name'] for row in plan['rows'] if row.get('status') == 'needs_review'],
                                 duplicate_notes=duplicates)
                    next_stage = 'plan_review' if s.get('post_inner_review') or not s.get('approved_plan') else 'prover'
                    self.checkpoint(next_stage, plan=plan, coverage_notes=notes, coverage_errors=[],
                                    coverage_duplicate_notes=duplicates,
                                    retries=self.reset_retries('coverage'))
            case 'plan_review':
                if s.get('leaf_mode') and s['plan']['children']:
                    self.event('leaf_violation', 'Leaf plan has child units', kind='leaf_violation')
                    self.retry_stage('coverage', 'split', coverage_errors=[LEAF_ERROR], approved_plan=None,
                                     post_inner_review=False)
                    return
                decision = self.model('plan_review', self.plan_review_payload())
                round_ = self.stage_round()
                post_inner = s.get('post_inner_review', False)
                history = [*s.get('plan_review_history', []), dict(round=round_, **decision)]
                if decision['decision'] == 'approve':
                    self.checkpoint(self.after_prover() if post_inner else 'prover', approved_plan=s['plan'],
                                    post_inner_review=False, review_round=round_, plan_review_history=history,
                                    review_attempt=0, plan_feedback=None)
                else:
                    attempt = s.get('review_attempt', 0) + 1
                    if post_inner or attempt >= 3:
                        reason = ('Post-prover plan review requested revision' if post_inner else
                                  'Plan review requested revision three times')
                        self.event('limit', reason, 'plan_review', kind='plan_review_limit', limit_id=round_)
                        self.pause(reason, resume_stage='split', approved_plan=None, post_inner_review=False,
                                   structural_gaps=[], inner=1, review_round=round_, review_attempt=0,
                                   plan_feedback=decision['feedback'], plan_review_history=history)
                        inspect(self.run)
                    else:
                        self.checkpoint('split', review_round=round_, review_attempt=attempt,
                                        plan_feedback=decision['feedback'], plan_review_history=history)
            case 'prover':
                try:
                    payload = self.prover_payload()
                except ValueError as error:
                    self.retry_stage('coverage', 'split', coverage_errors=[str(error)])
                    return
                draft = self.model('prover', payload)
                structural = [gap for gap in draft['gaps'] if gap['kind'] == 'structural']
                detail = list(s.get('detail_gaps', []))
                gaps = list(s.get('gaps', []))
                for gap in draft['gaps']:
                    if gap not in gaps:
                        gaps.append(gap)
                    if gap['kind'] == 'detail' and gap not in detail:
                        detail.append(gap)
                again = bool(structural) and (
                    s['inner'] == 1 or s['inner'] == 2 and len(structural) < len(s['structural_gaps']))
                if self.skeleton_mode and structural and not again:
                    reason = 'Structural gaps remain after the sufficiency test'
                    self.event('limit', reason, 'prover', kind='structural_gap_limit', limit_id=s['serial'])
                    self.pause(reason, resume_stage='split', approved_plan=None, inner=1,
                               draft=draft, structural_gaps=structural, detail_gaps=detail, gaps=gaps)
                    inspect(self.run)
                    return
                review_keys = s['plan'] if self.skeleton_mode else ('children', 'rows')
                post_inner = not again and any(s['plan'][key] != s['approved_plan'][key] for key in review_keys)
                next_stage = self.after_prover()
                if again:
                    next_stage = 'split'
                elif post_inner:
                    next_stage = 'plan_review' if self.skeleton_mode else 'coverage'
                self.checkpoint(next_stage, draft=draft, structural_gaps=structural, detail_gaps=detail, gaps=gaps,
                                post_inner_review=post_inner, inner=s['inner'] + int(again), suggestion=None)
            case 'editor' | 'lean_editor':
                editor = self.model('editor', self.editor_payload())
                if 'structure_suggestion' in editor:
                    self.return_structure(editor)
                    return
                plan, errors = (self.confirm_writing(editor) if self.write_mode else self.confirm(editor))
                if errors:
                    self.retry_stage('editor_check', s['stage'], editor_errors=errors)
                    return
                confirmed = dict(editor=editor, plan=plan)
                if self.transcribe and editor.get('appendix'):
                    try:  # write-back: later writers cite these entries instead of re-proving them
                        store.Store().record_appendix(self.uid, editor['appendix'])
                    except Exception as error:
                        self.event('appendix_writeback', f'Appendix write-back failed: {error}')
                previous = s.get('confirmed', {})
                unchanged = (plan == previous.get('plan') and all(
                    editor.get(k) == previous['editor'].get(k) for k in
                    ('paper', 'precise_statement', 'correspondence', 'alternative', 'library', 'appendix')))
                report = s.get('report', {})
                if s['stage'] == 'lean_editor' and self.one_pass and s.get('last_verified'):
                    # The one patch from the prover's summary. Back-translation is re-run only when the
                    # patch changed the precise statement; otherwise the verified proof stands for the paper.
                    verified = s['last_verified']
                    if editor['precise_statement'] == verified['confirmed']['editor']['precise_statement']:
                        self.checkpoint('close', closing=verified | dict(confirmed=confirmed),
                                        editor_final_feedback=editor.get('report_response'), outcome='passed')
                    else:
                        self.event('final_patch', 'The paper patch changed the precise statement; '
                                   're-running back-translation')
                        self.checkpoint('back', confirmed=confirmed, editor_errors=[], final_patch='auto',
                                        pre_patch_verified=verified, lean=s['lean'] + 1)
                elif s['stage'] == 'lean_editor' and self.write_mode and report.get('passed') and s.get('last_verified'):
                    # Write mode: once the Lean check has passed, the verified draft is the unit's paper.
                    # Later rewording by the editor does not reopen the unit.
                    self.checkpoint('close', closing=s['last_verified'],
                                    editor_final_feedback=editor.get('report_response'), outcome='passed')
                elif s['stage'] == 'lean_editor' and editor['report_handled'] and unchanged and report['passed']:
                    closing = s['last_verified'] | dict(confirmed=confirmed)
                    self.checkpoint('close', closing=closing, outcome='passed')
                elif s['stage'] == 'lean_editor' and s['stale'] >= 2:
                    # In write mode a verified earlier draft closes the unit; the verified draft
                    # (not the later re-worded one) becomes the unit's paper.
                    verified = s.get('last_verified')
                    self.checkpoint('close', closing=verified or s['last_checked'],
                                    editor_final_feedback=editor.get('report_response'),
                                    outcome='passed' if verified else 'lean_open')
                else:
                    self.checkpoint('back', confirmed=confirmed, editor_errors=[],
                                    retries=self.reset_retries('editor_check', 'structure'),
                                    lean=s['lean'] + int(bool(report)))
            case 'back':
                editor = s['confirmed']['editor']
                precise = editor['precise_statement']
                key = hashlib.sha256(precise.encode()).hexdigest()
                cache = dict(s.get('translations', {}))
                errors, attempts = [], 0
                while key not in cache:
                    dependencies, definitions = self.lean_role_inputs(s['confirmed']['plan'], editor)
                    request = dict(precise_statement=precise, correspondence=editor['correspondence'],
                                   lean_context=s['skeleton']['fidelity_scope'],
                                   dependencies=dependencies, definitions=definitions)
                    if errors:
                        request |= dict(previous_attempt=proposition, previous_errors=errors[:5])
                    elif s.get('back_escalated') and s.get('back_escalation_base'):
                        request['previous_attempt'] = s['back_escalation_base']
                    try:
                        if s.get('back_escalated'):
                            request['escalation'] = BACK_ESCALATION_TASK
                            with model_client.override('back_translation',
                                                       *model_client.ESCALATION['back_translation']):
                                proposition = self.model('back_translation', request)['proposition']
                        else:
                            proposition = self.model('back_translation', request)['proposition']
                    except IdleEscalation as error:
                        model = model_client.ESCALATION['back_translation'][0]
                        self.event('escalate', f'Back-translation idle ({error.reason}); escalating to {model}',
                                   'back_translation', cause='idle')
                        self.checkpoint('back', back_escalated=True, back_escalation_base=error.last,
                                        serial=s['serial'] + 1)
                        return
                    attempts += 1
                    errors = []
                    if self.one_pass and attempts < BACK_RETRIES:
                        # A translation error (unknown name, syntax) is retried in back-translation only.
                        try:
                            lean_verify.fidelity_skeleton(proposition, s['skeleton'])
                            errors = self.check_proposition(proposition)['errors']
                        except ValueError as error:
                            errors = [str(error)]
                        if errors:
                            self.event('retry', 'Back-translation does not elaborate; translating again',
                                       'back_translation')
                            continue
                    cache[key] = proposition
                try:
                    fidelity = lean_verify.fidelity_skeleton(cache[key], s['skeleton'])
                    errors = []
                except ValueError as error:
                    fidelity, errors = None, [str(error)]
                if s.get('final_patch') == 'auto':
                    # After the paper patch: re-check the verified proof against the new translation; the
                    # automatic fidelity tactic first, the prover only if it fails.
                    verified = s['pre_patch_verified']
                    self.checkpoint('verify', translations=cache, fidelity_skeleton=fidelity,
                                    translation_errors=errors, lean_answer=dict(
                                        reconstructed=verified['reconstructed'],
                                        report=verified['report']['model_report']))
                    return
                self.checkpoint('lean', translations=cache, fidelity_skeleton=fidelity,
                                translation_errors=errors)
            case 'lean':
                editor, plan = (s['confirmed'][key] for key in ('editor', 'plan'))
                skel = s['skeleton']
                dependencies, definitions = self.lean_role_inputs(plan, editor)
                mode = lean_input_mode()
                if mode == 'paper_cited':
                    # Only the dependencies our text cites; the audit records every kept/dropped entry.
                    dependencies, audit = lean_inputs.paper_cited(
                        dependencies, editor['paper'], editor['correspondence'], editor.get('appendix'))
                    self.writes(f'lean-inputs-{s["lean"]}-audit.json', audit)
                self.writes('skeleton.lean', skel['text'])
                self.writes(f'lean-inputs-{s["lean"]}.json',
                            dict(mode=mode, dependencies=dependencies, definitions=definitions))
                payload = dict(paper=editor['paper'], statement=editor['statement'],
                               precise_statement=editor['precise_statement'],
                               correspondence=editor['correspondence'], dependencies=dependencies,
                               definitions=definitions, skeleton=skel['text'])
                if editor.get('alternative'):
                    payload['alternative_paper'] = editor['alternative']
                if mode == 'all' and (tools := self.standard_tools(plan, dependencies, definitions)):
                    payload['standard_tools'] = dict(note=STANDARD_TOOLS_NOTE, tools=tools)
                idle_escalated = s.get('escalated') and s.get('escalation_cause') == 'idle'
                escalated = (self.one_pass or idle_escalated) and s.get('escalated')
                if s.get('report') and (not self.one_pass or escalated or s.get('final_patch')):
                    payload['validation_report'] = s['report']
                if escalated:
                    payload['escalation'] = IDLE_ESCALATION_TASK if idle_escalated else ESCALATION_TASK
                    last = self.directory / PATCH_BASE['nav'].format(s['lean'])
                    if last.exists():
                        payload['previous_reconstructed'] = last.read_text()
                if s.get('final_patch') == 'prover':
                    payload['fidelity_only'] = (
                        'The paper patch changed the precise statement, and its new back-translation is in '
                        'fidelity_skeleton. The proof is already verified: return it unchanged as reconstructed '
                        '(LAST_CHECK is not needed; the file is in previous_reconstructed) and prove only the '
                        'fidelity equivalence.')
                    payload['previous_reconstructed'] = s['pre_patch_verified']['reconstructed']
                if s['fidelity_skeleton']:
                    payload['fidelity_skeleton'] = s['fidelity_skeleton']['text']
                    payload['fidelity_task'] = FIDELITY_TASK
                if s['translation_errors']:
                    payload['translation_errors'] = s['translation_errors']
                if s.get('reopen_note'):
                    payload['reopen_note'] = s['reopen_note']
                try:
                    if escalated:
                        with model_client.override('lean_prover', *model_client.ESCALATION['lean_prover']):
                            answer = self.model('lean_prover', payload)
                    else:
                        answer = self.model('lean_prover', payload)
                except IdleEscalation as error:
                    self.escalate_lean_prover(f'Lean prover idle ({error.reason})', cause='idle',
                                              serial=s['serial'] + 1)
                    return
                if s.get('final_patch') == 'prover':
                    answer = answer | dict(reconstructed=s['pre_patch_verified']['reconstructed'])
                for field, label in (('reconstructed', 'nav'), ('fidelity', 'nav-fidelity')):
                    # `LAST_CHECK`: the prover's last checked (or patched) file of this round.
                    last = self.directory / PATCH_BASE[label].format(s['lean'])
                    if isinstance(answer.get(field), str) and answer[field].strip() == 'LAST_CHECK' and last.exists():
                        answer[field] = last.read_text()
                self.writes(f'reconstructed-{s["lean"]}.lean', answer['reconstructed'])
                self.checkpoint('verify', lean_answer=answer)
            case 'verify':
                editor, answer = s['confirmed']['editor'], s['lean_answer']
                entries, used, scope = self.verification_scope()
                # The verdict compiles always run a fresh `lake env lean`; the REPL only speeds up iterations.
                with nav.open_map() as proof, lean_repl.fresh():
                    self.event('compile_start', 'Checking reconstructed Lean proof')
                    verification = lean_verify.verify(self.directory, answer['reconstructed'], s['skeleton'],
                                                      proof, self.theorem, used, **scope)
                    self.compile_event('reconstructed', verification)
                    alternative, alternate = None, None
                    if editor.get('alternative') and answer.get('alternative'):
                        self.event('compile_start', 'Checking alternative Lean proof')
                        alternate = lean_verify.verify(self.directory, answer['alternative'], s['skeleton'],
                                                       proof, self.theorem, used, 'alternative', **scope)
                        self.compile_event('alternative', alternate)
                        if not alternate['errors'] and not alternate['sorries']:
                            alternative = answer['alternative']
                    fidelity = dict(errors=s['translation_errors'], sorries=0, goals=[], offending=[])
                    fidelity_code = None
                    if skel := s['fidelity_skeleton']:
                        skel = dict(statement_of=s['skeleton']['original']) | skel
                        self.event('compile_start', 'Checking independent back-translation in Lean')
                        fidelity_code = answer.get('fidelity', skel['text'])
                        fidelity_code = lean_verify.fidelity_candidate(fidelity_code, skel) or fidelity_code
                        fidelity = lean_verify.verify(self.directory, fidelity_code, skel, proof, self.theorem,
                                                      used, 'fidelity', **scope)
                        self.compile_event('fidelity', fidelity)
                errors = sorted(set([*verification['errors'], *fidelity['errors']]))
                sorries = verification['sorries'] + fidelity['sorries']
                previous = s.get('report')
                progress = previous is None or sorries < previous['sorries'] or set(errors) < set(previous['errors'])
                issues = sorted(set(answer['report']['library_issues']) & entries.keys())
                reviews = self.mark_library_issues(issues, entries)
                # Project declarations the proof used that the plan did not name (whitelist rule (b)):
                # allowed, and reported as dependencies the paper/plan omitted.
                gaps = {gap['name']: gap for result in (verification, fidelity)
                        for gap in result.get('plan_gaps', ())}
                plan_gaps = [gaps[name] for name in sorted(gaps)]
                for gap in plan_gaps:
                    self.event('plan_gap', f'Plan gap: {gap["name"]}', name=gap['name'],
                               statement=gap['statement'])
                report = dict(model_report=answer['report'], alternative_result=alternate,
                              library_review=reviews, fidelity_result=fidelity,
                              reconstruction_result=verification,
                              **(verification | dict(errors=errors, sorries=sorries, plan_gaps=plan_gaps,
                                                     passed=not errors and not sorries)))
                self.writes(f'lean-report-{s["lean"]}.json', report)
                checked = dict(confirmed=s['confirmed'], reconstructed=answer['reconstructed'],
                               alternative=alternative, fidelity=fidelity_code, report=report)
                if self.one_pass:
                    self.after_one_pass(report, checked)
                    return
                self.checkpoint('lean_editor', report=report, last_checked=checked,
                                last_verified=checked if report['passed'] else s.get('last_verified'),
                                stale=0 if progress else s['stale'] + 1)
            case 'close':
                self.close()

    def after_one_pass(self, report, checked):
        """ADDENDUM 3: after the single Lean pass. Complete proof: the editor patches the paper once from
        the prover's summary (no editor call when nothing was added). Incomplete: escalate once, else close
        as lean_open. After the paper patch (statement changed): fidelity by tactic, then by the prover once."""
        s = self.state
        if s.get('final_patch'):
            if report['passed']:
                self.checkpoint('close', report=report, last_checked=checked, last_verified=checked,
                                closing=checked, outcome='passed')
            elif s['final_patch'] == 'auto':
                self.checkpoint('lean', report=report, last_checked=checked, final_patch='prover')
            else:
                # The new statement could not be confirmed: the verified paper before the patch stands.
                self.event('final_patch', 'Patched statement not confirmed; keeping the verified paper')
                self.checkpoint('close', report=report, last_checked=checked,
                                closing=s['pre_patch_verified'], outcome='passed')
            return
        additions = self.record_additions(report)
        if report['passed']:
            if additions['lean_details'] or additions['math_steps']:
                self.checkpoint('lean_editor', report=report, last_checked=checked, last_verified=checked,
                                additions=additions)
            else:
                self.checkpoint('close', report=report, last_checked=checked, last_verified=checked,
                                additions=additions, closing=checked, outcome='passed')
            return
        model, effort = model_client.ESCALATION['lean_prover']
        current = (model_client.MODELS['lean_prover'], model_client.EFFORTS['lean_prover'])
        if not s.get('escalated') and (model, effort) != current:
            self.escalate_lean_prover('Lean proof incomplete', cause='incomplete',
                                      stuck=report['model_report'].get('stuck', ''),
                                      fields=dict(report=report, last_checked=checked, additions=additions))
            return
        self.event('limit', 'Lean proof incomplete after escalation', 'lean_prover', kind='lean_open',
                   limit_id=s['lean'], stuck=report['model_report'].get('stuck', ''))
        self.checkpoint('close', report=report, last_checked=checked, additions=additions,
                        closing=s.get('last_verified') or checked,
                        outcome='passed' if s.get('last_verified') else 'lean_open')

    def escalate_lean_prover(self, why, *, cause, fields=None, serial=None, **event_fields):
        """Hand the Lean task to the escalation model in a new round that starts from the prover's last
        checked files (the `patch` bases), with a fresh session."""
        s = self.state
        model = model_client.ESCALATION['lean_prover'][0]
        self.event('escalate', f'{why}; escalating the Lean prover to {model}', cause=cause, **event_fields)
        for label, path in PATCH_BASE.items():
            last = self.directory / path.format(s['lean'])
            if last.exists():
                self.writes(path.format(s['lean'] + 1), last.read_text())
        sessions = dict(s['sessions'])
        sessions.pop('lean_prover', None)
        sent = dict(s.get('sent', {}))
        sent.pop('lean_prover', None)
        self.checkpoint('lean', **(fields or {}), escalated=True, escalation_cause=cause, lean=s['lean'] + 1,
                        sessions=sessions, sent=sent, **({} if serial is None else {'serial': serial}))

    def record_additions(self, report):
        """What the prover had to add to the paper: a measure of the paper's completeness."""
        given = report['model_report'].get('additions') or {}
        additions = {kind: [item for item in given.get(kind, []) if item.strip()]
                     for kind in ('lean_details', 'math_steps')}
        metrics = {f'{kind}_{unit}': len(items) if unit == 'count' else sum(len(item) for item in items)
                   for kind, items in additions.items() for unit in ('count', 'chars')}
        additions |= dict(metrics=metrics, passed=report['passed'], round=self.state['lean'],
                          escalated=bool(self.state.get('escalated')),
                          stuck=report['model_report'].get('stuck', ''))
        self.writes(f'lean-additions-{self.state["lean"]}.json', additions)
        self.event('additions', 'Lean prover additions: {lean_details_count} Lean details, '
                   '{math_steps_count} mathematical steps'.format(**metrics), 'lean_prover', **metrics)
        return additions

    def compile_event(self, name, result):
        path = 'library-dependencies.lean' if name == 'library-dependencies' else f'{name}-check.lean'
        if (self.directory / path).exists():
            self.event('write', f'Wrote {path}', path=path)
        self.event('compile', f'Lean {name} check', check=name, primary=name == 'reconstructed',
                   first_error=result['errors'][0].splitlines()[0] if result['errors'] else '',
                   errors=len(result['errors']), sorries=result['sorries'],
                   signature=hashlib.sha256(json.dumps(result['errors']).encode()).hexdigest() if result['errors'] else '')

    def mark_library_issues(self, issues, entries):
        if not issues:
            return []
        repo = store.Store()
        owned = []
        with repo.connect() as db:
            for name in issues:
                history = repo.history(name, db)
                if not history:
                    entry = entries[name]
                    repo._write(entry['library'], name, self.uid, library_text(entry), 'needs_review', None, db)
                elif history[-1]['status'] != 'needs_review':
                    entry = history[-1]
                    repo._write(entry['library'], name, self.uid, entry['text'], 'needs_review', entry['version'], db)
                elif history[-1]['unit'] != self.uid:
                    continue
                owned.append(name)
        return owned

    def write_author_artifacts(self, closing, editor):
        s = self.state
        self.writes('reconstructed.lean', closing['reconstructed'])
        if closing['fidelity']:
            self.writes('fidelity.lean', closing['fidelity'])
        verified_alternative = closing['alternative'] if s['outcome'] == 'passed' else None
        if verified_alternative:
            self.writes('alternative.lean', verified_alternative)
        appendix = editor.get('appendix')
        if appendix:
            self.writes('appendix.json', json.dumps(appendix, ensure_ascii=False, indent=1))
        self.writes('paper.md', editor['paper'] + (
            '\n\n## ' + ('另一种论证' if self.args.lang == 'zh' else 'Alternative argument') +
            '\n\n' + editor['alternative'] if verified_alternative else '') + (
            '\n\n' + render_appendix(appendix, self.args.lang) if appendix else ''))

    def close(self):
        s = self.state
        self.stop_if_withdrawn()
        if self.write_mode:
            closing = s['closing']
            editor = closing['confirmed']['editor']
            self.write_author_artifacts(closing, editor)
            store.Store().close_written_unit(
                self.uid, s['outcome'], {entry['name']: (
                    entry['library'], library_text(entry), entry.get('version')
                ) for entry in editor['library']},
                paper_proof=editor['paper'], key_formulas=editor['key_formulas'], insights=editor.get('insights'),
                reconstructed_proof=str(self.directory / 'reconstructed.lean'),
                lean_report=closing['report'] | dict(round=s['lean'], report_handled=s['outcome'] == 'passed',
                    additions=s.get('additions'),
                    editor_feedback=s.get('editor_final_feedback') or editor.get('report_response')),
                author={key: editor[key] for key in ('statement', 'precise_statement', 'core_idea')})
            self.event('close', s['outcome'])
            self.checkpoint('done', outcome=s['outcome'])
            return
        if self.skeleton_mode:
            editor, plan, outcome = None, s['plan'], 'skeleton'
        else:
            plan = s['closing']['confirmed']['plan']
        if s.get('leaf_mode') and plan['children']:
            # Children that a leaf proposes are never created.
            self.event('leaf_violation', 'Leaf plan has child units at close', kind='leaf_violation')
            self.retry_stage('coverage', 'split', coverage_errors=[LEAF_ERROR], approved_plan=None)
            return
        if not self.skeleton_mode:
            closing = s['closing']
            editor, plan = (closing['confirmed'][key] for key in ('editor', 'plan'))
            outcome = s['outcome']
            self.write_author_artifacts(closing, editor)

        def prepare(repo, db):
            repo.set_provisional_folds(self.uid, None, db)
            linked = set()
            # A child is never above its parent's current grade (which a recalibration may have lowered).
            grade, = db.execute("SELECT record->>'importance' FROM units WHERE id=?", (self.uid,)).fetchone()
            for index, item in enumerate(plan['children'] + plan['existing'], 1):
                row = db.execute('SELECT unit FROM unit_names WHERE name=?', (item['name'],)).fetchone()
                if row:
                    repo._edge(db, self.uid, row[0], item['role'])
                    linked.add(item['name'])
                else:
                    importance = item['importance']
                    if grade is not None and importance is not None:
                        importance = min(importance, grade)
                    repo._insert_unit(db, f'{self.uid}.{index}', [item['name']], 'draft',
                                      {key: item[key] for key in ('statement', 'precise_statement')}
                                      | dict(importance=importance, parent_role=item['role'],
                                             known_claim=item.get('known_claim')))
            entries = {entry['name']: (entry, 'draft') for entry in plan['library']}
            for row in plan['rows']:
                if row['destination'] == 'definition_library':
                    entries.setdefault(row['name'], (dict(name=row['name'], library='definitions', text=None), 'draft'))
            if editor is not None:
                entries.update({entry['name']: (entry, 'final') for entry in editor['library']})
            for name, (entry, status) in entries.items():
                history = repo.history(name, db)
                current = history[-1] if history else None
                if not current:
                    repo._write(entry['library'], name, self.uid, library_text(entry), status, None, db)
                elif status == 'final':
                    if (entry.get('version') == current['version'] and entry['library'] == current['library']
                            and (current['status'] != 'needs_review' or current['unit'] == self.uid)):
                        repo._write(entry['library'], name, self.uid, library_text(entry), status, current['version'], db)
                    else:
                        db.execute('INSERT OR IGNORE INTO sync_needed VALUES (?,?)', (self.uid, name))
            references = list(dict.fromkeys([*plan['references'], *entries]))
            if editor is None:
                # Another parent may have established a proposed child since coverage.
                existing = plan['existing'] + [{k: child[k] for k in ('name', 'role')}
                                               for child in plan['children'] if child['name'] in linked]
                children = [child for child in plan['children'] if child['name'] not in linked]
                rows = [row | {'destination': 'existing_unit'}
                        if row['destination'] == 'child_unit' and row['target'] in linked else row
                        for row in plan['rows']]
                repo.update_unit(self.uid, db=db, **{key: plan.get(key, '') for key in
                                 ('statement', 'precise_statement', 'core_idea', 'proof_outline')},
                                 children=children, existing=existing, references=references,
                                 rows=rows, coverage=rows, library=[entry for entry, _ in entries.values()],
                                 prover_paper=s['draft']['paper'], gaps=s['gaps'],
                                 plan_review_history=s['plan_review_history'])
            else:
                repo.update_unit(self.uid, db=db, **{k: editor[k] for k in
                                 ('statement', 'precise_statement', 'core_idea', 'key_formulas', 'importance')},
                                 references=references, coverage=plan['rows'], paper_proof=editor['paper'],
                                 insights=editor.get('insights'),
                                 reconstructed_proof=str(self.directory / 'reconstructed.lean'))

        door_plan = plan if editor is None else plan | {'library': plan['library'] + editor['library']}
        for event in pin.close_parent(self.uid, outcome, prepare, door_plan=door_plan,
                                      grade=self.plan_grade() if self.skeleton_mode else None):
            self.event('pin', f'Pinned {event["name"]}', pin=event)
        self.event('close', outcome)
        self.checkpoint('done', outcome=outcome)

    def run_unit(self):
        if self.write_mode and 'write_plan' not in self.state:
            self.start_writing()
        else:
            # On resume, every alarm the monitor raises before the first new call is derived from the
            # unit's history (an hours-old last output, or limits of an earlier code version), so
            # acknowledge all of them, like start_writing does.
            inspect(self.run)
            alarms = [row for row in records(self.run / 'alarms.jsonl') if row['unit'] == self.uid]
            fresh = alarms[self.state.get('acknowledged', 0):]
            if fresh:
                self.state['acknowledged'] = len(alarms)
                save(self.path, self.state)
        while self.state['stage'] not in TERMINAL_STAGES:
            inspect(self.run)
            try:
                self.stop_if_withdrawn()
                if self.pause_if_needed():
                    return
                if (self.write_mode and getattr(self.args, 'editor_only', False)
                        and self.state['stage'] == 'back' and 'confirmed' in self.state):
                    # Writing stage only: park the confirmed draft before back-translation. A later
                    # --resume-paused run (without --editor-only) continues at back-translation and Lean.
                    self.checkpoint('paused', resume_stage='back', editor_only=True)
                    self.event('editor_only', 'Stopped after the editor stage (--editor-only); resume at back')
                    return
                self.event('stage', f'Entered {self.state["stage"]}')
                if self.step() == 'claimed_known':
                    return
            except Paused:
                return
            except store.UnitWithdrawn:
                self.event('withdrawn', 'Stopped: the unit was withdrawn under a cited branch')
                return
            if self.args.crash_after and self.args.crash_after == f'{self.uid}:{self.state["stage"]}':
                raise RuntimeError(f'Simulated crash at {self.uid}:{self.state["stage"]}')


class IdleEscalation(Exception):
    """An idle Lean prover / back-translation call: escalate instead of forcing a final answer."""
    def __init__(self, role, reason, last=None):
        super().__init__(f'{role} idle: {reason}')
        self.role, self.reason, self.last = role, reason, last


class Paused(Exception):
    pass


def runnable(status, state, mode='full'):
    stage = state.get('stage') if state else None
    if mode == 'write':
        if state and 'write_plan' in state:
            return (status == 'skeleton' and stage not in TERMINAL_STAGES
                    or stage == 'close' and status in {'passed', 'lean_open'})
        # Per-unit stage: an `active` unit without a skeleton builds it first (see Unit.unit_stage).
        return status == 'skeleton' or status == 'active' and stage not in TERMINAL_STAGES
    return (status in QUEUE_STATUSES and stage not in TERMINAL_STAGES
            and (stage is not None or status == 'active'))


def queue(run, only, order='importance'):
    """Runnable units in dispatch order; suspected-known units always park at the end.

    `coverage` order: largest exclusive pending subtree first (cached in queue_sizes.json),
    then importance, then shallower.  Without the cache it falls back to `importance` order.
    """
    mode = read(run / 'manifest.json').get('stage', 'full')
    sizes = (coverage_progress.read_sizes(run) or {}).get('sizes') if order == 'coverage' else None
    with store.Store().read() as db:
        units = [store.Store().unit(uid, db) for uid, in db.execute(
            "SELECT id FROM units WHERE status IN ('active','skeleton','passed','lean_open') "
            "AND coalesce(record->>'kind','')<>'section'")]
    pending = []
    # Exact dispatch order (order_units.txt, one id per line): listed units first, in the listed order.
    order_file = run / 'order_units.txt'
    order = [line.split()[0] for line in order_file.read_text().splitlines()
             if line.strip() and not line.startswith('#')] if order_file.exists() else []
    rank = {uid: index for index, uid in enumerate(order)}
    # Understanding-first list (coordinator, 2026-11-26): listed units and their descendants go first.
    priority_file = run / 'priority_units.txt'
    lines = priority_file.read_text().splitlines() if priority_file.exists() else []
    priority = [line.split()[0] for line in lines if line.strip() and not line.startswith(('#', '-'))]
    demoted = {line[1:].split()[0] for line in lines if line.startswith('-') and line[1:].strip()}  # exact ids, last
    for item in units:
        uid = item['id']
        if only and uid != only:
            continue
        path = run / 'units' / uid / 'state.json'
        state = read(path) if path.exists() else None
        if not runnable(item['status'], state, mode):
            continue
        path_order = tuple(int(part.removeprefix('i')) for part in uid.split('.')[1:])
        size = -sizes.get(uid, (0,))[0] if sizes else 0
        boosted = any(uid == head or uid.startswith(head + '.') for head in priority)
        pending.append((rank.get(uid, len(rank)), item.get('suspected_known', False), uid in demoted, not boosted, size, -item['importance'],
                        len(path_order), path_order, uid))
    return [entry[-1] for entry in sorted(pending)]


def start_unit(run, uid, args, env, fixture, pool):
    with dispatch_lock(run):
        with store.Store().read() as db:
            if store.Store().is_section(uid, db):
                return None  # A section has no Lean entry and no splitter or prover work.
        unit = Unit(run, uid, args, env, fixture)
        state = unit.state if unit.path.exists() else None
        mode = getattr(args, 'stage', DEFAULT_STAGE)
        if not runnable(unit.unit['status'], state, mode):
            return None
        if not unit.write_mode and not unit.state.get('scheduler_started'):
            unit.state['scheduler_started'] = True
            save(unit.path, unit.state)
        return pool.submit(unit.run_unit)


def execute(args):
    run = BASE / 'runs' / args.run
    if run.resolve() != run:
        raise ValueError(f'Unsafe run path {run}')
    for database in (run / 'map' / 'index.sqlite', run / 'store.sqlite'):
        if database.exists():  # roll back any hot journal left by an interrupted writer before read-only opens
            with closing(sqlite3.connect(database, timeout=600)) as recover:
                recover.execute('PRAGMA schema_version').fetchall()
    run_paths(run, args.mock)
    run.mkdir(parents=True, exist_ok=True)
    with scheduler_lock(run):
        with dispatch_lock(run):
            data = manifest(run, args)
            env = configure(run)
            mode = data.get('stage', 'full')
            if getattr(args, 'transcribe', False) and not data.get('transcribe'):
                if mode != 'write':
                    raise ValueError('--transcribe applies to --stage write only')
                data.setdefault('revisions', []).append(dict(time=stamp(), field='transcribe', old=None, new=True))
                data['transcribe'] = True
                save(run / 'manifest.json', data)
            if mode != 'write':
                migrate_known_units(run)
                restore_provisional_folds(run)
        env['RH_V2_STAGE'] = mode
        fixture = read(args.mock) if args.mock else None
        with nav.open_map() as proof:
            cached_summary(proof, proof.resolve(target.ROOT), run / 'dependency-statistics')
        (run / 'pid').write_text(str(os.getpid()))
        import faulthandler, signal
        _stacks = open(run / 'stacks.txt', 'a')
        faulthandler.register(signal.SIGUSR1, file=_stacks, all_threads=True)  # kill -USR1 <pid> dumps every thread's stack
        stop = threading.Event()

        def monitor():
            while not stop.wait(5):
                try:
                    inspect(run)
                except sqlite3.OperationalError:
                    continue  # a database lock is transient; never let the monitor thread die

        thread = threading.Thread(target=monitor, daemon=True)
        thread.start()
        queue_order = getattr(args, 'queue_order', 'importance')  # CLI default: coverage
        sizes_thread = (coverage_progress.refresher(run, stop, getattr(args, 'queue_refresh', coverage_progress.REFRESH_SECONDS))
                        if queue_order == 'coverage' else None)
        try:
            if args.resume_paused:
                with dispatch_lock(run):
                    for file in (run / 'units').glob('*/state.json'):
                        if args.only and file.parent.name != args.only:
                            continue
                        state = read(file)
                        if mode == 'write' and 'write_plan' not in state:
                            continue
                        if state['stage'] == 'paused':
                            state.update(stage=state['resume_stage'], retries={}, acknowledged=sum(
                                alarm['unit'] == file.parent.name for alarm in records(run / 'alarms.jsonl')))
                            save(file, state)
            started = 0
            unit_errors = {}
            with ThreadPoolExecutor(max_workers=args.parallel) as pool:
                running = {}
                while True:
                    free = args.parallel - len(running)
                    if (run / 'hold').exists():
                        free = 0  # operator hold (e.g. usage limit): start no new unit, let running ones finish
                    if args.max_units is not None:
                        free = min(free, args.max_units - started)
                    if free:
                        busy = set(running.values())
                        pending = [uid for uid in queue(run, args.only, queue_order)
                                   if uid not in busy and unit_errors.get(uid, 0) < 3]
                        for uid in pending:
                            if future := start_unit(run, uid, args, env, fixture, pool):
                                running[future] = uid
                                started += 1
                                free -= 1
                                if not free:
                                    break
                    if not running:
                        break
                    completed, _ = wait(running, timeout=60, return_when=FIRST_COMPLETED)  # wake to refill free slots
                    for future in completed:
                        failed_uid = running.pop(future)
                        try:
                            future.result()
                        except Exception as error:  # one unit's failure must not stop the scheduler
                            if not getattr(args, 'continue_on_unit_error', False):
                                raise  # test hook: simulated crashes must stop the run
                            unit_errors[failed_uid] = unit_errors.get(failed_uid, 0) + 1
                            print(f'unit error {failed_uid} #{unit_errors[failed_uid]} (scheduler continues): '
                                  f'{type(error).__name__}: {str(error)[:300]}', flush=True)
                    refresh_manifest(run, data)
        finally:
            stop.set()
            thread.join()
            if sizes_thread:
                sizes_thread.join()
            faulthandler.unregister(signal.SIGUSR1)
            _stacks.close()
            (run / 'pid').unlink(missing_ok=True)
            refresh_manifest(run, data)
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--stage', choices=('skeleton', 'write', 'full'), default=DEFAULT_STAGE)
    parser.add_argument('--lang', default='en')
    parser.add_argument('--max-units', type=int)
    parser.add_argument('--only')
    parser.add_argument('--unpark', metavar='UNIT', help='Release a pending citation and restore its queued work')
    parser.add_argument('--parallel', type=int, default=1)
    parser.add_argument('--resume-paused', action='store_true')
    parser.add_argument('--stop-on-unit-error', dest='continue_on_unit_error', action='store_false',
                        help='Stop the run when one unit raises (default for the CLI: log it and continue)')
    parser.add_argument('--accept-revisions', action='store_true',
                        help='Accept prompt/schema revisions and added citation roles on resume')
    parser.add_argument('--accept-model-change', action='store_true', help='Resume with changed role models; clears unfinished sessions')
    parser.add_argument('--queue-order', choices=('coverage', 'importance'), default='coverage',
                        help='coverage: largest exclusive pending subtree first (refreshed every 20 min); '
                             'importance: importance, then shallower')
    parser.add_argument('--lean-rounds', action='store_true',
                        help='Legacy Lean loop (editor revises and the prover re-runs) instead of the one pass')
    parser.add_argument('--transcribe', action='store_true',
                        help='Write stage: full rigorous transcription (complete proof + appendix of the cited '
                             'project-new theorem-library entries). Recorded in the manifest; later resumes keep it.')
    parser.add_argument('--editor-only', action='store_true',
                        help='Write stage: stop each unit after the editor stage (paused, resume_stage back); '
                             'a later --resume-paused run without this flag continues with back-translation and Lean')
    parser.add_argument('--mock', type=Path)
    parser.add_argument('--crash-after', help=argparse.SUPPRESS)
    args = parser.parse_args()
    os.environ["RH_V2_LANG"] = args.lang
    if not SAFE_ID.fullmatch(args.run) or any(
            uid and not UNIT_ID.fullmatch(uid) for uid in (args.only, args.unpark)):
        parser.error('Invalid run or unit identifier')
    if args.parallel < 1 or args.max_units is not None and args.max_units < 0:
        parser.error('Invalid parallelism or unit limit')
    if args.crash_after and not args.mock:
        parser.error('Crash injection requires mock responses')
    if args.mock:
        scan([args.mock])
        args.mock = args.mock.resolve()
    try:
        print(inspect(unpark(args.run, args.unpark) if args.unpark else execute(args)))
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
