"""T1-R05 macro geometry: actual shared field/compiler/observatory, limited ROIs."""
import argparse, itertools, json, math, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[5]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import World, load, canonical, digest, seam
from terrain_compiler import compile_chunk, decode, CODES
from world_observatory import Volume, bundle
DOC=Path(__file__).resolve().parents[2]/"docs"
def source():
    folder=DOC/"l1"
    return World(load(folder/"macro-world.json")),load(folder/"macro-plan.json"),load(folder/"macro-materials.json")
def inspect(world=None):
    baseline,plan,profile=source()
    world=baseline if world is None else world
    manifest=load(DOC/"WORLD_MANIFEST.json")
    assert world.id==manifest["worldId"]==plan["worldId"]
    assert list(world.bounds)==manifest["bounds"] and world.seed==manifest["seed"]
    assert world.n==manifest["chunkCells"] and world.h==manifest["haloCells"]
    assert plan["worldVersion"]==manifest["worldVersion"]
    assert all(world.density((x,-8,z))<0 for x,z in [(500,0),(-500,0),(0,500),(0,-500)])
    assert all(world.density((0,y,0))>0 for y in range(-510,129,8))
    assert all(world.density((x,20,z))>0 for x,z in [(400,0),(-400,0),(0,400),(0,-400)])
    routes=[]
    for r in plan["routes"]:
        f=world.features[r["featureId"]]["shape"]
        assert f["kind"]=="ramp" and f["axis"]==r["axis"]
        assert f["lowTop"]==r["fromY"] and f["highTop"]==r["toY"]
        axis=0 if r["axis"]=="x" else 2
        assert f["bounds"][axis]==r["from"] and f["bounds"][axis+3]==r["to"]
        grade=abs(r["toY"]-r["fromY"])/(r["to"]-r["from"])
        assert grade<=.45
        count=0
        for a in range(r["from"]+4,r["to"]-3,4):
            y=r["fromY"]+(r["toY"]-r["fromY"])*(a-r["from"])/(r["to"]-r["from"])
            for delta in (-r["halfClearance"],0,r["halfClearance"]):
                lateral=r["center"]+delta
                xyz=lambda h:(a,y+h,lateral) if axis==0 else (lateral,y+h,a)
                assert world.density(xyz(-2))<0,(r["id"],xyz(-2),"support")
                for h in (2,4,6,8):
                    assert world.density(xyz(h))>0,(r["id"],xyz(h),"clearance")
                count+=1
        routes.append({"id":r["id"],"grade":grade,"supportAndClearanceSamples":count,"runtimeTraversabilityCertified":False})
    views=[]
    for view in plan["views"]:
        a,b=view["from"],view["to"]
        length=math.dist(a,b);n=math.ceil(length/2)
        for i in range(n+1):
            p=tuple(x+(y-x)*i/n for x,y in zip(a,b))
            assert world.density(p)>0,("vista obstructed",p)
        views.append({"id":view["id"],"sampleCount":n+1,"clearSampled":True})
    interface=plan["futureInterface"];rad=interface["openRadius"]
    points=[(x,interface["sampleY"],z) for x,z in itertools.product(range(-rad,rad+1,8),repeat=2) if x*x+z*z<=rad*rad]
    assert all(world.density(p)>0 for p in points)
    return {"worldDigest":world.world_digest,"planDigest":digest(plan),"features":len(world.features),
            "routes":routes,"views":views,"interface":{"id":"l2","openSamples":len(points),"connected":False},
            "engineVerified":False,"nativeTerrainWritten":False,"fullVoxelCoverage":False}
def generate(out):
    w,plan,profile=source()
    receipt=inspect()
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    rows=[]
    for roi in plan["rois"]:
        keys=w.chunk_keys(roi["bounds"])
        assert 1<=len(keys)<=16
        packets=[compile_chunk(w,k,profile) for k in keys]
        target=out/roi["id"];target.mkdir()
        for k,p in zip(keys,packets):
            (target/("chunk-%d_%d_%d.json"%k)).write_bytes(canonical(p)+b"\n")
        v=Volume(packets,roi["bounds"]);assert v.receipt()["completeCoverage"]
        raw=[decode(p) for p in packets]
        solid=sum(sum(b[i]>0 for i in range(1,len(b),3)) for b in raw)
        assert all(not any(b[i] for i in range(2,len(b),3)) for b in raw)
        if roi["id"]=="lower-interface":assert solid==0
        else:assert 0<solid<v.known
        first=keys[0]
        second=next(k for k in keys if sum(abs(a-b) for a,b in zip(first,k))==1)
        proof=seam(w.chunk(first),w.chunk(second));assert proof["equal"]
        observation=bundle(v,target/"observatory")
        rows.append({"id":roi["id"],"knownCells":v.known,"packetCount":len(packets),"solidCells":solid,
                    "volumeSha256":v.receipt()["volumeSha256"],"seam":proof,
                    "packetDigests":[p["packetDigest"] for p in packets],"observatoryManifestDigest":observation["manifestDigest"]})
    receipt["rois"]=rows;receipt["knownCells"]=sum(x["knownCells"] for x in rows)
    receipt["worldCells"]=math.prod((w.bounds[i+3]-w.bounds[i])//4 for i in range(3))
    receipt["receiptDigest"]=digest(receipt)
    (out/"receipt.json").write_bytes(canonical(receipt)+b"\n")
    return receipt
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",required=True,type=Path);a=p.parse_args()
    print("T1_R05_MACRO_PASS",json.dumps(generate(a.out),sort_keys=True))
