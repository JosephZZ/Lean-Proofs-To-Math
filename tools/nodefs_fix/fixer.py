"""Draft repairs for the no-definitions partial units. One Codex call per unit, with read-only shell access to the
Lean source and the long paper, so it can check whether a property is in the Lean statement.
Output fix/<u>.json: {"edits": [...]}"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import LEAN_PROJECT, RH_CODEX_BIN, WORK  # machine paths: py/rhpaths.py
import json, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
W = WORK; H = W / 'nodefs_fix'; SRC = W / 'nodefs_test' / 'out_all'
BIN = RH_CODEX_BIN
FEAT = ('apps', 'plugins', 'remote_plugin', 'multi_agent', 'view_image', 'goals', 'memories')

PROMPT = rf'''# Role: repair a proof summary so that a receiver can reconstruct the proof route

A receiver (post-qualifying PhD student model) saw ONLY the MATERIAL below (statement, precise statement, core idea, cited results with precise statements; no definitions list, no proof) and tried to rebuild the proof route. A judge, who also saw the real proof outline, found substantive gaps (JUDGE REPORT). Your job: propose the smallest edits to the MATERIAL that close every gap, of three types:

- A (core): the missing step belongs to this unit's own proof → add a short clause to the "## Core idea" paragraph (keep it concise; the core idea should stay a summary, at most ~25% longer).
- B (cite): the step is supplied by a result (usually an appendix lemma of this unit, see the judge's appendix_lemma field and the library in REAL PROOF MATERIAL) that the material does not cite → add it as a new entry to "## Child units and named results cited". Take its statement text from the long paper {WORK}/longpaper/long_paper.md (search by the Lean name, which is printed there as `*Lean:* \`NAME\``; the statement is the paragraph(s) before it). Format exactly like the other entries: "- [LeanName] (named proposition, proved) <statement>" on one line, or with an indented "  Precise: ..." line. Do not paraphrase the long-paper statement beyond trimming.
- C (statement): a cited result's English statement omits or misstates something the Lean statement actually contains (often hidden inside a definition, e.g. a predicate, a structure field, a quantifier order) → minimally edit that cited entry's text. You MUST check the Lean source first: the Lean repo is {LEAN_PROJECT}/src (grep for the bracketed name, e.g. `grep -rn "lemma Data.short_forms\|theorem Data.short_forms" src`, then read the definitions it uses). Only use C if the property really is in the Lean statement (including its definitions); report file:line evidence. If the Lean statement does not contain it, the parent proof uses something extra: use B (cite the lemma that supplies it) instead.

Rules: edits are exact string replacements on the MATERIAL: "old" must be an exact, unique substring of the MATERIAL text (for A and C), "new" its replacement. For B give "old": null and "new": the full new entry text. Never edit the Statement / Precise statement of the unit itself unless it is wrong against Lean (then type C with section "unit_precise"). Do not add proof details beyond what closes the gaps. Do not mention Lean, AI, or this task in the new text. Use the notation of the material. If a gap is already supplied by the material (receiver failure), say so and give no edit for it.

Return a single JSON object in a ```json fenced block:
{{"edits": [{{"gaps": [gap indices], "type": "A"|"B"|"C", "section": "core"|"cited_add"|"cited_edit"|"unit_precise", "entry": "bracketed name of the cited entry (B, C) or null", "old": string|null, "new": string, "lean_evidence": "file:line and one sentence (C, B) or null"}}],
 "notes": "one or two sentences"}}
'''

def run(u):
    out = H / 'fix' / f'{u}.json'
    if out.is_file():
        return json.loads(out.read_text())
    mat = (SRC / f'{u}.receiver.prompt.md').read_text()
    mat = mat[mat.index('# MATERIAL'):]
    jp = (SRC / f'{u}.judge.prompt.md').read_text()
    real = jp[:jp.index('# RECEIVER OUTPUT')]
    real = real[real.index('# UNIT MATERIAL'):]
    j = json.loads((SRC / f'{u}.judge.json').read_text())
    gaps = [dict(index=i, **m) for i, m in enumerate(j['missing_substantive'])]
    prompt = (PROMPT + '\n\n# MATERIAL (what the receiver saw; edit this)\n\n' + mat + '\n\n# JUDGE REPORT\n\n```json\n' +
              json.dumps(dict(gaps=gaps, adequacy_note=j.get('adequacy_note')), ensure_ascii=False, indent=1) +
              '\n```\n\n# REAL PROOF MATERIAL (seen by the judge only)\n\n' + real)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix('.prompt.md').write_text(prompt)
    cmd = [BIN, '-a', 'never', 'exec', '--sandbox', 'read-only', '--ephemeral', '--ignore-user-config', '--ignore-rules',
           '--skip-git-repo-check', '-m', 'gpt-6.2-sol', '--json', '-c', 'web_search="disabled"', '-c', 'mcp_servers={}',
           '-c', 'project_doc_max_bytes=0', '-c', 'model_reasoning_effort="high"']
    for f in FEAT:
        cmd += ['-c', f'features.{f}=false']
    cmd.append('-')
    env = dict(os.environ); env.pop('OPENAI_API_KEY', None)
    last = None
    for attempt in range(3):
        try:
            done = subprocess.run(cmd, cwd=str(LEAN_PROJECT), env=env, input=prompt,
                                  capture_output=True, text=True, timeout=3600)
            ev = [json.loads(l) for l in done.stdout.splitlines() if l.strip().startswith('{')]
            texts = [e['item']['text'] for e in ev if e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message']
            m = re.search(r'```(?:json)?\s*(.+?)```', texts[-1], re.S)
            o = json.loads(m[1] if m else texts[-1])
            for e in o['edits']:
                assert e['type'] in 'ABC'
                if e.get('old') is not None:
                    assert mat.count(e['old']) == 1, 'old not unique/absent: ' + e['old'][:80]
            out.write_text(json.dumps(o, ensure_ascii=False, indent=1))
            print('fixed', u, [e['type'] for e in o['edits']], flush=True)
            return o
        except Exception as exc:
            last = exc
            out.with_suffix(f'.err{attempt}.txt').write_text(str(exc)[:2000])
    print('FAIL', u, last, flush=True)

if __name__ == '__main__':
    S = json.loads((W / 'nodefs_test' / 'summary_all.json').read_text())
    units = sys.argv[1:] or [r['unit'] for r in S if r['verdict'] != 'sufficient']
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(run, units))
