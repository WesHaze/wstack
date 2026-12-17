"""Render saved marker cameras in background Blender. Resume a verified batch."""
import bpy, time, sys, json, os, runpy
from pathlib import Path
scripts=Path(__file__).resolve().parent
sys.path.insert(0,str(scripts))
from view_project import parser_for, resolve, digest, dimensions, checked_manifest

parser=parser_for(__doc__)
parser.add_argument("--frames",nargs="+",type=int,help="Render a subset of the marker frames")
parser.add_argument("--device",default="AUTO",choices=["AUTO","CPU","OPTIX","CUDA","HIP","METAL","ONEAPI"])
parser.add_argument("--details",type=Path,help="Run a reviewed project script accepting --input and --out")
parser.add_argument("--gallery",dest="gallery_page",type=Path,help="Publish a new gallery after rendering. Frame subsets produce previews.")
args=resolve(parser,sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:])
source,name,dest,opts=args.source,args.name,args.folder,args.render
if not bpy.app.background:parser.error("Use a disposable Blender background process")
if args.gallery_page and args.gallery_page.exists():parser.error("Choose a new gallery destination")
prefs=bpy.context.preferences.addons['cycles'].preferences
gpu=False
for backend in (["OPTIX","METAL","HIP","CUDA","ONEAPI"] if args.device=="AUTO" else [args.device]):
    if backend=="CPU":break
    try:
        prefs.compute_device_type=backend
        prefs.refresh_devices()
    except (TypeError,RuntimeError):continue
    for dev in prefs.devices:dev.use=dev.type==backend
    if any(dev.use for dev in prefs.devices):
        gpu=True
        break
if not gpu and args.device not in ("AUTO","CPU"):parser.error("Device unavailable")
bpy.ops.wm.open_mainfile(filepath=str(source),load_ui=False)
s=bpy.context.scene

dest.mkdir(exist_ok=True,parents=True)
s.render.use_persistent_data=True
s.render.image_settings.file_format='PNG'
s.cycles.device='GPU' if gpu else 'CPU'
markers={m.frame:m.camera for m in s.timeline_markers if m.camera}
if not markers and s.camera:markers[s.frame_current]=s.camera
if not markers:parser.error("No active camera or camera markers")
if opts.get("frames"):assert len(markers)==opts["frames"]
selected=set(args.frames or markers)
if not selected<=markers.keys():parser.error("Unknown camera frame")
manifest=dest/'cameras.json'
header=dict(source=source.name,sha256=digest(source),samples=s.cycles.samples,views=[])
done={}
if manifest.exists():
    old=checked_manifest(args,header["sha256"])
    done={v["frame"]:v for v in old["views"]}
    assert done.keys()<=markers.keys()
    for i,rec in done.items():
        assert rec["file"]==f"{name}-{i:02d}.png" and rec["camera"]==markers[i].name

base=opts.get("size",[s.render.resolution_x,s.render.resolution_y])
for i,cam in sorted(markers.items()):
    if i not in selected:continue
    s.frame_set(i)
    s.camera=cam
    s.render.resolution_x,s.render.resolution_y=opts.get("overrides",{}).get(str(i),base)
    target=dest/f"{name}-{i:02d}.png"
    if i in done:
        assert dimensions(target)==tuple(v*s.render.resolution_percentage//100 for v in (s.render.resolution_x,s.render.resolution_y))
        continue
    if target.exists():raise FileExistsError(target)
    s.render.filepath=str(dest/f".render-{os.getpid()}.png")
    start=time.time()
    if "FINISHED" not in bpy.ops.render.render(write_still=True):raise RuntimeError(f"Render failed: {i}")
    Path(s.render.filepath).rename(target)
    done[i]=dict(frame=i,camera=cam.name,file=target.name,sha256=digest(target),seconds=round(time.time()-start,1))
    header["views"]=[done[k] for k in sorted(done)]
    temp=manifest.with_suffix(".json.tmp")
    temp.write_text(json.dumps(header,ensure_ascii=False,indent=2),encoding="utf8")
    temp.replace(manifest)
    print("DONE",name,i,cam.name,flush=True)
print("Verified",len(done),"of",len(markers))

def run_step(script,arguments):
    saved=sys.argv
    try:
        sys.argv=[str(script),"--",*map(str,arguments)]
        runpy.run_path(str(script),run_name="__main__")
    finally:
        sys.argv=saved

shared=["--input",source,"--out",dest]
if args.details:
    run_step(args.details.resolve(strict=True),shared)
if args.gallery_page:
    params=[args.project,*shared,"--name",name,"--page",args.gallery_page]
    if len(done)<len(markers):params.append("--partial")
    run_step(scripts/"galleries.py",params)

