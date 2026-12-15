"""Pilot level setup (runs inside the editor's Python): PlayerStart in /Game/Maps/0101_Entree at the game's start
checkpoint (0101_Entree_TEC_StartCheckpoint, Jade (254.361, -31.014, 0) m -> UE cm (100x, -100y, 100z)), facing
the courtyard. Replaced on every run (tag "pop_pilot").

Usage (headless, via tools/ue_run.sh): ue_pilot.py
"""
import os

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = (254.361, -31.014, 0.0)
YAW = 180.0


def main():
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    les.load_level("/Game/Maps/0101_Entree")
    old = [a for a in eas.get_all_level_actors() if "pop_pilot" in [str(t) for t in a.tags] or isinstance(a, unreal.PlayerStart)]
    if old:
        eas.destroy_actors(old)
    loc = unreal.Vector(START[0] * 100, -START[1] * 100, START[2] * 100 + 100)
    ps = eas.spawn_actor_from_class(unreal.PlayerStart, loc, unreal.Rotator(roll=0, pitch=0, yaw=YAW))
    ps.tags = ["pop_pilot"]
    les.save_current_level()
    with open(os.path.join(REPO, "scratch", "ue", "ue_pilot.out"), "a") as f:
        f.write(f"PlayerStart at {loc}\n")


main()
