"""R18: reproducible build evidence, release review and offline rollback rehearsal.
No publishing, spending, universe provisioning, production promotion or remote restore.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from spatial_core import ROOT,canonical,digest,fields,ident,need,load
from workspace import build_place,WorkspaceError
from deploy import load_all,resolve,normalized_id
from world_repository import Store,file_digest,scoped_file

GAME="light-in-the-abyss"
PLACE="main"
COMMIT=re.compile(r"^[0-9a-f]{40}$")
HASH=re.compile(r"^[0-9a-f]{64}$")
ROJO="7.7.1"
MAX_BUILD=128*1024*1024
# These capabilities must be verified against the real candidate and target,
# not asserted by a boolean in a user-authored review document.
STAGING_REQUIREMENTS=(
    "reviewed_staging_authorization","independent_current_baseline",
    "complete_remote_rollback_source","exclusive_target_writer",
    "engine_roundtrip_native_channels","verified_staging_publish_adapter",
)
PRODUCTION_REQUIREMENTS=(
    "staging_version_readback","engine_and_client_certification",
    "data_store_migration_and_rollback","production_authorization",
    "complete_remote_rollback_source","verified_production_publish_adapter",
)
ACTIONS={
    "configure_pass":("commerce.configure",False),
    "configure_product":("commerce.configure",False),
    "read_analytics":("analytics.read",False),
    "create_ad_campaign":("advertising.spend",True),
    "purchase_asset":("asset.spend",True),
}

def command(*args):
    return subprocess.run(args,cwd=ROOT,check=True,capture_output=True,text=True,timeout=30).stdout.strip()

def source_commit():
    commit=command("git","rev-parse","HEAD")
    need(COMMIT.fullmatch(commit),"Invalid source commit")
    need(not command("git","status","--porcelain","--untracked-files=no"),"Tracked checkout modified")
    return commit

def file_record(path):
    need(path.is_file() and path.resolve()==path.absolute(),"Missing or unsafe artifact")
    h,n=file_digest(path,MAX_BUILD)
    need(n>0,"Empty artifact")
    return {"sha256":h,"bytes":n}

def checked_new_dir(path):
    out=Path(path).absolute()
    need(out.resolve()==out and not out.exists() and not out.is_relative_to(ROOT/"games"),"New isolated output directory required")
    out.parent.mkdir(parents=True,exist_ok=True)
    return out

def proof(body):
    return {**body,"receiptDigest":digest(body)}

def verify_receipt(r):
    need(type(r) is dict and r.get("receiptDigest")==digest({k:v for k,v in r.items() if k!="receiptDigest"}),"Receipt digest mismatch")

def validate_build(a,b,commit,rojo):
    need(isinstance(commit,str) and COMMIT.fullmatch(commit),"Source commit")
    need(rojo=="Rojo "+ROJO,"Pinned Rojo required")
    x,y=file_record(a),file_record(b)
    need(x==y,"Nonreproducible build: byte hashes differ")
    return proof({"schemaVersion":1,"project":GAME,"place":PLACE,"sourceCommit":commit,
                  "rojoVersion":ROJO,"artifact":x,"independentBuilds":2,"byteIdentical":True,
                  "evidenceLevel":"offline_build","engineVerified":False,"remoteMutationAuthorized":False})

def rehearsal(root,artifact,commit):
    # This is deliberately a synthetic baseline, not the previous live Place.
    # Reuse R04 CAS and verify actual restored bytes, not a success flag alone.
    source=root/"rehearsal-source";source.mkdir()
    prior=b'<roblox version="4"><External>null</External><External>nil</External></roblox>\n'
    (source/"place.rbxlx").write_bytes(prior)
    store=Store(root/"cas")
    req={"schemaVersion":1,"project":GAME,"sourceCommit":commit,"parent":None,"coverage":"source_only",
         "files":[{"path":"place.rbxlx","role":"source"}]}
    before=store.snapshot(source,req)["snapshotId"]
    shutil.copyfile(artifact,source/"place.rbxlx")
    after=store.snapshot(source,{**req,"parent":before})["snapshotId"]
    need(store.diff(before,after)["changed"]==["place.rbxlx"],"Rehearsal change missing")
    restored=root/"restored-baseline";store.restore(before,restored)
    need((restored/"place.rbxlx").read_bytes()==prior,"Rollback bytes differ")
    restored_candidate=root/"restored-candidate";store.restore(after,restored_candidate)
    need(file_record(restored_candidate/"place.rbxlx")==file_record(artifact),"Candidate restore differs")
    bundle=root/"rollback-rehearsal.zip";export=store.export(after,bundle)
    return proof({"schemaVersion":1,"project":GAME,"sourceCommit":commit,"coverage":"synthetic_offline_baseline",
                  "baselineSnapshotId":before,"candidateSnapshotId":after,"baselineSha256":hashlib.sha256(prior).hexdigest(),
                  "candidateSha256":file_record(artifact)["sha256"],"bundleSha256":export["bundleSha256"],
                  "restoredBoth":True,"remoteRollbackVerified":False,"remoteMutationAuthorized":False})

def build_release(out):
    out=checked_new_dir(out)
    commit=source_commit();rojo=command("rojo","--version")
    games,_=load_all()
    place=next(x for x in games[GAME]["places"] if x["slug"]==PLACE)
    temp=Path(tempfile.mkdtemp(prefix=".release-",dir=out.parent))
    try:
        a=temp/"build-a";b=temp/"build-b"
        build_place(GAME,place,a);build_place(GAME,place,b)
        name=Path(GAME)/(PLACE+".rbxlx")
        receipt=validate_build(a/name,b/name,commit,rojo)
        artifact=temp/"candidate.rbxlx";shutil.copyfile(a/name,artifact)
        roll=rehearsal(temp,artifact,commit)
        need(source_commit()==commit,"Source changed during build")
        for name,data in (("build.json",receipt),("rollback.json",roll)):
            (temp/name).write_bytes(canonical(data)+b"\n")
        shutil.rmtree(a);shutil.rmtree(b)
        shutil.rmtree(temp/"rehearsal-source");shutil.rmtree(temp/"restored-baseline");shutil.rmtree(temp/"restored-candidate")
        shutil.rmtree(temp/"cas")
        manifest=proof({"schemaVersion":1,"project":GAME,"place":PLACE,"sourceCommit":commit,
                        "files":[{"path":n,**file_record(temp/n)} for n in ("build.json","candidate.rbxlx","rollback.json","rollback-rehearsal.zip")],
                        "remoteMutationAuthorized":False})
        (temp/"manifest.json").write_bytes(canonical(manifest)+b"\n")
        need(not out.exists(),"Output appeared during build");os.rename(temp,out)
        return manifest
    finally:
        if temp.exists():shutil.rmtree(temp)

def verify_bundle(root):
    root=Path(root).absolute();need(root.resolve()==root and root.is_dir(),"Unsafe bundle")
    manifest=load(root/"manifest.json");verify_receipt(manifest)
    fields(manifest,("schemaVersion","project","place","sourceCommit","files","remoteMutationAuthorized","receiptDigest"))
    need(manifest["schemaVersion"]==1 and manifest["project"]==GAME and manifest["place"]==PLACE
         and COMMIT.fullmatch(manifest["sourceCommit"]) and manifest["remoteMutationAuthorized"] is False,"Bundle identity")
    files=manifest["files"]
    names=("build.json","candidate.rbxlx","rollback.json","rollback-rehearsal.zip")
    need(type(files) is list and [x["path"] for x in files]==list(names),"Release file list")
    for x in files:
        fields(x,("path","sha256","bytes"))
        need(file_record(scoped_file(root,x["path"]))=={"sha256":x["sha256"],"bytes":x["bytes"]},"Artifact mismatch")
    build=load(root/"build.json");rollback=load(root/"rollback.json")
    for r in (build,rollback):
        verify_receipt(r)
        need(r["project"]==GAME and r["sourceCommit"]==manifest["sourceCommit"] and r["remoteMutationAuthorized"] is False,"Receipt scope")
    need(build["schemaVersion"]==1 and build["place"]==PLACE and build["rojoVersion"]==ROJO and build["independentBuilds"]==2
         and build["byteIdentical"] is True and build["engineVerified"] is False
         and build["artifact"]==file_record(root/"candidate.rbxlx"),"Build receipt mismatch")
    need(rollback["schemaVersion"]==1 and rollback["coverage"]=="synthetic_offline_baseline" and rollback["restoredBoth"] is True
         and rollback["remoteRollbackVerified"] is False and rollback["candidateSha256"]==build["artifact"]["sha256"]
         and rollback["bundleSha256"]==file_record(root/"rollback-rehearsal.zip")["sha256"],"Rollback receipt mismatch")
    # Independently import CAS archive and verify both restored files; the
    # manifest and receipt hashes alone are NOT trusted as a rollback proof.
    with tempfile.TemporaryDirectory(prefix="release-verify-") as d:
        folder=Path(d).resolve();store=Store(folder/"cas")
        store.import_bundle(root/"rollback-rehearsal.zip",rollback["candidateSnapshotId"],rollback["bundleSha256"])
        candidate=store.get_manifest(rollback["candidateSnapshotId"])
        old=store.get_manifest(rollback["baselineSnapshotId"])
        need(candidate["parent"]==rollback["baselineSnapshotId"] and old["parent"] is None
             and candidate["project"]==old["project"]==GAME and candidate["sourceCommit"]==old["sourceCommit"]==manifest["sourceCommit"]
             and candidate["coverage"]==old["coverage"]=="source_only","Rollback snapshot scope")
        for label,snapshot,h in (("candidate",rollback["candidateSnapshotId"],rollback["candidateSha256"]),
                                  ("baseline",rollback["baselineSnapshotId"],rollback["baselineSha256"])):
            dest=folder/label;store.restore(snapshot,dest)
            need(file_record(dest/"place.rbxlx")["sha256"]==h,"Restored digest differs")
    return manifest,build,rollback

def target_scope(environment,games,targets):
    need(environment in ("staging","production"),"Invalid environment")
    try:t=resolve(games,targets,GAME,PLACE,environment)
    except WorkspaceError as exc:
        if "Target is not configured:" not in str(exc):raise
        return None
    return {k:t[k] for k in ("game","place","environment","universeId","placeId","fullPlaceBuildAuthoritative")}

def plan(root,environment,games,targets,baseline=None):
    manifest,build,rollback=verify_bundle(root)
    t=target_scope(environment,games,targets)
    blockers=[]
    if t is None:blockers.append("target_not_provisioned")
    elif not t["fullPlaceBuildAuthoritative"]:blockers.append("full_place_authority_not_established")
    if baseline is not None:
        verify_receipt(baseline)
        fields(baseline,("schemaVersion","target","loadedVersion","stateDigest","coverage","remoteMutationAuthorized","receiptDigest"))
        need(t is not None and baseline["target"]==t and baseline["coverage"]=="structural_only"
             and type(baseline["loadedVersion"]) is int and baseline["loadedVersion"]>=1
             and isinstance(baseline["stateDigest"],str) and HASH.fullmatch(baseline["stateDigest"])
             and baseline["remoteMutationAuthorized"] is False,"Baseline receipt target/coverage mismatch")
    else:blockers.append("no_structural_baseline_receipt")
    # Offline documents are not trusted attestations or operator authority.
    # The existing legacy full-place writer is explicitly blocked for this game.
    blockers.extend(STAGING_REQUIREMENTS if environment=="staging" else PRODUCTION_REQUIREMENTS)
    return proof({"schemaVersion":1,"project":GAME,"place":PLACE,"environment":environment,
                  "sourceCommit":manifest["sourceCommit"],"bundleDigest":manifest["receiptDigest"],
                  "artifactSha256":build["artifact"]["sha256"],"target":t,
                  "baselineReceiptDigest":baseline["receiptDigest"] if baseline else None,
                  "offlineRollbackDigest":rollback["receiptDigest"],"status":"blocked",
                  "blockers":blockers,"offlineEvidenceVerified":True,"remoteRollbackVerified":False,
                  "submissionPolicy":"one_write_then_poll_known_operation; ambiguous_submission_reconcile_no_replay",
                  "remoteMutationAuthorized":False})

def observe(environment):
    # Read-only observation via existing Scene Sync; no saved-place mutation.
    games,targets=load_all();t=resolve(games,targets,GAME,PLACE,environment)
    key=os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY","")
    need(bool(key),"Open Cloud key missing")
    from scene_sync import require_current
    r=require_current(t,key)
    need(str(r["universeId"])==t["universeId"] and str(r["placeId"])==t["placeId"]
         and type(r["loadedVersion"]) is int and r["loadedVersion"]>=1 and HASH.fullmatch(r["stateDigest"]),"Scene Sync scope")
    return proof({"schemaVersion":1,"target":target_scope(environment,games,targets),"loadedVersion":r["loadedVersion"],
                  "stateDigest":r["stateDigest"],"coverage":"structural_only","remoteMutationAuthorized":False})

def commerce(req,games,targets):
    fields(req,("schemaVersion","project","environment","action","objectId","currency","maxSpend"))
    need(req["schemaVersion"]==1 and req["project"]==GAME and req["action"] in ACTIONS,"Commerce scope/action")
    target=target_scope(req["environment"],games,targets)
    scope,spends=ACTIONS[req["action"]]
    if req["objectId"] is not None:normalized_id(req["objectId"],"Object ID")
    if spends:
        need(req["currency"] in ("Robux","USD") and type(req["maxSpend"]) is int and 0<req["maxSpend"]<=1000000,"Explicit maximum spend required")
    else:need(req["currency"] is None and req["maxSpend"]==0 and type(req["maxSpend"]) is int,"Non-spend action must not allocate funds")
    blockers=["separate_operator_permission_required","no_commerce_execution_adapter"]
    if target is None:blockers.append("target_not_provisioned")
    if spends:blockers+=["separate_budget_approval_required","verified_quote_and_total_cost_required"]
    return proof({"schemaVersion":1,"requestDigest":digest(req),"target":target,"permissionDomain":scope,
                  "spendingRequested":spends,"currency":req["currency"],"maxSpend":req["maxSpend"],
                  "status":"blocked","blockers":blockers,"spendAuthorized":False,"remoteMutationAuthorized":False})

def write_new(path,value):
    p=Path(path).absolute();need(p.resolve()==p and not p.is_relative_to(ROOT/"games"),"Isolated evidence output")
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open("xb") as f:f.write(canonical(value)+b"\n")

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("build");q.add_argument("--out",type=Path,required=True)
    q=sub.add_parser("verify");q.add_argument("--bundle",type=Path,required=True)
    q=sub.add_parser("plan");q.add_argument("--bundle",type=Path,required=True);q.add_argument("--baseline",type=Path);q.add_argument("--out",type=Path,required=True)
    q.add_argument("--environment",choices=("staging","production"),required=True)
    q=sub.add_parser("observe");q.add_argument("--environment",choices=("staging","production"),required=True);q.add_argument("--out",type=Path,required=True)
    q=sub.add_parser("commerce");q.add_argument("--request",type=Path,required=True);q.add_argument("--out",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        if a.command=="build":r=build_release(a.out)
        elif a.command=="verify":r,_,_=verify_bundle(a.bundle)
        elif a.command=="observe":r=observe(a.environment);write_new(a.out,r)
        else:
            g,t=load_all()
            r=plan(a.bundle,a.environment,g,t,load(a.baseline) if a.baseline else None) if a.command=="plan" else commerce(load(a.request),g,t)
            write_new(a.out,r)
        print("RELEASE_R18 "+json.dumps(r,ensure_ascii=False,allow_nan=False))
        return 3 if r.get("status")=="blocked" else 0
    except (ValueError,OSError,KeyError,TypeError,WorkspaceError,subprocess.SubprocessError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2
if __name__=="__main__":raise SystemExit(main())
