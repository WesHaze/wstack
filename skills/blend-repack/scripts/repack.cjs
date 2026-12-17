const fs=require('node:fs'),path=require('node:path'),z=require('node:zlib'),assert=require('node:assert/strict')
function hash(b){return require('node:crypto').createHash('sha256').update(b).digest('hex')}
function unpack(b){
  assert.equal(b.readUInt32LE(b.length-4),0x8f92eab1)
  const count=b.readUInt32LE(b.length-9),start=b.length-17-8*count
  assert.equal(b[start+8+8*count+4],0)
  assert.equal(b.readUInt32LE(start),0x184d2a5e)
  assert.equal(b.readUInt32LE(start+4),9+8*count)
  const frames=[]
  let pos=0
  for(let i=0;i<count;i++){
    const c=b.readUInt32LE(start+8+8*i),u=b.readUInt32LE(start+12+8*i)
    const frame=z.zstdDecompressSync(b.subarray(pos,pos+c))
    assert.equal(frame.length,u)
    frames.push(frame)
    pos+=c
  }
  assert.equal(pos,start)
  assert(frames.length && frames[0].length, "Unsupported empty first frame")
  let raw=Buffer.concat(frames)
  assert.equal(raw.subarray(0,7).toString(),'BLENDER')
  assert(raw.subarray(-64).includes('ENDB'))
  return {raw,count:frames.length,first:frames[0].length}
}
function pack({raw,first}){
  let chunks=[],sizes=[]
  for(let i=0;i<raw.length;){
    const next=raw.subarray(i,i+(i?16*1024*1024:first))
    const c=z.zstdCompressSync(next,{params:{[z.constants.ZSTD_c_compressionLevel]:19,[z.constants.ZSTD_c_checksumFlag]:1}})
    chunks.push(c);sizes.push(c.length,next.length);i+=next.length
  }
  const table=Buffer.alloc(17+4*sizes.length)
  ;[0x184d2a5e,table.length-8,...sizes,chunks.length].forEach((v,i)=>table.writeUInt32LE(v,4*i))
  table.writeUInt32LE(0x8f92eab1,table.length-4)
  return Buffer.concat([...chunks,table])
}
function inspect(blender,file){
  const check=`
import bpy,json,os,sys
source=sys.argv[sys.argv.index('--')+1]
assert os.path.samefile(bpy.data.filepath,source)
paths=sorted(set(bpy.utils.blend_paths(absolute=True, packed=False)))
print('BLEND_REPORT '+json.dumps(dict(objects=len(bpy.data.objects),libraries=len(bpy.data.libraries),
  dependencies=paths,unresolved=[p for p in paths if not os.path.exists(p)])), flush=True)
`
  const log=require('node:child_process').execFileSync(blender,
    ['-b','--factory-startup','--disable-autoexec',file,'--python-exit-code','1','--python-expr',check,'--',file],
    {encoding:'utf8',windowsHide:true})
  const line=log.split(/\r?\n/).find(x=>x.startsWith('BLEND_REPORT '))
  assert(line,'No Blender report')
  return JSON.parse(line.slice('BLEND_REPORT '.length))
}

function compareDependencies(source,copy){
  const before=new Set(source.dependencies)
  const after=new Set(copy.dependencies)
  return {
    sourceOnly:source.dependencies.filter(p=>!after.has(p)),
    copyOnly:copy.dependencies.filter(p=>!before.has(p)),
    newlyUnresolved:copy.unresolved.filter(p=>!source.unresolved.includes(p))
  }
}

function run(src,dst,{verify=false,blender}={}){
  assert(path.resolve(src).toLowerCase()!==path.resolve(dst).toLowerCase(),'Choose a distinct destination')
  const input=fs.readFileSync(src), a=unpack(input)
  if(!verify){
    const packed=pack(a)
    assert(unpack(packed).raw.equals(a.raw))
    fs.mkdirSync(path.dirname(dst),{recursive:true})
    fs.writeFileSync(dst,packed,{flag:'wx'})
  }
  const output=fs.readFileSync(dst)
  assert(a.raw.equals(unpack(output).raw),'Different decompressed Blender payload')
  const report={src,dst,originalBytes:input.length,copyBytes:output.length,
    savedBytes:input.length-output.length,sourceSHA256:hash(input),copySHA256:hash(output),
    payloadSHA256:hash(a.raw),byteEqual:true}
  if(blender){
    report.sourceScene=inspect(blender,src)
    report.copyScene=inspect(blender,dst)
    assert.equal(report.sourceScene.objects,report.copyScene.objects)
    assert.equal(report.sourceScene.libraries,report.copyScene.libraries)
    report.dependencyChanges=compareDependencies(report.sourceScene,report.copyScene)
  }
  return report
}

const usage = 'node repack.cjs [--verify] [--blender EXE] [--report FILE] source destination\n'+
  'Use a .blend file or folder. Process direct matches in filename order. A destination folder keeps input names.\n'+
  'Write new files or verify existing copies. Add Blender to compare dependencies and scene counts.\n'+
  'Reports include SHA-256 file and payload hashes, byte savings and any dependency changes.\n'+
  'Requires native Node Zstandard and seekable frames without seek-table checksums.'

function main(args){
  if(args.includes('--help')) return console.log(usage)
  const {values,positionals}=require('node:util').parseArgs({args,allowPositionals:true,options:{
    verify:{type:'boolean'},blender:{type:'string'},report:{type:'string'}
  }})
  assert(positionals.length===2,usage)
  const [source,dest]=positionals.map(x=>path.resolve(x))
  const folder=fs.statSync(source).isDirectory()
  const sources=folder ? fs.readdirSync(source,{withFileTypes:true})
    .filter(x=>x.isFile() && /\.blend$/i.test(x.name))
    .map(x=>path.join(source,x.name)).sort() : [source]
  assert(sources.length && sources.every(x=>/\.blend$/i.test(x)),usage)
  const toDir=folder || (fs.existsSync(dest)?fs.statSync(dest).isDirectory():!/\.blend$/i.test(dest))
  const jobs=sources.map(src=>[src,toDir?path.join(dest,path.basename(src)):dest])
  const report=values.report && path.resolve(values.report)
  if(report){
    assert(!fs.existsSync(report),'Report exists')
    assert(!jobs.some(([,out])=>out.toLowerCase()===report.toLowerCase()),'Report conflicts with output')
  }
  if(!values.verify)for(const [,out] of jobs)assert(!fs.existsSync(out),'Destination exists: '+out)
  const results=jobs.map(([src,dst])=>run(src,dst,values))
  if(report){
    fs.mkdirSync(path.dirname(report),{recursive:true})
    fs.writeFileSync(report,JSON.stringify(results,null,2),{flag:'wx'})
  }
  console.log(JSON.stringify(folder?results:results[0],null,2))
}

module.exports={pack,unpack,inspect,compareDependencies,run}
if(require.main===module)main(process.argv.slice(2))

