"""Prepare static visible mesh assemblies. Supply project settings for selection and scale."""
import bpy, collections, numpy as np, zipfile, xml.etree.ElementTree as ET, hashlib
from xml.sax.saxutils import quoteattr

import argparse, sys, json
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__, epilog=(
 "Select visible meshes by default. In model.json, print.collections selects primary "
 "collection prefixes, print.exclude rejects object name fragments, and print.include "
 "overrides both with object prefixes. Output defaults to the project output/Print folder. "
 "Scale defaults to print.scale or 1000. Coordinates are transformed to world space, "
 "translated together, scaled to millimetres and checked against the saved triangles." ))
parser.add_argument("project",type=Path,help="Project directory with model.json, JSON config or .blend file")
parser.add_argument("--input",type=Path,help="Override source file")
parser.add_argument("--out",type=Path,help="Destination directory")
parser.add_argument("--name",help="Output basename")
parser.add_argument("--scale",type=float,help="Scale denominator")
parser.add_argument("--selection", action="store_true", help="List selected objects and triangle counts without writing")
parser.add_argument("--compat", type=Path, help="Also write and audit a separate diagnostic 3MF file")
args=parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:])
config=args.project.resolve(strict=True)
if config.is_dir():config=config/"model.json"
cfg={} if config.suffix.lower()==".blend" else json.loads(config.read_text(encoding="utf8"))
root=config.parent
source=(args.input or (root/cfg["source"] if cfg else config)).resolve(strict=True)
name=args.name or cfg.get("name",source.stem)
if not name or Path(name).name!=name or name in (".",".."):parser.error("Choose a basename")
output=root/cfg.get("output","output")
opts=cfg.get("print",{})
scale=args.scale if args.scale is not None else opts.get("scale",1000)
if not np.isfinite(scale) or scale<=0:parser.error("Expected positive scale")
def include(o):
 if o.type!="MESH" or not o.visible_get():return False
 if o.name.startswith(tuple(opts.get("include",[]))):return True
 prefixes=tuple(opts.get("collections",[]))
 return (not prefixes or bool(o.users_collection and o.users_collection[0].name.startswith(prefixes))) and not any(k in o.name for k in opts.get("exclude",[]))
def edges(f):
 e=collections.defaultdict(list)
 for i,(a,b,c) in enumerate(f):
  for u,v in ((a,b),(b,c),(c,a)):e[min(u,v),max(u,v)].append((i,u<v))
 return e
def repair(o):
 m=o.data
 p=np.array([tuple(o.matrix_world@v.co) for v in m.vertices])
 f=np.array([tuple(t.vertices) for t in m.loop_triangles])
 A,B,C=p[f].transpose(1,0,2)
 keep=np.any(np.cross(B-A,C-A)!=0,axis=1)
 f=f[keep].tolist()
 d=collections.Counter(source=len(keep),zero_area=int((~keep).sum()))
 e=edges(f)
 d['initial_boundary']=sum(len(s)==1 for s in e.values())
 d['initial_conflicts']=sum(len(s)==2 and s[0][1]==s[1][1] for s in e.values())
 # Join only unambiguous exact matching free edges, never if that creates a new overloaded edge.
 pairs=collections.defaultdict(list)
 for (a,b),s in e.items():
  if len(s)==1:
   if tuple(p[a])>tuple(p[b]):a,b=b,a
   pairs[tuple(p[a]),tuple(p[b])].append((a,b))
 parent=list(range(len(p)))
 def root(a):
  while a!=parent[a]:a=parent[a]
  return a
 for pair in pairs.values():
  if len(pair)==2:
   for a,b in zip(*pair):parent[root(a)]=root(b)
 g=[[root(a) for a in t] for t in f]
 new=edges(g)
 if all(len(s)<=2 or s==e.get(k) for k,s in new.items()):f,e=g,new
 adj=[[] for _ in f]; bad=set()
 for s in e.values():
  if len(s)!=2:
   d['boundary' if len(s)==1 else 'overloaded']+=1
   bad.update(i for i,_ in s)
  else:
   (a,x),(b,y)=s
   adj[a].append((b,x==y));adj[b].append((a,x==y))
 flip={};solid=[];other=[];seen=set()
 for i in range(len(f)):
  if i in flip:continue
  comp=[i];flip[i]=False;ok=True
  for a in comp:
   if a in bad:ok=False
   for b,x in adj[a]:
    if b in flip:
     if flip[b]!=(flip[a]^x):ok=False
    else:comp.append(b);flip[b]=flip[a]^x
  if ok:
   t=np.array([f[j][::-1] if flip[j] else f[j] for j in comp])
   A,B,C=(p[t]-p[t[0,0]]).transpose(1,0,2)
   vol=np.einsum('ij,ij->',A,np.cross(B,C))/6
   if abs(vol)>1e-14:
    key=tuple(sorted(tuple(sorted(map(tuple,tri))) for tri in p[t]))
    if key in seen:
     d['duplicate_triangles']+=len(t)
     continue
    seen.add(key)
    d['reversed']+=sum(bool(flip[j])!=bool(vol<0) for j in comp)
    solid.extend(t[:,::-1] if vol<0 else t)
    d['shells']+=1;continue
  other.extend(f[j] for j in comp)
 d['solid']=len(solid);d['unresolved']=len(other)
 return p,solid,other,d
def prepare():
 out=args.out or output/'Print'
 path=out/(name+'-'+format(scale,'g')+'.3mf')
 bpy.ops.wm.open_mainfile(filepath=str(source))
 selected=[o for o in bpy.context.scene.objects if include(o) and len(o.data.polygons)]
 if not selected:parser.error("No visible mesh faces matched the selection")
 if args.selection:
  print(json.dumps({o.name:len(o.data.loop_triangles) for o in selected}))
  return
 if args.compat and (args.compat.exists() or args.compat.resolve() in (path.resolve(),(out/(name+'.json')).resolve())):
  parser.error("Choose a new, distinct diagnostic destination")
 if path.exists() or (out/(name+'.json')).exists():raise FileExistsError(out)
 out.mkdir(exist_ok=True,parents=True)
 original={};rows={};tot=collections.Counter(); parts=[]
 for o in selected:
  assert not o.modifiers, "Apply modifiers on a copy first"
  p,s,u,d=repair(o)
  original[o.name]=[tuple(t.vertices) for t in o.data.loop_triangles]
  rows[o.name]=dict(d);tot.update(d);parts.append((o.name,p,s,u))
 factor=bpy.context.scene.unit_settings.scale_length*1000/scale
 lo=np.min([p.min(0) for _,p,s,u in parts],0)
 hi=np.max([p.max(0) for _,p,s,u in parts],0)
 print(name,tot,lo,hi,hi-lo,flush=True)


 xml=['<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>']
 refs=[];expected={}
 def unique(p,f):
  tri=p[np.array(f)]
  a,b,c=tri.transpose(1,0,2)
  tri=tri[np.any(np.cross(b-a,c-a)!=0,axis=1)]
  return {tuple(sorted(map(tuple,t))) for t in tri}
 for label,p,s,u in parts:
  p=(p-lo)*factor
  expected[label]=unique(p,original[label])
  for kind,faces in [('model',s),('surface',u)]:
   if not len(faces):continue
   n=len(refs)+1
   refs.append(f'<component objectid="{n}"/>')
   idx,tri=np.unique(np.array(faces).flatten(),return_inverse=True)
   xml.append(f'<object id="{n}" type="{kind}" name={quoteattr(label)}><mesh><vertices>')
   xml.extend(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x,y,z in p[idx])
   xml.append('</vertices><triangles>')
   xml.extend(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a,b,c in tri.reshape(-1,3))
   xml.append('</triangles></mesh></object>')
 n=len(refs)+1
 xml.append(f'<object id="{n}" name={quoteattr(name+" 1 to "+format(scale,"g"))}><components>'+''.join(refs)+f'</components></object></resources><build><item objectid="{n}"/></build></model>')

 with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
  z.writestr('[Content_Types].xml','<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
  z.writestr('_rels/.rels','<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="r1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
  z.writestr('3D/3dmodel.model',''.join(xml))
 del xml
 expected_all={k:set(v) for k,v in expected.items()}
 with zipfile.ZipFile(path) as z:
  assert not z.testzip()
  for _,obj in ET.iterparse(z.open('3D/3dmodel.model')):
   if not obj.tag.endswith('}object') or 'type' not in obj.attrib:continue
   p=np.array([[float(v.get(k)) for k in 'xyz'] for v in obj[0][0]])
   f=[[int(t.get(k)) for k in ('v1','v2','v3')] for t in obj[0][1]]
   if obj.get('type')=='model':assert all(len(a)==2 and a[0][1]!=a[1][1] for a in edges(f).values())
   exp=expected[obj.get('name')]
   actual=unique(p,f)
   assert actual<=expected_all[obj.get('name')]
   exp.difference_update(actual)
   obj.clear()
 assert not any(expected.values())
 print('Verified',name,path.stat().st_size,flush=True)
 report=dict(total=dict(tot),parts=rows,source_min_m=lo.tolist(),dimensions_mm=((hi-lo)*factor).tolist(),bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
 (out/(name+'.json')).write_text(json.dumps(report,indent=2))
 del expected,expected_all,original,parts
 if args.compat:
  sys.dont_write_bytecode=True
  sys.path.insert(0,str(Path(__file__).resolve().parent))
  from compatibility import create
  create(path,args.compat)

prepare()
