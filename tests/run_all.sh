#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONHASHSEED=0 PYTHONPATH="$PWD/py"
python3 -B tests/test_a.py
python3 -B tests/test_b.py
python3 -B tests/test_h.py
python3 -B tests/test_i.py
python3 -B tests/test_j.py
python3 -B tests/test_k.py
python3 -B tests/test_lean_inputs_cited.py
python3 -B tests/test_m.py
python3 -B tests/test_o.py
python3 -B tests/test_q.py
python3 -B tests/test_r.py
python3 -B tests/test_s.py
python3 -B tests/test_t.py
python3 -B tests/test_u.py
python3 -B tests/test_w.py
python3 -B tests/test_x.py
python3 -B tests/test_y.py
python3 -B tests/test_z.py
exec python3 -B tests/test_v.py
