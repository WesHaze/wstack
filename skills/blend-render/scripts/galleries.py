"""Verify PNGs and write an offline gallery. Use --check to compare an existing page."""
import html, re
from urllib.parse import quote
import sys, os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from view_project import parser_for, resolve, digest, dimensions, checked_manifest

parser=parser_for(__doc__)
parser.add_argument("--page",type=Path,help="HTML destination")
parser.add_argument("--check",action="store_true",help="Verify existing HTML without writing")
parser.add_argument("--replace",action="store_true",help="Refresh an existing gallery")
parser.add_argument("--partial",action="store_true",help="Show completed timeline frames only")
args=resolve(parser,sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:])
root,source,name,folder=args.root,args.source,args.name,args.folder
settings,render=args.gallery,args.render
page_path=(args.page or root/settings.get("file","Gezichten.html")).resolve()
if page_path.suffix.lower()!=".html":parser.error("Choose an HTML page")

def link(f):
    if not f.is_file():raise FileNotFoundError(f)
    return html.escape(quote(Path(os.path.relpath(f,page_path.parent)).as_posix(),safe="/ -._"))
meta=checked_manifest(args,digest(source))
if not meta["views"]:parser.error("No rendered frames")
if not args.partial and render.get("frames"):assert len(meta["views"])==render["frames"]
choices=[]
for row in meta["views"]:
    i=row["frame"]
    f=folder/row["file"]
    actual=dimensions(f)
    size=render.get("overrides",{}).get(str(i),render.get("size"))
    if size:
        if list(actual)!=size:raise ValueError(f"Unexpected image size: {f}")
    choices.append((link(f),re.sub(r"^\d+\s*[|•]\s*","",row["camera"])))
if not args.partial:
    for suffix,label in settings.get("details",[]):
        f=folder/(name+"-"+suffix+".png")
        dimensions(f)
        choices.append((link(f),label))
style=Path(__file__).with_name("gallery.css").read_text(encoding="utf8")
painting=link(root/settings["painting"]) if settings.get("painting") else ""
credit,ref,town,year,intro=[html.escape(str(settings.get(k,""))) for k in ("credit","ref","town","year","intro")]
if ref and not ref.startswith(("https://","http://")):parser.error("Invalid reference URL")
links="".join(f'<a href="{link(root/url)}">{html.escape(label)}</a>' for url,label in settings.get("links",[]))
options="".join(f'<option value="{file}">{i:02} · {html.escape(title)}</option>' for i,(file,title) in enumerate(choices,1))
first=choices[0][0]
name=html.escape(name)
page=f"""<!doctype html>
<html lang="nl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} · circa {year}</title>
<style>{style}</style>
<header><div><small>{town} &nbsp; / &nbsp; omstreeks {year}</small><h1>{name}</h1></div><a href="{link(source)}">Blender-model</a></header>
<nav aria-label="Gezichtspunt"><button id="prev" aria-label="Vorige">←</button><select id="keuze" aria-label="Aanzicht">{options}</select><button id="next" aria-label="Volgende">→</button><button id="vergelijk" aria-pressed="true">Schilderij erbij</button><a id="download" href="{first}" download>PNG downloaden</a></nav>
<figure><a id="open" href="{first}"><img alt="{html.escape(choices[0][1])}" id="foto" src="{first}"></a><figcaption id="titel" aria-live="polite"></figcaption></figure>
<figure id="bron"><a href="{ref}"><img src="{painting}" alt="{credit}"></a><figcaption>{credit}</figcaption>
<p id="uitleg">{intro}</p></figure>
<footer>{links}</footer>
""" + """<script>
const el=id=>document.getElementById(id),pick=el('keuze')
function show(index){
 pick.selectedIndex=(index+pick.length)%pick.length
 const name=pick.selectedOptions[0].text
 el('foto').alt=name
 el('foto').src=el('open').href=el('download').href=pick.value
 el('titel').textContent=name+'   /   '+pick.length
}
function fromHash(){
 const i=Number(location.hash.slice(1))
 show(Number.isInteger(i)&&i>0&&i<=pick.length?i-1:0)
}
function go(i){show(i);location.hash=pick.selectedIndex+1}
pick.onchange=()=>go(pick.selectedIndex)
el('prev').onclick=()=>go(pick.selectedIndex-1)
el('next').onclick=()=>go(pick.selectedIndex+1)
el('vergelijk').onclick=e=>{el('bron').hidden=!el('bron').hidden;e.currentTarget.setAttribute('aria-pressed',String(!el('bron').hidden))}
document.onkeydown=e=>{if(e.target===pick||e.altKey||e.ctrlKey||e.metaKey)return;if(e.key==='ArrowRight')go(pick.selectedIndex+1);if(e.key==='ArrowLeft')go(pick.selectedIndex-1)}
window.onhashchange=fromHash
fromHash()
</script></html>"""

if not painting:
    page=re.sub('<figure id="bron">.*?</figure>','',page,flags=re.S)
    page=re.sub('<button id="vergelijk".*?</button>','',page)
    page=re.sub("^el\\('vergelijk'\\).*\\n","",page,flags=re.M)
if not year:page=page.replace(" · circa </title>","</title>").replace(" &nbsp; / &nbsp; omstreeks ","")
if args.check:
    assert page_path.read_text(encoding="utf8")==page,"Gallery differs"
else:
    page_path.parent.mkdir(exist_ok=True,parents=True)
    with page_path.open("w" if args.replace else "x",encoding="utf8") as f:f.write(page)
print(name,len(choices),"verified")
