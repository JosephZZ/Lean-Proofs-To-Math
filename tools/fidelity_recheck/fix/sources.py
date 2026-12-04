"""Effective exposition sources per live unit (what assemble_final.py reads with the corrections layer on).

sources.json: {unit: {paper: path, paper_in_corrections: bool, appendix: path|null, appendix_in_corrections: bool,
                      appendix_embedded: bool, eps_in_corrections: bool, run_dir: path}}
owners.json : {lean name: {unit, anchor_text}} from long_paper.md (the published appendix entry and its owner unit)
"""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json
import os
from pathlib import Path
import re
import sys

os.environ.setdefault('RH_EXPOSITION_CORRECTIONS', f'{WORK}/split_apply10/corrections')
RW = WORK
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(RW / 'longpaper'))
import assemble_final as A  # noqa: E402

CORR = Path(os.environ['RH_EXPOSITION_CORRECTIONS'])


def editor_of(st):
    return ((st.get('closing') or {}).get('confirmed') or {}).get('editor') or (st.get('confirmed') or {}).get('editor') or {}


def build():
    units, *_ = A.load_tree()
    out = {}
    for uid in units:
        f = A.final_paper(uid)
        if not f:
            continue
        run, d, st, _ = f
        c = CORR / uid
        out[uid] = dict(run_dir=str(d),
                        paper=str(c / 'paper.md') if (c / 'paper.md').is_file() else str(d / 'paper.md'),
                        paper_in_corrections=(c / 'paper.md').is_file(),
                        appendix=str(c / 'appendix.json') if (c / 'appendix.json').is_file() else
                        (str(d / 'appendix.json') if (d / 'appendix.json').is_file() else None),
                        appendix_in_corrections=(c / 'appendix.json').is_file(),
                        appendix_embedded=not (c / 'appendix.json').is_file() and not (d / 'appendix.json').is_file(),
                        eps=str(c / 'editor_precise_statement.txt') if (c / 'editor_precise_statement.txt').is_file() else None,
                        has_eps=bool(editor_of(st).get('precise_statement')))
    (HERE / 'sources.json').write_text(json.dumps(out, ensure_ascii=False, indent=1))
    # published owner of each appendix entry: the section where long_paper.md prints it
    L = (RW / 'longpaper' / 'long_paper.md').read_text()
    owners = {}
    starts = [m for m in re.finditer(r'(?m)^<a id="a-([^"]+)"></a>\n', L)]
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(L)
        block = L[m.end():end]
        lm = re.search(r'(?m)^\*Lean: `([^`]+)`', block)
        if lm:
            owners.setdefault(lm[1], dict(anchor=m[1], text=block[:lm.start()].strip(),
                                          owner=(re.search(r'Sections? \[[^\]]*\]\(#u-([\w-]+)\)', block[lm.start():]) or [None, None])[1]))
    (HERE / 'owners.json').write_text(json.dumps(owners, ensure_ascii=False, indent=1))
    print(len(out), 'units;', len(owners), 'appendix entries')


if __name__ == '__main__':
    build()
