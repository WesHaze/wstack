"""Reduce selected box duplicates or a plain regular terrain grid. Reopen and verify."""
import argparse, collections, hashlib, json, os, sys
from pathlib import Path
import bpy, bmesh
import numpy as np


def arr(c, k, n=1, t=np.int32):
    a = np.empty((len(c), n), t)
    c.foreach_get(k, a.ravel())
    return a.ravel() if n == 1 else a


def scan(m):
    v = arr(m.vertices, 'co', 3, np.float32)
    i = arr(m.loops, 'vertex_index')
    p = arr(m.polygons, 'loop_start')
    n = arr(m.polygons, 'loop_total')
    mat = arr(m.polygons, 'material_index')
    keys = np.hstack([v[i], arr(m.corner_normals, 'vector', 3, np.float32)] + [arr(layer.data, 'uv', 2, np.float32) for layer in m.uv_layers])
    h = keys.copy().view('V' + str(keys.shape[1] * 4)).ravel()
    seen = set()
    dup = []
    for j, (a, b, c) in enumerate(zip(p.tolist(), n.tolist(), mat.tolist())):
        k = (h[a:a + b].tobytes(), c)
        if k in seen:
            dup.append(j)
        seen.add(k)
    return dup
import argparse, sys, json, os
from pathlib import Path
parser = argparse.ArgumentParser(description=__doc__, epilog='Use Blender background mode with arguments after --. Project source and output resolve from the project file. Default destination is output/Reduced. Configure reduce.boxes, reduce.grid and reduce.width or select targets explicitly.')
parser.add_argument('project', type=Path, help='Project directory with model.json, JSON config or .blend file')
parser.add_argument('--input', type=Path, help='Override source file')
parser.add_argument('--out', type=Path, help='Destination directory')
parser.add_argument('--name', help='Output basename')
parser.add_argument('--report', type=Path, help='Create an inventory comparison after verification')
mode = parser.add_mutually_exclusive_group()
mode.add_argument('--verify', action='store_true', help='Verify existing output without editing')
mode.add_argument('--scan', action='store_true', help='Only inventory repeated faces')
parser.add_argument('--boxes', nargs='+', help='Mesh prefixes for complete duplicate boxes')
parser.add_argument('--grid', help='Plain row-major quad terrain without UVs or custom data')
parser.add_argument('--width', type=int, help='Terrain vertices per row')
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
config = args.project.resolve(strict=True)
if config.is_dir():
    config = config / 'model.json'
cfg = {} if config.suffix.lower() == '.blend' else json.loads(config.read_text(encoding='utf8'))
root = config.parent
source = (args.input or (root / cfg['source'] if cfg else config)).resolve(strict=True)
name = args.name or cfg.get('name', source.stem)
if not name or Path(name).name != name or name in ('.', '..'):
    parser.error('Choose a basename')
output = root / cfg.get('output', 'output')
opts = cfg.get('reduce', {})
boxes_prefix = tuple(args.boxes or opts.get('boxes', []))
grid_name = args.grid or opts.get('grid')
width = args.width or opts.get('width')
out = (args.out or output / 'Reduced').resolve()
patches = out / (name + '-patches.json')
if args.scan:
    bpy.ops.wm.open_mainfile(filepath=str(source))
    for m in bpy.data.meshes:
        d = scan(m)
        if d:
            print(m.name, len(d), len(m.polygons))
    raise SystemExit(0)
if not (boxes_prefix or grid_name):
    parser.error('Specify target meshes or use --scan')
if grid_name and (not width or width < 2):
    parser.error('Missing grid width')


def boxes(m):
    d = set(scan(m))
    bm = bmesh.new()
    bm.from_mesh(m)
    remove = []
    for v in bm.verts:
        if v.tag:
            continue
        stack = [v]
        group = set()
        while stack:
            u = stack.pop()
            if u.tag:
                continue
            u.tag = True
            group.add(u)
            stack.extend((e.other_vert(u) for e in u.link_edges))
        faces = {f.index for u in group for f in u.link_faces}
        if faces and faces <= d and (len(faces) == 6) and (len(group) == 8):
            remove.extend(group)
    bmesh.ops.delete(bm, geom=remove, context='VERTS')
    bm.to_mesh(m)
    bm.free()
    m.update()
    return len(remove) // 8


def floor(m):
    v = arr(m.vertices, 'co', 3, np.float32)
    w = width
    h = len(v) // w
    g = np.arange(len(v)).reshape(h, w)
    f = arr(m.loops, 'vertex_index').reshape(-1, 4)
    assert np.array_equal(f, g[:-1, :-1].reshape(-1, 1) + [0, 1, w + 1, w])
    mat = arr(m.polygons, 'material_index').reshape(h - 1, w - 1)
    z = v[:, 2].reshape(h, w)
    assert arr(m.polygons, 'use_smooth', 1, bool).all()
    mask = np.ones(mat.shape, bool)
    extra = []
    ids = []
    patch = []
    for k in (14, 10, 8, 6):
        for y in range(1, h - k - 1, k):
            for x in range(1, w - k - 1, k):
                block = mask[y:y + k, x:x + k]
                if not block.all() or not (z[y - 1:y + k + 2, x - 1:x + k + 2] == z[y, x]).all():
                    continue
                if not (mat[y:y + k, x:x + k] == mat[y, x]).all():
                    continue
                a = g[y:y + k + 1, x:x + k + 1]
                mid = a[k // 2, k // 2]
                r = np.r_[a[0, :-1], a[:-1, -1], a[-1, :0:-1], a[:0:-1, 0]]
                u = v[r, :2].astype(float) - v[mid, :2]
                b = np.roll(u, -1, axis=0)
                if np.min(u[:, 0] * b[:, 1] - u[:, 1] * b[:, 0]) <= 0:
                    continue
                block[:] = False
                extra.extend([[int(mid), int(i), int(j)] for i, j in zip(r, np.roll(r, -1))])
                ids.extend([int(mat[y, x])] * len(r))
                patch.append([y, x, k])
    keep = f[mask.ravel()]
    used = np.zeros(len(v), bool)
    used[keep] = True
    used[extra] = True
    ix = used.cumsum() - 1
    faces = ix[keep].tolist() + ix[extra].tolist()
    m.clear_geometry()
    m.from_pydata(v[used].tolist(), [], faces, shade_flat=False)
    m.polygons.foreach_set('material_index', np.array(mat[mask].tolist() + ids, np.int32))
    m.update()
    assert not m.validate()
    patches.write_text(json.dumps(patch))
    return len(patch)
candidate = Path(out) / (name + '.blend')


def reduce_copy():
    if candidate.exists() or (grid_name and patches.exists()):
        raise FileExistsError(candidate)
    p = source
    os.makedirs(out, exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=str(p))
    bpy.context.preferences.filepaths.save_version = 0
    for m in bpy.data.meshes:
        if m.name != grid_name and (not m.name.startswith(boxes_prefix)):
            continue
        assert not m.shape_keys and (not m.has_custom_normals) and (not m.color_attributes)
        if m.name == grid_name:
            assert not m.uv_layers
        n = len(m.polygons)
        if m.name.startswith(boxes_prefix):
            print(name, m.name, boxes(m), n, len(m.polygons))
        if m.name == grid_name:
            print(name, m.name, floor(m), n, len(m.polygons))
    bpy.ops.wm.save_as_mainfile(filepath=str(candidate), compress=True, copy=True)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def snapshot(p):
    bpy.ops.wm.open_mainfile(filepath=os.path.abspath(p))
    s = bpy.context.scene
    meta = ({o.name: (o.data.name if o.data else None, tuple(map(tuple, o.matrix_world)), o.hide_render) for o in s.objects}, {i.name: digest(i.packed_file.data) for i in bpy.data.images if i.packed_file}, {m.name: tuple((a.name for a in m.materials)) for m in bpy.data.meshes})
    fp = {}
    count = [0, 0]
    terrain = None
    for m in bpy.data.meshes:
        count[0] += len(m.polygons)
        count[1] += len(m.loop_triangles)
        v = arr(m.vertices, 'co', 3, np.float32)
        i = arr(m.loops, 'vertex_index')
        mat = arr(m.polygons, 'material_index')
        if m.name == grid_name:
            assert arr(m.polygons, 'use_smooth', 1, bool).all()
            terrain = (v, i, mat, arr(m.vertices, 'normal', 3, np.float32))
            continue
        t = arr(m.loop_triangles, 'loops', 3)
        a = np.hstack([v[i], arr(m.corner_normals, 'vector', 3, np.float32)] + [arr(l.data, 'uv', 2, np.float32) for l in m.uv_layers])
        b = np.column_stack([a[t].reshape(len(t), 3 * a.shape[1]), mat[arr(m.loop_triangles, 'polygon_index')].astype(np.float32)])
        fp[m.name] = set(map(bytes, b)) if m.name.startswith(boxes_prefix) else digest(b.tobytes())
    return (meta, fp, count, terrain)


def verify(p):
    a, b, c, d = snapshot(p)
    e, f, g, h = snapshot(candidate)
    print(name, c, g, 'metadata', a == e, 'mesh mismatches', [k for k in b if b[k] != f.get(k)])
    assert a == e and b == f
    if d:
        v, i, m, n = d
        V, I, M, N = h
        grid = np.arange(len(v)).reshape(-1, width)
        keep = np.ones((len(grid) - 1, width - 1), bool)
        for y, x, k in json.loads(patches.read_text()):
            keep[y:y + k, x:x + k] = False
        keep = keep.ravel()
        q = int(keep.sum())
        old = i.reshape(-1, 4)[keep].ravel()
        new = I[:4 * q]
        assert np.array_equal(v[old], V[new]) and np.array_equal(m[keep], M[:q])
        print('normal delta', np.abs(n[old] - N[new]).max())
        assert np.abs(n[old] - N[new]).max() < 2e-06

        def boundary(points, faces, materials, normals):
            if not faces.size:
                return collections.Counter()
            print('flat normal delta', np.abs(normals[faces] - [0, 0, 1]).max())
            assert np.abs(normals[faces] - [0, 0, 1]).max() < 2e-06
            tri = points[faces].astype(float)
            assert (tri[:, :, 2] == tri[:, 0:1, 2]).all()
            u = tri[:, 1] - tri[:, 0]
            w = tri[:, 2] - tri[:, 0]
            assert (np.cross(u, w)[:, 2] > 0).all()
            edges = collections.Counter()
            for poly, material in zip(tri, materials):
                r = list(map(tuple, poly))
                for a, b in zip(r, r[1:] + r[:1]):
                    if edges[material, b, a]:
                        edges[material, b, a] -= 1
                    else:
                        edges[material, a, b] += 1
            return +edges
        assert boundary(v, i.reshape(-1, 4)[~keep], m[~keep], n) == boundary(V, I[4 * q:].reshape(-1, 3), M[q:], N)
    print('PASS', name)
if not args.verify:
    reduce_copy()
verify(source)
if args.report:
    import runpy
    inventory = runpy.run_path(str(Path(__file__).with_name('inventory.py')))
    inventory['compare']([source, candidate], args.report)
