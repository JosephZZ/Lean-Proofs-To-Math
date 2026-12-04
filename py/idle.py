"""Idle detection for a navigating model call (replaces the fixed 30/60-step navigation cap).

A call is idle only when
  (a) the same navigation command set has been requested 3 times within the last 10 requests, or
  (b) (PIPE_TASK ADDENDUM 4) FLAT_CHECKS consecutive `check`/`patch` results have not raised the number of
      declarations in the prover's file that compile with no error and no sorry above its best so far
      (counted per file kind: reconstruction, fidelity, back-translation proposition). Building a
      skeleton (sorries rise first) is therefore not idling, as long as declarations keep closing.
A check the runner rejects before compiling (changed imports or scope, a blocked command) never counts
as progress. On idle the Lean prover and back-translation are escalated, never asked for a half-finished
answer (pipeline.IdleEscalation); other roles are asked for their final answer. RUNAWAY navigation
commands in one call are not an idle rule but a guard against a broken loop: the runner raises an alarm
and pauses the unit.
"""
import collections
import hashlib
import json

REPEATS = 3
WINDOW = 10
FLAT_CHECKS = 15
RUNAWAY = 1000


def command_key(command):
    if command and command[0] in {'check', 'patch'} and len(command) > 1:
        return (command[0], hashlib.sha256(command[1].encode()).hexdigest())
    return tuple(command)


def check_metric(output):
    """Declarations that compile with no error and no sorry, or None when the file was not compiled
    (rejected by the runner, or a result from before this measure existed)."""
    if not isinstance(output, dict) or 'errors' not in output:
        return None
    if 'elaborated' in output:  # a back-translation proposition check: one declaration
        return int(bool(output['elaborated']))
    return output.get('clean_declarations')


class IdleDetector:
    def __init__(self, repeats=REPEATS, flat_checks=FLAT_CHECKS):
        self.repeats, self.flat_checks = repeats, flat_checks
        self.recent = collections.deque(maxlen=WINDOW)
        self.best = {}
        self.last = {}
        self.flat = 0
        self.steps = 0
        self.reason = None

    def feed(self, commands, results=()):
        """Record one navigation request and its results; return the idle reason or None."""
        self.steps += len(commands) or 1
        key = json.dumps(sorted({command_key(command) for command in commands}), ensure_ascii=False)
        self.recent.append(key)
        count = self.recent.count(key)
        if count >= self.repeats and not self.reason:
            self.reason = f'the same navigation command set was requested {count} times within the last {WINDOW} requests'
        for command, result in zip(commands, results):
            if not command or command[0] not in {'check', 'patch'} or not isinstance(result, dict):
                continue
            output = result.get('output')
            kind = ('proposition' if isinstance(result.get('output'), dict) and 'elaborated' in result['output']
                    else output['file'] if isinstance(output, dict) and output.get('file') in {'fidelity', 'reconstruction'}
                    else 'fidelity' if len(command) > 1 and 'v2_fidelity' in command[1] else 'reconstruction')
            metric = check_metric(output)
            # Progress: more clean declarations of this file kind than ever before in the call.
            if metric is not None and metric > self.best.get(kind, 0):
                self.flat = 0
            else:
                self.flat += 1
            if metric is not None:
                self.last[kind] = metric
                self.best[kind] = max(metric, self.best.get(kind, 0))
            if self.flat >= self.flat_checks and not self.reason:
                self.reason = (f'{self.flat} consecutive check results without more declarations compiling with '
                               f'no error and no sorry (last: {self.last or "none compiled"}, '
                               f'best: {self.best or "none"})')
        return self.reason

    def waive(self):
        """Resume navigation after an idle pause: fresh evidence is needed (the best counts stay)."""
        self.reason, self.flat = None, 0
        self.recent.clear()

    @property
    def runaway(self):
        return self.steps >= RUNAWAY
