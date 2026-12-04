"""Machine paths for the scripts under tools/ and lean_stage/ (no absolute path is written in the code).

Each value comes from the environment, else from config.local.env / config.env (py/rhconfig.py), else the default
below. Names are resolved lazily, so `from rhpaths import REPO` works without RH_ROOT.

  REPO          this checkout (from __file__)
  RH_ROOT       work root holding the sibling directories (rh-work, rhw/<checkout>, ...). Default: the directory
                two levels above REPO when it contains rh-work (layout RH_ROOT/rhw/<checkout>); otherwise required.
  WORK          RH_ROOT/rh-work: the later-stage work tree the tools/ scripts read and write
  RH_TMP        temp / scratch directory (default RH_ROOT/tmp)
  LEAN_PROJECT  Lean project (default: "project" of targets/$RH_V2_TARGET/target.json, relative to REPO)
  RH_CODEX_BIN  Codex CLI binary (default: `codex` on PATH)
  RH_CODEX_HOME Codex login directory (default: $CODEX_HOME, else ~/.codex)
  RH_PYTHON     Python interpreter for helper subprocesses (default: python3 on PATH)
  LEAN_BIN_DIR  Lean toolchain bin directory prepended to PATH (default: none, PATH as is)
  TEXLIVE_BIN   TeX Live bin directory (default: none, PATH as is)

Scripts below REPO find this module with
    sys.path.append(str(Path(__file__).resolve().parents[N] / 'py'))
"""
import json
import os
import shutil
from pathlib import Path

from rhconfig import cfg

REPO = Path(__file__).resolve().parents[1]


def _opt(key):
    try:
        value = cfg(key)
    except KeyError:
        return None
    return os.path.expanduser(value) if value else None


def _rh_root():
    value = _opt('RH_ROOT')
    if value:
        return Path(value)
    guess = REPO.parents[1]
    if (guess / 'rh-work').is_dir():
        return guess
    raise RuntimeError('RH_ROOT is not set (environment, config.local.env or config.env) and cannot be derived '
                       f'from the checkout location {REPO}; set RH_ROOT to the directory that holds rh-work/')


def _lean_project():
    value = _opt('LEAN_PROJECT')
    if value:
        return Path(value)
    target = _opt('RH_V2_TARGET') or 'compact'
    project = json.loads((REPO / 'targets' / target / 'target.json').read_text())['project']
    return Path(os.path.normpath(REPO / project))


def _codex_bin():
    value = _opt('RH_CODEX_BIN') or shutil.which('codex')
    if not value:
        raise RuntimeError('Codex CLI not found: set RH_CODEX_BIN or put `codex` on PATH')
    return value


_LAZY = {
    'RH_ROOT': _rh_root,
    'WORK': lambda: _rh_root() / 'rh-work',
    'RH_TMP': lambda: Path(_opt('RH_TMP') or _rh_root() / 'tmp'),
    'LEAN_PROJECT': _lean_project,
    'RH_CODEX_BIN': _codex_bin,
    'RH_CODEX_HOME': lambda: Path(_opt('RH_CODEX_HOME') or os.environ.get('CODEX_HOME')
                                  or os.path.expanduser('~/.codex')),
    'RH_PYTHON': lambda: _opt('RH_PYTHON') or shutil.which('python3') or 'python3',
    'LEAN_BIN_DIR': lambda: _opt('LEAN_BIN_DIR'),
    'TEXLIVE_BIN': lambda: _opt('TEXLIVE_BIN'),
}
_CACHE = {}


def __getattr__(name):
    if name not in _LAZY:
        raise AttributeError(name)
    if name not in _CACHE:
        _CACHE[name] = _LAZY[name]()
    return _CACHE[name]


def path_with(bin_dir, path=None):
    """PATH with bin_dir prepended (unchanged when bin_dir is empty)."""
    path = os.environ.get('PATH', '') if path is None else path
    return f'{bin_dir}:{path}' if bin_dir else path
