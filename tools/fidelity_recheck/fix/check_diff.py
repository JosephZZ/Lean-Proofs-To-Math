"""Every changed hunk of long_paper.md must be explained by an applied edit: the deleted words must occur in the `old`
text and the inserted words in the `new` text of one applied edit. Usage: check_diff.py OLD NEW"""
import difflib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
edits = []
for p in sorted((HERE / 'outcomes').glob('*.json')):
    r = json.loads(p.read_text())
    if r.get('outcome') != 'applied':
        continue
    rnd = next(x for x in r['rounds'] if x.get('written'))
    for e in rnd['proposal']['edits']:
        edits.append((r['id'], e['old'], e['new']))


def norm(s):
    s = re.sub(r'\]\(#[^)]*\)', ']', s)  # link targets added by the assembler
    return ' '.join(re.sub(r'[\[\]*`]', '', s).split())


def explained(ow, nw):
    o, n = norm(' '.join(ow)), norm(' '.join(nw))
    for rid, eo, en in edits:
        if (not n or n in norm(en)) and (not o or o in norm(eo)):
            return rid
    return None


a = Path(sys.argv[1]).read_text().split('\n')
b = Path(sys.argv[2]).read_text().split('\n')
out = subprocess.run(['diff', sys.argv[1], sys.argv[2]], capture_output=True, text=True).stdout
bad, ok = [], {}
for line in out.splitlines():
    m = re.match(r'^(\d+)(?:,(\d+))?([acd])(\d+)(?:,(\d+))?$', line)
    if not m:
        continue
    i1, i2 = int(m[1]), int(m[2] or m[1])
    j1, j2 = int(m[4]), int(m[5] or m[4])
    old = '\n'.join(a[i1 - 1:i2]) if m[3] != 'a' else ''
    new = '\n'.join(b[j1 - 1:j2]) if m[3] != 'd' else ''
    ows, nws = old.split(' '), new.split(' ')
    w = difflib.SequenceMatcher(None, ows, nws, autojunk=False)
    for t, x1, x2, y1, y2 in w.get_opcodes():
        if t == 'equal':
            continue
        rid = explained(ows[x1:x2], nws[y1:y2])
        if rid:
            ok[rid] = ok.get(rid, 0) + 1
        else:
            bad.append((i1, ' '.join(ows[x1:x2])[:300], ' '.join(nws[y1:y2])[:300]))
print('explained word-hunks per item:', json.dumps(ok, ensure_ascii=False))
print('UNEXPLAINED:', len(bad))
for x in bad:
    print(x)
