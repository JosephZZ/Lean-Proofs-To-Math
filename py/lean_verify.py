"""Construct and check Lean reconstructions in the project's locked environment."""
import json
import os
from pathlib import PurePosixPath
import re
import subprocess

from coverage import reachable, wrappers
import lean_patch
import lean_repl
from lean_syntax import IDENT, mask
from nav import DEFINITIONS
from source import PROJECT, lean_name, source_lines

# Same auxiliary suffix and private name rules used by convert_v2.
PRIVATE = re.compile(r'^_private\.(.+?)\.0\.(.*)$')
AUX = re.compile(r'\.(?:_proof_\d+|match_\d+|_sunfold|_unfold|eq_\d+|eq_def|_eq_\d+|proof_\d+|_cstage\d+|_closed_\d+|_spec_\d+|_lambda_\d+|_rarg|brecOn|below|binductionOn|casesOn|recOn|noConfusion(?:Type)?|ibelow|_auxLemma\.\d+|_simp_\d+|_aux_\d+|mk\.injEq|injEq|inj|sizeOf_spec|_sizeOf_\d+|_sizeOf_inst)(?:\..*)?$')
STANDARD = {'propext', 'Classical.choice', 'Quot.sound'}


def canonical(proof, name):
    private = PRIVATE.fullmatch(name)
    if not private:
        return AUX.sub('', name)
    module, spelling = private.groups()
    base = AUX.sub('', spelling)
    key = f'{base}@{module}'
    if proof.query('SELECT 1 FROM decl WHERE name=?', key).fetchone():
        return key
    return base


def project_roots(proof):
    return {PurePosixPath(file).parts[0].removesuffix('.lean')
            for file, in proof.query('SELECT DISTINCT file FROM decl WHERE project=1 AND file IS NOT NULL')}


def structure_projection(proof, name):
    """A field or parent projection that Lean generates with a structure or class.

    The map indexes Prop-valued projections (e.g. `DVR.toIsDomain`) as theorems. They
    carry no proof of their own: they read a field of the structure's definition, and
    instance resolution inserts parent projections without the prover naming them. They
    share the structure's declaration location."""
    if proof.query("SELECT 1 FROM decl WHERE name=? AND kind='ctor'", name).fetchone():
        return True  # constructors of an inductive type are part of its definition
    parent = name.rpartition('.')[0]
    return bool(parent) and proof.query(
        "SELECT 1 FROM decl s JOIN decl t ON t.name=? WHERE s.name=? AND s.kind='ind' "
        "AND t.kind='thm' AND s.file=t.file AND s.line=t.line", name, parent).fetchone() is not None


def admissible(proof, theorem, used, names, *, shells=(), units=()):
    root = proof.resolve(theorem)
    nodes = {}
    for name in used | names:
        row = proof.query('SELECT id,kind FROM decl WHERE name=?', name).fetchone()
        if row and (name in used or row[1] in DEFINITIONS or structure_projection(proof, name)):
            nodes[name] = row[0]
    allowed = reachable(proof, [root], nodes.values()) - {root}
    unit_nodes = {proof.resolve(name) for name in units}
    # A unit's own theorem stays usable even when it sits above another unit (one child of the target
    # depending on another child); only the layers between the target and its units are blocked.
    blocked = wrappers(proof, list(unit_nodes), allowed) - unit_nodes
    return {name for name, node in nodes.items() if node in allowed - blocked and name not in shells}


# Name components that Lean, the equation compiler, `simp` and `structure` generate under the
# declaration they belong to: `foo._simp_1`, `foo._proof_1_6`, `foo.match_1.eq_1`, `S.mk.injEq`.
GENERATED = re.compile(
    r'(?:_proof_\d+|proof_\d+|_simp_\d+|_auxLemma|_aux_\d+|match_\d+|eq_\d+|eq_def|_eq_\d+|injEq|inj|'
    r'sizeOf_spec|_sizeOf_\d+|_sizeOf_inst|_sunfold|_unfold|_cstage\d+|_closed_\d+|_spec_\d+|_lambda_\d+|'
    r'_rarg|brecOn|below|binductionOn|casesOn|recOn|noConfusion(?:Type)?|ibelow|splitter|congr_simp|_auto_\d+)(?:_\d+)*')


def forbidden_names(theorem, skel):
    """The target, its reconstruction and its own helpers (names under the target's)."""
    base = theorem.split('@')[0]
    return {theorem, base, skel.get('original', base), skel.get('reconstructed_name', base + '_rec')}


def is_target_helper(name, names):
    name = (name or '').split('@')[0].removeprefix('_root_.')
    if name.startswith('_private.'):
        name = re.sub(r'^_private\.(?:[^.]+\.)*?0\.', '', name)
    return any(name == item or name.startswith(item + '.') or name == item + '_rec'
               for item in {n.split('@')[0] for n in names})


def generated_owner(name, owners):
    """The declaration a generated auxiliary belongs to: the shortest declared prefix after which
    every name component is a generated one (`foo.match_1.eq_1` → `foo`). None if not generated."""
    for prefix, module in sorted(owners.get(name, ()), key=lambda item: len(item[0])):
        rest = name[len(prefix) + 1:].split('.')
        if rest and all(GENERATED.fullmatch(part) for part in rest):
            return prefix, module
    return None


def attribute_owner(proof, key):
    """`@[simps]`/`@[ext]` lemmas: the map indexes them as non-project declarations at the
    location of the declaration that generated them (`pointChar_apply` at `pointChar`)."""
    row = proof.query('SELECT project,file,line FROM decl WHERE name=?', key).fetchone()
    if not row or row[0] or not row[1] or not row[2]:
        return None
    for other, in proof.query('SELECT name FROM decl WHERE file=? AND line=? AND name<>? '
                              'ORDER BY length(name) DESC', row[1], row[2], key):
        if key.startswith(other + '_') or key.startswith(other + '.'):
            return other
    return None


def whitelist(proof, theorem, used, project, roots, *, given=(), owners=None, fields=None, types=None,
              shells=(), units=(), hidden=()):
    """Classify the project declarations a reconstruction uses.

    Returns `forbidden` (name → reason) and `plan_gaps` ([{name, statement}]):
    (a) allowed: the plan's names in the target's dependency closure (`admissible`), constants of
        the target's statement and instances (`given`), fields and constructors of a structure that
        is allowed or appears in an allowed statement, any project constant appearing in an allowed
        statement, and generated auxiliaries (`._simp_N`, `.eq_N`, `._proof_N`, `.match_N`,
        `.injEq`, `@[simps]` lemmas) of an allowed declaration or of a Mathlib/core one;
    (b) plan gap: any other project declaration from which the target is not reachable in the map;
    (c) forbidden: the target, its own helpers (names under it, private declarations of its
        dependency closure, shells, its layers above the plan's units), anything from which the
        target is reachable, and project declarations missing from the map."""
    if not project:
        return dict(forbidden={}, plan_gaps=[])
    owners, fields, types = owners or {}, fields or {}, types or {}
    root = proof.resolve(theorem)
    node_of = {}

    def node(key):
        if key not in node_of:
            row = proof.query('SELECT id FROM decl WHERE name=?', key).fetchone()
            node_of[key] = row[0] if row else None
        return node_of[key]

    # Resolve each used name to the declaration it stands for: a generated auxiliary to its owner,
    # a field or constructor to its structure. key None: an auxiliary of a Mathlib/core declaration.
    owner_of = {}
    for name in project:
        current, key = name, canonical(proof, name)
        for _ in range(8):
            found = generated_owner(current, owners)
            if found:
                current, module = found
                if module.split('.')[0] not in roots:
                    key = None  # e.g. `sub_eq_zero._simp_1`, emitted in a project module
                    break
            elif current in fields:
                current = fields[current]
            elif node(canonical(proof, current)) is not None and (
                    other := attribute_owner(proof, canonical(proof, current))):
                current = other
            else:
                break
            key = canonical(proof, current)
        owner_of[name] = (current, key)
    raw = {canonical(proof, name) for name in project} | set(project)
    keys = raw | {key for _, key in owner_of.values() if key}
    allowed = admissible(proof, theorem, used, {key for key in keys if node(key) is not None},
                         shells=shells, units=units)
    candidates = {node(key) for key in keys if node(key) is not None}
    above = reachable(proof, [root], candidates, reverse=True)  # the target is reachable from these
    closure = reachable(proof, [root], candidates)
    unit_nodes = [node(name) for name in units if node(name) is not None]
    layers = wrappers(proof, unit_nodes, closure - {node(key) for key in allowed}) if unit_nodes else set()

    def forbidden(name, current, key):
        identity = node(key)
        if identity == root or key == theorem or any(is_target_helper(item, hidden) for item in (name, current)):
            return 'the target'
        if key in shells or current in shells:
            return "the target's shell"
        if identity is None:
            return 'not in the dependency map'
        if identity in above:
            return 'depends on the target'
        if identity in layers:
            return "the target's own layer above its units"
        if (PRIVATE.fullmatch(current) or '@' in key) and identity in closure:
            return "the target's private helper"
        return None

    status = {}
    for name in project:
        current, key = owner_of[name]
        if name not in given and {node(name), node(canonical(proof, name))} & (above | {root}):
            status[name] = 'forbidden'  # whatever its name looks like
        # What the plan names stays allowed exactly as before.
        elif name in given or current in given or key is None or canonical(proof, name) in allowed or key in allowed:
            status[name] = 'allowed'
        else:
            status[name] = 'forbidden' if forbidden(name, current, key) else None
    while True:
        statements = set(given) | {constant for name, state in status.items() if state == 'allowed'
                                   for constant in types.get(name, ())}
        free = statements | {canonical(proof, constant) for constant in statements}
        added = [name for name, state in status.items() if state is None
                 and (name in free or owner_of[name][0] in free or owner_of[name][1] in free)]
        if not added:
            break
        status.update(dict.fromkeys(added, 'allowed'))
    refused, gaps = {}, set()
    for name in project:
        current, key = owner_of[name]
        if status[name] == 'forbidden':
            own = {node(name), node(canonical(proof, name))}
            refused[name] = ('the target' if root in own else 'depends on the target' if own & above
                             else forbidden(name, current, key))
        elif status[name] is None:
            gaps.add(key)
    # A constant of a gap's own statement (a definition it is stated with) is part of that gap.
    covered = {canonical(proof, constant) for name in project if status[name] is None
               for constant in types.get(name, ()) if canonical(proof, constant) != owner_of[name][1]}
    gaps -= covered
    plan_gaps = []
    for key in sorted(gaps):
        row = proof.query('SELECT s.signature FROM decl d LEFT JOIN sources s USING(id) WHERE d.name=?',
                          key).fetchone()
        plan_gaps.append(dict(name=key, statement=row[0] if row else None))
    return dict(forbidden=refused, plan_gaps=plan_gaps)


def original_name(source, theorem):
    if '@' in theorem:
        original = next((name for name in source.metadata['decls']
                         if name.startswith('_private.') and tuple(source.metadata['decls'][name][:4]) == tuple(source.span)), None)
        if not original:
            raise ValueError(f'Cannot recover private Lean name for {theorem}')
    else:
        original = theorem
    return original


def skeleton(source, theorem, lang='zh'):
    original = original_name(source, theorem)
    prefix = '\n'.join(source_lines(source.file)[:source.span[0]])
    cleaned = mask(prefix)
    scopes = [[]]
    scoped = []
    # Preserve scope commands and their continuations in original order.
    commands = list(re.finditer(r'(?m)^[ \t]*(?=\S)(?:[^\n]+)', cleaned))
    close = []
    for index, match in enumerate(commands):
        line = match[0].strip()
        if line.endswith(' in') and re.match(r'(open|set_option|include|omit)\s', line):
            scoped.append(prefix[match.start():match.end()])
            continue
        scoped.clear()
        if re.match(r'import\s', line):
            continue
        if re.match(r'(namespace|section|noncomputable section)(?:\s|$)', line) and not line.endswith(' in'):
            scopes.append([line])
            scope_name = re.sub(r'^(namespace|section|noncomputable section)\s*', '', line)
            close.append(('end ' + scope_name) if scope_name else 'end')
        elif re.fullmatch(r'end(?:\s+\S+)?', line) and close:
            scopes.pop()
            close.pop()
        elif match[0][0].isspace() and re.match(r'(open|set_option)\s.*\sin\s+\S', line):
            pass  # tactic-level `open X in tac` inside an earlier proof, not a command
        elif re.match(r'(open|set_option|variable|universe|include|omit|local|seal|unseal)\s', line) or re.match(
                r'attribute\s*\[\s*(?:local\b|scoped\b|-)', line):
            # Section-local attributes (e.g. `attribute [local instance high] Side.cut`) change
            # how the statement elaborates; global ones already come with the import.
            end = match.end()
            while index + 1 < len(commands):
                next_line = commands[index + 1]
                if not next_line[0].startswith((' ', '\t')) or re.match(r'\s*(theorem|lemma|def|private|open|variable|end)\b', next_line[0]):
                    break
                if match[0][0].isspace() and len(next_line[0]) - len(next_line[0].lstrip()) <= len(match[0]) - len(match[0].lstrip()):
                    break
                index += 1
                end = next_line.end()
            if re.search(r'\sin$', cleaned[match.start():end].rstrip()):
                continue  # a multi-line `... in` command applied to an earlier declaration only
            scopes[-1].append(prefix[match.start():end])
    signature = source.signature
    declaration = re.search(r'\b(?:theorem|lemma)(?=[ \t])', mask(signature))
    spelling = re.match(r'[ \t]+(?:«[^»]+»|[^\s({:\[]+)', signature[declaration.end():]) if declaration else None
    if not spelling:
        raise ValueError(f'Cannot rename declaration {theorem}')
    short = theorem.split('@')[0].rsplit('.', 1)[-1] + '_rec'
    name = theorem.split('@')[0].rpartition('.')[0]
    # Use a root-qualified replacement so display names remain stable inside namespaces.
    replacement = f'{name}.{short}' if name else short
    lead = signature[:declaration.start()]
    lead = re.sub(r'\b(?:private|protected)\s+', '', lead)
    written = spelling[0].strip()
    if '@' not in theorem and '«' not in written and re.fullmatch(IDENT, written.removeprefix('_root_.')):
        # Keep the original spelling: a dotted declaration name such as `Filling.foo` opens
        # namespace `Filling` while elaborating its statement, a `_root_.«Filling».«foo_rec»`
        # does not, so names like `energy` would no longer resolve. Same full name as before.
        declared = written + '_rec'
    else:
        declared = lean_name(replacement)
    signature = lead + declaration[0] + ' ' + declared + signature[declaration.end() + spelling.end():]
    header = f'import {source.file.removesuffix(".lean").replace("/", ".")}\nimport Lean\n\n'
    commands = [*(command for scope in scopes for command in scope), *scoped]
    context = '\n'.join(commands)
    fidelity_scope = '\n'.join(command for command in commands
                               if not re.match(r'^\s*(variable|include|omit)\b', command))
    body = signature + ('\n  sorry' if signature.endswith(':=') else ' :=\n  sorry')
    return dict(original=original, reconstructed_name=replacement,
                context=context, fidelity_scope=fidelity_scope, closing='\n'.join(reversed(close)),
                text=header + context + '\n' + body + '\n' + '\n'.join(reversed(close)) + '\n')


AUDIT = '''
open Lean in
run_cmd do
  let v2env ← getEnv
  let v2orig := (ORIGINAL).toName
  let v2repl := (REPLACEMENT).toName
  match v2env.find? v2orig, v2env.find? v2repl with
  | .some v2a, .some v2b =>
    let v2bt := v2b.type.instantiateLevelParams v2b.levelParams (v2a.levelParams.map Lean.Level.param)
    -- Syntactic equality, else definitional equality up to instance unfolding: the
    -- statement may elaborate through a different (defeq) instance path.
    let v2same ← if v2a.levelParams.length != v2b.levelParams.length then pure false
      else if (EXPECTED) == v2bt then pure true
      else Lean.Elab.Command.liftTermElabM do
        let v2ok : Bool ← Lean.Meta.withTransparency .instances (Lean.Meta.isDefEq (EXPECTED) v2bt)
        pure v2ok
    unless v2same do
      throwError "RECONSTRUCTION_TYPE_MISMATCH"
  | _, _ => throwError "RECONSTRUCTION_MISSING"
  for (v2n, v2decl) in v2env.constants.map₂.toList do
    unless v2env.isImportedConst v2n do
      if v2n != "v2_gap".toName then
        let v2ax ← Lean.collectAxioms v2n
        for v2a in v2ax do
          logInfo m!"V2_AXIOM {v2a}"
        let v2deps := v2decl.type.getUsedConstants ++
          ((v2decl.value? (allowOpaque := true)).map Lean.Expr.getUsedConstants).getD #[]
        for v2d in v2deps do
          if let .some v2idx := v2env.getModuleIdxFor? v2d then
            logInfo m!"V2_DEP {v2d} {v2env.header.moduleNames[v2idx.toNat]!}"
            if Lean.Meta.isInstanceCore v2env v2d then
              logInfo m!"V2_INST {v2d}"
            -- Project dependencies only: the declarations whose name extends theirs
            -- (owners of generated auxiliaries), field/constructor status, statement constants.
            let v2mod := v2env.header.moduleNames[v2idx.toNat]!
            if V2ROOTS.contains v2mod.getRoot.toString then
              let mut v2cands : Array Lean.Name := #[v2d]
              let mut v2p := v2d.getPrefix
              for _ in [0:64] do
                if v2p.isAnonymous then break
                if let .some v2pidx := v2env.getModuleIdxFor? v2p then
                  logInfo m!"V2_OWNER {v2d}\t{v2p}\t{v2env.header.moduleNames[v2pidx.toNat]!}"
                  v2cands := v2cands.push v2p
                v2p := v2p.getPrefix
              for v2c in v2cands do
                if let .some v2pi := v2env.getProjectionFnInfo? v2c then
                  logInfo m!"V2_FIELD {v2c}\t{v2pi.ctorName.getPrefix}"
                if let .some (.ctorInfo v2ci) := v2env.find? v2c then
                  logInfo m!"V2_FIELD {v2c}\t{v2ci.induct}"
              if let .some v2ci := v2env.find? v2d then
                for v2t in v2ci.type.getUsedConstants do
                  if let .some v2tidx := v2env.getModuleIdxFor? v2t then
                    if V2ROOTS.contains v2env.header.moduleNames[v2tidx.toNat]!.getRoot.toString then
                      logInfo m!"V2_TYPE {v2d}\t{v2t}"
  let v2stmt := (STATEMENT).toName
  if let .some v2a := v2env.find? v2stmt then
    -- Constants of the original statement, through its auxiliary `_proof_N` declarations.
    -- (In a fidelity check STATEMENT is the original theorem whose type v2_original_type reads.)
    let mut v2todo : Array Lean.Name := v2a.type.getUsedConstants
    let mut v2seen : Lean.NameSet := {}
    for _ in [0:100000] do
      if v2todo.isEmpty then break
      let v2d := v2todo[v2todo.size - 1]!
      v2todo := v2todo.pop
      if v2seen.contains v2d then continue
      v2seen := v2seen.insert v2d
      logInfo m!"V2_STMT {v2d}"
      if v2stmt.isPrefixOf v2d && v2d != v2stmt then
        if let .some v2c := v2env.find? v2d then
          v2todo := v2todo ++ v2c.type.getUsedConstants ++
            ((v2c.value? (allowOpaque := true)).map Lean.Expr.getUsedConstants).getD #[]
'''

GAP = '''
macro "v2_gap" : tactic => `(tactic| (trace_state; sorry))
macro "v2_gap" : term => `(by trace_state; sorry)
'''


def instrument(code):
    # Mask nested comments and literal strings before replacing sorry tokens.
    masked = mask(code)
    return replace_sorries(code, masked)


def replace_sorries(code, masked):
    for match in reversed(list(re.finditer(r"(?<![\w.'«])(?:sorry|admit)(?![\w'»])", masked))):
        code = code[:match.start()] + 'v2_gap' + code[match.end():]
    return code


def compile_messages(path):
    """Compile one file in the project environment; the JSON messages and the process result.
    With RH_LEAN_REPL=1 a per-thread persistent REPL elaborates the body against the already
    imported header (same message shape); any REPL failure falls back to `lake env lean`."""
    messages = lean_repl.messages(path, PROJECT)
    if messages is not None:
        failed = any(message.get('severity') == 'error' for message in messages)
        return messages, subprocess.CompletedProcess([], int(failed), '', '')
    result = subprocess.run(['lake', 'env', 'lean', '--json', '--tstack=400000', str(path)],
                            cwd=PROJECT, env={**os.environ, 'TMPDIR': str(path.parent)},
                            text=True, capture_output=True)
    messages = []
    for line in result.stdout.splitlines():
        try:
            messages.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return messages, result


def compile_file(path, positions=None):
    """Errors, goals (v2_gap traces) and information messages; `positions` (a list) collects the
    1-based lines of the errors and goals."""
    messages, result = compile_messages(path)
    errors, goals, information = [], [], []
    for message in messages:
        data = message.get('data', '').strip()
        line = (message.get('pos') or {}).get('line')
        if message.get('severity') == 'error':
            errors.append(data)
            if positions is not None:
                positions.append(line)
        elif message.get('kind') == 'trace' and '⊢' in data:
            goals.append(data)
            if positions is not None:
                positions.append(line)
        elif message.get('severity') == 'information':
            information.append(data)
    if result.returncode and not errors:
        errors.append(result.stderr.strip() or result.stdout[-3000:] or f'Lean exit {result.returncode}')
        if positions is not None:
            positions.append(None)
    return errors, goals, information


def verify(directory, code, skel, proof, theorem, used, label='reconstructed', *, shells=(), units=()):
    path = directory / f'{label}-check.lean'
    header = skel['text'].partition('\n\n')[0]
    if not code.startswith(header + '\n\n'):
        return dict(compiled=False, errors=['Keep the skeleton imports unchanged'], goals=[], sorries=0, offending=[])
    tail = code[len(header) + 2:]
    # Keep trusted audit commands outside the model's authority. Reject commands
    # and tactics that evaluate metaprograms or can suppress kernel checking.
    if not tail.startswith(skel['context'] + '\n'):
        return dict(compiled=False, errors=['Keep the skeleton scope unchanged'], goals=[], sorries=0, offending=[])
    blocked = re.search(r'\b(?:import|module|run_cmd|run_tac|run_elab|elab|macro|syntax|initialize|builtin_initialize|set_option|native_decide)\b|#\s*(?:eval|exit|check_failure|guard_msgs)', mask(tail[len(skel['context']):]))
    if blocked:
        return dict(compiled=False, errors=[f'Unsupported reconstruction command: {blocked[0]}'],
                    goals=[], sorries=0, offending=[])
    audit = AUDIT.replace('ORIGINAL', json.dumps(skel['original'], ensure_ascii=False)).replace(
        'REPLACEMENT', json.dumps(skel['reconstructed_name'], ensure_ascii=False))
    expected = 'Lean.mkConst v2orig (v2a.levelParams.map Lean.Level.param)' if skel.get('fidelity') else 'v2a.type'
    audit = audit.replace('EXPECTED', expected).replace(
        'STATEMENT', json.dumps(skel.get('statement_of', skel['original']), ensure_ascii=False))
    roots = project_roots(proof)
    audit = audit.replace('V2ROOTS', '(#[' + ', '.join(json.dumps(root, ensure_ascii=False) for root in sorted(roots))
                          + '] : Array String)')
    instrumented = skel['context'] + instrument(tail[len(skel['context']):])
    path.write_text(header + '\n' + GAP + instrumented + '\n' + audit + f'\n#print axioms {lean_name(skel["reconstructed_name"])}\n')
    positions = []
    errors, goals, information = compile_file(path, positions)
    compiled = not errors
    # PIPE_TASK ADDENDUM 4: the prover's progress measure. The model's declarations start after the
    # trusted context; `instrument` keeps line numbers, GAP shifts them by a fixed amount.
    first = (header + '\n' + GAP + skel['context']).count('\n') + 1
    clean = clean_declarations(instrument(tail[len(skel['context']):]), first, positions,
                               complete=None not in positions)
    # Instances (typeclass resolution inserts them; the compact map indexes Prop-valued
    # instances as theorems) and constants of the original statement itself are given.
    dependencies, axioms, given = [], set(), set()
    owners, fields, types = {}, {}, {}
    for message in information:
        if message.startswith('V2_AXIOM '):
            axioms.add(message.split(' ', 1)[1])
        elif message.startswith('V2_INST '):
            given.add(message.removeprefix('V2_INST '))
        elif message.startswith('V2_STMT '):
            given.add(message.removeprefix('V2_STMT '))
        elif message.startswith('V2_DEP '):
            name, module = message.removeprefix('V2_DEP ').rsplit(' ', 1)
            dependencies.append((name, module))
        elif message.startswith(('V2_OWNER ', 'V2_FIELD ', 'V2_TYPE ')):
            kind, _, rest = message.partition(' ')
            parts = rest.split('\t')
            if kind == 'V2_OWNER' and len(parts) == 3:
                owners.setdefault(parts[0], []).append((parts[1], parts[2]))
            elif kind == 'V2_FIELD' and len(parts) == 2:
                fields[parts[0]] = parts[1]
            elif kind == 'V2_TYPE' and len(parts) == 2:
                types.setdefault(parts[0], set()).add(parts[1])
    # Theorems named by the trusted context's attribute commands (e.g. `attribute [local simp] foo`)
    # are applied automatically by the original file's tactics.
    attributed, inside = set(), False
    for line in skel['context'].splitlines():
        if line.startswith('attribute'):
            inside = True
            line = line.split(']', 1)[-1]
        elif not line[:1].isspace():
            inside = False
        if inside:
            attributed.update(re.findall(IDENT, line))
    project = [name for name, module in dependencies if module.split('.')[0] in roots]
    given |= {name for name in project if name in attributed
              or any(name.endswith('.' + word) for word in attributed)}
    audit = whitelist(proof, theorem, used, project, roots, given=given, owners=owners, fields=fields,
                      types=types, shells=shells, units=units, hidden=forbidden_names(theorem, skel))
    offending = sorted(set(audit['forbidden']) | (axioms - STANDARD - {'sorryAx'}))
    if offending:
        reasons = dict(audit['forbidden']) | {name: 'axiom' for name in axioms - STANDARD - {'sorryAx'}}
        errors.append('Outside whitelist: ' + ', '.join(f'{name} ({reasons[name]})' for name in offending))
    sorries = max(len(goals), len(re.findall(r'\bv2_gap\b', mask(instrumented))), int('sorryAx' in axioms))
    return dict(compiled=compiled, errors=sorted(set(errors)), goals=goals, sorries=sorries,
                offending=offending, axioms=sorted(axioms), plan_gaps=audit['plan_gaps'], clean_declarations=clean)


def clean_declarations(code, first_line, positions, complete=True):
    """Named top-level declarations of `code` (instrumented, starting at file line `first_line`) with
    no error, no goal message and no `v2_gap` (sorry) inside. An error without a position (a crashed
    compilation) leaves none clean."""
    if not complete:
        return 0
    lines = [line for line in positions if line is not None]
    count = 0
    for start, end, name in lean_patch.segments(code):
        if not name:
            continue
        low = first_line + code.count('\n', 0, start)
        high = first_line + code.count('\n', 0, max(start, end - 1))
        if any(low <= line <= high for line in lines) or re.search(r'\bv2_gap\b', mask(code[start:end])):
            continue
        count += 1
    return count


def fidelity_skeleton(proposition, skel):
    header = skel['text'].partition('\n\n')[0]
    # Keep the translation inside a single term. A closing paren with no
    # matching opener would let it inject commands into the trusted prefix.
    depth = 0
    masked = mask(proposition)
    for char in masked:
        depth += (char == '(') - (char == ')')
        if depth < 0:
            break
    if depth or re.search(r'\b(?:sorry|admit|native_decide|run_tac|run_elab|run_cmd|elab|macro|import|axiom|theorem|def|set_option|initialize)\b|#', masked):
        raise ValueError('Back-translation must be a Lean proposition')
    original_type = '''
open Lean in
elab "v2_original_type" : term => do
  let some d := (← getEnv).find? ''' + json.dumps(skel['original'], ensure_ascii=False) + '''.toName
    | throwError "Original declaration missing"
  pure d.type
'''
    scope = skel['fidelity_scope']
    # The trusted declaration fixes the exact expression the candidate proves.
    # Parenthesize the translated proposition independently of the original.
    signature = f'({proposition}\n) ↔ v2_original_type'
    prefix = (original_type + scope + '\n'
              + 'def _root_.v2_fidelity_type : Prop := ' + signature)
    body = ('\ntheorem _root_.v2_fidelity : _root_.v2_fidelity_type' +
            ' := by\n  unfold v2_fidelity_type\n'
            '  first | rfl | (simp; done) | (constructor <;> intro h <;> assumption)\n'
            + skel['closing'] + '\n')
    return dict(original='v2_fidelity_type', reconstructed_name='v2_fidelity', fidelity=True,
                statement_of=skel['original'], context=prefix, text=header + '\n\n' + prefix + body)


def check_proposition(directory, skel, proposition):
    """Elaborate a back-translation candidate alone in the target's scope (no original type)."""
    try:
        fidelity_skeleton(proposition, skel)  # the same single-term restrictions
    except ValueError as error:
        return dict(errors=[str(error)], elaborated=False)
    header = skel['text'].partition('\n\n')[0]
    path = directory / 'proposition-check.lean'
    path.write_text(header + '\n\n' + skel['fidelity_scope'] + '\n'
                    + 'def _root_.v2_back_check : Prop := (' + proposition + '\n)\n' + skel['closing'] + '\n')
    errors, _, _ = compile_file(path)
    return dict(errors=errors, elaborated=not errors)


FIDELITY_THEOREM = re.compile(r'(?m)^theorem\s+_root_\.v2_fidelity\b')


def fidelity_candidate(code, fidelity):
    """Put the trusted fidelity prefix in front of a candidate's `theorem _root_.v2_fidelity`.

    The prefix (imports, the `v2_original_type` elaborator, the scope and the definition of
    `v2_fidelity_type`) is fixed by the runner; a model only writes the proof. A candidate that
    dropped or retyped the prefix is rebuilt from its theorem onward, so a copying slip is not
    reported as a fidelity failure and an edited prefix never counts. Returns None when the
    code is not a fidelity file at all."""
    found = FIDELITY_THEOREM.search(code)
    if not found or 'v2_fidelity_type' not in code:
        return None
    prefix = fidelity['text'][:FIDELITY_THEOREM.search(fidelity['text']).start()]
    return prefix + code[found.start():]


def check_names(directory, skel, names, cache=None):
    """Statements of declarations, by `#check` in the skeleton's environment.

    One file: the skeleton's imports (the project module, hence its Mathlib) and its scope
    without `variable`s, then one `#check` per name. Results are cached per scope in `cache`
    (a sqlite file); unknown names map to None."""
    import hashlib
    import sqlite3
    names = [name for name in dict.fromkeys(names) if name]
    if not names:
        return {}
    header = skel['text'].partition('\n\n')[0]
    scope = skel.get('fidelity_scope', '')
    closing = skel.get('closing', '')
    key = hashlib.sha256((header + '\n' + scope).encode()).hexdigest()
    found = {}
    db = None
    if cache is not None:
        db = sqlite3.connect(cache, timeout=60)
        db.execute('CREATE TABLE IF NOT EXISTS checks(scope TEXT, name TEXT, statement TEXT, PRIMARY KEY(scope, name))')
        for name in names:
            row = db.execute('SELECT statement FROM checks WHERE scope=? AND name=?', (key, name)).fetchone()
            if row:
                found[name] = row[0]
    try:
        missing = [name for name in names if name not in found]
        if missing:
            spelled = []
            for name in missing:
                try:
                    spelled.append(lean_name(name.split('@')[0]))
                except ValueError:
                    spelled.append(None)
            body = header + '\n\n' + scope + '\n'
            first = body.count('\n') + 1
            lines = [f'#check {spelling}' if spelling else '-- invalid name' for spelling in spelled]
            path = directory / 'names-check.lean'
            path.write_text(body + '\n'.join(lines) + '\n' + closing + '\n')
            messages, _ = compile_messages(path)
            texts = {}
            for message in messages:
                index = (message.get('pos') or {}).get('line', 0) - first
                if 0 <= index < len(missing) and message.get('severity') == 'information':
                    texts[missing[index]] = message.get('data', '').strip()
            for name in missing:
                found[name] = texts.get(name)
            if db is not None:
                db.executemany('INSERT OR REPLACE INTO checks VALUES (?,?,?)',
                               [(key, name, found[name]) for name in missing if found[name] is not None])
                db.commit()
    finally:
        if db is not None:
            db.close()
    return found


def library_dependencies(directory, skel, declarations, roots):
    """Recover library type and value edges omitted by the packed project graph."""
    header = skel['text'].partition('\n\n')[0]
    path = directory / 'library-dependencies.lean'
    path.write_text(header + '''
open Lean in
run_cmd do
  let env ← getEnv
  let names : Array String := DECLARATIONS
  for (original, position) in names.zipIdx do
    let some decl := env.find? original.toName
      | throwError m!"Original declaration missing: {original}"
    let deps := decl.type.getUsedConstants ++
      ((decl.value? (allowOpaque := true)).map Lean.Expr.getUsedConstants).getD #[]
    for name in deps do
      if let some idx := env.getModuleIdxFor? name then
        let modName := env.header.moduleNames[idx.toNat]!
        let kind := match env.find? name with
          | some (.thmInfo _) => "thm"
          | some (.axiomInfo _) => "axiom"
          | _ => "def"
        logInfo m!"V2_LIB {position} {kind} {modName} {name}"
'''.replace('DECLARATIONS', '#' + json.dumps(list(declarations.values()), ensure_ascii=False)))
    errors, _, information = compile_file(path)
    found = {name: {} for name in declarations}
    labels = list(declarations)
    for message in information:
        if message.startswith('V2_LIB '):
            position, kind, module, name = message.removeprefix('V2_LIB ').split(' ', 3)
            if module.split('.')[0] not in roots:
                found[labels[int(position)]][name] = dict(name=name, kind=kind, unit=None, origin='mathlib')
    return errors, {label: [edges[name] for name in sorted(edges)] for label, edges in found.items()}


# Plumbing that the elaborator, `simp` and tactic frameworks put into almost every proof term.
TOOL_NOISE = re.compile(
    r'^(?:Eq|HEq|Iff|True|False|And|Or|Not|Exists|Subtype|id|congr|congrArg|congrFun|cast|'
    r'of_eq_true|of_eq_false|eq_self|eq_true|eq_false|implies_congr|forall_congr|imp_congr|'
    r'Classical|Decidable|instDecidable\w*|absurd|trivial|rfl|propext|funext|Function\.comp|'
    r'letFun|ite|dite|PUnit|Unit|OfNat|OfScientific|Bool|outParam|optParam|autoParam|eagerReduce|'
    r'H(?:Add|Sub|Mul|Div|Mod|Pow|SMul|VAdd|And|Or|Xor|Append)\.\w+|(?:LE|LT|Membership|Neg|Inv|Star|'
    r'Zero|One|Add|Mul|Sub|Div|SMul|NatCast|IntCast|RatCast|DFunLike|FunLike|CoeFun|Coe\w*|Nat\.cast)\.\w+$|'
    r'Nat\.(?:rec|casesOn|casesAuxOn|strongRec\w*|succ|le\.\w+)$|'
    r'Lean\.|Mathlib\.Tactic\.|Std\.Tactic\.|Aesop\.|Qq\.)|\.(?:Internal|Simproc|ToInt|Linear|Tactic)\.')


def standard_tools(directory, skel, roots, *, shells=(), stops=(), limit=400):
    """Declarations used anywhere in the target's hidden code region.

    The region is the target and every project declaration it reaches only through declarations
    that are hidden from the Lean prover: names under the target (its auxiliaries), private
    declarations, and shells. Public project declarations (units, library entries, plan gaps)
    and the names in `stops` (library entries that would otherwise count as hidden) stop the walk.
    Returns (region size, tools, project): `tools` are the names outside the project roots
    (Mathlib, Lean core) as [{name, kind, uses}] ordered by the number of region declarations using
    them; `project` are the project declarations the region uses directly that stop the walk
    (the caller keeps only the citable ones), in the same form. Hidden region declarations
    themselves are never returned."""
    header = skel['text'].partition('\n\n')[0]
    path = directory / 'standard-tools.lean'
    path.write_text(header + '''
open Lean in
run_cmd do
  let env ← getEnv
  let roots : Array String := ROOTS
  let shells : Array String := SHELLS
  let stops : Array String := STOPS
  let target := ORIGINAL.toName
  let isProject := fun (n : Name) => match env.getModuleIdxFor? n with
    | some idx => roots.contains (env.header.moduleNames[idx.toNat]!.getRoot.toString)
    | none => true
  let base := fun (n : Name) => (privateToUserName? n).getD n
  let hidden := fun (n : Name) => !stops.contains (base n).toString && (
    isPrivateName n || target.isPrefixOf (base n) || shells.contains (base n).toString
      || (n.toString.splitOn "._auxLemma").length > 1 || (n.toString.splitOn "._simp_").length > 1)
  let mut todo : Array Name := #[target]
  let mut seen : NameSet := NameSet.empty.insert target
  let mut tools : Std.HashMap Name Nat := {}
  let mut project : Std.HashMap Name Nat := {}
  while h : todo.size > 0 do
    let cur := todo.back
    todo := todo.pop
    let some decl := env.find? cur | continue
    let deps := decl.type.getUsedConstants ++
      ((decl.value? (allowOpaque := true)).map Lean.Expr.getUsedConstants).getD #[]
    let mut here : NameSet := {}
    for n in deps do
      if isProject n then
        if hidden n then
          if !seen.contains n then
            seen := seen.insert n
            todo := todo.push n
        else if !here.contains n then
          here := here.insert n
          project := project.insert n (project.getD n 0 + 1)
      else if !here.contains n then
        here := here.insert n
        tools := tools.insert n (tools.getD n 0 + 1)
  logInfo m!"V2_REGION {seen.size}"
  for (tag, n, count) in tools.toList.map (fun (n, c) => ("V2_TOOL", n, c))
      ++ project.toList.map (fun (n, c) => ("V2_PROJ", n, c)) do
    if n.isInternal || isPrivateName n || Lean.Meta.isInstanceCore env n || isAuxRecursor env n
        || isNoConfusion env n || (← Lean.Meta.isMatcher n) || isRecCore env n then
      continue
    let kind := match env.find? n with
      | some (.thmInfo _) => "thm"
      | some (.axiomInfo _) => "axiom"
      | some (.ctorInfo _) => "ctor"
      | some (.inductInfo _) => "type"
      | _ => "def"
    logInfo m!"{tag} {count} {kind} {n}"
'''.replace('ROOTS', '#' + json.dumps(sorted(roots))).replace('SHELLS', '#' + json.dumps(sorted(shells)))
       .replace('STOPS', '#' + json.dumps(sorted(stops)))
       .replace('ORIGINAL', json.dumps(skel['original'], ensure_ascii=False)))
    errors, _, information = compile_file(path)
    if errors:
        raise RuntimeError('Could not collect the standard tools: ' + errors[0])
    tools, project, region = [], [], 0
    for message in information:
        if message.startswith('V2_REGION '):
            region = int(message.split()[1])
        elif message.startswith(('V2_TOOL ', 'V2_PROJ ')):
            tag, count, kind, name = message.split(' ', 3)
            if tag == 'V2_PROJ' and kind in {'thm', 'def', 'type'}:
                project.append(dict(name=name, kind=kind, uses=int(count)))
            elif tag == 'V2_TOOL' and kind in {'thm', 'def'} and not TOOL_NOISE.search(name):
                tools.append(dict(name=name, kind=kind, uses=int(count)))
    order = lambda item: (-item['uses'], item['kind'] != 'thm', item['name'])
    return region, sorted(tools, key=order)[:limit], sorted(project, key=order)
