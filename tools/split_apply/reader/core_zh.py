#!/usr/bin/env python3
"""Chinese translations of each unit's agent core idea (the literal summary shown in the reader's
"Summary used by the agents" box). Opus translates in batches; a second fresh Opus call checks each batch once
and returns corrections. Cache: core_zh.json {sha256(en): {en, zh, checked, note}}; only new/changed texts are sent.
Usage: core_zh.py [--jobs 4]"""
import argparse, concurrent.futures as cf, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_reader as BR  # noqa: E402
R = BR.R
OUT = f'{HERE}/core_zh.json'

TR = """Translate each mathematical summary below from English into Chinese (simplified), for a mathematically trained
reader. Keep every formula, symbol and name exactly as written (do not translate symbols, keep Unicode math as is).
Use standard Chinese mathematical terminology; keep the sentence structure faithful; add nothing, omit nothing.
Return ONE JSON object mapping each id to its translation, no other text.

ITEMS (JSON):
"""
CK = """You are checking Chinese translations of English mathematical summaries. For each id, compare the Chinese with
the English: meaning, every formula/symbol kept exactly, nothing added or omitted, standard terminology.
Return ONE JSON object mapping each id to either "ok" or a corrected full Chinese translation. No other text.

ITEMS (JSON, each with en and zh):
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=4)
    a = ap.parse_args()
    D = R.load()
    cache = json.load(open(OUT)) if os.path.exists(OUT) else {}
    todo = {}
    for u in D['order']:
        if u not in D['cards']:
            continue
        en = BR.agent_core(u)
        if en and R.sha(en) not in cache:
            todo[R.sha(en)] = en
    keys = sorted(todo)
    batches = [keys[i:i + 15] for i in range(0, len(keys), 15)]
    print(len(keys), 'texts in', len(batches), 'batches', flush=True)

    def job(i, b):
        items = {f'c{k}': todo[h] for k, h in enumerate(b)}
        zh, _ = R.B.call(TR + json.dumps(items, ensure_ascii=False, indent=1), f'core_zh_tr_{i}')
        chk, _ = R.B.call(CK + json.dumps({k: dict(en=items[k], zh=zh.get(k, '')) for k in items},
                                          ensure_ascii=False, indent=1), f'core_zh_ck_{i}')
        out = {}
        for k, h in zip(items, b):
            v = chk.get(k, 'ok')
            fixed = isinstance(v, str) and v.strip() and v.strip().lower() != 'ok'
            out[h] = dict(en=todo[h], zh=v.strip() if fixed else zh.get(k, ''), checked=True,
                          note='corrected by check' if fixed else 'check ok')
        return out
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for out in ex.map(lambda x: job(*x), enumerate(batches)):
            cache.update({h: v for h, v in out.items() if v['zh']})
            json.dump(cache, open(OUT, 'w'), ensure_ascii=False, indent=1)
    print('cached', len(cache), 'corrected', sum(v['note'] == 'corrected by check' for v in cache.values()))


if __name__ == '__main__':
    main()
