"""Export visible static meshes with material slots and verify source attributes."""
import argparse, sys, json, os, struct
import bpy, numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_glb import audit

parser=argparse.ArgumentParser(
    description=__doc__,
    epilog="Reimports the GLB in a clean scene and verifies gzip. Project paths resolve relative "
           "to the config. Optional web settings: texture (packed JPEG), colors (material to RGBA "
           "tint), uv_scale and generator. Default destination: project output/Web.",
)
parser.add_argument("project",type=Path,help="Project directory with model.json, JSON config or .blend file")
parser.add_argument("--input",type=Path,help="Override source file")
parser.add_argument("--out",type=Path,help="Destination directory")
parser.add_argument("--name",help="Output basename")
parser.add_argument("--reduced",action="store_true",help="Use project Reduced copy as input")
args=parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:])
config=args.project.resolve(strict=True)
if config.is_dir():config=config/"model.json"
cfg={} if config.suffix.lower()==".blend" else json.loads(config.read_text(encoding="utf8"))
root=config.parent
source=(args.input or (root/cfg["source"] if cfg else config)).resolve(strict=True)
name=args.name or cfg.get("name",source.stem)
if not name or Path(name).name!=name or name in (".",".."):parser.error("Choose a basename")
output=root/cfg.get("output","output")


def read(items,key,n,dtype=np.float32):
    data=np.empty(len(items)*n,dtype)
    items.foreach_get(key,data)
    return data.reshape(-1,n)
def save(file,tag):
    bpy.ops.wm.open_mainfile(filepath=str(file.resolve()))
    dg=bpy.context.evaluated_depsgraph_get()
    objects=[o.evaluated_get(dg) for o in bpy.context.scene.objects if o.type=='MESH' and o.visible_get() and not o.hide_render]
    assert objects, "No visible meshes"
    assert all(not o.modifiers for o in objects), "Apply modifiers on an export copy"
    assert all(all(slot.link=="DATA" for slot in o.material_slots) for o in objects), "Use mesh material bindings"
    data=bytearray()
    g=dict(asset={'version':'2.0','generator':opts.get('generator','Static mesh export')},buffers=[],bufferViews=[],accessors=[],meshes=[],nodes=[],materials=[],scene=0,scenes=[{'nodes':[]}])
    def add(key,value):
        g[key].append(value)
        return len(g[key])-1
    def view(blob,**kw):
        i=add('bufferViews',dict(buffer=0,byteOffset=len(data),byteLength=len(blob),**kw))
        data.extend(blob)
        data.extend(bytes(-len(data)%4))
        return i
    def put(a,pos=False):
        assert np.isfinite(a).all()
        f=a.dtype==np.float32
        if not f:a=a.astype(np.uint16 if a.max()<65535 else np.uint32)
        v=view(a.tobytes(),target=34962 if f else 34963)
        b=dict(min=a.min(0).tolist(),max=a.max(0).tolist()) if pos else {}
        return add('accessors',dict(bufferView=v,componentType=5126 if f else (5123 if a.itemsize==2 else 5125),count=len(a),type=('VEC'+str(a.shape[1])) if f else 'SCALAR',**b))
    if colors:
        jpg=bpy.data.images[opts['texture']].packed_file.data
        g.update(images=[dict(bufferView=view(jpg),mimeType='image/jpeg')],textures=[dict(source=0)])
    mats={}
    def mat(m):
        if m.name not in mats:
            p=dict(baseColorFactor=list(m.diffuse_color),metallicFactor=m.metallic,roughnessFactor=m.roughness)
            if m.name in colors:
                p.update(baseColorTexture={'index':0},baseColorFactor=colors[m.name])
            mats[m.name]=add('materials',dict(name=m.name,pbrMetallicRoughness=p,doubleSided=True))
        return mats[m.name]
    def arrays(m):
        pos=read(m.vertices,'co',3)[:,[0,2,1]].copy()
        pos[:,2]*=-1
        tri=m.loop_triangles
        t=read(tri,'vertices',3,np.int32)
        material=read(tri,'material_index',1,np.int32).ravel()
        smooth=read(tri,'use_smooth',1,np.bool_).ravel()
        for k in np.unique(material):
            material_obj=m.materials[k]
            for sm in np.unique(smooth[material==k]):
                mask=(material==k)&(smooth==sm)
                verts=t[mask].ravel()
                attr={'POSITION':pos[verts]}
                if sm or material_obj.name in colors:
                    corners=read(tri,'loops',3,np.int32)[mask].ravel()
                    if sm:
                        ns=read(m.corner_normals,'vector',3)[corners][:,[0,2,1]].copy()
                        ns[:,2]*=-1
                        assert np.allclose(np.linalg.norm(ns,axis=1),1,atol=.0001)
                        attr['NORMAL']=ns
                    if material_obj.name in colors:
                        uv=read(m.uv_layers.active.data,'uv',2)[corners]*np.float32(opts.get('uv_scale',1))
                        uv[:,1]=1-uv[:,1]
                        attr['TEXCOORD_0']=uv
                yield material_obj,attr,verts
    cache={}
    def mesh(m):
        if m.name not in cache:
            prim=[]
            for material,attr,verts in arrays(m):
                a=np.concatenate(list(attr.values())+[verts.view(np.float32).reshape(-1,1)],axis=1)
                _,ids,idx=np.unique(a.view('V'+str(a.strides[0])).ravel(),return_index=True,return_inverse=True)
                order=np.argsort(ids)
                remap=np.empty_like(order)
                remap[order]=np.arange(len(ids))
                indices=remap[idx]
                prim.append(dict(attributes={k:put(v[ids[order]],k=='POSITION') for k,v in attr.items()},indices=put(indices),material=mat(material)))
            assert prim,m.name
            cache[m.name]=add('meshes',dict(name=m.name,primitives=prim))
        return cache[m.name]
    R=np.array([[1,0,0,0],[0,0,1,0],[0,-1,0,0],[0,0,0,1]],dtype=np.float64)
    for o in objects:
        g['scenes'][0]['nodes'].append(add('nodes',dict(name=o.name,mesh=mesh(o.data),matrix=(R@np.asarray(o.matrix_world)@R.T).T.ravel().tolist())))
    g['buffers']=[dict(byteLength=len(data))]
    js=json.dumps(g,separators=(',',':'),allow_nan=False).encode()
    js+=b' '*(-len(js)%4)
    path=out/(tag+'.glb')
    with path.open('xb') as stream:
        stream.write(struct.pack('<4sIII4s',b'glTF',2,28+len(js)+len(data),len(js),b'JSON'))
        stream.write(js)
        stream.write(struct.pack('<I4s',len(data),b'BIN\0'))
        stream.write(data)
    # Verify from disk against the evaluated scene, including each instance and every corner.
    raw=path.read_bytes()
    header=struct.unpack_from('<4sIII4s',raw)
    assert header[:3]==(b'glTF',2,len(raw))
    end=20+header[3]
    doc=json.loads(raw[20:end])
    assert struct.unpack_from('<I4s',raw,end)==(len(raw)-end-8,b'BIN\0')
    def get(i):
        a=doc['accessors'][i]
        v=doc['bufferViews'][a['bufferView']]
        n={'SCALAR':1,'VEC3':3,'VEC2':2}[a['type']]
        return np.frombuffer(raw,{5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']],a['count']*n,end+8+v['byteOffset']).reshape(-1,n)
    seen={}
    expanded=0
    for o,i in zip(objects,doc['scenes'][0]['nodes'],strict=True):
        node=doc['nodes'][i]
        assert node['name']==o.name and np.array_equal(R.T@np.array(node['matrix']).reshape(4,4).T@R,np.asarray(o.matrix_world))
        mm=doc['meshes'][node['mesh']]
        assert mm['name']==o.data.name
        if mm['name'] not in seen:
            count=0
            for (material,attrs,_),pr in zip(arrays(o.data),mm['primitives'],strict=True):
                ix=get(pr['indices']).ravel()
                count+=len(ix)//3
                assert doc['materials'][pr['material']]['name']==material.name
                for k,v in attrs.items():assert np.array_equal(get(pr['attributes'][k])[ix],v)
            assert count==len(o.data.loop_triangles)
            seen[mm['name']]=count
        expanded+=seen[mm['name']]
    return path, dict(objects=len(objects),meshes=len(seen),stored_triangles=sum(seen.values()),expanded_triangles=expanded)

opts=cfg.get("web",{})
colors=opts.get("colors",{})
out=args.out or output/"Web"
out.mkdir(exist_ok=True,parents=True)
if args.reduced and not args.input:
    source=output/"Reduced"/(cfg.get("name",name)+".blend")
for suffix in (".glb",".glb.gz",".json"):
    if (out/(name+suffix)).exists():raise FileExistsError(out/(name+suffix))
if not bpy.app.background:
    parser.error("Use a disposable background Blender process.")
path, result = save(source,name)
checked = audit(path, create_gzip=True)
assert checked["instances"] == result["objects"]
for key in ("stored_triangles","expanded_triangles"):
    assert result[key] == checked[key]
try:
    origin = Path(os.path.relpath(source,out))
except ValueError:  # Different Windows drives
    origin = source
result.update(source=origin.as_posix(), source_bytes=source.stat().st_size,
              glb_bytes=checked["glb_bytes"], gzip_bytes=checked["gzip_bytes"],
              sha256=checked["sha256"],
              checked="Indexed triangle positions, materials, exported normals and UVs, world matrices, Blender reimport counts, gzip round trip")
with path.with_suffix(".json").open("x", encoding="utf-8") as stream:
    json.dump(result,stream,indent=2)
print(result,flush=True)
