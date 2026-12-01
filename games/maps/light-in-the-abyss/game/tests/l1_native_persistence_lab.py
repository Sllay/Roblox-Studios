"""Explicitly authorized two-session TerrainRegion binary export/import lab.
Never saves or publishes a Place. No replay after an ambiguous task.
"""
from __future__ import annotations
import argparse,json,os,math
from pathlib import Path
from unittest.mock import patch
from cloud_tasks import run_task,create_binary_input,atomic_json,_binary_uri,_validate_binary_input
from workspace import WorkspaceError
from terrain_native_benchmark import UNIVERSE,PLACE
from deploy import load_all,resolve
from spatial_core import digest,need
from l1_native_persistence_plan import MANIFEST,FIXTURE_HASHES,GEOMETRY,sha_file,source_manifest,compose,FIXTURE_KEYS,read_page

def verify(r,mode):
    need(r["schemaVersion"]==1 and r["universeId"]==UNIVERSE and r["placeId"]==PLACE and r["loadedVersion"]==3 and r["manifestDigest"]==MANIFEST and r["mode"]==mode,"Lab result identity")
    need(r["sourceHashes"]==list(FIXTURE_HASHES) and r["cells"]==65536 and r["haloCells"]==10760 and r["sourceBounds"]==[8192,8192,8192,8448,8320,8320],"Lab bounds")
    need(r["saved"] is False and r["published"] is False and r["attemptSucceeded"] is True,"Lab attempt failed")
    for k in ("deserialized","pasteVerified","restored"):need(r["proof"][k] is True,"Missing "+k)
    if mode=="export":
        need(r["proof"]["sourceVerified"] is True and r["proof"]["serialized"] is True and r["copyBoundaryAdjustment"] in (0,1),"Export proof")
        need(len(r["binaryOutputSha256"])==64,"Downloaded binary identity")
    else:need(r["proof"]["sourceVerified"] is False and r["proof"]["serialized"] is False,"Import must not recreate source")
    need(type(r["binaryBytes"]) is int and 0<r["binaryBytes"]<=8388608,"Binary size")
    need(all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in r["timings"].values()),"Timing")
    return r

def self_test():
    # Transport validation rejects unapproved URI hosts and foreign universe.
    need(_binary_uri("https://bucket.s3.amazonaws.com/object?signature=test").startswith("https://"),"Signed URI")
    for url in ("http://bucket.s3.amazonaws.com/x","https://evil.invalid/x","https://127.0.0.1/x","https://roblox.com@evil.invalid/x"):
        try:_binary_uri(url)
        except WorkspaceError:pass
        else:raise ValueError("Unsafe binary URI")
    need(_validate_binary_input(f"universes/{UNIVERSE}/luau-execution-session-task-binary-inputs/test",UNIVERSE).endswith("/test"),"Binary identity")
    try:_validate_binary_input("universes/1/luau-execution-session-task-binary-inputs/test",UNIVERSE)
    except WorkspaceError:pass
    else:raise ValueError("Foreign binary input")
    print("L1_BINARY_TRANSPORT_POLICY_PASS",flush=True)

def main():
    a=argparse.ArgumentParser();a.add_argument("--source",type=Path);a.add_argument("--plan",type=Path);a.add_argument("--out",type=Path);a.add_argument("--confirm-unsaved-binary-lab",action="store_true");a.add_argument("--self-test",action="store_true");p=a.parse_args()
    self_test()
    if p.self_test:return
    need(p.source and p.plan and p.out and p.confirm_unsaved_binary_lab,"Explicit lab authorization required")
    m=source_manifest(p.source)
    plan=json.loads((p.plan/"persistence-plan.json").read_text())
    need(plan["planDigest"]==digest({k:v for k,v in plan.items() if k!="planDigest"}) and plan["sourceManifestDigest"]==MANIFEST and plan["geometryDigest"]==GEOMETRY,"Plan identity")
    rows={}
    for d in m["pages"]:
        if tuple(d["key"]) not in {tuple(v//4 for v in k) for k in FIXTURE_KEYS}:continue
        for row in read_page(p.source,d)["rows"]:
            k=tuple(row["key"])
            if k in FIXTURE_KEYS:rows[k]=row
    cfg={"universeId":UNIVERSE,"placeId":PLACE,"manifestDigest":MANIFEST,"rows":[rows[k] for k in FIXTURE_KEYS]}
    need(tuple(r["payloadSha256"] for r in cfg["rows"])==FIXTURE_HASHES,"Fixture scope")
    scripts={}
    for mode in ("export","import"):
        d=plan["fixture"]["scripts"][mode];f=p.plan/d["file"]
        need(f.resolve().is_relative_to(p.plan.resolve()) and sha_file(f)==d["sha256"] and f.read_text()==compose(cfg,mode),"Reviewed script identity")
        scripts[mode]=f.read_text()
    g,t=load_all();target=resolve(g,t,"light-in-the-abyss","main","staging")
    need(target["environment"]=="staging" and target["universeId"]==UNIVERSE and target["placeId"]==PLACE,"Target identity")
    key=os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY","");need(bool(key),"Missing key")
    p.out.mkdir(parents=True,exist_ok=False)
    file=p.out/"L1CertifiedTerrainRegion.rbxm"
    first=run_task(UNIVERSE,PLACE,key,scripts["export"],read_version=3,journal=p.out/"export-journal.json",binary_output=file)
    atomic_json(p.out/"export-raw.json",first);verify(first,"export")
    need(file.stat().st_size==first["binaryBytes"] and sha_file(file)==first["binaryOutputSha256"],"Export transfer parity")
    with file.open("rb") as f:need(f.read(8)==b"<roblox!","Native RBXM signature")
    binary_input=create_binary_input(UNIVERSE,key,file,journal=p.out/"binary-upload-journal.json")
    second=run_task(UNIVERSE,PLACE,key,scripts["import"],read_version=3,journal=p.out/"import-journal.json",binary_input=binary_input)
    atomic_json(p.out/"import-raw.json",second);verify(second,"import")
    need(first["binaryBytes"]==second["binaryBytes"],"Reimport size changed")
    j=[json.loads((p.out/f"{mode}-journal.json").read_text()) for mode in ("export","import")]
    need(j[0]["taskPath"]!=j[1]["taskPath"] and j[0]["taskPath"].split("/tasks/")[0]!=j[1]["taskPath"].split("/tasks/")[0],"Import did not use independent session")
    result={"schemaVersion":1,"sourceManifestDigest":MANIFEST,"sourceHashes":list(FIXTURE_HASHES),
        "export":first,"import":second,"binarySha256":sha_file(file),"binaryBytes":file.stat().st_size,
        "taskPaths":[x["taskPath"] for x in j],"independentSessionsVerified":True,"nativeTerrainRegionPersistenceVerified":True,
        "fullWorldMaterialized":False,"placeSaved":False,"publicationAuthorized":False}
    atomic_json(p.out/"receipt.json",result);print("L1_NATIVE_PERSISTENCE_RESULT",json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
