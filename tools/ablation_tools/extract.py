"""Original first Lean-prover message (prompt + Inputs payload) of a unit, from its Codex session (read-only)."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import REPO, RH_CODEX_HOME  # machine paths: py/rhpaths.py
import json, re, glob
from pathlib import Path
SESS = Path(f'{RH_CODEX_HOME}/sessions')

def first_call(run, u):
    d = REPO / 'runs' / run / 'units' / u
    calls = sorted(((int(m.group(1)), p) for p in d.glob('call-*-lean_prover-0.json') if (m := re.match(r'call-(\d+)-', p.name))))
    return calls[0]

def message(run, u):
    serial, p = first_call(run, u)
    sid = json.load(open(p))['session']
    f = next(iter(glob.glob(str(SESS / '**' / f'*{sid}*.jsonl'), recursive=True)))
    for line in open(f):
        x = json.loads(line)
        pl = x.get('payload') or {}
        if x.get('type') == 'response_item' and pl.get('type') == 'message' and pl.get('role') == 'user':
            text = ''.join(c.get('text', '') for c in pl.get('content', []))
            if '\nInputs:\n' in text:
                prompt, inputs = text.split('\nInputs:\n', 1)
                return serial, sid, prompt, json.loads(inputs)
    raise ValueError('no inputs message')

if __name__ == '__main__':
    import sys
    s, sid, prompt, inp = message(sys.argv[1], sys.argv[2])
    print(s, sid, len(prompt), list(inp.keys()))
    print({k: (len(json.dumps(v)) if not isinstance(v, str) else len(v)) for k, v in inp.items()})
