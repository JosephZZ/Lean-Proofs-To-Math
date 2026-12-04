"""Step 1: write a precise English Appendix D entry for every definition of the scope that has none, bottom-up.

Per entry (gpt-6.2-sol, cached per target in w/<name>.json):
  inputs  the Lean source of the declaration and of its internal helpers (expanded until entries or Mathlib), its
          signature, the paper's notation for it (correspondence tables), reference passages, the existing Appendix D
          text if any (reference), and the finished entries of the entries it uses (name, notation, text);
  output  {"human_name", "notation", "text"}.
Existing Appendix D entries are kept as they are (rewritten only after a failed check, see revise()).
Revision (round k): same inputs plus the failed text, the mismatch and the counterexample -> w/<name>.r<k>.json.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / 'defpilot'))
import recheck as R  # noqa: E402
from cx import codex  # noqa: E402

import os
SUF = os.environ.get('DEFULL_SUF', '')
IN = json.loads((HERE / f'entries_in{SUF}.json').read_text())

PROMPT = '''# Role: author of a definitions appendix

You write one entry of Appendix D ("Definitions") of a long mathematical paper that is a precise human translation of
a Lean development. A mathematician reads only the paper; your entry must let them reconstruct EXACTLY the object the
Lean declaration defines.

Rules.
- State the object completely: every datum and every condition, the domain and codomain, index sets and their
  ranges, normalisations and conventions (transposes, inverses, which parity/sign/marking is used, 0- or 1-based
  indices, stored multiples such as 2λ, value conventions outside the intended range when the object is used there).
- Use mathematical language in the paper's notation (given below), not Lean syntax. Do not mention Lean names, except
  that lower notions are referred to by their human names and notation (their entries are given; do not repeat them).
- Internal Lean helpers that the paper never names are NOT separate entries: describe their content inside this entry.
- If the Lean object is a structure, say what the data are and what conditions they satisfy; extra chosen data
  (a frame, a basis, a choice of embedding) must be stated as part of the object.
- If the Lean object differs from the usual mathematical notion with the same name (e.g. a ring that is the adele ring
  only in a special case), define the Lean object and say so.
- Write mathematics in plain Unicode as the paper does (𝔸_f, GL_n(E), x^H J x, ⊗_s Sym^n(g_s)); no LaTeX
  delimiters (no \\( \\), no $), no Markdown headings.
- Be concise: usually 30-200 words, more only when the object needs it. Paper style: "For …, the … is …".
Return only JSON: {"human_name": "short name as the paper would say it", "notation": "symbol(s)", "text": "the entry"}
'''

REVISE = '''
# THIS IS A REVISION
A blind reader translated your previous entry (below) back into Lean, and it is NOT the same object as the Lean
declaration. The checker's diagnosis and counterexample follow. Rewrite the entry so that it defines exactly the Lean
object (keep it readable; fix the clause at fault and anything similar).
'''


def src(n, limit=9000):
    return (R.def_source(n) or '(source not available)')[:limit]


def expand_block(e, budget=14000):
    out, size = [], 0
    for x in e['expand']:
        b = f'-- internal helper `{x}`\n{src(x, 4000)}\n'
        if size + len(b) > budget:
            out.append(f'-- internal helper `{x}` (omitted: budget)')
            continue
        out.append(b)
        size += len(b)
    return '\n'.join(out)


def entry_text(n, entries):
    e = entries.get(n)
    if not e:
        return None
    return f"{e.get('human_name') or n} ({e.get('notation') or ''}): {e['text']}"


def prompt_for(n, entries, revision=None):
    e = IN[n]
    lower = [f'- {entry_text(x, entries)}' for x in e['direct_lower'] if entry_text(x, entries)]
    other = [f'- {entry_text(x, entries)}' for x in e['lower'] if x not in e['direct_lower'] and entry_text(x, entries)]
    p = (PROMPT + f'\n# LEAN DECLARATION\nsignature: {e["signature"]}\n```lean\n{src(n)}\n```\n'
         + (f'\n# INTERNAL HELPERS IT USES (no entries of their own)\n```lean\n{expand_block(e)}\n```\n' if e['expand'] else '')
         + '\n# PAPER NOTATION FOR IT (correspondence tables)\n' + ('\n'.join(e['human_names']) or '(none)')
         + ('\n\n# EXISTING APPENDIX D ENTRY (reference)\n' + e['appendix_d']['text'] if e['appendix_d'] else '')
         + ('\n\n# PASSAGES OF THE PAPER (reference only; may be unrelated)\n' +
            '\n\n'.join(f"[{r['unit']}] {r['text']}" for r in e['references']) if e['references'] else '')
         + '\n\n# ENTRIES OF THE NOTIONS IT USES DIRECTLY\n' + ('\n'.join(lower) or '(none)')
         + ('\n\n# FURTHER LOWER ENTRIES\n' + '\n'.join(other[:25]) if other else ''))
    if revision:
        p += REVISE + '\n# PREVIOUS ENTRY\n' + revision['text'] + '\n\n# CHECKER DIAGNOSIS\n' + json.dumps(
            revision['diagnosis'], ensure_ascii=False, indent=1)
    return p


def valid(o):
    return isinstance(o.get('text'), str) and len(o['text'].split()) >= 5 and isinstance(o.get('human_name'), str)


def write_one(n, entries):
    try:
        return codex(HERE / 'w' / f'{n}.json', prompt_for(n, entries), valid)
    except Exception as exc:  # noqa: BLE001
        print('WRITE FAILED', n, str(exc)[:200], flush=True)
        return None
    return codex(HERE / 'w' / f'{n}.json', prompt_for(n, entries), valid)


def revise(n, entries, k, previous_text, diagnosis):
    return codex(HERE / 'w' / f'{n}.r{k}.json', prompt_for(n, entries, dict(text=previous_text, diagnosis=diagnosis)),
                 valid)


def current_entries():
    """Appendix D texts for existing entries, written entries otherwise (latest revision wins)."""
    out = {}
    for n, e in IN.items():
        best = None
        for k in (3, 2, 1):
            p = HERE / 'w' / f'{n}.r{k}.json'
            if p.exists():
                best = json.loads(p.read_text())
                break
        if best is None and e['appendix_d']:
            best = dict(human_name=e['appendix_d']['human'], notation='', text=e['appendix_d']['text'],
                        source='appendix_d')
        if best is None and (HERE / 'w' / f'{n}.json').exists():
            best = json.loads((HERE / 'w' / f'{n}.json').read_text())
        if best:
            out[n] = best
    return out


def main():
    layers = {}
    for n, e in IN.items():
        layers.setdefault(e['layer'], []).append(n)
    entries = current_entries()
    for k in sorted(layers):
        todo = [n for n in layers[k] if n not in entries]
        if todo:
            with ThreadPoolExecutor(8) as ex:
                res = list(ex.map(lambda n: (n, write_one(n, entries)), todo))
            for n, r in res:
                if r:
                    entries[n] = r
        print('layer', k, 'written', len(todo), 'total', len(entries), flush=True)
    print('done', len(entries))


if __name__ == '__main__':
    main()
