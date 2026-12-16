"""Particle emitters into Unreal (runs inside the editor's Python), from extracted/fx/_particles.json (tools/particles.py).

- materials /Game/Pop/FX/Particles/M_PopParticle (translucent) and M_PopParticleAdd (additive): unlit, two-sided,
  texture parameter "Tex" x per-instance custom data 0..3 (the generator's colour / alpha gradient, APopParticleEmitter);
- the generators' textures into /Game/Pop/Textures/<key> where no level brought them;
- unreal/Config/PopParticles.json: the generator table read by APopParticleEmitter at run time;
- per map, APopParticleEmitter actors (tag PopParticles): ambient emitters (waterfall mist, drips, pollen, dust ...)
  emit continuously; breakage effects (gao names *Breakable*) wait for their breakable object (APopGameplayObject);
  the other AI-triggered effects (linked by gameplay objects, explosions, flashes, spells) are not placed.

Usage (headless, via tools/ue_run.sh): ue_particles.py [WORLD ...]   Summary in <repo>/scratch/ue/ue_particles.out.
"""
import glob
import json
import os
import re
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = "/Game/Pop/FX/Particles"
TEX = "/Game/Pop/Textures"
TAG = "PopParticles"
EAS = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
TRIGGERED = re.compile(r"Explo|Flash|Death|Spell|Resur|Sparks|Debree|Appear", re.I)


def log(msg):
    unreal.log_warning("[ue_particles] " + msg)
    with open(os.path.join(REPO, "scratch", "ue", "ue_particles.out"), "a") as f:
        f.write(msg + "\n")


def material(name, blend):
    path = f"{DEST}/{name}"
    if EAS.does_asset_exist(path):
        EAS.delete_asset(path)
    m = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, DEST, unreal.Material, unreal.MaterialFactoryNew())
    m.set_editor_property("blend_mode", blend)
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("used_with_instanced_static_meshes", True)
    tex = MEL.create_material_expression(m, unreal.MaterialExpressionTextureSampleParameter2D, -700, 0)
    tex.set_editor_property("parameter_name", "Tex")
    tex.set_editor_property("texture", unreal.load_asset("/Engine/EngineResources/WhiteSquareTexture"))
    cd = []
    for i in range(4):
        e = MEL.create_material_expression(m, unreal.MaterialExpressionPerInstanceCustomData, -700, 250 + 90 * i)
        e.set_editor_property("data_index", i)
        cd.append(e)
    rg = MEL.create_material_expression(m, unreal.MaterialExpressionAppendVector, -450, 300)
    MEL.connect_material_expressions(cd[0], "", rg, "A")
    MEL.connect_material_expressions(cd[1], "", rg, "B")
    rgb = MEL.create_material_expression(m, unreal.MaterialExpressionAppendVector, -300, 300)
    MEL.connect_material_expressions(rg, "", rgb, "A")
    MEL.connect_material_expressions(cd[2], "", rgb, "B")
    col = MEL.create_material_expression(m, unreal.MaterialExpressionMultiply, -150, 0)
    MEL.connect_material_expressions(tex, "RGB", col, "A")
    MEL.connect_material_expressions(rgb, "", col, "B")
    alpha = MEL.create_material_expression(m, unreal.MaterialExpressionMultiply, -150, 200)
    MEL.connect_material_expressions(tex, "A", alpha, "A")
    MEL.connect_material_expressions(cd[3], "", alpha, "B")
    if blend == unreal.BlendMode.BLEND_ADDITIVE:  # additive: alpha scales the colour
        fin = MEL.create_material_expression(m, unreal.MaterialExpressionMultiply, 0, 0)
        MEL.connect_material_expressions(col, "", fin, "A")
        MEL.connect_material_expressions(alpha, "", fin, "B")
        MEL.connect_material_property(fin, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    else:
        MEL.connect_material_property(col, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        MEL.connect_material_property(alpha, "", unreal.MaterialProperty.MP_OPACITY)
    MEL.recompile_material(m)
    EAS.save_loaded_asset(m)


def import_textures(keys):
    tasks = []
    for k in sorted(keys):
        if EAS.does_asset_exist(f"{TEX}/{k}"):
            continue
        src = os.path.join(REPO, "extracted", "textures_x4", f"{k}.png")
        if not os.path.exists(src):
            src = os.path.join(REPO, "extracted", "textures", f"{k}.png")
        if not os.path.exists(src):
            continue
        t = unreal.AssetImportTask()
        t.filename, t.destination_path, t.destination_name = src, TEX, k
        t.automated, t.save, t.replace_existing = True, True, False
        tasks.append(t)
    if tasks:
        unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks(tasks)
    log(f"textures: {len(keys)} used, {len(tasks)} imported")


def ue_xf(m):
    return unreal.Vector(m[12] * 100, -m[13] * 100, m[14] * 100)


def place(world, emitters, linked):
    map_path = "/Game/Maps/" + world
    if not EAS.does_asset_exist(map_path):
        return None
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    les.load_level(map_path)
    old = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
    if old:
        eas.destroy_actors(old)
    n = {"ambient": 0, "breakage": 0, "skipped": 0}
    for e in emitters:
        name = e["name"]
        breakage = "Breakable" in name
        if not breakage and (name in linked or TRIGGERED.search(name)):
            n["skipped"] += 1
            continue
        a = eas.spawn_actor_from_class(unreal.PopParticleEmitter, ue_xf(e["matrix"]))
        a.set_actor_label("PAR_" + name)
        a.tags = [TAG]
        a.set_folder_path("PopParticles")
        a.set_editor_property("system", e["pag"])
        a.set_editor_property("burst", breakage)
        a.set_editor_property("auto_fire", not breakage)
        n["breakage" if breakage else "ambient"] += 1
    les.save_current_level()
    log(f"{world}: " + ", ".join(f"{k} {v}" for k, v in n.items()))
    return n


def main(argv):
    d = json.load(open(os.path.join(REPO, "extracted", "fx", "_particles.json")))
    if not EAS.does_directory_exist(DEST):
        EAS.make_directory(DEST)
    material("M_PopParticle", unreal.BlendMode.BLEND_TRANSLUCENT)
    material("M_PopParticleAdd", unreal.BlendMode.BLEND_ADDITIVE)
    import_textures({s["texture"] for s in d["systems"].values() if s["texture"]})
    json.dump(d, open(os.path.join(REPO, "unreal", "Config", "PopParticles.json"), "w"), separators=(",", ":"))
    linked = set()
    for f in glob.glob(os.path.join(REPO, "extracted", "gameplay", "*.json")):
        b = os.path.basename(f)
        if not b.startswith("_") and not b.endswith(("_models.json", "_climb.json", "_cams.json")):
            for o in json.load(open(f))["objects"]:
                linked.update(o["links"])
    tot = {}
    for world, em in sorted(d["worlds"].items()):
        if argv and world not in argv:
            continue
        n = place(world, em, linked)
        for k, v in (n or {}).items():
            tot[k] = tot.get(k, 0) + v
    log("total " + ", ".join(f"{k} {v}" for k, v in tot.items()))


if __name__ == "__main__":
    main(sys.argv[1:])
