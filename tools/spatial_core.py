"""R07: bounded, deterministic volumetric field, semantic graph and chunk ownership.
Offline only. Native voxel material/occupancy compilation belongs to R08.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import struct

VERSION=1
STEP=4
DOCUMENTED_LIMIT=128000
MAX_FEATURES=256
MAX_NODES=512
MAX_CHUNKS=4096
MAX_WORK=8_000_000
MAX_INPUT=512*1024
ID=re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
ROOT=Path(__file__).resolve().parents[1]

def need(ok,msg):
    if not ok:raise ValueError(msg)

def canonical(v):
    return json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()

def digest(v):return hashlib.sha256(canonical(v)).hexdigest()

def unique(pairs):
    result={}
    for k,v in pairs:
        need(k not in result,"Duplicate JSON key")
        result[k]=v
    return result

def load(path):
    with Path(path).open("rb") as f:raw=f.read(MAX_INPUT+1)
    need(len(raw)<=MAX_INPUT,"World spec byte budget")
    return json.loads(raw,object_pairs_hook=unique)

def fields(v,required,optional=()):
    need(type(v) is dict and set(required)<=set(v)<=set(required)|set(optional),"Invalid fields")

def number(x,lo=-DOCUMENTED_LIMIT,hi=DOCUMENTED_LIMIT):
    need(type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi,"Invalid finite number")
    return x

def vec(v,integer=False):
    need(type(v) in (list,tuple) and len(v)==3,"Expected XYZ")
    if integer:
        need(all(type(x) is int and abs(x)<=DOCUMENTED_LIMIT for x in v),"Invalid integer XYZ")
    else:
        for x in v:number(x)
    return tuple(v)

def ident(x):
    need(isinstance(x,str) and ID.fullmatch(x),"Invalid semantic ID")
    return x

def bounds(v,aligned=False):
    need(type(v) in (list,tuple) and len(v)==6,"Expected AABB")
    a,b=vec(v[:3]),vec(v[3:])
    need(all(a[i]<b[i] for i in range(3)),"Empty AABB")
    if aligned:need(all(type(x) is int and x%STEP==0 for x in v),"AABB must align to native grid")
    return tuple(v)

def contains(a,b):
    return all(a[i]<=b[i] and b[i+3]<=a[i+3] for i in range(3))

def overlaps(a,b):
    return all(a[i]<b[i+3] and b[i]<a[i+3] for i in range(3))

def expand(b,r):
    return tuple(x-r if i<3 else x+r for i,x in enumerate(b))

def enclosing(a,b):
    return tuple(min(a[i],b[i]) for i in range(3))+tuple(max(a[i],b[i]) for i in range(3,6))

def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def norm(a):return math.sqrt(dot(a,a))

def box_sdf(p,b):
    q=[max(b[i]-p[i],p[i]-b[i+3]) for i in range(3)]
    return norm(tuple(max(0,x) for x in q))+min(0,max(q))

def shape_bounds(s):
    need(type(s) is dict,"Invalid shape")
    k=s.get("kind")
    if k=="box":
        fields(s,("kind","bounds"))
        return bounds(s["bounds"])
    if k=="sphere":
        fields(s,("kind","center","radius"))
        c=vec(s["center"]);r=number(s["radius"],.001,64000)
        return bounds(tuple(x-r for x in c)+tuple(x+r for x in c))
    if k=="capsule":
        fields(s,("kind","a","b","radius"))
        a,b=vec(s["a"]),vec(s["b"]);r=number(s["radius"],.001,64000)
        need(a!=b,"Degenerate capsule")
        return bounds(tuple(min(x,y)-r for x,y in zip(a,b))+tuple(max(x,y)+r for x,y in zip(a,b)))
    if k=="ellipsoid":
        fields(s,("kind","center","radii"))
        c=vec(s["center"]);r=vec(s["radii"])
        need(all(.001<=x<=64000 for x in r),"Invalid ellipsoid radii")
        return bounds(tuple(x-y for x,y in zip(c,r))+tuple(x+y for x,y in zip(c,r)))
    if k=="tapered_column":
        fields(s,("kind","centerXZ","minY","maxY","bottomRadius","topRadius"))
        c=s["centerXZ"];need(type(c) is list and len(c)==2,"Column XZ")
        x,z=(number(v) for v in c);lo=number(s["minY"]);hi=number(s["maxY"])
        r=max(number(s["bottomRadius"],.001,64000),number(s["topRadius"],.001,64000))
        return bounds((x-r,lo,z-r,x+r,hi,z+r))
    if k=="ramp":
        fields(s,("kind","bounds","axis","lowTop","highTop"))
        b=bounds(s["bounds"]);need(s["axis"] in ("x","z"),"Ramp axis")
        for key in ("lowTop","highTop"):number(s[key],b[1]+.001,b[4])
        return b
    raise ValueError("Unknown primitive")

def shape_sdf(s,p):
    k=s["kind"]
    if k=="box":return box_sdf(p,s["bounds"])
    if k=="sphere":return norm(sub(p,s["center"]))-s["radius"]
    if k=="ellipsoid":
        q=sub(p,s["center"]);r=s["radii"]
        # Implicit field, not metric distance. AABB lower bound outside ensures
        # influence culling remains valid with the existing narrow-band contract.
        v=(math.sqrt(sum((q[i]/r[i])**2 for i in range(3)))-1)*min(r)
        return max(v,box_sdf(p,tuple(x-y for x,y in zip(s["center"],r))+tuple(x+y for x,y in zip(s["center"],r))))
    if k=="tapered_column":
        lo,hi=s["minY"],s["maxY"];x,z=s["centerXZ"]
        t=max(0,min(1,(p[1]-lo)/(hi-lo)))
        r=s["bottomRadius"]+(s["topRadius"]-s["bottomRadius"])*t
        v=max(math.hypot(p[0]-x,p[2]-z)-r,lo-p[1],p[1]-hi)
        rad=max(s["bottomRadius"],s["topRadius"])
        return max(v,box_sdf(p,(x-rad,lo,z-rad,x+rad,hi,z+rad)))
    if k=="ramp":
        b=s["bounds"];axis=0 if s["axis"]=="x" else 2
        t=max(0,min(1,(p[axis]-b[axis])/(b[axis+3]-b[axis])))
        top=s["lowTop"]+(s["highTop"]-s["lowTop"])*t
        return max(box_sdf(p,b),p[1]-top)
    a,b=s["a"],s["b"]
    ab=sub(b,a);ap=sub(p,a)
    t=max(0,min(1,dot(ap,ab)/dot(ab,ab)))
    return norm(tuple(ap[i]-t*ab[i] for i in range(3)))-s["radius"]


def radial_profile_radius(profile,variation,max_depth,d,a,*,array=None):
    """Shared analytical radial wall operator; scalar or optional NumPy broadcast.
    Positive radius describes air interior. Not a metric signed distance.
    Uses angular width modulation normalized across authored shelf intervals.
    """
    sin=math.sin if array is None else array.sin
    clip=(lambda x,lo,hi:max(lo,min(hi,x))) if array is None else array.clip
    minimum=min if array is None else array.minimum
    maximum=max if array is None else array.maximum
    f0,f1,f2,f3=variation["depthWarpFade"]
    fade=clip(minimum((d-f0)/(f1-f0),(f3-d)/(f3-f2)),0,1)
    q=clip(d+variation["depthWarpStuds"]*fade*sin(2*a+.6),0,max_depth)
    w=variation["terraceWidthVariation"]
    # Authored shelves are the even-indexed spans in this profile convention;
    # the intervening spans are the tall cliffs. Preserve total radial change.
    widths=[profile[i-1]["r"]-profile[i]["r"] for i in range(2,len(profile),2)]
    varied=[width*(1+w["primary"]*sin(2*a+i*w["phaseStep"])+w["secondary"]*sin(3*a+i*w["secondaryPhaseStep"]+w["secondaryPhase"])) for i,width in enumerate(widths)]
    scale=sum(widths)/sum(varied)
    rs=[profile[0]["r"]];k=0
    for i in range(1,len(profile)):
        delta=profile[i-1]["r"]-profile[i]["r"]
        if i%2==0:delta=varied[k]*scale;k+=1
        rs.append(rs[-1]-delta)
    r=rs[0]
    for i,(lo,hi) in enumerate(zip(profile,profile[1:])):
        t=clip((q-lo["d"])/(hi["d"]-lo["d"]),0,1)
        r=r+(rs[i+1]-rs[i])*t
    harmonic=sum(weight*sin(h*a+(d*variation["phasePerDepth"] if i==0 else (-1 if i==1 else 2))) for i,(h,weight) in enumerate(zip(variation["harmonics"],variation["weights"])))
    return r+variation["amplitude"]*harmonic*(1-variation["amplitudeDepthFade"]*d/max_depth)

def lattice(seed,i,j,k):
    raw=struct.pack("<qiii",seed,i,j,k)
    return int.from_bytes(hashlib.sha256(raw).digest()[:8],"little")/(2**64-1)*2-1

def noise(seed,p,wavelength):
    q=[x/wavelength for x in p];i=[math.floor(x) for x in q]
    t=[x-y for x,y in zip(q,i)]
    t=[x*x*x*(x*(x*6-15)+10) for x in t]
    return sum(lattice(seed,i[0]+a,i[1]+b,i[2]+c)*
               (t[0] if a else 1-t[0])*(t[1] if b else 1-t[1])*(t[2] if c else 1-t[2])
               for a,b,c in itertools.product((0,1),repeat=3))

class World:
    def __init__(self,s):
        s=json.loads(canonical(s))
        fields(s,("schemaVersion","worldId","seed","bounds","chunkCells","haloCells","bandStuds","nodes","features"))
        need(type(s["schemaVersion"]) is int and s["schemaVersion"]==VERSION,"Unsupported world schema")
        self.id=ident(s["worldId"])
        need(type(s["seed"]) is int and -(2**63)<=s["seed"]<2**63,"Seed must be signed 64-bit")
        self.seed=s["seed"];self.bounds=bounds(s["bounds"],True)
        self.n=s["chunkCells"];self.h=s["haloCells"];self.band=number(s["bandStuds"],STEP,64)
        need(type(self.n) is int and 4<=self.n<=32 and self.n&(self.n-1)==0,"Chunk cells must be power of two 4..32")
        need(type(self.h) is int and 1<=self.h<=4,"Halo 1..4 cells")
        self.width=self.n*STEP
        need(all(x%self.width==0 for x in self.bounds),"World bounds must align to chunks")
        self.lo=tuple(x//self.width for x in self.bounds[:3]);self.hi=tuple(x//self.width for x in self.bounds[3:])
        need(type(s["nodes"]) is list and len(s["nodes"])<=MAX_NODES,"Node budget")
        need(type(s["features"]) is list and len(s["features"])<=MAX_FEATURES,"Feature budget")
        self.nodes={}
        for row in s["nodes"]:
            fields(row,("id","kind","parent","bounds"))
            id=ident(row["id"]);need(id not in self.nodes,"Duplicate node ID")
            need(row["kind"] in ("layer","region","structure"),"Unknown node kind")
            b=bounds(row["bounds"])
            need(contains(self.bounds,b),"Node outside world")
            self.nodes[id]={**row,"bounds":list(b)}
        seen=set();active=set()
        def visit(id):
            need(id in self.nodes and id not in active,"Invalid graph parent/cycle")
            if id in seen:return
            active.add(id);r=self.nodes[id];parent=r["parent"]
            if r["kind"]=="layer":need(parent is None,"Layer must be root")
            else:
                ident(parent);visit(parent)
                need(self.nodes[parent]["kind"]==("layer" if r["kind"]=="region" else "region"),"Invalid graph hierarchy")
                need(contains(self.nodes[parent]["bounds"],r["bounds"]),"Node outside parent")
            active.remove(id);seen.add(id)
        for id in self.nodes:visit(id)
        self.features={};orders=set();self.influence={}
        for f in s["features"]:
            fields(f,("id","node","order","op","shape"),("noise",))
            id=ident(f["id"]);need(id not in self.features,"Duplicate feature")
            need(f["node"] in self.nodes,"Unknown feature node")
            need(type(f["order"]) is int and 0<=f["order"]<=1_000_000 and f["order"] not in orders,"Invalid or duplicate feature order")
            orders.add(f["order"]);need(f["op"] in ("union","subtract"),"Unknown CSG operation")
            b=shape_bounds(f["shape"]);amp=0
            if "noise" in f:
                fields(f["noise"],("amplitude","wavelength","seedOffset"))
                amp=number(f["noise"]["amplitude"],0,32)
                number(f["noise"]["wavelength"],4,4096)
                offset=f["noise"]["seedOffset"]
                need(type(offset) is int and abs(offset)<=1_000_000,"Noise offset")
                need(-(2**63)<=self.seed+offset<2**63,"Noise seed overflow")
            need(contains(self.nodes[f["node"]]["bounds"],expand(b,amp)),"Feature outside semantic owner")
            self.features[id]=f
            self.influence[id]=expand(b,amp+self.band)
        self.ordered=sorted(self.features.values(),key=lambda f:f["order"])
        self.config={k:s[k] for k in ("schemaVersion","worldId","seed","bounds","chunkCells","haloCells","bandStuds")}
        self.spec={**self.config,"nodes":[self.nodes[k] for k in sorted(self.nodes)],"features":self.ordered}
        self.world_digest=digest(self.spec)

    def key(self,k):
        k=vec(k,True)
        need(all(self.lo[i]<=k[i]<self.hi[i] for i in range(3)),"Chunk outside world")
        return k

    def chunk_id(self,k):
        return self.id+"/chunk/"+",".join(str(x) for x in self.key(k))

    def owner(self,p):
        p=vec(p)
        need(all(self.bounds[i]<=p[i]<self.bounds[i+3] for i in range(3)),"Point outside world")
        return tuple(math.floor(x/self.width) for x in p)

    def chunk_bounds(self,k,halo=False):
        k=self.key(k);b=tuple(x*self.width for x in k)+tuple((x+1)*self.width for x in k)
        return expand(b,self.h*STEP) if halo else b

    def chunk_keys(self,b,halo=False):
        # Half-open bounds: exact shared boundary does not claim neighboring owner.
        if halo:b=expand(b,self.h*STEP)
        lo=[max(self.lo[i],math.floor(b[i]/self.width)) for i in range(3)]
        hi=[min(self.hi[i],math.ceil(b[i+3]/self.width)) for i in range(3)]
        count=math.prod(max(0,hi[i]-lo[i]) for i in range(3))
        need(count<=MAX_CHUNKS,"Chunk enumeration budget; subdivide request")
        return list(itertools.product(*(range(lo[i],hi[i]) for i in range(3))))

    def dependencies(self,k):
        b=self.chunk_bounds(k,True)
        fs=[f for f in self.ordered if overlaps(self.influence[f["id"]],b)]
        # Include node hierarchy for relevant features and intersecting semantic regions.
        ids={n["id"] for n in self.nodes.values() if overlaps(n["bounds"],b)}|{f["node"] for f in fs}
        for id in list(ids):
            parent=self.nodes[id]["parent"]
            while parent is not None:
                ids.add(parent);parent=self.nodes[parent]["parent"]
        ns=[self.nodes[id] for id in sorted(ids)]
        return fs,ns

    def density(self,p,features=None):
        # Negative = solid, positive = air. Narrow-band CSG, not exact metric SDF
        # after Boolean compositions/noise. Never use as a sphere-tracing bound.
        d=self.band
        for f in self.ordered if features is None else features:
            v=shape_sdf(f["shape"],p)
            n=f.get("noise")
            if n and n["amplitude"]:
                v+=n["amplitude"]*noise(self.seed+n["seedOffset"],p,n["wavelength"])
            v=max(-self.band,min(self.band,v))
            d=min(d,v) if f["op"]=="union" else max(d,-v)
        return max(-self.band,min(self.band,max(d,box_sdf(p,self.bounds))))

    def sample(self,p):
        p=vec(p);d=self.density(p)
        return {"position":list(p),"density":d,"solid":d<0,
                "owner":list(self.owner(p)) if all(self.bounds[i]<=p[i]<self.bounds[i+3] for i in range(3)) else None}

    def normal(self,p,epsilon=.25):
        p=vec(p);number(epsilon,.001,STEP)
        g=[]
        for i in range(3):
            a=list(p);b=list(p);a[i]+=epsilon;b[i]-=epsilon
            g.append((self.density(a)-self.density(b))/(2*epsilon))
        l=norm(g)
        return [x/l for x in g] if l>1e-9 else None

    def chunk(self,k):
        k=self.key(k);b=self.chunk_bounds(k,True);fs,ns=self.dependencies(k)
        side=self.n+2*self.h
        need(side**3*max(1,len(fs))<=MAX_WORK,"Chunk evaluation budget")
        # Native cell centers, X outermost, Y middle, Z fastest, little-endian f32.
        start=[int(b[i])//STEP for i in range(3)]
        data=bytearray()
        for i,j,l in itertools.product(range(side),repeat=3):
            p=((start[0]+i)*STEP+2,(start[1]+j)*STEP+2,(start[2]+l)*STEP+2)
            v=self.density(p,fs)
            data.extend(struct.pack("<f",0.0 if v==0 else v))
        dependency={"config":self.config,"chunk":list(k),"features":fs,"nodes":ns}
        meta={"schemaVersion":VERSION,"chunkId":self.chunk_id(k),"chunk":list(k),"coreBounds":list(self.chunk_bounds(k)),
              "sampleOriginCell":start,"side":side,"haloCells":self.h,"stepStuds":STEP,"encoding":"f32le_xyz_z_fastest",
              "dependencyDigest":digest(dependency),"features":[f["id"] for f in fs],"nodes":[n["id"] for n in ns],
              "payloadSha256":hashlib.sha256(data).hexdigest(),"payloadBytes":len(data)}
        return meta,bytes(data)

    def crossings(self,a,b,step=1):
        a,b=vec(a),vec(b);number(step,.125,STEP)
        length=norm(sub(b,a));need(length>0,"Degenerate segment")
        n=math.ceil(length/step)
        need(n<=16384 and (n+1)*max(1,len(self.features))<=MAX_WORK,"Query budget")
        def at(t):return tuple(a[i]+(b[i]-a[i])*t for i in range(3))
        prev=self.density(a)<0;hits=[]
        for i in range(1,n+1):
            t=i/n;solid=self.density(at(t))<0
            if solid!=prev:
                lo=(i-1)/n;hi=t
                for _ in range(16):
                    mid=(lo+hi)/2
                    if (self.density(at(mid))<0)==prev:lo=mid
                    else:hi=mid
                pos=at((lo+hi)/2)
                hits.append({"position":list(pos),"enterSolid":solid,"normal":self.normal(pos)})
            prev=solid
        return {"hits":hits,"sampleStepStuds":length/n,"method":"sampled_sign_crossings",
                "guaranteedComplete":False,"note":"Thin or tangent features can be missed; not engine collision."}

def decode_chunk(meta,data):
    need(meta["encoding"]=="f32le_xyz_z_fastest" and meta["stepStuds"]==STEP,"Chunk format")
    side=meta["side"];need(type(side) is int and 6<=side<=40,"Chunk side")
    need(len(data)==side**3*4==meta["payloadBytes"] and hashlib.sha256(data).hexdigest()==meta["payloadSha256"],"Chunk payload integrity")
    start=vec(meta["sampleOriginCell"],True)
    values=struct.iter_unpack("<f",data)
    result={}
    for key,(v,) in zip(itertools.product(*(range(x,x+side) for x in start)),values):
        need(math.isfinite(v),"Invalid density")
        result[key]=v
    return result

def seam(left,right):
    a=decode_chunk(*left);b=decode_chunk(*right)
    keys=a.keys()&b.keys();need(bool(keys),"Chunks have no shared samples")
    errors=[abs(a[k]-b[k]) for k in keys]
    return {"sharedSamples":len(keys),"maxError":max(errors),"equal":all(x==0 for x in errors)}

def invalidation(old,new):
    need(old.id==new.id,"Different world identity")
    if canonical(old.config)!=canonical(new.config):
        return {"fullRebuild":True,"reason":"world_grid_seed_or_band_changed","chunks":None}
    dirty=set();changed=[]
    for id in sorted(old.features.keys()|new.features.keys()):
        if old.features.get(id)==new.features.get(id):continue
        changed.append("feature:"+id)
        for w in (old,new):
            if id in w.influence:dirty.update(w.chunk_keys(w.influence[id],halo=True))
    for id in sorted(old.nodes.keys()|new.nodes.keys()):
        if old.nodes.get(id)==new.nodes.get(id):continue
        changed.append("node:"+id)
        for w in (old,new):
            if id in w.nodes:dirty.update(w.chunk_keys(w.nodes[id]["bounds"],halo=True))
            # Ancestor metadata also contributes to descendant chunks.
            for f in w.ordered:
                parent=f["node"]
                while parent is not None:
                    if parent==id:
                        dirty.update(w.chunk_keys(w.influence[f["id"]],halo=True));break
                    parent=w.nodes[parent]["parent"]
        need(len(dirty)<=MAX_CHUNKS,"Invalidation budget; subdivide edit")
    need(len(dirty)<=MAX_CHUNKS,"Invalidation budget; subdivide edit")
    return {"fullRebuild":False,"changed":changed,"chunks":[list(k) for k in sorted(dirty)]}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--spec",type=Path,required=True)
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("validate")
    q=sub.add_parser("sample");q.add_argument("xyz",nargs=3,type=float)
    q=sub.add_parser("chunk");q.add_argument("xyz",nargs=3,type=int)
    q=sub.add_parser("crossings");q.add_argument("xyz",nargs=6,type=float);q.add_argument("--step",type=float,default=1)
    q=sub.add_parser("diff");q.add_argument("new",type=Path)
    a=p.parse_args(argv)
    try:
        w=World(load(a.spec))
        if a.command=="validate":r={"worldDigest":w.world_digest,"worldId":w.id,"nodes":len(w.nodes),"features":len(w.features),"chunkCells":w.n,"haloCells":w.h}
        elif a.command=="sample":r=w.sample(a.xyz)
        elif a.command=="chunk":
            m,d=w.chunk(a.xyz);r={"metadata":m,"payloadBase64":base64.b64encode(d).decode()}
        elif a.command=="crossings":r=w.crossings(a.xyz[:3],a.xyz[3:],a.step)
        else:r=invalidation(w,World(load(a.new)))
        print(json.dumps({**r,"evidenceLevel":"offline","remoteMutationAuthorized":False},ensure_ascii=False,allow_nan=False))
        return 0
    except (ValueError,OSError,KeyError,TypeError,OverflowError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
