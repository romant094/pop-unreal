"""Replace the shared textures with their 4x upscaled versions (Phase 4.3; runs inside the editor's Python).

Sources: extracted/textures_x4/<key>.png (tools/upscale_textures.sh, Real-ESRGAN x4plus) for /Game/Pop/Textures/<key>,
extracted/textures_x4_characters/<key>.png for /Game/Pop/Characters/<Name>/Textures/<key>. Each texture is
re-imported in place (same asset, so every material instance keeps working); textures without an upscaled file stay.
The originals remain in extracted/gltf/textures (re-run ue_batch to go back).

Usage (headless, via tools/ue_run.sh): ue_textures_x4.py [--limit N]   Summary in <repo>/scratch/ue/ue_textures_x4.out.
"""
import os
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EAS = unreal.EditorAssetLibrary


def log(msg):
    unreal.log_warning("[ue_textures_x4] " + msg)
    with open(os.path.join(REPO, "scratch", "ue", "ue_textures_x4.out"), "a") as f:
        f.write(msg + "\n")


def jobs():
    out = []
    for path in EAS.list_assets("/Game/Pop/Textures", recursive=False, include_folder=False):
        key = path.rsplit("/", 1)[1].split(".")[0]
        out.append((os.path.join(REPO, "extracted", "textures_x4", key + ".png"), "/Game/Pop/Textures", key))
    for path in EAS.list_assets("/Game/Pop/Characters", recursive=True, include_folder=False):
        if "/Textures/" in path:
            folder, name = path.rsplit("/", 1)
            key = name.split(".")[0]
            out.append((os.path.join(REPO, "extracted", "textures_x4_characters", key + ".png"), folder, key))
    return out


def main(argv):
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
    todo = [(f, d, k) for f, d, k in jobs() if os.path.exists(f)]
    done = set()
    marker = os.path.join(REPO, "scratch", "ue", "textures_x4_done.txt")
    if os.path.exists(marker):
        done = set(open(marker).read().split())
    todo = [j for j in todo if f"{j[1]}/{j[2]}" not in done][:limit]
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    ok = 0
    for i in range(0, len(todo), 100):
        tasks = []
        for f, d, k in todo[i:i + 100]:
            t = unreal.AssetImportTask()
            t.filename, t.destination_path, t.destination_name = f, d, k
            t.automated, t.replace_existing, t.save = True, True, True
            tasks.append(t)
        tools.import_asset_tasks(tasks)
        with open(marker, "a") as m:
            for t, (f, d, k) in zip(tasks, todo[i:i + 100]):
                if t.imported_object_paths:
                    ok += 1
                    m.write(f"{d}/{k}\n")
    log(f"re-imported {ok}/{len(todo)} textures at 4x (skipped without upscaled file: {len(jobs()) - len([j for j in jobs() if os.path.exists(j[0])])})")


main(sys.argv[1:])
