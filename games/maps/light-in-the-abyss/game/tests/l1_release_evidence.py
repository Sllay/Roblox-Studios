"""R13: verify actual full-world candidate and recover its exact binary via R04 CAS.
Never confuse local recovery with a backup of the published Roblox Place.
"""
import argparse,json,tempfile,shutil,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[5]/"tools"))
from spatial_core import canonical,digest,need
from release_safety import source_commit,verify_receipt,file_record,target_scope
from deploy import load_all
from world_repository import Store

def write(p,v):p.write_bytes(canonical(v)+b"\n")

def certify(src,out):
    src=src.resolve();out=out.resolve()
    commit=source_commit()
    r=json.loads((src/"receipt.json").read_text());verify_receipt(r)
    c=r["candidate"];e=r["ecology"]
    need(r["knownCells"]==50331648 and r["unknownCells"]==0 and r["restoredAllChannels"],"Incomplete environment")
    need(r["approvedBaselineRestored"] and r["route"]["voxelSamples"]==658,"Baseline or route drift")
    need(not r["solidIntersectionCount"] and not r["unsupportedLiquidCells"],"Hydrology safety")
    need(e["embeddedModels"]==5000 and e["embeddedParts"]==24062 and e["externalAssetDependencies"]==0,"Native ecology drift")
    need(c["nativeCharacter"]["compiledSourceVerified"] and not c["nativeCharacter"]["customBodyEmbedded"],"Character integration")
    need(r["waterfallRuntimeCandidates"]==4 and r["containedLakes"]==1 and r["rivers"]==2,"Environment drift")
    for ext in ("rbxl","rbxlx"):
        need(file_record((src/("l1-full-environment."+ext)).absolute())==c[ext],"Candidate file mismatch")
    games,targets=load_all()
    t=target_scope("staging",games,targets)
    need(t and t["universeId"]=="10769712427" and t["placeId"]=="85688010648427","Staging identity")
    need(not t["fullPlaceBuildAuthoritative"] and target_scope("production",games,targets) is None,"Publication scope")
    out.mkdir(parents=True,exist_ok=False)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d);source=d/"source";source.mkdir()
        names=["l1-full-environment.rbxl","l1-full-environment.rbxlx","receipt.json","environment.npz","tiles.json","ecology.json","hydrology.json","waterfalls.json"]
        for n in names:shutil.copyfile(src/n,source/n)
        store=Store(d/"cas")
        req={"schemaVersion":1,"project":"light-in-the-abyss","sourceCommit":commit,"parent":None,
             "coverage":"source_only","files":[{"path":n,"role":"source"} for n in names]}
        snap=store.snapshot(source,req)["snapshotId"]
        bundle=out/"l1-candidate-recovery.zip";ex=store.export(snap,bundle)
        other=Store(d/"independent");other.import_bundle(bundle,snap,ex["bundleSha256"])
        restored=d/"restored";other.restore(snap,restored)
        files=[]
        for n in names:
            record=file_record(source/n)
            need(file_record(restored/n)==record,"Candidate restore mismatch: "+n)
            files.append({"path":n,**record})
    body={"schemaVersion":1,"project":"light-in-the-abyss","sourceCommit":commit,
          "scope":"offline_candidate_recovery","target":t,"environmentReceiptDigest":r["receiptDigest"],
          "candidate":c["rbxl"],"snapshotId":snap,"bundleSha256":ex["bundleSha256"],"files":files,
          "independentRestoreVerified":True,"remoteBaselineVersionExpected":2,
          "remoteBaselineVerified":False,"remoteBackupVerified":False,"engineVerified":False,"clientVerified":False,
          "publicationAuthorized":False,"remoteMutationAuthorized":False,
          "remainingGates":["fresh_scene_sync","complete_version_2_backup","native_channel_roundtrip",
                            "reviewed_staging_publish_adapter","runtime_readback","mobile_client_certification"]}
    write(out/"receipt.json",{**body,"receiptDigest":digest(body)})
    print("T1_R13_RELEASE_EVIDENCE",json.dumps(body,sort_keys=True),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();certify(a.source,a.out)
