"""v2: cards as Statement (existing one_sentence) / Why / How with the crux (prototype).

Top-down: a node is written after its parent, and its Why is written from the parent's How (so the two agree).
How names the crux: a child (sub-problem) or a technique of the node's own proof (then the spine stops there and
the technique is explained in a few more sentences).

  wwh.py U0 U0.3 ...        explicit nodes (their ancestors are generated first)
  wwh.py --spine            follow the crux from the root down to a technique
Outputs out/<uid>.json (gpt-6.2-sol via the local Codex CLI, cached).
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, f'{WORK}/journal_pilot')
import pilot as P  # noqa: E402

HERE = Path(__file__).resolve().parent
RW = HERE.parent
rd = (RW / 'site-v1' / 'reader.html').read_text()
D = json.loads(re.search(r'const DATA=(\{.*?\});</script>', rd, re.S).group(1))
N = D['nodes']
LAB = json.loads((RW / 'longpaper' / 'labels.json').read_text())['units']
FP = {u['number']: u for part in ('0', '1', '2', '3', '4') for u in P.units(part)}
TIER = D.get('tier', {})
PROMPT = (HERE / 'prompt_sw.md').read_text()


def fp_text(uid, k=6000):
    num = LAB.get(uid, {}).get('display_number')
    if num == '0':
        num = '0'
    u = FP.get(num)
    return ' '.join(u['text'].split()[:k]) if u else ''


def node_brief(uid):
    n = N[uid]
    c = n.get('card') or {}
    return {'id': uid, 'label': n.get('label'), 'title': n.get('title'), 'kind': n.get('kind'),
            'statement': c.get('one_sentence'),
            'tier': (TIER.get(uid) or {}).get('tier'), 'subtree_size': n.get('size')}


def gen(uid):
    n = N[uid]
    par = n.get('parent')
    parent_out = json.loads((HERE / 'out_v2' / f'{par}.json').read_text()) if par and (HERE / 'out_v2' / f'{par}.json').is_file() else None
    payload = {
        'node': node_brief(uid),
        'card': n.get('card'),
        'longer_explanation': [e.get('text') for e in (n.get('expl') or [])],
        'children': [node_brief(c) for c in n.get('children', [])],
        'parent': node_brief(par) if par else None,
        'parent_wwh': parent_out,
    }
    prompt = (PROMPT + '\n\n# INPUT\n\n```json\n' + json.dumps(payload, ensure_ascii=False, indent=1) + '\n```\n\n# FULL PROOF SECTION OF THE NODE\n\n'
              + fp_text(uid))

    def ok(o):
        try:
            kids = n.get('children', [])
            for l in ('en', 'zh'):
                cr = o[l]['how']['crux']
                cr['children'] = [c for c in (cr.get('children') or []) if c in kids]
                if cr['kind'] == 'technique':
                    cr['children'] = []
                elif cr['kind'] != 'child':
                    return False
                elif not cr['children']:
                    print('crux child not among children; kept without link', uid, l, flush=True)
            return all(o[l]['why'] and o[l]['how']['approach'] for l in ('en', 'zh'))
        except (KeyError, TypeError, AssertionError):
            return False
    return P.codex(HERE / 'out_v2' / f'{uid}.json', prompt, ok)


def ancestors(uid):
    out = []
    while uid:
        out.append(uid)
        uid = N[uid].get('parent')
    return out[::-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('nodes', nargs='*')
    ap.add_argument('--spine', action='store_true')
    ap.add_argument('--all', action='store_true')
    a = ap.parse_args()
    done = []
    for u in a.nodes:
        for x in ancestors(u):
            if x not in done:
                gen(x)
                done.append(x)
    if a.all:
        from concurrent.futures import ThreadPoolExecutor
        level = [D['root']]
        while level:
            with ThreadPoolExecutor(8) as ex:
                list(ex.map(gen, level))
            done += level
            print('level', len(level), flush=True)
            level = [c for u in level for c in N[u].get('children', []) if c in N]
    if a.spine:
        u = D['root']
        while True:
            o = gen(u)
            done.append(u) if u not in done else None
            cr = o['en']['how']['crux']
            print(u, cr['kind'], cr.get('children'), flush=True)
            if cr['kind'] != 'child':
                break
            u = cr['children'][0]
    (HERE / 'out_v2' / 'order.json').write_text(json.dumps(done))
    print('done', len(done))


if __name__ == '__main__':
    main()
