"""R11: derive environmental fields from R08 voxel packets; material-only offline paint."""
from __future__ import annotations
import argparse
from collections import Counter, deque
import itertools
import json
import math
from pathlib import Path
import tempfile
import shutil
import os
import hashlib

from spatial_core import ROOT,STEP,bounds,canonical,digest,fields,ident,need,number,load,contains
from terrain_compiler import CODES,MATERIALS,make_packet,decode,cell_rows,read_packet,patch,apply_patch
from world_observatory import Volume,UNKNOWN,bundle

MAX_CELLS=65536
MAX_RADIUS=16
MAX_RULES=64
MAX_TARGETS=64
RANGES={"altitude":(-128000,128000),"normalY":(-1,1),"slopeDegrees":(0,180),
        "surfaceDepthStuds":(0,64),"moisture":(0,1),"lightExposure":(0,1),
        "curvatureProxy":(-6,6),"solidOccupancy":(0,1),"liquidOccupancy":(0,1)}
DIRS=((1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1))

def plus(a,b):return tuple(x+y for x,y in zip(a,b))

def validate_profile(raw):
    p=json.loads(canonical(raw))
    fields(p,("schemaVersion","solidThreshold","liquidThreshold","radiusCells","skyPlaneStuds","defaultBiome","biomes","rules"))
    need(type(p["schemaVersion"]) is int and p["schemaVersion"]==1,"Profile version")
    for key in ("solidThreshold","liquidThreshold"):
        need(type(p[key]) is int and 1<=p[key]<=255,"Occupancy threshold")
    need(type(p["radiusCells"]) is int and 1<=p["radiusCells"]<=MAX_RADIUS,"Field radius")
    sky=p["skyPlaneStuds"]
    need(type(sky) is int and -128000<=sky<=128000 and sky%STEP==0,"Explicit aligned sky plane")
    def biome(b,volume):
        fields(b,("id","ambientMoisture","bounds") if volume else ("id","ambientMoisture"))
        ident(b["id"]);number(b["ambientMoisture"],0,1)
        if volume:bounds(b["bounds"])
    biome(p["defaultBiome"],False)
    need(type(p["biomes"]) is list and len(p["biomes"])<=64,"Biome budget")
    ids={p["defaultBiome"]["id"]}
    for b in p["biomes"]:
        biome(b,True);need(b["id"] not in ids,"Duplicate biome");ids.add(b["id"])
    need(type(p["rules"]) is list and len(p["rules"])<=MAX_RULES,"Rule budget")
    used=set()
    for r in p["rules"]:
        fields(r,("id","material","ranges"),("biomes","sourceMaterials"))
        id=ident(r["id"]);need(id not in used,"Duplicate rule");used.add(id)
        need(r["material"] in CODES and r["material"]!="Air","Paint must use solid material")
        need(type(r["ranges"]) is dict and set(r["ranges"])<=set(RANGES),"Unknown field")
        for key,v in r["ranges"].items():
            need(type(v) is list and len(v)==2,"Field interval")
            lo,hi=RANGES[key]
            number(v[0],lo,hi);number(v[1],lo,hi);need(v[0]<=v[1],"Reversed interval")
        for key,allowed in (("biomes",ids),("sourceMaterials",set(MATERIALS)-{"Air"})):
            if key in r:
                a=r[key];need(type(a) is list and bool(a) and all(isinstance(x,str) and x in allowed for x in a) and len(set(a))==len(a),"Invalid rule filter")
    return p

class Environment:
    def __init__(self,volume,profile):
        self.v=volume;self.p=validate_profile(profile)
        self.radius=self.p["radiusCells"]
        self.n=math.prod(volume.shape)
        need(self.n<=MAX_CELLS,"Environment ROI budget")
        self.s=self.p["solidThreshold"];self.l=self.p["liquidThreshold"]
        # Exact bounded 6-neighbor distances through the grid, not fluid flow.
        self.water=self.distances(lambda c:c!=UNKNOWN and c[2]>=self.l)
        self.air=self.distances(lambda c:c!=UNKNOWN and c[1]<self.s)
        self.missing=self.distances(lambda c:c==UNKNOWN,boundary=True)
        self.light=self.light_field()
    def index(self,k):return self.v.index(k)//3
    def distances(self,predicate,boundary=False):
        inf=self.radius+1
        d=bytearray([inf])*self.n;q=deque()
        for k in self.v.cells():
            i=self.index(k)
            if predicate(self.v.get(k)):
                d[i]=0;q.append(k)
        if boundary:
            for k in self.v.cells():
                if any(k[a]==self.v.origin[a] or k[a]==self.v.end[a]-1 for a in range(3)):
                    i=self.index(k)
                    if d[i]>1:d[i]=1;q.append(k)
        while q:
            k=q.popleft();step=d[self.index(k)]+1
            if step>self.radius:continue
            for direction in DIRS:
                v=plus(k,direction)
                if self.v.has(v):
                    i=self.index(v)
                    if d[i]>step:d[i]=step;q.append(v)
        return d
    def light_field(self):
        # 0 shadow, 1 direct vertical ray to explicit plane, 2 unknown.
        out=bytearray([2])*self.n
        plane=self.p["skyPlaneStuds"]//STEP
        for x,z in itertools.product(range(self.v.origin[0],self.v.end[0]),range(self.v.origin[2],self.v.end[2])):
            state=1 if self.v.origin[1]<plane<=self.v.end[1] else 2
            # Never label cells above the declared plane as sky-lit.
            top=min(plane,self.v.end[1])
            for y in range(top-1,self.v.origin[1]-1,-1):
                k=(x,y,z);c=self.v.get(k)
                if c==UNKNOWN:
                    out[self.index(k)]=2
                    if state!=0:state=2
                else:
                    out[self.index(k)]=state
                    if c[1]>=self.s:state=0
        return out
    def biome(self,pos):
        for b in reversed(self.p["biomes"]):
            a=b["bounds"]
            if all(a[i]<=pos[i]<a[i+3] for i in range(3)):return b
        return self.p["defaultBiome"]
    def distance(self,d,i):
        x=d[i];missing=self.missing[i]
        # Exact known distance if no missing cell can be strictly closer.
        if x<=self.radius and x<=missing:return x
        if x>self.radius and missing>self.radius:return self.radius+1
        return None
    def sample(self,k):
        need(self.v.has(k),"Cell outside field ROI")
        c=self.v.get(k)
        if c==UNKNOWN:return None
        pos=[x*STEP+2 for x in k];b=self.biome(pos);i=self.index(k)
        neighbors=[self.v.get(plus(k,d)) for d in DIRS]
        normal=None;curvature=None
        if all(x!=UNKNOWN for x in neighbors):
            g=[(neighbors[a*2+1][1]-neighbors[a*2][1])/255 for a in range(3)]
            length=math.sqrt(sum(x*x for x in g))
            if length>1e-9:normal=[x/length for x in g]
            curvature=(sum(x[1] for x in neighbors)-6*c[1])/255
        da=self.distance(self.air,i);dw=self.distance(self.water,i)
        moisture=None if dw is None else max(b["ambientMoisture"],max(0,1-dw/self.radius))
        return {"cell":list(k),"biome":b["id"],"altitude":pos[1],
            "normal":normal,"normalY":None if normal is None else normal[1],
            "slopeDegrees":None if normal is None else math.degrees(math.acos(max(-1,min(1,normal[1])))),
            "curvatureProxy":curvature,"surfaceDepthStuds":None if da is None else min(da,self.radius)*STEP,
            "surfaceDepthCapped":da is not None and da>self.radius,
            "waterDistanceStuds":None if dw is None or dw>self.radius else dw*STEP,
            "waterSearchComplete":dw is not None,"moisture":moisture,
            "lightExposure":None if self.light[i]==2 else float(self.light[i]),
            "solidOccupancy":c[1]/255,"liquidOccupancy":c[2]/255}

def select(sample,material,rules):
    # Ordered first matching rule. Unknown on a potentially matching rule blocks
    # fallback rather than turning lack of evidence into a material decision.
    for r in rules:
        if "biomes" in r and sample["biome"] not in r["biomes"]:continue
        if "sourceMaterials" in r and material not in r["sourceMaterials"]:continue
        uncertain=False;false=False
        for key,(lo,hi) in r["ranges"].items():
            x=sample[key]
            if x is None:uncertain=True
            elif not lo<=x<=hi:false=True;break
        if false:continue
        if uncertain:return material,"unresolved:"+r["id"]
        return r["material"],"rule:"+r["id"]
    return material,"no_rule"

def paint(env,packet):
    data=decode(packet)
    need(packet["worldId"]==env.v.world_id and contains(env.v.bounds,packet["bounds"]),"Paint target outside evidence")
    out=bytearray(data);rows=[];counts=Counter()
    for i,(k,c) in enumerate(cell_rows(packet,data)):
        need(c==env.v.get(k),"Paint source differs from field evidence")
        f=env.sample(k)
        if c[1]==0:
            counts["air_preserved"]+=1;continue
        material,reason=select(f,MATERIALS[c[0]],env.p["rules"])
        out[i*3]=CODES[material]
        counts[reason]+=1
        rows.append({**f,"sourceMaterial":MATERIALS[c[0]],"material":material,"decision":reason})
    need(data[1::3]==out[1::3] and data[2::3]==out[2::3],"Paint changed occupancy")
    field_digest=digest(rows)
    p=make_packet(packet["worldId"],packet["bounds"],out,evidence="offline_patched",
        dependency=digest({"version":1,"source":packet["packetDigest"],"profile":digest(env.p),"fields":field_digest}))
    changes=patch(packet,p)
    need(decode(apply_patch(p,changes,reverse=True))==data,"Paint inverse failed")
    proof={"sourcePacketDigest":packet["packetDigest"],"outputPacketDigest":p["packetDigest"],
           "fieldDigest":field_digest,"changedMaterials":sum(a!=b for a,b in zip(data[::3],out[::3])),
           "solidPreserved":True,"liquidPreserved":True,"inverseVerified":True,"decisions":dict(counts),
           "solidFields":rows,"evidenceLevel":"offline","remoteMutationAuthorized":False}
    return p,changes,proof

def paint_targets(env,targets):
    need(type(targets) is list and 1<=len(targets)<=MAX_TARGETS,"Target packet budget")
    from spatial_core import overlaps
    for i,p in enumerate(targets):
        need(all(not overlaps(p["bounds"],q["bounds"]) for q in targets[:i]),"Overlapping paint targets; use owned cores")
    return [paint(env,p) for p in targets]

def publish_bundle(env,targets,out,*,observatory=True):
    out=Path(out).absolute()
    need(out.resolve()==out and not out.exists() and not out.is_relative_to(ROOT/"games"),"New isolated output required")
    result=paint_targets(env,targets)
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".environment-",dir=out.parent))
    try:
        proofs=[]
        for i,(packet,change,proof) in enumerate(result):
            for name,data in (("packet",packet),("patch",change),("fields",proof)):
                (tmp/f"{i:03d}-{name}.json").write_bytes(canonical(data)+b"\n")
            proofs.append({k:v for k,v in proof.items() if k!="solidFields"})
        obs=None
        if observatory:
            # Comparison of precisely the selected target cores. Unknown outside them stays unknown.
            before=Volume(targets,env.v.bounds)
            after=Volume([x[0] for x in result],env.v.bounds)
            obs=bundle(after,tmp/"observatory",before=before)
            need(obs["comparison"]["channelChanges"].get("solid",0)==0 and obs["comparison"]["channelChanges"].get("liquid",0)==0,"Geometry invariant")
        manifest={"schemaVersion":1,"profileDigest":digest(env.p),"fieldSource":env.v.receipt(),
                  "targets":proofs,"changedMaterials":sum(x["changedMaterials"] for x in proofs),
                  "observatoryManifestDigest":obs["manifestDigest"] if obs else None,
                  "evidenceLevel":"offline","clientRendered":False,"remoteMutationAuthorized":False}
        manifest["files"]=[{"path":f.relative_to(tmp).as_posix(),"sha256":hashlib.sha256(f.read_bytes()).hexdigest(),"bytes":f.stat().st_size} for f in sorted(tmp.rglob("*")) if f.is_file()]
        manifest["manifestDigest"]=digest(manifest)
        (tmp/"manifest.json").write_bytes(canonical(manifest)+b"\n")
        need(not out.exists(),"Output appeared during generation")
        os.rename(tmp,out);return manifest
    finally:
        if tmp.exists():shutil.rmtree(tmp)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--packet",type=Path,action="append",required=True,help="Coverage context, including target cores and optional neighbors")
    p.add_argument("--target",type=Path,action="append",required=True,help="Disjoint core packets to paint")
    p.add_argument("--bounds",type=int,nargs=6,required=True)
    p.add_argument("--profile",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--no-observatory",action="store_true")
    a=p.parse_args(argv)
    try:
        need(len(a.packet)<=128 and len(a.target)<=MAX_TARGETS,"Packet budget")
        env=Environment(Volume([read_packet(x) for x in a.packet],a.bounds),load(a.profile))
        r=publish_bundle(env,[read_packet(x) for x in a.target],a.out,observatory=not a.no_observatory)
        print(json.dumps(r,ensure_ascii=False,allow_nan=False))
        return 0
    except (ValueError,OSError,KeyError,TypeError,OverflowError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
