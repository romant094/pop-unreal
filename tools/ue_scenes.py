"""Scripted-event objects into Unreal (runs inside the editor's Python): extracted/scenes/<name>.gltf
(tools/scene_anims.py: rigid pieces skinned to their bones + the recorded clips) -> /Game/Pop/Scenes/<name>
(skeletal mesh SK_<name>, clips <name>act_NNN, materials = Pop masters, lit by the level lights).
Then per world (extracted/scenes/_scenes.json): a SkeletalMeshActor "SCN_<name>" at the scene object's place, tag
"scene:<name>" and "clip:<event clip>", shown in the first frame of the event clip; the static copies of its pieces
in the level (actors "<bone>_gao") are hidden and tagged "obj:<bone>" so the event can switch their collision off.
Triggers are placed by ue_gameplay.py (kind ScriptedEvent). Actors tagged "pop_scene" are replaced on every run.

Usage (headless, via tools/ue_run.sh): ue_scenes.py [--reimport]   Summary in <repo>/scratch/ue/ue_scenes.out.
"""
import json
import os
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ue_characters  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = "/Game/Pop/Scenes"
TAG = "pop_scene"
EAS = unreal.EditorAssetLibrary


def log(msg):
    unreal.log_warning("[ue_scenes] " + msg)
    with open(os.path.join(REPO, "scratch", "ue", "ue_scenes.out"), "a") as f:
        f.write(msg + "\n")


def import_scene(name, force):
    root = f"{DEST}/{name}"
    ue_characters.ROOT = root
    if not (ue_characters.find("SkeletalMesh") and not force):
        _import(name, root)
    sk = unreal.load_asset(f"{root}/SK_{name}")
    if sk:
        # lit by the level's lights like the characters (vertex colours do not reach skeletal-mesh materials)
        ue_characters.assign_materials(sk, name, os.path.join(REPO, "extracted", "scenes", name + ".gltf"), baked=0.0)


def _import(name, root):
    if EAS.does_directory_exist(root):
        EAS.delete_directory(root)
    mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
    params = unreal.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    mgr.import_asset(DEST, unreal.InterchangeManager.create_source_data(os.path.join(REPO, "extracted", "scenes", name + ".gltf")), params)
    mgr.wait_until_all_tasks_done(False)
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(False, True)
    sks = ue_characters.find("SkeletalMesh")
    if sks and str(sks[0].asset_name) != f"SK_{name}":
        EAS.rename_asset(str(sks[0].package_name), f"{root}/SK_{name}")


def place(world, scenes):
    map_path = "/Game/Maps/" + world
    if not EAS.does_asset_exist(map_path):
        return 0
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    les.load_level(map_path)
    old = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
    if old:
        eas.destroy_actors(old)
    by_label = {}
    for a in eas.get_all_level_actors():
        by_label.setdefault(a.get_actor_label(), []).append(a)
    n = 0
    for sc in scenes:
        sk = unreal.load_asset(f"{DEST}/{sc['name']}/SK_{sc['name']}")
        if not sk or not sc.get("matrix"):
            continue
        m = sc["matrix"]  # Jade axes I = m[0:3], J = m[4:7], K = m[8:11], T = m[12:15] (row vectors)
        # Jade -> UE (y mirrored): S M S with S = diag(1, -1, 1); metres -> cm
        mat = unreal.Matrix(unreal.Plane(m[0], -m[1], m[2], 0), unreal.Plane(-m[4], m[5], -m[6], 0),
                            unreal.Plane(m[8], -m[9], m[10], 0), unreal.Plane(m[12] * 100, -m[13] * 100, m[14] * 100, 1))
        t = mat.transform()
        a = eas.spawn_actor_from_class(unreal.SkeletalMeshActor, t.translation, t.rotation.rotator())
        a.set_actor_scale3d(t.scale3d)
        a.set_actor_label("SCN_" + sc["name"])
        a.tags = [TAG, "scene:" + sc["name"], "clip:" + (sc.get("event_clip") or "act_001")]
        a.set_folder_path("PopScenes")
        c = a.skeletal_mesh_component
        c.set_skeletal_mesh_asset(sk)
        c.set_animation_mode(unreal.AnimationMode.ANIMATION_SINGLE_NODE)
        clip = unreal.load_asset(f"{DEST}/{sc['name']}/SkeletalMeshes/{sc['name']}{sc.get('event_clip') or 'act_001'}")
        if clip:
            c.set_editor_property("animation_data", unreal.SingleAnimationPlayData(anim_to_play=clip, saved_looping=False,
                                                                                    saved_playing=False, saved_position=0.0, saved_play_rate=1.0))
        # the level's static copies of the pieces: hidden, tagged for the event (collision off when it plays)
        g = json.load(open(os.path.join(REPO, "extracted", "scenes", sc["name"] + ".gltf")))
        for node in g["nodes"][:sc["bones"]]:
            for v in by_label.get(node["name"] + "_gao", []):
                v.set_actor_hidden_in_game(True)
                for comp in v.get_components_by_class(unreal.StaticMeshComponent):
                    comp.set_visibility(False)
            for v in by_label.get("COL_" + node["name"], []):
                if "obj:" + node["name"] not in [str(x) for x in v.tags]:
                    v.tags = list(v.tags) + ["obj:" + node["name"], "scenepiece:" + sc["name"]]
        n += 1
    les.save_current_level()
    log(f"{world}: {n} scene objects")
    return n


def main(argv):
    scenes = json.load(open(os.path.join(REPO, "extracted", "scenes", "_scenes.json")))
    for sc in scenes:
        try:
            import_scene(sc["name"], "--reimport" in argv)
        except Exception as e:  # keep going
            log(f"{sc['name']}: import FAIL {type(e).__name__}: {e}")
    worlds = sorted({w for sc in scenes for w in sc["worlds"]})
    total = 0
    for w in worlds:
        try:
            total += place(w, [sc for sc in scenes if w in sc["worlds"]])
        except Exception as e:
            log(f"{w}: FAIL {type(e).__name__}: {e}")
    log(f"total {total} scene objects in {len(worlds)} worlds")


if __name__ == "__main__":
    main(sys.argv[1:])
