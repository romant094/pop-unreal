#!/bin/zsh
# play.sh [MAP]: start the game (windowed 1600x900) on a map, default the pilot /Game/Maps/0101_Entree.
# Gamepad (PS5 / Xbox) or keyboard + mouse; Options / Esc opens the Controls menu.
E="/Users/Shared/Epic Games/UE_5.9/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor"
"$E" ~/Documents/projects/PopUnreal/PopUnreal.uproject "${1:-/Game/Maps/0101_Entree}" -game -windowed -ResX=1600 -ResY=900 > /dev/null 2>&1 &
echo "started (log: ~/Library/Logs/PopUnreal/PopUnreal.log)"
