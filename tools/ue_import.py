"""Import one level glTF into Unreal with Interchange (runs inside the editor's Python).

Creates a new map /Game/Maps/<name>, imports the glTF scene into it (assets under
/Game/Levels/<name>/, one actor per glTF node, hierarchy kept), saves everything and prints
a short report (asset counts, actor count, level bounds in cm).

Headless:
  UnrealEditor-Cmd PopUnreal.uproject -run=pythonscript -script="/abs/tools/ue_import.py [GLTF]"
In the editor: Tools > Execute Python Script, or `py /abs/tools/ue_import.py` in the console.

GLTF defaults to <repo>/extracted/gltf/0101_Entree.gltf. Env POP_REPORT=path writes the report
as JSON too.
"""
import json
import os
import shutil
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def log(msg):
    unreal.log("[ue_import] " + msg)


def stage(gltf):
    """UE 5.9 refuses image URIs outside the glTF folder ('../textures/x.png').
    Copy the .gltf + buffers + used images into scratch/ue_stage/<name>/ with flat URIs."""
    src_dir = os.path.dirname(gltf)
    name = os.path.splitext(os.path.basename(gltf))[0]
    out = os.path.join(REPO, "scratch", "ue_stage", name)
    os.makedirs(os.path.join(out, "textures"), exist_ok=True)
    with open(gltf) as f:
        g = json.load(f)
    for item in g.get("buffers", []) + g.get("images", []):
        uri = item.get("uri", "")
        if not uri or uri.startswith("data:"):
            continue
        sub = "textures" if item in g.get("images", []) else ""
        new_uri = "/".join(x for x in (sub, os.path.basename(uri)) if x)
        dst = os.path.join(out, new_uri)
        srcf = os.path.normpath(os.path.join(src_dir, uri))
        if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(srcf):
            shutil.copy2(srcf, dst)
        item["uri"] = new_uri
    staged = os.path.join(out, name + ".gltf")
    with open(staged, "w") as f:
        json.dump(g, f)
    log("staged %s (%d images)" % (staged, len(g.get("images", []))))
    return staged


def new_map(map_path):
    """Open map_path, creating it if needed, and remove every actor that a previous import left."""
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorAssetSubsystem)
    if eas.does_asset_exist(map_path):
        if not les.load_level(map_path):
            raise RuntimeError("load_level failed: " + map_path)
        acts = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        old = [a for a in acts.get_all_level_actors() if a.get_class().get_name() != "WorldSettings"]
        if old:
            acts.destroy_actors(old)
        log("reusing %s, removed %d old actors" % (map_path, len(old)))
    elif not les.new_level(map_path):
        raise RuntimeError("new_level failed: " + map_path)
    return unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()


def import_scene(gltf, content_path, world):
    mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
    src = unreal.InterchangeManager.create_source_data(gltf)
    params = unreal.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    # import_level stays None: actors go into the current editor level (the new map)
    ok = mgr.import_scene(content_path, src, params)
    mgr.wait_until_all_tasks_done(False)
    return ok


def report(content_path, world):
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    assets = reg.get_assets_by_path(content_path, recursive=True)
    by_class = {}
    for a in assets:
        cls = str(a.asset_class_path.asset_name)
        by_class[cls] = by_class.get(cls, 0) + 1

    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
    act_class = {}
    lo = [1e30] * 3
    hi = [-1e30] * 3
    for a in actors:
        c = a.get_class().get_name()
        act_class[c] = act_class.get(c, 0) + 1
        if c != "StaticMeshActor":
            continue
        loc = a.get_actor_location()
        if loc.z < -100000:  # parked pool objects (z = -2000 m)
            continue
        origin, ext = a.get_actor_bounds(False)
        for i, (o, e) in enumerate(((origin.x, ext.x), (origin.y, ext.y), (origin.z, ext.z))):
            lo[i] = min(lo[i], o - e)
            hi[i] = max(hi[i], o + e)
    size = [round(h - l) for l, h in zip(lo, hi)]
    rep = {"assets": by_class, "actors_total": len(actors), "actors": act_class,
           "bounds_cm": {"min": [round(v) for v in lo], "max": [round(v) for v in hi], "size": size}}
    log(json.dumps(rep, indent=1))
    return rep


def main(argv):
    gltf = os.path.abspath(argv[0]) if argv else os.path.join(REPO, "extracted/gltf/0101_Entree.gltf")
    name = os.path.splitext(os.path.basename(gltf))[0]
    content_path = "/Game/Levels/" + name
    map_path = "/Game/Maps/" + name
    log("glTF " + gltf)

    world = new_map(map_path)
    ok = import_scene(stage(gltf), content_path, world)
    log("import_scene -> %s" % ok)

    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
    unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).save_current_level()
    rep = report(content_path, world)
    out = os.environ.get("POP_REPORT")
    if out:
        with open(out, "w") as f:
            json.dump(rep, f, indent=1)


main(sys.argv[1:])
