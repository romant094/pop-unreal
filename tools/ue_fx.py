"""Projectile meshes into Unreal (runs inside the editor's Python): extracted/fx/<name>.gltf (tools/fx_meshes.py)
-> /Game/Pop/FX/<name> (static mesh SM_<name>, materials = instances of the Pop masters; the fire shell is additive
and unlit like the game's glow / alpha layers). Used by APopGameplayObject (kind Volley).

Usage (headless, via tools/ue_run.sh): ue_fx.py   Summary in <repo>/scratch/ue/ue_fx.out.
"""
import glob
import json
import os
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ue_materials  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = "/Game/Pop/FX"
EAS = unreal.EditorAssetLibrary


def log(msg):
    unreal.log_warning("[ue_fx] " + msg)
    with open(os.path.join(REPO, "scratch", "ue", "ue_fx.out"), "a") as f:
        f.write(msg + "\n")


def main():
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    ms = ue_materials.masters()
    for gl in sorted(glob.glob(os.path.join(REPO, "extracted", "fx", "*.gltf"))):
        name = os.path.basename(gl)[:-5]
        root = f"{DEST}/{name}"
        if EAS.does_directory_exist(root):
            EAS.delete_directory(root)
        mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
        params = unreal.ImportAssetParameters()
        params.is_automated = True
        params.replace_existing = True
        mgr.import_asset(DEST, unreal.InterchangeManager.create_source_data(gl), params)
        mgr.wait_until_all_tasks_done(False)
        sms = [a for a in reg.get_assets_by_path(root, recursive=True) if str(a.asset_class_path.asset_name) == "StaticMesh"]
        if not sms:
            log(f"{name}: no static mesh")
            continue
        if str(sms[0].asset_name) != f"SM_{name}":
            EAS.rename_asset(str(sms[0].package_name), f"{root}/SM_{name}")
        sm = unreal.load_asset(f"{root}/SM_{name}")
        g = json.load(open(gl))
        images, textures = g.get("images", []), g.get("textures", [])
        n = 0
        for i, sl in enumerate(sm.static_materials):
            mat = next((m for m in g["materials"] if m["name"] == str(sl.material_slot_name)), None)
            if not mat:
                continue
            t = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
            key = images[textures[t["index"]]["source"]]["name"] if t else None
            mode = mat.get("alphaMode", "OPAQUE")
            if mode == "BLEND":
                mode = ue_materials.BLEND_MASTER.get(mat.get("extras", {}).get("jade_blend"), "BLEND")
            tex = unreal.load_asset(f"{root}/Textures/{key}") if key else None
            mi = ue_materials.make_instance(ms[mode], f"{root}/PopMaterials", "MI_" + str(sl.material_slot_name), tex, None,
                                            mat.get("alphaCutoff") if mode == "MASK" else None)
            unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "BakedLight", 1.0)
            EAS.save_loaded_asset(mi)
            sm.set_material(i, mi)
            n += 1
        sm.set_editor_property("nanite_settings", unreal.MeshNaniteSettings(enabled=False))
        EAS.save_loaded_asset(sm)
        unreal.EditorLoadingAndSavingUtils.save_dirty_packages(False, True)
        log(f"{name}: SM_{name}, {n} material slots")


if __name__ == "__main__":
    main()
