"""Master materials for imported levels and re-assignment of level meshes to them (runs inside the editor's Python).

Masters (created once, /Game/Pop/Materials/; rebuilt when VERSION changes):
  M_Pop_Opaque      Jade blend copy
  M_Pop_Masked      copy + alpha test: mask = alpha + 0.5 - AlphaCutoff (the game's alpha test value), two-sided
  M_Pop_Translucent alpha / premultiplied / dest-alpha blends: opacity = texture alpha, two-sided
  (translucent, additive and subtract masters are unlit: emissive = baked, BakedLight does not apply)
  M_Pop_Additive    add / glow: emissive * alpha added
  M_Pop_Subtract    sub, approximated with Modulate: dest * (1 - colour * alpha)
  Parameters: BaseTexture, Tint (untextured meshes use grey), VertexColorScale (2.0: Jade vertex colours are
  0x80 = full bright), FullLight (Jade colour op "full light": vertex colours ignored), AlphaCutoff (masked),
  BakedLight (0..1, default 1), scaled by MPC_PopRender.BakedMix on lit masters (v6: hybrid with Lumen).
  Lit masters (opaque, masked) also derive a surface from the texture: light parallax (BumpOffset on luminance),
  normal from the luminance gradient, roughness 0.95..0.7 and cavity AO from luminance, specular 0.3.
  Shading: baked = texture * vertex colour * VertexColorScale (the original game's look, from the per-instance
  RLI colours in COLOR_0). Emissive = baked * BakedLight, BaseColor = texture * (1 - BakedLight): BakedLight 1 shows
  the original lighting regardless of scene lights; 0 gives a plain lit material for Lumen (task 2.4).
  Meshes without COLOR_0 read vertex colour as white.

For a level: every material slot of every static mesh under /Game/Levels/<name>/StaticMeshes (Interchange names
the slot after the glTF material) gets MI_<glTF material name>, an instance of the master chosen from the glTF
alphaMode / extras.jade_blend / jade_colorop, saved under /Game/Levels/<name>/PopMaterials. Nanite is switched off
for meshes with translucent slots (Nanite does not render translucency). Material overrides that Interchange put on
the actors of /Game/Maps/<name> are removed. Textures are shared by all levels in /Game/Pop/Textures/<key>: the level's
own copies are moved there (first level that uses a texture) or deleted; Interchange's materials are deleted.

Headless:
  UnrealEditor-Cmd PopUnreal.uproject -run=pythonscript -script="/abs/tools/ue_materials.py [GLTF ...]"
GLTF defaults to <repo>/extracted/gltf/0101_Entree.gltf. Prints a one-line summary per level.
"""
import json
import os
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAT_DIR = "/Game/Pop/Materials"
TEX_DIR = "/Game/Pop/Textures"
MEL = unreal.MaterialEditingLibrary
EAS = unreal.EditorAssetLibrary
MODES = {"OPAQUE": ("M_Pop_Opaque", unreal.BlendMode.BLEND_OPAQUE),
         "MASK": ("M_Pop_Masked", unreal.BlendMode.BLEND_MASKED),
         "BLEND": ("M_Pop_Translucent", unreal.BlendMode.BLEND_TRANSLUCENT),
         "ADD": ("M_Pop_Additive", unreal.BlendMode.BLEND_ADDITIVE),
         "SUB": ("M_Pop_Subtract", unreal.BlendMode.BLEND_MODULATE),
         "CHAR": ("M_Pop_Character", unreal.BlendMode.BLEND_OPAQUE)}  # characters' opaque slots: skin / cloth
# Jade blend (glTF extras jade_blend) -> master; the rest of the alpha blends are plain translucency
BLEND_MASTER = {"add": "ADD", "glow": "ADD", "sub": "SUB"}
FULL_LIGHT = 4  # Jade colour op: ignore vertex lighting
VERSION = "pop-master-v8"  # bump to rebuild the masters


def log(msg):
    # unreal.log (Info) and print are not in a commandlet's log: also append to <repo>/scratch/ue/ue_materials.out
    unreal.log_warning("[ue_materials] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_materials.out"), "a") as f:
        f.write(msg + "\n")


def expr(m, cls, x, y, **props):
    e = MEL.create_material_expression(m, cls, x, y)
    for k, v in props.items():
        e.set_editor_property(k, v)
    return e


MPC_PATH = f"{MAT_DIR}/MPC_PopRender"
# render-wide switches (one place, no material rebuild): BakedMix = share of the game's baked vertex light kept as
# emissive on level surfaces (the rest is lit by Lumen GI + the game's lights); NormalStrength / Parallax = the
# texture-derived relief (kept low: the textures are 128..512 px with painted-in light)
MPC_DEFAULTS = {"BakedMix": 0.55, "NormalStrength": 2.0, "Parallax": 0.008}


def render_collection():
    if EAS.does_asset_exist(MPC_PATH):
        mpc = unreal.load_asset(MPC_PATH)
    else:
        mpc = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            "MPC_PopRender", MAT_DIR, unreal.MaterialParameterCollection, unreal.MaterialParameterCollectionFactoryNew())
    # keep existing parameters (their ids are what the masters reference); add missing ones only
    params = list(mpc.get_editor_property("scalar_parameters"))
    have = {str(p.get_editor_property("parameter_name")) for p in params}
    if all(k in have for k in MPC_DEFAULTS):
        return mpc
    for k, v in MPC_DEFAULTS.items():
        if k in have:
            continue
        p = unreal.CollectionScalarParameter()
        p.set_editor_property("parameter_name", k)
        p.set_editor_property("default_value", v)
        params.append(p)
    mpc.set_editor_property("scalar_parameters", params)
    EAS.save_loaded_asset(mpc)
    return mpc


def mpc_param(m, mpc, name, x, y):
    e = expr(m, unreal.MaterialExpressionCollectionParameter, x, y)
    e.set_editor_property("collection", mpc)
    e.set_editor_property("parameter_name", name)
    return e


def lum(m, src, x, y):
    w = expr(m, unreal.MaterialExpressionConstant3Vector, x - 150, y + 60, constant=unreal.LinearColor(0.3, 0.59, 0.11, 1))
    d = expr(m, unreal.MaterialExpressionDotProduct, x, y)
    MEL.connect_material_expressions(src, "RGB", d, "A")
    MEL.connect_material_expressions(w, "", d, "B")
    return d


def tex_sample(m, white, uv, x, y):
    t = expr(m, unreal.MaterialExpressionTextureSampleParameter2D, x, y, parameter_name="BaseTexture", texture=white)
    if uv is not None:
        MEL.connect_material_expressions(uv, "", t, "UVs")
    return t


def build_master(name, blend):
    path = f"{MAT_DIR}/{name}"
    if EAS.does_asset_exist(path):
        m = unreal.load_asset(path)
        if EAS.get_metadata_tag(m, "pop_version") == VERSION:
            return m
        MEL.delete_all_material_expressions(m)
    else:
        m = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, MAT_DIR, unreal.Material, unreal.MaterialFactoryNew())
    m.set_editor_property("blend_mode", blend)
    m.set_editor_property("used_with_skeletal_mesh", True)  # characters use the same masters
    m.set_editor_property("two_sided", blend != unreal.BlendMode.BLEND_OPAQUE)
    unlit = blend not in (unreal.BlendMode.BLEND_OPAQUE, unreal.BlendMode.BLEND_MASKED)
    if unlit:  # translucent / additive / modulate: baked look only (cheap, no scene lights or specular on them)
        m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)

    white = unreal.load_asset("/Engine/EngineResources/WhiteSquareTexture")
    mpc = render_collection()
    uv = None
    if not unlit:
        # light parallax: height = texture luminance at the base UV, BumpOffset shifts the UV toward the viewer
        h_tex = tex_sample(m, white, None, -2100, -600)
        h = lum(m, h_tex, -1850, -600)
        bump = expr(m, unreal.MaterialExpressionBumpOffset, -1650, -600)
        MEL.connect_material_expressions(h, "", bump, "Height")
        MEL.connect_material_expressions(mpc_param(m, mpc, "Parallax", -1850, -450), "", bump, "HeightRatioInput")
        uv = bump
    tex = tex_sample(m, white, uv, -900, 0)
    tint = expr(m, unreal.MaterialExpressionVectorParameter, -900, 300, parameter_name="Tint",
                default_value=unreal.LinearColor(1, 1, 1, 1))
    albedo = expr(m, unreal.MaterialExpressionMultiply, -600, 100)
    MEL.connect_material_expressions(tex, "RGB", albedo, "A")
    MEL.connect_material_expressions(tint, "", albedo, "B")

    vc = expr(m, unreal.MaterialExpressionVertexColor, -900, 500)
    vscale = expr(m, unreal.MaterialExpressionScalarParameter, -900, 700, parameter_name="VertexColorScale", default_value=2.0)
    light = expr(m, unreal.MaterialExpressionMultiply, -600, 500)
    MEL.connect_material_expressions(vc, "", light, "A")
    MEL.connect_material_expressions(vscale, "", light, "B")
    full = expr(m, unreal.MaterialExpressionScalarParameter, -900, 900, parameter_name="FullLight", default_value=0.0)
    lit = expr(m, unreal.MaterialExpressionLinearInterpolate, -450, 550)
    one = expr(m, unreal.MaterialExpressionConstant, -600, 650, r=1.0)
    MEL.connect_material_expressions(light, "", lit, "A")
    MEL.connect_material_expressions(one, "", lit, "B")
    MEL.connect_material_expressions(full, "", lit, "Alpha")
    light = lit
    baked = expr(m, unreal.MaterialExpressionMultiply, -350, 300)
    MEL.connect_material_expressions(albedo, "", baked, "A")
    MEL.connect_material_expressions(light, "", baked, "B")

    bl0 = expr(m, unreal.MaterialExpressionScalarParameter, -800, 800, parameter_name="BakedLight", default_value=1.0)
    bl = expr(m, unreal.MaterialExpressionMultiply, -600, 800)
    MEL.connect_material_expressions(bl0, "", bl, "A")
    MEL.connect_material_expressions(mpc_param(m, mpc, "BakedMix", -800, 900) if not unlit else
                                     expr(m, unreal.MaterialExpressionConstant, -800, 900, r=1.0), "", bl, "B")
    emis = expr(m, unreal.MaterialExpressionMultiply, -150, 300)
    MEL.connect_material_expressions(baked, "", emis, "A")
    MEL.connect_material_expressions(bl, "", emis, "B")
    inv = expr(m, unreal.MaterialExpressionOneMinus, -350, 800)
    MEL.connect_material_expressions(bl, "", inv, "")
    base = expr(m, unreal.MaterialExpressionMultiply, -150, 0)
    MEL.connect_material_expressions(albedo, "", base, "A")
    MEL.connect_material_expressions(inv, "", base, "B")

    if blend == unreal.BlendMode.BLEND_MODULATE:
        # Jade "sub" (dest - src) approximated as dest * (1 - src * alpha)
        sa = expr(m, unreal.MaterialExpressionMultiply, -150, -200)
        MEL.connect_material_expressions(baked, "", sa, "A")
        MEL.connect_material_expressions(tex, "A", sa, "B")
        inv2 = expr(m, unreal.MaterialExpressionOneMinus, 50, -200)
        MEL.connect_material_expressions(sa, "", inv2, "")
        MEL.connect_material_property(inv2, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    elif blend == unreal.BlendMode.BLEND_ADDITIVE:
        sa = expr(m, unreal.MaterialExpressionMultiply, -150, -200)
        MEL.connect_material_expressions(baked, "", sa, "A")
        MEL.connect_material_expressions(tex, "A", sa, "B")
        MEL.connect_material_property(sa, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    elif unlit:
        MEL.connect_material_property(baked, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    else:
        MEL.connect_material_property(base, "", unreal.MaterialProperty.MP_BASE_COLOR)
        MEL.connect_material_property(emis, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    if unlit:
        rough = expr(m, unreal.MaterialExpressionConstant, -150, 600, r=1.0)
        MEL.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
        spec = expr(m, unreal.MaterialExpressionConstant, -150, 700, r=0.0)  # the original has no specular
        MEL.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
    else:
        # surface from the texture itself (no new art): height = luminance; normal from its gradient (two extra
        # samples one texel step away), roughness 0.95 (dark, crevices) .. 0.7 (bright, worn tops), cavity AO
        h0 = lum(m, tex, -650, 1100)
        step = 1.0 / 512.0
        grads = []
        for i, off in enumerate(((step, 0.0), (0.0, step))):
            c = expr(m, unreal.MaterialExpressionConstant2Vector, -1650, 1200 + 200 * i, r=off[0], g=off[1])
            a = expr(m, unreal.MaterialExpressionAdd, -1450, 1200 + 200 * i)
            MEL.connect_material_expressions(uv, "", a, "A")
            MEL.connect_material_expressions(c, "", a, "B")
            t = tex_sample(m, white, a, -1250, 1200 + 200 * i)
            hi = lum(m, t, -950, 1200 + 200 * i)
            g = expr(m, unreal.MaterialExpressionSubtract, -750, 1200 + 200 * i)
            MEL.connect_material_expressions(h0, "", g, "A")
            MEL.connect_material_expressions(hi, "", g, "B")
            ks = expr(m, unreal.MaterialExpressionMultiply, -600, 1200 + 200 * i)
            MEL.connect_material_expressions(g, "", ks, "A")
            MEL.connect_material_expressions(mpc_param(m, mpc, "NormalStrength", -800, 1300 + 200 * i), "", ks, "B")
            grads.append(ks)
        xy = expr(m, unreal.MaterialExpressionAppendVector, -450, 1250)
        MEL.connect_material_expressions(grads[0], "", xy, "A")
        MEL.connect_material_expressions(grads[1], "", xy, "B")
        xyz = expr(m, unreal.MaterialExpressionAppendVector, -300, 1250)
        MEL.connect_material_expressions(xy, "", xyz, "A")
        MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -450, 1400, r=1.0), "", xyz, "B")
        nrm = expr(m, unreal.MaterialExpressionNormalize, -150, 1250)
        MEL.connect_material_expressions(xyz, "", nrm, "")
        MEL.connect_material_property(nrm, "", unreal.MaterialProperty.MP_NORMAL)
        rough = expr(m, unreal.MaterialExpressionLinearInterpolate, -150, 600)
        MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -350, 600, r=0.95), "", rough, "A")
        MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -350, 650, r=0.7), "", rough, "B")
        MEL.connect_material_expressions(h0, "", rough, "Alpha")
        spec = expr(m, unreal.MaterialExpressionConstant, -150, 700, r=0.3)
        if name == "M_Pop_Character":
            # the character textures are atlases (skin and clothes in one image): a per-pixel skin mask from the
            # texture colour (warm, r > g > b) drives subsurface scattering (Subsurface Profile: opacity = SSS
            # amount) and a smoother skin (roughness 0.5, specular 0.4); elsewhere cloth / leather: rough 0.9, spec 0.25
            m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_SUBSURFACE_PROFILE)
            skin = expr(m, unreal.MaterialExpressionCustom, -450, -900)
            ci = unreal.CustomInput()
            ci.set_editor_property("input_name", "C")
            skin.set_editor_property("inputs", [ci])
            skin.set_editor_property("output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT1)
            skin.set_editor_property("code", "return saturate((C.r - C.b - 0.08) * 6) * saturate((C.r - C.g + 0.02) * 20)"
                                             " * saturate((C.g - C.b) * 15) * saturate((C.r - 0.15) * 8);")
            MEL.connect_material_expressions(tex, "RGB", skin, "C")
            r2 = expr(m, unreal.MaterialExpressionLinearInterpolate, 0, 600)
            MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -150, 550, r=0.9), "", r2, "A")
            MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -150, 650, r=0.5), "", r2, "B")
            MEL.connect_material_expressions(skin, "", r2, "Alpha")
            rough = r2
            s2 = expr(m, unreal.MaterialExpressionLinearInterpolate, 0, 750)
            MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -150, 750, r=0.25), "", s2, "A")
            MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -150, 800, r=0.4), "", s2, "B")
            MEL.connect_material_expressions(skin, "", s2, "Alpha")
            spec = s2
            MEL.connect_material_property(skin, "", unreal.MaterialProperty.MP_OPACITY)
        MEL.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
        MEL.connect_material_property(spec, "", unreal.MaterialProperty.MP_SPECULAR)
        ao = expr(m, unreal.MaterialExpressionLinearInterpolate, -150, 900)
        MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -350, 900, r=0.6), "", ao, "A")
        MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -350, 950, r=1.0), "", ao, "B")
        sat = expr(m, unreal.MaterialExpressionSaturate, -350, 1000)
        sc = expr(m, unreal.MaterialExpressionMultiply, -500, 1000)
        MEL.connect_material_expressions(h0, "", sc, "A")
        MEL.connect_material_expressions(expr(m, unreal.MaterialExpressionConstant, -650, 1000, r=2.0), "", sc, "B")
        MEL.connect_material_expressions(sc, "", sat, "")
        MEL.connect_material_expressions(sat, "", ao, "Alpha")
        MEL.connect_material_property(ao, "", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    if blend == unreal.BlendMode.BLEND_MASKED:
        # mask = alpha + 0.5 - AlphaCutoff with clip 0.5: per-instance cutoff (the game's alpha test value)
        cut = expr(m, unreal.MaterialExpressionScalarParameter, -600, -300, parameter_name="AlphaCutoff", default_value=0.5)
        sub = expr(m, unreal.MaterialExpressionSubtract, -350, -250)
        MEL.connect_material_expressions(tex, "A", sub, "A")
        MEL.connect_material_expressions(cut, "", sub, "B")
        add = expr(m, unreal.MaterialExpressionAdd, -150, -250)
        half = expr(m, unreal.MaterialExpressionConstant, -350, -150, r=0.5)
        MEL.connect_material_expressions(sub, "", add, "A")
        MEL.connect_material_expressions(half, "", add, "B")
        MEL.connect_material_property(add, "", unreal.MaterialProperty.MP_OPACITY_MASK)
        m.set_editor_property("opacity_mask_clip_value", 0.5)
    elif blend == unreal.BlendMode.BLEND_TRANSLUCENT:
        MEL.connect_material_property(tex, "A", unreal.MaterialProperty.MP_OPACITY)
    MEL.recompile_material(m)
    EAS.set_metadata_tag(m, "pop_version", VERSION)
    EAS.save_loaded_asset(m)
    return m


def masters():
    return {mode: build_master(name, blend) for mode, (name, blend) in MODES.items()}


def make_instance(parent, folder, name, texture, tint, cutoff=None, full_light=False):
    path = f"{folder}/{name}"
    if EAS.does_asset_exist(path):
        mi = unreal.load_asset(path)
    else:
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            name, folder, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    MEL.set_material_instance_parent(mi, parent)
    if texture:
        MEL.set_material_instance_texture_parameter_value(mi, "BaseTexture", texture)
    if tint:
        MEL.set_material_instance_vector_parameter_value(mi, "Tint", unreal.LinearColor(*tint))
    if cutoff is not None:
        MEL.set_material_instance_scalar_parameter_value(mi, "AlphaCutoff", cutoff)
    MEL.set_material_instance_scalar_parameter_value(mi, "FullLight", 1.0 if full_light else 0.0)
    EAS.save_loaded_asset(mi)
    return mi


def shared_texture(root, key, moves):
    """Textures are shared by all levels in TEX_DIR/<key>: use it if an earlier level brought it, else move this
    level's copy there first (its only referencers are Interchange's materials, deleted in share_textures())."""
    shared = f"{TEX_DIR}/{key}"
    if not EAS.does_asset_exist(shared):
        EAS.rename_asset(f"{root}/Textures/{key}", shared)
        moves.append(shared)
    return unreal.load_asset(shared)


def share_textures(root, moves):
    """Delete Interchange's materials (no longer used) and the level's texture folder (duplicates, redirectors)."""
    for sub in ("Materials", "Textures"):
        if EAS.does_directory_exist(f"{root}/{sub}"):
            EAS.delete_directory(f"{root}/{sub}")
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(False, True)
    return len(moves)


def apply_level(gltf, ms):
    name = os.path.splitext(os.path.basename(gltf))[0]
    root = f"/Game/Levels/{name}"
    folder = f"{root}/PopMaterials"
    g = json.load(open(gltf))
    images = g.get("images", [])
    textures = g.get("textures", [])
    info = {}
    for mat in g.get("materials", []):
        pbr = mat.get("pbrMetallicRoughness", {})
        t = pbr.get("baseColorTexture")
        ex = mat.get("extras", {})
        mode = mat.get("alphaMode", "OPAQUE")
        if mode == "BLEND":
            mode = BLEND_MASTER.get(ex.get("jade_blend"), "BLEND")
        info[mat["name"]] = {"key": images[textures[t["index"]]["source"]]["name"] if t else None, "mode": mode,
                             "cutoff": mat.get("alphaCutoff") if mode == "MASK" else None,
                             "full": ex.get("jade_colorop") == FULL_LIGHT,
                             "tint": None if t else pbr.get("baseColorFactor")}
    cache, moves, stats = {}, [], {"meshes": 0, "slots": 0, "unmatched": 0, "nanite_off": 0}
    for path in EAS.list_assets(f"{root}/StaticMeshes", recursive=True, include_folder=False):
        sm = unreal.load_asset(path)
        if not isinstance(sm, unreal.StaticMesh):
            continue
        stats["meshes"] += 1
        changed, translucent = False, False
        for i, sl in enumerate(sm.get_editor_property("static_materials")):
            src = str(sl.get_editor_property("material_slot_name"))  # Interchange: slot name = glTF material name
            it = info.get(src)
            if it is None:
                stats["unmatched"] += 1
                continue
            translucent |= it["mode"] not in ("OPAQUE", "MASK")
            if src not in cache:
                texture = shared_texture(root, it["key"], moves) if it["key"] else None
                cache[src] = make_instance(ms[it["mode"]], folder, "MI_" + src, texture, it["tint"], it["cutoff"], it["full"])
            if sl.get_editor_property("material_interface") != cache[src]:
                sm.set_material(i, cache[src])  # (struct items of static_materials are copies)
                changed = True
            stats["slots"] += 1
        if translucent:
            ns = sm.get_editor_property("nanite_settings")
            if ns.get_editor_property("enabled"):
                ns.set_editor_property("enabled", False)
                sm.set_editor_property("nanite_settings", ns)
                stats["nanite_off"] += 1
                changed = True
        if changed:
            EAS.save_loaded_asset(sm)
    stats["actors"] = clear_overrides(name, root)
    stats["textures_new"] = share_textures(root, moves)
    log(f"{name}: {stats['meshes']} meshes, {stats['slots']} slots -> {len(cache)} instances, "
        f"{stats['unmatched']} unmatched slots, nanite off on {stats['nanite_off']} translucent meshes, "
        f"overrides cleared on {stats['actors']} actors, {stats['textures_new']} new shared textures")
    return stats


def clear_overrides(name, root):
    """Interchange also puts its materials on every actor's component as overrides; drop them so the mesh slots apply."""
    map_path = f"/Game/Maps/{name}"
    if not EAS.does_asset_exist(map_path):
        return 0
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    les.load_level(map_path)
    n = 0
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            if c.get_editor_property("override_materials"):
                c.set_editor_property("override_materials", [])
                n += 1
    if n:
        les.save_current_level()
    return n


def main(argv):
    gltfs = [os.path.abspath(a) for a in argv] or [os.path.join(REPO, "extracted/gltf/0101_Entree.gltf")]
    ms = masters()
    log("masters ready: " + ", ".join(m.get_name() for m in ms.values()))
    for gl in gltfs:
        apply_level(gl, ms)


if __name__ == "__main__":  # (tools/ue_batch.py imports this module)
    main(sys.argv[1:])
