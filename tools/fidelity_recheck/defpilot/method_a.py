"""Method A: model judgement of published English definitions against Lean, with lower definitions expanded.

For every item of the cone with published English (Appendix D entry and/or inline versions; unpublished items that the
paper names are judged on the human name as used) the checker gets:
  - the English version(s) being checked,
  - the Lean source and full signature of the definition,
  - every lower definition it uses: published ones with their English and Lean source; unpublished ones with their
    Lean source, expanded further down until published items or Mathlib (budget-limited).
Question: does a reader of the English alone get the same object? Immaterial omissions are not reported.
Output: a_results/<name>__<k>.json, method_a.json
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import recheck as R  # noqa: E402
from cx import codex  # noqa: E402

EN = json.loads((HERE / 'english.json').read_text())
DAG = json.loads((HERE / 'dag.json').read_text())
PUBLISHED = {'appendix_d', 'inline'}

PROMPT = '''# Role: auditor of a published definition

A human-readable translation of a Lean proof prints the English definition below. Decide whether a mathematician who
reads ONLY the English (with the usual meaning of every term it does not define) gets the SAME object as the Lean
definition.

Report a difference only if it changes the object: a missing or extra condition or datum, a different formula,
index/sign/normalisation/transpose/inverse convention, a different domain or range, implicit structure the Lean object
carries (an extra chosen datum, a frame, a fixed choice) that the English never mentions, or a standard term whose
standard meaning differs from what Lean uses. Do NOT report presentation: linearity or bundling left implicit,
coefficient ring obvious from context, junk values outside the intended domain (e.g. Lean's value for b > m when the
English only defines b ≤ m), proofs carried inside the Lean structure, docstrings, Lean working in fixed
coordinates (E^n, a matrix J) where the English speaks of an abstract space with the same structure, and a passage
that is not a definition of this object at all (then answer UNCLEAR and say so).

Lower definitions are given with their own published English (if any) and Lean source. Use the Lean sources to see
what they really compute; if the English of THIS definition uses a lower notion by a name whose published meaning
differs from its Lean meaning, that is a difference of the lower item, not of this one: mention it under
"lower_issues", not in "differences". If something you need is not shown, say what you assumed.

Verdict: MATCH, ENGLISH_WIDER (English allows more objects / omits a condition), ENGLISH_NARROWER, DIFFERENT
(different object/formula/convention), UNCLEAR.
Return only JSON: {"verdict": "...", "differences": ["..."], "lower_issues": ["..."], "assumptions": ["..."],
"explanation": "2-4 sentences"}
'''


def published_text(e):
    if e.get('appendix_d'):
        return e['appendix_d']
    if e.get('inline'):
        return e['inline'][0]['text']
    return None


def lower_block(name, budget=24000):
    out, seen, size = [], {name}, 0
    queue = list(DAG.get(name, []))
    while queue:
        n = queue.pop(0)
        if n in seen:
            continue
        seen.add(n)
        e = EN.get(n, {})
        src = R.def_source(n) or '(source not available)'
        eng = published_text(e)
        block = f'## {n}\nsignature: {e.get("signature", "")}\n'
        if eng:
            block += f'published English: {eng}\n'
        elif e.get('human_names'):
            block += 'not defined in the paper; human names used: ' + '; '.join(e['human_names'][:4]) + '\n'
        else:
            block += 'not mentioned in the paper (internal Lean definition)\n'
        block += f'```lean\n{src}\n```\n'
        if size + len(block) > budget:
            out.append(f'## {n} (omitted: budget)')
            continue
        out.append(block)
        size += len(block)
        if not eng:  # unpublished: keep expanding downward
            queue += [d for d in DAG.get(n, []) if d not in seen]
    return '\n'.join(out)


def versions(e):
    vs = []
    if e.get('appendix_d'):
        vs.append(('appendix_d', e['appendix_d']))
    for v in e.get('inline', []):
        vs.append((f"inline:{v['unit']}", v['text']))
    if not vs and e.get('human_names'):
        vs.append(('human_name', 'Not defined in the paper. The paper refers to it as: ' + ' | '.join(e['human_names'][:6])
                   + '. A reader takes the standard meaning of these terms.'))
    return vs


def extra_versions():
    """Hand-made versions for the two known gaps (exact published wording)."""
    lp = R.W / 'longpaper' / 'long_paper.md'
    text = lp.read_text()
    conv = text[text.index('**Standing convention (hermitian spaces).**'):].split('\n\n')[0]
    stmt212 = ('Theorem 2.1.2 (precise statement, first clause): "Let V, V′, V″ be hermitian spaces over E with gradings '
               '𝒴, 𝒴′, 𝒴″." Here a hermitian space over the CM field E has signs ε (its signature at the infinite places).')
    return {'Space': [('thm2.1.2_without_convention', stmt212),
                      ('thm2.1.2_with_convention', stmt212 + '\n\nThe paper also states: ' + conv)]}


def run(job):
    name, key, text = job
    e = EN[name]
    tgt = HERE / 'a_results' / f"{name}__{key.replace('/', '_').replace(':', '_')}.json"
    prompt = (PROMPT + f'\n# ENGLISH ({key})\n{text}\n\n# LEAN `{name}`\nsignature: {e["signature"]}\n```lean\n'
              f'{R.def_source(name) or ""}\n```\n\n# LOWER DEFINITIONS\n\n{lower_block(name) or "(none)"}\n')
    out = codex(tgt, prompt, lambda o: o.get('verdict') in ('MATCH', 'ENGLISH_WIDER', 'ENGLISH_NARROWER', 'DIFFERENT',
                                                              'UNCLEAR'))
    return dict(name=name, version=key, english=text, cat=e['cat'], status=e['status'], prompt_chars=len(prompt), **out)


def main():
    only = sys.argv[1:]
    extra = extra_versions()
    jobs = []
    for n, e in EN.items():
        if only and n not in only:
            continue
        for k, t in versions(e)[:4] + extra.get(n, []):
            jobs.append((n, k, t))
    print('jobs', len(jobs), flush=True)
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(run, jobs))
    path = HERE / ('method_a.json' if not only else 'method_a_smoke.json')
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for r in res:
        print(r['name'], r['version'], r['verdict'], '|', r['explanation'][:200], flush=True)


if __name__ == '__main__':
    main()
