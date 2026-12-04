#!/bin/bash
# Environment of rh-work/run_lean.sh (local one-pass Lean loop on Codex), then run_one.py VARIANT RUN UNIT.
unset ANTHROPIC_API_KEY
export DISABLE_AUTOUPDATER=1
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/bin/paths.sh"   # CODE, RH_ROOT, WORK, RH_TMP (config.local.env)
export RH_SANDBOX_ROOT=${RH_SANDBOX_ROOT:-$RH_ROOT/rh-sandbox} TMPDIR=${RH_TMPDIR:-$RH_TMP}
export npm_config_cache=${npm_config_cache:-$RH_ROOT/.npm-cache} UV_CACHE_DIR=${UV_CACHE_DIR:-$RH_ROOT/.uv-cache}
export RH_CONFIG=${RH_CONFIG:-$RH_ROOT/rh-local.env}
export PATH=${RH_PATH_PREFIX:-$WORK/bin${LEAN_BIN_DIR:+:$LEAN_BIN_DIR}}:$HOME/.local/bin:$HOME/.local/share/fnm/node-versions/v22.22.0/installation/bin:$PATH
source $CODE/lean_stage/env.sh
export CODEX_HOME=${RH_CODEX_HOME:-${CODEX_HOME:-$HOME/.codex}} PATH=${RH_CODEX_BIN_DIR:-$WORK/codex-cli/node_modules/.bin}:$PATH
export RH_V2_MODEL_LEAN_PROVER=gpt-6.2-sol RH_V2_MODEL_BACK_TRANSLATION=gpt-6.2-sol
export RH_LEAN_REPL=1 RH_LEAN_REPL_BIN=${RH_LEAN_REPL_BIN:-$WORK/tools/repl/.lake/build/bin/repl}
export RH_V2_MODEL_LEAN_PROVER_ESCALATION=gpt-6.2-sol RH_V2_EFFORT_LEAN_PROVER_ESCALATION=high
cd "$WORK/ablation_tools"
python3 -B ${ABL_PY:-run_one.py} "$@"
