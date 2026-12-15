# devmac: setup tasks for Claude Code

Machine: `devmac` (MacBook Pro M1 Pro, 32 GB), user `tony`. Lid closed, on power, sleep disabled
(`pmset -a disablesleep 1`). Login and sudo work without a password.
Project: `~/Documents/projects/pop-unreal` (copy of github.com/romant094/pop-unreal + game data).
Read `PLAN.md` and `README.md` first. Reply to the owner in Russian, informal "ты", short sentences.

Already installed (Homebrew): git, git-lfs, gh, python@3.12, uv, ffmpeg, vgmstream, imagemagick,
tmux, Blender 5.3, Macs Fan Control. Unreal Engine 5.9: `/Users/Shared/Epic Games/UE_5.9`. Xcode 27.3.

Rules:
- Do not touch `game/` (source data). Generated data goes to `extracted/`, temporary files to `scratch/`.
- Commit only tools, docs and `PLAN.md`. Never add Co-Authored-By or other Claude attribution.
- Update `PLAN.md` (status + log line) after each finished task.
- If a step needs a click that you cannot do, stop and write exactly what the owner must click.

## 1. GUI control (needed for steps 2 and 5)

1. Install `cliclick`: `brew install cliclick`.
2. Check: `screencapture -x scratch/screen.png`, then look at the image.
   - If the image shows only the wallpaper or fails, this process lacks Screen Recording permission.
     Open the pane with `open "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"`
     and ask the owner to enable the switch for the app that runs you (Terminal) and for
     `/usr/libexec/sshd-keygen-wrapper` (SSH sessions of the other Claude on the main Mac).
3. Check clicks: `cliclick p` must print the mouse position. If it fails, the same permission is needed in
   "Accessibility" (`...?Privacy_Accessibility`). Ask for Terminal and `sshd-keygen-wrapper` there too.
4. Also ask for "Full Disk Access" (`...?Privacy_AllFiles`) for `sshd-keygen-wrapper`.

## 2. Fans: Macs Fan Control

Goal: fans follow CPU temperature, because the lid is closed.
1. Start the app: `open "/Applications/Macs Fan Control.app"`.
2. Accept the helper installation (check: `ls /Library/PrivilegedHelperTools/` shows a crystalidea helper).
3. For each fan: "Custom…" → "Sensor-based value" → sensor "CPU Core Average" → 50 °C to 80 °C.
4. Preferences: enable autostart, minimized.
5. Verify: run a 2-minute CPU load (`yes > /dev/null &` x 10, then `killall yes`) and read fan RPM
   in the app before and during the load. Report the numbers.

## 3. Git

1. The owner runs `gh auth login` interactively (https). Check with `gh auth status`; if not logged in,
   ask the owner and continue with the other steps.
2. In the project: `git remote add origin https://github.com/romant094/pop-unreal.git` (if missing),
   `git fetch origin`, `git branch -u origin/main main`, `git status` must show no divergence.
   The main Mac pushes there too; always `git pull --rebase` before work.

## 4. Unreal: task 2.1 of PLAN.md (import one level)

1. Create an empty UE 5.9 C++-free project `~/Documents/projects/PopUnreal` (Blank template, no starter
   content). Enable plugins: Python Editor Script Plugin, Interchange glTF (on by default), Editor
   Scripting Utilities.
2. Write `tools/ue_import.py` (runs inside the editor): imports
   `extracted/gltf/0101_Entree.gltf` with Interchange into `/Game/Levels/0101_Entree/`, keeps the node
   hierarchy as actors in a new level `/Game/Maps/0101_Entree`, saves all.
   Run headless: `"/Users/Shared/Epic Games/UE_5.9/Engine/Binaries/Mac/UnrealEditor-Cmd"
   ~/Documents/projects/PopUnreal/PopUnreal.uproject -run=pythonscript -script=<abs path to script>`.
3. Check: number of static mesh assets ≈ 209, number of actors ≈ 251, textures imported, scale (the
   level is tens of metres, not centimetres), up axis is Z.
4. Open the map in the editor and take a screenshot to `scratch/ue_0101.png`
   (editor viewport, or `HighResShot` from a Python call).
5. Note problems for task 2.2 (master material: texture × vertex colour, alpha modes).

## 5. Report

Write a short report in Russian to `scratch/devmac-report.md`: what is done, numbers, screenshots,
what the owner must do by hand. Update `PLAN.md`, commit, `git push`.
