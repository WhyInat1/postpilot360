# SPDX-License-Identifier: GPL-3.0-or-later
"""Turntable render for PostPilot 360, run inside Blender (``blender -b --python turntable.py -- '<json>'``).

This file uses Blender's Python API (bpy), so it is licensed GPL-3.0-or-later, like Blender.
The rest of PostPilot 360 is MIT and only starts Blender as a separate program with this
script; it never imports bpy. Options arrive as one JSON argument after ``--``.
"""
import json
import math
import sys

import bpy
from mathutils import Vector

opts = json.loads(sys.argv[sys.argv.index("--") + 1])
model = opts["model"]
suffix = model.rsplit(".", 1)[-1].lower()

if suffix == "blend":
    bpy.ops.wm.open_mainfile(filepath=model, load_ui=False)
else:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    importers = {
        "glb": lambda p: bpy.ops.import_scene.gltf(filepath=p),
        "gltf": lambda p: bpy.ops.import_scene.gltf(filepath=p),
        "fbx": lambda p: bpy.ops.import_scene.fbx(filepath=p),
        "obj": lambda p: bpy.ops.wm.obj_import(filepath=p),
        "stl": lambda p: bpy.ops.wm.stl_import(filepath=p),
        "ply": lambda p: bpy.ops.wm.ply_import(filepath=p),
    }
    importers[suffix](model)

scene = bpy.context.scene
meshes = [o for o in scene.objects if o.type == "MESH"]
if not meshes:
    raise SystemExit("No mesh objects found in the model")

pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
center = (lo + hi) / 2
radius = max((hi - lo).length / 2, 0.01)

pivot = bpy.data.objects.new("pp_turntable_pivot", None)
scene.collection.objects.link(pivot)
pivot.location = center

cam_data = bpy.data.cameras.new("pp_cam")
cam_data.lens = 50
cam = bpy.data.objects.new("pp_cam", cam_data)
scene.collection.objects.link(cam)
cam.parent = pivot
dist = radius * opts["distance"]
elev = math.radians(opts["elevation_deg"])
cam.location = (0, -dist * math.cos(elev), dist * math.sin(elev))
track = cam.constraints.new(type="TRACK_TO")
track.target = pivot
track.track_axis = "TRACK_NEGATIVE_Z"
track.up_axis = "UP_Y"
scene.camera = cam

LIGHTS = (("key", (1, -1, 1.5), 1000), ("fill", (-1.2, -0.6, 0.8), 400), ("rim", (0, 1.4, 1.2), 600))
for name, loc, power in LIGHTS:
    light_data = bpy.data.lights.new(f"pp_{name}", type="AREA")
    light_data.energy = power * radius * radius
    light_data.size = radius
    light = bpy.data.objects.new(f"pp_{name}", light_data)
    scene.collection.objects.link(light)
    light.location = center + Vector(loc) * radius * 3
    t = light.constraints.new(type="TRACK_TO")
    t.target = pivot
    t.track_axis = "TRACK_NEGATIVE_Z"
    t.up_axis = "UP_Y"

world = scene.world or bpy.data.worlds.new("pp_world")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg is not None:
    rgb = tuple(int(opts["background"][i:i + 2], 16) / 255 for i in (1, 3, 5))
    bg.inputs[0].default_value = (*rgb, 1.0)
    bg.inputs[1].default_value = 0.6

frames = opts["frames"]
scene.frame_start, scene.frame_end = 1, frames
pivot.rotation_euler = (0, 0, 0)
pivot.keyframe_insert(data_path="rotation_euler", frame=1)
pivot.rotation_euler = (0, 0, math.radians(360))
pivot.keyframe_insert(data_path="rotation_euler", frame=frames + 1)
for fc in pivot.animation_data.action.fcurves:
    for kp in fc.keyframe_points:
        kp.interpolation = "LINEAR"

r = scene.render
try:
    r.engine = opts["engine"]
except TypeError:
    r.engine = "BLENDER_EEVEE"
if r.engine == "CYCLES":
    scene.cycles.samples = opts["samples"]
r.resolution_x, r.resolution_y = opts["width"], opts["height"]
r.resolution_percentage = 100
r.fps = opts["fps"]
r.image_settings.file_format = "PNG"
r.filepath = opts["output_dir"] + "/frame_"
bpy.ops.render.render(animation=True)
