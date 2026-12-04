"""Deterministic assembler of the long paper from the unit papers (ASSEMBLE_TASK).

Inputs (all read-only):
  * the concept-unit tree: `units` of the tree store (default runs/TR2/store.sqlite);
  * the transcribed unit papers of runs TR1 (v2tr), TR2 and TR3 (second writer):
    units/<id>/state.json, editor output with `appendix` (transcription mode); for a unit that
    passed the Lean loop the closing editor output is used;
  * the write-back theorem library: table appendix_results of each run store (appendix proofs,
    levels, key flags), merged with the appendix arrays of the unit papers;
  * the Lib citation table lib_citations.md (rh-graph-notes/paper-compact/analysis, gh branch
    notes; a local copy is passed with --citations) and REFERENCES.md of the Lean project.

Outputs (paper/): long_paper.md, correspondence.md, ASSEMBLY_STATUS.
The output depends only on the inputs (no clock in the paper; sorted everywhere), so a rebuild
without input changes rewrites nothing.

Layout: every concept unit is one section; its sub-units are its subsections, nested without limit
(numbers 0, k, k.j, k.j.i, ... along the unit tree, pre-order). The root is the main theorem (chapter 0). A transcribed unit
appears as written (overview, then full proof); local labels of sub-units and appendix lemmas are
mapped to the global numbers. An untranscribed unit shows its core idea, marked [to be
transcribed]. Appendix: each New library entry once, grouped by topic (src/New/<Topic>/...).

usage:
  python3 py/assemble.py                 # assemble once
  python3 py/assemble.py watch           # re-assemble on input change; push paper/ to gh long-paper
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
# Paths come from the environment (config.env, PROCESS_RULES rule 5); defaults are relative to the repo.
# RH_ASM_RUNS: 'NAME=dir:NAME=dir' in priority order of the writer runs.
RUNS = [(name, Path(path)) for name, path in (item.split('=', 1) for item in os.environ.get(
    'RH_ASM_RUNS', f'TR1={BASE}/runs/TR1:TR2={BASE}/runs/TR2:TR3={BASE}/runs/TR3').split(':') if item)]
TREE_STORE = Path(os.environ.get('RH_ASM_TREE', BASE / 'runs' / 'TR2' / 'store.sqlite'))
PROJECT_REFERENCES = Path(os.environ.get('RH_ASM_REFERENCES', BASE / 'targets' / 'compact' / 'REFERENCES.md'))
CITATIONS = Path(os.environ.get('RH_ASM_CITATIONS', BASE / 'lean_stage' / 'lib_citations.md'))
OUT = Path(os.environ.get('RH_ASM_OUT', BASE / 'paper'))
LOG_DIR = Path(os.environ.get('RH_ASM_LOG_DIR', BASE / 'lean_stage'))
NOTES_PATH = 'rh-graph-notes/paper-compact/analysis/lib_citations.md'

LABEL = re.compile(
    r"^\s*\**\s*((?:Main\s+)?(?:Theorem|Lemma|Proposition|Corollary|Claim|Criterion|Fact|Definition)"
    r"(?:\s+(?:[A-Z]\.\d+(?:\.\d+)*|[A-Z]?\d+(?:\.\d+)*[a-z]?|[A-Z]\b))?[′']*)\s*\**")
STATEMENT_HEAD = re.compile(
    r"^\s*\**\s*(?:Main\s+)?(?:Theorem|Lemma|Proposition|Corollary|Claim|Criterion|Fact|Definition)"
    r"(?:\s+(?:[A-Z]\.\d+(?:\.\d+)*|[A-Z]?\d+(?:\.\d+)*[a-z]?|[A-Z]\b))?[′']*\s*\**\s*"
    r"(?:\(([^()]*(?:\([^()]*\)[^()]*)*)\))?\s*\**\s*[.:]\s*\**\s*")


def unit_key(uid):
    return [int(part) for part in uid[1:].split('.')]


def words(text):
    return len((text or '').split())


def lean_tokens(text):
    """Lean names in a correspondence/name field: 'A.b x y; C.d' -> ['A.b', 'C.d']."""
    names = []
    for piece in re.split(r'[;,]', text or ''):
        token = piece.strip().strip('`').split()
        if token:
            name = token[0].strip('`()')
            if name and not name[0].isdigit():
                names.append(name)
    return names


# ------------------------------------------------------------------ inputs

def read_db(path):
    return sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=60)


def load_tree(path):
    units, names = {}, {}
    with read_db(path) as db:
        for uid, parent, status, record in db.execute('SELECT id,parent,status,record FROM units'):
            record = json.loads(record)
            if record.get('merged_into') or record.get('withdrawn_by') or record.get('duplicate_of'):
                continue
            units[uid] = dict(id=uid, parent=parent, status=status, record=record)
        for name, uid in db.execute('SELECT name,unit FROM unit_names'):
            names[name] = uid
    for uid in list(units):  # drop units whose ancestor was dropped
        parent = units[uid]['parent']
        while parent is not None and parent in units:
            parent = units[parent]['parent']
        if parent is not None:
            del units[uid]
    for unit in units.values():
        for name in unit['record'].get('theorems') or []:
            names.setdefault(name, unit['id'])
    return units, {name: uid for name, uid in names.items() if uid in units}


def load_transcriptions(units):
    """{uid: dict(run, editor, scope, mtime)}: the latest transcription of each unit over the runs."""
    found = {}
    for run, root in RUNS:
        for uid in units:
            path = root / 'units' / uid / 'state.json'
            if not path.is_file():
                continue
            try:
                state = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            editor = None
            if state.get('stage') == 'done' and state.get('closing'):
                editor = state['closing'].get('confirmed', {}).get('editor')
            if editor is None:
                editor = (state.get('confirmed') or {}).get('editor')
            if not editor or 'appendix' not in editor or not (editor.get('paper') or '').strip():
                continue  # not a transcription-mode paper
            item = dict(run=run, editor=editor, scope=state.get('appendix_scope') or [],
                        mtime=path.stat().st_mtime, verified=state.get('outcome') == 'passed'
                        and state.get('stage') == 'done',
                        digest=hashlib.sha1(json.dumps(editor, sort_keys=True).encode()).hexdigest())
            old = found.get(uid)
            if old is None or (item['digest'] != old['digest'] and
                               (item['verified'], item['mtime']) > (old['verified'], old['mtime'])):
                found[uid] = item
    return found


def load_writeback():
    rows = []
    for run, root in RUNS:
        path = root / 'store.sqlite'
        if not path.is_file():
            continue
        try:
            with read_db(path) as db:
                rows += [dict(zip(('name', 'unit', 'level', 'key', 'statement', 'proof', 'reason', 'review',
                                   'time'), row)) | dict(run=run) for row in db.execute(
                    'SELECT name,unit,level,key,statement,proof,reason,review,time FROM appendix_results')]
        except sqlite3.OperationalError:
            continue  # store without the write-back table
    return rows


def parse_table(path):
    """Rows of every markdown table in a file as lists of cells (header and rules dropped)."""
    rows = []
    if not path or not Path(path).is_file():
        return rows
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if not line.startswith('|'):
            continue
        cells = [cell.strip() for cell in line.strip('|').split('|')]
        if all(set(cell) <= set('-: ') for cell in cells):
            continue
        rows.append(cells)
    return rows


def load_project_references():
    """REFERENCES.md: module (Lib/A/B) -> [citation]."""
    table = {}
    for cells in parse_table(PROJECT_REFERENCES):
        if len(cells) != 3 or cells[0] == 'citation':
            continue
        for module in re.findall(r'`([^`]+)`', cells[2]):
            table.setdefault(module.removesuffix('.lean'), []).append(cells[0])
    return table


def load_lib_citations(path):
    """lib_citations.md (notes branch): one row per Lib folder; the column 'REFERENCES.md citations'
    lists '; '-separated citations with their check state in parentheses. The column of citations
    found in source comments holds truncated fragments and is not used. -> {folder: [citation]}."""
    by_folder, header = {}, None
    for cells in parse_table(path):
        lowered = [cell.lower() for cell in cells]
        if lowered and lowered[0] == 'folder':
            header = lowered
            continue
        if header is None or len(cells) != len(header):
            continue
        column = next((i for i, name in enumerate(header) if name.startswith('references.md')), None)
        if column is None or cells[column].lower() in {'', 'none'}:
            continue
        for citation in re.split(r';\s+(?=[A-Z])', cells[column]):
            citation = re.sub(r'\s*\((compared|work found|place confirmed[^)]*|not compared[^)]*)\)\s*$', '',
                              citation.strip())
            if citation and not citation.endswith('…'):
                by_folder.setdefault(cells[0].strip('`'), []).append(citation)
    return by_folder


# ------------------------------------------------------------------ structure

def preorder(units):
    children = {}
    for unit in units.values():
        children.setdefault(unit['parent'], []).append(unit['id'])
    for value in children.values():
        value.sort(key=unit_key)
    order, stack = [], list(reversed(children.get(None, [])))
    while stack:
        uid = stack.pop()
        order.append(uid)
        stack.extend(reversed(children.get(uid, [])))
    return order, children


def tree_depth(units, uid):
    """Depth in the unit tree by parent links (a refine merge may move a unit up, so not by its id)."""
    depth = 0
    while units[uid]['parent'] in units:
        uid, depth = units[uid]['parent'], depth + 1
    return depth


def numbering(units, order):
    """Nested section numbers along the unit tree: root '0', its children 'k', theirs 'k.j', 'k.j.i', ...
    Every unit is one section; nesting is unbounded (pre-order, siblings numbered in order)."""
    number, count = {}, {}
    for uid in order:
        parent = units[uid]['parent']
        if parent not in units:
            number[uid] = '0'
            continue
        count[parent] = count.get(parent, 0) + 1
        number[uid] = str(count[parent]) if number[parent] == '0' else f'{number[parent]}.{count[parent]}'
    return number


def split_title(paper):
    """(title, body): a leading heading of the unit paper is its title."""
    lines = (paper or '').strip().splitlines()
    if lines and re.match(r'^#{1,6}\s', lines[0]):
        return re.sub(r'^#{1,6}\s+', '', lines[0]).strip(), '\n'.join(lines[1:]).strip()
    return None, (paper or '').strip()


def demote(body, level):
    """Shift the headings of a unit body so that its top heading level becomes `level`."""
    levels = [len(m.group(1)) for m in re.finditer(r'^(#{1,6})\s', body, re.M)]
    if not levels:
        return body
    shift = level - min(levels)

    def repl(match):
        new = len(match.group(1)) + shift
        return ('#' * new + ' ' + match.group(2)) if new <= 6 else f'**{match.group(2).strip()}**'
    return re.sub(r'^(#{1,6})\s+(.*)$', repl, body, flags=re.M)


def short(text, limit=90):
    text = ' '.join((text or '').split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(' ', 1)[0]
    return cut.rstrip(',;:') + ' …'


def statement_title(statement):
    match = STATEMENT_HEAD.match(statement or '')
    return match.group(1).strip() if match and match.group(1) else None


def strip_statement_head(statement):
    match = STATEMENT_HEAD.match(statement or '')
    return statement[match.end():].strip() if match else (statement or '').strip()


def local_label(human):
    match = LABEL.match(human or '')
    if not match:
        return None
    label = match.group(1).strip()
    return label if re.search(r'\s', label) else None  # bare 'Theorem' is not a label


def resolve(name, table):
    if name in table:
        return table[name]
    hits = {value for key, value in table.items() if key.endswith('.' + name) or name.endswith('.' + key)}
    return hits.pop() if len(hits) == 1 else None


def topic_of(source_file):
    parts = (source_file or '').removesuffix('.lean').split('/')
    if len(parts) >= 3 and parts[0] == 'New':
        return parts[1]
    return parts[1] if len(parts) == 2 and parts[0] == 'New' else 'Other'


def humanize(name):
    return re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', name)


# ------------------------------------------------------------------ assembly

def assemble(citations_path=CITATIONS):
    units, unit_names = load_tree(TREE_STORE)
    order, children = preorder(units)
    number = numbering(units, order)
    found = load_transcriptions(units)
    writeback = load_writeback()
    project_refs = load_project_references()
    lib_refs = load_lib_citations(citations_path)
    position = {uid: index for index, uid in enumerate(order)}

    # appendix entries: candidates per name from the unit papers and the write-back table
    scope_info, candidates, used_in = {}, {}, {}
    for uid in order:
        item = found.get(uid)
        if not item:
            continue
        for scope in item['scope']:
            scope_info.setdefault(scope['name'], scope)
        for entry in item['editor'].get('appendix') or []:
            used_in.setdefault(entry['name'], []).append(uid)
            if entry.get('level', 0) >= 1:
                candidates.setdefault(entry['name'], []).append(dict(
                    entry, unit=uid, review='unreviewed', source=item['run'], time=item['mtime']))
    for row in writeback:
        if row['level'] >= 1 and row['unit'] in units:
            candidates.setdefault(row['name'], []).append(dict(row, source=row['run'] + ' write-back', time=0))

    def pick(rows):  # reviewed first, then a written proof, then the earliest unit in paper order
        return sorted(rows, key=lambda r: (r.get('review') != 'reviewed', not (r.get('proof') or '').strip(),
                                           position.get(r['unit'], 1e9), r['source']))[0]
    appendix = {}
    for name, rows in candidates.items():
        if scope_info.get(name, {}).get('kind') == 'literature':
            continue  # Lib entries are cited, never proved
        chosen = pick(rows)
        appendix[name] = dict(chosen, levels=sorted({r['level'] for r in rows}),
                              provers=sorted({r['unit'] for r in rows if (r.get('proof') or '').strip()},
                                             key=unit_key),
                              file=scope_info.get(name, {}).get('source_file'))
    first_use = {name: min(position[u] for u in used_in.get(name, [appendix[name]['unit']])) for name in appendix}
    topics = {}
    for name in appendix:
        topics.setdefault(topic_of(appendix[name]['file']), []).append(name)
    topic_order = sorted(topics, key=lambda t: (min(first_use[n] for n in topics[t]), t))
    appendix_number, counter = {}, 0
    for topic in topic_order:
        topics[topic].sort(key=lambda n: (first_use[n], n))
        for name in topics[topic]:
            counter += 1
            appendix_number[name] = f'A.{counter}'

    # references
    references, ref_index = [], {}

    def ref(citation):
        citation = ' '.join(citation.split())
        if citation not in ref_index:
            references.append(citation)
            ref_index[citation] = None
        return citation

    def literature_citations(name, scope):
        out = []
        folder = (scope.get('source_file') or '').rsplit('/', 1)[0]
        while folder and folder not in lib_refs and '/' in folder:
            folder = folder.rsplit('/', 1)[0]
        out += lib_refs.get(folder, [])
        out += scope.get('citations') or []
        if scope.get('source_file'):
            out += project_refs.get(scope['source_file'].removesuffix('.lean'), [])
        return list(dict.fromkeys(re.sub(r'\s*\((compared|work found|place confirmed|not compared)[^)]*\)$', '', c)
                                  for c in out))

    # titles
    titles = {}
    for uid in order:
        item = found.get(uid)
        if item:
            title, _ = split_title(item['editor']['paper'])
            if title:
                title = re.sub(r'^(?:§\s*)?\d+(?:\.\d+)*\.?\s+', '', title)
                titles[uid] = re.sub(r'^(?:Main\s+)?(?:Theorem|Proposition|Lemma)(?:\s+[A-Z0-9.]+)?\s*[:.—–-]\s*', '', title)
    for uid in order:  # parent's correspondence label, e.g. 'Theorem 1 (seesaw identity)'
        item = found.get(units[uid]['parent']) if units[uid]['parent'] else None
        if uid in titles or not item:
            continue
        for row in item['editor'].get('correspondence') or []:
            if any(resolve(n, unit_names) == uid for n in lean_tokens(row.get('lean'))):
                paren = re.search(r'\(([^()]+)\)', row.get('human') or '')
                if paren:
                    titles[uid] = paren.group(1).strip()
                    break
    for uid in order:
        titles.setdefault(uid, short(units[uid]['record'].get('statement'), 80))
    titles = {uid: short(title[:1].upper() + title[1:], 90) for uid, title in titles.items()}

    def kind_word(uid):
        return 'Main Theorem' if uid == order[0] else 'Theorem'

    def link(uid):
        return f'[{kind_word(uid)} {number[uid]}](#{anchor(uid)})'

    def unit_maps(uid):
        """Local labels of a unit paper -> global references. `mapping`: labels such as 'Theorem B'
        (annotated at first use); `renumber`: the writer's appendix labels A.i (editor order) -> the
        global appendix number, or L.<section>.<k> for a literature entry stated in the section."""
        editor = found[uid]['editor']
        mapping, renumber, literature, cited = {}, {}, [], []
        for row in editor.get('correspondence') or []:
            label = local_label(row.get('human'))
            if not label or re.search(r'\bA\.\d', label):
                continue
            for name in lean_tokens(row.get('lean')):
                target = resolve(name, unit_names)
                if target and target != uid:
                    mapping.setdefault(label, link(target))
                    break
                if name in appendix_number:
                    mapping.setdefault(label, f'[Lemma {appendix_number[name]}](#{anchor(name)})')
                    break
        k = 0
        for index, entry in enumerate(editor.get('appendix') or [], 1):
            label = local_label(entry.get('statement'))
            if label and re.search(r'\bA\.\d', label):
                label = None
            scope = scope_info.get(entry['name'], {})
            if entry['name'] in appendix_number:
                renumber[f'A.{index}'] = appendix_number[entry['name']]
                if label:
                    mapping.setdefault(label, f'[Lemma {appendix_number[entry["name"]]}](#{anchor(entry["name"])})')
                continue
            k += 1
            local = f'L.{number[uid]}.{k}'
            renumber[f'A.{index}'] = local
            cites = literature_citations(entry['name'], scope)
            for c in cites:
                ref(c)
            (literature if entry.get('key') else cited).append((f'{label} = {local}' if label else local, entry, cites))
        return mapping, renumber, literature, cited

    def localize(text, mapping, renumber, annotate=True):
        if renumber:
            text = re.sub(r'(?<![\w.])A\.(\d+)(?![\w.]?\d)',
                          lambda m: renumber.get(m.group(0), m.group(0)), text)
        if annotate:
            for label, target in sorted(mapping.items()):
                pattern = re.compile(r'(?<![\w.])' + re.escape(label) + r'(?![\w′\'])')
                text = pattern.sub(lambda m: f'{m.group(0)} [→ {target}]', text, count=1)
        return text

    maps = {uid: unit_maps(uid) for uid in order if uid in found}

    lines = ['# The proof of the Riemann Hypothesis: long paper (assembled)', '',
             '*Assembled automatically by `py/assemble.py` from the transcribed unit papers; do not edit by hand. '
             'Every concept unit is one section and its sub-units are its subsections, so the section numbers '
             'follow the concept-unit tree to any depth. Units not yet transcribed show their core idea, marked [to be '
             'transcribed]. Appendix lemmas (A.n) are the project\'s own library entries, each proved once.*', '']

    # table of contents
    lines += ['## Contents', '']
    for uid in order:
        depth = tree_depth(units, uid)
        mark = '' if uid in found else (' (known result)' if units[uid]['status'] == 'claimed_known'
                                        else ' [to be transcribed]')
        indent = '  ' * max(depth - 1, 0)
        lines.append(f'{indent}- [{number[uid]}. {titles[uid]}](#{anchor(uid)}){mark}')
    lines += ['- [Appendix](#appendix)', '- [References](#references)', '']

    corr_units = []
    for uid in order:
        unit, record = units[uid], units[uid]['record']
        depth = tree_depth(units, uid)
        item = found.get(uid)
        # One section per unit; the heading level follows the depth (markdown has six levels: deeper
        # sections keep a level-6 heading, their number still shows the nesting).
        level = min(2 + max(depth - 1, 0), 6)
        head = f'{"#" * level} {number[uid]}. {titles[uid]}'
        body_level = 7  # unit-internal headings become bold lines, so headings are the nested sections only
        lines += [f'<a id="{anchor(uid)}"></a>', '', head, '']
        editor = item['editor'] if item else {}
        statement = editor.get('precise_statement') or record.get('precise_statement') or record.get('statement')
        lines += [f'**{kind_word(uid)} {number[uid]}.** {statement}', '']
        lean = sorted({n for n, u in unit_names.items() if u == uid})
        labels, literature, cited = [], [], []
        if item:
            title, body = split_title(editor['paper'])
            mapping, renumber, literature, cited = maps[uid]
            labels = sorted(mapping.items(), key=lambda kv: kv[0])
            annotated = localize(body, mapping, renumber)
            if labels:
                lines += ['*Labels in this section:* ' + '; '.join(
                    f'{label} = {target}' for label, target in labels) + '.', '']
            if literature:
                lines += ['*Key literature results used here.*', '']
                for label, entry, cites in literature:
                    source = entry.get('reason') or '; '.join(cites)
                    lines += [f'> **{label} (literature).** {strip_statement_head(entry["statement"])} '
                              f'— {source}', '']
            lines += [demote(annotated, body_level), '']
            if cited:
                lines += ['*Further results cited from the literature:* ' + ' '.join(
                    f'{label + ": " if label else ""}{short(strip_statement_head(entry["statement"]), 140)} '
                    f'({entry.get("reason") or "; ".join(cites)}).' for label, entry, cites in cited), '']
            used_new = [e['name'] for e in editor.get('appendix') or [] if e['name'] in appendix_number]
            if used_new:
                lines += ['*Appendix lemmas used:* ' + ', '.join(
                    f'[{appendix_number[n]}](#{anchor(n)}) `{n}`' for n in sorted(
                        used_new, key=lambda n: int(appendix_number[n][2:]))) + '.', '']
            status = f'transcribed ({item["run"]}' + (', Lean-verified)' if item['verified'] else ')')
        elif unit['status'] == 'claimed_known':
            claim = record.get('known_claim') or {}
            citation = claim.get('citation') if isinstance(claim, dict) else str(claim)
            if citation:
                ref(citation)
            lines += [f'*Known result.* {citation or ""}', '']
            if record.get('core_idea'):
                lines += [f'*Idea.* {record["core_idea"]}', '']
            status = 'known result (cited)'
        else:
            lines += [f'*Idea.* {record.get("core_idea") or ""} **[to be transcribed]**', '']
            status = 'core idea only [to be transcribed]'
        subs = children.get(uid, [])
        if subs:
            lines += ['*Sub-results:* ' + ', '.join(link(s) for s in subs) + '.', '']
        corr_units.append((uid, status, lean, labels, item))

    # appendix
    lines += ['<a id="appendix"></a>', '', '## Appendix', '',
              '*Each lemma below is a library entry whose Lean code is the project\'s own (src/New) and that is '
              'not a concept unit. It is proved once, here; the sections cite it by number. Level 1: routine; '
              'level 2: needs an idea the statement does not suggest.*', '']
    for topic in topic_order:
        lines += [f'### {humanize(topic)}', '']
        for name in topics[topic]:
            entry = appendix[name]
            title = statement_title(entry['statement'])
            lines += [f'<a id="{anchor(name)}"></a>', '',
                      f'**Lemma {appendix_number[name]}**' + (f' ({title})' if title else '') +
                      f'. {localize(strip_statement_head(entry["statement"]), *maps[entry["unit"]][:2], annotate=False) if entry["unit"] in maps else strip_statement_head(entry["statement"])}', '']
            proof = (entry.get('proof') or '').strip()
            if entry['unit'] in maps:
                proof = localize(proof, *maps[entry['unit']][:2])
            lines += [f'*Proof.* {proof}' if proof else '*Proof.* [to be transcribed]', '']
            users = sorted(set(used_in.get(name, [])), key=unit_key)
            lines += [f'*Level {entry["level"]}: {entry.get("reason") or ""}. Lean: `{name}`. Used in: ' +
                      ', '.join(link(u) for u in users) + '.*', '']

    lines += ['<a id="references"></a>', '', '## References', '']
    lines += [f'{index}. {citation}' for index, citation in enumerate(sorted(references, key=str.casefold), 1)]
    paper = '\n'.join(lines).rstrip() + '\n'

    # correspondence
    corr = ['# Correspondence: numbered result ↔ concept unit ↔ Lean names', '',
            '*Generated by `py/assemble.py` with long_paper.md.*', '',
            '## Results', '', '| result | unit | title | status | Lean theorem(s) | local labels |', '|---|---|---|---|---|---|']
    for uid, status, lean, labels, item in corr_units:
        corr.append(f'| {kind_word(uid)} {number[uid]} | {uid} | {cell(titles[uid])} | {status} | '
                    f'{", ".join(f"`{n}`" for n in lean)} | {cell("; ".join(f"{l} → {t}" for l, t in labels))} |')
    corr += ['', '## Appendix lemmas', '', '| lemma | Lean name | level(s) | proof from | source file | used in |',
             '|---|---|---|---|---|---|']
    for topic in topic_order:
        for name in topics[topic]:
            entry = appendix[name]
            corr.append(f'| {appendix_number[name]} | `{name}` | {"/".join(map(str, entry["levels"]))} | '
                        f'{entry["unit"]} ({entry["source"]}) | {entry["file"] or ""} | '
                        f'{", ".join(f"{number[u]} ({u})" for u in sorted(set(used_in.get(name, [])), key=unit_key))} |')
    corr += ['', '## Notation and definitions per unit (from the unit papers)', '']
    for uid, status, lean, labels, item in corr_units:
        rows = (item['editor'].get('correspondence') or []) if item else []
        if rows:
            corr += [f'### {kind_word(uid)} {number[uid]} ({uid})', '', '| paper | Lean |', '|---|---|']
            corr += [f'| {cell(r.get("human"))} | `{cell(r.get("lean"))}` |' for r in rows]
            corr.append('')
    correspondence = '\n'.join(corr).rstrip() + '\n'

    total = [uid for uid in order if units[uid]['status'] != 'claimed_known']
    done = [uid for uid in total if uid in found]
    by_run = {}
    for uid in done:
        by_run[found[uid]['run']] = by_run.get(found[uid]['run'], 0) + 1
    paper_words = sum(words(found[uid]['editor']['paper']) for uid in done)
    appendix_words = sum(words(e['statement']) + words(e.get('proof')) for e in appendix.values())
    stats = dict(transcribed=len(done), total=len(total), known=len(order) - len(total),
                 by_run=dict(sorted(by_run.items())), verified=sum(found[u]['verified'] for u in done),
                 unit_paper_words=paper_words, appendix_entries=len(appendix),
                 appendix_level2=sum(e['level'] == 2 for e in appendix.values()), appendix_words=appendix_words,
                 long_paper_words=words(paper), references=len(references),
                 missing=[uid for uid in total if uid not in found])
    return paper, correspondence, stats


def anchor(key):
    return 'u-' + key.replace('.', '-') if re.fullmatch(r'U[\d.]+', key) else 'a-' + re.sub(r'[^\w-]', '-', key)


def cell(text):
    return ' '.join((text or '').split()).replace('|', '\\|')


def write_if_changed(path, text):
    if path.is_file() and path.read_text() == text:
        return False
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(text)
    tmp.replace(path)
    return True


def build(citations_path=CITATIONS, out=OUT):
    out.mkdir(exist_ok=True)
    paper, correspondence, stats = assemble(citations_path)
    changed = write_if_changed(out / 'long_paper.md', paper)
    changed |= write_if_changed(out / 'correspondence.md', correspondence)
    by_run = ' '.join(f'{k}={v}' for k, v in stats['by_run'].items())
    status = (f'units transcribed {stats["transcribed"]}/{stats["total"]} ({by_run}; Lean-verified '
              f'{stats["verified"]}) + {stats["known"]} known results | words: long paper {stats["long_paper_words"]}, '
              f'unit papers {stats["unit_paper_words"]}, appendix {stats["appendix_words"]} | appendix entries '
              f'{stats["appendix_entries"]} (level 2: {stats["appendix_level2"]}) | references {stats["references"]}\n')
    detail = status + 'not yet transcribed: ' + ' '.join(stats['missing']) + '\n'
    if changed or not (out / 'ASSEMBLY_STATUS').is_file() or \
            not (out / 'ASSEMBLY_STATUS').read_text().startswith(status.split(' | ')[0]):
        (out / 'ASSEMBLY_STATUS').write_text(datetime.now().strftime('%m-%d %H:%M ') + detail)
    return changed, stats


# ------------------------------------------------------------------ watcher

def git(*args, timeout=600, env=None):
    return subprocess.run(['git', '-C', str(BASE), *args], capture_output=True, text=True, timeout=timeout,
                          env=env)


def refresh_citations(log):
    """Fetch the notes branch into a separate scratch repository (shallow, blobs on demand: the
    shared repository is never made shallow) and copy lib_citations.md; keep the old copy on failure."""
    cache = LOG_DIR / 'notes_cache'
    try:
        if not (cache / '.git').is_dir():
            cache.mkdir(parents=True, exist_ok=True)
            subprocess.run(['git', 'init', '-q', str(cache)], check=True)
            url = git('remote', 'get-url', 'gh').stdout.strip()
            subprocess.run(['git', '-C', str(cache), 'remote', 'add', 'gh', url], check=True)
        result = subprocess.run(['git', '-C', str(cache), 'fetch', '-q', '--depth', '1', '--filter=blob:none',
                                 'gh', 'notes'], capture_output=True, text=True, timeout=900)
        if result.returncode:
            log(f'citations fetch failed: {result.stderr.strip()[-200:]}')
            return False
        show = subprocess.run(['git', '-C', str(cache), 'show', f'FETCH_HEAD:{NOTES_PATH}'],
                              capture_output=True, text=True, timeout=900)
        if show.returncode:
            log(f'citations: {NOTES_PATH} not on notes: {show.stderr.strip()[-200:]}')
            return False
        if write_if_changed(CITATIONS, show.stdout):
            log('citations table updated')
        return True
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        log(f'citations fetch failed: {error}')
        return False


def push_paper(out, log):
    """Commit paper/ (only) onto branch long-paper with a private index, then push it to gh."""
    env = dict(os.environ, GIT_INDEX_FILE=str(BASE / '.git-asm-index'))
    for role in ('AUTHOR', 'COMMITTER'):  # the repo's automation identity, without touching git config
        env.setdefault(f'GIT_{role}_NAME', 'rh-v2')
        env.setdefault(f'GIT_{role}_EMAIL', 'rh-v2@localhost')
    try:
        git_dir = git('rev-parse', '--git-dir').stdout.strip()
        env['GIT_INDEX_FILE'] = str(Path(BASE, git_dir) / 'asm-index') if not os.path.isabs(git_dir) \
            else str(Path(git_dir) / 'asm-index')
        parent = git('rev-parse', '--verify', '-q', 'refs/heads/long-paper').stdout.strip()
        git('read-tree', '--empty', env=env)
        blobs = []
        for path in sorted(out.iterdir()):
            if path.is_file() and not path.name.endswith('.tmp') and not path.name.startswith('.'):
                sha = git('hash-object', '-w', str(path)).stdout.strip()
                blobs.append(f'100644,{sha},paper/{path.name}')
        for blob in blobs:
            git('update-index', '--add', '--cacheinfo', blob, env=env)
        tree = git('write-tree', env=env).stdout.strip()
        if parent and git('rev-parse', f'{parent}^{{tree}}').stdout.strip() == tree:
            commit = parent
        else:
            message = 'long paper: assembled ' + datetime.now().strftime('%Y-%m-%d %H:%M') + \
                '\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>\n'
            commit = git('commit-tree', tree, *(['-p', parent] if parent else []), '-m', message, env=env).stdout.strip()
            git('update-ref', 'refs/heads/long-paper', commit)
        remote = git('ls-remote', 'gh', 'refs/heads/long-paper', timeout=300)
        if remote.returncode == 0 and remote.stdout.split()[:1] == [commit]:
            return True
        result = git('push', 'gh', 'refs/heads/long-paper:refs/heads/long-paper', timeout=600)
        if result.returncode:
            log(f'push failed (retry later): {result.stderr.strip()[-300:]}')
            return False
        log(f'pushed long-paper {commit[:8]}')
        return True
    except subprocess.TimeoutExpired:
        log('push timed out (retry later)')
        return False


def fingerprint():
    parts = []
    for run, root in RUNS:
        for path in sorted((root / 'units').glob('*/state.json')):
            stat = path.stat()
            parts.append(f'{path}:{stat.st_mtime_ns}:{stat.st_size}')
    for path in (CITATIONS, PROJECT_REFERENCES, Path(__file__)):
        if path.is_file():
            parts.append(f'{path}:{path.stat().st_mtime_ns}')
    return hashlib.sha1('\n'.join(parts).encode()).hexdigest()


def watch(args):
    log_path = LOG_DIR / 'ASSEMBLE_WATCH.log'

    def log(message):
        with open(log_path, 'a') as handle:
            handle.write(datetime.now().strftime('%m-%d %H:%M:%S ') + message + '\n')
    (LOG_DIR / 'assemble_watch.pid').write_text(str(os.getpid()))
    log(f'watcher start pid={os.getpid()} interval={args.interval}s push_every={args.push_every}s')
    last_print, last_push_try, last_cite, pushed_digest, failures = None, 0, 0, None, 0
    while True:
        now = time.time()
        if now - last_cite > args.citations_every:
            last_cite = now
            refresh_citations(log)
        try:
            current = fingerprint()
            if current != last_print:
                changed, stats = build()
                last_print = current
                if changed:
                    log(f'assembled: {stats["transcribed"]}/{stats["total"]} transcribed, '
                        f'{stats["long_paper_words"]} words, {stats["appendix_entries"]} appendix entries')
        except Exception as error:  # a unit file written mid-read etc.: retry next tick
            log(f'assemble error: {type(error).__name__}: {error}')
        digest = hashlib.sha1(b''.join(p.read_bytes() for p in sorted(OUT.glob('*')) if p.is_file()
                                       and p.name != 'ASSEMBLY_STATUS')).hexdigest()
        due = now - last_push_try > (args.push_every if failures == 0 else args.retry_every)
        if digest != pushed_digest and due:
            last_push_try = now
            if push_paper(OUT, log):
                pushed_digest, failures = digest, 0
            else:
                failures += 1
        time.sleep(args.interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('mode', nargs='?', default='once', choices=['once', 'watch', 'push'])
    parser.add_argument('--citations', type=Path, default=CITATIONS)
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--interval', type=int, default=60)
    parser.add_argument('--push-every', type=int, default=1800)
    parser.add_argument('--retry-every', type=int, default=600)
    parser.add_argument('--citations-every', type=int, default=6 * 3600)
    args = parser.parse_args()
    if args.mode == 'watch':
        watch(args)
    elif args.mode == 'push':
        print(push_paper(args.out, print))
    else:
        changed, stats = build(args.citations, args.out)
        print(json.dumps(dict(changed=changed, **{k: v for k, v in stats.items() if k != 'missing'}), indent=1))


if __name__ == '__main__':
    sys.exit(main())
