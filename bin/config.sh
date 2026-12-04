# Source me: export every KEY=VALUE of config.local.env (untracked, this machine) and then config.env (repo top,
# or $RH_CONFIG) that the environment does not already set; a leading ~ is expanded to $HOME.
# Also sets CODE = this checkout. Used by lean_stage/env.sh and bin/*.
CODE=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
for _f in "$CODE/config.local.env" "${RH_CONFIG:-$CODE/config.env}"; do
  [ -f "$_f" ] || continue
  while IFS='=' read -r _k _v; do
    [[ $_k =~ ^[A-Z_][A-Z0-9_]*$ ]] && [ -z "${!_k+x}" ] && export "$_k=${_v/#\~/$HOME}"
  done < "$_f"
done
unset _f _k _v
