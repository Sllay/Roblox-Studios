"""R06 detailed L1 field, reusable recipes, sampled route connection and voxel evidence."""
import argparse, json, math
from pathlib import Path
from l1_macro_evidence import DOC, source as macro_source, inspect as inspect_macro
from spatial_core import load, canonical, digest, seam
from geology_operators import compile_recipes
from terrain_compiler import compile_chunk, decode
from world_observatory import Volume, bundle

def source():
    base,_,profile=macro_source()
    folder=DOC/"l1"
    recipes=load(folder/"detail-recipes.json")
    world,receipt=compile_recipes(base.spec,recipes)
    return world,load(folder/"detail-plan.json"),profile,receipt

def inspect():
    w,plan,profile,recipe=source()
    regression=inspect_macro(w)
    assert len(recipe["recipes"])==10 and not recipe["invalidation"]["fullRebuild"]
    probes=0
    for row in plan["probes"]:
        for kind,sign in (("air",1),("solid",-1)):
            for p in row[kind]:
                assert sign*w.density(p)>0,(row["id"],kind,p,w.density(p))
                probes+=1
    samples=0
    segments=plan["connection"]["segments"]
    # Determine surface on the combined field, not on an isolated intended ramp.
    # Highest solid crossing in a +/- 6 stud window around the intended top.
    last=None
    for segment in segments:
        distance=abs(segment["to"]-segment["from"])
        n=math.ceil(distance/2)
        for i in range(n+1):
            t=i/n;a=segment["from"]+(segment["to"]-segment["from"])*t
            expected=segment["fromY"]+(segment["toY"]-segment["fromY"])*t
            x,z=(a,segment["center"]) if segment["axis"]=="x" else (segment["center"],a)
            for lateral in (-2,0,2):
                xx,zz=(x,z+lateral) if segment["axis"]=="x" else (x+lateral,z)
                levels=[expected-6+j*.5 for j in range(25)]
                solids=[y for y in levels if w.density((xx,y,zz))<0]
                assert solids,("missing support",xx,expected,zz)
                top=max(solids)+.5
                assert abs(top-expected)<=6,("unexpected top",xx,top,zz)
                assert all(w.density((xx,top+h,zz))>0 for h in (1,3,5,7)),("blocked",xx,top,zz)
                if lateral==0:
                    if last:
                        dxz=math.hypot(x-last[0],z-last[2])
                        assert dxz<=16 and abs(top-last[1])<=max(3,dxz*.6),("disconnected",last,(x,top,z))
                    last=(x,top,z)
                samples+=1
    return {"worldDigest":w.world_digest,"baseWorldDigest":recipe["baseWorldDigest"],"recipeDigest":recipe["recipeDigest"],
            "planDigest":digest(plan),"recipes":len(recipe["recipes"]),"features":recipe["featureCount"],
            "invalidatedChunks":len(recipe["invalidation"]["chunks"]),"formationProbes":probes,
            "connectionSamples":samples,"macroRoutes":regression["routes"],"macroViews":regression["views"],
            "interface":regression["interface"],"runtimeTraversabilityCertified":False,
            "engineVerified":False,"nativeTerrainWritten":False,"fullVoxelCoverage":False}
def generate(out):
    w,plan,profile,_=source()
    receipt=inspect()
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    rows=[]
    for roi in plan["rois"]:
        keys=w.chunk_keys(roi["bounds"]);assert 1<=len(keys)<=16
        packets=[compile_chunk(w,k,profile) for k in keys]
        target=out/roi["id"];target.mkdir()
        for k,p in zip(keys,packets):
            (target/("chunk-%d_%d_%d.json"%k)).write_bytes(canonical(p)+b"\n")
        v=Volume(packets,roi["bounds"]);assert v.receipt()["completeCoverage"]
        raw=[decode(p) for p in packets]
        solid=sum(sum(b[i]>0 for i in range(1,len(b),3)) for b in raw)
        assert all(not any(b[i] for i in range(2,len(b),3)) for b in raw)
        assert 0<solid<v.known,("ROI missing solid/air mix",roi["id"],solid,v.known)
        first=keys[0]
        # Even a one-chunk ROI checks an adjacent world chunk's halo.
        second=next(k for k in (tuple(first[j]+(1 if j==a else 0) for j in range(3)) for a in range(3)) if all(w.lo[j]<=k[j]<w.hi[j] for j in range(3)))
        proof=seam(w.chunk(first),w.chunk(second));assert proof["equal"]
        obs=bundle(v,target/"observatory")
        rows.append({"id":roi["id"],"knownCells":v.known,"packetCount":len(packets),"solidCells":solid,
                     "volumeSha256":v.receipt()["volumeSha256"],"seam":proof,
                     "packetDigests":[p["packetDigest"] for p in packets],"observatoryManifestDigest":obs["manifestDigest"]})
    receipt["rois"]=rows;receipt["knownCells"]=sum(x["knownCells"] for x in rows)
    receipt["receiptDigest"]=digest(receipt)
    (out/"receipt.json").write_bytes(canonical(receipt)+b"\n")
    return receipt
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",required=True,type=Path);a=p.parse_args()
    print("T1_R06_DETAIL_PASS",json.dumps(generate(a.out),sort_keys=True))
