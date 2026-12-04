"""Operator configuration (config.env at the repository top; see config.example.env).

cfg('RH_WORK') returns the environment value if set, else the value in config.local.env (untracked, git-ignored:
values of this machine), else the value in config.env (or the file $RH_CONFIG names). A leading ~ is expanded.
CODE is this checkout.
"""
import os
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
_FILE = Path(os.environ.get('RH_CONFIG', CODE / 'config.env'))
_LOCAL = CODE / 'config.local.env'
FILE_VALUES = {}
for _path in (_FILE, _LOCAL):   # the local file wins over config.env
    if _path.exists():
        for line in _path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                FILE_VALUES[key.strip()] = os.path.expanduser(value.strip())


def cfg(key, default=None):
    value = os.environ.get(key, FILE_VALUES.get(key, default))
    if value is None:
        raise KeyError(f'{key} is not set in the environment, {_LOCAL.name} or {_FILE}')
    return value
