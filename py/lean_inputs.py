"""Complete inputs for the Lean roles (lean_prover, back_translation).

The Lean roles get what the writers had, except the answer: every direct dependency that the
accepted plan names (child units, existing units, theorem/definition library, bookkeeping,
Mathlib, shell rows and references) with its exact Lean name, its Lean statement and its human
text, plus the source of every project definition that occurs in the target's statement or in
those dependency statements. Nothing here reads the proof of the target theorem.

By default (LEAN_INPUTS=paper_cited) the Lean prover then gets only the part of these dependencies
that our written text cites (`paper_cited` below); LEAN_INPUTS=all sends them all.
"""
import json
import re

from lean_syntax import IDENT
from nav import DEFINITIONS, THEOREMS

DEST_OF_LIBRARY = {'theorems': 'theorem_library', 'definitions': 'definition_library',
                   'bookkeeping': 'bookkeeping'}
PRIORITY = ('child_unit', 'existing_unit', 'theorem_library', 'reference', 'definition_library', 'bookkeeping',
            'shell', 'library', 'mathlib')
SOURCE_LIMIT = 12000  # characters of one definition's source; the rest is one `def` lookup away
CITABLE_NOTE = {
    'shell': 'shell of the target: a wrapper layer whose content the proof must supply; not citable',
}


def forbidden(theorem, skel=None):
    """Names whose statement or code would reveal the target (its private helpers included)."""
    base = theorem.split('@')[0]
    names = {theorem, base}
    if skel:
        names |= {skel.get('original', base), skel.get('reconstructed_name', base + '_rec')}
    return names


def is_forbidden(name, names):
    name = (name or '').split('@')[0].removeprefix('_root_.')
    if name.startswith('_private.'):
        name = re.sub(r'^_private\.(?:[^.]+\.)*?0\.', '', name)
    return any(name == item or name.startswith(item + '.') or name == item + '_rec'
               or name.startswith(item + '._') for item in {n.split('@')[0] for n in names})


def human_fields(record, keys=('statement', 'precise_statement', 'core_idea', 'role')):
    return {key: record[key] for key in keys if record.get(key)}


def library_human(entry):
    name, text = entry.get('human_name'), entry.get('text') or ''
    return f'{name}: {text}' if name and text and not text.startswith(name) else (text or name)


def declaration(proof, name):
    """(label, kind, project, statement, definition source, signature constants) of a map name."""
    try:
        node = proof.resolve(name)
    except ValueError:
        return None
    label, kind, project = proof.query('SELECT name,kind,project FROM decl WHERE id=?', node).fetchone()
    record = dict(name=label, kind=kind, project=bool(project), statement=None, source=None, constants=())
    if not project:
        return record
    signature = proof.query('SELECT signature FROM sources WHERE id=?', node).fetchone()
    try:
        text, source = proof.full_source(node)
    except ValueError:
        record['statement'] = signature[0] if signature else None
        return record
    record['statement'] = (signature[0] if kind in THEOREMS and not source.separator and signature and signature[0]
                           else source.signature)
    if kind in DEFINITIONS:
        record['source'] = text if len(text) <= SOURCE_LIMIT else (
            text[:SOURCE_LIMIT] + f'\n-- … {len(text) - SOURCE_LIMIT} more characters: use def {label}')
    try:
        record['constants'] = tuple(source.signature_names())
    except (OSError, ValueError, KeyError):
        record['constants'] = ()
    return record


def scope_names(proof, context):
    """Project declarations named in the skeleton context (`variable` binders, `open`s)."""
    opened = ['']
    for line in context.splitlines():
        found = re.match(r'\s*(?:open|namespace)\s+(.*?)(?:\s+in)?\s*$', line)
        if found:
            opened += [word for word in found[1].split() if re.fullmatch(IDENT, word)]
    names = []
    for token in dict.fromkeys(re.findall(IDENT, context)):
        if len(token) < 2:
            continue
        for prefix in opened:
            full = f'{prefix}.{token}' if prefix else token
            row = proof.query('SELECT name FROM decl WHERE name=? AND project=1', full).fetchone()
            if row:
                names.append(row[0])
                break
    return names


def dependencies(proof, theorem, plan, uses, entries, lookup, *, skel=None, existing_roles=None):
    """The structured dependency list and the definitions occurring in the statements.

    `uses` are the store records of the plan's existing units, `entries` the library entries
    (name → entry) of the plan and the editor, `lookup(names)` gives statements of names the
    project source cannot (Mathlib, Lean core) by #check in the skeleton's environment."""
    hidden = forbidden(theorem, skel)
    order = {}

    def add(name, destination, **extra):
        if not name or is_forbidden(name, hidden):
            return
        item = order.setdefault(name, dict(name=name, destination=destination))
        for key, value in extra.items():
            if value and key not in item:
                item[key] = value

    for child in plan.get('children', ()):
        add(child['name'], 'child_unit', human=human_fields(child))
    roles = {item['name']: item.get('role') for item in plan.get('existing', ())}
    roles.update(existing_roles or {})
    for unit in uses:
        name = unit['theorems'][0]
        add(name, 'existing_unit', unit=unit.get('id'),
            human=human_fields(unit | {'role': roles.get(name, '')}))
    for row in plan.get('rows', ()):
        add(row['name'], row['destination'])
    for name in plan.get('references', ()):
        entry = entries.get(name)
        add(name, DEST_OF_LIBRARY.get(entry['library'], 'reference') if entry else 'reference')
    for name, entry in entries.items():
        add(name, DEST_OF_LIBRARY.get(entry['library'], 'library'))

    records = {}
    for name in order:
        records[name] = declaration(proof, name)
    missing = [name for name, record in records.items() if record is None or record['statement'] is None]
    checked = lookup(missing) if missing else {}

    result = []
    rank = {key: index for index, key in enumerate(PRIORITY)}
    for name, item in sorted(order.items(), key=lambda pair: rank.get(pair[1]['destination'], len(rank))):
        record = records[name] or dict(name=name, kind=None, project=False, statement=None, source=None, constants=())
        entry = entries.get(name)
        out = dict(name=record['name'], destination=item['destination'],
                   kind=record['kind'] or ('mathlib' if item['destination'] == 'mathlib' else None),
                   lean_statement=record['statement'] or checked.get(name))
        if '@' in out['name']:
            out['note'] = ('private declaration (name@module): not nameable from another file; '
                           'restate or reprove what you need')
        elif item['destination'] in CITABLE_NOTE:
            out['note'] = CITABLE_NOTE[item['destination']]
        human = item.get('human') or {}
        if entry and (entry.get('text') or entry.get('human_name')):
            human = dict(human, library=library_human(entry))
        if human:
            out['human'] = human
        if record['source']:
            out['source'] = record['source']
        if out['lean_statement'] is None:
            out['lean_statement'] = 'UNAVAILABLE: no declaration of this name in the project environment'
        result.append(out)

    # Definitions in the target's statement, its scope and the dependency statements.
    listed = {item['name'] for item in result if item.get('source')}
    wanted = []
    target = declaration(proof, theorem)
    if target:
        wanted += list(target['constants'])
    if skel:
        wanted += scope_names(proof, skel.get('context', ''))
    for name in order:
        if records[name]:
            wanted += list(records[name]['constants'])
    definitions = []
    seen = set(listed)
    for name in dict.fromkeys(wanted):
        if name in seen or is_forbidden(name, hidden):
            continue
        seen.add(name)
        record = declaration(proof, name)
        if not record or not record['project'] or record['kind'] not in DEFINITIONS or not record['source']:
            continue
        if record['name'] in seen and record['name'] != name:
            continue
        seen.add(record['name'])
        item = dict(name=record['name'], kind=record['kind'], source=record['source'])
        entry = entries.get(record['name'])
        if entry and (entry.get('text') or entry.get('human_name')):
            item['human'] = library_human(entry)
        definitions.append(item)
    return result, definitions


# ---------------------------------------------------------------------------------------------
# Paper-cited inputs (LEAN_INPUTS=paper_cited, the default). The Lean prover gets the dependencies
# our written text cites, nothing taken from the original proof. Ported from the validated
# ablation filter (rh-work/ablation_tools/papercited.py; 10/10 units rebuilt by the same route):
#   - child_unit, existing_unit and definition_library entries are always kept (interface, notation);
#   - theorem_library, bookkeeping and shell entries are kept only if the paper or the correspondence
#     refers to them:
#       lean_name   the full Lean name occurs in the paper or the correspondence;
#       short_name  its last component (>= 6 characters, unique among the dependencies) occurs there;
#       app_label   the paper cites it by the label our own appendix gives it, e.g. (A16);
#       statement   >= 70% of the content words of its human statement occur in one paper paragraph
#                   (or one correspondence row);
#   - mathlib entries are dropped (the prover finds Mathlib names by search);
#   - any other destination is kept (flagged).
# Deterministic; every entry gets a reason in the audit. LEAN_INPUTS=all restores the earlier inputs
# (all direct dependencies plus the standard tools of the hidden proof) used for the reported runs.
# ---------------------------------------------------------------------------------------------
LEAN_INPUT_MODES = ('paper_cited', 'all')
CITED_ALWAYS = {'child_unit', 'existing_unit', 'definition_library'}
CITED_CHECKED = {'theorem_library', 'bookkeeping', 'shell'}
STATEMENT_OVERLAP = 0.7
SHORT_NAME_MIN = 6
STOP_WORDS = set('the a an of to in for and or is are be by with on at as that this it its from then if let we any all '
                 'each every there which such has have not no one two at most least than'.split())
APPENDIX_LABEL = re.compile(
    r'^\s*(?:\*\*)?\(?((?:A|F|L)\d+[a-z]?|Fact F\d+|Lemma [A-Z]?[\w.]+|Proposition [\w.]+)\)?')


def content_words(text):
    return [w for w in re.findall(r'[A-Za-zÀ-ÿ]{3,}', text.lower()) if w not in STOP_WORDS]


def lean_tokens(text):
    return set(re.findall(r"[A-Za-z_][\w.'₀-₉]*", text))


def appendix_labels(appendix):
    """Label our appendix gives each entry (from the start of its statement, e.g. "(A16) ..."): name -> label."""
    out = {}
    for entry in appendix or ():
        found = APPENDIX_LABEL.match(entry.get('statement') or '')
        if found and entry.get('name'):
            out.setdefault(entry['name'], found[1])
    return out


def paper_cited(dependencies, paper, correspondence=(), appendix=()):
    """(kept dependencies, audit): the dependencies the paper or the correspondence cites."""
    correspondence = list(correspondence or ())
    labels = appendix_labels(appendix)
    corr_text = json.dumps(correspondence, ensure_ascii=False)
    corr_tokens = lean_tokens(corr_text)
    tokens = lean_tokens(paper) | corr_tokens
    paragraphs = [p for p in re.split(r'\n\s*\n', paper) if p.strip()]
    paragraphs += [f"{row.get('human', '')} {row.get('lean', '')}" for row in correspondence if isinstance(row, dict)]
    paragraph_words = [set(content_words(p)) for p in paragraphs]
    shorts = {}
    for item in dependencies:
        shorts.setdefault(item['name'].split('.')[-1], []).append(item['name'])
    kept, audit = [], []
    for item in dependencies:
        destination, name = item.get('destination'), item['name']
        record = dict(name=name, destination=destination)
        if destination in CITED_ALWAYS:
            record.update(keep=True, reason=f'always kept ({destination})')
        elif destination == 'mathlib':
            record.update(keep=False, reason='mathlib: dropped')
        elif destination in CITED_CHECKED:
            short = name.split('.')[-1]
            human = item.get('human') or ''
            if isinstance(human, dict):
                human = ' '.join(str(value) for value in human.values())
            words = set(content_words(str(human)))
            best = (max((len(words & p) / len(words) for p in paragraph_words), default=0)
                    if len(words) >= 4 else 0)
            if name in tokens:
                record.update(keep=True, reason='lean_name in ' + ('correspondence' if name in corr_tokens else 'paper'))
            elif (len(short) >= SHORT_NAME_MIN and len(shorts[short]) == 1
                  and (short in tokens or any(t.endswith('.' + short) for t in tokens))):
                record.update(keep=True, reason='short_name match', flag=True)
            elif name in labels and re.search(
                    r'(?<![\w.])\(?' + re.escape(labels[name]) + r'\)?(?![\w.])', paper):
                record.update(keep=True, reason=f'cited in the paper by its appendix label {labels[name]}', flag=True)
            elif best >= STATEMENT_OVERLAP:
                record.update(keep=True, reason=f'statement overlap {best:.2f} with a paper paragraph', flag=True)
            else:
                record.update(keep=False, reason=f'not cited (best statement overlap {best:.2f})', human=str(human)[:200])
            record['overlap'] = round(best, 2)
        else:
            record.update(keep=True, reason=f'unknown destination {destination}: kept', flag=True)
        audit.append(record)
        if record['keep']:
            kept.append(item)
    counts = {}
    for record in audit:
        key = f"{record['destination']}/{'kept' if record['keep'] else 'dropped'}"
        counts[key] = counts.get(key, 0) + 1
    return kept, dict(mode='paper_cited', counts=counts, entries=audit)
