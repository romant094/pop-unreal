#!/bin/zsh
# ue_batch.sh [CHUNK]: import all levels, CHUNK levels (default 20) per editor process, until batch_done.txt lists all.
# Progress: scratch/ue/batch_done.txt; per-chunk editor logs: scratch/ue/batch_<n>.log (last 3 kept).
cd "${0:A:h}/.."
chunk=${1:-20}; total=$(ls extracted/gltf/*.gltf | wc -l | tr -d ' '); i=0
while true; do
  done_n=$( [ -f scratch/ue/batch_done.txt ] && wc -l < scratch/ue/batch_done.txt | tr -d ' ' || echo 0 )
  [ "$done_n" -ge "$total" ] && break
  i=$((i+1)); tools/ue_run.sh "$PWD/tools/ue_batch.py" scratch/ue/batch_$i.log --limit $chunk > /dev/null
  rm -f scratch/ue/batch_$((i-3)).log
  new=$(wc -l < scratch/ue/batch_done.txt | tr -d ' ')
  if [ "$new" -eq "$done_n" ]; then echo "no progress in chunk $i, stopping"; break; fi
  echo "chunk $i: $new/$total done, failures: $(grep -c $'\tFAIL' scratch/ue/batch_done.txt)"
done
