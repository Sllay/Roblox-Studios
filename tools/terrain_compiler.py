"""R08: deterministic native-channel voxel compilation and reversible offline patches."""
from __future__ import annotations
import argparse
import base64
from collections import Counter
import hashlib
import itertools
import json
import math
from pathlib import Path
import time
import tracemalloc

from spatial_core import World, STEP, ROOT, bounds, canonical, contains, digest, fields, load, need, overlaps, vec

VERSION=1
# Stable local codes, NOT Roblox Enum.Material.Value or custom material slots.
MATERIALS=("Air","Rock","Grass","Ground","Mud","Sand","Slate","Basalt","Limestone",
           "Sandstone","Snow","Ice","Glacier","CrackedLava","Asphalt","Pavement",
           "Cobblestone","Concrete","Brick","Salt","LeafyGrass","WoodPlanks")
CODES={v:i for i,v in enumerate(MATERIALS)}
MAX_VOXELS=64**3
MAX_EVAL=8_000_000
MAX_PACKET=8*1024*1024

def quantize(x):
    need(type(x) in (float,int) and math.isfinite(x) and 0<=x<=1,"Invalid occupancy")
    return math.floor(x*255+.5)

def grid_bounds(b):
    b=bounds(b,True)
    n=tuple((b[i+3]-b[i])//STEP for i in range(3))
    need(math.prod(n)<=MAX_VOXELS,"Voxel packet budget")
    return b,n

def valid_cell(c):
    need(type(c) in (tuple,list) and len(c)==3 and all(type(x) is int and 0<=x<=255 for x in c),"Invalid voxel")
    m,s,l=c
    need(m<len(MATERIALS) and (m==0)==(s==0),"Invalid solid material/occupancy")
    need(s<255 or l==0,"Full solid cannot contain liquid")
    return tuple(c)

def make_packet(world_id,b,data,*,dependency=None,evidence="offline_compiled"):
    from spatial_core import ident
    ident(world_id)
    b,n=grid_bounds(b)
    data=bytes(data)
    need(len(data)==math.prod(n)*3,"Voxel payload size")
    for i in range(0,len(data),3):valid_cell(tuple(data[i:i+3]))
    need(evidence in {"offline_compiled","offline_patched","engine_readback"},"Invalid evidence level")
    need(dependency is None or isinstance(dependency,str) and len(dependency)==64 and all(c in "0123456789abcdef" for c in dependency),"Invalid dependency digest")
    packet={"schemaVersion":VERSION,"worldId":world_id,"bounds":list(b),"dimensions":list(n),"stepStuds":STEP,
            "encoding":"material_u8_solid_u8_liquid_u8_xyz_z_fastest","palette":list(MATERIALS),
            "dependencyDigest":dependency,"evidenceLevel":evidence,"payloadSha256":hashlib.sha256(data).hexdigest(),
            "payloadBase64":base64.b64encode(data).decode("ascii")}
    return {**packet,"packetDigest":digest(packet)}

def decode(packet):
    fields(packet,("schemaVersion","worldId","bounds","dimensions","stepStuds","encoding","palette","dependencyDigest","evidenceLevel","payloadSha256","payloadBase64","packetDigest"))
    need(type(packet["payloadBase64"]) is str and len(packet["payloadBase64"])<=MAX_VOXELS*4+4,"Encoded payload budget")
    data=base64.b64decode(packet["payloadBase64"],validate=True)
    expected=make_packet(packet["worldId"],packet["bounds"],data,dependency=packet["dependencyDigest"],evidence=packet["evidenceLevel"])
    need(expected==packet,"Packet metadata or digest mismatch")
    return data

def coord_index(packet,cell):
    cell=vec(cell,True)
    b=packet["bounds"];n=packet["dimensions"]
    offset=[cell[i]-b[i]//STEP for i in range(3)]
    need(all(0<=offset[i]<n[i] for i in range(3)),"Cell outside packet")
    return (offset[0]*n[1]*n[2]+offset[1]*n[2]+offset[2])*3

def cell_rows(packet,data=None):
    data=decode(packet) if data is None else data
    b=packet["bounds"];n=packet["dimensions"]
    for i,k in enumerate(itertools.product(*(range(b[a]//STEP,b[a]//STEP+n[a]) for a in range(3)))):
        yield k,tuple(data[i*3:i*3+3])

def profile(raw,world):
    fields(raw,("schemaVersion","samplesPerAxis","defaultMaterial","materialVolumes","waterVolumes"))
    need(type(raw["schemaVersion"]) is int and raw["schemaVersion"]==VERSION,"Profile version")
    need(type(raw["samplesPerAxis"]) is int and raw["samplesPerAxis"] in (2,4),"Subvoxel samples 2 or 4")
    need(raw["defaultMaterial"] in CODES and raw["defaultMaterial"]!="Air","Default solid material")
    for key in ("materialVolumes","waterVolumes"):
        need(type(raw[key]) is list and len(raw[key])<=64,"Volume rule budget")
        for rule in raw[key]:
            fields(rule,("bounds","material") if key=="materialVolumes" else ("bounds",))
            b=bounds(rule["bounds"])
            need(contains(world.bounds,b),"Profile volume outside world")
            if key=="materialVolumes":need(rule["material"] in CODES and rule["material"]!="Air","Invalid solid material")
    return json.loads(canonical(raw))

def inside(p,b):
    return all(b[i]<=p[i]<b[i+3] for i in range(3))

def material_at(p,rules,default):
    for rule in reversed(rules):
        if inside(p,rule["bounds"]):return CODES[rule["material"]]
    return CODES[default]

def compile_chunk(world,k,raw_profile,*,include_halo=False):
    cfg=profile(raw_profile,world)
    k=world.key(k)
    b=world.chunk_bounds(k,include_halo)
    # Halos may exceed documented envelope. Clip to world (including corners) before packet formation.
    if include_halo:
        b=tuple(max(b[i],world.bounds[i]) for i in range(3))+tuple(min(b[i],world.bounds[i]) for i in range(3,6))
    b,n=grid_bounds(b)
    fs,ns=world.dependencies(k)
    mat=[r for r in cfg["materialVolumes"] if overlaps(r["bounds"],b)]
    water=[r for r in cfg["waterVolumes"] if overlaps(r["bounds"],b)]
    q=cfg["samplesPerAxis"];count=q**3
    need(math.prod(n)*count*max(1,len(fs)+len(mat)+len(water))<=MAX_EVAL,"Compiler work budget; subdivide chunk or lower sampling")
    offsets=[STEP*(i+.5)/q for i in range(q)]
    samples=list(itertools.product(offsets,repeat=3))
    out=bytearray()
    for i,j,l in itertools.product(*(range(b[a]//STEP,b[a]//STEP+n[a]) for a in range(3))):
        solid=wet=0;materials=Counter()
        for dx,dy,dz in samples:
            p=(i*STEP+dx,j*STEP+dy,l*STEP+dz)
            if world.density(p,fs)<0:
                solid+=1;materials[material_at(p,mat,cfg["defaultMaterial"])]+=1
            elif any(inside(p,r["bounds"]) for r in water):
                wet+=1
        # Conservative local volume policy: disjoint solid/water samples.
        # Native readback can represent channels differently; do not assume sum<=255 there.
        s=quantize(solid/count);l=min(255-s,quantize(wet/count))
        m=min(materials,key=lambda x:(-materials[x],x)) if solid else 0
        out.extend((m,s,l))
    dep=digest({"compilerVersion":VERSION,"worldConfig":world.config,"chunk":list(k),"halo":include_halo,
                "features":fs,"nodes":ns,"profile":{"samplesPerAxis":q,"defaultMaterial":cfg["defaultMaterial"],"materialVolumes":mat,"waterVolumes":water}})
    return make_packet(world.id,b,out,dependency=dep)

def compile_sampled_region(world_id,b,sampler,dependency,*,samples_per_axis=2,material="Rock"):
    """Bounded vector field adapter, same native packet schema and quantization.
    Optional NumPy is imported only for this path. Sampler receives broadcast
    XYZ arrays of absolute subvoxel centers and returns finite signed values.
    Dry geometry only; hydrology remains an independent reviewed pass.
    """
    import numpy as np
    b,n=grid_bounds(b)
    need(samples_per_axis in (2,4) and material in CODES and material!="Air","Sampled region profile")
    q=samples_per_axis
    need(math.prod(n)*q**3<=MAX_EVAL,"Sampled region work budget")
    axis=[np.arange(b[i],b[i+3],STEP,dtype=np.float64) for i in range(3)]
    count=np.zeros(n,dtype=np.uint8)
    offsets=[STEP*(i+.5)/q for i in range(q)]
    for dx,dy,dz in itertools.product(offsets,repeat=3):
        values=np.asarray(sampler(axis[0][:,None,None]+dx,axis[1][None,:,None]+dy,axis[2][None,None,:]+dz),dtype=np.float64)
        values=np.broadcast_to(values,n)
        need(np.isfinite(values).all(),"Nonfinite sampled density")
        count+=(values<0)
    solid=np.floor(count.astype(np.float64)*255/(q**3)+.5).astype(np.uint8)
    data=np.zeros((*n,3),dtype=np.uint8)
    data[...,0]=np.where(solid>0,CODES[material],0)
    data[...,1]=solid
    dep=digest({"compilerVersion":VERSION,"fieldDependency":dependency,"bounds":list(b),"samplesPerAxis":q,"material":material})
    return make_packet(world_id,b,data.tobytes(),dependency=dep)

def compare(a,b):
    ad=decode(a);bd=decode(b)
    need(a["worldId"]==b["worldId"],"World mismatch")
    keys=dict(cell_rows(a,ad));shared=0;diff=0;ms=ml=0;mm=0
    for k,y in cell_rows(b,bd):
        if k not in keys:continue
        x=keys[k];shared+=1
        diff+=x!=y;mm+=x[0]!=y[0];ms=max(ms,abs(x[1]-y[1]));ml=max(ml,abs(x[2]-y[2]))
    need(shared>0,"No shared voxel cells")
    return {"sharedCells":shared,"changedCells":diff,"materialDifferences":mm,"maxSolidError":ms/255,"maxLiquidError":ml/255,
            "equal":diff==0}

def patch(before,after):
    a,b=decode(before),decode(after)
    need(before["worldId"]==after["worldId"] and before["bounds"]==after["bounds"],"Patch scope mismatch")
    rows=[]
    for i in range(0,len(a),3):
        x,y=a[i:i+3],b[i:i+3]
        if x!=y:rows.append({"index":i//3,"before":list(x),"after":list(y)})
    body={"schemaVersion":VERSION,"worldId":before["worldId"],"bounds":before["bounds"],
          "beforeSha256":before["payloadSha256"],"afterSha256":after["payloadSha256"],
          "changes":rows,"remoteMutationAuthorized":False}
    return {**body,"patchDigest":digest(body)}

def apply_patch(current,p,*,reverse=False):
    data=bytearray(decode(current))
    fields(p,("schemaVersion","worldId","bounds","beforeSha256","afterSha256","changes","remoteMutationAuthorized","patchDigest"))
    need(p["schemaVersion"]==VERSION and p["remoteMutationAuthorized"] is False and p["patchDigest"]==digest({k:v for k,v in p.items() if k!="patchDigest"}),"Invalid patch digest/authorization")
    need(p["worldId"]==current["worldId"] and p["bounds"]==current["bounds"],"Patch target mismatch")
    source,destination=("after","before") if reverse else ("before","after")
    need(current["payloadSha256"]==p[source+"Sha256"],"Baseline changed; replan instead of overwriting")
    need(type(p["changes"]) is list and len(p["changes"])<=len(data)//3,"Patch change count")
    last=-1
    for row in p["changes"]:
        fields(row,("index","before","after"))
        i=row["index"];need(type(i) is int and last<i<len(data)//3,"Unsorted/duplicate/outside patch index")
        x,y=valid_cell(row[source]),valid_cell(row[destination])
        need(x!=y and tuple(data[i*3:i*3+3])==x,"Patch precondition mismatch")
        data[i*3:i*3+3]=bytes(y);last=i
    need(hashlib.sha256(data).hexdigest()==p[destination+"Sha256"],"Patch result digest mismatch")
    return make_packet(current["worldId"],current["bounds"],data,evidence="offline_patched")

def channel_stats(packet):
    data=decode(packet)
    c=Counter(data[::3])
    return {"voxels":len(data)//3,"payloadBytes":len(data),"solidVoxels":sum(x>0 for x in data[1::3]),
            "liquidVoxels":sum(x>0 for x in data[2::3]),"mixedVoxels":sum(s>0 and l>0 for s,l in zip(data[1::3],data[2::3])),
            "solidVolumeEstimateStud3":sum(data[1::3])*64/255,"liquidVolumeEstimateStud3":sum(data[2::3])*64/255,
            "materials":{MATERIALS[k]:v for k,v in sorted(c.items())}}

def read_packet(path):
    with Path(path).open("rb") as f:raw=f.read(MAX_PACKET+1)
    need(len(raw)<=MAX_PACKET,"Packet JSON byte budget")
    from spatial_core import unique
    result=json.loads(raw,object_pairs_hook=unique)
    return result

def benchmark(world,keys,cfg):
    need(1<=len(keys)<=16,"Benchmark chunk budget")
    rows=[]
    for key in keys:
        start=time.perf_counter()
        p=compile_chunk(world,key,cfg)
        seconds=time.perf_counter()-start
        stat=channel_stats(p)
        rows.append({"chunk":list(key),"seconds":seconds,"voxels":stat["voxels"],"payloadBytes":stat["payloadBytes"],"voxelsPerSecond":stat["voxels"]/max(seconds,1e-9),"payloadSha256":p["payloadSha256"]})
    # Separate tracing run; don't contaminate reported throughput with tracemalloc.
    tracemalloc.start()
    try:
        compile_chunk(world,keys[0],cfg)
        _,peak=tracemalloc.get_traced_memory()
    finally:tracemalloc.stop()
    return {"evidenceLevel":"offline_benchmark","samplesPerAxis":cfg["samplesPerAxis"],"chunks":rows,
            "firstChunkPythonTracedPeakBytes":peak,"nativeTerrainThroughputMeasured":False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("compile","benchmark"):
        a=sub.add_parser(name);a.add_argument("--spec",type=Path,required=True);a.add_argument("--profile",type=Path,required=True)
        a.add_argument("--chunk",nargs=3,type=int,action="append",required=True)
        if name=="compile":a.add_argument("--halo",action="store_true")
    for name in ("compare","patch","apply","reverse"):
        a=sub.add_parser(name);a.add_argument("before",type=Path);a.add_argument("after",type=Path)
    a=sub.add_parser("inspect");a.add_argument("packet",type=Path)
    a=p.parse_args(argv)
    try:
        if a.command in ("compile","benchmark"):
            w=World(load(a.spec));cfg=load(a.profile)
            if a.command=="compile":
                need(len(a.chunk)==1,"Compile exactly one chunk")
                r=compile_chunk(w,a.chunk[0],cfg,include_halo=a.halo)
            else:r=benchmark(w,a.chunk,cfg)
        elif a.command=="inspect":r=channel_stats(read_packet(a.packet))
        else:
            x,y=read_packet(a.before),read_packet(a.after)
            if a.command=="compare":r=compare(x,y)
            elif a.command=="patch":r=patch(x,y)
            else:r=apply_patch(x,y,reverse=a.command=="reverse")
        print(json.dumps(r,ensure_ascii=False,allow_nan=False,separators=(",",":")))
        return 0
    except (ValueError,OSError,KeyError,TypeError,OverflowError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
