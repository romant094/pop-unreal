"""Traversal test map /Game/Maps/Gym (runs inside the editor's Python): flat floor and blocks of known size for
deterministic parkour tests (tools/ue_playtest.sh /Game/Maps/Gym with -PopParkourTest=<scenario>).
Layout (UE cm, PlayerStart at origin facing +X):
  wall A  at x=1000, 400 cm high       (wall run up, too high to reach the top -> fall back)
  wall B  at y=+1500, x 0..1500, 500 cm high (wall run along, on the right of a +X run at y=1400)
  block C at x=-1000 (behind), top 230 cm  (ledge in reach of a wall run up -> hang -> climb)
  block D at y=-1500, top 150 cm           (low ledge: grab from a standing jump)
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
