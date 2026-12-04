"""Crux box text, mixed style (where it gets stuck / why it is hard / the new idea), for every node of out_v2.
The crux choice (kind, children, name) of out_v2 is kept; only the text is rewritten, then checked once against the
Full Proof section by a second call (which may correct it). Output out_v3_crux/<uid>.json {en, zh, check}.
  crux_v3.py [uids...]   (default: all)
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sw  # noqa: E402

P, N, HERE = sw.P, sw.N, sw.HERE
OUT = HERE / 'out_v3_crux'
PROMPT = (HERE / 'prompt_crux.md').read_text()
CHECK = """You check the "crux" box of one node of an explanation graph of a proof of the Riemann Hypothesis against the
node's Full Proof section and inputs. The box says, in 2-4 plain sentences, where the real difficulty of the node's proof
lies, why it is hard, and the new idea that overcomes it. List only real errors: a mathematically wrong or unsupported claim,
a result credited with something another result does, a wrong label, an invented quantity, or a Chinese text that says
something different from the English. Missing details, omitted steps or other sub-arguments are NOT problems: the box is
deliberately short. Do not rewrite. Return a single JSON object in a ```json fenced block:
{"verdict": "ok"|"fix", "problems": [str]}"""


def ok_text(o):
    return all(isinstance(o.get(l), str) and o[l].strip() for l in ('en', 'zh')) and len(o['en'].split()) <= 110


def payload(uid):
    n = N[uid]
    w = json.loads((HERE / 'out_v2' / f'{uid}.json').read_text())
    cr = w['en']['how']['crux']
    return {
        'node': sw.node_brief(uid),
        'summary': n.get('core'),
        'card': n.get('card'),
        'crux': {'kind': cr['kind'], 'name': cr.get('name'), 'children': [sw.node_brief(c) for c in cr.get('children') or []],
                 'evidence_for_choice': w.get('crux_reason'), 'previous_text': cr.get('text')},
        'how_approach': w['en']['how'].get('approach'),
        'other_children': [sw.node_brief(c) for c in n.get('children', []) if c not in (cr.get('children') or [])],
    }


def run(uid):
    pl = json.dumps(payload(uid), ensure_ascii=False, indent=1)
    src = '\n\n# INPUT\n\n```json\n' + pl + '\n```\n\n# FULL PROOF SECTION OF THE NODE\n\n' + sw.fp_text(uid)
    cur = P.codex(OUT / 'gen' / f'{uid}.json', PROMPT + src, ok_text)
    hist = []
    R = int(__import__('os').environ.get('CRUX_ROUNDS', 3))
    for r in range(R):
        c = P.codex(OUT / 'check' / f'{uid}.r{r}.json', CHECK + '\n\n# CRUX BOX\n\n```json\n' +
                    json.dumps({'en': cur['en'], 'zh': cur['zh']}, ensure_ascii=False) + '\n```' + src,
                    lambda o: o.get('verdict') in ('ok', 'fix'))
        hist.append(c)
        if c['verdict'] == 'ok' or r == R - 1:
            break
        cur = P.codex(OUT / 'rev' / f'{uid}.r{r}.json', PROMPT + '\n\n# YOUR PREVIOUS TEXT\n\n```json\n' +
                      json.dumps({'en': cur['en'], 'zh': cur['zh']}, ensure_ascii=False) +
                      '\n```\n\n# ERRORS FOUND BY A CHECKER (correct exactly these; keep the structure, plain style and length)\n\n' +
                      '\n'.join('- ' + x for x in c.get('problems') or []) + src, ok_text)
    fin = {'en': cur['en'], 'zh': cur['zh'], 'check': hist[-1]['verdict'], 'rounds': len(hist),
           'problems': [c.get('problems') or [] for c in hist]}
    (OUT / f'{uid}.json').write_text(json.dumps(fin, ensure_ascii=False, indent=1))
    return uid, fin['check']


def main():
    us = sys.argv[1:] or sorted(f.stem for f in (HERE / 'out_v2').glob('U*.json') if not f.stem.endswith('.prompt') and f.stem in N)
    (OUT / 'gen').mkdir(parents=True, exist_ok=True)
    (OUT / 'check').mkdir(parents=True, exist_ok=True)
    (OUT / 'rev').mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(run, us))
    print('done', len(res), {v: sum(r[1] == v for r in res) for v in ('ok', 'fix')})


if __name__ == '__main__':
    main()
