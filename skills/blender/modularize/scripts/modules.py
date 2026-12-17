"""Blender helpers for explicit, reversible mesh linking and planar sweeps."""
from collections import defaultdict
from math import isfinite

import bmesh
import bpy
from mathutils import Vector


def islands(mesh):
    """Vertex indices per connected component, including loose vertices."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        seen = set()
        result = []
        for v in bm.verts:
            if v in seen:
                continue
            seen.add(v)
            pending = [v]
            for p in pending:
                for edge in p.link_edges:
                    q = edge.other_vert(p)
                    if q not in seen:
                        seen.add(q)
                        pending.append(q)
            result.append(tuple(sorted(p.index for p in pending)))
        return result
    finally:
        bm.free()


def _signature(obj):
    if obj.type != "MESH" or obj.mode != "OBJECT":
        return None
    m = obj.data
    if (obj.library or m.library or obj.override_library or m.override_library
            or obj.modifiers or obj.vertex_groups or obj.constraints
            or obj.animation_data or m.animation_data or m.shape_keys
            or m.has_custom_normals or m.keys() or not m.polygons
            or any(slot.link != "DATA" for slot in obj.material_slots)):
        return None
    supported = {"position", ".edge_verts", ".corner_vert", ".corner_edge",
                 "sharp_face", "sharp_edge", "material_index", "uv_seam",
                 ".select_vert", ".select_edge", ".select_poly"}
    for layer in m.uv_layers:
        supported.update((layer.name, ".vs." + layer.name, ".es." + layer.name,
                          ".pn." + layer.name))
    if any(a.name not in supported for a in m.attributes):
        return None
    return (
        tuple(m.materials),
        tuple(tuple(v.co) for v in m.vertices),
        tuple((tuple(e.vertices), e.use_seam, e.use_edge_sharp) for e in m.edges),
        tuple((tuple(f.vertices), f.material_index, f.use_smooth) for f in m.polygons),
        m.uv_layers.active_index,
        tuple((u.name, u.active_render, u.active_clone,
               tuple(tuple(d.uv) for d in u.data)) for u in m.uv_layers),
        m.use_auto_texspace, tuple(m.texspace_location), tuple(m.texspace_size),
    )


def groups(objects):
    """Find exact local matches. Skip linked-only groups and unsupported data."""
    matches = defaultdict(list)
    cache = {}
    for obj in dict.fromkeys(objects):
        if obj.type != "MESH":
            continue
        # Object eligibility differs even between users of one mesh.
        if obj.data in cache and not (obj.library or obj.override_library
                or obj.mode != "OBJECT" or obj.modifiers or obj.vertex_groups
                or obj.constraints or obj.animation_data
                or any(s.link != "DATA" for s in obj.material_slots)):
            sig = cache[obj.data]
        else:
            sig = _signature(obj)
            if sig is not None:
                cache[obj.data] = sig
        if sig is not None:
            matches[sig].append(obj)
    return [g for g in matches.values() if len({o.data for o in g}) > 1]


def restore(assignments):
    for obj, mesh in assignments:
        obj.data = mesh


def link(objects):
    """Apply one reviewed group. Keep the return value for in-session rollback."""
    objects = list(dict.fromkeys(objects))
    matches = groups(objects)
    if len(matches) != 1 or len(matches[0]) != len(objects):
        raise ValueError("Supply one compatible group with distinct mesh data")
    previous = [(obj, obj.data) for obj in objects]
    master = objects[0].data
    if master.users > sum(obj.data == master for obj in objects):
        raise ValueError("Master has other users. Review shared edit scope first")
    try:
        for obj in objects[1:]:
            obj.data = master
    except Exception:
        restore(previous)
        raise
    return previous


def sweep(path, section, normal, closed=False, name="Continuous profile"):
    """Build a detached mesh with shared cross-sections along a planar path."""
    points = [Vector(p) for p in path]
    section = [tuple(pair) for pair in section]
    axis = Vector(normal).normalized()
    if (len(points) < (3 if closed else 2) or len(section) < 3
            or len(axis) != 3 or axis.length < .99
            or any(len(p) != 3 for p in points)
            or any(len(pair) != 2 for pair in section)
            or not all(isfinite(x) for seq in [axis, *points, *section] for x in seq)):
        raise ValueError("Invalid path, section or plane normal")
    if len(set(section)) != len(section):
        raise ValueError("Omit duplicate section points")
    delta = [z-a for a, z in zip(points, points[1:] + (points[:1] if closed else []))]
    eps = max(d.length for d in delta) * 1e-6
    if any(d.length <= eps for d in delta):
        raise ValueError("Degenerate segment or repeated endpoint")
    if any(abs(axis.dot(p-points[0])) > eps*10 for p in points):
        raise ValueError("Path must be planar")
    directions = [d.normalized() for d in delta]
    bm = bmesh.new()
    try:
        rows = []
        for i, p in enumerate(points):
            a = directions[i-1] if i or closed else directions[0]
            z = directions[i] if i < len(directions) else directions[-1]
            t = (a+z).normalized()
            if t.dot(a) < .5:
                raise ValueError("Split the path at the sharp turn")
            side = axis.cross(t).normalized() / t.dot(a)
            rows.append([bm.verts.new(p + side*u + axis*v) for u, v in section])
        for a, z in zip(rows, rows[1:] + (rows[:1] if closed else [])):
            for i in range(len(section)):
                face = bm.faces.new((a[i-1], a[i], z[i], z[i-1]))
                face.smooth = True
                bm.edges.get((a[i], z[i])).smooth = False
        if not closed:
            bm.faces.new(rows[0])
            bm.faces.new(rows[-1])
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.normal_update()
        if (any(not e.is_manifold or not e.is_contiguous for e in bm.edges)
                or any(f.calc_area() <= 0 for f in bm.faces)
                or bm.calc_volume(signed=True) <= 0):
            raise ValueError("Invalid swept solid")
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        mesh.update()
        return mesh
    finally:
        bm.free()

