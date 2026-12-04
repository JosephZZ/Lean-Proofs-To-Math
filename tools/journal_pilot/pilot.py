"""Journal-version pilot on one part of the Full Proof (default: Section 2, Theorem A / short forms).

tier (one call for the whole part) -> write (per unit) -> referee (per unit) -> revise, up to --rounds.
Source: longpaper/long_paper.md (published text, corrections applied). Every role gpt-6.2-sol, local Codex CLI, read-only.
Outputs in out/<part>/: tier.json, r<k>/{write,referee,revise}/<num>.json, journal.md, stats.json.
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import RH_CODEX_BIN, RH_TMP  # machine paths: py/rhpaths.py
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
WORK = HERE.parent
BIN = RH_CODEX_BIN
MODEL = 'gpt-6.2-sol'
FEATURES = ('shell_tool', 'unified_exec', 'apps', 'plugins', 'remote_plugin', 'multi_agent', 'view_image', 'goals', 'memories')
P = {k: (HERE / f'prompt_{k}.md').read_text() for k in ('tier', 'write', 'referee', 'revise')}


def words(s):
    return len(s.split())


def save(p, v):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(v, ensure_ascii=False, indent=1))


def codex(target, prompt, valid, effort='high'):
    target = Path(target)
    if target.is_file():
        return json.loads(target.read_text())
    target.parent.mkdir(parents=True, exist_ok=True)
    target.with_suffix('.prompt.md').write_text(prompt)
    cmd = [BIN, '-a', 'never', 'exec', '--sandbox', 'read-only', '--ephemeral', '--ignore-user-config', '--ignore-rules',
           '--skip-git-repo-check', '-m', MODEL, '--json', '-c', 'web_search="disabled"', '-c', 'mcp_servers={}',
           '-c', 'project_doc_max_bytes=0', '-c', f'model_reasoning_effort="{effort}"']
    for f in FEATURES:
        cmd += ['-c', f'features.{f}=false']
    cmd.append('-')
    env = dict(os.environ)
    env.pop('OPENAI_API_KEY', None)
    last = None
    for attempt in range(3):
        try:
            with tempfile.TemporaryDirectory(prefix='rh-jp-', dir=str(RH_TMP)) as scratch:
                done = subprocess.run(cmd, cwd=scratch, env=env, input=prompt, capture_output=True, text=True, timeout=2400)
            events = [json.loads(l) for l in done.stdout.splitlines() if l.strip()]
            if done.returncode != 0:
                raise RuntimeError(' / '.join(str(e.get('message', e.get('error', ''))) for e in events
                                              if e['type'] in ('error', 'turn.failed'))[:400] or f'exit {done.returncode}')
            texts = [e['item']['text'] for e in events
                     if e['type'] == 'item.completed' and e['item']['type'] == 'agent_message']
            assert texts
            m = re.search(r'```(?:json)?\s*(.+?)```', texts[-1], re.S)
            out = json.loads(m[1] if m else texts[-1])
            assert valid(out), 'invalid output'
            save(target, out)
            return out
        except (RuntimeError, ValueError, AssertionError, KeyError, subprocess.TimeoutExpired) as exc:
            last = exc
            target.with_suffix(f'.err{attempt}.txt').write_text(str(exc)[:2000])
    raise RuntimeError(f'{target.name}: {last}')


# ---------- source ----------
LP = (WORK / 'longpaper' / 'long_paper.md').read_text()
MAIN, APP = LP[:LP.index('## Appendix A.')], LP[LP.index('## Appendix A.'):LP.index('## Appendix D.')]
APPX = {}
for chunk in re.split(r'(?m)^<a id="a-', APP)[1:]:
    aid, body = chunk.split('"></a>', 1)
    body = re.split(r'(?m)^### ', body)[0].strip()
    APPX[aid] = body


def units(part):
    secs = re.split(r'(?m)^(#{2,9} \d+(?:\.\d+)*\. .*)$', MAIN)
    out = []
    for i in range(1, len(secs), 2):
        num = re.match(r'#+ (\S+)\. ', secs[i]).group(1)
        if num == part or num.startswith(part + '.'):
            out.append({'number': num, 'title': secs[i].split('. ', 1)[1].strip(), 'text': secs[i + 1].strip()})
    for u in out:
        m = re.search(r'(?m)^(?:\*\*)?(?:Main )?Theorem ' + re.escape(u['number']) + r'\.', u['text'])
        st = u['text'][m.start():] if m else ''
        st = st[:2] + re.split(r'(?m)^(?:\*\*|\*Proof|Proof)', st[2:])[0]
        st = st.strip()
        u['statement'] = ' '.join(st.split()[:1500])
        u['intro'] = ' '.join(u['text'].split('\n\n')[0].split()[:250])
        u['refs'] = sorted(set(re.findall(r'\(#a-([^)]+)\)', u['text'])))
        u['children'] = [v['number'] for v in out if v['number'].rsplit('.', 1)[0] == u['number'] and '.' in v['number']]
        u['parent'] = u['number'].rsplit('.', 1)[0] if '.' in u['number'] else ''
    return out


def appendix_block(u):
    return '\n\n'.join(f'<<{a}>>\n{APPX[a]}' for a in u['refs'] if a in APPX)


def child_block(u, U):
    return '\n\n'.join(U[c]['statement'] for c in u['children']) or '(none)'


def reference(u, U):
    return ('# COMPLETE VERSION (Full Proof): the unit\'s own section\n\n' + u['text'] +
            '\n\n# COMPLETE VERSION: library results it cites (Full Proof appendix)\n\n' + (appendix_block(u) or '(none)'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--part', default='2')
    ap.add_argument('--rounds', type=int, default=3)
    ap.add_argument('--workers', type=int, default=8)
    a = ap.parse_args()
    OUT = HERE / 'out' / a.part
    UL = units(a.part)
    U = {u['number']: u for u in UL}
    print('units', len(UL), 'full-proof words', sum(words(u['text']) for u in UL), flush=True)

    listing = '\n\n'.join(f"## {u['number']}. {u['title']} (parent: {u['parent'] or '-'}; Full Proof {words(u['text'])} words)\n\n"
                          f"Introduction: {u['intro']}\n\nStatement: {u['statement']}" for u in UL)
    tier = codex(OUT / 'tier.json', P['tier'] + '\n\n# UNITS\n\n' + listing,
                 lambda o: {x['number'] for x in o.get('units', [])} == set(U))
    T = {x['number']: x for x in tier['units']}
    print('tiers', {k: sum(x['tier'] == k for x in T.values()) for k in ('KEY', 'TECHNICAL', 'ROUTINE')},
          'budget', sum(x['budget'] for x in T.values()), flush=True)

    def hard(n):
        return int(T[n]['budget'] * 1.4) + 60

    def rules(n):
        return P['write'].format(tier=T[n]['tier'], budget=T[n]['budget'], hard=hard(n))

    def write(n):
        u = U[n]
        return codex(OUT / 'r0' / 'write' / f'{n}.json',
                     rules(n) + '\n\n# CHILD UNITS (statements; proved in their own sections)\n\n' + child_block(u, U) +
                     '\n\n' + reference(u, U),
                     lambda o: isinstance(o.get('text'), str) and 0 < words(o['text']) <= hard(n))['text']

    with ThreadPoolExecutor(a.workers) as pool:
        cur = dict(zip(U, pool.map(write, U)))
    status = {n: 'REVISE' for n in U}
    hist = []
    for r in range(1, a.rounds + 1):
        todo = [n for n in U if status[n] != 'ACCEPT']
        if not todo:
            break

        def referee(n):
            u = U[n]
            return codex(OUT / f'r{r}' / 'referee' / f'{n}.json',
                         P['referee'] + '\n\n# JOURNAL TEXT OF THE UNIT\n\n' + cur[n] +
                         '\n\n# CITED RESULTS OF THE SAME PAPER (statements)\n\n' + child_block(u, U) + '\n\n' + reference(u, U),
                         lambda o: o.get('verdict') in ('ACCEPT', 'REVISE'))

        with ThreadPoolExecutor(a.workers) as pool:
            rep = dict(zip(todo, pool.map(referee, todo)))
        for n in todo:
            status[n] = rep[n]['verdict']
        acc = sum(v == 'ACCEPT' for v in status.values())
        hist.append({'round': r, 'refereed': len(todo), 'accept_total': acc})
        print(f'r{r}: refereed {len(todo)}, accepted total {acc}/{len(U)}', flush=True)
        bad = [n for n in todo if status[n] == 'REVISE']
        if r == a.rounds or not bad:
            break

        def revise(n):
            u = U[n]
            return codex(OUT / f'r{r}' / 'revise' / f'{n}.json',
                         P['revise'].format(hard=hard(n)) + '\n\n# RULES FOR THE JOURNAL TEXT\n\n' + rules(n) +
                         '\n\n# CURRENT TEXT\n\n' + cur[n] + '\n\n# REFEREE REPORT\n\n```json\n' +
                         json.dumps(rep[n], ensure_ascii=False, indent=1) + '\n```\n\n# CHILD UNITS (statements)\n\n' +
                         child_block(u, U) + '\n\n' + reference(u, U),
                         lambda o: isinstance(o.get('text'), str) and 0 < words(o['text']) <= hard(n))['text']

        with ThreadPoolExecutor(a.workers) as pool:
            for n, t in zip(bad, pool.map(revise, bad)):
                cur[n] = t

    save(OUT / 'final.json', {n: {'tier': T[n]['tier'], 'budget': T[n]['budget'], 'status': status[n], 'text': cur[n]} for n in U})
    md = '\n\n'.join(cur[n].strip() for n in U)
    (OUT / 'journal.md').write_text(md)
    by = {}
    for n in U:
        t = T[n]['tier']
        by.setdefault(t, {'units': 0, 'words': 0, 'full_proof_words': 0})
        by[t]['units'] += 1
        by[t]['words'] += words(cur[n])
        by[t]['full_proof_words'] += words(U[n]['text'])
    stats = {'units': len(U), 'accepted': sum(v == 'ACCEPT' for v in status.values()), 'journal_words': words(md),
             'full_proof_words': sum(words(u['text']) for u in UL),
             'full_proof_appendix_words_cited': sum(words(APPX[x]) for x in {r for u in UL for r in u['refs']} if x in APPX),
             'by_tier': by, 'rounds': hist, 'not_accepted': [n for n in U if status[n] != 'ACCEPT']}
    save(OUT / 'stats.json', stats)
    print(json.dumps(stats, indent=1))


if __name__ == '__main__':
    main()
