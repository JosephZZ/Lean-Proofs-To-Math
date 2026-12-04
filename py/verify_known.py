"""Verify parked citations in a run independently of its decomposition queue."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import re
import sqlite3
import subprocess

from jsonschema import ValidationError

from dependency_stats import known_subtree
import model_client
import nav
from pipeline import UNIT_ID, configure, existing_run, migrate_known_units, read
from source import lean_name, mathlib_check
from store import KNOWN_VERDICTS, Store
from watch import append, inspect, stamp


def mathlib_name(value):
    value = value.replace('`', '').strip()
    value = re.sub(r'^Mathlib\s*:\s*', '', value, flags=re.IGNORECASE)
    return re.sub(r'\s*\.\s*', '.', value).removeprefix('_root_.')


class Verification:
    def __init__(self, run, unit, lang, env):
        self.run, self.unit, self.lang, self.env = run, unit, lang, env
        self.uid = unit['id']
        self.theorem, = unit['theorems']
        self.directory = run / 'units' / self.uid
        self.directory.mkdir(parents=True, exist_ok=True)
        self.round = len(unit['known_verification_history']) + 1
        self.web_search_events = set()

    def event(self, action, summary, role='program', **data):
        append(self.directory / 'events.jsonl', dict(time=stamp(), role=role, stage='known_verify',
               round=self.round, action=action, summary=summary, **data))

    def model_event(self, action, summary, **data):
        if action == 'web_search':
            # Codex reports item events; the Claude CLI reports the web tool by name.
            self.web_search_events.add(f'{data.get("cli_event", "tool_use")}:{data.get("item_type", "web_search")}')
        self.event(action, summary, role='verifier', **data)

    def model(self, payload):
        sandbox = model_client.sandbox_path(self.run, self.uid, 'verifier')
        return model_client.research('verifier', payload, sandbox, self.lang, self.env,
                                     self.model_event, f'known-verify-{self.round}')

    def unverifiable(self, reason):
        claim = self.unit['known_claim']
        ref = mathlib_name(claim.get('mathlib_name', '')) if claim['kind'] == 'mathlib' else claim.get('theorem_ref', '')
        return dict(verdict='unverifiable', source=dict(kind=claim['kind'], citation=claim['citation'],
                    theorem_ref=ref), evidence=reason, mismatch_notes=reason)

    def downgrade(self, result, reason):
        self.event('downgrade', reason, model_verdict=result['verdict'])
        notes = '\n'.join(filter(None, (result['mismatch_notes'], reason)))
        return result | dict(verdict='unverifiable', mismatch_notes=notes, model_verdict=result['verdict'])

    def check(self):
        claim = self.unit['known_claim']
        payload = dict(precise_statement=self.unit['precise_statement'], known_claim=claim)
        if self.unit['known_verification_history']:
            payload['previous_verdicts'] = self.unit['known_verification_history']
        if claim['kind'] == 'mathlib':
            name = mathlib_name(claim.get('mathlib_name', ''))
            try:
                lean_name(name)
            except ValueError:
                return self.unverifiable('The claim needs a valid Mathlib declaration name.')
            self.event('compile_start', 'Checking the claimed Mathlib declaration')
            try:
                signature = mathlib_check([name], cache=self.run / 'mathlib-checks.sqlite', allow_missing=True).get(name)
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                self.event('compile_end', 'Lean could not complete the Mathlib declaration check')
                return self.unverifiable(f'Lean could not check {name}: {error}')
            self.event('compile_end', 'Mathlib declaration check finished')
            if not signature:
                return self.unverifiable(f'Lean could not find {name} after importing Mathlib.')
            payload.update(mathlib_signature=signature, known_claim=claim | {'mathlib_name': name})
        with nav.open_map(allow_lean=False, index=self.run / 'map') as proof:
            signature = proof.statements([self.theorem])[0]['text']
        if not signature:
            return self.unverifiable('The unit has no indexed Lean signature to compare.')
        payload['lean_signature'] = signature
        result = self.model(payload)
        if 'mathlib_signature' in payload:
            result['mathlib_signature'] = payload['mathlib_signature']
        if result['verdict'] in KNOWN_VERDICTS:
            cited = result['source']
            if claim['kind'] in {'paper', 'book'} and not self.web_search_events:
                return self.downgrade(result, 'No web-search event was observed in this verifier session.')
            if cited['kind'] != claim['kind']:
                return self.downgrade(result, 'The reported source kind differs from the claim.')
            if claim['kind'] == 'mathlib':
                if mathlib_name(cited['theorem_ref']) != name:
                    return self.downgrade(result, 'The reported source differs from the declaration checked by Lean.')
                result['source'] = cited | {'theorem_ref': name}
        return result

    def run_attempt(self):
        self.event('stage', 'Started citation verification')
        try:
            result = self.check()
        except (OSError, RuntimeError, ValueError, ValidationError) as error:
            reason = str(error).partition('\n')[0] or type(error).__name__
            result = self.unverifiable(f'Verifier attempt failed: {reason}')
        repo = Store()
        with repo.connect() as db:
            current = repo.unit(self.uid, db)
            if any(current[field] != self.unit[field] for field in ('status', 'known_claim', 'branch_claim')):
                self.event('skip', 'The unit or its claim changed during verification', status=current['status'])
                return self.uid, 'skipped', current['status']
            confirmed = result['verdict'] in KNOWN_VERDICTS
            if confirmed and current['used_units'] and not current['branch_claim']:
                result = self.downgrade(result, 'The unit already has decomposition edges.')
                confirmed = False
            attempt = result | dict(time=stamp(), web_search_events=sorted(self.web_search_events))
            status = 'claimed_known'
            entry = attempt
            if confirmed:
                with nav.open_map(allow_lean=False, index=self.run / 'map') as proof:
                    names, protected = known_subtree(proof, db, self.theorem, self.run / 'dependency-statistics')
                for name in protected:
                    self.event('warning', f'{name} sits inside known result {self.theorem}. '
                               'Its dominator branch has been kept visible.', theorem=name)
                repo.set_known_fold(self.uid, names, db)
                entry = attempt | dict(name=self.theorem, library='theorems', status='final',
                                       text=current['precise_statement'], declaration_count=len(names))
                status = 'known_confirmed'
            elif current['status'] == 'known_confirmed':
                repo.set_known_fold(self.uid, [], db)
            repo.update_unit(self.uid, db=db, known_verification=entry,
                             known_verification_history=[*current['known_verification_history'], attempt])
            db.execute('UPDATE units SET status=? WHERE id=?', (status, self.uid))
        self.event('result', result['verdict'], status=status, web_search_events=attempt['web_search_events'])
        return self.uid, result['verdict'], status


def execute(run_name, parallel, recheck=None):
    run = existing_run(run_name)
    with (run / 'known-verify.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        env = configure(run)
        manifest = read(run / 'manifest.json')
        migrate_known_units(run)
        repo = Store()
        with repo.read() as db:
            if recheck is None:
                units = [repo.unit(uid, db) for uid, in db.execute(
                    "SELECT id FROM units WHERE status='claimed_known' ORDER BY id")]
            else:
                unit = repo.unit(recheck, db)
                if unit['status'] != 'known_confirmed':
                    raise ValueError(f'{recheck} is not a known-confirmed unit')
                units = [unit]
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            jobs = [pool.submit(Verification(run, unit, manifest['lang'], env).run_attempt) for unit in units]
            return run, [job.result() for job in jobs]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run')
    parser.add_argument('--parallel', type=int, default=1)
    parser.add_argument('--recheck', metavar='UNIT', help='Verify a confirmed citation again')
    args = parser.parse_args()
    if args.parallel < 1:
        parser.error('Parallelism must be at least one')
    if args.recheck and not UNIT_ID.fullmatch(args.recheck):
        parser.error('Invalid unit identifier')
    try:
        run, results = execute(args.run, args.parallel, args.recheck)
        for uid, verdict, status in results:
            print(f'{uid} {verdict} → {status}')
        print(inspect(run))
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
