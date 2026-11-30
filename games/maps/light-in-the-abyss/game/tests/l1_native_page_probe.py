"""Offline preflight and explicitly confirmed isolated two-page native lab."""
from __future__ import annotations
import argparse,hashlib,json,math,os
from pathlib import Path
from collections import Counter
from l1_regional_package import sha_file,validate_row
from l1_materialization_plan import GEOMETRY,FIELD
from spatial_core import canonical,digest,need
from terrain_native_benchmark import UNIVERSE,PLACE
from cloud_tasks import run_task,atomic_json
from deploy import load_all,resolve
from scene_sync import compile_task
HERE=Path(__file__).parent
SOURCE_MANIFEST="464110271ab09ffe3a88ba2eb72012fbdb3307cc3cbd4844ccdbc79a27b03ea1"
KEYS=((-6,-2,0),(-6,-1,0))
def prepare(source):
    m=json.loads((source/"manifest.json").read_text())
    need(m["manifestDigest"]==SOURCE_MANIFEST==digest({k:v for k,v in m.items() if k!="manifestDigest"}),"Unreviewed package manifest")
    need(m["fieldDigest"]==FIELD and m["geometryDigest"]==GEOMETRY and m["owners"]==114688 and len(m["pages"])==2048,"Package scope")
    index={tuple(r["key"]):r for r in m["pages"]}
    need(len(index)==2048,"Duplicate page")
    pages=[];hashes=[]
    for k in KEYS:
        r=index[k];p=source/r["file"]
        need(p.resolve().is_relative_to(source.resolve()) and sha_file(p)==r["sha256"] and p.stat().st_size==r["bytes"],"Page hash")
        page=json.loads(p.read_text());need(page["pageKey"]==list(k) and len(page["rows"])==r["rows"]==64,"Page scope")
        for row in page["rows"]:validate_row(row)
        pages.append(page);hashes.append(r["sha256"])
    need([dict(Counter(r["kind"] for r in p["rows"])) for p in pages]==[{"solid":48,"sampled":16},{"air":55,"sampled":9}],"Page population changed")
    cfg={"universeId":UNIVERSE,"placeId":PLACE,"manifestDigest":SOURCE_MANIFEST,"pageHashes":hashes,"bounds":m["bounds"],"pages":pages}
    payload=canonical(cfg).decode();template=(HERE/"l1_native_page_probe.luau").read_text()
    need(template.count("-- __RS_MATERIALIZER__")==1 and template.count("__RS_PAGE_CONFIG__")==1 and "]=]" not in payload,"Composition markers")
    script=template.replace("-- __RS_MATERIALIZER__",(HERE/"l1_progressive_materializer.luau").read_text()).replace("__RS_PAGE_CONFIG__","[=["+payload+"]=]")
    need(len(script.encode())<=150000,"Cloud task script budget")
    compile_task(script)
    return cfg,script
def verify(r,cfg):
    need(r.get("schemaVersion")==1 and r.get("loadedVersion")==3 and all(r.get(k)==cfg[k] for k in ("universeId","placeId","manifestDigest","pageHashes")),"Result identity")
    need(r.get("owners")==128 and r.get("knownCells")==4194304 and r.get("labBounds")==[8192,8192,8192,8704,9216,8704],"Result scope")
    need(r.get("saved") is False and r.get("published") is False and r.get("clientVerified") is False,"Unexpected persistence")
    need(r.get("attemptSucceeded") is True and r.get("restored") is True,"Native page attempt or cleanup failed")
    required=("firstPage","secondRollback","firstPreserved","bothPages","replayRejected","haloUnchanged")
    need(all(r["proof"].get(k) is True for k in required),"Missing page proof")
    need(r["touchedOwners"]==73 and r["writeCalls"]==150 and r["haloSamples"]>0,"Write accounting")
    for key in ("preflightSeconds","firstPageSeconds","failedPageSeconds","secondPageSeconds","cleanupSeconds"):
        v=r["timings"][key];need(type(v) in (int,float) and math.isfinite(v) and v>=0,"Invalid timing")
    return {**r,"evidenceLevel":"engine_readback","fullWorldMaterialized":False,"memoryIsPhaseSampleNotPeak":True,"publicationAuthorized":False}
def main():
    a=argparse.ArgumentParser();a.add_argument("--source",type=Path,required=True);a.add_argument("--out",type=Path,required=True);a.add_argument("--confirm-unsaved-lab",action="store_true");p=a.parse_args()
    p.out.mkdir(parents=True,exist_ok=False);cfg,script=prepare(p.source)
    pre={"manifestDigest":SOURCE_MANIFEST,"pageHashes":cfg["pageHashes"],"pageKeys":[list(k) for k in KEYS],"scriptSha256":hashlib.sha256(script.encode()).hexdigest(),"scriptBytes":len(script.encode()),"owners":128,"cells":4194304,"nativeExecuted":False,"publicationAuthorized":False}
    atomic_json(p.out/"preflight.json",pre);print("L1_NATIVE_PAGE_PREPARED",json.dumps(pre),flush=True)
    if not p.confirm_unsaved_lab:return
    g,t=load_all();target=resolve(g,t,"light-in-the-abyss","main","staging")
    need(target["environment"]=="staging" and target["universeId"]==UNIVERSE and target["placeId"]==PLACE,"Target mismatch")
    key=os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY","");need(bool(key),"Missing credentials")
    raw=run_task(UNIVERSE,PLACE,key,script,read_version=3,journal=p.out/"journal.json")
    atomic_json(p.out/"raw.json",raw)
    result=verify(raw,cfg);atomic_json(p.out/"receipt.json",result);print("L1_NATIVE_PAGE_RESULT",json.dumps(result),flush=True)
if __name__=="__main__":main()
