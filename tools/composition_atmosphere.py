"""R14: evidence-bound offline composition, vistas, zone atmosphere and budgets."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

from PIL import Image,ImageDraw
from spatial_core import ROOT,STEP,bounds,contains,overlaps,canonical,digest,fields,ident,need,number,vec,load,unique,World
from terrain_compiler import read_packet,compile_chunk
from world_observatory import Volume,UNKNOWN,bundle
from ecology_compiler import verify_plan,plan as ecology_plan,reviewed_asset
from environment_fields import Environment,paint_targets
from geology_operators import compile_recipes
from hydrology import apply as water_apply
from assets.intelligence import build_index

MAX_CELLS=65536
MAX_ZONES=32
MAX_VISTAS=32
MAX_LANDMARKS=64
MAX_EMITTERS=64
BUDGETS=("props","meshParts","landmarks","lights","audioCues")
DRY=(0,0,0)

def inside(b,p):
    return all(b[i]<=p[i]<b[i+3] for i in range(3))

def cell_center(k):return tuple(x*STEP+STEP/2 for x in k)
def cell_at(p):return tuple(math.floor(x/STEP) for x in p)
def color(v):
    need(type(v) is list and len(v)==3 and all(type(x) is int and 0<=x<=255 for x in v),"RGB")
def budget(v):
    fields(v,BUDGETS)
    need(all(type(v[k]) is int and 0<=v[k]<=100000 for k in BUDGETS),"Zone budget")

def atmosphere(a):
    fields(a,("ambientRGB","fogRGB","fogStartStuds","fogEndStuds","brightness","audioCues"))
    color(a["ambientRGB"]);color(a["fogRGB"])
    start=number(a["fogStartStuds"],0,100000);number(a["fogEndStuds"],start+.001,128000)
    number(a["brightness"],0,10)
    cues=a["audioCues"]
    need(type(cues) is list and len(cues)<=8,"Audio cue budget")
    ids=set()
    for c in cues:
        fields(c,("cueId","gain"))
        id=ident(c["cueId"]);need(id not in ids,"Duplicate zone audio cue");ids.add(id)
        number(c["gain"],0,1)

def validate(raw):
    p=json.loads(canonical(raw))
    fields(p,("schemaVersion","project","worldId","bounds","zones","landmarks","vistas","lights"))
    need(type(p["schemaVersion"]) is int and p["schemaVersion"]==1,"Composition version")
    ident(p["project"]);ident(p["worldId"]);roi=bounds(p["bounds"],True)
    zones=p["zones"];need(type(zones) is list and 1<=len(zones)<=MAX_ZONES,"Zone budget")
    by={}
    for z in zones:
        fields(z,("id","parent","bounds","budget","atmosphere","blendStuds"))
        id=ident(z["id"]);need(id not in by,"Duplicate zone ID");by[id]=z
        b=bounds(z["bounds"],True);need(contains(roi,b),"Zone outside ROI")
        budget(z["budget"]);atmosphere(z["atmosphere"])
        number(z["blendStuds"],0,min(b[i+3]-b[i] for i in range(3))/2)
        if z["parent"] is not None:ident(z["parent"])
    roots=[z for z in zones if z["parent"] is None]
    need(len(roots)==1 and roots[0]["bounds"]==list(roi) and roots[0]["blendStuds"]==0,"One full root, no root blend")
    for z in zones:
        if z["parent"] is None:continue
        need(z["parent"] in by and z["parent"]!=z["id"],"Missing/invalid parent")
        parent=by[z["parent"]]
        need(contains(parent["bounds"],z["bounds"]) and parent["bounds"]!=z["bounds"],"Child must be strictly nested")
        seen={z["id"]};cur=z
        while cur["parent"] is not None:
            id=cur["parent"];need(id in by and id not in seen,"Zone cycle")
            seen.add(id);cur=by[id]
    for i,z in enumerate(zones):
        for other in zones[:i]:
            if z["parent"]==other["parent"]:
                need(not overlaps(z["bounds"],other["bounds"]),"Sibling zones overlap")
    for key,limit in (("landmarks",MAX_LANDMARKS),("vistas",MAX_VISTAS),("lights",MAX_EMITTERS)):
        need(type(p[key]) is list and len(p[key])<=limit,"Composition feature budget")
        ids=set()
        for r in p[key]:
            id=ident(r["id"]);need(id not in ids,"Duplicate feature ID");ids.add(id)
            if key=="landmarks":
                fields(r,("id","cell","label","kind"))
                vec(r["cell"],True);need(r["kind"] in ("geology","structure"),"Landmark kind")
                need(isinstance(r["label"],str) and 1<=len(r["label"])<=80,"Landmark label")
            elif key=="vistas":
                fields(r,("id","originCell","landmarkId","required","reserveStuds"))
                vec(r["originCell"],True);ident(r["landmarkId"])
                need(type(r["required"]) is bool,"Required flag")
                number(r["reserveStuds"],0,16)
            else:
                fields(r,("id","cell","rgb","intensity","radiusStuds"))
                vec(r["cell"],True);color(r["rgb"]);number(r["intensity"],0,10);number(r["radiusStuds"],1,128)
    ids={r["id"] for r in p["landmarks"]}
    need(all(r["landmarkId"] in ids for r in p["vistas"]),"Missing landmark")
    return p

def chain(p,pos):
    by={z["id"]:z for z in p["zones"]}
    root=next(z for z in by.values() if z["parent"] is None)
    need(inside(root["bounds"],pos),"Point outside composition")
    path=[root]
    while True:
        children=[z for z in by.values() if z["parent"]==path[-1]["id"] and inside(z["bounds"],pos)]
        if not children:return path
        need(len(children)==1,"Ambiguous zone")
        path.append(children[0])

def atmosphere_at(p,pos):
    path=chain(p,pos);weights={path[0]["id"]:1.0}
    for z in path[1:]:
        b=z["bounds"];distance=min(min(pos[i]-b[i],b[i+3]-pos[i]) for i in range(3))
        w=1.0 if z["blendStuds"]==0 else min(1,max(0,distance/z["blendStuds"]))
        weights={k:v*(1-w) for k,v in weights.items()};weights[z["id"]]=w
    cues=Counter()
    for z in path:
        for c in z["atmosphere"]["audioCues"]:cues[c["cueId"]]+=weights[z["id"]]*c["gain"]
    return {"zoneId":path[-1]["id"],"weights":weights,"audioCueGains":dict(sorted(cues.items())),
            "audioAssetsResolved":False,"runtimeApplied":False}

def cell_box(k):
    return tuple(x*STEP for x in k)+tuple((x+1)*STEP for x in k)

def segment_hit(a,b,box):
    # Closed slab intersection. Tangency counts as a potential obstruction.
    lo,hi=0.0,1.0
    for i in range(3):
        d=b[i]-a[i]
        if d==0:
            if not box[i]<=a[i]<=box[i+3]:return None
        else:
            t,u=sorted(((box[i]-a[i])/d,(box[i+3]-a[i])/d))
            lo=max(lo,t);hi=min(hi,u)
            if lo>hi:return None
    return lo

def vista_reservations(p):
    marks={r["id"]:r for r in p["landmarks"]};out=[]
    for v in p["vistas"]:
        a=cell_center(v["originCell"]);b=cell_center(marks[v["landmarkId"]]["cell"])
        need(a!=b,"Vista origin equals landmark")
        # Coarse AABB for ecology reservations, not a visible cone. At least
        # one stud thick even for axis-aligned segments.
        r=max(.5,v["reserveStuds"])
        box=[max(p["bounds"][i],min(a[i],b[i])-r) for i in range(3)]+[min(p["bounds"][i+3],max(a[i],b[i])+r) for i in range(3)]
        bounds(box);out.append({"id":v["id"],"bounds":box})
    return out

def trace(volume,v,mark,props):
    origin=tuple(v["originCell"]);target=tuple(mark["cell"])
    need(volume.has(origin) and volume.has(target) and origin!=target,"Invalid vista endpoints")
    need(volume.get(origin)==DRY and volume.get(target)[1]>0 and volume.get(target)!=UNKNOWN,"Vista origin must be dry, landmark solid")
    a,b=cell_center(origin),cell_center(target);hits=[];tested=0
    # Limit to segment AABB; test exact closed voxel boxes rather than fixed step samples.
    for k in itertools.product(*(range(min(origin[i],target[i]),max(origin[i],target[i])+1) for i in range(3))):
        if k==target:continue
        t=segment_hit(a,b,cell_box(k))
        if t is None:continue
        tested+=1;c=volume.get(k)
        if c!=DRY:hits.append((t,"unknown" if c==UNKNOWN else "terrain_or_liquid",str(k)))
    target_entry=segment_hit(a,b,cell_box(target))
    for r in props:
        t=segment_hit(a,b,r["bodyBounds"])
        if t is not None and t<=target_entry:hits.append((t,"prop",r["id"]))
    # The target cell itself is intended solid. Obstruction after its first
    # contact is irrelevant; ties are conservative.
    hits=[h for h in hits if h[0]<=target_entry]
    first=min(hits,default=None)
    return {"id":v["id"],"landmarkId":mark["id"],"originStuds":list(a),"targetStuds":list(b),
            "required":v["required"],"visible":first is None,"testedVoxels":tested,
            "firstObstruction":None if first is None else {"fraction":first[0],"kind":first[1],"id":first[2]},
            "runtimeVisibilityVerified":False}

def asset_cost(index,row):
    a=reviewed_asset(index,row["asset"]["modelKey"])
    need(a==row["asset"],"Asset provenance changed")
    matches=[o for e in index["entries"] for o in e["observations"] if o.get("modelKey")==a["modelKey"]]
    need(len(matches)==1,"Ambiguous mesh cost")
    count=matches[0].get("meshParts")
    need(type(count) is int and 1<=count<=4096,"MeshPart cost unknown")
    return count

def compile_composition(volume,ecology,raw,index):
    p=validate(raw);props=list(verify_plan(ecology).values())
    need(p["project"]==index["project"]==ecology["project"] and p["worldId"]==volume.world_id==ecology["worldId"],"World/project mismatch")
    need(p["bounds"]==list(volume.bounds)==ecology["bounds"],"Composition bounds mismatch")
    need(math.prod(volume.shape)<=MAX_CELLS and volume.receipt()["completeCoverage"],"Complete bounded voxel context required")
    need(ecology["volumeSha256"]==volume.receipt()["volumeSha256"],"Stale ecology geometry")
    need(index["indexDigest"]==digest({k:v for k,v in index.items() if k!="indexDigest"})==ecology["assetIndexDigest"],"Stale asset index")
    by={z["id"]:z for z in p["zones"]}
    counts={id:Counter({k:0 for k in BUDGETS}) for id in by}
    def add_cost(pos,cost):
        path=chain(p,pos)
        for z in path:counts[z["id"]].update(cost)
        return path[-1]["id"]
    placements=[]
    cache={}
    for r in sorted(props,key=lambda x:x["id"]):
        k=tuple(r["supportCell"])
        need(volume.has(k) and volume.get(k)[1]==255 and volume.get(k)[2]==0,"Prop support baseline changed")
        need(contains(volume.bounds,bounds(r["bodyBounds"])),"Prop envelope outside ROI")
        key=r["asset"]["modelKey"]
        if key not in cache:cache[key]=(asset_cost(index,r),r["asset"])
        cost,provenance=cache[key]
        need(r["asset"]==provenance,"Asset provenance changed")
        owner=add_cost(cell_center(k),{"props":1,"meshParts":cost})
        placements.append({"id":r["id"],"zoneId":owner,"meshPartsEstimate":cost})
    marks={}
    for m in sorted(p["landmarks"],key=lambda x:x["id"]):
        k=tuple(m["cell"]);need(volume.has(k) and volume.get(k)!=UNKNOWN and volume.get(k)[1]>0,"Landmark not solid")
        owner=add_cost(cell_center(k),{"landmarks":1});marks[m["id"]]={**m,"zoneId":owner,"positionStuds":list(cell_center(k))}
    lights=[]
    for l in sorted(p["lights"],key=lambda x:x["id"]):
        k=tuple(l["cell"]);need(volume.has(k) and volume.get(k)==DRY,"Light anchor must be dry air")
        owner=add_cost(cell_center(k),{"lights":1})
        lights.append({**l,"zoneId":owner,"positionStuds":list(cell_center(k)),"runtimeApplied":False})
    # Audio budget counts configured cue definitions in the subtree, not
    # currently audible sources; actual mixing/render costs need engine tests.
    for z in p["zones"]:
        path=z
        while path is not None:
            counts[path["id"]]["audioCues"]+=len(z["atmosphere"]["audioCues"])
            path=by[path["parent"]] if path["parent"] is not None else None
    zones=[];violations=[]
    for id,z in sorted(by.items()):
        used=dict(counts[id]);over={k:used[k]-z["budget"][k] for k in BUDGETS if used[k]>z["budget"][k]}
        if over:violations.append({"zoneId":id,"excess":over})
        zones.append({"id":id,"parent":z["parent"],"bounds":z["bounds"],"budget":z["budget"],"used":used,
                      "atmosphere":z["atmosphere"],"blendStuds":z["blendStuds"],"withinBudget":not over})
    vistas=[trace(volume,v,marks[v["landmarkId"]],props) for v in sorted(p["vistas"],key=lambda x:x["id"])]
    blocked=[v["id"] for v in vistas if v["required"] and not v["visible"]]
    samples=[{"vistaId":v["id"],**atmosphere_at(p,v["originStuds"])} for v in vistas]
    result={"schemaVersion":1,"project":p["project"],"worldId":p["worldId"],"bounds":p["bounds"],
            "profileDigest":digest(p),"ecologyPlanDigest":ecology["planDigest"],"assetIndexDigest":index["indexDigest"],
            "volumeSha256":volume.receipt()["volumeSha256"],"zones":zones,"placements":placements,"landmarks":list(marks.values()),
            "vistas":vistas,"vistaReservations":vista_reservations(p),"lights":lights,"atmosphereSamples":samples,
            "budgetViolations":violations,"blockedRequiredVistas":blocked,
            "status":"blocked" if violations or blocked else "offline_pass",
            "audioAssetsResolved":False,"runtimeApplied":False,"clientRendered":False,"remoteMutationAuthorized":False}
    return {**result,"compositionDigest":digest(result)}

def diagram(report,path):
    b=report["bounds"];im=Image.new("RGB",(780,440),(20,28,37));d=ImageDraw.Draw(im)
    d.text((16,12),"R14 | COMPOSITION DIAGNOSTIC - NOT ROBLOX RENDER",fill="white")
    for panel,(u,v,label) in enumerate(((0,2,"XZ TOP"),(0,1,"XY SIDE"))):
        x0=16+panel*390;y0=62;w=360;h=320
        def xy(p):return (x0+(p[u]-b[u])/(b[u+3]-b[u])*w,y0+h-(p[v]-b[v])/(b[v+3]-b[v])*h)
        d.text((x0,y0-20),label,fill="white")
        for z in report["zones"]:
            q=z["bounds"];a,c=xy(q[:3]),xy(q[3:])
            d.rectangle((a[0],c[1],c[0],a[1]),outline="#657d94")
        for r in report["vistaReservations"]:
            q=r["bounds"];a,c=xy(q[:3]),xy(q[3:])
            d.rectangle((a[0],c[1],c[0],a[1]),outline="#dcad65")
        for r in report["vistas"]:
            d.line((xy(r["originStuds"]),xy(r["targetStuds"])),fill="#62cfaa" if r["visible"] else "#ed7272",width=3)
        for r in report["landmarks"]:
            x,y=xy(r["positionStuds"]);d.ellipse((x-4,y-4,x+4,y+4),fill="#e6bd71")
        for r in report["lights"]:
            x,y=xy(r["positionStuds"]);d.ellipse((x-3,y-3,x+3,y+3),fill="#a6d5ff")
    d.text((16,402),"Green: clear sightline | Red: blocked | Amber: landmark/reservation | Blue: light anchor",fill="white")
    im.save(path)

def output(report,out,extra=None):
    need(report["compositionDigest"]==digest({k:v for k,v in report.items() if k!="compositionDigest"}),"Composition digest mismatch")
    out=Path(out).absolute();need(out.resolve()==out and not out.exists() and not out.is_relative_to(ROOT/"games"),"New isolated output required")
    out.parent.mkdir(parents=True,exist_ok=True);tmp=Path(tempfile.mkdtemp(prefix=".composition-",dir=out.parent))
    try:
        (tmp/"composition.json").write_bytes(canonical(report)+b"\n")
        diagram(report,tmp/"composition.png")
        if extra is not None:(tmp/"integrated-pipeline.json").write_bytes(canonical(extra)+b"\n")
        m={"schemaVersion":1,"compositionDigest":report["compositionDigest"],"status":report["status"],"clientRendered":False,
           "files":[{"path":f.name,"bytes":f.stat().st_size,"sha256":hashlib.sha256(f.read_bytes()).hexdigest()} for f in sorted(tmp.iterdir())]}
        m["manifestDigest"]=digest(m);(tmp/"manifest.json").write_bytes(canonical(m)+b"\n")
        need(not out.exists(),"Output appeared during generation");os.rename(tmp,out);return m
    finally:
        if tmp.exists():shutil.rmtree(tmp)

def lab(fix,index=None,*,include_packets=False):
    # One genuine dependency chain, rather than five unrelated success flags.
    p=load(fix/"composition-profile.json");base=load(fix/"ecology-lab.json")
    w,geo=compile_recipes(base,load(fix/"composition-geology.json"))
    cfg=load(fix/"geology-profile.json")
    dry=[compile_chunk(w,k,cfg) for k in w.chunk_keys(w.bounds)]
    v=Volume(dry,w.bounds)
    water,hydro=water_apply(v,dry,load(fix/"composition-hydrology.json"))
    wet=[x[0] for x in water]
    ep=load(fix/"composition-environment.json")
    env=Environment(Volume(wet,w.bounds),ep)
    painted=paint_targets(env,wet);packets=[x[0] for x in painted]
    v=Volume(packets,w.bounds)
    ec=load(fix/"ecology-profile.json")
    ec["reservedBounds"]+= [x["bounds"] for x in vista_reservations(validate(p))]
    for r in ec["rules"]:r["materials"]=["Rock","Ground"]
    idx=index if index is not None else build_index(ROOT,p["project"])
    eco=ecology_plan(v,ep,ec,idx)
    r=compile_composition(v,eco,p,idx)
    proof={"schemaVersion":1,"worldDigest":geo["worldDigest"],"geologyRecipeDigest":geo["recipeDigest"],
           "hydrologyPlanDigest":hydro["planDigest"],"wetCells":hydro["wetCellCount"],
           "materialChanges":sum(x[2]["changedMaterials"] for x in painted),
           "solidPreserved":all(x[2]["solidPreserved"] for x in painted),
           "liquidPreserved":all(x[2]["liquidPreserved"] for x in painted),
           "ecologyPlanDigest":eco["planDigest"],"ecologyPlacements":len(eco["placements"]),
           "countsBySurface":eco["countsBySurface"],"compositionDigest":r["compositionDigest"],
           "knownCells":v.known,"runtimeCertified":False}
    result=(v,eco,r,proof,idx)
    return (*result,packets) if include_packets else result

def read_json(path):
    with Path(path).open("rb") as f:raw=f.read(64*1024*1024+1)
    need(len(raw)<=64*1024*1024,"Input byte budget")
    return json.loads(raw,object_pairs_hook=unique)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("plan");q.add_argument("--packet",type=Path,action="append",required=True)
    q.add_argument("--ecology",type=Path,required=True);q.add_argument("--profile",type=Path,required=True);q.add_argument("--out",type=Path,required=True)
    q=sub.add_parser("lab");q.add_argument("--fixtures",type=Path,default=ROOT/"games/maps/light-in-the-abyss/docs/fixtures");q.add_argument("--out",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        proof=None
        if a.command=="lab":_,_,r,proof,_=lab(a.fixtures)
        else:
            cfg=validate(load(a.profile));need(len(a.packet)<=128,"Packet budget")
            v=Volume([read_packet(x) for x in a.packet],cfg["bounds"])
            r=compile_composition(v,read_json(a.ecology),cfg,build_index(ROOT,cfg["project"]))
        m=output(r,a.out,proof)
        print(json.dumps({"status":r["status"],"compositionDigest":r["compositionDigest"],"manifestDigest":m["manifestDigest"],
                          "budgetViolations":r["budgetViolations"],"blockedRequiredVistas":r["blockedRequiredVistas"],"pipeline":proof},allow_nan=False))
        return 0 if r["status"]=="offline_pass" else 3
    except (ValueError,OSError,TypeError,KeyError,OverflowError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2
if __name__=="__main__":raise SystemExit(main())
