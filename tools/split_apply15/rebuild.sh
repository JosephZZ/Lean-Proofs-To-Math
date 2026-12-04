#!/bin/bash
set -e
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/bin/paths.sh"   # WORK, RH_PYTHON (config.local.env)
cd "$WORK"
export RH_EXPOSITION_CORRECTIONS=$WORK/split_apply10/corrections NAMED_CODEX=1
PY=${RH_PYTHON:-python3}
echo "== assemble 1"; $PY -I longpaper/assemble_final.py --force
echo "== named";      $PY -I named/build_named.py
echo "== assemble 2"; $PY -I longpaper/assemble_final.py --force
echo "== reader";     $PY -I reader/app/build_reader.py
echo "== done"
