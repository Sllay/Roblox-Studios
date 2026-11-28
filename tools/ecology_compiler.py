"""R13: deterministic surface-attached ecology candidates; no import or scene writes."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import hashlib
import itertools
import json
import math
from pathlib import Path
import os
import shutil
import tempfile

from PIL import Image, ImageDraw
from spatial_core import ROOT,STEP,World,bounds,contains,overlaps,canonical,digest,fields,ident,need,number,load
from terrain_compiler import read_packet,compile_chunk,MATERIALS
from world_observatory import Volume,UNKNOWN
from environment_fields import Environment,RANGES,validate_profile
from assets.intelligence import build_index

MAX_CELLS=65536
MAX_RULES=16
MAX_CANDIDATES=10000
MAX_BUCKET_REFS=1000000
MAX_PROP_CELLS=512
MAX_CHECKS=8000000
DIRS=((0,1,0),(0,-1,0),(1,0,0),(-1,0,0),(0,0,1),(0,0,-1))
DRY=(0,0,0)

def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
def add(a,b):return tuple(x+y for x,y in zip(a,b))
def center(k):return [x*STEP+STEP/2 for x in k]
def surface(n):return "floor" if n[1]>0 else "ceiling" if n[1]<0 else "wall"
def hash_unit(*parts):return int(digest(list(parts))[:13],16)/2**52
def hex64(x):return isinstance(x,str) and len(x)==64 and all(c in "0123456789abcdef" for c in x)
def cells_for(b):
    lo=[math.floor(x/STEP) for x in b[:3]]
    hi=[math.ceil(x/STEP) for x in b[3:]]
    need(math.prod(hi[i]-lo[i] for i in range(3))<=MAX_PROP_CELLS,"Prop footprint exceeds cell budget")
    return itertools.product(*(range(lo[i],hi[i]) for i in range(3)))

def validate(raw):
    p=json.loads(canonical(raw))
    fields(p,("schemaVersion","project","worldId","seed","chunkCells","rules","reservedBounds"))
    need(type(p["schemaVersion"]) is int and p["schemaVersion"]==1,"Ecology version")
    ident(p["project"]);ident(p["worldId"])
    need(type(p["seed"]) is int and -(2**63)<=p["seed"]<2**63,"Seed")
    n=p["chunkCells"];need(type(n) is int and 4<=n<=32 and n&(n-1)==0,"Chunk cells")
    need(type(p["rules"]) is list and 1<=len(p["rules"])<=MAX_RULES,"Rule budget")
    need(type(p["reservedBounds"]) is list and len(p["reservedBounds"])<=128,"Reserved volume budget")
    for b in p["reservedBounds"]:bounds(b)
    ids=set()
    for r in p["rules"]:
        fields(r,("id","assetModelKey","surfaces","materials","ranges","density","scaleRange","supportRadiusStuds","spacingStuds","resource"))
        id=ident(r["id"]);need(id not in ids,"Duplicate rule");ids.add(id)
        need(hex64(r["assetModelKey"]),"Pinned reviewed model key required")
        for key,allowed in (("surfaces",{"floor","wall","ceiling"}),("materials",set(MATERIALS)-{"Air"})):
            a=r[key];need(type(a) is list and len(a)>0 and all(isinstance(x,str) and x in allowed for x in a) and len(set(a))==len(a),"Invalid rule filter")
        need(type(r["ranges"]) is dict and set(r["ranges"])<=set(RANGES)|{"biome"},"Unknown environment field")
        for key,v in r["ranges"].items():
            if key=="biome":
                need(type(v) is list and bool(v),"Biome filter")
                for x in v:ident(x)
            else:
                need(type(v) is list and len(v)==2,"Range")
                lo,hi=RANGES[key];number(v[0],lo,hi);number(v[1],lo,hi);need(v[0]<=v[1],"Reversed range")
        number(r["density"],0,1)
        s=r["scaleRange"];need(type(s) is list and len(s)==2,"Scale range")
        number(s[0],.01,4);number(s[1],s[0],4)
        number(r["supportRadiusStuds"],.1,16);number(r["spacingStuds"],0,32)
        if r["resource"] is not None:
            q=r["resource"];fields(q,("kind","maxHealth","yieldId","yieldCount"))
            ident(q["kind"]);ident(q["yieldId"])
            for key in ("maxHealth","yieldCount"):need(type(q[key]) is int and 1<=q[key]<=100000,"Resource profile")
    return p

def reviewed_asset(index,key):
    need(hex64(key),"Model fingerprint")
    matches=[]
    for e in index["entries"]:
        for o in e["observations"]:
            if o.get("modelKey")!=key:continue
            need(not e["conflictingVisualEvidence"],"Conflicting visual evidence")
            need(o.get("kind")=="pack_component" and o.get("reviewStatus") in ("geometry_reviewed","visual_reviewed"),"Component not reviewed")
            need(o.get("scripts")==0 and o.get("historicalSecurity")=="static_policy_v2_passed","Component not security-reviewed")
            d=o.get("dimensions")
            need(type(d) is list and len(d)==3 and all(type(x) in (int,float) and math.isfinite(x) and 0<x<=512 for x in d),"Missing reviewed dimensions")
            need(hex64(o.get("evidenceKey")),"Missing evidence fingerprint")
            matches.append({"key":e["key"],"assetId":o["assetId"],"name":o["name"],"modelKey":key,
              "evidenceKey":o["evidenceKey"],"selector":o["selector"],"dimensionsStuds":d,
              "sourceProject":o["sourceProject"],"source":o["source"],"acquisitionRecorded":o["acquisitionRecorded"],
              "importAuthorized":False,"requiresFreshAudit":True,"requiresRightsReview":True,"targetAccess":"unverified"})
    need(len(matches)==1,"Reviewed component missing or ambiguous")
    return matches[0]

def matches_fields(f,rule):
    for k,v in rule["ranges"].items():
        if k=="biome":
            if f["biome"] not in v:return False
        elif f[k] is None or not v[0]<=f[k]<=v[1]:return False
    return True

def boxes(k,n,dim,scale,root_radius,spacing):
    # Conservative yaw-independent bounding box. Anchor is the bottom-center
    # of the reviewed dimensions, not a verified mesh pivot.
    a=next(i for i in range(3) if n[i])
    pos=[center(k)[i]+n[i]*STEP/2 for i in range(3)]
    rad=math.hypot(dim[0],dim[2])*scale/2;length=dim[1]*scale
    need(root_radius<=min(dim[0],dim[2])*scale/2,"Support radius larger than asset footprint")
    lo=[x-rad for x in pos];hi=[x+rad for x in pos]
    lo[a]=min(pos[a],pos[a]+n[a]*length);hi[a]=max(pos[a],pos[a]+n[a]*length)
    body=tuple(lo+hi)
    lo=[x-root_radius for x in pos];hi=[x+root_radius for x in pos]
    lo[a]=min(pos[a],pos[a]-n[a]*STEP);hi[a]=max(pos[a],pos[a]-n[a]*STEP)
    support=tuple(lo+hi)
    exclusion=tuple(x-spacing/2 if i<3 else x+spacing/2 for i,x in enumerate(body))
    return pos,body,support,exclusion

def orientation(n,yaw):
    base=[1,0,0] if not n[0] else [0,0,1]
    back=cross(base,n);t=math.radians(yaw)
    right=[base[i]*math.cos(t)+back[i]*math.sin(t) for i in range(3)]
    return {"right":right,"up":list(n),"back":cross(right,n)}

def plan(volume,env_profile,raw,index):
    p=validate(raw)
    need(p["project"]==index["project"] and p["worldId"]==volume.world_id,"Project/world mismatch")
    need(index["indexDigest"]==digest({k:v for k,v in index.items() if k!="indexDigest"}),"Asset index digest mismatch")
    need(math.prod(volume.shape)<=MAX_CELLS and volume.receipt()["completeCoverage"],"Complete bounded context required")
    env=Environment(volume,env_profile)
    assets={r["id"]:reviewed_asset(index,r["assetModelKey"]) for r in p["rules"]}
    candidates=[];rejected=Counter();checks=0
    for k in volume.cells():
        c=volume.get(k)
        if c[1]!=255 or c[2]!=0:continue
        f=None
        for n in DIRS:
            if volume.get(add(k,n))!=DRY:continue
            for order,r in enumerate(p["rules"]):
                if surface(n) not in r["surfaces"] or MATERIALS[c[0]] not in r["materials"]:continue
                stable=digest([p["worldId"],r["id"],list(k),list(n)])
                if hash_unit(p["seed"],stable,"density")>=r["density"]:continue
                if f is None:f=env.sample(k)
                if not matches_fields(f,r):
                    rejected["environment"]+=1;continue
                scale=r["scaleRange"][0]+(r["scaleRange"][1]-r["scaleRange"][0])*hash_unit(p["seed"],stable,"scale")
                yaw=360*hash_unit(p["seed"],stable,"yaw")
                asset=assets[r["id"]]
                pos,body,support,exclusion=boxes(k,n,asset["dimensionsStuds"],scale,r["supportRadiusStuds"],r["spacingStuds"])
                if not all(contains(volume.bounds,b) for b in (body,support,exclusion)):
                    rejected["coverage_boundary"]+=1;continue
                if any(overlaps(exclusion,b) for b in p["reservedBounds"]):
                    rejected["reserved"]+=1;continue
                sk=list(cells_for(support));bk=list(cells_for(body))
                checks+=len(sk)+len(bk);need(checks<=MAX_CHECKS,"Support check budget")
                if not all(volume.get(q)!=UNKNOWN and volume.get(q)[1]==255 and volume.get(q)[2]==0 for q in sk):
                    rejected["support"]+=1;continue
                if not all(volume.get(q)==DRY for q in bk):
                    rejected["body_clearance"]+=1;continue
                row={"id":"prop-"+stable[:32],"ruleId":r["id"],"supportCell":list(k),
                     "ownerChunk":[x//p["chunkCells"] for x in k],"surface":surface(n),
                     "normal":list(n),"anchorStuds":pos,"basis":orientation(n,yaw),"yawDegrees":yaw,"scale":scale,
                     "bodyBounds":list(body),"supportBounds":list(support),"exclusionBounds":list(exclusion),
                     "asset":asset,"material":MATERIALS[c[0]],"biome":f["biome"],"resourceProfile":r["resource"],
                     "supportStatus":"full_voxel_footprint_and_dry_body",
                     "pivotStatus":"bottom_center_estimate_requires_asset_pivot_review",
                     "importAuthorized":False,"runtimeContactVerified":False}
                candidates.append(((order,hash_unit(p["seed"],stable,"priority"),stable),row))
                need(len(candidates)<=MAX_CANDIDATES,"Candidate budget; subdivide with reviewed context")
    # Local dominance: a candidate wins only if no overlapping candidate has
    # higher priority, even if that rival is itself suppressed. No global greedy
    # cascade; conservative density, deterministic bounded neighborhood.
    candidates.sort(key=lambda x:x[0])
    buckets=defaultdict(list);accepted=[];refs=0;comparisons=0
    for i,(rank,row) in enumerate(candidates):
        keys=list(cells_for(row["exclusionBounds"]))
        refs+=len(keys);need(refs<=MAX_BUCKET_REFS,"Spatial index budget")
        rivals=set(i for k in keys for i in buckets[k])
        comparisons+=len(rivals);need(comparisons<=MAX_CHECKS,"Spacing check budget")
        if not any(overlaps(row["exclusionBounds"],candidates[i][1]["exclusionBounds"]) for i in rivals):
            accepted.append(row)
        else:rejected["spacing"]+=1
        # Keep every higher-priority candidate, not just winners.
        for k in keys:buckets[k].append(i)
    body={"schemaVersion":1,"project":p["project"],"worldId":p["worldId"],"seed":p["seed"],"chunkCells":p["chunkCells"],
          "bounds":list(volume.bounds),"profileDigest":digest(p),"environmentDigest":digest(env.p),
          "assetIndexDigest":index["indexDigest"],"volumeSha256":volume.receipt()["volumeSha256"],
          "candidates":len(candidates),"placements":sorted(accepted,key=lambda r:r["id"]),"rejected":dict(rejected),
          "countsBySurface":dict(Counter(r["surface"] for r in accepted)),
          "evidenceLevel":"offline_placement_candidates","importAuthorized":False,"remoteMutationAuthorized":False}
    return {**body,"planDigest":digest(body)}

def verify_plan(p):
    need(p.get("schemaVersion")==1 and p.get("importAuthorized") is False and p.get("remoteMutationAuthorized") is False and p.get("planDigest")==digest({k:v for k,v in p.items() if k!="planDigest"}),"Invalid placement plan")
    rows=p["placements"];need(type(rows) is list and len(rows)<=MAX_CANDIDATES,"Placement budget")
    out={}
    for r in rows:
        id=r["id"];need(id not in out,"Duplicate placement ID")
        need(r.get("importAuthorized") is False and r.get("runtimeContactVerified") is False,"Unexpected placement authority")
        out[id]=r
    return out

def reconcile(old,new,edit_bounds,protected=()):
    a,b=verify_plan(old),verify_plan(new)
    need(all(old[k]==new[k] for k in ("project","worldId","seed","chunkCells","bounds")),"Reconcile scope mismatch")
    region=bounds(edit_bounds,True);need(contains(old["bounds"],region),"Edit scope outside plan")
    need(type(protected) in (list,tuple) and len(protected)<=MAX_CANDIDATES and all(isinstance(x,str) and x in a for x in protected),"Unknown protected identity")
    operations=[];blocked=[]
    for id in sorted(a.keys()|b.keys()):
        x,y=a.get(id),b.get(id)
        if x==y:continue
        # Include changed exclusion volumes, not only the anchor. No silent
        # changes to objects touching a protected region or outside edit scope.
        if id in protected or any(not contains(region,r["exclusionBounds"]) for r in (x,y) if r is not None):
            blocked.append(id);continue
        operations.append({"id":id,"operation":"add" if x is None else "archive" if y is None else "update","before":x,"after":y})
    body={"schemaVersion":1,"oldPlanDigest":old["planDigest"],"newPlanDigest":new["planDigest"],"editBounds":list(region),
          "protectedIds":sorted(set(protected)),"blockedIds":blocked,"operations":operations if not blocked else [],
          "status":"blocked" if blocked else "review_required","remoteMutationAuthorized":False,
          "preserveResourceStateById":True,"archiveNotDelete":True}
    return {**body,"reconcileDigest":digest(body)}

def diagram(plan,path):
    rows=plan["placements"];b=plan["bounds"]
    im=Image.new("RGB",(780,440),(23,31,40));d=ImageDraw.Draw(im)
    d.text((16,12),"R13 | OFFLINE ASSET ANCHORS - NOT ENGINE RENDER",fill="white")
    colors={"floor":"#70c78e","wall":"#f4b45e","ceiling":"#b8a1f1"}
    for panel,(u,v,label) in enumerate(((0,2,"XZ TOP"),(0,1,"XY SIDE"))):
        x0=16+panel*390;y0=55;w=360;h=330
        d.rectangle((x0,y0,x0+w,y0+h),outline="#7a8696")
        d.text((x0,y0-19),label,fill="white")
        for r in rows:
            p=r["anchorStuds"];x=x0+(p[u]-b[u])/(b[u+3]-b[u])*w
            y=y0+h-(p[v]-b[v])/(b[v+3]-b[v])*h
            d.ellipse((x-3,y-3,x+3,y+3),fill=colors[r["surface"]])
    for i,(name,color) in enumerate(colors.items()):
        x=16+i*200;d.rectangle((x,408,x+10,418),fill=color);d.text((x+16,407),name,fill="white")
    im.save(path)

def output(report,out):
    verify_plan(report)
    out=Path(out).absolute()
    need(out.resolve()==out and not out.exists() and not out.is_relative_to(ROOT/"games"),"New isolated output required")
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".ecology-",dir=out.parent))
    try:
        (tmp/"plan.json").write_bytes(canonical(report)+b"\n")
        diagram(report,tmp/"anchors.png")
        manifest={"schemaVersion":1,"planDigest":report["planDigest"],"clientRendered":False,"remoteMutationAuthorized":False,
                  "files":[{"path":f.name,"sha256":hashlib.sha256(f.read_bytes()).hexdigest(),"bytes":f.stat().st_size} for f in sorted(tmp.iterdir())]}
        manifest["manifestDigest"]=digest(manifest)
        (tmp/"manifest.json").write_bytes(canonical(manifest)+b"\n")
        need(not out.exists(),"Output appeared during generation");os.rename(tmp,out)
        return manifest
    finally:
        if tmp.exists():shutil.rmtree(tmp)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("plan");q.add_argument("--packet",type=Path,action="append",required=True)
    q.add_argument("--bounds",nargs=6,type=int,required=True);q.add_argument("--environment",type=Path,required=True)
    q.add_argument("--profile",type=Path,required=True);q.add_argument("--out",type=Path,required=True)
    q=sub.add_parser("reconcile");q.add_argument("old",type=Path);q.add_argument("new",type=Path)
    q.add_argument("--bounds",nargs=6,type=int,required=True);q.add_argument("--protect",action="append",default=[])
    a=p.parse_args(argv)
    try:
        if a.command=="plan":
            need(len(a.packet)<=128,"Packet budget")
            cfg=validate(load(a.profile));v=Volume([read_packet(x) for x in a.packet],a.bounds)
            r=plan(v,load(a.environment),cfg,build_index(ROOT,cfg["project"]))
            m=output(r,a.out);result={"planDigest":r["planDigest"],"countsBySurface":r["countsBySurface"],"manifestDigest":m["manifestDigest"],"importAuthorized":False}
        else:
            # Plans can exceed the 512 KiB world-spec budget.
            def read_plan(path):
                with path.open("rb") as f:raw=f.read(64*1024*1024+1)
                need(len(raw)<=64*1024*1024,"Plan byte budget")
                from spatial_core import unique
                return json.loads(raw,object_pairs_hook=unique)
            result=reconcile(read_plan(a.old),read_plan(a.new),a.bounds,a.protect)
        print(json.dumps(result,ensure_ascii=False,allow_nan=False))
        return 3 if result.get("status")=="blocked" else 0
    except (ValueError,OSError,TypeError,KeyError,OverflowError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2
if __name__=="__main__":raise SystemExit(main())
