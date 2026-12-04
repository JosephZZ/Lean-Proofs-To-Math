import re

IDENT = r"(?:[^\W\d]|_)[\w'₀-₉!?]*(?:\.(?:[^\W\d]|_)[\w'₀-₉!?]*)*"
LEX = re.compile(r'/-|-/|--[^\n]*|"(?:\\.|[^"\\])*"|«[^»]*»')
DELIMITERS = {'(': ')', '[': ']', '{': '}', '⦃': '⦄', '⟨': '⟩', '⟪': '⟫', '⟦': '⟧'}
CLOSERS = set(DELIMITERS.values())


def mask(source):
    chunks = []
    cursor = 0
    depth = 0
    while (match := LEX.search(source, cursor)) is not None:
        token = match[0]
        if token == '/-':
            start = match.start()
            ends = re.finditer(r'/-|-/', source[match.end():])
            depth = 1
            for end in ends:
                depth += 1 if end[0] == '/-' else -1
                if not depth:
                    break
            finish = match.end() + end.end() if not depth else len(source)
        elif token.startswith(('--', '"', '«')):
            start, finish = match.span()
        else:
            start, finish = match.span()
            chunks.append(source[cursor:finish])
            cursor = finish
            continue
        chunks.extend((source[cursor:start], re.sub(r'[^\n]', ' ', source[start:finish])))
        cursor = finish
    return ''.join(chunks) + source[cursor:]


def top_matches(source, pattern):
    """Yield separator matches outside Lean delimiters, on masked source."""
    tokens = re.compile(r'[' + re.escape(''.join(DELIMITERS) + ''.join(CLOSERS)) + r']|(?:' + pattern + ')')
    stack = []
    for match in tokens.finditer(source):
        token = match[0]
        if token in DELIMITERS:
            stack.append(DELIMITERS[token])
        elif stack and token == stack[-1]:
            stack.pop()
        elif not stack and token not in CLOSERS:
            yield match


def body_start(source):
    # A `let`/`have` in the statement type binds with its own `:=`; skip that one.
    pending = 0
    for match in top_matches(mask(source), r'(?<![\w.\'])(?:let|have|letI|haveI)(?![\w\'])|:=|\bwhere\b|(?m:^[ \t]*\|)'):
        if match[0] != ':=' and match[0].strip() != '|' and match[0] != 'where':
            pending += 1
        elif match[0] == ':=' and pending:
            pending -= 1
        else:
            return match
    return None

def balanced_groups(code, opener):
    stack = []
    for index, char in enumerate(code):
        if char in DELIMITERS:
            stack.append((char, index))
        elif stack and char == DELIMITERS[stack[-1][0]]:
            opened, begin = stack.pop()
            if opened == opener:
                yield begin, index, code[begin + 1:index]


def argument_tokens(source, start):
    """Read explicit arguments on one Lean application, including balanced terms."""
    position = start
    line_start = source.rfind('\n', 0, start) + 1
    indent = len(source[line_start:]) - len(source[line_start:].lstrip(' '))
    while len(source) > position:
        space = re.match(r'\s*', source[position:])
        value_start = position + space.end()
        if value_start == len(source):
            break
        whitespace = space[0]
        if '\n' in whitespace and len(whitespace.rsplit('\n', 1)[-1]) <= indent:
            break
        char = source[value_start]
        if char in DELIMITERS:
            stack = [DELIMITERS[char]]
            position = value_start + 1
            while stack and position < len(source):
                token = source[position]
                if token == stack[-1]:
                    stack.pop()
                elif token in DELIMITERS:
                    stack.append(DELIMITERS[token])
                position += 1
            if stack:
                break
        else:
            token = re.match(IDENT + r'|\d+(?:\.\d+)?', source[value_start:])
            if token is None or token[0] in {
                'at', 'with', 'in', 'where', 'then', 'else', 'using', 'by',
                'exact', 'refine', 'apply', 'have', 'let', 'intro', 'simpa', 'rw', 'simp', 'first',
            }:
                break
            position = value_start + token.end()
            if token[0] == 'fun':
                delimiters = []
                for end in range(position, len(source)):
                    char = source[end]
                    if delimiters and char == delimiters[-1]:
                        delimiters.pop()
                    elif char in DELIMITERS:
                        delimiters.append(DELIMITERS[char])
                    elif not delimiters and char in ',;)]}⟩⦄':
                        position = end
                        break
                    elif not delimiters and char == '\n':
                        following = source[end + 1:]
                        if len(following) - len(following.lstrip(' ')) <= indent:
                            position = end
                            break
                else:
                    position = len(source)
                yield value_start, position
                break
        yield value_start, position
