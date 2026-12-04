"""Which Lean development a run decomposes.

RH_V2_TARGET selects targets/<name>/target.json (default: original, the 17.4M-line release).
Paths in target.json are relative to the repository root unless absolute. Without a config
file (e.g. a copied code tree in tests) the original target's layout is used.
"""
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
NAME = os.environ.get('RH_V2_TARGET', 'original')
DEFAULT = {'project': '../riemann-hypothesis', 'map': 'data/map', 'initial_map': '../mapv2/index',
           'root': 'riemannHypothesis', 'notes': ['../author_note.txt'], 'literature_modules': []}
_file = BASE / 'targets' / NAME / 'target.json'
if not _file.exists() and NAME != 'original':
    raise FileNotFoundError(f'Unknown target {NAME}: {_file}')
CONFIG = {**DEFAULT, **(json.loads(_file.read_text()) if _file.exists() else {})}


def _path(value):
    path = Path(value)
    return path if path.is_absolute() else BASE / path


PROJECT = _path(CONFIG['project'])          # Lean checkout (has src/)
MAP = _path(CONFIG['map'])                  # map index directory used to seed runs
INITIAL = _path(CONFIG.get('initial_map', CONFIG['map']))
ROOT = os.environ.get('RH_V2_ROOT', CONFIG['root'])   # a deep-dive run may start below the main root
NOTES = [_path(note) for note in CONFIG['notes']]
LITERATURE_MODULES = CONFIG['literature_modules']   # module prefixes classed as literature


def note_text():
    """Background notes for the splitter (observation item 9)."""
    return '\n\n'.join(note.read_bytes().decode() for note in NOTES)
