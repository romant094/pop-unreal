"""Prince for the player character (runs inside the editor's Python).

1. Interchange import of extracted/characters/Prince.gltf into /Game/Pop/Characters/Prince (skeletal mesh, skeleton,
   653 animation sequences act_NNN) -- skipped when the skeletal mesh already exists (pass --reimport to force).
2. Locomotion clips (in place: root motion off, root locked; CharacterMovement moves the capsule):
   idle act_001 (0 m/s), walk act_003 (0.77 m/s), jog act_006 (3.25 m/s), run act_004 (5.17 m/s); clip speeds
   measured from the root-motion channel. BS_Locomotion: BlendSpace1D over Speed (cm/s) 0..520 with these samples.
APopCharacter loads SK_Prince / BS_Locomotion from these paths (see PopCharacter.cpp).

Usage (headless, via tools/ue_run.sh): ue_prince.py [--reimport]    Summary in <repo>/scratch/ue/ue_prince.out.
"""
import os
import sys

import json

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ue_materials  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = "/Game/Pop/Characters"
ROOT = f"{DEST}/Prince"
EAS = unreal.EditorAssetLibrary
LOCO = [("act_001", 0.0), ("act_003", 77.0), ("act_006", 325.0), ("act_004", 517.0)]
# traversal clips (PopTraversal.cpp; numbers from the Prince AI behaviours): played in place, capsule moved in C++
PARKOUR = ["act_077_0", "act_077_1", "act_078_0", "act_078_1", "act_083", "act_093", "act_094", "act_095", "act_096",
           "act_107", "act_108", "act_117", "act_118"]


def log(msg):
    unreal.log_warning("[ue_prince] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_prince.out"), "a") as f:
        f.write(msg + "\n")


def find(cls_name):
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    return [a for a in reg.get_assets_by_path(ROOT, recursive=True) if str(a.asset_class_path.asset_name) == cls_name]


def import_prince(force):
    if find("SkeletalMesh") and not force:
        return
    if force and EAS.does_directory_exist(ROOT):
        EAS.delete_directory(ROOT)
    mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
    src = unreal.InterchangeManager.create_source_data(os.path.join(REPO, "extracted/characters/Prince.gltf"))
    params = unreal.ImportAssetParameters()
    params.is_automated = True
    params.replace_existing = True
    # the glTF has one skin for all parts, so Interchange's default (combine by skeleton) gives one skeletal mesh
    mgr.import_asset(DEST, src, params)
    mgr.wait_until_all_tasks_done(False)
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(False, True)


def anim(name):
    for a in find("AnimSequence"):
        if str(a.asset_name).endswith(name):  # Interchange names clips <glTF scene><clip>, e.g. Princeact_001
            return unreal.load_asset(str(a.package_name))
    return None


def assign_materials(sk):
    """Slots -> instances of the Pop masters (lit: BakedLight 0, the character is lit by the level's lights)."""
    g = json.load(open(os.path.join(REPO, "extracted/characters/Prince.gltf")))
    images, textures = g.get("images", []), g.get("textures", [])
    ms = ue_materials.masters()
    tex_dir = f"{ROOT}/Textures"
    mats = sk.get_editor_property("materials")
    n = 0
    for i, sl in enumerate(mats):
        name = str(sl.get_editor_property("material_slot_name"))
        mat = next((m for m in g["materials"] if m["name"] == name), None)
        if not mat:
            continue
        t = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
        key = images[textures[t["index"]]["source"]]["name"] if t else None
        mode = mat.get("alphaMode", "OPAQUE")
        if mode == "BLEND":
            mode = ue_materials.BLEND_MASTER.get(mat.get("extras", {}).get("jade_blend"), "BLEND")
        tex = unreal.load_asset(f"{tex_dir}/{key}") if key else None
        mi = ue_materials.make_instance(ms[mode], f"{ROOT}/PopMaterials", "MI_" + name, tex, None,
                                        mat.get("alphaCutoff") if mode == "MASK" else None)
        unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "BakedLight", 0.0)
        EAS.save_loaded_asset(mi)
        sl.set_editor_property("material_interface", mi)
        mats[i] = sl
        n += 1
    sk.set_editor_property("materials", mats)
    EAS.save_loaded_asset(sk)
    log(f"materials: {n}/{len(mats)} slots -> Pop masters (lit)")


def main(argv):
    import_prince("--reimport" in argv)
    sks = find("SkeletalMesh")
    log("skeletal meshes: " + ", ".join(f"{a.package_name}" for a in sks))
    log(f"animations: {len(find('AnimSequence'))}, skeletons: {len(find('Skeleton'))}")
    if not sks:
        return
    sk = unreal.load_asset(str(sks[0].package_name))
    if str(sks[0].asset_name) != "SK_Prince":
        EAS.rename_asset(str(sks[0].package_name), f"{ROOT}/SK_Prince")
        sk = unreal.load_asset(f"{ROOT}/SK_Prince")
    assign_materials(sk)
    samples = []
    for name, speed in LOCO:
        seq = anim(name)
        if not seq:
            log("missing clip " + name)
            continue
        seq.set_editor_property("enable_root_motion", False)
        seq.set_editor_property("force_root_lock", True)
        EAS.save_loaded_asset(seq)
        samples.append((seq, speed))
    locked = 0
    for name in PARKOUR:
        seq = anim(name)
        if seq:
            seq.set_editor_property("enable_root_motion", False)
            seq.set_editor_property("force_root_lock", True)
            EAS.save_loaded_asset(seq)
            locked += 1
    log(f"traversal clips root-locked: {locked}/{len(PARKOUR)}")
    path = f"{ROOT}/BS_Locomotion"
    if EAS.does_asset_exist(path):
        bs = unreal.load_asset(path)
    else:
        f = unreal.BlendSpaceFactory1D()
        f.set_editor_property("target_skeleton", sk.skeleton)
        bs = unreal.AssetToolsHelpers.get_asset_tools().create_asset("BS_Locomotion", ROOT, unreal.BlendSpace1D, f)
    params = bs.get_editor_property("blend_parameters")
    p0 = params[0]
    p0.set_editor_property("display_name", "Speed")
    p0.set_editor_property("min", 0.0)
    p0.set_editor_property("max", 520.0)
    p0.set_editor_property("grid_num", 4)
    params[0] = p0
    bs.set_editor_property("blend_parameters", params)
    bs.set_editor_property("sample_data", [unreal.BlendSample(animation=s, sample_value=unreal.Vector(v, 0, 0)) for s, v in samples])
    EAS.save_loaded_asset(bs)
    got = bs.get_editor_property("sample_data")
    log(f"BS_Locomotion: {len(got)} samples " + ", ".join(f"{s.animation.get_name()}@{s.sample_value.x:.0f}" for s in got))


if __name__ == "__main__":
    main(sys.argv[1:])
