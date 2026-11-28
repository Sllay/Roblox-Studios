"""R12 bounded offline drainage, supported water, basin containment and flow descriptors."""
from __future__ import annotations
import argparse
from collections import deque
import heapq
import itertools
import json
import math
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

from spatial_core import ROOT,STEP,canonical,digest,fields,ident,need,number,load,vec,bounds,contains,overlaps
from terrain_compiler import decode,cell_rows,make_packet,patch,apply_patch,read_packet,quantize,compile_chunk
from world_observatory import Volume,UNKNOWN,bundle
from environment_fields import Environment

MAX_CELLS=32768
MAX_RIVERS=8
MAX_LAKES=8
HORIZONTAL=((-1,0),(0,-1),(0,1),(1,0))
DIRS=((-1,0,0),(1,0,0),(0,-1,0),(0,1,0),(0,0,-1),(0,0,1))

def add(a,b):return tuple(x+y for x,y in zip(a,b))
def xz(v):
    need(type(v) is list and len(v)==2 and all(type(x) is int and abs(x)<=32000 for x in v),"Expected integer XZ cell")
    return tuple(v)
def dry(c):return c==(0,0,0)
def rock(c):return c!=UNKNOWN and c[1]==255 and c[2]==0
def stud_center(k):return [x*STEP+2 for x in k]

def validate_plan(raw):
    p=json.loads(canonical(raw))
    fields(p,("schemaVersion","worldId","rivers","lakes"))
    need(type(p["schemaVersion"]) is int and p["schemaVersion"]==1,"Hydrology version")
    ident(p["worldId"])
    need(type(p["rivers"]) is list and len(p["rivers"])<=MAX_RIVERS,"River budget")
    need(type(p["lakes"]) is list and len(p["lakes"])<=MAX_LAKES,"Lake budget")
    need(bool(p["rivers"] or p["lakes"]),"Empty plan")
    ids=set()
    for r in p["rivers"]:
        fields(r,("id","sourceXZ","outletXZ","bedBandY","depthStuds","maxDropStuds","relativeDischarge"))
        ident(r["id"]);need(r["id"] not in ids,"Duplicate water feature ID");ids.add(r["id"])
        need(xz(r["sourceXZ"])!=xz(r["outletXZ"]),"River source equals outlet")
        b=r["bedBandY"]
        need(type(b) is list and len(b)==2 and all(type(x) is int and abs(x)<=32000 for x in b) and b[0]<b[1],"Bed band in cell coordinates")
        number(r["depthStuds"],STEP/255,STEP)
        need(type(r["maxDropStuds"]) is int and STEP<=r["maxDropStuds"]<=64 and r["maxDropStuds"]%STEP==0,"Drop budget")
        number(r["relativeDischarge"],.001,10000)
    for l in p["lakes"]:
        fields(l,("id","seedCell","levelStuds"))
        ident(l["id"]);need(l["id"] not in ids,"Duplicate water feature ID");ids.add(l["id"])
        vec(l["seedCell"],True)
        need(type(l["levelStuds"]) is int and abs(l["levelStuds"])<=128000 and l["levelStuds"]%STEP==0,"Aligned lake level")
    return p

def bed_map(v,band):
    lo,hi=band
    need(v.origin[1]<=lo<hi<=v.end[1]-1,"Bed band outside known ROI or no overhead sample")
    beds={}
    for x,z in itertools.product(range(v.origin[0],v.end[0]),range(v.origin[2],v.end[2])):
        # Explicit vertical band, highest nonempty surface only. Do not skip
        # an unsupported partial obstruction to pick a hidden floor underneath.
        for y in range(hi-1,lo-1,-1):
            c=v.get((x,y,z))
            if c[1]>0:
                if rock(c) and dry(v.get((x,y+1,z))):beds[(x,z)]=y+1
                break
    return beds

def edge_allowed(v,beds,a,b,max_drop):
    if a not in beds or b not in beds:return False
    ay,by=beds[a],beds[b]
    if not 0<=ay-by<=max_drop:return False
    # Horizontal crossing at upstream elevation, then clear downward column
    # on downstream side. Never tunnel through solid or unknown cells.
    return all(dry(v.get((b[0],y,b[1]))) for y in range(by,ay+1))

def drainage(v,beds,outlet,max_drop):
    need(outlet in beds,"Outlet has no fully supported clear bed")
    distance={outlet:0};next_step={};q=[(0,outlet)]
    # Reverse Dijkstra from explicit outlet; positive cost prevents plateau cycles.
    while q:
        cost,b=heapq.heappop(q)
        if cost!=distance[b]:continue
        for d in HORIZONTAL:
            a=add(b,d)
            if not edge_allowed(v,beds,a,b,max_drop):continue
            new=cost+1+(beds[a]-beds[b])
            if new<distance.get(a,math.inf):
                distance[a]=new;next_step[a]=b;heapq.heappush(q,(new,a))
            elif new==distance.get(a) and b<next_step[a]:
                next_step[a]=b
    return distance,next_step

def solve_river(v,r):
    beds=bed_map(v,r["bedBandY"])
    source,outlet=xz(r["sourceXZ"]),xz(r["outletXZ"])
    dist,nxt=drainage(v,beds,outlet,r["maxDropStuds"]//STEP)
    need(source in dist,"No supported downhill route to outlet; revise geology or anchors")
    chain=[source]
    while chain[-1]!=outlet:
        need(len(chain)<=len(beds),"Drainage cycle")
        chain.append(nxt[chain[-1]])
    level=quantize(r["depthStuds"]/STEP)
    # Record actual quantized liquid depth, not the unrepresentable requested float.
    depth=level*STEP/255
    wet={};flow=[];falls=[];profile=[]
    for i,k in enumerate(chain):
        x,z=k;y=beds[k];cell=(x,y,z)
        wet[cell]=level
        top=y*STEP+depth
        profile.append({"cell":list(cell),"bedYStuds":y*STEP,"surfaceYStuds":top})
        if i+1==len(chain):
            flow.append({"cell":list(cell),"direction":None,"relativeDischarge":r["relativeDischarge"],"outlet":True})
            continue
        b=chain[i+1];by=beds[b];drop=(y-by)*STEP
        dx,dz=b[0]-x,b[1]-z
        length=math.hypot(STEP,drop)
        flow.append({"cell":list(cell),"direction":[dx*STEP/length,-drop/length,dz*STEP/length],
                     "relativeDischarge":r["relativeDischarge"],"outlet":False})
        if drop:
            # Candidate vertical waterfall sheet at boundary; no unsupported
            # liquid voxels are emitted and no diagonal mesh is generated here.
            falls.append({"fromCell":list(cell),"toCell":[b[0],by,b[1]],"dropStuds":drop,
                          "upperSurfaceYStuds":top,"lowerSurfaceYStuds":by*STEP+depth,
                          "widthStuds":STEP,"clearColumn":[[b[0],yy,b[1]] for yy in range(by,y+1)],
                          "renderMode":"waterfall_descriptor_only"})
    graph=[{"xz":list(k),"bedYStuds":beds[k]*STEP,"costToOutlet":dist[k],
            "nextXZ":list(nxt[k]) if k in nxt else None} for k in sorted(dist)]
    return wet,{"id":r["id"],"kind":"river","profile":profile,"flow":flow,"waterfalls":falls,
                "eligibleColumns":len(beds),"reachableColumns":len(dist),"drainage":graph,
                "outletXZ":list(outlet),"relativeDischarge":r["relativeDischarge"],
                "depthStuds":depth,"nativeWaterfallGenerated":False}

def solve_lake(v,r):
    level=r["levelStuds"]//STEP;seed=tuple(r["seedCell"])
    need(v.origin[1]<level<v.end[1],"Lake level needs known layer above and floor below")
    need(v.has(seed) and seed[1]<level and dry(v.get(seed)),"Lake seed must be dry air below level")
    q=deque([seed]);wet={seed}
    while q:
        k=q.popleft()
        # Touching any lateral/bottom ROI boundary below level is a possible leak.
        need(k[0] not in (v.origin[0],v.end[0]-1) and k[2] not in (v.origin[2],v.end[2]-1)
             and k[1]!=v.origin[1],"Basin leaks or containment not covered")
        for d in DIRS:
            n=add(k,d)
            if n[1]>=level:continue
            c=v.get(n)
            need(c!=UNKNOWN,"Unknown basin boundary")
            if rock(c):continue
            need(dry(c),"Partial solid or preexisting water at basin boundary; containment uncertain")
            if n not in wet:wet.add(n);q.append(n)
    for k in wet:
        below=add(k,(0,-1,0))
        need(below in wet or rock(v.get(below)),"Lake cell has no supported water column")
    return {k:255 for k in wet},{"id":r["id"],"kind":"lake","levelStuds":r["levelStuds"],
        "wetCells":len(wet),"volumeStud3":len(wet)*STEP**3,"containedWithinROI":True,
        "flowDirection":[0,0,0],"spillwayGenerated":False}

def solve(v,raw):
    p=validate_plan(raw)
    need(p["worldId"]==v.world_id,"Hydrology world mismatch")
    need(math.prod(v.shape)<=MAX_CELLS and v.receipt()["completeCoverage"],"Hydrology requires bounded complete voxel coverage")
    need(all(v.get(k)[2]==0 for k in v.cells()),"Hydrology requires dry baseline; do not overwrite existing water")
    wet={};reports=[]
    for key,fn in (("rivers",solve_river),("lakes",solve_lake)):
        for r in sorted(p[key],key=lambda x:x["id"]):
            part,proof=fn(v,r)
            need(not wet.keys()&part.keys(),"Water features overlap; confluence/spillway needs reviewed plan")
            wet.update(part);reports.append(proof)
    for k,l in wet.items():
        need(dry(v.get(k)) and 0<l<=255,"Liquid intersects baseline solid")
        below=add(k,(0,-1,0))
        need(rock(v.get(below)) or wet.get(below)==255,"Unsupported native water")
    rows=[{"cell":list(k),"liquidU8":wet[k]} for k in sorted(wet)]
    body={"schemaVersion":1,"worldId":v.world_id,"profileDigest":digest(p),"baseline":v.receipt(),
          "features":reports,"wetCells":rows,"wetCellCount":len(wet),
          "liquidVolumeStud3":sum(wet.values())*STEP**3/255,
          "solidIntersectionCount":0,"unsupportedLiquidCells":0,
          "evidenceLevel":"offline_hydrology","physicsSimulated":False,"clientRendered":False,"remoteMutationAuthorized":False}
    return wet,{**body,"planDigest":digest(body)}

def apply(v,targets,raw):
    wet,proof=solve(v,raw)
    need(type(targets) is list and 1<=len(targets)<=64,"Target budget")
    seen=set();result=[]
    for i,p in enumerate(targets):
        need(p["worldId"]==v.world_id and contains(v.bounds,p["bounds"]),"Target scope")
        need(all(not overlaps(p["bounds"],q["bounds"]) for q in targets[:i]),"Target cores overlap")
        data=decode(p);out=bytearray(data)
        for j,(k,c) in enumerate(cell_rows(p,data)):
            need(c==v.get(k),"Target differs from dry baseline")
            if k in wet:
                out[j*3+2]=wet[k];seen.add(k)
        need(out[::3]==data[::3] and out[1::3]==data[1::3],"Hydrology changed solid/material")
        packet=make_packet(v.world_id,p["bounds"],out,evidence="offline_patched",
                           dependency=digest({"source":p["packetDigest"],"wetCells":[x for x in proof["wetCells"] if contains_cell(p["bounds"],x["cell"])]}))
        ch=patch(p,packet)
        need(decode(apply_patch(packet,ch,reverse=True))==data,"Hydrology inverse failed")
        result.append((packet,ch))
    need(seen==set(wet),"Wet cells outside selected target cores")
    return result,proof

def contains_cell(b,k):return all(b[i]//STEP<=k[i]<b[i+3]//STEP for i in range(3))

def output(v,targets,plan,out,environment=None):
    out=Path(out).absolute()
    need(out.resolve()==out and not out.exists() and not out.is_relative_to(ROOT/"games"),"New isolated output required")
    result,proof=apply(v,targets,plan)
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".hydrology-",dir=out.parent))
    try:
        for i,(packet,ch) in enumerate(result):
            (tmp/f"{i:03d}-packet.json").write_bytes(canonical(packet)+b"\n")
            (tmp/f"{i:03d}-patch.json").write_bytes(canonical(ch)+b"\n")
        before=Volume(targets,v.bounds);after=Volume([x[0] for x in result],v.bounds)
        obs=bundle(after,tmp/"observatory",before=before)
        diff=obs["comparison"]["channelChanges"]
        need(diff.get("solid",0)==0 and diff.get("material",0)==0,"Hydrology changed non-liquid channels")
        env_proof=None
        if environment is not None:
            # Environment consumes wet packet coverage, not a duplicated humidity database.
            need(after.receipt()["completeCoverage"],"Environment integration requires full target coverage")
            a=Environment(before,environment);b=Environment(after,environment)
            rows=[]
            for k in sorted(tuple(x["cell"]) for x in proof["wetCells"]):
                old=a.sample(k);new=b.sample(k)
                rows.append({"cell":list(k),"beforeMoisture":old["moisture"],"afterMoisture":new["moisture"]})
            env_proof={"samples":rows,"knownMoistureIncreases":sum(x["beforeMoisture"] is not None and x["afterMoisture"] is not None and x["afterMoisture"]>x["beforeMoisture"] for x in rows)}
            (tmp/"environment.json").write_bytes(canonical(env_proof)+b"\n")
        (tmp/"flow.json").write_bytes(canonical(proof)+b"\n")
        manifest={"schemaVersion":1,"planDigest":proof["planDigest"],"wetCellCount":proof["wetCellCount"],
                  "liquidVolumeStud3":proof["liquidVolumeStud3"],"solidPreserved":True,"materialPreserved":True,"inverseVerified":True,
                  "waterfallDescriptors":sum(len(x.get("waterfalls",[])) for x in proof["features"]),
                  "containedLakes":sum(x["kind"]=="lake" for x in proof["features"]),
                  "unsupportedLiquidCells":0,"solidIntersectionCount":0,
                  "observatoryManifestDigest":obs["manifestDigest"],"environment":env_proof,
                  "evidenceLevel":"offline_hydrology","physicsSimulated":False,"clientRendered":False,"remoteMutationAuthorized":False}
        manifest["files"]=[{"path":f.relative_to(tmp).as_posix(),"bytes":f.stat().st_size,"sha256":hashlib.sha256(f.read_bytes()).hexdigest()} for f in sorted(tmp.rglob("*")) if f.is_file()]
        manifest["manifestDigest"]=digest(manifest)
        (tmp/"manifest.json").write_bytes(canonical(manifest)+b"\n")
        need(not out.exists(),"Output appeared during generation")
        os.rename(tmp,out);return manifest
    finally:
        if tmp.exists():shutil.rmtree(tmp)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--packet",type=Path,action="append",required=True)
    p.add_argument("--target",type=Path,action="append",required=True)
    p.add_argument("--bounds",nargs=6,type=int,required=True)
    p.add_argument("--plan",type=Path,required=True);p.add_argument("--environment",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        need(len(a.packet)<=128 and len(a.target)<=64,"Packet count budget")
        v=Volume([read_packet(x) for x in a.packet],a.bounds)
        report=output(v,[read_packet(x) for x in a.target],load(a.plan),a.out,load(a.environment) if a.environment else None)
        print(json.dumps(report,ensure_ascii=False,allow_nan=False))
        return 0
    except (ValueError,OSError,KeyError,TypeError,OverflowError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
