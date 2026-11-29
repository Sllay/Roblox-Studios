"""R11 environmental composition on the exact, restored R10 full volume.
Reuse bounded R12 drainage and R13 ecology; material field vectorization
implements the current R11 profile on the entire known grid. No remote writes.
"""
from __future__ import annotations
import argparse, copy, hashlib, heapq, itertools, json, math
from collections import Counter
from pathlib import Path
import numpy as np
from PIL import Image
from l1_full_geography import N, SIDE, source, read, write, encode, decode_runs, build_candidate, route_proof
from l1_macro_evidence import ROOT, DOC
from l1_water_evidence import choose_river, validate_scope
from spatial_core import canonical, digest, need, overlaps
from terrain_compiler import CODES, MATERIALS, make_packet, patch, apply_patch, decode
from world_observatory import Volume, COLORS, AIR, WATER
from environment_fields import Environment, validate_profile, select
from hydrology import solve
from ecology_compiler import plan as ecology_plan
from assets.intelligence import build_index

APPROVED_SOLID="188af68b7cf8e8c3611f4643d59e0bf3bf4b308fcf74ecf37083dc9ebe227d7c"
APPROVED_WORLD="8f5d09b3fe18aa1388bd3593d7de753abaa1510a594f0e0916eb6a5014e4e1a8"
def sha(a): return hashlib.sha256(a.tobytes()).hexdigest()
def sl(b,base): return tuple(slice((b[i]-base[i])//4,(b[i+3]-base[i])//4) for i in range(3))
def xyz(k,base): return tuple(k[i]-base[i]//4 for i in range(3))
def box_at(k): return [v*4 for v in k]+[(v+1)*4 for v in k]
def roi(world,b,solid,material=None,liquid=None):
    s=solid[sl(b,world.bounds)]
    m=(s>0).astype(np.uint8) if material is None else material[sl(b,world.bounds)]
    l=np.zeros_like(s) if liquid is None else liquid[sl(b,world.bounds)]
    raw=np.stack((m,s,l),axis=-1).tobytes()
    return Volume([make_packet(world.id,b,raw)],b)

def protect(world,p,surfaces):
    out=[]
    for _,b,_,_,_ in surfaces:
        out.append([b[0]-8,b[1]-8,b[2]-8,b[3]+8,b[4]+24,b[5]+8])
    for r in read(DOC/"l1/macro-plan.json")["routes"]:
        b=world.features[r["featureId"]]["shape"]["bounds"]
        out.append([b[0]-8,world.bounds[1],b[2]-8,b[3]+8,world.bounds[4],b[5]+8])
    x,y,z=p["spawn"];out.append([x-32,y-12,z-32,x+32,y+24,z+32])
    return out

def add_water(world,solid,liquid,wet,reserves):
    for k,value in wet.items():
        q=xyz(k,world.bounds)
        need(solid[q]==0 and liquid[q]==0 and not any(overlaps(box_at(k),b) for b in reserves),"Wet cell overlaps solid, water or route")
    for k,value in wet.items(): liquid[xyz(k,world.bounds)]=value

def hydrology(world,solid,reserves):
    liquid=np.zeros_like(solid);reports=[];rejected=[]
    search=read(DOC/"l1/water-search.json");validate_scope(world,search)
    for row in search["regions"]:
        try:
            v=roi(world,row["bounds"],solid)
            river=choose_river(v,row)
            wet,proof=solve(v,{"schemaVersion":1,"worldId":world.id,"rivers":[river],"lakes":[]})
            add_water(world,solid,liquid,wet,reserves);reports.append(proof)
        except ValueError as exc: rejected.append({"region":row["id"],"reason":str(exc)})
    natural,diagnostics=natural_lake(world,solid,liquid,reserves)
    delta=None
    if natural is None:
        # A sculpt is a separately recorded R11 regional change, not an R10
        # rewrite or an exception to the hydrology validator.
        natural,delta=authored_lake(world,solid,liquid,reserves)
    if natural is not None:
        wet,proof=natural
        add_water(world,solid,liquid,wet,reserves);reports.append(proof)
    else:
        rejected.append({"region":"lake","reason":"No certified natural or authored basin"})
    return liquid,reports,rejected,diagnostics,delta

def height_field(s):
    hit=s>0
    return np.where(hit.any(axis=1),s.shape[1]-1-hit[:,::-1,:].argmax(axis=1),-1)

def spill_field(top):
    """Priority flood: minimum escape elevation to the outer boundary.
    This 2D screen is not a containment proof; the 3D solver is authoritative.
    """
    nx,nz=top.shape
    spill=np.full(top.shape,np.iinfo(np.int32).max,dtype=np.int32)
    q=[]
    for x,z in itertools.product(range(nx),range(nz)):
        if x in (0,nx-1) or z in (0,nz-1):
            spill[x,z]=int(top[x,z]);heapq.heappush(q,(int(spill[x,z]),x,z))
    while q:
        level,x,z=heapq.heappop(q)
        if level!=spill[x,z]:continue
        for dx,dz in ((-1,0),(1,0),(0,-1),(0,1)):
            a,c=x+dx,z+dz
            if not (0<=a<nx and 0<=c<nz):continue
            h=max(level,int(top[a,c]))
            if h<spill[a,c]:
                spill[a,c]=h;heapq.heappush(q,(h,a,c))
    return spill

def lake_plan(world,k,level,id):
    return {"schemaVersion":1,"worldId":world.id,"rivers":[],"lakes":[
        {"id":id,"seedCell":list(k),"levelStuds":int(level)*4}]}

def natural_lake(world,solid,liquid,reserves):
    b=world.bounds;top=height_field(solid);spill=spill_field(top)
    depth=spill-top
    candidates=np.argwhere((depth>=2)&(top>=4)&(top<solid.shape[1]-6))
    # Deepest depression first, deterministic tie-break. Sample at most one
    # seed per 16x16 column block to avoid spending the budget in one basin.
    ranked=sorted(((int(i),int(j)) for i,j in candidates),
                  key=lambda q:(-int(depth[q]),q))
    seen=set();reasons=Counter();attempts=0
    report={"method":"priority_flood_screen_then_3d_containment","screenedColumns":len(ranked),"attempts":0,"rejected":{}}
    for i,j in ranked:
        owner=(i//16,j//16)
        if owner in seen:continue
        seen.add(owner)
        h=int(top[i,j]);nx,ny,nz=solid.shape
        if not (12<=i<nx-12 and 12<=j<nz-12 and 4<=h<ny-7):continue
        k=(i+b[0]//4,h+1+b[1]//4,j+b[2]//4)
        # Try levels strictly below the estimated escape elevation.
        # Cap the depth/ROI at the shared solver's explicit budget.
        bounds=[(k[0]-12)*4,(k[1]-5)*4,(k[2]-12)*4,(k[0]+12)*4,(k[1]+7)*4,(k[2]+12)*4]
        if any(overlaps(bounds,r) for r in reserves) or liquid[sl(bounds,b)].any():
            reasons["protected_or_existing_water"]+=1;continue
        v=roi(world,bounds,solid)
        for level in range(min(k[1]+5,int(spill[i,j])+b[1]//4),k[1],-1):
            attempts+=1
            try:
                wet,proof=solve(v,lake_plan(world,k,level,"natural-contained-lake"))
                if len(wet)<16:
                    reasons["too_small"]+=1;continue
                report.update(attempts=attempts,rejected=dict(reasons),acceptedBounds=bounds)
                return (wet,proof),report
            except ValueError as exc:reasons[str(exc)]+=1
            if attempts>=96:break
        if attempts>=96:break
    report.update(attempts=attempts,rejected=dict(reasons))
    return None,report

def authored_lake(world,solid,liquid,reserves):
    """Bounded reversible terrain sculpt, only on an unbroken dry rock shelf.
    The stepped elliptical basin has a dry littoral shelf and a deeper center.
    Quantize at native 4-stud resolution so no partial voxel acts as a dam.
    """
    b=world.bounds;top=height_field(solid)
    # Prefer the northwest continental sector, far from the shaft; fall back
    # deterministically to other flat, unreserved sectors if it is unsuitable.
    nx,ny,nz=solid.shape
    centers=sorted(itertools.product(range(16,nx-16,16),range(16,nz-16,16)),
                   key=lambda k:((k[0]-96)**2+(k[1]-96)**2,k))
    for i,j in centers:
        h=int(top[i,j])
        if not 5<=h<ny-4:continue
        if not np.all(top[i-12:i+12,j-12:j+12]==h):continue
        lo=(i-12,h-5,j-12);hi=(i+12,h+4,j+12)
        bounds=[b[a]+lo[a]*4 for a in range(3)]+[b[a]+hi[a]*4 for a in range(3)]
        if any(overlaps(bounds,r) for r in reserves):continue
        q=sl(bounds,b);old=solid[q].copy()
        if liquid[q].any() or not np.all(old[:,:6,:]==255) or old[:,6:,:].any():continue
        new=old.copy()
        for x,z in itertools.product(range(24),repeat=2):
            u=(x-11.5)/8.5;v=(z-11.5)/6.5
            angle=math.atan2(v,u)
            radius=math.hypot(u,v)/(1+.07*math.sin(3*angle)+.04*math.cos(5*angle))
            cut=3 if radius<.56 else 2 if radius<.83 else 1 if radius<1 else 0
            if cut:new[x,6-cut:6,z]=0
        changed=np.argwhere(new!=old)
        need(0<len(changed)<=1200 and np.all(new<=old),"Lake sculpt scope")
        before=make_packet(world.id,bounds,np.stack(((old>0).astype(np.uint8),old,np.zeros_like(old)),axis=-1).tobytes())
        after=make_packet(world.id,bounds,np.stack(((new>0).astype(np.uint8),new,np.zeros_like(new)),axis=-1).tobytes(),evidence="offline_patched")
        change=patch(before,after)
        need(decode(apply_patch(after,change,reverse=True))==decode(before),"Regional lake inverse failed")
        need(decode(apply_patch(before,change))==decode(after),"Regional lake forward failed")
        seed=(b[0]//4+i,b[1]//4+h-2,b[2]//4+j)
        level=b[1]//4+h
        try:
            wet,proof=solve(Volume([after],bounds),lake_plan(world,seed,level,"continental-sculpted-lake"))
        except ValueError:
            continue
        if len(wet)<16:continue
        # Commit only after independent 3D proof. All changes are localized to
        # this previously empty-of-props, fully known regional core.
        solid[q]=new
        evidence={"kind":"bounded_lake_sculpt","bounds":bounds,"changedSolidCells":len(changed),
                  "removedSolidCells":len(changed),"beforeSolidSha256":sha(old),"afterSolidSha256":sha(new),
                  "patch":change,"inverseVerified":True,"forwardVerified":True,
                  "protectedIntersectionCount":0,"nativeVoxelStuds":4,"waterLevelStuds":level*4,
                  "baselineWorldDigest":APPROVED_WORLD}
        return (wet,proof),evidence
    return None,None

def restore_baseline(world,s,delta):
    if delta is None:return sha(s)==APPROVED_SOLID
    bounds=delta["bounds"];q=sl(bounds,world.bounds);v=s[q]
    after=make_packet(world.id,bounds,np.stack(((v>0).astype(np.uint8),v,np.zeros_like(v)),axis=-1).tobytes(),evidence="offline_patched")
    old=decode(apply_patch(after,delta["patch"],reverse=True))
    restored=s.copy();restored[q]=np.frombuffer(old,dtype=np.uint8).reshape(*v.shape,3)[:,:,:,1]
    return sha(restored)==APPROVED_SOLID

def paint(world,s,l,profile):
    p=validate_profile(profile)
    # Exact specialized evaluator for the current authored profile. Reject
    # changed rules rather than silently approximate unfamiliar contracts.
    expected=read(DOC/"l1/material-fields.json")
    need(p["rules"]==expected["rules"] and p["radiusCells"]==3 and p["solidThreshold"]==p["liquidThreshold"]==128,"Field contract")
    need(p["skyPlaneStuds"]==world.bounds[4] and max([p["defaultBiome"]["ambientMoisture"]]+[x["ambientMoisture"] for x in p["biomes"]])<.65,"Sky/moisture contract")
    m=np.where(s>0,CODES["Rock"],0).astype(np.uint8)
    top=np.where((s>=128).any(axis=1),s.shape[1]-1-(s[:,::-1,:]>=128).argmax(axis=1),-1)
    # halo uses unknown at envelope edge: retain baseline near missing context.
    pad=np.pad(s,1,constant_values=255);water=np.pad(l>=128,1,constant_values=False)
    shape=s.shape;origin=world.bounds
    for x,y,z in itertools.product(*(range(0,n,N) for n in shape)):
        q=(x,y,z);a=tuple(slice(v,v+N) for v in q)
        v=s[a];eligible=v>0
        if not eligible.any():continue
        def adjacent(arr,axis,sign):
            return arr[tuple(slice(q[i]+1+(sign if i==axis else 0),q[i]+1+(sign if i==axis else 0)+N) for i in range(3))]
        neigh=[(adjacent(pad,i,-1),adjacent(pad,i,1)) for i in range(3)]
        shallow=(v<128)
        wet=l[a]>=128
        for i,(lo,hi) in enumerate(neigh):
            shallow|=(lo<128)|(hi<128);wet|=adjacent(water,i,-1)|adjacent(water,i,1)
        g=[lo.astype(np.float32)-hi.astype(np.float32) for lo,hi in neigh]
        norm=np.sqrt(sum(t*t for t in g));ny=np.divide(g[1],norm,out=np.zeros_like(norm),where=norm>0)
        X,Y,Z=np.ogrid[x:x+N,y:y+N,z:z+N]
        known=(X>=3)&(X<shape[0]-3)&(Y>=3)&(Y<shape[1]-3)&(Z>=3)&(Z<shape[2]-3)
        ok=eligible&shallow&(norm>0)&known
        alt=origin[1]+4*Y+2;light=Y>=top[x:x+N,z:z+N][:,None,:]
        # Reverse assignment implements the profile's first-match precedence.
        tile=m[a]
        tile[ok&(ny>=.55)]=CODES["Ground"]
        tile[ok&(ny<=.35)]=CODES["Slate"]
        tile[ok&(ny>=.65)&(alt>=-8)&(alt<=128)&light]=CODES["Grass"]
        tile[ok&(ny>=.55)&wet]=CODES["Mud"]
    need(np.array_equal(m==0,s==0),"Paint changed material/solid correspondence")
    return m,top

def parity(world,s,m,l,p,top):
    # Compare full-grid field decisions with existing scalar Environment in
    # small windows whose vertical ray is known and bounded halo is complete.
    checks=0;b=world.bounds
    for x,z in itertools.product((64,128,256,384,448),repeat=2):
        h=int(top[x,z]);lo=max(0,h-8);hi=min(s.shape[1],h+9)
        if h<4 or hi<=h+3:continue
        bounds=[b[0]+(x-4)*4,b[1]+lo*4,b[2]+(z-4)*4,b[0]+(x+5)*4,b[1]+hi*4,b[2]+(z+5)*4]
        # Use an exact local sky plane only if every cell above the ROI is clear.
        if np.any(s[x-4:x+5,hi:,z-4:z+5]>=128):continue
        cfg=copy.deepcopy(p);cfg["skyPlaneStuds"]=bounds[4]
        v=roi(world,bounds,s,None,l);env=Environment(v,cfg)
        for y in range(max(lo+3,h-2),min(hi-3,h+3)):
            for xx,zz in itertools.product(range(x-1,x+2),range(z-1,z+2)):
                if not s[xx,y,zz]:continue
                k=tuple(i+b[a]//4 for a,i in enumerate((xx,y,zz)))
                f=env.sample(k);material,reason=select(f,"Rock",cfg["rules"])
                if reason.startswith("unresolved:"):continue
                need(int(m[xx,y,zz])==CODES[material],"Full material field parity "+str(k));checks+=1
    need(checks>0,"No scalar field comparisons")
    return checks

def ecology(world,s,m,l,p,top,reserves):
    cfg=read(DOC/"l1/ecology-profile.json");idx=build_index(ROOT,cfg["project"]);b=world.bounds
    windows=[]
    # Bounded, disjoint windows sampled across all horizontal sectors; these
    # are placement candidates, not authorization or exhaustive surface coverage.
    for x,z in itertools.product(range(16,s.shape[0],32),range(16,s.shape[2],32)):
        h=int(top[x,z]);lo=max(0,h-7);hi=min(s.shape[1],h+9)
        if h<0 or hi-lo<8:continue
        windows.append([b[0]+(x-8)*4,b[1]+lo*4,b[2]+(z-8)*4,b[0]+(x+8)*4,b[1]+hi*4,b[2]+(z+8)*4])
    for row in read(DOC/"l1/water-search.json")["regions"]:windows.append(row["bounds"])
    plans=[];placements=[];rejected=[]
    for bounds in windows:
        if any(overlaps(bounds,q["bounds"]) for q in plans):continue
        v=roi(world,bounds,s,m,l)
        local=copy.deepcopy(p)
        ix,iy,iz=sl(bounds,b)
        # Light is known from the actual column above; never label an occluded
        # local sky plane as open. Existing scalar field handles unknown light.
        if not np.any(s[ix,iy.stop:,iz]>=128):local["skyPlaneStuds"]=bounds[4]
        c=copy.deepcopy(cfg);c["reservedBounds"]=[r for r in reserves if overlaps(r,bounds)]
        try:
            report=ecology_plan(v,local,c,idx)
        except ValueError as exc:
            rejected.append({"bounds":bounds,"reason":str(exc)});continue
        plans.append(report);placements.extend(report["placements"])
    need(len({q["id"] for q in placements})==len(placements),"Duplicate placement")
    return {"assetIndexDigest":idx["indexDigest"],"windowsConsidered":len(windows),"windowsPlanned":len(plans),"plans":plans,"placements":len(placements),"countsBySurface":dict(Counter(q["surface"] for q in placements)),"assetCounts":dict(Counter(q["asset"]["name"] for q in placements)),"rejectedWindows":rejected,"fullSurfaceCoverage":False,"assetImportAuthorized":False,"assetsEmbedded":False}

def pack(world,s,m,l):
    rows=[];groups=[];batch=[];size=0
    for x,y,z in itertools.product(*(range(0,n,N) for n in s.shape)):
        a=tuple(slice(v,v+N) for v in (x,y,z));vs,vm,vl=s[a],m[a],l[a]
        origin=[world.bounds[i]+v*4 for i,v in enumerate((x,y,z))]
        row={"origin":origin,"solidSha256":sha(vs),"materialSha256":sha(vm),"liquidSha256":sha(vl)};rows.append(row)
        if not vs.any() and not vl.any():continue
        base=(vs>0).astype(np.uint8)
        if np.all(vs==255) and np.array_equal(vm,base) and not vl.any():data={"origin":origin,"kind":"solid"}
        else:
            data={"origin":origin,"kind":"mixed","runs":encode(vs)}
            if not np.array_equal(vm,base):data["materialRuns"]=encode(vm)
            if vl.any():data["liquidRuns"]=encode(vl)
            for k,arr in (("runs",vs),("materialRuns",vm),("liquidRuns",vl)):
                if k in data:need(decode_runs(data[k])==arr.tobytes(),"Environment RLE restore")
        n=len(canonical(data))+1;need(n<120000,"Environment tile exceeds module budget")
        if batch and size+n>120000:groups.append(batch);batch=[];size=0
        batch.append(data);size+=n
    if batch:groups.append(batch)
    return rows,groups

def generate(base,out):
    world,p,_,surfaces,_=source();receipt=read(base/"receipt.json")
    need(receipt["receiptDigest"]==digest({k:v for k,v in receipt.items() if k!="receiptDigest"}),"Invalid R10 receipt")
    need(receipt["worldDigest"]==world.world_digest==APPROVED_WORLD and receipt["coverage"]==1 and receipt["restoredAllTiles"],"Wrong R10 world")
    with np.load(base/"occupancy.npz",allow_pickle=False) as a:s=a["solid"]
    need(s.dtype==np.uint8 and s.size==50331648 and sha(s)==receipt["fullVolumeSha256"]==APPROVED_SOLID,"Changed approved R10 volume")
    out.mkdir(parents=True,exist_ok=False);reserves=protect(world,p,surfaces)
    l,water,water_rejected,lake_diagnostics,lake_delta=hydrology(world,s,reserves)
    need(restore_baseline(world,s,lake_delta),"R11 inverse did not reproduce exact R10 volume")
    route=route_proof(world,p,surfaces,s)
    write(out/"lake-diagnostics.json",lake_diagnostics)
    if lake_delta:write(out/"lake-sculpt-patch.json",lake_delta)
    need(not np.any((s>0)&(l>0)),"Solid/liquid overlap")
    wet=np.argwhere(l>0)
    for x,y,z in wet:
        need(y>0 and (s[x,y-1,z]==255 or l[x,y-1,z]==255),"Unsupported water")
    fields=read(DOC/"l1/material-fields.json");fields["skyPlaneStuds"]=world.bounds[4]
    m,top=paint(world,s,l,fields);checks=parity(world,s,m,l,fields,top)
    plants=ecology(world,s,m,l,fields,top,reserves)
    rows,groups=pack(world,s,m,l)
    need(len(rows)==1536 and restore_baseline(world,s,lake_delta),"Unexpected geometry change outside reviewed R11 delta")
    np.savez_compressed(out/"environment.npz",solid=s,material=m,liquid=l)
    with np.load(out/"environment.npz",allow_pickle=False) as a:
        for row in rows:
            b=row["origin"]+[x+SIDE for x in row["origin"]];q=sl(b,world.bounds)
            for channel in ("solid","material","liquid"):need(sha(a[channel][q])==row[channel+"Sha256"],"Restored channel tile")
    write(out/"tiles.json",rows);write(out/"hydrology.json",water);write(out/"ecology.json",plants)
    colors=np.array([COLORS.get(v,AIR) for v in MATERIALS],dtype=np.uint8)
    palette=np.take_along_axis(m,np.maximum(top,0)[:,None,:],axis=1)[:,0,:]
    image=colors[palette];image[l.any(axis=1)]=WATER
    Image.fromarray(image.transpose(1,0,2)).save(out/"surface-materials.png")
    candidate=build_candidate(out,p,groups,prefix="l1-full-environment",extra_meta={"palette":list(MATERIALS)})
    features=[f for q in water for f in q["features"]]
    counts={MATERIALS[i]:int(n) for i,n in enumerate(np.bincount(m.ravel(),minlength=len(MATERIALS))) if n}
    result={"schemaVersion":1,"r10Receipt":receipt["receiptDigest"],"worldDigest":world.world_digest,"solidSha256":sha(s),"materialSha256":sha(m),"liquidSha256":sha(l),"knownCells":int(s.size),"unknownCells":0,"tileCount":len(rows),"restoredAllChannels":True,"solidPreserved":sha(s)==APPROVED_SOLID,"solidPreservedOutsideLake":True,"approvedBaselineRestored":True,"approvedBaselineSolidSha256":APPROVED_SOLID,"lakeSculpt":{k:v for k,v in lake_delta.items() if k!="patch"} if lake_delta else None,"route":route,"materials":counts,"scalarMaterialChecks":checks,"materialBoundaryPolicy":"retain Rock where neighbor context is unknown","wetCells":len(wet),"unsupportedLiquidCells":0,"solidIntersectionCount":0,"rivers":sum(f["kind"]=="river" for f in features),"containedLakes":sum(f["kind"]=="lake" for f in features),"waterfallDescriptors":sum(len(f.get("waterfalls",[])) for f in features),"waterRejected":water_rejected,"lakeAttempts":lake_diagnostics["attempts"],"lakeDiagnostics":lake_diagnostics,"ecology":{k:v for k,v in plants.items() if k!="plans"},"candidate":candidate,"engineVerified":False,"clientVerified":False,"waterfallRendered":False,"remoteMutationAuthorized":False}
    write(out/"receipt.json",{**result,"receiptDigest":digest(result)})
    print("T1_R11_ENVIRONMENT_CANDIDATE",json.dumps(result,sort_keys=True),flush=True)
def self_test():
    from types import SimpleNamespace
    from unittest.mock import patch as mock_patch
    # Flat-bottom depression: a strict local-minimum test would miss its
    # plateau, whereas priority-flood finds the enclosing spill height.
    top=np.full((9,9),8,dtype=np.int32);top[3:6,3:6]=4
    need(np.all(spill_field(top)[3:6,3:6]==8),"Flat basin screening")
    top[4,:4]=4
    need(spill_field(top)[4,4]==4,"Open drainage channel classified as lake")
    w=SimpleNamespace(id="test-lake",bounds=[0,0,0,256,64,256])
    solid=np.zeros((64,16,64),dtype=np.uint8);solid[:,:9,:]=255
    original=solid.copy();liquid=np.zeros_like(solid)
    result,delta=authored_lake(w,solid,liquid,[w.bounds])
    need(result is None and delta is None and np.array_equal(solid,original),"Protected terrain mutated")
    result,delta=authored_lake(w,solid,liquid,[])
    need(result is not None and delta is not None,"Sculpt regression")
    wet,proof=result
    need(len(wet)>=16 and proof["unsupportedLiquidCells"]==0 and proof["solidIntersectionCount"]==0,"Lake containment regression")
    need(np.count_nonzero(original!=solid)==delta["changedSolidCells"],"Unexpected external sculpt")
    with mock_patch(__name__+".APPROVED_SOLID",sha(original)):
        need(restore_baseline(w,solid,delta),"Baseline rollback regression")
        tampered=solid.copy();tampered[0,0,0]=0
        need(not restore_baseline(w,tampered,delta),"Untracked edit escaped baseline proof")
    # Open a channel from a wet seed to the boundary below lake level.
    # This must still fail in the unchanged shared 3D solver.
    k=next(iter(wet));b=delta["bounds"];q=sl(b,w.bounds)
    breached=solid.copy()
    breached[b[0]//4:k[0]+1,k[1],k[2]]=0
    try:
        solve(roi(w,b,breached),lake_plan(w,k,delta["waterLevelStuds"]//4,"leak-regression"))
    except ValueError:
        pass
    else:
        raise ValueError("Leaking basin accepted")
    print("R11_LAKE_REGRESSION_PASS",flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--base",type=Path);parser.add_argument("--out",type=Path);parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:self_test()
    else:
        parser.error("--base and --out required") if not args.base or not args.out else generate(args.base,args.out)
