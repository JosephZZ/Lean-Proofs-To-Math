"""Compile through a persistent Lean REPL instead of a fresh `lake env lean` per call.

A fresh process pays the import of Mathlib and the project on every compile (20-45 s on a loaded
host); the REPL pays it once per header and then elaborates only the file's body (well under a
second for most unit files). Enabled by RH_LEAN_REPL=1 and RH_LEAN_REPL_BIN; any REPL failure
returns None so the caller falls back to `lake env lean`.

Each thread (one pipeline unit) keeps its own REPL processes, keyed by the file's import header,
so units never share or wait on one another. Messages are returned in the shape of
`lean --json`: 1-based lines of the whole file, severity `information`/`warning`/`error`, `kind`.
"""
import collections, contextlib, json, os, re, subprocess, threading

BIN = os.environ.get('RH_LEAN_REPL_BIN', '')
ENABLED = os.environ.get('RH_LEAN_REPL') == '1' and bool(BIN)
MAX_COMMANDS = 600       # restart after this many REPL commands: the REPL keeps every environment it made
PREFIX = os.environ.get('RH_LEAN_REPL_PREFIX', '1') == '1'   # reuse states of unchanged leading chunks
PARSE = re.compile(r"unexpected (token|identifier|end of input)|expected (term|command|':=')")
MAX_PER_THREAD = 2       # distinct headers kept alive per unit thread
# A heartbeat timeout alone is not enough: such files are slow to elaborate, and recompiling them doubles the
# cost; the verdict compile of the verify stage is fresh anyway. Fall back only when the outcome can differ.
DIVERGENT = ('RECONSTRUCTION_MISSING', 'Unknown constant `_root_.', 'maximum recursion depth', 'stack overflow')
SEVERITY = {'info': 'information', 'warning': 'warning', 'error': 'error'}
_local = threading.local()
_all = set()
_all_lock = threading.Lock()


def split_header(code):
    """(header, body, header line count): the leading import lines (and blank/comment lines among
    them) versus the rest. Returns None when the file has no import header."""
    lines = code.split('\n')
    last = -1
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith('import '):
            last = i
        elif stripped and not stripped.startswith('--'):
            break
    if last < 0:
        return None
    return '\n'.join(lines[:last + 1]), '\n'.join(lines[last + 1:]), last + 1


def chunks(body):
    """Split a file body into top-level command chunks: [(first line index, text)]. A chunk starts at a
    column-0 line outside block comments; a doc comment, an attribute line or an `... in` line stays with
    the command that follows it. Returns None if the split looks unsafe."""
    lines = body.split('\n')
    starts, depth = [], 0
    for i, line in enumerate(lines):
        if depth == 0 and line[:1] not in ('', ' ', '\t') and not line.startswith('-/'):
            starts.append(i)
        depth += line.count('/-') - line.count('-/')
        if depth < 0:
            return None
    if depth != 0:
        return None
    if not starts or starts[0] != 0:
        starts = [0] + starts
    merged = []
    for i in starts:
        if merged:
            prev = '\n'.join(lines[merged[-1]:i]).rstrip()
            last = prev.split('\n')[-1].strip() if prev else ''
            doc_only = prev.lstrip().startswith('/--') and prev.endswith('-/')
            if not prev or doc_only or last.endswith(' in') or (last.startswith('@[') and last.endswith(']')):
                continue
        merged.append(i)
    return [(a, '\n'.join(lines[a:b])) for a, b in zip(merged, merged[1:] + [len(lines)])]


class Repl:
    def __init__(self, header, project, tmpdir):
        self.header, self.commands = header, 0
        self.cache = []   # [(chunk text, env after it, raw messages)] of the last body
        self.proc = subprocess.Popen([ 'lake', 'env', BIN], cwd=project, text=True,
                                     env={**os.environ, 'TMPDIR': str(tmpdir)},
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        with _all_lock:
            _all.add(self)
        reply = self.ask({'cmd': header})
        if reply is None or reply.get('env') != 0 or any(m.get('severity') == 'error' for m in reply.get('messages', [])):
            self.close()
            raise RuntimeError(f'REPL header failed: {str(reply)[:300]}')

    def ask(self, request):
        try:
            self.proc.stdin.write(json.dumps(request, ensure_ascii=False) + '\n\n')
            self.proc.stdin.flush()
            out = []
            while True:
                line = self.proc.stdout.readline()
                if not line:
                    return None          # the process died (e.g. stack overflow)
                if not line.strip():
                    if out:
                        break
                    continue
                out.append(line)
            return json.loads(''.join(out))
        except (OSError, ValueError):
            return None

    def close(self):
        try:
            self.proc.kill()
            self.proc.wait(timeout=10)
        except Exception:
            pass
        with _all_lock:
            _all.discard(self)


def _pool():
    pool = getattr(_local, 'pool', None)
    if pool is None:
        pool = _local.pool = collections.OrderedDict()
    return pool


def messages(path, project):
    """`lean --json`-shaped messages for the file at `path`, or None to fall back."""
    if not ENABLED or getattr(_local, 'fresh', False):
        return None
    parts = split_header(path.read_text())
    if parts is None:
        return None
    header, body, offset = parts
    pool = _pool()
    repl = pool.get(header)
    if repl is not None and (repl.commands >= MAX_COMMANDS or repl.proc.poll() is not None):
        repl.close()
        pool.pop(header)
        repl = None
    if repl is None:
        try:
            repl = Repl(header, project, path.parent)
        except Exception:
            return None
        pool[header] = repl
        while len(pool) > MAX_PER_THREAD:
            pool.popitem(last=False)[1].close()
    pool.move_to_end(header)
    reply = elaborate(repl, body) if PREFIX else repl.ask({'cmd': body, 'env': 0})
    repl.commands += 1
    if reply is None or 'messages' not in reply and 'env' not in reply:
        # REPL-level failure (crash, malformed reply): drop this process and let the caller recompile.
        repl.close()
        pool.pop(header, None)
        return None
    # Heartbeat timeouts may land at a different point under the REPL, and a declaration can then go
    # missing instead of failing with a type error; such results are recompiled the old way so the
    # prover sees exactly what `lake env lean` reports.
    if any(m.get('severity') == 'error' and any(k in m.get('data', '') for k in DIVERGENT)
           for m in reply.get('messages', [])):
        return None
    out = []
    for m in reply.get('messages', []):
        pos = dict(m.get('pos') or {})
        if 'line' in pos:
            pos['line'] += offset
        end = dict(m.get('endPos') or {}) if m.get('endPos') else None
        if end and 'line' in end:
            end['line'] += offset
        out.append(dict(severity=SEVERITY.get(m.get('severity'), m.get('severity')), data=m.get('data', ''),
                        kind=m.get('kind', ''), pos=pos, endPos=end, fileName=str(path)))
    return out


def elaborate(repl, body):
    """Elaborate `body` chunk by chunk, reusing the REPL states of the unchanged leading chunks of the
    previous body (the prover's patches usually touch one declaration near the end). Returns a reply in
    the shape of one whole-body REPL call. A parse error anywhere is re-checked by one whole-body call,
    so a mis-split can never change what the prover sees."""
    parts = chunks(body)
    if parts is None:
        return repl.ask({'cmd': body, 'env': 0})
    keep = 0
    while keep < min(len(parts), len(repl.cache)) and parts[keep][1] == repl.cache[keep][0]:
        keep += 1
    cache, env, out = repl.cache[:keep], (repl.cache[keep - 1][1] if keep else 0), []
    for (start, text), (_, _, msgs) in zip(parts[:keep], cache):
        out += [shift(m, start) for m in msgs]
    for start, text in parts[keep:]:
        reply = repl.ask({'cmd': text, 'env': env})
        repl.commands += 1
        if reply is None or 'env' not in reply:
            repl.cache = []
            return reply
        env, msgs = reply['env'], reply.get('messages', [])
        cache.append((text, env, msgs))
        out += [shift(m, start) for m in msgs]
    repl.cache = cache
    if any(m.get('severity') == 'error' and PARSE.search(m.get('data', '')) for m in out):
        repl.cache = []
        return repl.ask({'cmd': body, 'env': 0})
    return {'messages': out, 'env': env}


def shift(m, lines):
    m = dict(m)
    for key in ('pos', 'endPos'):
        if m.get(key) and 'line' in m[key]:
            m[key] = dict(m[key], line=m[key]['line'] + lines)
    return m


@contextlib.contextmanager
def fresh():
    """Within this block the calling thread compiles with a fresh `lake env lean` (the verdict
    checks of the verify stage), whatever RH_LEAN_REPL says."""
    previous = getattr(_local, 'fresh', False)
    _local.fresh = True
    try:
        yield
    finally:
        _local.fresh = previous


def shutdown():
    with _all_lock:
        live = list(_all)
    for repl in live:
        repl.close()
