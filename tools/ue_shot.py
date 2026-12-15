"""Open a map in the running editor, frame the level and save a HighResShot, then quit.

  UnrealEditor PopUnreal.uproject -ExecCmds="py /abs/tools/ue_shot.py"
(-ExecutePythonScript quits the editor right after the script returns.)
Env: POP_MAP (default /Game/Maps/0101_Entree), POP_SHOT (default <repo>/scratch/ue_0101.png),
POP_WAIT seconds before the shot (shader compilation, default 90), POP_QUIT=0 keeps the editor open,
POP_CAM="x,y,z,pitch,yaw" camera in UE cm/degrees instead of framing the whole level
(Jade metres (x, y, z) -> UE cm (100x, -100y, 100z)).
A temporary post-process volume sets manual exposure (baked-light materials are emissive; auto exposure blows them out).
On devmac the editor hangs after "LogExit: Exiting." -- kill it (pkill -f UnrealEditor.app).
"""
import os
import time

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = os.environ.get("POP_MAP", "/Game/Maps/0101_Entree")
SHOT = os.environ.get("POP_SHOT", os.path.join(REPO, "scratch", "ue_0101.png"))
WAIT = float(os.environ.get("POP_WAIT", "90"))
QUIT = os.environ.get("POP_QUIT", "1") != "0"

state = {"t0": time.time(), "step": 0, "handle": None}


def log(m):
    unreal.log("[ue_shot] " + m)


def frame_level():
    lo = [1e30] * 3
    hi = [-1e30] * 3
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if a.get_class().get_name() != "StaticMeshActor" or a.get_actor_location().z < -100000:
            continue
        o, e = a.get_actor_bounds(False)
        for i, (c, x) in enumerate(((o.x, e.x), (o.y, e.y), (o.z, e.z))):
            lo[i] = min(lo[i], c - x)
            hi[i] = max(hi[i], c + x)
    c = unreal.Vector(*[(l + h) / 2 for l, h in zip(lo, hi)])
    r = max(h - l for l, h in zip(lo, hi))
    cam = unreal.Vector(c.x - 0.6 * r, c.y - 0.6 * r, c.z + 0.5 * r)
    rot = unreal.MathLibrary.find_look_at_rotation(cam, c)
    unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(cam, rot)
    log("camera %s -> %s" % (cam, c))


def tick(dt):
    t = time.time() - state["t0"]
    if state["step"] == 0 and t > 5:
        unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(MAP)
        state["step"] = 1
    elif state["step"] == 1 and t > 15:
        cam = os.environ.get("POP_CAM")
        if cam:
            x, y, z, pitch, yaw = (float(v) for v in cam.split(","))
            unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).set_level_viewport_camera_info(
                unreal.Vector(x, y, z), unreal.Rotator(roll=0, pitch=pitch, yaw=yaw))
        else:
            frame_level()
        # imported maps have no lights yet (task 2.4): add temporary ones, the map is not saved.
        # Note: "viewmode unlit" via execute_console_command does not reach the level viewport.
        eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        eas.spawn_actor_from_class(unreal.DirectionalLight, unreal.Vector(0, 0, 50000), unreal.Rotator(0, -50, 30))
        eas.spawn_actor_from_class(unreal.SkyLight, unreal.Vector(0, 0, 50000))
        eas.spawn_actor_from_class(unreal.SkyAtmosphere, unreal.Vector(0, 0, 0))
        ppv = eas.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0))
        ppv.set_editor_property("unbound", True)
        pps = ppv.get_editor_property("settings")
        for k, v in (("override_auto_exposure_method", True), ("auto_exposure_method", unreal.AutoExposureMethod.AEM_MANUAL),
                     ("override_auto_exposure_apply_physical_camera_exposure", True), ("auto_exposure_apply_physical_camera_exposure", False),
                     ("override_auto_exposure_bias", True), ("auto_exposure_bias", 0.0)):
            pps.set_editor_property(k, v)
        ppv.set_editor_property("settings", pps)
        state["step"] = 2
    elif state["step"] == 2 and t > WAIT:
        if os.path.exists(SHOT):
            os.remove(SHOT)
        world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        unreal.SystemLibrary.execute_console_command(world, 'HighResShot 1920x1080 filename="%s"' % SHOT)
        state["step"] = 3
        state["t1"] = time.time()
    elif state["step"] == 3 and (os.path.exists(SHOT) or time.time() - state["t1"] > 60):
        log("shot %s exists=%s" % (SHOT, os.path.exists(SHOT)))
        unreal.unregister_slate_post_tick_callback(state["handle"])
        if QUIT:
            unreal.SystemLibrary.quit_editor()


state["handle"] = unreal.register_slate_post_tick_callback(tick)
log("waiting for editor")
