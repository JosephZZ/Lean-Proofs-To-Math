"""Finish the interrupted Chinese core-idea translation and review."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.request

WORK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(WORK / 'reader/app'))
import core_zh as original

CACHE = Path(original.OUT)
AUDIT = WORK / 'split_apply4/translation_audit'
MODEL = 'gpt-5.5-2026-04-23'


def complete(instructions, items, tag):
    req = {'model': MODEL, 'input': [
        {'role': 'developer', 'content': instructions},
        {'role': 'user', 'content': json.dumps(items, ensure_ascii=False)}],
        'tools': [], 'tool_choice': 'none', 'store': False,
        'text': {'format': {'type': 'json_object'}},
        'reasoning': {'effort': 'medium'}, 'max_output_tokens': 12000}
    request = urllib.request.Request('https://api.openai.com/v1/responses',
        data=json.dumps(req, ensure_ascii=False).encode(),
        headers={'Authorization': 'Bearer ' + os.environ['OPENAI_API_KEY'],
                 'Content-Type': 'application/json'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(request, timeout=210) as response:
                raw = json.load(response)
            (AUDIT / f'{tag}.json').write_text(json.dumps(raw, ensure_ascii=False, indent=2))
            result = json.loads(''.join(c['text'] for o in raw['output'] if o['type'] == 'message'
                                   for c in o['content'] if c['type'] == 'output_text'))
            if raw['status'] == 'completed' and set(result) == set(items):
                return result
            raise ValueError(f'Unusable result for {tag}')
        except (TimeoutError, urllib.error.URLError, ValueError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def batch(rows):
    items = dict(rows)
    tag = rows[0][0]
    translated = complete(original.TR, items, f'{tag}.translate')
    reviewed = complete(original.CK, {u: {'en': en, 'zh': translated[u]} for u, en in rows},
                        f'{tag}.review')
    results = {}
    for u, en in rows:
        fixed = reviewed[u].strip().lower() != 'ok'
        zh = reviewed[u] if fixed else translated[u]
        for token in re.findall(r'\[[A-Za-z][\w.]+\]', en):
            zh = zh.replace('［' + token[1:-1] + '］', token)
            if token not in zh:
                raise ValueError(f'{u} lost named reference {token}')
        results[original.R.sha(en)] = {'en': en, 'zh': zh, 'checked': True,
            'note': 'corrected by check' if fixed else 'check ok', 'model': MODEL}
    print('translated and reviewed', len(results), 'starting', tag, flush=True)
    return results


def main():
    AUDIT.mkdir(exist_ok=True)
    cache = json.loads(CACHE.read_text())
    rows = list(original.BR._OV['core_idea'].items())
    pending = [(u, d['new']) for u, d in rows if not cache.get(original.R.sha(d['new']), {}).get('zh')]
    print(len(pending), 'pending', flush=True)
    with ThreadPoolExecutor(4) as pool:
        for result in pool.map(batch, [pending[i:i + 6] for i in range(0, len(pending), 6)]):
            cache.update(result)
            temp = CACHE.with_suffix('.json.tmp')
            temp.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
            temp.replace(CACHE)


if __name__ == '__main__':
    main()
