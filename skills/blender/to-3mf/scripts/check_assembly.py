"""Audit local single-part XML 3MF assemblies and optionally compare a slicer copy."""
from pathlib import Path
import argparse, collections, hashlib, json, zipfile
import xml.etree.ElementTree as ET

def read(path):
    with zipfile.ZipFile(path) as z:
        if z.testzip() or [n for n in z.namelist() if n.lower().endswith('.model')] != ['3D/3dmodel.model']:
            raise ValueError('Expected intact single-model 3MF')
        return z.read('3D/3dmodel.model')

def audit(path, match=None):
    raw = read(path)
    if match and read(match) != raw.replace(b'type="surface"', b'type="model"'):
        raise ValueError('Unexpected XML differences in compatibility copy')
    root = ET.fromstring(raw)
    counts = collections.Counter()
    for obj in root.findall('./{*}resources/{*}object'):
        mesh = obj.find('{*}mesh')
        if mesh is None:
            continue
        kind = obj.get('type','model')
        n = len(mesh.find('{*}vertices'))
        edges = collections.Counter()
        for tri in mesh.find('{*}triangles'):
            a,b,c = (int(tri.get(k)) for k in ('v1','v2','v3'))
            if min(a,b,c)<0 or max(a,b,c)>=n or len({a,b,c})<3:
                raise ValueError(f'Invalid indices in {obj.get("name")}')
            counts[kind+'_triangles'] += 1
            edges.update(((a,b),(b,c),(c,a)))
        if not edges:
            raise ValueError('Empty mesh')
        if kind=='model' and any(v!=1 or edges[b,a]!=1 for (a,b),v in edges.items()):
            raise ValueError(f'Open or inconsistent model edges in {obj.get("name")}')
    if not counts:
        raise ValueError('No triangles')
    return dict(counts, path=str(path), unit=root.get('unit','millimeter'),
                xml_sha256=hashlib.sha256(raw).hexdigest(),compat_checked=bool(match))


def inputs(items):
    for item in items:
        path = item.resolve(strict=True)
        if path.is_dir():
            files = sorted(x for x in path.iterdir() if x.is_file() and x.suffix.lower()=='.3mf')
            if not files:
                raise ValueError(f'No .3mf files in {path}')
            yield from files
        else:
            yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assembly', nargs='+', type=Path, help='Files or folders. Read direct .3mf children in filename order.')
    parser.add_argument('--compat', type=Path, help='Diagnostic copy or directory of matching filenames')
    parser.add_argument('--report', type=Path, help='New JSON file for the combined results')
    args = parser.parse_args()
    paths = list(inputs(args.assembly))
    compat = args.compat
    if compat and len(paths)>1 and not compat.is_dir():
        parser.error('Supply a matching compatibility directory for multiple files')
    results = []
    for path in paths:
        match = compat / path.name if compat and compat.is_dir() else compat
        result = audit(path, match)
        results.append(result)
        print(json.dumps(result))
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        with args.report.open('x', encoding='utf-8') as stream:
            json.dump(results,stream,indent=2)


if __name__ == '__main__':
    main()
