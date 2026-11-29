"""T1-R10: materialize every cell of the existing L1 field, not ROI excerpts.
Vectorized evaluator implements the existing Spatial Core SDF/noise and R08 2x subvoxel contract.
No cloud mutation. Produce a distinct native-Terrain session candidate for later release.
"""
from __future__ import annotations
import argparse, hashlib, itertools, json, math, shutil, subprocess, tempfile, time
from pathlib import Path
import numpy as np
from PIL import Image
from l1_detail_evidence import source as detail_source
from l1_macro_evidence import DOC, ROOT
from spatial_core import World, canonical, digest, need, overlaps, shape_sdf, lattice
from terrain_compiler import compile_chunk, decode
from l1_certification import name, script_source
import xml.etree.ElementTree as ET

PLAN=DOC/"l1/full-geography-plan.json"
SIDE=128; N=SIDE//4
def read(p):return json.loads(Path(p).read_text())
def write(p,v):Path(p).write_bytes(canonical(v)+b"\n")
def source():
    base,_,profile,_=detail_source();p=read(PLAN)
    need(p["bounds"]==list(base.bounds) and p["tileStuds"]==SIDE and p["material"]==profile["defaultMaterial"]=="Rock","Plan contract")
    f=list(base.ordered); additions=[]
    def add(id,shape,op="union",noise=None):
        row={"id":id,"node":"l1","order":600+len(additions),"op":op,"shape":shape}
        if noise:row["noise"]=noise
        additions.append(row)
    for i,h in enumerate(p["surfaceHills"]):
        add("full-surface-hill-"+str(i),{"kind":"ellipsoid",**h},noise={"amplitude":5,"wavelength":96,"seedOffset":800+i})
    for cave in p["caverns"]:
        for i,(a,b) in enumerate(zip(cave["points"],cave["points"][1:])):
            add(cave["id"]+"-"+str(i),{"kind":"capsule","a":a,"b":b,"radius":cave["radius"]},"subtract")
    route=p["route"];points=route["points"];w=route["halfWidth"];h=route["landingHalfWidth"];clear=route["clearance"]
    surfaces=[]
    for i,(x,y,z) in enumerate(points):
        surfaces.append(("landing-"+str(i),[x-h,y-20,z-h,x+h,y,z+h],None,y,y))
    for i,(a,b) in enumerate(zip(points,points[1:])):
        axis=0 if a[0]!=b[0] else 2
        need(a[2-axis]==b[2-axis],"Non-axis route")
        lo,hi=sorted((a,b),key=lambda q:q[axis])
        start=lo[axis]+h;end=hi[axis]-h
        need(end>start and abs(hi[1]-lo[1])/(end-start)<=route["maxGrade"],"Route grade")
        other=2-axis
        bounds=[0,min(lo[1],hi[1])-20,0,0,max(lo[1],hi[1]),0]
        bounds[axis]=start;bounds[axis+3]=end
        bounds[other]=lo[other]-w;bounds[other+3]=lo[other]+w
        surfaces.append(("leg-"+str(i),bounds,"x" if axis==0 else "z",lo[1],hi[1]))
    # Clearance and support have the same exact footprint; shared faces meet at landings.
    # Cut all passages before restoring their shaped solid floors.
    for id,b,axis,y0,y1 in surfaces:
        cb=list(b);cb[4]+=clear
        shape={"kind":"box","bounds":cb} if axis is None else {"kind":"ramp","bounds":cb,"axis":axis,"lowTop":y0+clear,"highTop":y1+clear}
        add("full-clear-"+id,shape,"subtract")
    for id,b,axis,y0,y1 in surfaces:
        shape={"kind":"box","bounds":b} if axis is None else {"kind":"ramp","bounds":b,"axis":axis,"lowTop":y0,"highTop":y1}
        add("full-route-"+id,shape)
    world=World({**base.spec,"features":f+additions})
    return world,p,profile,surfaces,base.world_digest

def box(p,b):
    q=[np.maximum(b[i]-p[i],p[i]-b[i+3]) for i in range(3)]
    return np.sqrt(sum(np.maximum(0,x)**2 for x in q))+np.minimum(0,np.maximum(np.maximum(q[0],q[1]),q[2]))
def sdf(s,p):
    k=s["kind"]
    if k=="box":return box(p,s["bounds"])
    if k=="sphere":return np.sqrt(sum((p[i]-s["center"][i])**2 for i in range(3)))-s["radius"]
    if k=="ellipsoid":
        c=s["center"];r=s["radii"];v=(np.sqrt(sum(((p[i]-c[i])/r[i])**2 for i in range(3)))-1)*min(r)
        return np.maximum(v,box(p,[c[i]-r[i] for i in range(3)]+[c[i]+r[i] for i in range(3)]))
    if k=="tapered_column":
        x,z=s["centerXZ"];lo=s["minY"];hi=s["maxY"]
        t=np.clip((p[1]-lo)/(hi-lo),0,1);r=s["bottomRadius"]+(s["topRadius"]-s["bottomRadius"])*t
        v=np.maximum(np.maximum(np.hypot(p[0]-x,p[2]-z)-r,lo-p[1]),p[1]-hi)
        rad=max(s["bottomRadius"],s["topRadius"])
        return np.maximum(v,box(p,[x-rad,lo,z-rad,x+rad,hi,z+rad]))
    if k=="ramp":
        b=s["bounds"];a=0 if s["axis"]=="x" else 2;t=np.clip((p[a]-b[a])/(b[a+3]-b[a]),0,1)
        return np.maximum(box(p,b),p[1]-(s["lowTop"]+(s["highTop"]-s["lowTop"])*t))
    need(k=="capsule","Unsupported primitive")
    a,b=s["a"],s["b"];ab=[b[i]-a[i] for i in range(3)];ap=[p[i]-a[i] for i in range(3)]
    t=np.clip(sum(ap[i]*ab[i] for i in range(3))/sum(x*x for x in ab),0,1)
    return np.sqrt(sum((ap[i]-t*ab[i])**2 for i in range(3)))-s["radius"]

def noise(seed,p,w):
    q=[x/w for x in p];ix=[np.floor(x).astype(np.int64) for x in q]
    t=[q[i]-ix[i] for i in range(3)];t=[x*x*x*(x*(x*6-15)+10) for x in t]
    lo=[int(x.min()) for x in ix];hi=[int(x.max())+2 for x in ix]
    grid=np.empty(tuple(hi[i]-lo[i] for i in range(3)),dtype=np.float64)
    for key in np.ndindex(grid.shape):grid[key]=lattice(seed,*(key[i]+lo[i] for i in range(3)))
    result=0.
    for a,b,c in itertools.product((0,1),repeat=3):
        result=result+grid[ix[0]-lo[0]+a,ix[1]-lo[1]+b,ix[2]-lo[2]+c]*(t[0] if a else 1-t[0])*(t[1] if b else 1-t[1])*(t[2] if c else 1-t[2])
    return result

def occupancy(world,b):
    dims=tuple((b[i+3]-b[i])//4 for i in range(3))
    fs=[f for f in world.ordered if overlaps(world.influence[f["id"]],b)]
    if not fs:return np.zeros(dims,dtype=np.uint8)
    if len(fs)==1 and fs[0]["id"]=="continental-mass":
        if b[4]<=0:return np.full(dims,255,dtype=np.uint8)
        if b[1]>=0:return np.zeros(dims,dtype=np.uint8)
    p=[np.arange(b[i]+1,b[i+3],2,dtype=np.float64).reshape(tuple(-1 if j==i else 1 for j in range(3))) for i in range(3)]
    d=world.band
    for f in fs:
        v=sdf(f["shape"],p);n=f.get("noise")
        if n and n["amplitude"]:v=v+n["amplitude"]*noise(world.seed+n["seedOffset"],p,n["wavelength"])
        v=np.clip(v,-world.band,world.band)
        d=np.minimum(d,v) if f["op"]=="union" else np.maximum(d,-v)
    solid=np.maximum(d,box(p,world.bounds))<0
    count=solid.reshape(dims[0],2,dims[1],2,dims[2],2).sum(axis=(1,3,5))
    return ((count*255+4)//8).astype(np.uint8)

def encode(v):
    flat=v.ravel();cuts=np.r_[0,np.flatnonzero(flat[1:]!=flat[:-1])+1,len(flat)]
    return "".join(f"{int(b-a):04x}{int(flat[a]):02x}" for a,b in zip(cuts[:-1],cuts[1:]))
def decode_runs(text):
    need(len(text)%6==0,"RLE width")
    out=bytearray()
    for i in range(0,len(text),6):
        count=int(text[i:i+4],16);value=int(text[i+4:i+6],16)
        need(count>0 and len(out)+count<=N**3,"RLE length")
        out.extend(bytes([value])*count)
    need(len(out)==N**3,"RLE cell count")
    return bytes(out)

def parity(world,profile):
    # compare actual R08 core packets against vectorized implementation at both
    # ordinary and modified/noisy features, including mixed chunks and world edges.
    keys=[(0,-1,-12),(0,-4,-2),(0,-6,2),(5,-8,3),(5,-10,-4),(-2,-13,-4),(-32,-1,-32),(-14,0,-24),(9,-10,-3)]
    for k in keys:
        b=world.chunk_bounds(k);v=occupancy(world,b)
        raw=np.frombuffer(decode(compile_chunk(world,k,profile)),dtype=np.uint8).reshape(-1,3)
        need(np.array_equal(raw[:,1],v.ravel()),"Scalar R08 parity: "+str(k))
        need(np.all(raw[:,2]==0) and np.all(raw[:,0]==(v.ravel()>0)),"Rock/dry channel parity")
    return len(keys)

def route_proof(world,p,surfaces,volume):
    b=world.bounds;count=0;voxel_count=0
    for id,r,axis,y0,y1 in surfaces:
        a=0 if axis=="x" else 2
        if axis is None:
            samples=[((r[0]+r[3])/2,y0,(r[2]+r[5])/2)]
        else:
            other=2-a;samples=[]
            for pos in np.arange(r[a]+1,r[a+3],4):
                y=y0+(y1-y0)*(pos-r[a])/(r[a+3]-r[a])
                for lateral in (-4,0,4):
                    xyz=[0,y,0];xyz[a]=float(pos);xyz[other]=(r[other]+r[other+3])/2+lateral
                    samples.append(xyz)
        for x,y,z in samples:
            need(world.density((x,y-2,z))<0 and all(world.density((x,y+h,z))>0 for h in (2,5,8)),"Route support/headroom "+str((id,x,y,z)))
            ix=int((x-b[0])//4);iz=int((z-b[2])//4);iy=int((y-b[1])//4)
            need(np.any(volume[ix,max(0,iy-2):iy+1,iz]>=128),"Voxel floor "+str((id,x,y,z)))
            need(np.all(volume[ix,iy+2:iy+3,iz]<128),"Voxel headroom")
            count+=1;voxel_count+=1
    return {"fieldSamples":count,"voxelSamples":voxel_count,"segments":len(p["route"]["points"])-1,"physicalTraversalVerified":False}

def build_candidate(out,p,groups,*,prefix="l1-full-geography",extra_meta=None,native_rows=None):
    project=ROOT/"games/maps/light-in-the-abyss/game/places/main"
    with tempfile.TemporaryDirectory(prefix="full-l1-",dir=project.parent) as temp:
        dest=Path(temp);shutil.copytree(project,dest,dirs_exist_ok=True)
        src=dest/"src/ServerScriptService";data=src/"L1GeometryData";data.mkdir()
        for i,group in enumerate(groups):
            content=canonical(group).decode("ascii");need(len(content)<180000 and "]=]" not in content,"Module size")
            (data/f"Tile{i:04d}.luau").write_text("return [=["+content+"]=]\n")
        meta={"schemaVersion":1,"bounds":p["bounds"],"tileStuds":SIDE,"spawn":p["spawn"],"groups":len(groups),"tiles":sum(len(g) for g in groups)}
        meta.update(extra_meta or {})
        if native_rows is not None:
            from l1_native_ecology import embed
            native_meta,native_contacts,native_expected=embed(dest,data,native_rows)
            meta["nativeEcology"]=native_meta
        (data/"Manifest.luau").write_text("return [=["+canonical(meta).decode("ascii")+"]=]\n")
        module=(Path(__file__).parent/"l1_full_runtime.luau").read_text();(src/"L1FullGeometry.luau").write_text(module)
        boot=src/"Boot.server.luau";old=boot.read_text();hook='require(script.Parent:WaitForChild("ExplorationLab")).start()'
        need(old.count(hook)==1,"Boot hook");boot.write_text(old.replace(hook,'require(script.Parent:WaitForChild("L1FullGeometry")).start()'))
        (dest/"src/Workspace/ExplorationLab.model.json").unlink()
        config=read(dest/"default.project.json");config["tree"]["Workspace"]["$properties"]["FallenPartsDestroyHeight"]=-560
        if native_rows is not None:
            need("ServerStorage" not in config["tree"],"Existing ServerStorage must be reconciled")
            config["tree"]["ServerStorage"]={"$className":"ServerStorage","$path":"src/ServerStorage"}
        write(dest/"default.project.json",config)
        for file in [boot,src/"L1FullGeometry.luau",*data.glob("*.luau")]:
            subprocess.run(["luau-compile","--null",str(file)],check=True)
        for suffix in ("rbxlx","rbxl"):
            subprocess.run(["rojo","build",str(dest/"default.project.json"),"-o",str((out/(prefix+"."+suffix)).resolve())],check=True)
    root=ET.parse(out/(prefix+".rbxlx")).getroot()
    need(not any(name(i)=="ExplorationLab" and i.get("class")=="Model" for i in root.iter("Item")),"Lab leaked")
    embedded=[]; embedded_meta=None; embedded_runtime=None
    for i in root.iter("Item"):
        n=name(i)
        if n=="Manifest" and i.get("class")=="ModuleScript":
            raw=script_source(i).text or ""
            if raw.startswith("return [=[") and "]=]" in raw:
                candidate_meta=json.loads(raw.split("[=[",1)[1].split("]=]",1)[0])
                if "tileStuds" in candidate_meta:embedded_meta=candidate_meta
        if n=="L1FullGeometry" and i.get("class")=="ModuleScript":
            embedded_runtime=script_source(i).text
        if n and n.startswith("Tile") and len(n)==8 and n[4:].isdigit():
            embedded.append((n,json.loads(script_source(i).text.split("[=[",1)[1].split("]=]",1)[0])))
    need([v for _,v in sorted(embedded)]==groups,"Embedded tile data mismatch")
    need(embedded_meta==meta and embedded_runtime is not None,"Embedded runtime or manifest mismatch")
    if extra_meta and extra_meta.get("waterfalls"):
        need("presentWaterfalls(meta.waterfalls)" in embedded_runtime and 'Instance.new("Beam")' in embedded_runtime,"Waterfall presentation not embedded")
    need((out/(prefix+".rbxl")).read_bytes().startswith(b"<roblox!"),"Binary signature")
    result={ext:{"bytes":(out/(prefix+"."+ext)).stat().st_size,"sha256":hashlib.sha256((out/(prefix+"."+ext)).read_bytes()).hexdigest()} for ext in ("rbxl","rbxlx")}
    scripts={}
    wanted={"CharacterController","RuntimeService","MotionClient","MotionServer","CameraFeedback","CharacterControls","ExplorationClient"}
    for item in root.iter("Item"):
        n=name(item)
        if n in wanted and item.get("class") in ("ModuleScript","LocalScript","Script"):
            need(n not in scripts,"Duplicate active character script: "+n)
            scripts[n]=script_source(item).text
    need(set(scripts)==wanted,"Character integration missing compiled scripts")
    ctl,client,runtime=scripts["CharacterController"],scripts["MotionClient"],scripts["RuntimeService"]
    need("CreateHumanoidModelFromDescriptionAsync(d,Enum.HumanoidRigType.R15)" in ctl
         and "FixedBlockyRig" not in ctl and "Rig.applyPalette" not in ctl
         and "LoadCharacterAsync()" in ctl and "Runtime.finishSpawn" in ctl,"Native R15 compiled lifecycle")
    need("animate.Disabled" not in client and "m.Transform=" not in client and "Core.twoBone" not in client
         and "Controls.touchLayout" in client and "BindAction(a.name,action,false" in client,"Native controls/animation contract")
    need("configureNativeBody" in runtime and "h.HipHeight+root.Size.Y/2" in runtime
         and "CFrame.lookAt(pos,pos+Vector3.new(0,0,-1))" in runtime,"Compiled native spawn")
    need("AbyssLandingCamera" in scripts["CameraFeedback"] and "CameraType.Custom" in scripts["CameraFeedback"],"Native camera feedback")
    need(not any(name(i)=="StarterCharacter" and i.get("class")=="Model" for i in root.iter("Item")),"Authored character model leaked")
    result["nativeCharacter"]={"factory":"roblox_native_r15","compiledSourceVerified":True,
                              "customBodyEmbedded":False,"defaultAnimatePreserved":True,
                              "nativeMoveSwimCameraPreserved":True,"safeAreaLayoutSourceVerified":True,
                              "nativeSpawnSourceVerified":True,"engineVerified":False,"clientVerified":False}

    if native_rows is not None:
        from l1_native_ecology import verify
        need("pcall(activateNativeEcology,meta.nativeEcology,p)" in embedded_runtime,"Native ecology runtime missing")
        result["nativeEcology"]=verify(root,native_meta,native_contacts,native_expected)
    return result

def generate(out):
    start=time.monotonic();world,p,profile,surfaces,base=source()
    checks=parity(world,profile);out.mkdir(parents=True,exist_ok=False)
    b=world.bounds;shape=tuple((b[i+3]-b[i])//4 for i in range(3));volume=np.zeros(shape,dtype=np.uint8)
    rows=[];groups=[];batch=[];size=0;counts={"air":0,"solid":0,"mixed":0}
    for x,y,z in itertools.product(*(range(b[i],b[i+3],SIDE) for i in range(3))):
        bounds=[x,y,z,x+SIDE,y+SIDE,z+SIDE];v=occupancy(world,bounds);raw=v.tobytes()
        ix,iy,iz=((q-b[i])//4 for i,q in enumerate((x,y,z)))
        volume[ix:ix+N,iy:iy+N,iz:iz+N]=v
        kind="air" if not v.any() else "solid" if np.all(v==255) else "mixed";counts[kind]+=1
        row={"origin":[x,y,z],"kind":kind,"sha256":hashlib.sha256(raw).hexdigest()};rows.append(row)
        if kind=="air":continue
        data={"origin":[x,y,z],"kind":kind}
        if kind=="mixed":
            data["runs"]=encode(v);need(decode_runs(data["runs"])==raw,"RLE roundtrip")
        n=len(canonical(data))+1
        need(n<170000,"Tile exceeds module budget")
        if batch and size+n>120000:groups.append(batch);batch=[];size=0
        batch.append(data);size+=n
    if batch:groups.append(batch)
    need(len(rows)*N**3==math.prod(shape)==50331648,"Full volume coverage")
    need(len({tuple(r["origin"]) for r in rows})==len(rows),"Duplicate tile")
    proof=route_proof(world,p,surfaces,volume)
    # Full envelope, not arbitrary sample count; validate bottom reservation and
    # the four continental directions with the compiled native-grid values.
    def cell(x,y,z):return int(volume[tuple(int((q-b[i])//4) for i,q in enumerate((x,y,z)))])
    need(all(cell(x,-8,z)>=128 for x,z in ((500,0),(-500,0),(0,500),(0,-500))),"Missing continent")
    need(all(cell(x,-510,z)==0 for x,z in itertools.product(range(-64,65,8),repeat=2) if x*x+z*z<=64**2),"Lower interface obstructed")
    need(cell(0,-2,-480)>=128 and cell(0,6,-480)==0,"Spawn ground")
    for cave in p["caverns"]:
        for a in cave["points"][1:-1]:
            need(cell(*a)<128,"Cave blocked")
    np.savez_compressed(out/"occupancy.npz",solid=volume)
    # Independent decode of the persisted full volume and every manifest tile.
    with np.load(out/"occupancy.npz",allow_pickle=False) as archive:
        restored=archive["solid"];need(restored.shape==shape,"Restored dimensions")
        for row in rows:
            ix,iy,iz=((q-b[i])//4 for i,q in enumerate(row["origin"]))
            need(hashlib.sha256(restored[ix:ix+N,iy:iy+N,iz:iz+N].tobytes()).hexdigest()==row["sha256"],"Restore tile hash")
    write(out/"tiles.json",rows);write(out/"world.json",world.spec)
    mask=volume>=128
    top=np.where(mask.any(axis=1),shape[1]-1-mask[:,::-1,:].argmax(axis=1),0)
    Image.fromarray((top.T*255//(shape[1]-1)).astype(np.uint8)).save(out/"surface-height.png")
    Image.fromarray(np.flipud(volume[shape[0]//2,:,:])).save(out/"north-south-section.png")
    Image.fromarray(np.flipud(volume[:,:,shape[2]//2].T)).save(out/"east-west-section.png")
    del mask,top,restored
    artifacts=build_candidate(out,p,groups)
    receipt={"schemaVersion":1,"baseWorldDigest":base,"worldDigest":world.world_digest,"planDigest":digest(p),"sourceCommit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),"bounds":b,"voxelStuds":4,"tileStuds":SIDE,"tileCount":len(rows),"knownCells":math.prod(shape),"unknownCells":0,"coverage":1.0,"tileKinds":counts,"solidCells":int(np.count_nonzero(volume)),"fullSolidCells":int(np.count_nonzero(volume==255)),"airCells":int(np.count_nonzero(volume==0)),"liquidCells":0,"scalarParityChunks":checks,"route":proof,"tileIndexDigest":digest(rows),"fullVolumeSha256":hashlib.sha256(volume.tobytes()).hexdigest(),"restoredAllTiles":True,"candidate":artifacts,"lowerInterfaceConnected":False,"engineVerified":False,"runtimeTerrainVerified":False,"clientVerified":False,"remoteMutationAuthorized":False,"seconds":round(time.monotonic()-start,3)}
    write(out/"receipt.json",{**receipt,"receiptDigest":digest(receipt)})
    print("T1_R10_FULL_GEOGRAPHY_PASS",json.dumps(receipt,sort_keys=True),flush=True)
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,required=True);args=parser.parse_args();generate(args.out)
