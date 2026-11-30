"""Offline scheduling of exact native-channel writes; never a Terrain writer.
Use the accepted full dry coverage manifest. Coalesce only verified uniform
solid owners into aligned bounded packets; preserve every sampled owner.
Air is skipped ONLY on a separately proven empty target baseline.
"""
from __future__ import annotations
import argparse,gzip,hashlib,itertools,json
from collections import Counter
from pathlib import Path
from l1_level_design import digest,need
from terrain_compiler import MAX_VOXELS,STEP,CODES

SIDE=128
FIELD="f8cbc3465cec6e00c5e3c71cf64d68ab05561230c7e08eaa52786dd2244a73bc"
GEOMETRY="8eb7bfc37617d62b1f6772dc1e417b761b4710df468931711408d887481b1844"
DIMENSIONS=((2,2,2),(2,2,1),(2,1,2),(1,2,2),(2,1,1),(1,2,1),(1,1,2),(1,1,1))
CELLS=(SIDE//STEP)**3
UNIFORM_SHA={k:hashlib.sha256(bytes(v)*CELLS).hexdigest() for k,v in {"air":(0,0,0),"solid":(CODES["Rock"],255,0)}.items()}
def geometry_digest(rows):
    # Geometry identity excludes floating proof margins, timestamps and packet
    # wrapper metadata. Exact channel bytes and signed owner keys are retained.
    keys=[tuple(r["key"]) for r in rows]
    need(len(set(keys))==len(keys),"Duplicate geometry owner")
    return digest([{k:r[k] for k in ("key","kind","payloadSha256")}
                   for r in sorted(rows,key=lambda r:r["key"])])

def owners(k,dims):
    return itertools.product(*(range(k[i],k[i]+dims[i]) for i in range(3)))
def solid_boxes(keys):
    original=set(keys);pending=original.copy();out=[]
    for dims in DIMENSIONS:
        for k in sorted(pending):
            if k not in pending or any(k[i]%dims[i] for i in range(3)):continue
            volume=set(owners(k,dims))
            if volume<=pending:
                pending-=volume
                out.append({"originOwner":list(k),"ownerDimensions":list(dims)})
    need(not pending,"Unscheduled solid owners")
    # Independent reconstruction of all box ownership; no holes/overlap.
    seen=set()
    for b in out:
        k=b["originOwner"];dims=b["ownerDimensions"];v=set(owners(k,dims))
        need(not seen&v and len(v)*CELLS<=MAX_VOXELS,"Overlapping or over-budget box")
        seen.update(v)
    need(seen==original,"Solid partition changed")
    return out

def materialization_plan(rows,bounds):
    expected=set(itertools.product(*(range(bounds[i]//SIDE,bounds[i+3]//SIDE) for i in range(3))))
    need(all(v%SIDE==0 for v in bounds),"Unaligned envelope")
    bykind={k:set() for k in ("air","solid","sampled")};sampled=[]
    for row in rows:
        k=tuple(row["key"]);kind=row["kind"]
        need(k in expected and kind in bykind,"Duplicate/foreign owner")
        expected.remove(k);bykind[kind].add(k)
        if kind=="sampled":
            need(len(row["packetDigest"])==64 and len(row["payloadSha256"])==64,"Missing sampled digest")
            sampled.append({k:row[k] for k in ("key","packetDigest","payloadSha256")})
        else:
            need(row["payloadSha256"]==UNIFORM_SHA[kind],"Uniform channel mismatch")
    need(not expected,"Incomplete coverage")
    boxes=solid_boxes(bykind["solid"])
    result={"schemaVersion":1,"bounds":bounds,"ownerStuds":SIDE,"voxelStuds":STEP,
        "solidBoxes":boxes,"sampledOwners":sorted(sampled,key=lambda r:r["key"]),
        "airOwners":len(bykind["air"]),"solidOwners":len(bykind["solid"]),"sampledOwnerCount":len(sampled),
        "maxCellsPerWrite":MAX_VOXELS,"maxDimensionStuds":2*SIDE,
        "scheduledOperations":len(boxes)+len(sampled),"uniformSolidOperations":len(boxes),
        "singleOwnerOperations":len(bykind["solid"])+len(sampled),
        "ownerPartitionVerified":True,"emptyTargetMustBeVerified":True,
        "nativeWriteModeVerified":False,"nativeMemoryMeasured":False,
        "nativeTerrainMaterialized":False,"publicationAuthorized":False}
    return result

def self_test():
    cube=set(itertools.product(range(-2,0),repeat=3))
    need(len(solid_boxes(cube))==1,"Aligned cube failed")
    hole=(-1,-1,-1);cube.remove(hole)
    b=solid_boxes(cube)
    need(len(b)>1 and all(hole not in set(owners(r["originOwner"],r["ownerDimensions"])) for r in b),"Hole filled")
    need(not solid_boxes(set()),"Empty solid set")
    fixture=[{"key":list(k),"kind":"solid","payloadSha256":UNIFORM_SHA["solid"]} for k in sorted(cube)]
    fixture.append({"key":list(hole),"kind":"sampled","packetDigest":"a"*64,"payloadSha256":"b"*64})
    plan=materialization_plan(fixture,[-256,-256,-256,0,0,0])
    need(plan["sampledOwnerCount"]==1 and plan["solidOwners"]==7 and plan["emptyTargetMustBeVerified"],"Mixed owner preservation")
    for bad in (fixture[:-1],fixture+[fixture[0]]):
        try:materialization_plan(bad,[-256,-256,-256,0,0,0])
        except ValueError:pass
        else:raise ValueError("Incomplete or duplicate owner accepted")
    changed=[dict(r,intervalMargin=123.456) for r in fixture]
    need(geometry_digest(fixture)==geometry_digest(list(reversed(changed))),"Geometry depends on proof metadata/order")
    changed[0]["payloadSha256"]="c"*64
    need(geometry_digest(fixture)!=geometry_digest(changed),"Changed native channel escaped identity")
    print("L1_MATERIALIZATION_PARTITION_REGRESSION_PASS",flush=True)

def run(source,out):
    receipt=json.loads((source/"receipt.json").read_text())
    need(receipt["receiptDigest"]==digest({k:v for k,v in receipt.items() if k!="receiptDigest"}),"Coverage receipt integrity")
    need(receipt["fullDryVoxelCoverage"] and receipt["unknownCells"]==0 and receipt["fieldDigest"]==FIELD and
         receipt["regions"]==114688,"Unreviewed coverage baseline")
    data=(source/"world-index.json.gz").read_bytes()
    need(hashlib.sha256(data).hexdigest()==receipt["regionIndexSha256"],"Coverage index file integrity")
    rows=json.loads(gzip.decompress(data));need(digest(rows)==receipt["regionIndexDigest"],"Coverage index content integrity")
    geo=geometry_digest(rows)
    need(geo==GEOMETRY and receipt.get("geometryDigest",geo)==geo,"Unreviewed native geometry")
    model=source/receipt["bridgeModel"]["path"]
    need(hashlib.sha256(model.read_bytes()).hexdigest()==receipt["bridgeModel"]["sha256"],"Bridge model integrity")
    plan=materialization_plan(rows,receipt["bounds"])
    need(len(rows)==114688 and plan["solidOwners"]==85808 and plan["sampledOwnerCount"]==8069 and plan["airOwners"]==20811,"Coverage population changed")
    need(plan["uniformSolidOperations"]==11449 and plan["scheduledOperations"]==19518,"Reviewed partition changed")
    plan["sourceCoverageReceiptDigest"]=receipt["receiptDigest"];plan["bridgeModel"]=receipt["bridgeModel"]
    plan["sourceIndexDigest"]=receipt["regionIndexDigest"];plan["geometryDigest"]=geo
    out.mkdir(parents=True,exist_ok=False)
    (out/"materialization-plan.json").write_text(json.dumps({**plan,"planDigest":digest(plan)},sort_keys=True,separators=(",",":"))+"\n")
    print("L1_MATERIALIZATION_PLAN",json.dumps({k:v for k,v in plan.items() if k not in ("solidBoxes","sampledOwners")},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--source",type=Path);a.add_argument("--out",type=Path);a.add_argument("--self-test",action="store_true");args=a.parse_args()
    self_test()
    if not args.self_test:
        need(args.source is not None and args.out is not None,"Source and output required")
        run(args.source,args.out)
