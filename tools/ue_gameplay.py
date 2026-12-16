"""Place gameplay objects (APopGameplayObject, Phase 3.5) in imported maps (runs inside the editor's Python).

Input: extracted/gameplay/<world>.json (tools/gameplay_objects.py: objects with an AI instance, model, transform,
links) and extracted/collision/<world>_zones.json (zone boxes for sizes). Classification (AI model + name keywords,
see KINDS): breakables, spikes, blades, saws, hurt / kill zones, doors, pressure plates, levers, poles, portals to
other maps, checkpoints, enemy spawners (AI model Spawn), tutorial hint zones (AI model Tutorial); climbables from extracted/gameplay/<world>_climb.json
(tools/climbables.py: ladders, columns, ropes, horizontal bars -> Pole) with their segment. The visual actor (<name>_gao) and the game collision actor (COL_<name>) of each object get
the tag "obj:<name>" so the C++ object can move / hide them. Actors are tagged "pop_gameplay" (folder PopGameplay)
and replaced on every run.

Usage (headless, via tools/ue_run.sh): ue_gameplay.py [WORLD ...]   (default 0101_Entree; "all" = every map)
Summary in <repo>/scratch/ue/ue_gameplay.out.
"""
import glob
import json
import math
import os
import re
import sys

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAG = "pop_gameplay"
EAS = unreal.EditorAssetLibrary
K = unreal.PopObjectKind

# enemy characters imported by ue_characters.py (APopEnemy type table)
ENEMY_TYPES = {"SandMan_01", "SandMan_02", "SandMan_03", "SandWarrior_01", "SandGuard_02", "SandForgeron_01",
               "SandCourtesan_01", "SandEunuch_01", "SandHero_01", "SandKing", "IndianMan_01", "IndianGuard_01",
               "SandScarabe", "SandBird_01", "Vizier"}
ENEMY_ALIAS = {"Vizier_Fight": "Vizier"}
BOSSES = {"Vizier"}  # the boss fight actor uses the Vizier character

# (regex on the object name, kind, default half extent cm) -- first match wins; IO model only unless noted
KINDS = [
    (r"DeathTrap|Deathtrap", "KILL_ZONE", (300, 300, 300)),
    (r"HurtTrap", "HURT_ZONE", (150, 150, 150)),
    (r"Spike|Pics", "SPIKES", (120, 120, 80)),
    (r"SpinBlade|RotClaw|RotatingClaw|WallBlade", "BLADE", (150, 150, 120)),
    (r"ScieMur", "SAW", (150, 60, 120)),
    (r"Dalle", "PLATE", (100, 100, 40)),
    (r"Manivelle|Levier|Lever", "LEVER", (80, 80, 100)),
    (r"Grille|PorteDefcon|GrandeDefcon|Porte|Door", "DOOR", (150, 60, 200)),
    (r"Pole\d", "POLE", (60, 60, 60)),
    (r"[Ff]ontaine|Fountain", "FOUNTAIN", (180, 180, 150)),
    (r"SandCloud", "SAND_CLOUD", (150, 150, 150)),
    (r"OBJ_Bloc_|PushCaisse|Pushpull_bloc|MirrorPush", "PUSH_BLOCK", (100, 100, 100)),
    (r"BREAK|Break|Baril|baril|_bar@|coffre|support|brasero|Barrel|BANC|Banc", "BREAKABLE", (60, 60, 60)),
]


def log(msg):
    unreal.log_warning("[ue_gameplay] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_gameplay.out"), "a") as f:
        f.write(msg + "\n")


# trap cycle time / start delay from the traps' AI instance variables (tools/trap_timings.py)
_TT = os.path.join(REPO, "extracted", "gameplay", "_trap_timings.json")
TIMINGS = json.load(open(_TT)) if os.path.exists(_TT) else {}

# scripted volleys (tools/volleys.py)
_VO = os.path.join(REPO, "extracted", "gameplay", "_volleys.json")
VOLLEYS = json.load(open(_VO)) if os.path.exists(_VO) else {}

# users of the AI model IO_BreakableGround (crumbling floors / ledges): their links are the falling pieces
_DUMP = os.path.join(REPO, "extracted", "ai", "dump", "_index.json")
BREAK_GROUND = set(json.load(open(_DUMP))["IO_080013e3"]["users"]) if os.path.exists(_DUMP) else set()


# scene objects of the scripted events (tools/scene_anims.py)
_SC = os.path.join(REPO, "extracted", "scenes", "_scenes.json")
SCENES = {sc["name"] for sc in json.load(open(_SC))} if os.path.exists(_SC) else set()


def classify(o, maps):
    n, m = o["name"], o["model"]
    if m in ("GenericScriptedEvent", "Sector") and SCENES.intersection(o["links"]):
        return "SCRIPTED_EVENT", (400, 400, 300), ""
    if n in VOLLEYS and VOLLEYS[n].get("target") and VOLLEYS[n].get("template"):
        return "VOLLEY", (50, 50, 50), ""
    if n in BREAK_GROUND:
        return "FALLING_GROUND", (50, 50, 50), ""
    if m == "Portal":
        mm = re.search(r"Portal_(.+)$", n)
        if mm and mm.group(1) in maps:
            return "PORTAL", (200, 200, 200), mm.group(1)
        return None
    if m == "Sector" and "Checkpoint" in n:
        return "CHECKPOINT", (200, 200, 200), ""
    if m == "Tutorial":  # hint zone: topic = name after TUT_ / TUTG_ (PopTutorial.h)
        mm = re.search(r"TUTG?_(.+)$", n)
        return ("TUTORIAL", (300, 300, 250), mm.group(1)) if mm else None
    if m == "Sector" and any("CAMCUTMAN" in l for l in o["links"]):  # zone that starts a cut-scene manager
        return "CUT_ZONE", (300, 300, 250), ""
    if m == "Spawn":
        return "SPAWNER", (1200, 1200, 400), ""  # releases sand creatures when the player comes within 12 m
    if m != "IO":
        return None
    for rx, kind, ext in KINDS:
        if re.search(rx, n):
            if kind in ("BREAKABLE", "DOOR", "PLATE", "LEVER", "SPIKES", "BLADE", "SAW", "PUSH_BLOCK") and not o["has_visual"]:
                return None
            return kind, ext, ""
    return None


def ue_loc(p):
    return unreal.Vector(p[0] * 100, -p[1] * 100, p[2] * 100)


def ue_yaw(mat):
    return -math.degrees(math.atan2(mat[1], mat[0])) if mat else 0.0


def apply(world, maps):
    src = os.path.join(REPO, "extracted", "gameplay", world + ".json")
    map_path = "/Game/Maps/" + world
    if not (os.path.exists(src) and EAS.does_asset_exist(map_path)):
        return None
    zones = {}
    zp = os.path.join(REPO, "extracted", "collision", world + "_zones.json")
    if os.path.exists(zp):
        for z in json.load(open(zp))["objects"]:
            boxes = [b for b in z["zones"] if b.get("type") == "box"]
            if boxes:
                zones[z["object"]] = boxes[0]
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    les.load_level(map_path)
    actors = eas.get_all_level_actors()
    old = [a for a in actors if TAG in [str(t) for t in a.tags]]
    if old:
        eas.destroy_actors(old)
        actors = eas.get_all_level_actors()
    by_label = {}
    for a in actors:
        by_label.setdefault(a.get_actor_label(), []).append(a)
    counts = {}
    objects = json.load(open(src))["objects"]
    by_name = {o["name"]: o for o in objects}
    # cut-scene cameras (tools/cut_cameras.py): CameraActor tagged cam:<name>, camdur:<shot length>
    shots = set()
    cp = os.path.join(REPO, "extracted", "gameplay", world + "_cams.json")
    for c in (json.load(open(cp))["cameras"] if os.path.exists(cp) else []):
        lk = c["look"]
        rot = unreal.Rotator(roll=0, pitch=math.degrees(math.asin(max(-1, min(1, lk[2])))), yaw=math.degrees(math.atan2(-lk[1], lk[0])))
        cam = eas.spawn_actor_from_class(unreal.CameraActor, ue_loc(c["position"]), rot)
        cam.set_actor_label("CAM_" + c["name"])
        cam.tags = [TAG, "cam:" + c["name"], f"camdur:{c['duration']}"]
        cam.set_folder_path("PopGameplay/Cameras")
        shots.add(c["name"])
        counts["cut_camera"] = counts.get("cut_camera", 0) + 1

    def cut_shots(o):
        out = []
        for l in o["links"]:
            if l in shots:
                out.append(l)
            elif "CAMCUTMAN" in l and l in by_name:  # a manager plays its shots in order
                out += [x for x in by_name[l]["links"] if x in shots]
        return out

    for o in objects:
        c = classify(o, maps)
        if not c or not o.get("position"):
            continue
        kind, ext, target = c
        loc = ue_loc(o["position"])
        z = zones.get(o["name"])
        if z:  # zone box in the object's local space (metres): centre offset + half size
            mn, mx = z["min"], z["max"]
            ext = tuple(max(abs(mx[i] - mn[i]) * 50, 20) for i in range(3))
            loc = unreal.Vector(loc.x + (mn[0] + mx[0]) * 50, loc.y - (mn[1] + mx[1]) * 50, loc.z + (mn[2] + mx[2]) * 50)
        a = eas.spawn_actor_from_class(unreal.PopGameplayObject, loc, unreal.Rotator(roll=0, pitch=0, yaw=ue_yaw(o["matrix"])))
        a.set_actor_label("GP_" + o["name"])
        a.tags = [TAG]
        a.set_folder_path("PopGameplay")
        a.set_editor_property("kind", getattr(K, kind))
        a.set_editor_property("object_name", o["name"])
        a.set_editor_property("links", o["links"])
        a.set_editor_property("extent", unreal.Vector(*ext))
        tt = TIMINGS.get(o["name"])
        if tt and kind in ("SPIKES", "BLADE", "SAW"):
            if tt["period"]:
                a.set_editor_property("period", tt["period"])
            a.set_editor_property("phase", tt["phase"])
            counts["timed"] = counts.get("timed", 0) + 1
        if kind == "VOLLEY":
            vo = VOLLEYS[o["name"]]
            a.set_editor_property("volley_target", ue_loc(vo["target"]))
            a.set_editor_property("volley_distance", vo["distance"] * 100)
            a.set_editor_property("volley_spread", vo["spread"] * 100)
            a.set_editor_property("period", 1.0 / max(vo["rate"], 0.01))
            a.set_editor_property("projectile_mesh", f"/Game/Pop/FX/{vo['template']}/SM_{vo['template']}.SM_{vo['template']}")
        if kind == "TUTORIAL":
            a.set_editor_property("hint", target)
        else:
            a.set_editor_property("target_map", target)
        cs = cut_shots(o)
        if cs:
            a.set_editor_property("cut_shots", cs)
            counts["with_cuts"] = counts.get("with_cuts", 0) + 1
        if kind == "SPAWNER":
            # enemy types: the spawner's ACT_<character> links (Vizier_Fight -> the Vizier boss);
            # count: its spawn points (SpawnAlt / SpawnInit links), 2..5, at least one per type; scarabs come in threes
            types = [ENEMY_ALIAS.get(l[4:], l[4:]) for l in o["links"] if l.startswith("ACT_")]
            types = [t for t in types if t in ENEMY_TYPES]
            points = sum(1 for l in o["links"] if re.search(r"Spawn(Alt|Init)\d", l))
            n = max(min(max(points, 2), 5), len(types))
            if types and all(t in BOSSES for t in types):
                n = len(types)  # one boss
            elif types and all(t == "SandScarabe" for t in types):
                n = max(n, 3 * len(types))
            a.set_editor_property("spawn_types", types)
            a.set_editor_property("spawn_count", n)
            for t in types or ["SandMan_01"]:
                counts["enemy:" + t] = counts.get("enemy:" + t, 0) + 1
        tagged = 0
        for nm in [o["name"]] + (o["links"] if kind == "FALLING_GROUND" else []):  # falling pieces: tag each link
            for lb in (nm + "_gao", "COL_" + nm, nm):
                for v in by_label.get(lb, []):
                    t = [str(x) for x in v.tags]
                    if "obj:" + nm not in t:
                        v.tags = list(v.tags) + ["obj:" + nm]
                    tagged += 1
        counts[kind] = counts.get(kind, 0) + 1
        counts["tagged_actors"] = counts.get("tagged_actors", 0) + tagged
    climb = os.path.join(REPO, "extracted", "gameplay", world + "_climb.json")
    kinds = {"ladder": "LADDER", "column": "COLUMN", "rope": "ROPE", "bar": "POLE"}
    for i, f in enumerate(json.load(open(climb))["features"] if os.path.exists(climb) else []):
        a, b = ue_loc(f["a"]), ue_loc(f["b"])
        mid = unreal.Vector((a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2)
        act = eas.spawn_actor_from_class(unreal.PopGameplayObject, mid, unreal.Rotator(0, 0, 0))
        act.set_actor_label(f"GP_{f['kind']}_{i}_{f['name']}")
        act.tags = [TAG]
        act.set_folder_path("PopGameplay/Climb")
        act.set_editor_property("kind", getattr(K, kinds[f["kind"]]))
        # ropes drive (swing) their visual; ladders / columns / bars are parts of static level meshes
        act.set_editor_property("object_name", f["name"] if f["kind"] == "rope" else f"climb_{i}")
        act.set_editor_property("seg_a", a)
        act.set_editor_property("seg_b", b)
        act.set_editor_property("radius", f["radius"] * 100)
        act.set_editor_property("extent", unreal.Vector(30, 30, 30))
        if f["kind"] == "rope":
            for v in by_label.get(f["name"] + "_gao", []):
                if "obj:" + f["name"] not in [str(x) for x in v.tags]:
                    v.tags = list(v.tags) + ["obj:" + f["name"]]
            # the rope's collision segments are placed in bone space (near the origin) and would block: off
            for lb, vs in by_label.items():
                if lb.startswith("COL_" + f["name"] + "_Seg"):
                    for v in vs:
                        for c in v.get_components_by_class(unreal.StaticMeshComponent):
                            c.set_collision_profile_name("NoCollision")
        counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    les.save_current_level()
    log(f"{world}: " + ", ".join(f"{k.lower()} {v}" for k, v in sorted(counts.items())))
    return counts


def main(argv):
    maps = {os.path.basename(f)[:-5] for f in glob.glob(os.path.join(REPO, "extracted/gltf/*.gltf"))}
    worlds = argv or ["0101_Entree"]
    if worlds == ["all"]:
        worlds = sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(REPO, "extracted/gameplay/*.json"))
                        if not f.endswith("_models.json"))
    total = {}
    for w in worlds:
        try:
            for k, v in (apply(w, maps) or {}).items():
                total[k] = total.get(k, 0) + v
        except Exception as e:  # keep going
            log(f"{w}: FAIL {type(e).__name__}: {e}")
    log("total: " + ", ".join(f"{k.lower()} {v}" for k, v in sorted(total.items())))


if __name__ == "__main__":
    main(sys.argv[1:])
