#!/bin/bash
# Build the compact-target map without model calls (see targets/README.md).
# Workspace ../gmap: map scripts copied from ../py, Export.lean roots Lib/New/Main/Statements,
# riemann-hypothesis -> ../grh-lean/grh-compact, revision check off, py/spec.json = [].
set -e
cd "$(cd "$(dirname "$0")/.." && pwd)/../gmap" && bash py/reproduce_map.sh   # final hash check fails by design (no reference hashes)
