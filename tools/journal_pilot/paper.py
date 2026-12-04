"""Journal paper (all 113 units) following out/outline.json.

  1. write each unit in its role and journal label (prompt_paper_write.md), referee (prompt_referee.md), revise, up to --rounds;
  2. frame: section introductions, §2 setting/notation, §1 introduction + abstract;
  3. assemble out/paper/paper.md (+ final.json, frame.json, stats.json). build_web.py --paper turns it into web.json.
Every role gpt-6.2-sol via the local Codex CLI (pilot.codex), read-only; all calls cached per target file.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pilot as P  # noqa: E402

HERE = P.HERE
OUT = HERE / 'out' / 'paper'
O = json.loads((HERE / 'out' / 'outline.json').read_text())
T = {x['number']: x for x in json.loads((HERE / 'out' / 'tier_all.json').read_text())['units']}
UL = [u for part in ('0', '1', '2', '3', '4') for u in P.units(part)]
U = {u['number']: u for u in UL}
W = (HERE / 'prompt_paper_write.md').read_text()
RV = (HERE / 'prompt_paper_revise.md').read_text()
REF = (HERE / 'prompt_referee.md').read_text()

# ---------- placement: unit -> role, label, section, subsection, appendix letter, budget
APPX = {u: a['letter'] for a in O['appendices'] for u in a['units']}
PL = {}
for s in O['sections']:
    for ss in s['subsections']:
        for x in ss['units']:
            PL[x['unit']] = dict(unit=x['unit'], role=x['role'], label=x['label'], sec=s['number'], sectitle=s['title'],
                                 sub=ss['number'], subtitle=ss['title'], appx=APPX.get(x['unit'], ''))
for s in O['sections']:
    us = [x['unit'] for ss in s['subsections'] for x in ss['units']]
    raw = {u: (min(T[u]['budget'], 200) if PL[u]['role'] == 'inline' else T[u]['budget']) for u in us}
    scale = s['budget'] / max(sum(raw.values()), 1)
    for u in us:
        PL[u]['budget'] = max(120, int(round(raw[u] * min(scale, 1.6), -1)))
for n, p_ in PL.items():   # inline units are claims inside the proof of the result that uses them
    if p_['role'] == 'inline' and p_['label'].startswith('Proof of '):
        p_['label'] = 'Claim ' + p_['label'].split()[-1] + 'a'
ORDER = [x['unit'] for s in O['sections'] for ss in s['subsections'] for x in ss['units']]
assert set(ORDER) == set(U), set(U) ^ set(ORDER)


def label_of(n):
    return PL[n]['label'] if n in PL else f'Full Proof Theorem {n}'


LABELS = '\n'.join(f"- Full Proof §{n} ({U[n]['title']}) = journal **{PL[n]['label']}** [{PL[n]['role']}, §{PL[n]['sub']}]" for n in ORDER)
SKELETON = '\n'.join([f"§1 Introduction", f"§{O['notation_section']['number']} {O['notation_section']['title']}"] +
                     [f"§{s['number']} {s['title']}: " + '; '.join(f"§{ss['number']} {ss['title']}" for ss in s['subsections'])
                      for s in O['sections']] + [f"Appendix {a['letter']} {a['title']}" for a in O['appendices']])
NOTATION = '\n'.join('- ' + i for i in O['notation_section']['items'])
CONTEXT = ('# ARCHITECTURE OF THE PAPER\n\n' + SKELETON + '\n\n# GLOBAL CONVENTIONS FIXED IN §2\n\n' + NOTATION +
           '\n\n# JOURNAL LABELS OF ALL RESULTS\n\n' + LABELS)


def hard(n):
    return int(PL[n]['budget'] * 1.4) + 60


def nwords(o):
    return P.words(o.get('text', '')) + P.words(o.get('appendix_text', '') or '')


def ok_text(n):
    return lambda o: isinstance(o.get('text'), str) and 0 < nwords(o) <= hard(n) and (
        PL[n]['role'] != 'appendix' or bool((o.get('appendix_text') or '').strip()))


def children(u):
    return '\n\n'.join(f"[journal {label_of(c)} = Full Proof Theorem {c}]\n{U[c]['statement']}" for c in u['children']) or '(none)'


def rules(n):
    p = PL[n]
    return W.format(unit=n, label=p['label'], role=p['role'], sub=p['sub'], subtitle=p['subtitle'], sec=p['sec'],
                    sectitle=p['sectitle'], budget=p['budget'], hard=hard(n), appx=p['appx'] or '?')


def as_text(o):
    t = o['text'].strip()
    if (o.get('appendix_text') or '').strip():
        t += '\n\n[APPENDIX PART]\n\n' + o['appendix_text'].strip()
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--workers', type=int, default=8)
    ap.add_argument('--only', nargs='*', help='unit numbers (smoke test)')
    a = ap.parse_args()
    todo0 = a.only or ORDER
    print('units', len(todo0), 'budget', sum(PL[n]['budget'] for n in todo0), flush=True)

    def write(n):
        return P.codex(OUT / 'r0' / 'write' / f'{n}.json',
                       rules(n) + '\n\n' + CONTEXT + '\n\n# RESULTS OF THE PAPER THIS UNIT USES (statements; proved in their own places)\n\n' +
                       children(U[n]) + '\n\n' + P.reference(U[n], U), ok_text(n))

    with ThreadPoolExecutor(a.workers) as pool:
        cur = dict(zip(todo0, pool.map(write, todo0)))
    status = {n: 'REVISE' for n in todo0}
    hist = []
    for r in range(1, a.rounds + 1):
        todo = [n for n in todo0 if status[n] != 'ACCEPT']
        if not todo:
            break

        def referee(n):
            return P.codex(OUT / f'r{r}' / 'referee' / f'{n}.json',
                           REF + f"\n\n(The unit is journal {PL[n]['label']}, role {PL[n]['role']}; results of the paper are cited by journal labels, table below. "
                           'Text after [APPENDIX PART] is the proof the paper gives in its appendix.)\n\n# JOURNAL TEXT OF THE UNIT\n\n' + as_text(cur[n]) +
                           '\n\n# CITED RESULTS OF THE SAME PAPER (statements)\n\n' + children(U[n]) + '\n\n# JOURNAL LABELS\n\n' + LABELS +
                           '\n\n' + P.reference(U[n], U),
                           lambda o: o.get('verdict') in ('ACCEPT', 'REVISE'))

        with ThreadPoolExecutor(a.workers) as pool:
            rep = dict(zip(todo, pool.map(referee, todo)))
        for n in todo:
            status[n] = rep[n]['verdict']
        hist.append({'round': r, 'refereed': len(todo), 'accept_total': sum(v == 'ACCEPT' for v in status.values())})
        print(f"r{r}: refereed {len(todo)}, accepted {hist[-1]['accept_total']}/{len(todo0)}", flush=True)
        bad = [n for n in todo if status[n] == 'REVISE']
        if r == a.rounds or not bad:
            break

        def revise(n):
            return P.codex(OUT / f'r{r}' / 'revise' / f'{n}.json',
                           RV.format(hard=hard(n)) + '\n\n# RULES FOR THE JOURNAL TEXT\n\n' + rules(n) + '\n\n' + CONTEXT +
                           '\n\n# CURRENT TEXT\n\n```json\n' + json.dumps({'text': cur[n]['text'], 'appendix_text': cur[n].get('appendix_text', '')}, ensure_ascii=False) +
                           '\n```\n\n# REFEREE REPORT\n\n```json\n' + json.dumps(rep[n], ensure_ascii=False, indent=1) +
                           '\n```\n\n# RESULTS OF THE PAPER THIS UNIT USES (statements)\n\n' + children(U[n]) + '\n\n' + P.reference(U[n], U),
                           ok_text(n))

        with ThreadPoolExecutor(a.workers) as pool:
            for n, t in zip(bad, pool.map(revise, bad)):
                cur[n] = t
    final = {n: dict(PL[n], tier=T[n]['tier'], status=status[n], text=cur[n]['text'], appendix_text=cur[n].get('appendix_text', '') or '')
             for n in todo0}
    P.save(OUT / ('final.json' if not a.only else 'final_smoke.json'), final)
    if a.only:
        print(json.dumps({n: (v['status'], P.words(v['text'])) for n, v in final.items()}))
        return
    P.save(OUT / 'units_stats.json', {'units': len(final), 'accepted': sum(v['status'] == 'ACCEPT' for v in final.values()),
                                      'words': sum(P.words(v['text']) + P.words(v['appendix_text']) for v in final.values()),
                                      'rounds': hist, 'not_accepted': [n for n in ORDER if final[n]['status'] != 'ACCEPT']})
    print('units done', flush=True)


if __name__ == '__main__':
    main()
