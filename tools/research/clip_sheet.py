"""Blender: render a few frames of many clips of one character into small PNGs (one session), for a contact sheet.
  Blender -b -P tools/research/clip_sheet.py -- CHARACTER.gltf OUT_DIR act_083,act_128,...  [--frames 0.25,0.6]
Frames are fractions of each clip. Fixed side camera (character root at origin, glTF forward +Z -> Blender -Y).
Then: magick montage OUT_DIR/*.png -tile 8x -geometry +2+2 -label '%t' sheet.png"""
import os, sys
import bpy
from mathutils import Vector
argv = sys.argv[sys.argv.index("--") + 1:]
gl, out, names = argv[0], argv[1], argv[2].split(",")
fracs = [float(x) for x in argv[argv.index("--frames") + 1].split(",")] if "--frames" in argv else [0.5]
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=gl)
sc = bpy.context.scene
sc.render.engine = "BLENDER_WORKBENCH"; sc.display.shading.color_type = "TEXTURE"
sc.render.resolution_x = sc.render.resolution_y = 220
arms = [o for o in sc.objects if o.type == "ARMATURE"]
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = "ORTHO"; cam.data.ortho_scale = float(os.environ.get("ORTHO", "6.0"))
cam.location = Vector((7.0, -2.0, 1.5)); cam.rotation_euler = (Vector((0, -2.0, 1.5)) - cam.location).to_track_quat("-Z", "Y").to_euler()
for n in names:
    acts = [a for a in bpy.data.actions if a.name.startswith(n + "_") or a.name == n or a.name.startswith(n)]
    if not acts:
        continue
    act = acts[0]
    for a in arms:
        a.animation_data_create(); a.animation_data.action = act
    f0, f1 = act.frame_range
    for i, fr in enumerate(fracs):
        sc.frame_set(int(f0 + (f1 - f0) * fr))
        sc.render.filepath = os.path.join(out, f"{n}_{i}.png")
        bpy.ops.render.render(write_still=True)
