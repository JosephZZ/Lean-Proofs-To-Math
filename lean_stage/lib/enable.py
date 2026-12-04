"""Make prepared LIB units dispatchable (store status draft → skeleton). usage: enable.py RUN (UNIT|all) ..."""
import json, sqlite3, sys
from pathlib import Path
run = Path(__file__).resolve().parents[2] / 'runs' / sys.argv[1]
entries = json.loads((run / 'entries.json').read_text())['units']
wanted = {e['unit'] for e in entries} if sys.argv[2:] == ['all'] else set(sys.argv[2:])
db = sqlite3.connect(run / 'store.sqlite', timeout=600)
n = db.execute(f"UPDATE units SET status='skeleton' WHERE status='draft' AND id IN ({','.join('?' * len(wanted))})",
               sorted(wanted)).rowcount
db.commit()
for e in entries:
    e['enabled'] = e['enabled'] or e['unit'] in wanted
(run / 'entries.json').write_text(json.dumps(dict(json.loads((run / 'entries.json').read_text()), units=entries),
                                             ensure_ascii=False, indent=1) + '\n')
print('enabled', n)
