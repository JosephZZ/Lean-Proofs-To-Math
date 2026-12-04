# Account, target and models for every launcher; paths and accounts come from config.env (bin/config.sh).
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/bin/config.sh"
export CLAUDE_CONFIG_DIR=$RH_ACCOUNT RH_V2_TARGET
export RH_V2_MODEL_SPLITTER=claude-opus-5-5 RH_V2_MODEL_PROVER=claude-sonnet-5-5
export RH_V2_MODEL_LEAN_PROVER=claude-opus-5-5 RH_V2_MODEL_BACK_TRANSLATION=claude-opus-5-5
export RH_V2_MODEL_VERIFIER=claude-opus-5-5 RH_V2_MODEL_CLAIM=claude-opus-5-5
