"""Traversal test map /Game/Maps/Gym (runs inside the editor's Python): flat floor and blocks of known size for
deterministic parkour tests (tools/ue_playtest.sh /Game/Maps/Gym with -PopParkourTest=<scenario>).
Layout (UE cm, PlayerStart at origin facing +X):
  wall A  at x=1000, 400 cm high       (wall run up, too high to reach the top -> fall back)
  wall B  at y=+1500, x 0..1500, 500 cm high (wall run along, on the right of a +X run at y=1400)
  block C at x=-1000 (behind), top 230 cm  (ledge in reach of a wall run up -> hang -> climb)
  block D at y=-1500, top 150 cm           (low ledge: grab from a standing jump)
  objects lane y=-400 (start (0,-400) facing +X): crate at x=300 (breakable), pressure plate at x=600 linked to the
  door at x=900, spikes at (300, -800); horizontal pole across y=450..950 at x=150, 300 cm high (start (-100,700))
  climb lane: ladder on platform E (top 500) at (390, 2500) (start (0,2500)); column 600 cm at (0, 3200);
  rope 150..900 cm at (0, 3900); beam 30 cm wide, top 200, x 0..1200 at y=4600
Simple lights + exposure so screenshots are readable.

Usage (headless, via tools/ue_run.sh): ue_gym.py
"""
import os

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = "/Game/Maps/Gym"
CUBE = "/Engine/BasicShapes/Cube"   # 100 cm cube


def box(eas, cube, label, center, size):
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(*center))
    a.static_mesh_component.set_static_mesh(cube)
    a.set_actor_label(label)
    a.set_actor_scale3d(unreal.Vector(size[0] / 100, size[1] / 100, size[2] / 100))
    return a


def main():
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if unreal.EditorAssetLibrary.does_asset_exist(MAP):
        les.load_level(MAP)
        eas.destroy_actors([a for a in eas.get_all_level_actors() if a.get_class().get_name() != "WorldSettings"])
    elif not les.new_level(MAP):
        raise RuntimeError("new_level failed")
    cube = unreal.load_asset(CUBE)
    box(eas, cube, "Floor", (0, 0, -50), (8000, 8000, 100))
    box(eas, cube, "WallA_400", (1050, 0, 200), (100, 1200, 400))
    box(eas, cube, "WallB_500", (750, 1550, 250), (1500, 100, 500))
    box(eas, cube, "BlockC_230", (-1250, 0, 115), (500, 1200, 230))
    box(eas, cube, "BlockD_150", (0, -1750, 75), (1200, 500, 150))
    K = unreal.PopObjectKind

    def gp(name, kind, center, size, links=(), ext=None):
        v = box(eas, cube, name, center, size)
        v.tags = ["obj:" + name]
        g = eas.spawn_actor_from_class(unreal.PopGameplayObject, unreal.Vector(*center))
        g.set_actor_label("GP_" + name)
        g.set_editor_property("kind", kind)
        g.set_editor_property("object_name", name)
        g.set_editor_property("links", list(links))
        g.set_editor_property("extent", unreal.Vector(*(ext or [x / 2 + 10 for x in size])))

    gp("GymCrate", K.BREAKABLE, (300, -400, 40), (80, 80, 80))
    gp("GymPlate", K.PLATE, (600, -400, 2), (160, 160, 4), ["GymDoor"], (80, 80, 60))
    gp("GymDoor", K.DOOR, (900, -400, 150), (60, 400, 300))
    gp("GymPole", K.POLE, (150, 700, 300), (10, 500, 10), (), (20, 250, 20))
    gp("GymBlock", K.PUSH_BLOCK, (300, -1100, 75), (150, 150, 150))
    gp("GymSandCloud", K.SAND_CLOUD, (-600, -400, 120), (60, 60, 60), (), (100, 100, 100))
    gp("GymFountain", K.FOUNTAIN, (-600, 100, 60), (120, 120, 120), (), (120, 120, 100))
    gp("GymSpikes", K.SPIKES, (300, -800, 10), (200, 200, 20), (), (100, 100, 80))

    def climb(name, kind, a, b, radius, size):
        c = [(a[i] + b[i]) / 2 for i in range(3)]
        v = box(eas, cube, name, c, size)
        v.tags = ["obj:" + name]
        if kind == K.ROPE:
            v.static_mesh_component.set_collision_profile_name("NoCollision")
        g = eas.spawn_actor_from_class(unreal.PopGameplayObject, unreal.Vector(*c))
        g.set_actor_label("GP_" + name)
        g.set_editor_property("kind", kind)
        g.set_editor_property("object_name", name)
        g.set_editor_property("seg_a", unreal.Vector(*a))
        g.set_editor_property("seg_b", unreal.Vector(*b))
        g.set_editor_property("radius", radius)

    box(eas, cube, "PlatformE_500", (500, 2500, 250), (200, 400, 500))
    climb("GymLadder", K.LADDER, (392, 2500, 0), (392, 2500, 500), 30, (8, 60, 500))
    climb("GymColumn", K.COLUMN, (0, 3200, 0), (0, 3200, 600), 20, (40, 40, 600))
    climb("GymRope", K.ROPE, (0, 3900, 150), (0, 3900, 900), 5, (6, 6, 750))
    box(eas, cube, "Beam_30", (600, 4600, 100), (1200, 30, 200))
    eas.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(0, 0, 100), unreal.Rotator(0, 0, 0))
    eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 1000), unreal.Rotator(roll=0, pitch=-50, yaw=30))
    sky = eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 500))
    sky.light_component.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
    sky.light_component.set_editor_property("cubemap", unreal.load_asset("/Engine/MapTemplates/Sky/SunsetAmbientCubemap"))
    eas.spawn_actor_from_class(unreal.SkyAtmosphere, unreal.Vector(0, 0, 0))
    les.save_current_level()
    with open(os.path.join(REPO, "scratch", "ue", "ue_gym.out"), "a") as f:
        f.write("gym built\n")


main()
