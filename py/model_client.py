"""Model transports with per-role session IDs and a mediated navigation interface."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from jsonschema import Draft202012Validator

from json_repair import parse
from rebuild import BASE
from store import NAV_PRESENTATION_ROLES

MODELS = {'splitter': 'gpt-6.2-sol', 'prover': 'gpt-6.1-terra', 'editor': 'claude-opus-5-5',
          'lean_prover': 'gpt-6.2-sol', 'back_translation': 'gpt-6.2-sol', 'verifier': 'gpt-6.2-sol',
          'claim': 'gpt-6.2-sol'}
MODELS['plan_review'] = MODELS['editor']
for _role in list(MODELS):
    MODELS[_role] = os.environ.get('RH_V2_MODEL_' + _role.upper(), MODELS[_role])
EFFORTS = {role: 'medium' if role in {'prover', 'lean_prover'} else 'high' for role in MODELS}
for _role in list(EFFORTS):  # e.g. RH_V2_EFFORT_LEAN_PROVER=high
    EFFORTS[_role] = os.environ.get('RH_V2_EFFORT_' + _role.upper(), EFFORTS[_role])
CLAUDE_ROLES = {role for role, name in MODELS.items() if name.startswith(('claude', 'deepseek'))}
DEEPSEEK_ROLES = {role for role, name in MODELS.items() if name.startswith('deepseek')}
ESCALATION = {role: (os.environ.get(f'RH_V2_MODEL_{role.upper()}_ESCALATION', 'claude-opus-5-5'),
                     os.environ.get(f'RH_V2_EFFORT_{role.upper()}_ESCALATION', 'high'))
              for role in ('lean_prover', 'back_translation')}


@contextmanager
def override(role, model, effort):
    """Run `role` on another model and effort (Lean prover escalation); restored afterwards."""
    saved = MODELS[role], EFFORTS[role], role in CLAUDE_ROLES, role in DEEPSEEK_ROLES
    MODELS[role], EFFORTS[role] = model, effort
    CLAUDE_ROLES.discard(role)
    DEEPSEEK_ROLES.discard(role)
    if model.startswith(('claude', 'deepseek')):
        CLAUDE_ROLES.add(role)
    if model.startswith('deepseek'):
        DEEPSEEK_ROLES.add(role)
    try:
        yield
    finally:
        MODELS[role], EFFORTS[role] = saved[:2]
        for flag, group in zip(saved[2:], (CLAUDE_ROLES, DEEPSEEK_ROLES)):
            (group.add if flag else group.discard)(role)


CLAUDE_WEB_TOOLS = {'WebSearch', 'WebFetch', 'web_search', 'web_fetch'}
WEB_SEARCH_ROLES = {'verifier', 'claim'}
NATIVE_CODEX_FEATURES = ('shell_tool', 'apps', 'plugins', 'remote_plugin', 'multi_agent', 'goals', 'view_image')
CODEX_TEXT_ITEMS = {'agent_message', 'reasoning', 'error'}
NAV = {'unit', 'find', 'stmt', 'def', 'proof', 'uses', 'usedby', 'path', 'providers', 'lib', 'note', 'unfold', 'door'}
LIMITED_NAV = {'lean_prover': {'stmt', 'def', 'find', 'uses', 'check', 'patch', 'mathlib'},
               'back_translation': {'stmt', 'def', 'find', 'mathlib', 'check'},
               'verifier': {'stmt', 'def'}, 'claim': {'stmt', 'def', 'find', 'uses'}}
RUNNER_NAV = {'check', 'patch', 'mathlib'}  # served by the runner itself, not by nav.py
PROMPTS = BASE / 'prompts'
SCHEMAS = BASE / 'schemas'
BACK = ('Translate the precise human statement into a single closed Lean Prop, independently: you never see '
        'the Lean statement of the theorem being translated (navigation refuses it and its helpers). '
        'Inputs: the correspondence between human notions and Lean names, lean_context (the open namespaces '
        'and scope the proposition is elaborated in), and dependencies/definitions: the exact Lean names, '
        'statements and sources of every object the unit plan names. Use those exact names and their argument '
        'order; never invent a name. Navigation: stmt NAME..., def NAME, find SUBSTRING, mathlib NAME... '
        '(signature of any Mathlib or project declaration by #check), and check PROPOSITION (elaborates your '
        'candidate proposition alone in lean_context and returns the Lean errors). Check your proposition '
        'before answering. Return JSON with proposition (the Prop only, no `theorem`, no `:=`).')
GAP_PREFIX = re.compile(r'^\[(结构|structural|细节|detail)\]', re.IGNORECASE)


def sandbox_path(run, uid, role):
    key = hashlib.sha256(str(run.resolve()).encode()).hexdigest()[:24]
    # RH_SANDBOX_ROOT moves the role sandboxes off a small /tmp (e.g. onto the data disk).
    root = Path(os.environ.get('RH_SANDBOX_ROOT', '/tmp')) / f'rhv2-{os.getuid()}'
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid():
        raise ValueError('Role sandbox root must be owned by the runner')
    root.chmod(0o700)
    path = root / key / uid / role
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = path.resolve()
    def worktree(p):  # a real repository or worktree, not an empty leftover `.git` directory
        git = p / '.git'
        return git.is_file() or (git / 'HEAD').exists()
    if path.is_relative_to(BASE.parent) or any(worktree(p) for p in (path, *path.parents)):
        raise ValueError('Role sandbox must be outside the corpus and any Git worktree')
    return path


def schema(role):
    return json.loads((SCHEMAS / f'{role}.json').read_text())


def normalize_gap(gap):
    if not isinstance(gap, str):
        return gap  # Typed responses are checked against the prover schema.
    gap = gap.strip()
    prefix = GAP_PREFIX.match(gap)
    if not prefix:
        return dict(kind='structural', text=gap)
    kind = 'detail' if prefix[1].lower() in {'细节', 'detail'} else 'structural'
    return dict(kind=kind, text=gap[prefix.end():].strip())


def normalize_report(role, answer):
    """lean_prover: `check` results say `compiled`, the report says `compilation`; models mix them up.

    Nothing reads the value, so accept the check-result spelling when `compilation` is absent."""
    report = answer.get('report') if role == 'lean_prover' and isinstance(answer, dict) else None
    if isinstance(report, dict) and 'compiled' in report and 'compilation' not in report:
        value = report['compiled']
        report = {('compilation' if key == 'compiled' else key): item for key, item in report.items()}
        if not isinstance(value, str):
            report['compilation'] = json.dumps(value, ensure_ascii=False)
        answer = answer | {'report': report}
    return answer


def describe_violation(role, answer, error=None):
    """A one-line reason for a schema failure, naming the fields of the branch the reply was aiming at.

    The top-level oneOf of lean_prover (nav request or final deliverable) makes jsonschema's best
    match report the wrong branch ("'nav' is a required property") for a deliverable with a
    misnamed field; name the missing and unexpected fields of the closest branch instead."""
    schema_ = schema(role)
    branches = schema_.get('oneOf') or [schema_]
    keys = set(answer) if isinstance(answer, dict) else set()
    shared = {key: value for key, value in schema_.items() if key != 'oneOf'}  # $defs, $schema

    def overlap(branch):
        return len(keys & set(branch.get('properties', ())))
    branch = max(branches, key=overlap)
    if not overlap(branch):
        found = ('object with keys ' + ', '.join(sorted(keys))) if isinstance(answer, dict) else type(answer).__name__
        options = ' or '.join('{' + ', '.join(b.get('required', ())) + '}' for b in branches)
        return f'reply must be one JSON object with the top-level fields {options}; got {found}'
    problems = []
    for item in sorted(Draft202012Validator(shared | branch).iter_errors(answer), key=lambda e: [str(x) for x in e.absolute_path]):
        where = '.'.join(str(x) for x in item.absolute_path)
        message = item.message if len(item.message) <= 160 else f'{item.validator} violated'
        problems.append(f'{where}: {message}' if where else message)
    aim = ', '.join(sorted(keys & set(branch.get('properties', ()))))
    return f'the reply with fields ({aim}) is invalid, {len(problems)} problem(s): ' + '; '.join(problems)[:600]


def startup_paths(role):
    home = Path.home()
    executable = shutil.which('claude' if role in CLAUDE_ROLES else 'codex')
    install = set()
    if executable:
        resolved = Path(executable).resolve()
        install.add(resolved)
        if resolved.parent.name == 'bin' and 'node_modules' in resolved.parts:
            install.add(resolved.parent.parent)
    if role in DEEPSEEK_ROLES:
        install |= {home / '.claude-deepseek', home / '.config/deepseek-claude', home / '.local/bin/deepseek-claude',
                    Path(shutil.which('curl') or '/usr/bin/curl').resolve()}
    if role in CLAUDE_ROLES:
        # The CLI also probes ~/.claude/plugins at startup even with CLAUDE_CONFIG_DIR set.
        config = Path(os.getenv('CLAUDE_CONFIG_DIR', home / '.claude'))
        # Newer CLIs (2.1.3xx) also read git's user config, their version lock and the resolver config at
        # startup, and follow skill symlinks in the config dir; these are CLI files, not corpus content.
        skills = config / 'skills'
        linked = {item.resolve() for item in skills.iterdir() if item.is_symlink()} if skills.is_dir() else set()
        return install | linked | {config, home / '.claude.json', home / '.claude' / 'plugins',
                                   home / '.gitconfig', home / '.config' / 'git', home / '.local' / 'state' / 'claude',
                                   home / '.local' / 'share' / 'claude', home / '.cache' / 'claude',  # updater checks
                                   Path('/run/systemd/resolve'),
                                   Path(f'/tmp/claude-{os.getuid()}'), Path(f'/run/user/{os.getuid()}/cc-socks')}
    node = shutil.which('node')
    if node:
        install.add(Path(node).resolve())
    if executable and 'node_modules' in Path(executable).resolve().parts:
        # The npm launcher loads its platform package (@openai/codex-<platform>), a sibling package.
        parts = Path(executable).resolve().parts
        install.add(Path(*parts[:len(parts) - parts[::-1].index('node_modules')]))
    profiles = [home / '.bashrc', home / '.profile']
    sourced = set()
    for profile in profiles:  # files the shell profile sources (the CLI reads its shell environment)
        try:
            for match in re.finditer(r'^\s*(?:\.|source)\s+"?([^"\s;]+)', profile.read_text(), re.M):
                sourced.add(Path(os.path.expandvars(os.path.expanduser(match.group(1)))))
        except OSError:
            pass
    return install | sourced | {Path(os.getenv('CODEX_HOME', home / '.codex')), *profiles, home / '.config/shell',
                                Path('/run/systemd/resolve'), Path('/var/lib/dpkg')}


def corpus_reads(trace, cwd, role=None):
    """Find successful opens outside the sandbox, CLI startup and OS paths."""
    permitted = {cwd, *(Path(path) for path in ('/usr', '/lib', '/lib64', '/etc', '/proc', '/sys', '/dev'))}
    if role:
        permitted.update(startup_paths(role))
    permitted = {path.resolve() for path in permitted}
    # The CLI treats the nearest ancestor with a `.git` directory as its project root and probes it (the root,
    # its `.git`, files directly in it). sandbox_path() refuses real worktrees, so this is a leftover `.git`
    # (e.g. one Claude Code creates). Those probes are CLI start-up; subdirectories (corpus, Lean sources) are not.
    probe = next((p for p in cwd.resolve().parents if (p / '.git').is_dir()), None) if role in CLAUDE_ROLES else None
    for line in trace.read_text(errors='replace').splitlines():
        if 'O_WRONLY' in line or 'O_PATH' in line:
            continue
        opened = re.search(r'= \d+<(/[^>]+)>', line)
        if opened:
            path = Path(opened[1].split('<', 1)[0])
        else:
            match = re.search(r'\bopen(?:at2?)?\([^"]*("(?:\\.|[^"\\])*").*?= \d+(?:\s|$)', line)
            if not match:
                continue
            try:
                path = Path(json.loads(match[1]))
            except ValueError:
                continue
        path = (cwd / path).resolve()
        if path.is_relative_to(cwd):
            continue
        if role in CLAUDE_ROLES and path.parent == Path.home().resolve() and path.name.startswith(".claude.json"):
            continue  # Claude CLI rewrites its own config through .claude.json.tmp.* files.
        if role in CLAUDE_ROLES and path == Path.home().resolve():
            continue  # the home directory itself (not its files), opened when the sandbox is off /tmp
        if role in CLAUDE_ROLES and path == Path.home().resolve() / '.claude':
            continue  # the directory itself (not its files), opened while probing ~/.claude/plugins
        if probe and not path.is_relative_to(BASE.parent) and (
                path == probe or path.is_relative_to(probe / '.git') or (path.parent == probe and path.is_file())):
            continue  # project-root probe (see above)
        if path.is_relative_to(BASE.parent) or not any(path.is_relative_to(item) for item in permitted):
            yield str(path)


def call(role, payload, session, cwd, lang, event, trace_name, *, telemetry=None, introduce_prompt=False,
         prompt_role=None):
    """`prompt_role` selects another prompt and schema for the transport and model of `role`."""
    model = MODELS[role]
    if role in CLAUDE_ROLES:
        tools = 'WebSearch,WebFetch' if role in WEB_SEARCH_ROLES else ''
        command = ['deepseek-claude' if role in DEEPSEEK_ROLES else 'claude', '-p', '--model', model, '--effort', EFFORTS[role], '--tools', tools,
                   *(['--allowedTools', tools] if tools else []),
                   '--setting-sources', '', '--strict-mcp-config', '--mcp-config', '{"mcpServers":{}}',
                   '--output-format', 'stream-json', '--verbose']
        if session:
            command += ['--resume', session]
    else:
        command = ['codex', 'exec', '--sandbox', 'read-only']
        if session:
            command += ['resume']
        if role == 'prover':  # back_translation navigates now: its session must be resumable
            command += ['--ephemeral']
        command += ['--ignore-user-config', '--ignore-rules', '--skip-git-repo-check', '-m', model,
                    '--json', '-c', 'web_search="live"' if role in WEB_SEARCH_ROLES else 'web_search="disabled"',
                    '-c', f'model_reasoning_effort="{EFFORTS[role]}"']
        for feature in NATIVE_CODEX_FEATURES:
            command += ['-c', f'features.{feature}=false']
        if session:
            command.append(session)
        command.append('-')
    prompt = ''
    if not session or introduce_prompt:
        prompt_role = prompt_role or role
        output_schema = schema(prompt_role)
        if prompt_role == 'prover':
            # The prompt specifies prefixed strings. The runner validates and
            # stores the corresponding typed records after decoding them.
            output_schema['properties']['gaps']['items'] = {'type': 'string', 'minLength': 1}
        prompt = BACK if prompt_role == 'back_translation' else (PROMPTS / f'{prompt_role}.md').read_text()
        if prompt_role in NAV_PRESENTATION_ROLES | LIMITED_NAV.keys():
            prompt += '\nTo invoke nav.py, return {"nav":[["command","argument", "..."]]}. The runner returns its output in this session.'
            if prompt_role in {'lean_prover', 'back_translation'}:
                prompt += (' You have no tools: no shell, no files, no tool-call markup. Every reply is exactly one JSON'
                           ' object: either {"nav": [...]} (several commands may be batched) or your final deliverable.'
                           ' Navigation has no fixed step limit. Progress is the number of declarations in your file'
                           ' that compile with no error and no sorry; building a skeleton with sorries first is fine.'
                           ' Navigation is idle when the same command set is sent three times, or after fifteen checks'
                           ' in a row without that number growing.')
        if prompt_role in WEB_SEARCH_ROLES:
            commands = ', '.join(sorted(LIMITED_NAV[prompt_role]))
            prompt += f'\nNavigation commands: {commands}. Use the web search tool to check cited sources.'
        if prompt_role == 'lean_prover':
            prompt += ('\nSend the entire Lean file as the single argument of check. proof is unavailable.'
                       ' mathlib NAME... returns the signatures of Mathlib (or any) declarations by #check in the'
                       ' skeleton environment. dependencies lists the results the paper cites, with the exact'
                       ' Lean name to cite, its #check signature (section variables included), the human text and,'
                       ' for definitions, the source; definitions adds the source of the other project definitions'
                       ' in these statements. Find anything else (Mathlib or project helpers) with find, stmt and'
                       ' mathlib, or prove it locally.'
                       ' When supplied with fidelity_skeleton, follow fidelity_task: if its automatic closing tactic'
                       ' fails, prove the equivalence yourself under the same whitelist, changing only the proof of'
                       ' v2_fidelity. Use check on that full file too and return it in fidelity.')
        if prompt_role in {'splitter', 'editor'}:
            prompt += '\nFor each translated definition, include human_name, the name of the object in human language.'
        if prompt_role == 'editor':
            prompt += '\nUse report_response to explain any rejected Lean report recommendations.'
        prompt += ('\nHuman-language output language = ' + lang + '\nJSON schema:\n'
                   + json.dumps(output_schema, ensure_ascii=False))
    message = prompt + '\nInputs:\n' + json.dumps(payload, ensure_ascii=False)
    trace = cwd / trace_name
    process = subprocess.run(['strace', '-qq', '-f', '-yy', '-e', 'trace=open,openat,openat2',
                              '-s', '4096', '-o', str(trace), *command],
                             input=message, capture_output=True, cwd=cwd, text=True,
                             env={**os.environ, 'TMPDIR': str(cwd), 'SQLITE_TMPDIR': str(cwd)})
    if telemetry is not None:
        telemetry(command, process)
    if not trace.exists():
        raise RuntimeError(f'Missing CLI read trace for {role}')
    event('write', 'Wrote CLI read trace', path=str(trace))
    outside = sorted(set(corpus_reads(trace, cwd, role)))
    for path in outside:
        event('outside_read', 'Role accessed a file outside its inputs', path=path)
    if outside:
        raise RuntimeError(f'Unauthorized file read by {role}')
    if process.returncode:
        raise RuntimeError(f'{role} CLI exited {process.returncode}: {process.stderr[-1000:]}')
    stdout = process.stdout
    tokens = {}
    answer = None
    if role in CLAUDE_ROLES:
        result = {}
        texts = []
        for line in stdout.splitlines():
            obj = json.loads(line)
            for block in obj.get('message', {}).get('content', []) if obj.get('type') == 'assistant' else ():
                if block.get('type') == 'text':
                    texts.append(block.get('text') or '')
                if (role in WEB_SEARCH_ROLES and block.get('type') in {'tool_use', 'server_tool_use'}
                        and block.get('name') in CLAUDE_WEB_TOOLS):
                    event('web_search', 'Claude web tool', query=str(block.get('input', ''))[:300])
                    continue
                if block.get('type') in {'tool_use', 'server_tool_use', 'mcp_tool_use'}:
                    event('tool_attempt', 'Blocked tool activity', path=block.get('name', block['type']))
                    raise RuntimeError(f'Unauthorized tool activity by {role}')
            if obj.get('type') == 'result':
                result = obj
        if result.get('is_error'):
            raise RuntimeError('Claude returned an error result')
        answer, returned_session = result.get('result'), result.get('session_id')
        if not returned_session or (session and returned_session != session):
            raise RuntimeError(f'Unexpected Claude session ID for {role}')
        session = returned_session
        tokens = result.get('usage', {})
        if role in NAV_PRESENTATION_ROLES | LIMITED_NAV.keys() and answer:
            pending = unexecuted_nav(texts, answer)
            if pending:
                # The model wrote navigation requests as tool-call markup and then its deliverable in the
                # same turn, without ever receiving the results. Run the navigation instead; the model
                # answers again with the real results in its session.
                event('fake_nav', 'Navigation written inside the reply was never executed; running it now',
                      count=len(pending))
                answer = json.dumps({'nav': pending})
    else:
        expected_session = session
        for line in stdout.splitlines():
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            match obj.get('type'):
                case 'thread.started':
                    session = obj['thread_id']
                    if role in WEB_SEARCH_ROLES and expected_session and session != expected_session:
                        raise RuntimeError(f'Unexpected Codex {role} session ID')
                case 'item.started' | 'item.updated' | 'item.completed':
                    item = obj['item']
                    if role in WEB_SEARCH_ROLES and item.get('type') == 'web_search':
                        event('web_search', 'Codex reported web search', cli_event=obj['type'],
                              item_type=item['type'], query=item.get('query', ''))
                    elif item.get('type') not in CODEX_TEXT_ITEMS:
                        event('tool_attempt', 'Blocked tool activity',
                              path=item.get('command', item.get('type', 'unknown')))
                        raise RuntimeError(f'Unauthorized tool activity by {role}')
                    if obj['type'] == 'item.completed' and item.get('type') == 'agent_message':
                        answer = item.get('text')
                case 'turn.completed':
                    tokens = obj.get('usage', {})
                case 'turn.failed':
                    raise RuntimeError(f'{role} returned a failed turn')
    if not answer or role in WEB_SEARCH_ROLES and not session:
        raise RuntimeError(f'{role} returned no final response')
    try:
        return parse(answer), session, tokens
    except ValueError as error:
        raw = cwd / f'raw-{trace_name}.txt'
        raw.write_text(answer)
        event('write', 'Saved unparsable model reply', path=str(raw))
        error_text = str(error).splitlines()[0][:200] if str(error) else type(error).__name__
        raise RuntimeError(f'{role} output could not be repaired as JSON: {error_text} (session {session})') from error


NAV_OPEN = re.compile(r'\{\s*"nav"\s*:')


def unexecuted_nav(texts, answer):
    """Navigation requests ({"nav": [[...], ...]}) inside the turn's text when the final answer is a deliverable."""
    try:
        final = parse(answer)
    except ValueError:
        return []
    if not isinstance(final, dict) or 'nav' in final:
        return []
    decoder = json.JSONDecoder()
    for text in texts:
        for match in NAV_OPEN.finditer(text):
            try:
                value, _ = decoder.raw_decode(text, match.start())
            except ValueError:
                continue
            nav = value.get('nav') if isinstance(value, dict) else None
            if (isinstance(nav, list) and nav and all(isinstance(c, list) and c and all(isinstance(w, str) for w in c)
                                                     for c in nav)):
                return nav  # only the first request: later ones were written as if its results had come back
    return []


def navigate(role, args, env, check=None, lookup=None):
    allowed = LIMITED_NAV.get(role, NAV)
    if role not in NAV_PRESENTATION_ROLES | LIMITED_NAV.keys() or not args or args[0] not in allowed:
        raise ValueError('Navigation request outside role permissions')
    if args[0] == 'check':
        if len(args) != 2 or check is None or '\x00' in args[1]:
            raise ValueError('check requires the entire Lean file as one argument' if role == 'lean_prover'
                             else 'check requires the proposition as one argument')
        return dict(args=['check'], output=check(args[1]))
    if args[0] == 'patch':
        if len(args) != 2 or check is None or not hasattr(check, 'patch') or '\x00' in args[1]:
            raise ValueError('patch requires the full text of the changed declarations as one argument')
        return dict(args=['patch'], output=check.patch(args[1]))
    if args[0] == 'mathlib':
        names = [name.strip().removeprefix('@') for name in args[1:] if name.strip()]
        if not names or lookup is None or any('\x00' in name or not re.fullmatch(r'[^\s()\[\]{}:,]+', name)
                                              for name in names):
            raise ValueError('mathlib requires one or more declaration names')
        found = lookup(names)
        return dict(args=args, output={name: found.get(name) or 'unknown constant in the project environment'
                                       for name in names})
    operands = args[1:2] if args[0] == 'note' and len(args) == 3 else args[1:]
    if any(word.startswith('-') for word in operands) or any('\x00' in word for word in args[1:]):
        raise ValueError('Navigation request outside role permissions')
    command = [sys.executable, '-B', str(BASE / 'py/nav.py'), args[0], '--role', role]
    if args[0] == 'proof':
        command += ['--json']
    command += ['--', *args[1:]]
    result = subprocess.run(command, cwd=BASE, capture_output=True, text=True, env=env)
    if args[0] in {'note', 'door'} and result.returncode == 0:
        return dict(args=args, output=json.loads(result.stdout))
    return dict(args=args, output=result.stdout if result.returncode == 0 else result.stderr)


def research(role, payload, cwd, lang, env, event, trace_prefix):
    validator = Draft202012Validator(schema(role))
    session = None
    remaining = 30
    for step in range(32):
        event('call_start', f'{role.capitalize()} CLI started')
        try:
            answer, session, _ = call(role, payload, session, cwd, lang, event, f'{trace_prefix}-{step}.log')
        finally:
            event('call_end', f'{role.capitalize()} CLI finished')
        validator.validate(answer)
        if 'nav' not in answer:
            return answer
        if not remaining:
            break
        results = []
        for args in answer['nav'][:remaining]:
            event('nav', ' '.join(args), args=args)
            try:
                results.append(navigate(role, args, env))
            except ValueError as error:
                results.append(dict(args=args, output=str(error)))
        remaining -= len(results)
        payload = {'navigation_results': results}
        if not remaining:
            payload['notice'] = 'Navigation limit reached. Return your final answer.'
    raise RuntimeError(f'{role.capitalize()} requested navigation after reaching its limit')
