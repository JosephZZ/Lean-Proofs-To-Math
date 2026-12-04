"""One-shot Codex call returning JSON, cached per target, with token usage and wall time recorded in the cache."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[3] / 'py'))
from rhpaths import RH_CODEX_BIN, RH_TMP  # machine paths: py/rhpaths.py
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

BIN = RH_CODEX_BIN
MODEL = 'gpt-6.2-sol'
FEATURES = ('shell_tool', 'unified_exec', 'apps', 'plugins', 'remote_plugin', 'multi_agent', 'view_image', 'goals', 'memories')


def usage_of(events):
    u = {}
    for e in events:
        if e.get('type') == 'turn.completed':
            for k, v in (e.get('usage') or {}).items():
                if isinstance(v, (int, float)):
                    u[k] = u.get(k, 0) + v
    return u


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
    t0 = time.time()
    usage = {}
    for attempt in range(3):
        try:
            with tempfile.TemporaryDirectory(prefix='rh-dp-', dir=str(RH_TMP)) as scratch:
                done = subprocess.run(cmd, cwd=scratch, env=env, input=prompt, capture_output=True, text=True, timeout=2400)
            events = [json.loads(l) for l in done.stdout.splitlines() if l.strip().startswith('{')]
            for k, v in usage_of(events).items():
                usage[k] = usage.get(k, 0) + v
            if done.returncode != 0:
                raise RuntimeError(' / '.join(str(e.get('message', e.get('error', ''))) for e in events
                                              if e.get('type') in ('error', 'turn.failed'))[:400] or f'exit {done.returncode}')
            texts = [e['item']['text'] for e in events
                     if e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message']
            assert texts
            m = re.search(r'```(?:json)?\s*(.+?)```', texts[-1], re.S)
            raw = m[1] if m else texts[-1][texts[-1].find('{'):]
            out = json.JSONDecoder().raw_decode(raw.strip())[0]
            assert valid(out), 'invalid output'
            out['_usage'] = usage
            out['_seconds'] = round(time.time() - t0, 1)
            target.write_text(json.dumps(out, ensure_ascii=False, indent=1))
            return out
        except (RuntimeError, ValueError, AssertionError, KeyError, subprocess.TimeoutExpired) as exc:
            last = exc
            target.with_suffix(f'.err{attempt}.txt').write_text(str(exc)[:2000])
    raise RuntimeError(f'{target.name}: {last}')
