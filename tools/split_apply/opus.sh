#!/bin/bash
# usage: opus.sh PROMPTFILE OUTFILE  (paths made absolute)
IN=$(readlink -f "$1"); OUT=$(readlink -f "$2")
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/bin/paths.sh"   # RH_TMP (config.local.env)
unset ANTHROPIC_API_KEY; export TMPDIR=$RH_TMP DISABLE_AUTOUPDATER=1
export PATH=$HOME/.local/bin:$HOME/.local/share/fnm/node-versions/v22.22.0/installation/bin:$PATH
mkdir -p "$RH_TMP/split_cwd"; cd "$RH_TMP/split_cwd"
claude -p --model claude-opus-5-5 --tools "" --strict-mcp-config --no-session-persistence --setting-sources "" --output-format json < "$IN" > "$OUT.raw" 2> "$OUT.err"
python3 -c "import json;d=json.load(open('$OUT.raw'));open('$OUT','w').write(d.get('result',''))" 2>/dev/null
