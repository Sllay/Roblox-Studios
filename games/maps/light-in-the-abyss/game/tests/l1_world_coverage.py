"""Exact, sharded dry-world coverage of the R15 field, not Roblox publication.
Uniform cores are represented by a proven constant native cell; uncertain
cores use the existing R08 sampled packet compiler. No dense world array.
"""
from __future__ import annotations
import argparse,gzip,hashlib,itertools,json,math,resource,shutil,time
from collections import Counter
from pathlib import Path
import numpy as np
from l1_level_design import PLAN,audit,polar
from l1_regional_sculpt import Field,SIDE,bbox,write
from terrain_compiler import CODES,decode,make_packet,compare
from spatial_core import canonical,digest,need,radial_profile_radius,contains
from l1_bridge_structures import FIELD
from l1_materialization_plan import geometry_digest

SHARDS=16
STEP=4
N=SIDE//STEP
CELLS=N**3
EPS=1e-6
CONSTANT={"air":bytes((0,0,0))*CELLS,"solid":bytes((CODES["Rock"],255,0))*CELLS}
CONSTANT_SHA={k:hashlib.sha256(v).hexdigest() for k,v in CONSTANT.items()}
def sha_file(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda:f.read(1<<20),b""):h.update(block)
    return h.hexdigest()
def grid(p):
    b=p["bounds"]
    need(all(x%SIDE==0 for x in b),"World not aligned")
    return tuple(range(b[i]//SIDE,b[i+3]//SIDE) for i in range(3))
def keys_for(p,index):
    x,y,z=grid(p);need(len(x)%SHARDS==0 and 0<=index<SHARDS,"Invalid shard")
    width=len(x)//SHARDS;return x[index*width:(index+1)*width],y,z
def field_source():
    p=json.loads(PLAN.read_text());nodes,routes,_,design=audit(p);f=Field(p,nodes,routes)
    need(f.dep==FIELD,"Unreviewed field change")
    return p,f,design
def interval_columns(p,x,z,ys):
    """Conservative interval enclosure over *all* 2x2x2 native subcenters.
    x/z are enumerated exactly; y ranges over the enclosing subcenter interval.
    Bound each primitive then take CSG max/min. No estimate of physical collision.
    """
    # Every native cell samples offsets 1 and 3: equivalent to a 2-stud lattice.
    X=(x*SIDE+np.arange(1,SIDE,2,dtype=float))[None,:,None]
    Z=(z*SIDE+np.arange(1,SIDE,2,dtype=float))[None,None,:]
    yl=(np.array(list(ys),float)*SIDE+1)[:,None,None]
    yh=yl+SIDE-2
    d0=np.clip(-yh,0,p["depth"]);d1=np.clip(-yl,0,p["depth"])
    a=np.arctan2(X,-Z);r=np.hypot(X,Z);v=p["wallVariation"]
    f0,f1,f2,f3=v["depthWarpFade"]
    # The warped profile coordinate is monotone in d at fixed azimuth.
    # Positive shelf widths and positive normalization preserve that property.
    need(v["depthWarpStuds"]<min(f1-f0,f3-f2) and
         v["terraceWidthVariation"]["primary"]+v["terraceWidthVariation"]["secondary"]<1,
         "Monotonic radial interval proof assumptions")
    need(all(a["r"]>b["r"] for a,b in zip(p["profile"],p["profile"][1:])),"Profile not strictly decreasing")
    # Harmonic residual is Lipschitz in depth, even though it is not monotone.
    lip=v["amplitude"]*(abs(v["weights"][0]*v["phasePerDepth"])+
        v["amplitudeDepthFade"]*sum(abs(w) for w in v["weights"])/p["depth"])
    e=lip*(d1-d0)
    rlo=radial_profile_radius(p["profile"],v,p["depth"],d1,a,array=np)-e
    rhi=radial_profile_radius(p["profile"],v,p["depth"],d0,a,array=np)+e
    top=12+8*np.sin(X/287)*np.cos(Z/211)+4*np.sin((X+Z)/107)
    # rough() is a sum with amplitude 7+4+2. Bound by 13 everywhere.
    lo=np.maximum(rlo-r-13,yl-top);hi=np.maximum(rhi-r+13,yh-top)
    for i in p["pillars"]:
        cx,ty,cz=polar(i["radius"],i["topDepth"],math.radians(i["angle"]))
        def rad(y):
            t=np.clip((ty-y)/(i["baseDepth"]-i["topDepth"]),0,1)
            return i["topRadius"]+(i["baseRadius"]-i["topRadius"])*t
        need(i["baseRadius"]>=i["topRadius"]>0,"Pillar taper bound")
        dx=X-cx;dz=Z-cz;rho=np.hypot(dx,dz)
        cap=ty+5*np.sin(dx/47)*np.cos(dz/39)
        pl=np.maximum(np.maximum(rho-rad(yl)*1.09-7.8,yl-cap),-i["baseDepth"]-yh)
        ph=np.maximum(np.maximum(rho-rad(yh)*.91+7.8,yh-cap),-i["baseDepth"]-yl)
        lo=np.minimum(lo,pl);hi=np.minimum(hi,ph)
    for i in p["islands"]:
        cx,ty,cz=polar(i["radius"],i["topDepth"],math.radians(i["angle"]))
        rx,ry,rz=i["radii"];cy=ty-.62*ry;dx=X-cx;dz=Z-cz
        dylo=np.maximum(np.maximum(yl-cy,cy-yh),0)/ry
        dyhi=np.maximum(np.abs(yl-cy),np.abs(yh-cy))/ry
        horizontal=(dx/rx)**2+(dz/rz)**2
        cap=ty+5*np.sin(dx/33)*np.cos(dz/43)
        il=np.maximum((np.sqrt(horizontal+dylo**2)-1)*min(rx,ry,rz)-5.85,yl-cap)
        ih=np.maximum((np.sqrt(horizontal+dyhi**2)-1)*min(rx,ry,rz)+5.85,yh-cap)
        lo=np.minimum(lo,il);hi=np.minimum(hi,ih)
    # Field clips to the world; all enumerated subcenters are strictly inside.
    # Clipping can only raise a negative value to another negative value.
    need(np.isfinite(lo).all() and np.isfinite(hi).all() and np.all(lo<=hi+EPS),"Invalid density interval")
    return lo.min(axis=(1,2)),hi.max(axis=(1,2))

def classification(field,x,y,z,lower,upper):
    if lower>EPS:return "air" # subtractive operations cannot create mass
    if upper<-EPS and not field.segments.get((x,y,z)):return "solid"
    return "sampled"
def packet_for_constant(world_id,key,kind,field_digest):
    # Reconstruct through the official packet schema, same dependency as Field.packet.
    b=bbox(key)
    dep=digest({"compilerVersion":1,"fieldDependency":{"field":field_digest,"carved":True},
                "bounds":list(b),"samplesPerAxis":2,"material":"Rock"})
    return make_packet(world_id,b,CONSTANT[kind],dependency=dep)

def audit_uniform(field,key,kind):
    real=field.packet(key);expected=packet_for_constant(field.p["worldId"],key,kind,field.dep)
    need(real==expected,"Uniform interval misclassification at "+str(key))
    return {"key":list(key),"kind":kind,"payloadSha256":real["payloadSha256"],"packetDigest":real["packetDigest"]}

def run_shard(index,out):
    p,field,design=field_source();xs,ys,zs=keys_for(p,index)
    out.mkdir(parents=True,exist_ok=False);start=time.perf_counter()
    rows=[];counts=Counter();samples=[];audit_keys={};seams=[];packed=0
    # Keep only small row metadata plus the current bounded field/packet.
    archive_path=out/"sampled-packets.jsonl.gz"
    with archive_path.open("wb") as handle:
        with gzip.GzipFile(filename="",fileobj=handle,mode="wb",mtime=0,compresslevel=3) as archive:
            for x in xs:
                for z in zs:
                    lower,upper=interval_columns(p,x,z,ys)
                    for i,y in enumerate(ys):
                        k=(x,y,z);kind=classification(field,*k,lower[i],upper[i]);counts[kind]+=1
                        row={"key":list(k),"kind":kind}
                        if kind=="sampled":
                            packet=field.packet(k);packed+=CELLS*3
                            row.update(payloadSha256=packet["payloadSha256"],packetDigest=packet["packetDigest"])
                            archive.write(canonical(packet)+b"\n")
                            other=(x+1,y,z)
                            if len(seams)<2 and x==xs[-1] and contains(p["bounds"],bbox(k,8)) and contains(p["bounds"],bbox(other,8)):
                                cmp=compare(field.packet(k,8),field.packet(other,8))
                                need(cmp["equal"],"Independent cross-shard halo mismatch")
                                seams.append({"a":list(k),"b":list(other),**cmp})
                        else:
                            row["payloadSha256"]=CONSTANT_SHA[kind]
                            margin=float(lower[i] if kind=="air" else -upper[i])
                            row["intervalMargin"]=margin
                            # Most fragile proof (lowest margin) + deterministic
                            # spread of uniform cores, independently exact-compiled.
                            old=audit_keys.get(kind)
                            if old is None or margin<old[0]:audit_keys[kind]=(margin,k)
                            if (x*73856093+y*19349663+z*83492791)%997==0:
                                samples.append(audit_uniform(field,k,kind))
                        rows.append(row)
                print("L1_COVERAGE_COLUMN",json.dumps({"shard":index,"x":x,"counts":dict(counts),
                    "elapsedSeconds":round(time.perf_counter()-start,2)}),flush=True)
    for kind,(_,k) in sorted(audit_keys.items()):samples.append(audit_uniform(field,k,kind))
    need(len(rows)==len(xs)*len(ys)*len(zs) and len({tuple(r["key"]) for r in rows})==len(rows),"Shard ownership")
    # Validate every persisted sampled packet (not merely the index).
    expected=[r for r in rows if r["kind"]=="sampled"]
    actual=0
    with gzip.open(archive_path,"rb") as handle:
        for line in handle:
            need(actual<len(expected),"Unexpected packet")
            packet=json.loads(line);decode(packet);r=expected[actual]
            need(packet["bounds"]==list(bbox(r["key"])) and packet["packetDigest"]==r["packetDigest"] and
                 packet["payloadSha256"]==r["payloadSha256"],"Persisted packet mismatch")
            actual+=1
    need(actual==len(expected),"Missing sampled packet")
    write(out/"index.json",rows)
    report={"schemaVersion":1,"shard":index,"fieldDigest":field.dep,"designDigest":design["designDigest"],
        "regions":len(rows),"knownCells":len(rows)*CELLS,"counts":dict(counts),"uniformExactAudits":samples,
        "seams":seams,"indexDigest":digest(rows),"archiveSha256":sha_file(archive_path),
        "archiveBytes":archive_path.stat().st_size,"sampledUncompressedChannelBytes":packed,
        "archiveVerified":True,"peakRssKiB":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "seconds":round(time.perf_counter()-start,3),"publicationAuthorized":False}
    write(out/"receipt.json",report);print("L1_COVERAGE_SHARD",json.dumps({k:v for k,v in report.items() if k not in ("uniformExactAudits","seams")},sort_keys=True),flush=True)
def aggregate(source,baseline,bridges,out):
    p,field,design=field_source();allrows={};reports=[]
    for i in range(SHARDS):
        folder=source/f"coverage-{i:02d}"
        r=json.loads((folder/"receipt.json").read_text());rows=json.loads((folder/"index.json").read_text())
        need(r["shard"]==i and r["fieldDigest"]==FIELD and r["designDigest"]==design["designDigest"] and
             r["archiveVerified"] and r["indexDigest"]==digest(rows) and
             r["archiveSha256"]==sha_file(folder/"sampled-packets.jsonl.gz"),"Shard receipt mismatch")
        expected=set(itertools.product(*keys_for(p,i)))
        need(len(rows)==len(expected)==r["regions"],"Shard region count")
        for row in rows:
            k=tuple(row["key"]);need(k in expected and k not in allrows,"Overlapping or foreign owner")
            expected.remove(k);allrows[k]=row
            if row["kind"]!="sampled":
                need(row["payloadSha256"]==CONSTANT_SHA[row["kind"]] and row["intervalMargin"]>EPS,"Invalid uniform receipt")
            else:need("packetDigest" in row,"Missing sampled packet digest")
        need(not expected,"Missing owner")
        reports.append(r)
    expected=set(itertools.product(*grid(p)))
    need(set(allrows)==expected,"Incomplete world coverage")
    # Compare every earlier regional/bridge core to the exact coverage index.
    prior=json.loads((baseline/"receipt.json").read_text());br=json.loads((bridges/"receipt.json").read_text())
    need(prior["fieldDigest"]==br["fieldDigest"]==FIELD and br["bridgeCount"]==8 and
         br["blockedWalkingSamples"]==br["deepDeckBodyOverlapSamples"]==0 and br["verifiedBearingColumns"]==48 and
         br["nativeModel"]["geometryReadback"],"Unaccepted bridge baseline")
    refs={}
    for path in sorted((baseline/"packets").glob("region-*.json")):
        packet=json.loads(path.read_text());decode(packet);k=tuple(v//SIDE for v in packet["bounds"][:3])
        refs[k]=packet["payloadSha256"]
    need(len(refs)==48,"Expected previous preview regions")
    br_index=json.loads((bridges/"bridge-region-index.json").read_text())
    need(len(br_index)==br["regionalCoverage"]["regionsCompiled"]==201,"Missing bridge region baseline")
    for row in br_index:
        k=tuple(row["key"]);need(k not in refs or refs[k]==row["payloadSha256"],"Prior baseline disagreement")
        refs[k]=row["payloadSha256"]
    for k,h in refs.items():need(allrows[k]["payloadSha256"]==h,"Reviewed region changed: "+str(k))
    model=bridges/"L1Bridges.rbxmx"
    need(sha_file(model)==br["nativeModel"]["fileSha256"],"Bridge native model digest")
    out.mkdir(parents=True,exist_ok=False)
    rows=[allrows[k] for k in sorted(allrows)]
    counts=Counter(row["kind"] for row in rows)
    # The artifact is a package/index referencing all shard archives and the
    # exact bridge model. It is NOT a Place or a runtime terrain writer.
    with (out/"world-index.json.gz").open("wb") as f:
        with gzip.GzipFile(filename="",fileobj=f,mode="wb",mtime=0) as g:g.write(canonical(rows)+b"\n")
    shutil.copyfile(model,out/model.name)
    manifest={"schemaVersion":1,"worldId":p["worldId"],"fieldDigest":FIELD,"designDigest":design["designDigest"],
        "bounds":p["bounds"],"regionStuds":SIDE,"voxelStuds":STEP,"regions":len(rows),"knownCells":len(rows)*CELLS,
        "unknownCells":0,"coverage":1,"counts":dict(counts),"uniformChannels":{"air":[0,0,0],"solid":[CODES["Rock"],255,0]},
        "regionIndexSha256":sha_file(out/"world-index.json.gz"),"regionIndexDigest":digest(rows),"geometryDigest":geometry_digest(rows),
        "shards":[{"artifact":f"coverage-{r['shard']:02d}","archiveSha256":r["archiveSha256"],
                   "indexDigest":r["indexDigest"],"regions":r["regions"]} for r in reports],
        "bridgeModel":{"path":model.name,"sha256":br["nativeModel"]["fileSha256"],"parts":br["nativeParts"],
                       "sourceReceiptDigest":digest(br),"bridgeCount":8},
        "previousRegionsVerified":len(refs),"uniformExactAudits":sum(len(r["uniformExactAudits"]) for r in reports),
        "independentHaloProofs":sum(len(r["seams"]) for r in reports),
        "maxShardRssKiB":max(r["peakRssKiB"] for r in reports),"maxShardSeconds":max(r["seconds"] for r in reports),
        "totalShardSeconds":sum(r["seconds"] for r in reports),"compressedSampledBytes":sum(r["archiveBytes"] for r in reports),
        "fullDryVoxelCoverage":True,"nativeTerrainMaterialized":False,"runtimePhysicsVerified":False,
        "clientVerified":False,"publicationAuthorized":False}
    need(manifest["regions"]==114688 and manifest["knownCells"]==3758096384,"Unexpected authored envelope")
    need(manifest["independentHaloProofs"]>0 and manifest["uniformExactAudits"]>0,"Missing independent controls")
    write(out/"receipt.json",{**manifest,"receiptDigest":digest(manifest)})
    print("L1_FULL_DRY_COVERAGE",json.dumps({k:v for k,v in manifest.items() if k!="shards"},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();sub=a.add_subparsers(dest="mode",required=True)
    b=sub.add_parser("shard");b.add_argument("--index",type=int,required=True);b.add_argument("--out",type=Path,required=True)
    b=sub.add_parser("aggregate")
    for k in ("source","baseline","bridges","out"):b.add_argument("--"+k,type=Path,required=True)
    args=a.parse_args()
    if args.mode=="shard":run_shard(args.index,args.out)
    else:aggregate(args.source,args.baseline,args.bridges,args.out)
