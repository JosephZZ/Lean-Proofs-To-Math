"""Write the prompt files and jobs.json of one Lib-pilot stage under LIBPILOT_DIR. usage: build_jobs.py STAGE

Stages (run cx.py on the printed jobs file after each):
  step0   deep category check of the selected Codex-vs-Opus disagreements (web)   -> step0/
  A1      category A: find source, quote, compare (web)                           -> A/stage1/
  A2      category A: independent re-check of every A1 report (web; after A1)      -> A/stage2/
  B1      category B: human statement + textbook reference (web)                  -> B/stage1/
  B2      category B: independent re-check of 2 of the 10 B1 reports (after B1)    -> B/stage2/
  Ctrans  category C: strict transcription (statement + appendix proof, no web)    -> C/transcribe/
Inputs: LIBPILOT_DIR/select.json (ids per category) and LIBPILOT_DIR/inputs/entries.jsonl (the selected triage
entries with their Codex-majority and Opus labels). Prompts: lean_stage/libpilot/prompts/ next to this script."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import WORK  # machine paths: py/rhpaths.py
import json, os, random, sys
from pathlib import Path

ROOT = Path(os.environ.get('LIBPILOT_DIR', f'{WORK}/libpilot'))
PROMPTS = Path(__file__).resolve().parent / 'prompts'
B2_COUNT, B2_SEED = 2, 20261128


def entries():
    return {e['id']: e for e in map(json.loads, (ROOT / 'inputs' / 'entries.jsonl').read_text().splitlines())}


def decl(e, **extra):
    return json.dumps(dict(name=e['name'], source_file='src/' + e['source_file'], library_text=e['library_text'],
                           citations=e['citations']) | extra, ensure_ascii=False)


def write(stage_dir, items, web):
    d = ROOT / stage_dir
    d.mkdir(parents=True, exist_ok=True)
    jobs = []
    for i, text in items:
        (d / f'{i}.prompt.md').write_text(text + '\n')
        jobs.append(dict(id=i, prompt=f'{stage_dir}/{i}.prompt.md', out=stage_dir, web=web))
    (d / 'jobs.json').write_text(json.dumps(jobs, indent=1) + '\n')
    print(f'{len(jobs)} jobs -> {d}/jobs.json')


def parsed(stage_dir, i):
    p = ROOT / stage_dir / f'{i}.meta.json'
    return json.loads(p.read_text()).get('parsed') if p.exists() else None


def main():
    stage = sys.argv[1]
    sel, E = json.loads((ROOT / 'select.json').read_text()), entries()
    prompt = lambda n: (PROMPTS / f'{n}.md').read_text()
    if stage == 'step0':
        order = json.loads((ROOT / 'step0' / 'order.json').read_text()) if (ROOT / 'step0' / 'order.json').exists() else {}
        rng, items = random.Random(11), []
        for i in sel['step0_disagreements']:
            e = E[i]
            cx = dict(label=e['codex_majority'], reason=e['codex_reason'])
            op = dict(label=e['opus'], reason=e['opus_reason'])
            o = order.get(i) or rng.sample(['codex', 'opus'], 2)  # blind: the checker is not told which judge is which
            order[i] = o
            first, second = (cx, op) if o[0] == 'codex' else (op, cx)
            items.append((i, prompt('step0_deep') + decl(e, screenings=dict(first=first, second=second))))
        write('step0', items, True)
        (ROOT / 'step0' / 'order.json').write_text(json.dumps(order) + '\n')
    elif stage == 'A1':
        write('A/stage1', [(i, prompt('A_source') + decl(E[i], screening_source_guesses=E[i]['source_guesses']))
                           for i in sel['A']], True)
    elif stage == 'B1':
        write('B/stage1', [(i, prompt('B_write') + decl(E[i])) for i in sel['B']], True)
    elif stage == 'Ctrans':
        write('C/transcribe', [(i, prompt('C_transcribe') + json.dumps(dict(
            name=E[i]['name'], source_file='src/' + E[i]['source_file'], library_text=E[i]['library_text']),
            ensure_ascii=False)) for i in sel['C']], False)
    elif stage in ('A2', 'B2'):
        cat = stage[0]
        ids = [i for i in sel[cat] if parsed(f'{cat}/stage1', i) is not None]
        missing = [i for i in sel[cat] if i not in ids]
        if missing:
            print('stage1 missing (not checked):', missing)
        if cat == 'B':
            ids = sorted(random.Random(B2_SEED).sample(sorted(ids), min(B2_COUNT, len(ids))))
        base = prompt('A_check' if cat == 'A' else 'B_check')
        write(f'{cat}/stage2', [(i, base + 'Declaration: ' + decl(E[i]) + '\n\nReport:\n' +
                                 json.dumps(parsed(f'{cat}/stage1', i), ensure_ascii=False, indent=1)) for i in ids], True)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
