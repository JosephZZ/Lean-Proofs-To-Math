#!/bin/bash
# Run jobs_ext.txt with at most 3 run_one.py processes at a time (counting ones started elsewhere).
. "$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)/bin/paths.sh"   # RH_ROOT, WORK, RH_TMP (config.local.env)
cd "$WORK/ablation_tools"
while read v r u; do
  [ -z "$v" ] && continue
  [ -f runs/$v-$r/units/$u/result.json ] && continue
  while [ "$(pgrep -fc 'python3 -B run_one.py')" -ge 3 ]; do sleep 60; done
  nohup bash run_one.sh $v $r $u > logs/$v-$u.log 2>&1 &
  echo "$(date +%H:%M) started $v $r $u"
  sleep 20
done < jobs_ext.txt
wait
echo "$(date +%H:%M) all done"
