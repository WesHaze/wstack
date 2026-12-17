"""Check static embedded triangle GLBs in a disposable background Blender session."""
import argparse, bpy, gzip, hashlib, json, struct, sys
from pathlib import Path

def audit(f, gz=None, create_gzip=False):
    """Reset Blender, reimport the saved GLB and check the transfer copy."""
    data = f.read_bytes()
    magic, version, size, length, kind = struct.unpack_from('<4sIII4s',data)
    assert (magic,version,size,kind)==(b'glTF',2,len(data),b'JSON')
    doc = json.loads(data[20:20+length])
    assert not any('uri' in asset for key in ('images','buffers') for asset in doc.get(key,[])), 'Expected embedded resources'
    counts = []
    for mesh in doc['meshes']:
        total = 0
        for p in mesh['primitives']:
            assert p.get('mode',4)==4, 'Expected triangle lists'
            n = doc['accessors'][p.get('indices',p['attributes']['POSITION'])]['count']
            assert n%3==0
            total += n//3
        counts.append(total)
    nodes = doc['nodes']
    todo = list(doc['scenes'][doc.get('scene',0)]['nodes'])
    seen = set()
    expanded = instances = 0
    while todo:
        i = todo.pop()
        assert i not in seen
        seen.add(i)
        node = nodes[i]
        assert 'EXT_mesh_gpu_instancing' not in node.get('extensions',{})
        todo.extend(node.get('children',[]))
        if 'mesh' in node:
            expanded += counts[node['mesh']]
            instances += 1
    gz = gz or f.with_suffix('.glb.gz')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    status = bpy.ops.import_scene.gltf(filepath=str(f))
    assert 'FINISHED' in status
    objects = [o for o in bpy.context.scene.objects if o.type=='MESH']
    assert len(objects)==instances and sum(len(o.data.loop_triangles) for o in objects)==expanded
    if create_gzip and not gz.exists():
        gz.parent.mkdir(parents=True,exist_ok=True)
        payload = gzip.compress(data, compresslevel=6, mtime=0)
        with gz.open("xb") as stream:
            stream.write(payload)
    if gz.exists():
        assert gzip.decompress(gz.read_bytes()) == data, "Gzip payload differs from GLB"
    return dict(path=str(f),gzip_path=str(gz) if gz.exists() else None,sha256=hashlib.sha256(data).hexdigest(),
        glb_bytes=size,gzip_bytes=gz.stat().st_size if gz.exists() else None,
        stored_triangles=sum(counts),expanded_triangles=expanded,instances=instances)


def inputs(items, parser):
    for item in items:
        path = Path(item).resolve(strict=True)
        if path.is_dir():
            files = sorted((x for x in path.iterdir() if x.is_file() and x.suffix.lower() == ".glb"), key=lambda x:x.name)
            if not files:
                parser.error(f"No .glb files in {path}")
            yield from files
        else:
            yield path


def main():
    parser = argparse.ArgumentParser(
        prog="blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P check_glb.py --",
        description=__doc__,
    )
    parser.add_argument("paths", nargs="+", type=Path, help="GLBs to reimport. Resets the scene per file.")
    parser.add_argument("--gzip", action="store_true", help="Create missing .glb.gz siblings. Always verify existing copies.")
    parser.add_argument("--report", type=Path, help="New JSON report file containing an array of results")
    parser.add_argument("--gzip-dir", type=Path, help="Create or verify gzip files in this directory")
    parser.add_argument("--gzip-file", type=Path, help="Explicit gzip destination for a single GLB")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if not bpy.app.background:
        parser.error("Use a disposable background Blender process.")
    paths = list(inputs(args.paths, parser))
    if args.gzip_file and (len(paths)!=1 or args.gzip_dir):
        parser.error("Choose one GLB and one gzip destination")
    if args.gzip_dir and len({p.name.casefold() for p in paths}) != len(paths):
        parser.error("Duplicate gzip output names")
    results = []
    for path in paths:
        gz = args.gzip_file or (args.gzip_dir or path.parent)/(path.name+'.gz')
        result = audit(path, gz, bool(args.gzip or args.gzip_dir or args.gzip_file))
        results.append(result)
        print(json.dumps(result), flush=True)

    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(results,stream,indent=2)


if __name__ == "__main__":
    main()
