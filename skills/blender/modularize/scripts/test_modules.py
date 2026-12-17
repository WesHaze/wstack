"""Run with factory startup in background Blender."""
import math
import runpy
from pathlib import Path

import bpy
import bmesh

api = runpy.run_path(str(Path(__file__).with_name("modules.py")))
if not bpy.app.background:
    raise RuntimeError("Run these tests in a separate background Blender process")


def require(ok):
    if not ok:
        raise AssertionError("Unexpected geometry or linkage")


def rejected(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("Expected refusal")


section = [(-.1, -.12), (.1, -.12), (.1, .12), (-.1, .12)]
for closed in (False, True):
    path = [(math.cos(i*math.pi/20), 0, math.sin(i*math.pi/20))
            for i in range(40 if closed else 21)]
    m = api["sweep"](path, section, (0, 1, 0), closed)
    require(len(m.polygons) == (160 if closed else 82))
    require(len(api["islands"](m)) == 1)
    bm = bmesh.new()
    bm.from_mesh(m)
    require(all(e.is_manifold for e in bm.edges))
    bm.free()

rejected(api["sweep"], path + path[:1], section, (0, 1, 0), True)
rejected(api["sweep"], path, section, (1, 0, 0))
m.uv_layers.new(name="Metres")
a = bpy.data.objects.new("Arch", m)
z = bpy.data.objects.new("Rotated", m.copy())
for obj in (a, z):
    bpy.context.scene.collection.objects.link(obj)
z.location.x = 7
z.rotation_euler.z = math.pi/2
bpy.context.view_layer.update()
before = z.matrix_world.copy()
old = z.data
require(len(api["groups"]([a, z])) == 1)
undo = api["link"]([a, z])
bpy.context.view_layer.update()
require(a.data == z.data and z.matrix_world == before)
api["restore"](undo)
require(z.data == old and z.data != a.data)
z.data.vertices[0].co.x += .1
rejected(api["link"], [a, z])
z.data.vertices[0].co = a.data.vertices[0].co
z.data.uv_layers[0].data[0].uv.x = .25
rejected(api["link"], [a, z])
z.data.uv_layers[0].data[0].uv = a.data.uv_layers[0].data[0].uv
z.data.materials.append(bpy.data.materials.new("Variant"))
rejected(api["link"], [a, z])
print("PASS: sweeps, topology, linking, rollback, transforms and mismatch checks")

