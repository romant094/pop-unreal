"""Sounds into Unreal (runs inside the editor's Python).

1. Import: every WAV of extracted/sound/wav/<bank>/[sub/]<id>.wav -> SoundWave /Game/Pop/Sound/<bank>/[sub/]<id>, and assembled
   events extracted/sound/events/<bank>/<file>.wav -> /Game/Pop/Sound/Events/<bank>/<file>. Existing assets are kept.
2. Emitters: for every map /Game/Maps/<world> with extracted/sound/map/<world>.json, an AmbientSound actor (tag
   "pop_audio", outliner folder PopAudio, replaced on every run) at each object whose instance sound has a WAV,
   auto-activate off: the game starts these sounds from scripts (gameplay, task 3.5); the actor keeps the object
   name and Dare id (+ tag "snd:<object>": gameplay objects play it when a door opens, a lever / plate / breakable
   acts). Banks in LOOP_BANKS (environment loops) auto-activate and loop. Bank events are resolved to WAVs by
   tools/sound_resolve.py (run it after sound_map.py).
Jade metres Z-up -> UE cm (100x, -100y, 100z).

Usage (headless, via tools/ue_run.sh): ue_audio.py [--no-import] [--x48] [WORLD ...]
  --x48: import extracted/sound/wav_48k (tools/upsample_audio.py) over the existing sound waves.
Summary in <repo>/scratch/ue/ue_audio.out.
"""
import glob
import json
import os
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SND = os.path.join(REPO, "extracted", "sound")
DEST = "/Game/Pop/Sound"
TAG = "pop_audio"
LOOP_BANKS = {"streams", "fountain", "water1", "1wtrgp76", "2wtrgp76", "gp34well", "stlctite"}
EAS = unreal.EditorAssetLibrary


def log(msg):
    unreal.log_warning("[ue_audio] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_audio.out"), "a") as f:
        f.write(msg + "\n")


def import_all(sub="wav", replace=False):
    jobs = []
    for wav in sorted(glob.glob(os.path.join(SND, sub, "**", "*.wav"), recursive=True)):
        rel = os.path.relpath(os.path.dirname(wav), os.path.join(SND, sub))
        jobs.append((wav, f"{DEST}/{rel}"))
    for wav in sorted(glob.glob(os.path.join(SND, "events", "*", "*.wav"))):
        bank = os.path.basename(os.path.dirname(wav))
        jobs.append((wav, f"{DEST}/Events/{bank}"))
    todo = jobs if replace else [(w, d) for w, d in jobs if not EAS.does_asset_exist(f"{d}/{os.path.splitext(os.path.basename(w))[0]}")]
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    done = 0
    for i in range(0, len(todo), 200):
        tasks = []
        for wav, dest in todo[i:i + 200]:
            t = unreal.AssetImportTask()
            t.filename = wav
            t.destination_path = dest
            t.automated = True
            t.replace_existing = replace
            t.save = True
            tasks.append(t)
        tools.import_asset_tasks(tasks)
        done += sum(1 for t in tasks if t.imported_object_paths)
    log(f"import: {len(jobs)} WAVs, {len(jobs) - len(todo)} already there, {done} imported, {len(todo) - done} failed")


def ue_pos(p):
    return unreal.Vector(p[0] * 100, -p[1] * 100, p[2] * 100)


def place(world, index):
    map_path = "/Game/Maps/" + world
    src = os.path.join(SND, "map", world + ".json")
    if not (os.path.exists(src) and EAS.does_asset_exist(map_path)):
        return None
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    les.load_level(map_path)
    old = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
    if old:
        eas.destroy_actors(old)
    n = {"emitters": 0, "looping": 0, "no_wav": 0}
    for o in json.load(open(src))["objects"]:
        if not o.get("position"):
            continue
        for sid in o["sounds"]:
            e = index.get(sid)
            if not e or not e.get("wav"):
                n["no_wav"] += 1
                continue
            bank = e["bank"]
            variants = e.get("variants") if len(e.get("variants") or []) > 1 else [e["wav"]]
            for w in variants:  # a random group: one actor per variant, APopGameplayObject plays one ("rnd:<id>")
                wave = unreal.load_asset(f"{DEST}/{os.path.splitext(w)[0]}")
                if not wave:
                    n["no_wav"] += 1
                    continue
                a = eas.spawn_actor_from_class(unreal.AmbientSound, ue_pos(o["position"]))
                a.set_actor_label(f"SND_{o['object']}_{sid}")
                a.tags = [TAG, sid, "snd:" + o["object"]] + (["rnd:" + sid] if len(variants) > 1 else [])
                a.set_folder_path("PopAudio")
                c = a.get_component_by_class(unreal.AudioComponent)
                c.set_editor_property("sound", wave)
                loop = bank in LOOP_BANKS
                c.set_editor_property("auto_activate", loop and w == variants[0])
                if loop:
                    wave.set_editor_property("looping", True)
                    n["looping"] += 1
                n["emitters"] += 1
    les.save_current_level()
    log(f"{world}: " + ", ".join(f"{k} {v}" for k, v in n.items()))
    return n


def main(argv):
    if "--no-import" not in argv:
        if "--x48" in argv:  # Phase 4.1: replace the sound waves with the AudioSR 48 kHz versions (same assets)
            import_all("wav_48k", replace=True)
        else:
            import_all()
    worlds = [a for a in argv if not a.startswith("--")]
    index = json.load(open(os.path.join(SND, "map", "_sounds.json")))
    worlds = worlds or sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(SND, "map", "*.json"))
                              if not f.endswith("_sounds.json"))
    total = 0
    for w in worlds:
        try:
            r = place(w, index)
            total += r["emitters"] if r else 0
        except Exception as e:  # keep going
            log(f"{w}: FAIL {type(e).__name__}: {e}")
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(False, True)
    log(f"total emitters {total}")


if __name__ == "__main__":
    main(sys.argv[1:])
