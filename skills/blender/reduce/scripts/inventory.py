"""Inventory base meshes in background Blender and compare each candidate to the first file."""
import argparse, bpy, collections, hashlib, json, sys
from pathlib import Path

def inputs(items):
    for item in items:
        path = Path(item).resolve(strict=True)
        if path.is_dir():
            files = sorted((x for x in path.iterdir() if x.is_file() and x.suffix.lower() == ".blend"), key=lambda x:x.name)
            if not files:
                raise FileNotFoundError(f"No .blend files in {path}")
            yield from files
        else:
            yield path


def snapshot(file):
    bpy.ops.wm.open_mainfile(filepath=str(file), load_ui=False)
    assert Path(bpy.data.filepath).resolve() == file
    scene = bpy.context.scene
    objs = [o for o in scene.objects if o.type == 'MESH']
    counts = collections.Counter(o.data for o in objs)
    rows = sorted([dict(mesh=m.name, instances=n, vertices=len(m.vertices),
                        polygons=len(m.polygons), triangles=len(m.loop_triangles),
                        uv_layers=len(m.uv_layers)) for m,n in counts.items()],
                  key=lambda r:r['triangles']*r['instances'],reverse=True)
    return dict(file=str(file), view_layer=bpy.context.view_layer.name, bytes=file.stat().st_size, scene=scene.name,
        frame=scene.frame_current, scale_length=scene.unit_settings.scale_length,
        object_types=dict(collections.Counter(o.type for o in scene.objects)),
        modifiers=dict(collections.Counter(x.type for o in objs for x in o.modifiers)),
        libraries=[l.filepath for l in bpy.data.libraries],
        images={i.name:hashlib.sha256(i.packed_file.data).hexdigest() if i.packed_file else i.filepath for i in bpy.data.images},
        file_polygons=sum(len(m.polygons) for m in bpy.data.meshes), file_triangles=sum(len(m.loop_triangles) for m in bpy.data.meshes), scene_polygons=sum(r['polygons'] for r in rows),
        scene_triangles=sum(r['triangles'] for r in rows),
        expanded_triangles=sum(r['triangles']*r['instances'] for r in rows),
        meshes=rows)

def compare(files, destination=None):
    results = []
    for path in inputs(files):
        report = snapshot(path)
        if results:
            baseline = results[0]
            report['delta_from_source'] = {key: report[key]-baseline[key] for key in
                ('bytes','file_polygons','file_triangles','scene_polygons','scene_triangles','expanded_triangles')}
            report['changed_fields'] = [key for key in ('scene','view_layer','frame','scale_length',
                'object_types','modifiers','libraries','images') if report[key] != baseline[key]]
        results.append(report)
        print(json.dumps(report),flush=True)
    if destination:
        destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open("x", encoding="utf-8") as stream:
            json.dump(results,stream,indent=2)
    return results

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", help="Source followed by candidates. Folders expand nonrecursively in filename order.")
    parser.add_argument("--report", type=Path, help="Create a JSON comparison report")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    compare(args.files,args.report)
