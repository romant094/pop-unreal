#!/bin/zsh
# ue_run.sh SCRIPT LOG [args]: headless editor Python run; kills the editor once the script finished (it hangs on exit)
UE="/Users/Shared/Epic Games/UE_5.9/Engine/Binaries/Mac/UnrealEditor-Cmd"; P=~/Documents/projects/PopUnreal/PopUnreal.uproject
s=$1; log=$2; shift 2
"$UE" "$P" -run=pythonscript -AllowCommandletRendering -script="$s $*" > "$log" 2>&1 &
pid=$!
while kill -0 $pid 2>/dev/null; do
  if grep -q "Python script executed\|LogExit: Exiting" "$log"; then sleep 20; kill $pid 2>/dev/null; sleep 5; kill -9 $pid 2>/dev/null; break; fi
  sleep 5
done
grep -h "\[ue_\|LogPython: Error\|script executed" "$log" | grep -v LogInit | cut -c1-300 | tail -25
