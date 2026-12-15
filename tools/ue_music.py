"""Music from the official soundtrack (Phase 4.2; runs inside the editor's Python).

1. Import extracted/music/track_NN.wav (ffmpeg from bonus/pop_soundtrack/*.mp3) as SoundWaves /Game/Pop/Music/track_NN.
2. Every map whose zone (first two digits of the world name) is listed in tools/music_map.json gets one non-spatial,
   looping AmbientSound "MUSIC_track_NN" (tag "pop_music", volume 0.5), replaced on every run.
The in-game streamed music is not used (it is the same score at lower quality).

Usage (headless, via tools/ue_run.sh): ue_music.py      Summary in <repo>/scratch/ue/ue_music.out.
"""
import glob
import json
import os

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = "/Game/Pop/Music"
TAG = "pop_music"
EAS = unreal.EditorAssetLibrary


def log(msg):
    unreal.log_warning("[ue_music] " + msg)
    with open(os.path.join(REPO, "scratch", "ue", "ue_music.out"), "a") as f:
        f.write(msg + "\n")


def main():
    tasks = []
    for wav in sorted(glob.glob(os.path.join(REPO, "extracted", "music", "track_*.wav"))):
        name = os.path.splitext(os.path.basename(wav))[0]
        if EAS.does_asset_exist(f"{DEST}/{name}"):
            continue
        t = unreal.AssetImportTask()
        t.filename, t.destination_path, t.automated, t.save = wav, DEST, True, True
        tasks.append(t)
    if tasks:
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    log(f"imported {sum(1 for t in tasks if t.imported_object_paths)}/{len(tasks)} tracks")
    zones = {k: v for k, v in json.load(open(os.path.join(REPO, "tools", "music_map.json"))).items() if not k.startswith("_")}
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    placed = 0
    for m in sorted(EAS.list_assets("/Game/Maps", recursive=False, include_folder=False)):
        world = m.rsplit("/", 1)[1].split(".")[0]
        track = zones.get(world[:2])
        if not track:
            continue
        wave = unreal.load_asset(f"{DEST}/track_{track:02d}")
        if not wave:
            continue
        les.load_level(f"/Game/Maps/{world}")
        old = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
        if old:
            eas.destroy_actors(old)
        wave.set_editor_property("looping", True)
        a = eas.spawn_actor_from_class(unreal.AmbientSound, unreal.Vector(0, 0, 0))
        a.set_actor_label(f"MUSIC_track_{track:02d}")
        a.tags = [TAG]
        a.set_folder_path("PopAudio")
        c = a.get_component_by_class(unreal.AudioComponent)
        c.set_editor_property("sound", wave)
        c.set_editor_property("allow_spatialization", False)
        c.set_editor_property("volume_multiplier", 0.5)
        c.set_editor_property("auto_activate", True)
        les.save_current_level()
        placed += 1
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(False, True)
    log(f"music actors placed in {placed} maps")


main()
