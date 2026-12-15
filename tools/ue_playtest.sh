#!/bin/zsh
# ue_playtest.sh [MAP] [OUTDIR]: run the game with -PopAutoTest (scripted stick input, see APopCharacter::AutoTestTick),
# print the speed log and save in-engine screenshots autotest_N.png (+ _s.png at 1000 px) to OUTDIR.
cd "${0:A:h}/.."
map=${1:-/Game/Maps/0101_Entree}; out=${2:-$PWD/scratch/ue/playtest}; mkdir -p "$out"; rm -f "$out"/*.png(N)
E="/Users/Shared/Epic Games/UE_5.9/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor"
L=~/Library/Logs/PopUnreal/PopUnreal.log
"$E" ~/Documents/projects/PopUnreal/PopUnreal.uproject "$map" -game -windowed -ResX=1280 -ResY=720 ${=POP_TEST:--PopAutoTest} -PopShotDir="$out" > /dev/null 2>&1 &
pid=$!
for i in $(seq 1 120); do sleep 3; grep -q "PopAutoTest done" $L 2>/dev/null && break; kill -0 $pid 2>/dev/null || break; done
sleep 3; kill -9 $pid 2>/dev/null
grep -h "PopAutoTest\|PopMenuTest\|PopTraversal\|PopRewind\|PopEnemy\|PopCombat\|PopObject\|Error:" $L | grep -v "UnifiedErrorTest\|FError\|Sample Rate" | sed 's/^\[[^]]*\]\[[^]]*\]//' | tail -40
for f in "$out"/*.png(N); do [[ $f == *_s.png ]] || sips -Z 1000 "$f" --out "${f%.png}_s.png" >/dev/null; done
ls "$out"
