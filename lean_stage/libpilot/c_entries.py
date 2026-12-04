"""Build LIBC entries (prep.py input) from the Codex transcriptions in LIBPILOT_DIR/C/transcribe.
usage: c_entries.py OUT.json [--only-new RUN]   (--only-new: leave out names already prepared in runs/RUN)"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, os, sys
from pathlib import Path
ROOT = Path(os.environ.get('LIBPILOT_DIR', f'{WORK}/libpilot'))
REPO = Path(__file__).resolve().parents[2]
sel = json.loads((ROOT / 'select.json').read_text())
done = set()
if '--only-new' in sys.argv:
    run = sys.argv[sys.argv.index('--only-new') + 1]
    done = {u['name'] for u in json.loads((REPO / 'runs' / run / 'entries.json').read_text())['units']}
out = []
for i in sel['C']:
    p = ROOT / 'C/transcribe' / f'{i}.meta.json'
    t = json.loads(p.read_text()).get('parsed') if p.exists() else None
    if not t or not t.get('statement') or not t.get('proof'):
        print('missing transcription', i); continue
    if t['name'] in done:
        continue
    corr = [c for c in t.get('correspondence') or [] if isinstance(c, dict) and c.get('human') and c.get('lean')]
    out.append(dict(name=t['name'], level='libC', owner='LIBC', owners=[], run='LIBC', statement=t['statement'],
                    proof=t['proof'], reason='project-internal Lib declaration; Codex transcription (libpilot)',
                    correspondence=corr, triage_id=i))
Path(sys.argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
print(len(out), 'entries ->', sys.argv[1]); print(' '.join(e['name'] for e in out))
