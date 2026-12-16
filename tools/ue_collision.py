"""Game collision for imported maps (runs inside the editor's Python).

The game's own collision (extracted/collision/<world>.gltf, tools/collision.py) is what gameplay was authored
against (invisible walls, simplified floors), so it is used instead of the render meshes:
  - a copy of the glTF with nodes/meshes renamed UCX_* -> COL_* / ZDX_* -> ZONE_* (Interchange treats UCX_ as
    collision hulls of a same-named render mesh and would drop them) is imported into the map, assets under
    /Game/Levels/<world>_Collision;
  - COL_* actors: hidden in game, cast no shadow, collision BlockAll, mesh collision = complex as simple
    (exact triangles); ZONE_* actors (detection zones / triggers, later gameplay): hidden, no collision;
  - render meshes of the level: collision disabled.
Actors are tagged "pop_collision" and put in outliner folder PopCollision; a re-run replaces them.

Usage (headless, via tools/ue_run.sh): ue_collision.py [WORLD ...]   (default 0101_Entree; "all" = every world)
Summary in <repo>/scratch/ue/ue_collision.out.
"""
import glob
import json
import os
import shutil
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = "pop_collision"
EAS = unreal.EditorAssetLibrary
SURFACES = json.load(open(os.path.join(REPO, "unreal", "Config", "PopSurfaces.json")))
SURF_DIR = "/Game/Pop/Collision"


def surface_material(sid):
    """M_PopSurf_<id>: plain material whose physical material PM_PopSurf_<id> has SurfaceType<id+1>."""
    path = f"{SURF_DIR}/M_PopSurf_{sid}"
    if EAS.does_asset_exist(path):
        return unreal.load_asset(path)
    tools = unreal.AssetToolsHelpers.get_asset_tools()
    pm = tools.create_asset(f"PM_PopSurf_{sid}", SURF_DIR, unreal.PhysicalMaterial, unreal.PhysicalMaterialFactoryNew())
    pm.set_editor_property("surface_type", getattr(unreal.PhysicalSurface, f"SURFACE_TYPE{SURFACES[str(sid)]['surface_type']}"))
    EAS.save_loaded_asset(pm)
    m = tools.create_asset(f"M_PopSurf_{sid}", SURF_DIR, unreal.Material, unreal.MaterialFactoryNew())
    m.set_editor_property("phys_material", pm)
    EAS.save_loaded_asset(m)
    return m


def log(msg):
    unreal.log_warning("[ue_collision] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_collision.out"), "a") as f:
        f.write(msg + "\n")


def renamed_copy(world):
    src = os.path.join(REPO, "extracted", "collision", world + ".gltf")
    if not os.path.exists(src):
        return None
    out = os.path.join(REPO, "scratch", "ue", "col")
    os.makedirs(out, exist_ok=True)
    g = json.load(open(src))
    # one material per walking surface (game material sound id): each collision section gets the physical material
    # of its surface (footsteps, tools/sound_tables.py)
    mats = {}
    for m in g.get("meshes", []):
        for pr in m["primitives"]:
            snd = pr.get("extras", {}).get("game_material", {}).get("sound")
            if snd is not None and str(snd) in SURFACES:
                if snd not in mats:
                    mats[snd] = len(mats)
                pr["material"] = mats[snd]
    g["materials"] = [{"name": f"PopSurf_{s}"} for s in mats]
    for coll in (g.get("nodes", []), g.get("meshes", [])):
        for n in coll:
            nm = n.get("name", "")
            if nm.startswith("UCX_"):
                n["name"] = "COL_" + nm[4:]
            elif nm.startswith("ZDX_"):
                n["name"] = "ZONE_" + nm[4:]
    name = world + "_Collision"
    for b in g.get("buffers", []):
        shutil.copy2(os.path.join(os.path.dirname(src), b["uri"]), os.path.join(out, b["uri"]))
    g["scenes"][0]["name"] = name
    dst = os.path.join(out, name + ".gltf")
    json.dump(g, open(dst, "w"))
    return dst


def apply(world):
    map_path = "/Game/Maps/" + world
    gl = renamed_copy(world)
    if not gl or not EAS.does_asset_exist(map_path):
        return None
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    les.load_level(map_path)
    before = set(a.get_path_name() for a in eas.get_all_level_actors())
    old = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
    if old:
        eas.destroy_actors(old)
    content = f"/Game/Levels/{world}_Collision"
    if EAS.does_directory_exist(content):
        EAS.delete_directory(content)
    mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
    params = unreal.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    mgr.import_scene("/Game/Levels", unreal.InterchangeManager.create_source_data(gl), params)
    mgr.wait_until_all_tasks_done(False)

    n = {"col": 0, "zones": 0, "render_off": 0}
    meshes = set()
    for a in eas.get_all_level_actors():
        label = a.get_actor_label()
        comps = a.get_components_by_class(unreal.StaticMeshComponent)
        # collision actors are recognised by label (a re-run reuses the object paths of the destroyed ones)
        is_col = label.startswith("COL_") or label.startswith("ZONE_") or (label.startswith(world + "_Collision"))
        new = is_col or a.get_path_name() not in before
        if is_col:
            a.tags = [TAG]
            a.set_folder_path("PopCollision")
            a.set_actor_hidden_in_game(True)
            for c in comps:
                c.set_editor_property("cast_shadow", False)
                c.set_visibility(False)
                if label.startswith("COL_"):
                    c.set_collision_profile_name("BlockAll")
                    if c.static_mesh:
                        meshes.add(c.static_mesh)
                else:
                    c.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
            n["col" if label.startswith("COL_") else "zones"] += label.startswith("COL_") or label.startswith("ZONE_")
        elif not new:
            for c in comps:
                if c.get_collision_enabled() != unreal.CollisionEnabled.NO_COLLISION:
                    c.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
                    n["render_off"] += 1
    n["surfaces"] = 0
    for sm in meshes:
        for i, sl in enumerate(sm.static_materials):
            nm = str(sl.material_slot_name)
            if nm.startswith("PopSurf_"):
                sm.set_material(i, surface_material(int(nm.split("_")[1])))
                n["surfaces"] += 1
        bs = sm.get_editor_property("body_setup")
        if bs:
            bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            EAS.save_loaded_asset(sm)
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(False, True)
    les.save_current_level()
    log(f"{world}: {n['col']} collision actors ({len(meshes)} meshes, complex as simple, {n['surfaces']} surface sections), {n['zones']} zones, "
        f"render collision off on {n['render_off']} components")
    return n


def main(argv):
    worlds = argv or ["0101_Entree"]
    if worlds == ["all"]:
        worlds = sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(REPO, "extracted/collision/*.gltf")))
    for w in worlds:
        try:
            apply(w)
        except Exception as e:  # keep going
            log(f"{w}: FAIL {type(e).__name__}: {e}")


if __name__ == "__main__":
    main(sys.argv[1:])
