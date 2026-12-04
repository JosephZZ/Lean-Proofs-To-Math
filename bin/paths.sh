# Source me: machine paths for the bash scripts under tools/ and lean_stage/ (bash side of py/rhpaths.py).
# Takes RH_ROOT, RH_TMP, LEAN_PROJECT, RH_CODEX_BIN, RH_CODEX_HOME, RH_PYTHON, LEAN_BIN_DIR, TEXLIVE_BIN and
# RH_PATH_PREFIX from the environment, else from config.local.env, else from config.env ($RH_CONFIG); no other key
# of those files is exported here (bin/config.sh does that). Sets CODE (this checkout), RH_ROOT (default: two levels
# above CODE when it holds rh-work/), WORK=$RH_ROOT/rh-work and RH_TMP (default $RH_ROOT/tmp).
CODE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
for _f in "$CODE/config.local.env" "${RH_CONFIG:-$CODE/config.env}"; do
  [ -f "$_f" ] || continue
  while IFS='=' read -r _k _v; do
    case $_k in RH_ROOT|RH_TMP|LEAN_PROJECT|RH_CODEX_BIN|RH_CODEX_HOME|RH_PYTHON|LEAN_BIN_DIR|TEXLIVE_BIN|RH_PATH_PREFIX)
      [ -z "${!_k+x}" ] && export "$_k=${_v/#\~/$HOME}";; esac
  done < "$_f"
done
unset _f _k _v
if [ -z "${RH_ROOT:-}" ] && [ -d "$CODE/../../rh-work" ]; then RH_ROOT=$(cd "$CODE/../.." && pwd); fi
: "${RH_ROOT:?set RH_ROOT (directory holding rh-work/) in the environment or config.local.env}"
export RH_ROOT WORK=$RH_ROOT/rh-work RH_TMP=${RH_TMP:-$RH_ROOT/tmp}
