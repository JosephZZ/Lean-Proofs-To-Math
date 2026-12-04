"""Chinese translation + review of changed core ideas (split_apply11: via local Codex CLI)."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import RH_CODEX_BIN, RH_TMP  # machine paths: py/rhpaths.py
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
AUDIT = WORK / 'split_apply11/translation_audit'
MODEL = 'gpt-6.2-sol'


BIN = RH_CODEX_BIN


def complete(instructions, items, tag):
    """Same contract as before, via the local Codex CLI (ChatGPT login; tools disabled)."""
    import subprocess, tempfile
    cmd = [BIN, '-a', 'never', 'exec', '--sandbox', 'read-only', '--ephemeral', '--ignore-user-config', '--ignore-rules',
           '--skip-git-repo-check', '-m', MODEL, '--json', '-c', 'web_search="disabled"', '-c', 'mcp_servers={}',
           '-c', 'project_doc_max_bytes=0', '-c', 'model_reasoning_effort="medium"']
    for f in ('shell_tool', 'unified_exec', 'apps', 'plugins', 'remote_plugin', 'multi_agent', 'view_image', 'goals', 'memories'):
        cmd += ['-c', f'features.{f}=false']
    cmd.append('-')
    prompt = instructions + '\n\nReturn a single JSON object (same keys as the input) in a ```json fenced block.\n\nINPUT\n' + json.dumps(items, ensure_ascii=False)
    env = dict(os.environ); env.pop('OPENAI_API_KEY', None)
    for attempt in range(4):
        try:
            with tempfile.TemporaryDirectory(dir=str(RH_TMP)) as d:
                done = subprocess.run(cmd, cwd=d, env=env, input=prompt, capture_output=True, text=True, timeout=900)
            (AUDIT / f'{tag}.jsonl').write_text(done.stdout)
            texts = [e['item']['text'] for e in map(json.loads, filter(str.strip, done.stdout.splitlines()))
                     if e['type'] == 'item.completed' and e['item']['type'] == 'agent_message']
            m = re.search(r'```(?:json)?\s*(.+?)```', texts[-1], re.S)
            result = json.loads(m[1] if m else texts[-1])
            if set(result) == set(items):
                return result
            raise ValueError(f'Unusable result for {tag}')
        except (ValueError, IndexError, KeyError, subprocess.TimeoutExpired):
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
