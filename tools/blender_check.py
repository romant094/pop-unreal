"""Headless Blender check of glTF characters (run with Blender, not plain Python):
  Blender -b -P tools/blender_check.py -- GLTF_DIR OUT_DIR [RENDER_NAME] [--bone NAME --angle DEG]
Imports every *.gltf in GLTF_DIR into an empty scene, prints one line per file
(bones, skinned meshes, vertex groups, weightless vertices) and a total. RENDER_NAME = ALL renders every file (rest + one mid frame of its first clip with --anim 1). For RENDER_NAME renders
OUT_DIR/<name>_rest.png and, with --bone, OUT_DIR/<name>_posed.png (bone rotated around local Z).
With --anim F1,F2 [--action NAME], also renders that animation (default: first) at those frames.
"""
import glob, math, os, sys
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
gdir, out = argv[0], argv[1]
render_name = argv[2] if len(argv) > 2 and not argv[2].startswith("--") else None
bone = argv[argv.index("--bone") + 1] if "--bone" in argv else None
angle = float(argv[argv.index("--angle") + 1]) if "--angle" in argv else 60.0
anim_frames = [int(x) for x in argv[argv.index("--anim") + 1].split(",")] if "--anim" in argv else []
action_name = argv[argv.index("--action") + 1] if "--action" in argv else None
os.makedirs(out, exist_ok=True)


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def render(path, objs):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.color_type = "TEXTURE"
    sc.render.resolution_x, sc.render.resolution_y = 800, 800
    pts = [o.matrix_world @ Vector(c) for o in objs if o.type == "MESH" for c in o.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)]); hi = Vector([max(p[i] for p in pts) for i in range(3)])
    c = (lo + hi) / 2; r = max((hi - lo).length, 0.5)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam); sc.camera = cam
    cam.location = c + Vector((r * 0.9, -r * 1.4, r * 0.4))
    cam.rotation_euler = (c - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)


files = sorted(glob.glob(os.path.join(gdir, "*.gltf")))
tot = {"files": 0, "fail": 0, "bones": 0, "meshes": 0, "weightless": 0}
for f in files:
    name = os.path.splitext(os.path.basename(f))[0]
    if render_name and render_name != "ALL" and name != render_name:
        continue
    clear()
    try:
        bpy.ops.import_scene.gltf(filepath=f)
    except Exception as e:
        print(f"CHECK {name}: IMPORT FAILED {e}"); tot["fail"] += 1; continue
    objs = list(bpy.context.scene.objects)
    arms = [o for o in objs if o.type == "ARMATURE"]
    meshes = [o for o in objs if o.type == "MESH"]
    nb = sum(len(a.data.bones) for a in arms)
    skinned = [m for m in meshes if any(md.type == "ARMATURE" for md in m.modifiers)]
    wl = sum(1 for m in skinned for v in m.data.vertices if not v.groups or sum(g.weight for g in v.groups) < 0.5)
    nanim = len(bpy.data.actions)
    print(f"CHECK {name}: armatures={len(arms)} bones={nb} meshes={len(meshes)} skinned={len(skinned)} "
          f"vgroups={sum(len(m.vertex_groups) for m in skinned)} weightless_verts={wl} actions={nanim}")
    tot["files"] += 1; tot["bones"] += nb; tot["meshes"] += len(meshes); tot["weightless"] += wl
    if render_name:
        sc = bpy.context.scene
        for a in arms:
            if a.animation_data:
                a.animation_data.action = None
        bpy.ops.object.mode_set(mode="OBJECT") if bpy.context.object else None
        for a in arms:
            for pb in a.pose.bones:
                pb.rotation_mode = "QUATERNION"; pb.rotation_quaternion = (1, 0, 0, 0)
                pb.location = (0, 0, 0)
        render(os.path.join(out, f"{name}_rest.png"), meshes)
        if bone:
            for a in arms:
                pb = a.pose.bones.get(bone)
                if pb:
                    pb.rotation_mode = "XYZ"; pb.rotation_euler = (0, 0, math.radians(angle))
                    print(f"CHECK posed bone {bone}")
            bpy.context.view_layer.update()
            render(os.path.join(out, f"{name}_posed.png"), meshes)
        if anim_frames and bpy.data.actions:
            acts = [a for a in bpy.data.actions if action_name and a.name.startswith(action_name)]
            act = acts[0] if acts else bpy.data.actions[0]
            for a in arms:
                a.animation_data_create(); a.animation_data.action = act
            if render_name == "ALL":  # one mid frame of the first clip
                anim_frames = [max(1, int((act.frame_range[0] + act.frame_range[1]) / 2))]
            for fr in anim_frames:
                sc.frame_set(fr)
                render(os.path.join(out, f"{name}_anim_{fr:03d}.png"), meshes)
            print(f"CHECK animation {act.name} frames {act.frame_range[:]}")
print(f"CHECK TOTAL files={tot['files']} import_fail={tot['fail']} bones={tot['bones']} meshes={tot['meshes']} weightless={tot['weightless']}")
