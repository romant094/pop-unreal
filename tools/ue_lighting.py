"""Lights, fog and exposure for imported level maps from extracted/scene/<world>.json (runs inside the editor's Python).

Per map /Game/Maps/<world> (actors tagged "pop_lighting", outliner folder PopLighting; replaced on every run):
  omni -> PointLight, spot -> SpotLight, direct -> DirectionalLight, the map's own (object) ambient -> SkyLight
  (uniform grey cube, colour from the game), the map's own fog -> ExponentialHeightFog, plus an unbound PostProcessVolume with manual exposure.
Why: level surfaces already carry the game's baked lighting (vertex colours, materials with BakedLight = 1 render it
as emissive), so exposure must be fixed (auto exposure blows emissive out). The game's lights matter for dynamic
objects (characters) and for the Lumen mode (BakedLight = 0). All lights are movable, without shadows (thousands of
small omni lights in the game; shadows can be enabled per light later).
Units: Jade metres Z-up -> UE cm: (100x, -100y, 100z). Jade lights shine along the object's -Z axis.
Intensity (manual exposure, EV 0 -> luminance 1 = white; Jade doubles light, colour 0.5 = white): directional lux =
2 pi * intensity; point/spot candela = 2 pi * intensity * max(near, 1 m)^2; sky = 2 * intensity / cube radiance (full intensity inside "near", attenuation radius = "far").
Fog: Jade linear fog start/end -> start distance and a density that reaches ~95% at "end".

Usage (headless, via tools/ue_run.sh): ue_lighting.py [NAME ...]   (default: every map with a scene JSON)
Summary per map in <repo>/scratch/ue/ue_lighting.out.
"""
import glob
import json
import math
import os
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = "pop_lighting"
EAS = unreal.EditorAssetLibrary
FOG_K = float(os.environ.get("POP_FOG_K", "3.0"))  # density * span (m); tuned on 0101_Entree screenshots
# uniform linear grey cube (radiance 0.773, read from its HDR export): the Jade ambient is a uniform light
AMBIENT_CUBEMAP = "/Engine/EngineResources/GrayLightTextureCube"
AMBIENT_CUBE_RADIANCE = 0.773
# Jade light convention: colour 0.5 = full white (vertex colours / lights are doubled, 0x80 = 1.0)
JADE_LIGHT_SCALE = 2.0
EXPOSURE_BIAS = float(os.environ.get("POP_EV_BIAS", "-0.5"))  # hybrid baked + Lumen is brighter than baked alone
WARM = float(os.environ.get("POP_WARM", "0.75"))  # owner: warm palette, no blue sky / fog cast
VOLFOG_K = float(os.environ.get("POP_VOLFOG_K", "0.6"))  # volumetric fog extinction scale


def log(msg):
    unreal.log_warning("[ue_lighting] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_lighting.out"), "a") as f:
        f.write(msg + "\n")


def ue_pos(p):
    return unreal.Vector(p[0] * 100, -p[1] * 100, p[2] * 100)


def ue_dir_rot(axis_z):
    d = unreal.Vector(-axis_z[0], axis_z[1], -axis_z[2])  # -Z in Jade space, then y flipped for UE
    return unreal.MathLibrary.make_rot_from_x(d)


def color(c):
    return unreal.Color(r=round(c[0] * 255), g=round(c[1] * 255), b=round(c[2] * 255), a=255)


def warm(c, k=None):
    """Owner's warm grade: blend a game colour toward warm sand of the same brightness (k = WARM)."""
    k = WARM if k is None else k
    y = 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2]
    sand = (y * 1.12, y * 0.98, y * 0.80)
    return [min(1.0, (1 - k) * a + k * b) for a, b in zip(c[:3], sand)]


def spawn(eas, cls, loc, rot, label):
    a = eas.spawn_actor_from_class(cls, loc, rot or unreal.Rotator(0, 0, 0))
    a.set_actor_label(label)
    a.tags = [TAG]
    a.set_folder_path("PopLighting")
    return a


def setup_light(comp, l, intensity, unit=None):
    comp.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    comp.set_editor_property("light_color", color(l["color"]))
    if unit is not None:
        comp.set_editor_property("intensity_units", unit)
    comp.set_editor_property("intensity", intensity)
    comp.set_editor_property("cast_shadows", False)


def apply_map(name):
    scene = os.path.join(REPO, "extracted", "scene", name + ".json")
    map_path = "/Game/Maps/" + name
    if not (os.path.exists(scene) and EAS.does_asset_exist(map_path)):
        return None
    d = json.load(open(scene))
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    les.load_level(map_path)
    old = [a for a in eas.get_all_level_actors() if TAG in [str(t) for t in a.tags]]
    if old:
        eas.destroy_actors(old)
    n = {"point": 0, "spot": 0, "directional": 0, "sky": 0, "fog": 0}
    # the map's own ambient light, preferably the one for objects ("..._AmbObj"); the light list also holds the
    # neighbouring worlds' lights, and their ambient often comes first
    ambients = [l for l in d["lights"] if l["type"] == "ambient"]
    own = [l for l in ambients if l["name"].startswith(name)] or ambients
    amb = next((l for l in own if "obj" in l["name"].lower()), own[0] if own else None)
    for i, l in enumerate(d["lights"]):
        label = f"L_{l['name'] or i}"
        near = max(l["near"], 1.0)
        if l["type"] == "omni":
            a = spawn(eas, unreal.PointLight, ue_pos(l["position"]), None, label)
            c = a.point_light_component
            setup_light(c, l, JADE_LIGHT_SCALE * math.pi * l["intensity"] * near * near, unreal.LightUnits.CANDELAS)
            c.set_editor_property("attenuation_radius", max(l["far"], l["near"]) * 100)
            n["point"] += 1
        elif l["type"] == "spot":
            a = spawn(eas, unreal.SpotLight, ue_pos(l["position"]), ue_dir_rot(l["axis_z"]), label)
            c = a.spot_light_component
            setup_light(c, l, JADE_LIGHT_SCALE * math.pi * l["intensity"] * near * near, unreal.LightUnits.CANDELAS)
            c.set_editor_property("attenuation_radius", max(l["far"], l["near"]) * 100)
            c.set_editor_property("inner_cone_angle", math.degrees(l["spot_inner"]))
            c.set_editor_property("outer_cone_angle", max(math.degrees(l["spot_outer"]), math.degrees(l["spot_inner"]) + 1))
            n["spot"] += 1
        elif l["type"] == "direct":
            a = spawn(eas, unreal.DirectionalLight, ue_pos(l["position"]), ue_dir_rot(l["axis_z"]), label)
            setup_light(a.light_component, l, JADE_LIGHT_SCALE * math.pi * l["intensity"])
            # the game's sun / moon: soft virtual shadows, light shafts (god rays) and volumetric scattering
            dc = a.light_component
            dc.set_editor_property("cast_shadows", True)
            dc.set_editor_property("light_source_angle", 1.5)
            dc.set_editor_property("enable_light_shaft_bloom", True)
            dc.set_editor_property("bloom_scale", 0.15)
            dc.set_editor_property("volumetric_scattering_intensity", 1.5)
            n["directional"] += 1
        elif l is amb:  # one sky light per map: uniform, colour of the map's object ambient
            a = spawn(eas, unreal.SkyLight, ue_pos(l["position"]), None, label)
            c = a.light_component
            c.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
            c.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
            cube = unreal.load_asset(AMBIENT_CUBEMAP)
            if cube:
                c.set_editor_property("cubemap", cube)
            c.set_editor_property("light_color", color(warm(l["color"])))
            c.set_editor_property("intensity", JADE_LIGHT_SCALE * l["intensity"] / AMBIENT_CUBE_RADIANCE)
            n["sky"] += 1
    fogs = [f for f in d["fog"] if f["name"].startswith(name)] or d["fog"]  # the map's own fog, not a neighbour's
    if fogs:
        f = fogs[0]
        a = spawn(eas, unreal.ExponentialHeightFog, ue_pos(f["position"]), None, "FOG_" + (f["name"] or "0"))
        c = a.component
        span = max(f["end"] - f["start"], 1.0)
        c.set_editor_property("start_distance", f["start"] * 100)
        c.set_editor_property("fog_density", FOG_K / span)
        c.set_editor_property("fog_height_falloff", 0.0001)
        c.set_editor_property("fog_max_opacity", 1.0)
        fc = warm(f["color"], min(1.0, WARM * 1.4))  # warm sandy haze
        c.set_editor_property("fog_inscattering_luminance", unreal.LinearColor(*fc, 1.0))
        # volumetric fog from the same game fog (colour as albedo, a fraction of the density): light shafts of the
        # game's lights through it; the distance part stays the exponential fog above
        c.set_editor_property("enable_volumetric_fog", True)
        c.set_editor_property("volumetric_fog_albedo", unreal.Color(*[int(255 * min(1.0, x)) for x in fc], 255))
        c.set_editor_property("volumetric_fog_extinction_scale", VOLFOG_K)
        c.set_editor_property("volumetric_fog_scattering_distribution", 0.4)
        c.set_editor_property("volumetric_fog_distance", min(f["end"] * 100, 6000.0))
        n["fog"] = 1
    ppv = spawn(eas, unreal.PostProcessVolume, unreal.Vector(0, 0, 0), None, "PP_PopExposure")
    ppv.set_editor_property("unbound", True)
    pps = ppv.get_editor_property("settings")
    for k, v in (("override_auto_exposure_method", True), ("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                 ("override_auto_exposure_apply_physical_camera_exposure", True),
                 ("auto_exposure_apply_physical_camera_exposure", False),
                 ("override_auto_exposure_bias", True), ("auto_exposure_bias", EXPOSURE_BIAS),
                 # post (UE's filmic tonemapper = ACES fit): soft bloom on the game's glows, SSAO on top of Lumen
                 ("override_bloom_intensity", True), ("bloom_intensity", 0.45),
                 ("override_bloom_threshold", True), ("bloom_threshold", 1.0),
                 ("override_ambient_occlusion_intensity", True), ("ambient_occlusion_intensity", 0.45),
                 ("override_ambient_occlusion_radius", True), ("ambient_occlusion_radius", 120.0),
                 ("override_dynamic_global_illumination_method", True),
                 ("dynamic_global_illumination_method", unreal.DynamicGlobalIlluminationMethod.LUMEN),
                 ("override_reflection_method", True), ("reflection_method", unreal.ReflectionMethod.LUMEN),
                 ("override_lumen_final_gather_quality", True), ("lumen_final_gather_quality", 1.5),
                 ("override_film_toe", True), ("film_toe", 0.55),
                 ("override_vignette_intensity", True), ("vignette_intensity", 0.25),
                 # warm grade: white balance warmer than D65, shadows lifted to neutral-warm, slight warm gain
                 ("override_white_temp", True), ("white_temp", 6500 + 1400 * WARM),
                 ("override_white_tint", True), ("white_tint", 0.02),
                 ("override_color_gain_shadows", True), ("color_gain_shadows", unreal.Vector4(1.04, 1.0, 0.93, 1.0)),
                 ("override_color_gain_midtones", True), ("color_gain_midtones", unreal.Vector4(1.03, 1.0, 0.96, 1.0)),
                 ("override_color_saturation", True), ("color_saturation", unreal.Vector4(1.0, 1.0, 1.0, 1.05))):
        pps.set_editor_property(k, v)
    ppv.set_editor_property("settings", pps)
    les.save_current_level()
    log(f"{name}: " + ", ".join(f"{k} {v}" for k, v in n.items()) + f" (game fogs {len(d['fog'])})")
    return n


def main(argv):
    names = argv or sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(REPO, "extracted/scene/*.json")))
    done = 0
    for nm in names:
        try:
            done += apply_map(nm) is not None
        except Exception as e:  # keep going
            log(f"{nm}: FAIL {type(e).__name__}: {e}")
    log(f"total: {done} maps lit")


if __name__ == "__main__":
    main(sys.argv[1:])
