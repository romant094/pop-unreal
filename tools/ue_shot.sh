#!/bin/zsh
# ue_shot.sh OUT.png [POP_CAM]: GUI editor screenshot via tools/ue_shot.py, downscaled copy OUT_s.png (1200 px)
E="/Users/Shared/Epic Games/UE_5.9/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor"
out=$1; rm -f "$out"
POP_CAM="$2" POP_SHOT="$out" POP_WAIT=${POP_WAIT:-60} "$E" ~/Documents/projects/PopUnreal/PopUnreal.uproject -ExecCmds="py ${0:A:h}/ue_shot.py" > "${out%.png}.log" 2>&1 &
for i in $(seq 1 120); do [ -f "$out" ] && break; sleep 5; done; sleep 5; pkill -f UnrealEditor.app
[ -f "$out" ] && sips -Z 1200 "$out" --out "${out%.png}_s.png" >/dev/null && echo ok || echo "no shot"
