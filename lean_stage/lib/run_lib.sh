#!/bin/bash
# Local Lean loop (one pass): back-translation and Lean prover on Codex (gpt-6.2-sol); the editor patch and the
# verifier stay on Claude Opus unless RH_LIB_CODEX_ALL=1. Same flags as run_local.sh without --editor-only.
# usage: run_lib.sh RUN PAR   (theorem-library re-proof run prepared by lean_stage/lib/prep.py; no --transcribe: the patch edits the entry text only)
# Paths (defaults below $RH_ROOT, see bin/paths.sh and config.example.env; override on another host):
#   RH_CONFIG  config.env            RH_SANDBOX_ROOT  role sandboxes     RH_TMPDIR  temp dir
#   CODEX_HOME Codex login           RH_CODEX_BIN_DIR dir with `codex`   RH_NODE_BIN_DIR  dir with node >= 22
#   RH_PATH_PREFIX  extra PATH entries (lake/lean toolchain bin, python venv bin, ...)
#   RH_LEAN_REPL_BIN  persistent REPL binary (empty or RH_LEAN_REPL=0: fresh `lake env lean` per check)
# Options: RH_LIB_CODEX_ALL=1 puts verifier, claim, editor (patch), plan_review and the back-translation escalation
#   on Codex as well; RH_LIB_EFFORT (default medium) is then the effort of back/lean/verifier/editor. RH_NICE (5).
RUN=$1; PAR=$2; shift 2
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/bin/paths.sh"   # CODE, RH_ROOT, WORK, RH_TMP (config.local.env)
unset ANTHROPIC_API_KEY   # invalid on this host (401); the CLI then uses the claude.ai login
export DISABLE_AUTOUPDATER=1   # the CLI updater opens its install/cache dirs mid-call
export RH_SANDBOX_ROOT=${RH_SANDBOX_ROOT:-$RH_ROOT/rh-sandbox} TMPDIR=${RH_TMPDIR:-$RH_TMP}
export npm_config_cache=${npm_config_cache:-$RH_ROOT/.npm-cache} UV_CACHE_DIR=${UV_CACHE_DIR:-$RH_ROOT/.uv-cache}   # nothing on the root partition
export RH_CONFIG=${RH_CONFIG:-$RH_ROOT/rh-local.env}
export PATH=${RH_PATH_PREFIX:-$WORK/bin${LEAN_BIN_DIR:+:$LEAN_BIN_DIR}}:$HOME/.local/bin:${RH_NODE_BIN_DIR:-$HOME/.local/share/fnm/node-versions/v22.22.0/installation/bin}:$PATH
source $CODE/lean_stage/env.sh
export CODEX_HOME=${CODEX_HOME:-${RH_CODEX_HOME:-$HOME/.codex}} PATH=${RH_CODEX_BIN_DIR:-$WORK/codex-cli/node_modules/.bin}:$PATH
export RH_V2_MODEL_LEAN_PROVER=gpt-6.2-sol RH_V2_MODEL_BACK_TRANSLATION=gpt-6.2-sol
export RH_LEAN_REPL_BIN=${RH_LEAN_REPL_BIN-$WORK/tools/repl/.lake/build/bin/repl}   # persistent Lean REPL for check/patch iterations
if [ -n "$RH_LEAN_REPL_BIN" ] && [ -x "$RH_LEAN_REPL_BIN" ]; then export RH_LEAN_REPL=${RH_LEAN_REPL:-1}; else export RH_LEAN_REPL=0; fi
export RH_V2_MODEL_LEAN_PROVER_ESCALATION=gpt-6.2-sol RH_V2_EFFORT_LEAN_PROVER_ESCALATION=high
if [ "${RH_LIB_CODEX_ALL:-0}" = 1 ]; then   # every role on Codex (LIBC pilot): verifier, editor patch and back escalation too
  export RH_V2_MODEL_VERIFIER=gpt-6.2-sol RH_V2_MODEL_CLAIM=gpt-6.2-sol RH_V2_MODEL_EDITOR=gpt-6.2-sol RH_V2_MODEL_PLAN_REVIEW=gpt-6.2-sol
  export RH_V2_MODEL_BACK_TRANSLATION_ESCALATION=gpt-6.2-sol RH_V2_EFFORT_BACK_TRANSLATION_ESCALATION=high
  for r in BACK_TRANSLATION LEAN_PROVER VERIFIER EDITOR; do export RH_V2_EFFORT_$r=${RH_LIB_EFFORT:-medium}; done
fi
LOG=$RH_WORK/runs_${RUN}_lean.log
INFO=$($CODE/bin/codeinfo --require 2>&1) || { echo "=== $RUN REFUSED $(date) $INFO" >> $LOG; exit 1; }
cd $CODE
echo "=== $RUN LOCAL START $(date) $INFO account=$CLAUDE_CONFIG_DIR par=$PAR codex_all=${RH_LIB_CODEX_ALL:-0} editor=${RH_V2_MODEL_EDITOR:-default} repl=$RH_LEAN_REPL args=$*" >> $LOG
nice -n ${RH_NICE:-5} python3 -B py/pipeline.py $RUN --stage write --lang en --parallel $PAR \
  --queue-order coverage --accept-model-change --accept-revisions "$@" >> $LOG 2>&1
echo "PIPE_EXIT=$? $(date)" >> $LOG
