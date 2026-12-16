"""Characters for gameplay (runs inside the editor's Python): Prince (player) and enemies.

Per character in CHARS:
1. Interchange import of extracted/characters/<Name>.gltf into /Game/Pop/Characters/<Name> (skeletal mesh SK_<Name>,
   skeleton, animation sequences <Name>act_NNN) -- skipped when the skeletal mesh exists (--reimport forces it).
2. Material slots -> instances of the Pop masters, lit (BakedLight 0): characters are lit by the level's lights.
3. Clips used in C++ play in place (root motion off, root locked; the capsule is moved by CharacterMovement or the
   traversal code). BS_Locomotion: BlendSpace1D over Speed (cm/s) with the character's locomotion clips; clip speeds
   measured from the root-motion channel (tools/research/clip_motion.py).
Clip choice: Prince from the AI behaviours (ACTActionSet(N) = act_N); enemies from root motion (see CHARS comments).

Usage (headless, via tools/ue_run.sh): ue_characters.py [NAME ...] [--reimport]   (default: all)
Summary in <repo>/scratch/ue/ue_prince.out.
"""
import os
import sys

import json

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ue_materials  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEST = "/Game/Pop/Characters"
ROOT = f"{DEST}/Prince"  # current character (set per character in main)
EAS = unreal.EditorAssetLibrary
CHARS = {
    # idle 001, walk 003 (0.77 m/s), jog 006 (3.25), run 004 (5.17); traversal (PopTraversal.cpp, AI Walling/LedgeHang);
    # combat (AI combat function 057ccb6e): attacks 547/557/565, side dodges 469/474, stance steps 580-583, block 434
    "Prince": {"max_speed": 520.0,
               "loco": [("act_001", 0.0), ("act_003", 77.0), ("act_006", 325.0), ("act_004", 517.0)],
               "lock": ["act_077_0", "act_077_1", "act_078_0", "act_078_1", "act_083", "act_093", "act_094", "act_095",
                        "act_096", "act_107", "act_108", "act_117", "act_118", "act_547_0", "act_557_0", "act_565_0",
                        "act_469", "act_474", "act_434_0", "act_444",
                        # context kits: column, rope, ladder, beam, swing pole (PopTraversal.cpp)
                        "act_225", "act_228", "act_229", "act_230", "act_232_0", "act_236", "act_250", "act_252",
                        "act_256", "act_257_1", "act_284", "act_286", "act_292", "act_303", "act_323", "act_328",
                        "act_348_0", "act_348_2", "act_277", "act_278", "act_279"]},
    # sand creature: idle 000, walk 001 (1.03 m/s), run 003 (1.9 m/s); attacks 050 / 120 (small forward step),
    # hit 023 (step back), knock back 074, death 007_0 (falls back and sinks)
    "SandMan_01": {"max_speed": 190.0,
                   "loco": [("act_000", 0.0), ("act_001", 103.0), ("act_003", 188.0)],
                   "lock": ["act_050", "act_120", "act_023", "act_074", "act_007_0", "act_004_0"]},
}


def _humanoid(walk, run, walk_clip=True):
    """Sand creatures and palace guards share the kit layout of SandMan_01 (idle 000, walk 001, run 003, attacks
    050 / 120, hit 023, death 007_0); speeds measured from root motion (clip_motion.py). SandHero / SandKing have
    no walk clip."""
    loco = [("act_000", 0.0)] + ([("act_001", walk)] if walk_clip else []) + [("act_003", run)]
    return {"max_speed": run, "loco": loco, "lock": ["act_050", "act_120", "act_023", "act_007_0"]}


# enemy types released by the level spawners (AI model Spawn, links ACT_<type>; extracted/gameplay/<world>.json)
CHARS.update({
    "SandMan_02": _humanoid(65.0, 188.0), "SandMan_03": _humanoid(103.0, 188.0),
    "SandWarrior_01": _humanoid(127.0, 216.0), "SandGuard_02": _humanoid(127.0, 216.0),
    "SandForgeron_01": _humanoid(127.0, 216.0), "SandCourtesan_01": _humanoid(127.0, 183.0),
    "SandEunuch_01": _humanoid(103.0, 219.0), "SandHero_01": _humanoid(0, 217.0, False),
    "SandKing": _humanoid(0, 217.0, False),
    "IndianMan_01": _humanoid(166.0, 384.0), "IndianGuard_01": _humanoid(92.0, 385.0),
    # scarab swarm: one crawl cycle (0.96 m/s); sand bird: hover 000, flap / dive 001
    "SandScarabe": {"max_speed": 96.0, "loco": [("act_000", 0.0), ("act_001", 96.0)], "lock": []},
    # boss (AI Vizier_Boss): wait 003, navigation 054 (no root motion: speed estimated), attacks 024 / 025, range 027,
    # defend 035, stun 043, death 045 -> 051
    "Vizier": {"max_speed": 150.0, "loco": [("act_003", 0.0), ("act_054", 150.0)],
               "lock": ["act_024", "act_025", "act_027", "act_029", "act_035", "act_043", "act_045", "act_051"]},
    "SandBird_01": {"max_speed": 200.0, "loco": [("act_000", 0.0), ("act_001", 200.0)], "lock": ["act_023"]},
})


def log(msg):
    unreal.log_warning("[ue_prince] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_prince.out"), "a") as f:
        f.write(msg + "\n")


def find(cls_name):
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    return [a for a in reg.get_assets_by_path(ROOT, recursive=True) if str(a.asset_class_path.asset_name) == cls_name]


def import_char(name, force):
    if find("SkeletalMesh") and not force:
        return
    if force and EAS.does_directory_exist(ROOT):
        EAS.delete_directory(ROOT)
    mgr = unreal.InterchangeManager.get_interchange_manager_scripted()
    src = unreal.InterchangeManager.create_source_data(os.path.join(REPO, f"extracted/characters/{name}.gltf"))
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


def assign_materials(sk, name, gltf=None, baked=0.0):
    """Slots -> instances of the Pop masters (lit: BakedLight 0, the character is lit by the level's lights;
    scene objects keep the level's baked vertex light: baked=1)."""
    g = json.load(open(gltf or os.path.join(REPO, f"extracted/characters/{name}.gltf")))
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
        if mode == "OPAQUE" and baked == 0.0:
            mode = "CHAR"  # skin / cloth shading (lit characters; scene objects keep the level master)
        tex = unreal.load_asset(f"{tex_dir}/{key}") if key else None
        mi = ue_materials.make_instance(ms[mode], f"{ROOT}/PopMaterials", "MI_" + name, tex, None,
                                        mat.get("alphaCutoff") if mode == "MASK" else None)
        unreal.MaterialEditingLibrary.set_material_instance_scalar_parameter_value(mi, "BakedLight", baked)
        EAS.save_loaded_asset(mi)
        sl.set_editor_property("material_interface", mi)
        mats[i] = sl
        n += 1
    sk.set_editor_property("materials", mats)
    EAS.save_loaded_asset(sk)
    log(f"materials: {n}/{len(mats)} slots -> Pop masters (lit)")


def setup(name, cfg, force):
    global ROOT
    ROOT = f"{DEST}/{name}"
    import_char(name, force)
    sks = find("SkeletalMesh")
    log(f"{name}: skeletal meshes: " + ", ".join(f"{a.package_name}" for a in sks))
    log(f"{name}: animations: {len(find('AnimSequence'))}, skeletons: {len(find('Skeleton'))}")
    if not sks:
        return
    sk = unreal.load_asset(str(sks[0].package_name))
    if str(sks[0].asset_name) != f"SK_{name}":
        EAS.rename_asset(str(sks[0].package_name), f"{ROOT}/SK_{name}")
        sk = unreal.load_asset(f"{ROOT}/SK_{name}")
    assign_materials(sk, name)
    samples, locked = [], 0
    for clip, speed in cfg["loco"]:
        seq = anim(clip)
        if not seq:
            log(f"{name}: missing clip {clip}")
            continue
        samples.append((seq, speed))
    for clip in [c for c, _ in cfg["loco"]] + cfg["lock"]:
        seq = anim(clip)
        if seq:
            seq.set_editor_property("enable_root_motion", False)
            seq.set_editor_property("force_root_lock", True)
            EAS.save_loaded_asset(seq)
            locked += 1
    log(f"{name}: clips root-locked: {locked}/{len(cfg['loco']) + len(cfg['lock'])}")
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
    p0.set_editor_property("max", cfg["max_speed"])
    p0.set_editor_property("grid_num", 4)
    params[0] = p0
    bs.set_editor_property("blend_parameters", params)
    bs.set_editor_property("sample_data", [unreal.BlendSample(animation=s, sample_value=unreal.Vector(v, 0, 0)) for s, v in samples])
    EAS.save_loaded_asset(bs)
    got = bs.get_editor_property("sample_data")
    log(f"{name}: BS_Locomotion {len(got)} samples " + ", ".join(f"{s.animation.get_name()}@{s.sample_value.x:.0f}" for s in got))


def main(argv):
    names = [a for a in argv if not a.startswith("--")] or list(CHARS)
    for n in names:
        setup(n, CHARS[n], "--reimport" in argv)


if __name__ == "__main__":
    main(sys.argv[1:])
