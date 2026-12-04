"""Run Codex sessions for the Lib pilot (A/B/C categories). usage: cx.py JOBS.json PAR

Paths come from the environment (defaults follow the RH_ROOT layout of py/rhpaths.py):
  LIBPILOT_DIR   pilot data/output dir (jobs, prompts, results)        default $RH_ROOT/rh-work/libpilot
  LEAN_PROJECT   Lean project root (Codex cwd; reads src/Lib, src/New)  default $LEAN_PROJECT
  CODEX_HOME     Codex login                                            default $RH_CODEX_HOME
  CODEX_BIN_DIR  dir containing the `codex` launcher                    default $RH_ROOT/rh-work/codex-cli/node_modules/.bin
  NODE_BIN_DIR   dir containing node (>= 22)                            default ~/.local/share/fnm/node-versions/v22.22.0/installation/bin
  TMPDIR         temp dir                                               default $RH_TMP
  CODEX_MODEL / CODEX_EFFORT                                            default gpt-6.2-sol / medium
JOBS.json: [{"id":..., "prompt": path, "out": dir, "web": bool}]; relative paths are relative to LIBPILOT_DIR.
Each job writes <out>/<id>.events.jsonl, <id>.err.txt, <id>.meta.json (wall seconds, usage, final message, parsed
JSON). Jobs whose meta already holds parsed output are skipped (re-running resumes). On a usage/spend-cap error
writes LIBPILOT_DIR/STOP and launches nothing further; delete STOP to continue."""
import sys; from pathlib import Path; sys.path.append(str(Path(__file__).resolve().parents[2] / 'py'))
from rhpaths import LEAN_PROJECT, RH_CODEX_HOME, RH_TMP, WORK  # machine paths: py/rhpaths.py
import json, os, re, subprocess, sys, time, threading
from pathlib import Path

ROOT = Path(os.environ.get('LIBPILOT_DIR', f'{WORK}/libpilot'))
CWD = os.environ.get('LEAN_PROJECT', str(LEAN_PROJECT))
MODEL = os.environ.get('CODEX_MODEL', 'gpt-6.2-sol')
EFFORT = os.environ.get('CODEX_EFFORT', 'medium')
_tmp = os.environ.get('TMPDIR', str(RH_TMP))
ENV = dict(os.environ, CODEX_HOME=os.environ.get('CODEX_HOME', str(RH_CODEX_HOME)), TMPDIR=_tmp,
           PATH=os.environ.get('CODEX_BIN_DIR', f'{WORK}/codex-cli/node_modules/.bin') + ':'
           + os.environ.get('NODE_BIN_DIR', os.path.expanduser('~/.local/share/fnm/node-versions/v22.22.0/installation/bin'))
           + ':' + os.environ['PATH'])
CAP = re.compile(r'usage limit|spend(ing)? (cap|limit)|quota|insufficient_quota|rate.?limit.*exceeded|credits', re.I)


def path(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def parse_json(text):
    text = text.strip()
    m = re.search(r'```(?:json)?\s*(.*?)```', text, re.S)
    if m:
        text = m.group(1)
    for start in (text.find('{'), text.find('[')):
        if start < 0:
            continue
        try:
            return json.loads(text[start:])
        except Exception:
            pass
        end = max(text.rfind('}'), text.rfind(']'))
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            pass
    return None


def run(job):
    out = path(job['out']); out.mkdir(parents=True, exist_ok=True)
    meta_p = out / f"{job['id']}.meta.json"
    if meta_p.exists() and json.loads(meta_p.read_text()).get('parsed') is not None:
        return
    if (ROOT / 'STOP').exists():
        return
    cmd = ['codex', 'exec', '--sandbox', 'read-only', '--skip-git-repo-check', '--ignore-user-config', '--ephemeral',
           '-m', MODEL, '-c', f'model_reasoning_effort="{EFFORT}"', '--json']
    if job.get('web'):
        cmd += ['-c', 'web_search="live"']
    cmd += ['-']
    t0 = time.time()
    ev, er = out / f"{job['id']}.events.jsonl", out / f"{job['id']}.err.txt"
    with open(path(job['prompt']), 'rb') as fin, open(ev, 'wb') as fo, open(er, 'wb') as fe:
        rc = subprocess.run(['nice', '-n', '5'] + cmd, stdin=fin, stdout=fo, stderr=fe, cwd=CWD, env=ENV,
                            timeout=3600).returncode
    wall = time.time() - t0
    usage, final, errors, searches, commands = {}, '', [], 0, 0
    for line in ev.read_text(errors='replace').splitlines():
        try:
            x = json.loads(line)
        except Exception:
            continue
        if x.get('type') == 'turn.completed':
            for k, v in (x.get('usage') or {}).items():
                usage[k] = usage.get(k, 0) + v
        it = x.get('item') or {}
        if x.get('type') == 'item.completed':
            if it.get('type') == 'agent_message':
                final = it.get('text', '')
            elif it.get('type') == 'web_search':
                searches += 1
            elif it.get('type') == 'command_execution':
                commands += 1
        if x.get('type') in ('error', 'turn.failed'):
            errors.append(json.dumps(x)[:500])
    tail = er.read_text(errors='replace')[-2000:]
    if any(CAP.search(e) for e in errors) or (rc != 0 and CAP.search(tail)):
        (ROOT / 'STOP').write_text(f"{job['id']}: {errors} {tail}")
    meta = dict(id=job['id'], rc=rc, wall_s=round(wall), usage=usage, web_searches=searches, commands=commands,
                errors=errors, final=final, parsed=parse_json(final) if final else None)
    meta_p.write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    print(job['id'], 'rc', rc, 'wall', round(wall), 'ok' if meta['parsed'] is not None else 'NOPARSE', flush=True)


def main():
    jobs = json.loads(path(sys.argv[1]).read_text())
    par = int(sys.argv[2])
    sem = threading.Semaphore(par)
    threads = []
    for j in jobs:
        sem.acquire()
        if (ROOT / 'STOP').exists():
            print('STOP present; not launching', j['id']); sem.release(); break
        def go(j=j):
            try:
                run(j)
            except Exception as error:
                print(j['id'], 'EXC', error, flush=True)
            finally:
                sem.release()
        t = threading.Thread(target=go)
        t.start(); threads.append(t)
    for t in threads:
        t.join()
    print('ALLDONE', flush=True)


if __name__ == '__main__':
    main()
