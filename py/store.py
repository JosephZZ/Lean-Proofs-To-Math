"""Meaning-unit DAG and three versioned shared libraries."""
from collections import defaultdict
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timezone
import target
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3

from rebuild import BASE

DB = Path(os.environ.get('RH_V2_RUN_STORE', BASE / 'data/store/store.sqlite'))
LIBRARIES = ('theorems', 'definitions', 'bookkeeping')
STATUSES = ('draft', 'active', 'skeleton', 'passed', 'lean_open', 'claimed_known', 'known_confirmed', 'withdrawn',
            'deduped', 'merged')
# A section groups existing units under a statement without a Lean entry. It is
# never queued, has no theorem binding and is transparent to Lean and coverage.
SECTION = 'section'
ENTRY_STATUSES = ('draft', 'final', 'needs_review')
KNOWN_VERDICTS = {'exact', 'special_case_of_source'}
NAV_PRESENTATION_ROLES = {'splitter', 'plan_review', 'editor'}
FIELDS = dict(module=None, statement='', parent_role='', importance=None, precise_statement='',
              core_idea='', proof_outline='', used_units=[], references=[], key_formulas=[], paper_proof='',
              reconstructed_proof='', coverage=[], insights=None, children=[], existing=[], rows=[],
              library=[], prover_paper='', gaps=[], plan_review_history=[], author=None, lean_report=None,
              suspected_known=False, known_claim=None, known_claim_reason=None,
              known_verification=None, known_verification_history=[], branch_claim=False, withdrawn_by=None,
              withdrawn_reason=None, literature_difference=None,
              kind=None, duplicate_of=None, merged_into=None, restructure=None)
SCHEMA = """
CREATE TABLE IF NOT EXISTS units(
    id TEXT PRIMARY KEY, parent TEXT REFERENCES units(id), status TEXT NOT NULL, record TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS unit_names(
    name TEXT PRIMARY KEY, unit TEXT NOT NULL REFERENCES units(id));
CREATE TABLE IF NOT EXISTS edges(
    source TEXT REFERENCES units(id), target TEXT REFERENCES units(id), role TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(source,target));
CREATE TABLE IF NOT EXISTS library_names(name TEXT PRIMARY KEY, library TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sync_needed(
    unit TEXT REFERENCES units(id), reference TEXT, PRIMARY KEY(unit,reference));
CREATE TABLE IF NOT EXISTS provisional_folds(
    unit TEXT REFERENCES units(id), name TEXT, destination TEXT NOT NULL, PRIMARY KEY(unit,name));
CREATE VIEW IF NOT EXISTS nav_folds AS
    SELECT u.id AS unit, r.value->>'name' AS name, r.value->>'destination' AS destination, 0 AS provisional
    FROM units u, json_each(CASE WHEN json_array_length(u.record,'$.coverage') > 0
                                THEN u.record->'coverage' ELSE u.record->'rows' END) r
    WHERE u.status IN ('skeleton','passed','lean_open','merged','deduped')
          AND coalesce(u.record->>'kind','')<>'section'
          AND r.value->>'destination' IN ('shell','bookkeeping')
    UNION ALL
    SELECT p.unit, p.name, p.destination, 1 FROM provisional_folds p JOIN units u ON p.unit=u.id
    WHERE u.status='active';
CREATE TABLE IF NOT EXISTS nav_bookkeeping_lists(id TEXT PRIMARY KEY, names TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS known_folds(
    name TEXT PRIMARY KEY, unit TEXT NOT NULL REFERENCES units(id));
CREATE INDEX IF NOT EXISTS known_folds_unit ON known_folds(unit);
CREATE TABLE IF NOT EXISTS nav_notes(
    id INTEGER PRIMARY KEY, target TEXT NOT NULL, text TEXT NOT NULL, role TEXT NOT NULL,
    unit TEXT NOT NULL REFERENCES units(id), time TEXT NOT NULL, run TEXT NOT NULL,
    request TEXT, UNIQUE(unit,request));
CREATE INDEX IF NOT EXISTS nav_notes_target ON nav_notes(target,id DESC);
CREATE TABLE IF NOT EXISTS door_proposals(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
    unit TEXT NOT NULL REFERENCES units(id), request TEXT, time TEXT NOT NULL,
    status TEXT NOT NULL, reason TEXT, lines INTEGER, UNIQUE(unit,request));
CREATE INDEX IF NOT EXISTS door_proposals_unit ON door_proposals(unit,id);
CREATE TABLE IF NOT EXISTS appendix_results(
    name TEXT NOT NULL, unit TEXT NOT NULL, level INTEGER NOT NULL, key INTEGER NOT NULL DEFAULT 0,
    statement TEXT NOT NULL, proof TEXT NOT NULL, reason TEXT NOT NULL,
    review TEXT NOT NULL DEFAULT 'unreviewed', time TEXT NOT NULL, PRIMARY KEY(name,unit));
""" + ''.join(f"""
CREATE TABLE IF NOT EXISTS {table}(
    name TEXT REFERENCES library_names(name), version INTEGER, unit TEXT REFERENCES units(id),
    status TEXT NOT NULL, text TEXT, PRIMARY KEY(name,version));
""" for table in LIBRARIES)


class UnitWithdrawn(Exception):
    """The unit was withdrawn (V2-U: its branch is cited) while a worker held it; stop it cleanly."""


class Store:
    @contextmanager
    def read(self):
        """Read-only access: no schema script and no write lock, so readers never wait for a long writer."""
        if not os.path.exists(DB):
            with self.connect() as db:
                pass
        with closing(sqlite3.connect(DB, timeout=600, uri=True)) as db:
            db.execute('PRAGMA foreign_keys=ON')
            yield db

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(DB, timeout=600, uri=True)) as db, db:
            db.execute('PRAGMA foreign_keys=ON')
            db.executescript(SCHEMA)
            db.execute('BEGIN IMMEDIATE')
            self._migrate_views(db)
            if not db.execute("SELECT 1 FROM units WHERE id='U0'").fetchone():
                self._insert_unit(db, 'U0', [target.ROOT], 'active',
                                  dict(statement=(('黎曼猜想成立' if os.environ.get('RH_V2_LANG', 'en') == 'zh' else 'The Riemann Hypothesis holds.') if 'RH_V2_ROOT' not in os.environ else f'Deep dive (a subtree of the main decomposition, not the whole proof): the result {target.ROOT}.'), importance=(5 if 'RH_V2_ROOT' not in os.environ else 4), module='riemannHypothesis'))
            yield db

    @staticmethod
    def _migrate_views(db):
        # CREATE VIEW IF NOT EXISTS keeps an older definition in existing runs.
        current, = db.execute("SELECT sql FROM sqlite_master WHERE name='nav_folds'").fetchone()
        if "'merged'" not in current:
            db.execute('DROP VIEW nav_folds')
            db.execute(re.search(r'CREATE VIEW IF NOT EXISTS nav_folds AS.*?;', SCHEMA, re.S).group(0))

    def is_section(self, id, db):
        row = db.execute("SELECT record->>'kind' FROM units WHERE id=?", (id,)).fetchone()
        return bool(row) and row[0] == SECTION

    def real_parent(self, id, db):
        """The nearest ancestor that is a meaning unit, looking through section nodes."""
        parent, = db.execute('SELECT parent FROM units WHERE id=?', (id,)).fetchone() or (None,)
        while parent is not None and self.is_section(parent, db):
            parent, = db.execute('SELECT parent FROM units WHERE id=?', (parent,)).fetchone()
        return parent

    def unit_children(self, id, db):
        """Children in the decomposition tree, looking through section nodes."""
        result = []
        for child, kind in db.execute("SELECT id,record->>'kind' FROM units WHERE parent=? ORDER BY id", (id,)).fetchall():
            result.extend(self.unit_children(child, db) if kind == SECTION else [child])
        return result

    def lean_parent(self, id, db=None):
        """The unit whose decomposition created this one. Its edge to this unit survives
        restructuring, which only moves the tree parent (to a section or a merge destination)."""
        return id.rpartition('.')[0] or None

    def _insert_unit(self, db, id, theorems, status, fields):
        parent = id.rpartition('.')[0] or None
        record = FIELDS | fields | dict(theorems=theorems)
        db.execute('INSERT INTO units VALUES (?,?,?,?)', (id, parent, status, json.dumps(record)))
        if status != 'draft':
            db.execute('INSERT INTO unit_names VALUES (?,?)', (theorems[0], id))
        if parent:
            self._edge(db, parent, id, record['parent_role'])

    def add_unit(self, id, theorems, *, status='draft', **fields):
        if not re.fullmatch(r'U0(?:\.i?[1-9][0-9]*)+', id):
            raise ValueError(f'Invalid unit path: {id}')
        if (status != 'draft' or not theorems or isinstance(theorems, str)
                or fields.keys() - (FIELDS.keys() - {'module', 'used_units'})):
            raise ValueError('Invalid unit fields')
        theorems = list(theorems)
        if len(theorems) != 1 or not isinstance(theorems[0], str) or not theorems[0]:
            raise ValueError('The first run requires one Lean theorem per unit')
        if 'importance' in fields and fields['importance'] not in range(1, 6):
            raise ValueError('Importance must be 1–5')
        with self.connect() as db:
            if db.execute('SELECT 1 FROM unit_names WHERE name=?', (theorems[0],)).fetchone():
                raise ValueError(f'Use the existing meaning unit for {theorems[0]}')
            parent = self.unit(id.rpartition('.')[0], db)
            if fields.get('importance') == 1 or parent['importance'] in (1, 2):
                raise ValueError('Level 1 belongs in the library and level 2 units have no new children')
            self._insert_unit(db, id, theorems, status, fields)

    def _edge(self, db, source, target, role=''):
        if db.execute('''
            WITH RECURSIVE reachable(id) AS (
                SELECT ? UNION SELECT target FROM edges JOIN reachable ON source=id)
            SELECT 1 FROM reachable WHERE id=?
        ''', (target, source)).fetchone():
            raise ValueError(f'Unit graph cycle: {source} → {target}')
        db.execute('INSERT INTO edges VALUES (?,?,?)', (source, target, role))

    def add_edge(self, source, target, *, role=''):
        with self.connect() as db:
            self._edge(db, source, target, role)

    def remove_edge(self, source, target):
        """Drop an abandoned use while preserving unit and library history."""
        with self.connect() as db:
            db.execute('DELETE FROM edges WHERE source=? AND target=?', (source, target))

    def unit(self, id, db=None):
        if db is None:
            with self.connect() as connection:
                return self.unit(id, connection)
        row = db.execute('SELECT parent,status,record FROM units WHERE id=?', (id,)).fetchone()
        if row is None:
            raise ValueError(f'Unknown meaning unit: {id}')
        parent, status, record = row
        used = [target for target, in db.execute('SELECT target FROM edges WHERE source=? ORDER BY rowid', (id,))]
        return FIELDS | json.loads(record) | dict(id=id, parent=parent, status=status, used_units=used)

    def update_unit(self, id, *, status=None, db=None, **fields):
        if fields.keys() - (FIELDS.keys() - {'used_units', 'module'}) or (
                status is not None and status not in STATUSES):
            raise ValueError('Invalid unit update')
        if 'importance' in fields and fields['importance'] not in range(1, 6):
            raise ValueError('Importance must be 1–5')
        with (self.connect() if db is None else nullcontext(db)) as db:
            unit = self.unit(id, db)
            if status and unit['status'] != status:
                raise ValueError('Change unit status through the parent close hook')
            if fields.get('importance') == 1:
                raise ValueError('Level 1 belongs in the theorem library')
            if fields.get('importance') == 2 and db.execute("""
                SELECT 1 FROM units u JOIN edges e ON e.target=u.id AND e.source=u.parent
                WHERE u.parent=? AND u.status='draft'
            """, (id,)).fetchone():
                raise ValueError('Withdraw draft children before assigning level 2')
            if 'importance' in fields:
                ratings = [self.unit(parent, db)['importance'] for parent, in db.execute(
                    'SELECT source FROM edges WHERE target=?', (id,))]
                if ratings and all(rating is not None for rating in ratings) and fields['importance'] > max(ratings):
                    raise ValueError('Unit importance exceeds the highest-rated parent')
            record = {key: value for key, value in unit.items() if key not in ('id', 'parent', 'status')} | fields
            db.execute('UPDATE units SET status=?,record=? WHERE id=?',
                       (status or unit['status'], json.dumps(record), id))
            if 'parent_role' in fields:
                db.execute('UPDATE edges SET role=? WHERE source=? AND target=?',
                           (fields['parent_role'], self.lean_parent(id, db), id))
            if (unit['precise_statement'] and 'precise_statement' in fields
                    and ' '.join(unit['precise_statement'].split())
                    != ' '.join(fields['precise_statement'].split())):
                db.execute('INSERT OR IGNORE INTO sync_needed SELECT source,? FROM edges WHERE target=?',
                           (unit['theorems'][0], id))

    def pending_sync(self, unit):
        with self.connect() as db:
            return [name for name, in db.execute(
                'SELECT reference FROM sync_needed WHERE unit=? ORDER BY reference', (unit,))]

    def close_written_unit(self, uid, status, library, **fields):
        """Finalize an established unit without changing its dependency graph."""
        if status not in ('passed', 'lean_open'):
            raise ValueError('Invalid write outcome')
        with self.connect() as db:
            unit = self.unit(uid, db)
            if unit['status'] == status:
                return  # The transaction committed before the stage checkpoint.
            if unit['status'] != 'skeleton':
                raise ValueError(f'Cannot finish writing a unit with status {unit["status"]}')
            for name, (kind, text, version) in library.items():
                history = self.history(name, db)
                current = history[-1] if history else None
                if (current and current['version'] == version and current['library'] == kind
                        and (current['status'] != 'needs_review' or current['unit'] == uid)):
                    self._write(kind, name, uid, text, 'final', version, db)
                else:
                    db.execute('INSERT OR IGNORE INTO sync_needed VALUES (?,?)', (uid, name))
            self.update_unit(uid, db=db, **fields)
            db.execute('UPDATE units SET status=? WHERE id=?', (status, uid))

    def acknowledge_sync(self, unit, reference):
        with self.connect() as db:
            db.execute('DELETE FROM sync_needed WHERE unit=? AND reference=?', (unit, reference))

    def set_provisional_folds(self, unit, plan, db):
        db.execute('DELETE FROM provisional_folds WHERE unit=?', (unit,))
        rows = (plan or {}).get('rows', ())
        db.executemany('INSERT INTO provisional_folds VALUES (?,?,?)',
                       ((unit, row['name'], row['destination']) for row in rows
                        if row['destination'] in {'shell', 'bookkeeping'}))

    def nav_folds(self, db):
        # Prefer established coverage. If equally authoritative rows disagree, keep
        # the declaration visible until its destination is unambiguous.
        return {name: (destination, bool(provisional)) for name, destination, provisional in db.execute("""
            WITH chosen AS (SELECT name,min(provisional) AS provisional FROM nav_folds GROUP BY name)
            SELECT name,min(destination),provisional FROM nav_folds JOIN chosen USING(name,provisional)
            GROUP BY name,provisional HAVING count(DISTINCT destination)=1
        """)}

    def established_bindings(self, db):
        return dict(db.execute('SELECT name,unit FROM unit_names'))

    def set_known_fold(self, unit, names, db):
        db.execute('DELETE FROM known_folds WHERE unit=?', (unit,))
        db.executemany('INSERT INTO known_folds VALUES (?,?)', ((name, unit) for name in names))

    def known_fold(self, name, db):
        row = db.execute('SELECT unit FROM known_folds WHERE name=?', (name,)).fetchone()
        return row[0] if row else None

    def known_entries(self, db):
        return {uid: json.loads(entry) | dict(declaration_count=count) for uid, entry, count in db.execute("""
            SELECT id, record->'known_verification', (SELECT count(*) FROM known_folds WHERE unit=id)
            FROM units WHERE status IN ('known_confirmed','known')
        """)}

    def cited_entry(self, name, db):
        row = db.execute("""
            SELECT record->'known_verification', (SELECT count(*) FROM known_folds WHERE unit=id)
            FROM units JOIN unit_names ON unit=id WHERE name=? AND status IN ('known_confirmed','known')
        """, (name,)).fetchone()
        return json.loads(row[0]) | dict(declaration_count=row[1]) if row else None

    def draft_children(self, db):
        """Yield (owner, name) from current checkpoints in this run."""
        parked = {uid for uid, in db.execute(
            "SELECT id FROM units WHERE status IN ('claimed_known','known_confirmed','known','deduped','merged')")}
        for path in sorted((DB.parent / 'units').glob('*/state.json')):
            if path.parent.name in parked:
                continue
            try:
                state = json.loads(path.read_text())
            except FileNotFoundError:
                continue
            stage = state.get('stage')
            if not stage or stage in {'done', 'paused', 'withdrawn'}:
                continue
            plan = state.get('plan')
            if stage == 'coverage':
                plan = state.get('candidate') or plan
            elif stage in {'back', 'lean', 'verify', 'lean_editor', 'close'}:
                confirmed = (state.get('closing') or {}).get('confirmed') if stage == 'close' else None
                plan = (confirmed or state.get('confirmed') or {}).get('plan') or plan
            for child in (plan or {}).get('children', ()):
                yield path.parent.name, child['name']

    def binding_markers(self, db, proof=None, *, exclude_owner=None):
        markers = {name: f'[unit {uid} established]' for name, uid in self.established_bindings(db).items()}
        for name, uid, status, target in db.execute("""
            SELECT n.name, u.id, u.status, CASE u.status WHEN 'deduped' THEN u.record->>'duplicate_of'
                                                       ELSE u.record->>'merged_into' END
            FROM unit_names n JOIN units u ON u.id=n.unit WHERE u.status IN ('deduped','merged')
        """):
            markers[name] = (f'[unit {uid} deduped: covered by reference to {target}]' if status == 'deduped'
                             else f'[unit {uid} merged into the own layer of {target}]')
        drafts = defaultdict(set)
        for owner, name in self.draft_children(db):
            if owner == exclude_owner:
                continue
            if proof is not None:
                try:
                    name = proof.label(proof.resolve(name))
                except ValueError:
                    continue  # A raw splitter candidate may contain invalid names.
            if name not in markers:
                drafts[name].add(owner)
        markers.update({name: ' '.join(f'[draft child of {owner}, in progress]' for owner in sorted(owners))
                        for name, owners in drafts.items()})
        return markers

    def bookkeeping_list(self, names, db):
        encoded = json.dumps(names, ensure_ascii=False)
        key = 'bookkeeping:' + hashlib.sha256(encoded.encode()).hexdigest()
        db.execute('INSERT OR IGNORE INTO nav_bookkeeping_lists VALUES (?,?)', (key, encoded))
        return key

    def unfold_bookkeeping(self, key, db):
        row = db.execute('SELECT names FROM nav_bookkeeping_lists WHERE id=?', (key,)).fetchone()
        if row is None:
            raise ValueError(f'Unknown bookkeeping list {key}')
        return json.loads(row[0])

    def add_note(self, target, text, role, unit, run, request, db):
        text = text.strip()
        if (role not in NAV_PRESENTATION_ROLES or not text or len(text) > 300
                or text.splitlines() != [text] or '\x00' in text):
            raise ValueError('A note must be one line of 1–300 characters from an authorized role')
        fields = (target, text, role, unit, datetime.now(timezone.utc).isoformat(), run, request)
        columns = 'id,target,text,role,unit,time,run'
        recorded = db.execute(f"""
            INSERT INTO nav_notes(target,text,role,unit,time,run,request) VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(unit,request) DO NOTHING RETURNING {columns}
        """, fields).fetchone()
        if recorded is None:
            recorded = db.execute(f'SELECT {columns} FROM nav_notes WHERE unit=? AND request=?',
                                  (unit, request)).fetchone()
        return dict(zip(columns.split(','), recorded))

    def notes(self, target, db):
        return [f'note (unverified, {role} @ {unit}): {text}' for text, role, unit in db.execute(
            'SELECT text,role,unit FROM nav_notes WHERE target=? ORDER BY id DESC LIMIT 3', (target,))]

    def record_appendix(self, unit, appendix, *, review='unreviewed', db=None):
        """Write a unit's transcription appendix back into the shared theorem library (one row per
        entry and proving unit). review: unreviewed | reviewed (levels re-checked under the
        refined rules). A later write by the same unit replaces its rows."""
        with (self.connect() if db is None else nullcontext(db)) as db:
            now = datetime.now(timezone.utc).isoformat()
            for entry in appendix:
                db.execute('INSERT OR REPLACE INTO appendix_results VALUES (?,?,?,?,?,?,?,?,?)',
                           (entry['name'], unit, entry['level'], int(bool(entry.get('key'))),
                            entry['statement'], entry.get('proof') or '', entry['reason'], review, now))

    def appendix_done(self, names, db, *, exclude_unit=None):
        """Per name, the earliest appendix result with a proof (level >= 1) from another unit,
        preferring reviewed rows: {name: dict(unit, level, key, statement, review)}."""
        done = {}
        for name, unit, level, key, statement, review in db.execute(
                "SELECT name,unit,level,key,statement,review FROM appendix_results "
                "WHERE level>=1 AND proof<>'' AND unit<>coalesce(?,'') "
                "ORDER BY review='reviewed' DESC, time", (exclude_unit,)):
            if name in names and name not in done:
                done[name] = dict(unit=unit, level=level, key=bool(key), statement=statement, review=review)
        return done

    def write(self, library, name, unit, text, status='draft'):
        return self._write(library, name, unit, text, status, None)

    def update(self, library, name, unit, text, *, expected_version, status='draft'):
        if not isinstance(expected_version, int) or expected_version < 1:
            raise ValueError('An existing positive library version is required')
        return self._write(library, name, unit, text, status, expected_version)

    def _write(self, library, name, unit, text, status, previous, db=None):
        if library not in LIBRARIES or status not in ENTRY_STATUSES or not name:
            raise ValueError('Invalid library entry')
        if library != 'definitions' and not text:
            raise ValueError('A theorem statement or bookkeeping category is required')
        with (self.connect() if db is None else nullcontext(db)) as db:
            if previous is None:
                if db.execute('SELECT 1 FROM library_names WHERE name=?', (name,)).fetchone():
                    raise ValueError(f'Duplicate library entry: {name}')
                db.execute('INSERT INTO library_names VALUES (?,?)', (name, library))
                previous = 0
            else:
                current = db.execute(f'SELECT max(version) FROM {library} WHERE name=?', (name,)).fetchone()[0]
                if current != previous:
                    raise ValueError(f'Library version mismatch for {name}: {current}')
                writer, old_status = db.execute(
                    f'SELECT unit,status FROM {library} WHERE name=? AND version=?',
                    (name, previous)).fetchone()
                if old_status == 'needs_review' and status != 'needs_review':
                    if unit != writer:
                        raise ValueError(f'Unit {writer} owns the review of {name}')
                    db.execute("""
                        INSERT OR IGNORE INTO sync_needed
                        SELECT u.id,? FROM units u, json_each(u.record,'$.references') r
                        WHERE CASE WHEN r.type='object' THEN json_extract(r.value,'$.name')
                                   ELSE r.value END=?
                    """, (name, name))
            db.execute(f'INSERT INTO {library} VALUES (?,?,?,?,?)',
                       (name, previous + 1, unit, status, text))
            return previous + 1

    def history(self, name, db=None):
        if db is None:
            with self.connect() as connection:
                return self.history(name, connection)
        row = db.execute('SELECT library FROM library_names WHERE name=?', (name,)).fetchone()
        if row is None:
            return []
        library, = row
        return [dict(name=name, library=library, version=v, unit=u, status=s, text=t)
                for v, u, s, t in db.execute(
                    f'SELECT version,unit,status,text FROM {library} WHERE name=? ORDER BY version', (name,))]

    def annotate(self, name, db):
        row = db.execute('SELECT unit FROM unit_names WHERE name=?', (name,)).fetchone()
        history = self.history(name, db)
        entry = history[-1] if history else {}
        unit = self.unit(row[0], db) if row else {}
        result = dict(name=name, annotation=unit.get('statement') or
                      (entry.get('text') if entry.get('library') != 'bookkeeping' else None) or '未翻译')
        if unit:
            result['meaning_unit'] = unit['id']
        if entry:
            result['library_entry'] = entry
        return result
