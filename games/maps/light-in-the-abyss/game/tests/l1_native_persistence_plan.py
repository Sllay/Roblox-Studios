"""Plan bounded native persistence from the certified revised dry package.
No writes to Roblox, no undocumented binary Terrain encoding, no save.
"""
from __future__ import annotations
import argparse,hashlib,itertools,json,math
from pathlib import Path
from collections import Counter
from l1_materialization_plan import solid_boxes,geometry_digest,UNIFORM_SHA,CELLS
from l1_regional_package import sha_file,validate_row
from spatial_core import canonical,digest,need
from terrain_native_benchmark import UNIVERSE,PLACE
from scene_sync import compile_task

MANIFEST="dac1a92305dd0302c714552577627f3d49567295ae1678ffa3b21e05894bf238"
FIELD="da54c35b2890916c6712645f85b6bbaa4d6ff75e268c4d64c1a80c6c4d53554f"
GEOMETRY="bdf8905b6b23f0fa7815e88bc7834264158fe560e831917abc42250686e5f45c"
MODEL="bb3c99017f4097c2fbbf3cf96e950e31e6386ab5f1eeb42cb161101b09ef9787"
FIXTURE_KEYS=((-2,-7,11),(-1,-7,11))
FIXTURE_HASHES=("a9d35b5ebf730a524828f48280689b8658b480c51bfba2174872f1457b54d562","97753b0730e460031cfe08bea68aeab9dc0b3915a73016327be8c2b8b6eb69e7")
# Conservative build scheduling policy, not a measured engine capacity.
MAX_BATCH_OWNERS=128
MAX_BATCH_INPUT_BYTES=2*1024*1024
HERE=Path(__file__).parent
def write(p,x):p.write_bytes(canonical(x)+b"\n")
def source_manifest(source):
    m=json.loads((source/"manifest.json").read_text())
    need(m["manifestDigest"]==MANIFEST==digest({k:v for k,v in m.items() if k!="manifestDigest"}),"Unapproved revised manifest")
    need(m["fieldDigest"]==FIELD and m["geometryDigest"]==GEOMETRY and m["fullDryPackageVerified"] and m["owners"]==114688 and len(m["pages"])==2048,"Revised geometry scope")
    need(m["pillarBores"]==4 and m["bridgeModel"]["bridgeCount"]==11 and m["bridgeModel"]["parts"]==4798 and sha_file(source/"L1Bridges.rbxmx")==m["bridgeModel"]["sha256"]==MODEL,"Bridge identity")
    return m
def read_page(source,d):
    p=source/d["file"]
    need(p.resolve().is_relative_to(source.resolve()) and sha_file(p)==d["sha256"] and p.stat().st_size==d["bytes"],"Page identity")
    page=json.loads(p.read_text());need(page["pageKey"]==d["key"] and len(page["rows"])==d["rows"],"Page scope")
    return page
def partition(items):
    """Stable bounded work units. Each operation owns exactly its region(s)."""
    batches=[];rows=[];owners=0;size=0
    for op in items:
        n=op["ownerCount"];b=len(canonical(op))+1
        need(0<n<=MAX_BATCH_OWNERS and b<=MAX_BATCH_INPUT_BYTES-4096,"Operation exceeds batch budget")
        if rows and (owners+n>MAX_BATCH_OWNERS or size+b>MAX_BATCH_INPUT_BYTES-4096):
            batches.append(rows);rows=[];owners=0;size=0
        rows.append(op);owners+=n;size+=b
    if rows:batches.append(rows)
    return batches
def compose(cfg,mode):
    src=(HERE/"l1_native_persistence_probe.luau").read_text()
    need(mode in ("export","import"),"Lab mode")
    payload=canonical({**cfg,"mode":mode}).decode()
    need(src.count("__RS_PERSISTENCE_CONFIG__")==1 and "]=]" not in payload,"Composition marker")
    script=src.replace("__RS_PERSISTENCE_CONFIG__","[=["+payload+"]=]")
    need(len(script.encode())<=150000,"Lab script budget")
    compile_task(script)
    return script
def plan(source,out):
    m=source_manifest(source);rows=[];seen=set();fixtures={};descriptors={}
    for d in m["pages"]:
        page=read_page(source,d)
        for row in page["rows"]:
            k=tuple(row["key"]);need(k not in seen and tuple(v//4 for v in k)==tuple(d["key"]),"Owner identity");seen.add(k)
            rows.append({x:row[x] for x in ("key","kind","payloadSha256")})
            if row["kind"]=="sampled":
                # The original package has already revalidated channel hashes.
                # Recheck all sampled rows once here before export scheduling.
                validate_row(row)
                descriptors[k]={"pageFile":d["file"],"pageSha256":d["sha256"],"payloadSha256":row["payloadSha256"],"runs":row["runs"]}
            else:need(row["payloadSha256"]==UNIFORM_SHA[row["kind"]],"Uniform channel digest")
            if k in FIXTURE_KEYS:fixtures[k]=row
    need(geometry_digest(rows)==GEOMETRY,"Geometry identity")
    # Reuse the exact partitioner directly. Do not substitute a page hash
    # for a packet digest; sampled rows refer to their authenticated page.
    solid={tuple(r["key"]) for r in rows if r["kind"]=="solid"}
    boxes=solid_boxes(solid)
    ops=[]
    for b in boxes:
        ops.append({"kind":"uniformRockBox",**b,"ownerCount":math.prod(b["ownerDimensions"])})
    for k in sorted(descriptors):
        ops.append({"kind":"sampledOwner","key":list(k),"ownerCount":1,**descriptors[k]})
    def first_key(r):return r["originOwner"] if r["kind"]=="uniformRockBox" else r["key"]
    ops.sort(key=lambda r:(first_key(r),r["kind"]))
    # Independent proof that boxes and sampled rows exactly cover non-air;
    # every omitted air owner still requires a certified empty baseline.
    expected={tuple(r["key"]):r["kind"] for r in rows if r["kind"]!="air"};visited=set()
    for op in ops:
        k=first_key(op);dims=op.get("ownerDimensions",[1,1,1]);kind="solid" if op["kind"]=="uniformRockBox" else "sampled"
        for a in itertools.product(*(range(k[j],k[j]+dims[j]) for j in range(3))):
            need(a not in visited and expected.get(a)==kind,"Operation overlap or misclassification");visited.add(a)
    need(visited==set(expected),"Non-air operation coverage")
    out.mkdir(parents=True,exist_ok=False);(out/"batches").mkdir()
    batches=[]
    for i,group in enumerate(partition(ops)):
        owner_count=sum(x["ownerCount"] for x in group)
        b={"schemaVersion":1,"index":i,"sourceManifestDigest":MANIFEST,"operations":group,"owners":owner_count}
        file=out/"batches"/f"{i:04d}.json";write(file,b)
        need(file.stat().st_size<=MAX_BATCH_INPUT_BYTES,"Actual batch byte budget")
        batches.append({"index":i,"file":str(file.relative_to(out)),"sha256":sha_file(file),"owners":owner_count,"operations":len(group),"bytes":file.stat().st_size})
    need(sum(b["owners"] for b in batches)==len(expected)==93877,"Batch coverage")
    need(tuple(fixtures[k]["payloadSha256"] for k in FIXTURE_KEYS)==FIXTURE_HASHES,"Sculpted fixture identity")
    cfg={"universeId":UNIVERSE,"placeId":PLACE,"manifestDigest":MANIFEST,"rows":[fixtures[k] for k in FIXTURE_KEYS]}
    scripts={}
    for mode in ("export","import"):
        file=out/f"native-persistence-{mode}.generated.luau"
        file.write_text(compose(cfg,mode));scripts[mode]={"file":file.name,"sha256":sha_file(file)}
    result={"schemaVersion":1,"sourceManifestDigest":MANIFEST,"geometryDigest":GEOMETRY,"bridgeSha256":MODEL,
        "bounds":m["bounds"],"allOwners":len(rows),"knownCells":len(rows)*CELLS,"airOwners":len(rows)-len(expected),
        "nonAirOwners":len(expected),"solidBoxes":len(boxes),"sampledOwners":len(descriptors),
        "plannedOperations":len(ops),"batches":batches,"maxBatchOwners":MAX_BATCH_OWNERS,"maxBatchInputBytes":MAX_BATCH_INPUT_BYTES,
        "maxBoxCells":max(math.prod(b["ownerDimensions"])*CELLS for b in boxes),"requiresVerifiedEmptyBaseline":True,
        "fixture":{"owners":2,"cells":65536,"sourceKeys":[list(k) for k in FIXTURE_KEYS],"sourceHashes":list(FIXTURE_HASHES),"scripts":scripts},
        "nativeSerializationVerified":False,"nativePasteVerified":False,"nativeTerrainMaterialized":False,"saved":False,"publicationAuthorized":False,
        "batchLimitsArePolicyNotMeasured":True}
    write(out/"persistence-plan.json",{**result,"planDigest":digest(result)})
    print("L1_PERSISTENCE_PLAN",json.dumps({k:v for k,v in result.items() if k!="batches"}|{"batchCount":len(batches)},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--source",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
    p=a.parse_args();plan(p.source,p.out)
