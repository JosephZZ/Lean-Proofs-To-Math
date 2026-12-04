"""Recover model JSON while preserving LaTeX in text fields."""
import json
import re

REASK = 'Your previous output was not valid JSON; output only the JSON object'
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|,(?=\s*[}\]])', re.S)
ESCAPE = re.compile(r'\\(?:u[0-9a-fA-F]{4}|[A-Za-z]+|.)', re.S)
LATEX = set(('beta bar big Big bigg Bigg bmod binom boxed boldsymbol bullet begin '
             'frac forall fbox footnote flat '
             'nabla neq ne nu neg not notin newline newlinebreak ni natural nonumber nmid nsubseteq '
             'rangle rbrace rbrack rceil rfloor right rightarrow rightharpoonup rightharpoondown '
             'rightarrowtail rightsquigarrow rho rule renewcommand ref relax '
             'theta tau times tan tanh text textrm textbf textit texttt textnormal textup textsf textsc '
             'textsl textsubscript textsuperscript to top triangledown triangleq triangle tfrac tilde '
             'underbrace underline underleftarrow underrightarrow underset uparrow updownarrow').split())


def protect_latex(match):
    escape = match[0]
    if (escape[1:] in LATEX or escape[1] not in '"\\/bfnrtu'
            or escape[1] == 'u' and not re.match(r'\\u[0-9a-fA-F]{4}', escape)):
        return '\\' + escape
    return escape


def sanitize_strings(text):
    return TOKEN.sub(lambda m: ESCAPE.sub(protect_latex, m[0]) if m[0] != ',' else ',', text)


def first_object(text, limit=200):
    """The first complete JSON object in a reply that wraps it in prose or a code fence.

    Claude replies sometimes put a fenced object first and commentary after it (whose
    braces defeat the first-to-last-brace cut), or narrate before the object."""
    decoder = json.JSONDecoder(strict=False)
    for count, found in enumerate(re.finditer(r'\{', text)):
        if count >= limit:
            break
        try:
            value, _ = decoder.raw_decode(sanitize_strings(text[found.start():]))
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and value:
            return value
    return None


INVOKE = re.compile(r'<invoke name="nav">\s*<parameter name="nav">(.*?)</parameter>\s*</invoke>', re.S)


def invoked_nav(text):
    """Claude sometimes writes navigation as tool-call markup instead of {"nav": [...]}:
    <invoke name="nav"><parameter name="nav">[["stmt","X"], ...]</parameter></invoke>.
    Collect the requested commands of every such block into one navigation request."""
    commands = []
    for block in INVOKE.findall(text):
        try:
            value = json.loads(block, strict=False)
        except json.JSONDecodeError:
            return None
        if not (isinstance(value, list) and all(isinstance(c, list) for c in value)):
            return None
        commands.extend(value)
    return {'nav': commands} if commands else None


# DeepSeek (through the deepseek-claude harness) writes navigation as its native tool-call markup
# instead of {"nav": [...]}, with inconsistent delimiters, e.g.
#   <｜｜DSML｜｜ invoke name="nav">
#   <｜｜DSML｜｜ parameter name="command" string="true">stmt</｜｜DSML｜｜ parameter>
#   <｜｜DSML｜｜ parameter name="argument" string="true">Foo.bar</｜DSML｜｜>
#   </｜｜DSML｜｜ invoke>
# or `invoke name="check">` with the Lean file as an unnamed body. Lean code never contains `</`
# or a `<｜…DSML` / `<invoke` / `<parameter` tag, so the tags delimit values unambiguously.
# The bars around DSML vary between replies: ｜｜DSML｜｜, ｜DSML｜｜, ‖DSML‖, ...
DSML_BAR = r'[^\w\s<>"=/]{1,4}'
DSML_TAG = re.compile(r'<(/)?\s*(?:(' + DSML_BAR + r'\s*DSML\s*' + DSML_BAR + r')\s*)?(invoke|parameter|function_calls|calls)?'
                      r'((?:\s+[\w-]+\s*=\s*"[^"]*")*)\s*>')
NAV_WORDS = {'unit', 'find', 'stmt', 'def', 'proof', 'uses', 'usedby', 'path', 'providers', 'lib', 'note',
             'unfold', 'door', 'check', 'patch', 'mathlib'}


def _json_prefix(value):
    try:
        return json.JSONDecoder(strict=False).raw_decode(value)[0]
    except json.JSONDecodeError:
        return None


def dsml_nav(text):
    """Collect the navigation requests of DeepSeek tool-call markup into {"nav": [...]}.

    A call of an unknown tool (e.g. `bash`) becomes a request for that command, so the runner
    answers it with a permission refusal instead of failing the whole reply as invalid JSON."""
    if 'DSML' not in text and '<invoke' not in text:
        return None
    invokes, current, param = [], None, None
    last = 0
    for tag in DSML_TAG.finditer(text):
        closing, marker, element, attributes = tag.groups()
        if not (marker or element or closing):
            continue
        attrs = dict(re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', attributes or ''))
        between = text[last:tag.start()]
        if param is not None:
            # Any tag ends an open parameter value (closing tags are often misspelled).
            current['params'].append((param, between))
            param = None
        elif current is not None and between.strip() and (closing or element == 'parameter'):
            current['params'].append((None, between))  # a body without a parameter tag
        if not closing and element == 'invoke':
            current = dict(name=attrs.get('name', ''), params=[])
            invokes.append(current)
        elif element == 'parameter' and (not closing or 'name' in attrs):
            if current is None:  # parameters written directly inside <calls>: an implicit nav call
                current = dict(name='nav', params=[])
                invokes.append(current)
            param = attrs.get('name', '')  # `</… parameter name="x">` is used as an opening tag too
        elif not closing and element in {'calls', 'function_calls'}:
            current = None
        elif closing and element in {'invoke', 'calls', 'function_calls'}:
            current = None
        last = tag.end()
    if param is not None and current is not None:
        current['params'].append((param, text[last:]))
    for invoke in invokes:
        # A final deliverable wrapped in a tool call is the answer itself.
        for _, value in invoke['params']:
            decoded = _json_prefix(value.strip()) if value.strip()[:1] == '{' else None
            if isinstance(decoded, dict) and decoded and 'nav' not in decoded:
                return decoded
    commands = []
    for invoke in invokes:
        name = invoke['name'].strip()
        values = [(key, value.strip()) for key, value in invoke['params'] if value.strip()]
        if name not in NAV_WORDS and name not in {'', 'nav'}:
            # Another tool (bash, Read, ...): ask for it by name so the runner refuses it.
            commands.append([name, *(value for _, value in values)] if values else [name, '(no argument)'])
            continue
        # Several commands in one invoke: a new group starts when a parameter name repeats;
        # a group without its own `command` continues the previous one (stmt A, stmt B).
        groups = [[]]
        for key, value in values:
            if key is not None and any(k == key for k, _ in groups[-1]):
                groups.append([])
            groups[-1].append((key, value))
        previous = name if name in NAV_WORDS else None
        for group in groups:
            if previous and not any(k == 'command' for k, _ in group) and name not in NAV_WORDS:
                group = [('command', previous), *group]
            found = _invoke_commands(name, group)
            if found:
                previous = found[-1][0]
            commands.extend(found)
    return {'nav': commands} if commands else None


def json_commands(value):
    """Navigation commands in a JSON-ish value: a list of commands, one command, a dict with
    `nav`, or several arrays separated by commas (`["find","a"], ["find","b"]]`)."""
    decoder = json.JSONDecoder(strict=False)
    text, position, found = value.strip(), 0, []
    while position < len(text):
        position += re.match(r'[\s,\]}]*', text[position:]).end()
        if position >= len(text) or text[position] not in '[{':
            break
        try:
            item, position = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            if text[position] == '[':
                position += 1  # an outer bracket around arrays that do not decode as a whole
                continue
            break
        if isinstance(item, dict):
            item = item.get('nav')
        commands = as_nav(item)
        if commands:
            found.extend(commands['nav'])
    return found or None


def as_nav(value):
    """{"nav": [...]} for a bare command list (`[["stmt","A"]]` or `["stmt","A"]`), else None."""
    if isinstance(value, list) and value and all(
            isinstance(c, list) and c and all(isinstance(x, str) for x in c) for c in value):
        return {'nav': value}
    if isinstance(value, list) and value and all(isinstance(x, str) for x in value) and value[0] in NAV_WORDS:
        return {'nav': [value]}
    return None


def _invoke_commands(name, values):
    if name in NAV_WORDS:
        return [[name, *(value for key, value in values if not (key == 'command' and value == name))]]
    for _, value in values:
        if value[:1] in '[{' and (found := json_commands(value)):
            return found
    named = dict(values)
    command = named.get('command') or (name if name != 'nav' else '')
    command_key = 'command'
    if not command:
        # The command word under another parameter name (`name`, `cmd`, `tool`, ...).
        found = next(((key, value) for key, value in values if value in NAV_WORDS), None)
        if not found:
            # "stmt A.b" written as one string
            spaced = next(((key, value) for key, value in values
                           if value.split(None, 1)[0] in NAV_WORDS and len(value.split(None, 1)) == 2), None)
            if not spaced:
                return []
            word, rest = spaced[1].split(None, 1)
            return [[word, *(rest.split() if word in {'stmt', 'mathlib'} else [rest])]]
        command_key, command = found
    args = []
    for key, value in values:
        if key == command_key and value == command:
            continue
        decoded = _json_prefix(value) if key in {'arguments', 'args', 'names'} and value[:1] == '[' else None
        if isinstance(decoded, list) and all(isinstance(item, str) for item in decoded):
            args.extend(decoded)
        else:
            args.append(value)
    return [[command, *args] if args else [command, '(no argument)']]


def escape_stray_quotes(text, limit=200):
    """Decode JSON whose string values contain unescaped double quotes (prose quoting a phrase).

    At each ',' / ':' delimiter error the last quote before the error position closed a string
    too early; escape it and decode again."""
    for _ in range(limit):
        try:
            return json.loads(text, strict=False)
        except json.JSONDecodeError as error:
            if not error.msg.startswith(("Expecting ',' delimiter", "Expecting ':' delimiter")):
                raise
            quote = text.rfind('"', 0, error.pos)
            if quote <= 0:
                raise
            text = text[:quote] + '\\"' + text[quote + 1:]
    raise json.JSONDecodeError('Too many stray quotes', text, 0)


def balance_brackets(text):
    """Insert closers a reply forgot: `{"nav":[["check","..."]}` → `{"nav":[["check","..."]]}`.

    Outside strings, a closer that does not match the innermost opener first closes the openers
    above its match; openers still open at the end are closed."""
    out, stack, in_string, escape = [], [], False, False
    pairs = {']': '[', '}': '{'}
    for char in text:
        if in_string:
            if escape:
                escape = False
            elif char == '\\':
                escape = True
            elif char == '"':
                in_string = False
            out.append(char)
            continue
        if char == '"':
            in_string = True
        elif char in '[{':
            stack.append(char)
        elif char in pairs:
            if pairs[char] not in stack:
                continue  # a stray closer
            while stack[-1] != pairs[char]:
                out.append(']' if stack.pop() == '[' else '}')
            stack.pop()
        out.append(char)
    if in_string:
        out.append('"')
    out.extend(']' if opener == '[' else '}' for opener in reversed(stack))
    return ''.join(out)


def parse(text, log=None):
    if 'DSML' in text and re.search(r'DSML' + DSML_BAR + r'?\s*invoke', text):
        value = dsml_nav(text)
        if value is not None:
            return value
    try:
        return json.loads(sanitize_strings(text))
    except json.JSONDecodeError:
        if log:
            with log.open('a') as stream:
                stream.write('Attempted local JSON repair\n')
        clean = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', text.strip(), flags=re.I)
        start = re.search(r'[\[{]', clean)
        end = max(clean.rfind('}'), clean.rfind(']'))
        if start and end >= start.start():
            clean = clean[start.start():end + 1]
        clean = TOKEN.sub(lambda match: '' if match[0] == ',' else match[0], clean)
        try:
            # Long model-written papers sometimes contain literal newlines inside JSON strings.
            value = json.loads(sanitize_strings(clean), strict=False)
        except json.JSONDecodeError:
            value = first_object(text)
            if value is None:
                value = invoked_nav(text)
            if value is None:
                value = dsml_nav(text)
            if value is None and clean.startswith('{'):
                try:
                    value = escape_stray_quotes(sanitize_strings(clean))
                except json.JSONDecodeError:
                    value = None
            if value is None and text.strip().startswith('{'):
                try:
                    value = json.loads(balance_brackets(sanitize_strings(text.strip())), strict=False)
                except json.JSONDecodeError:
                    value = None
            if value is None:
                raise
        if log:
            with log.open('a') as stream:
                stream.write('Local JSON repair succeeded\n')
        return value
