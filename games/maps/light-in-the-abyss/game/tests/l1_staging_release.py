"""One-shot L1 full candidate staging adapter; explicitly pinned RC01 v2 baseline.
Reuses RC01's checked binary backup envelope and existing publish transport;
the historical RC01 workflow remains untouched. Never targets production.
"""
import argparse,json,os,struct,urllib.request,urllib.parse,shutil
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from rc01_release import target,NoRedirect,unwrap_backup,U,P,read,write
from spatial_core import need,canonical,digest
from world_repository import file_digest
from release_safety import verify_receipt
from scene_sync import require_current,compile_task,capture,state_path,sha as scene_sha
from terrain_compiler import make_packet
from terrain_native_probe import config,compose,validate_result
from cloud_tasks import run_task
from deploy import _publish_verified_artifact
VERSION=2
BASE="3bf92e17f844ac1bc9de398844da677c86ee8a35799642845ca44a05fe4e2c4d"
CANDIDATE={"sha256":"d101767ce4d2a91bdce2b28e3b331e11a37670a27c624fda0a7d5d631bacc854","bytes":2279245}
ENV_RECEIPT="8416178a2c4a6436db2b5902401ac829452ae3a96bc441081cfd957f47f1ad0d"
RECOVERY_SHA="7f8b6280c3533fd6013732457746d42275ae2aaa4cca4a2e7ef49fd025d46444"
def identity(t,key):
    local=read(state_path(t))
    need(local["universeId"]==U and local["placeId"]==P,"Wrong checked-in Scene Sync target")
    need(local["loadedVersion"]==VERSION and local["stateDigest"]==BASE,"Stale release checkout: synchronize authoritative v2 Scene Sync baseline from main")
    need(scene_sha(local["records"])==BASE,"Checked-in baseline integrity failure")
    r=require_current(t,key,expected=VERSION)
    need(r["stateDigest"]==BASE,"Unexpected staging digest; reconcile")
    roots={v["name"] for v in r["records"].values() if v.get("service")=="Workspace" and len(v.get("path",[]))==1}
    need(roots=={"Camera","StartArea","Terrain"},"Unexpected staging roots")
    return r
def record(path):
    h,n=file_digest(path);return {"sha256":h,"bytes":n}
def candidate(src,recovery,out):
    r=read(src/"receipt.json");verify_receipt(r)
    rel=read(recovery/"receipt.json");verify_receipt(rel)
    need(r["receiptDigest"]==ENV_RECEIPT==rel["environmentReceiptDigest"],"Wrong environment receipt")
    need(rel["independentRestoreVerified"] and rel["candidate"]==CANDIDATE and rel["bundleSha256"]==RECOVERY_SHA,"Wrong recovery evidence")
    need(file_digest(recovery/"l1-candidate-recovery.zip")[0]==RECOVERY_SHA,"Recovery bundle changed")
    need(r["candidate"]["rbxl"]==CANDIDATE and record(src/"l1-full-environment.rbxl")==CANDIDATE,"Wrong candidate")
    expected={"l1-full-environment.rbxl","l1-full-environment.rbxlx","receipt.json","environment.npz","tiles.json","ecology.json","hydrology.json","waterfalls.json"}
    need({v["path"] for v in rel["files"]}==expected and len(rel["files"])==len(expected),"Recovery file list")
    for row in rel["files"]:
        need(record(src/row["path"])=={"sha256":row["sha256"],"bytes":row["bytes"]},"Recovery source mismatch: "+row["path"])
    need(record(src/"environment.npz")=={"sha256":"f7aee5d6e37a30b8c75218c202129f15de3d571f203e10117f8aa89f215efc7b","bytes":482007},"Approved voxel source changed")
    need(r["knownCells"]==50331648 and r["ecology"]["embeddedModels"]==5000 and r["candidate"]["nativeCharacter"]["compiledSourceVerified"],"Incomplete L1")
    need(r["restoredAllChannels"] and r["approvedBaselineRestored"] and not r["remoteMutationAuthorized"],"Invalid offline evidence")
    out.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(src/"l1-full-environment.rbxl",out/"candidate.rbxl")
    write(out/"candidate.json",CANDIDATE)
    return r
def backup(key,out):
    opener=urllib.request.build_opener(NoRedirect())
    endpoint=f"https://apis.roblox.com/asset-delivery-api/v1/assetId/{P}/version/{VERSION}"
    with opener.open(urllib.request.Request(endpoint,headers={"x-api-key":key,"Accept":"application/json","Accept-Encoding":"identity"}),timeout=60) as res:
        data=unwrap_backup(res.read(128*1024*1024+1))
    if data.lstrip().startswith(b"{"):
        meta=json.loads(data);url=meta.get("location")
        if not url:
            rows=meta.get("locations") or [];url=rows[0].get("location") if rows else None
        parsed=urllib.parse.urlparse(url or "")
        need(parsed.scheme=="https" and parsed.hostname and (parsed.hostname.endswith(".rbxcdn.com") or parsed.hostname=="rbxcdn.com"),"Unapproved backup CDN")
        with opener.open(urllib.request.Request(url,headers={"Accept-Encoding":"identity"}),timeout=120) as res:data=unwrap_backup(res.read(128*1024*1024+1))
    need(32<len(data)<=128*1024*1024,"Backup size")
    if data.startswith(b"<roblox!"):
        # Verify complete binary envelope/chunks (not a structural snapshot).
        import lz4.block,zstandard
        pos=32;ended=False
        while pos+16<=len(data):
            tag,compressed,size,_=struct.unpack_from("<4sIII",data,pos);pos+=16
            length=compressed or size;need(size<=128*1024*1024 and pos+length<=len(data),"Truncated backup")
            raw=data[pos:pos+length];pos+=length
            if compressed:raw=zstandard.ZstdDecompressor().decompress(raw,max_output_size=size) if raw.startswith(b"\x28\xb5\x2f\xfd") else lz4.block.decompress(raw,uncompressed_size=size)
            need(len(raw)==size,"Backup chunk mismatch")
            if tag==b"END\x00":ended=True;break
        need(ended and pos==len(data),"Incomplete backup")
        suffix="rbxl"
    else:
        try:root=ET.fromstring(data)
        except ET.ParseError as exc:
            raise ValueError("Unrecognized backup format; bytes="+str(len(data))+" signature="+data[:8].hex()) from exc
        need(root.tag=="roblox" and any(i.get("class")=="Workspace" for i in root.iter("Item")) and any(i.get("class")=="Terrain" for i in root.iter("Item")),"Invalid backup XML");suffix="rbxlx"
    path=out/("baseline-v2."+suffix);path.write_bytes(data)
    sha,n=file_digest(path)
    return {"file":path.name,"sha256":sha,"bytes":n,"version":VERSION,"stateDigest":BASE}

def packet(src):
    with np.load(src/"environment.npz",allow_pickle=False) as f:
        s,m,l=(f[k] for k in ("solid","material","liquid"))
        need(s.shape==m.shape==l.shape==(512,192,512) and s.dtype==m.dtype==l.dtype==np.uint8,"Native source grid")
        wet=np.argwhere(l>0)
        need(len(wet)>0,"Missing water")
        q=tuple(slice(max(0,min(int(v)-3,n-8)),max(0,min(int(v)-3,n-8))+8) for v,n in zip(wet[0],s.shape))
        a=np.stack((m[q],s[q],l[q]),axis=-1)
        need(a.shape==(8,8,8,3) and a[:,:,:,1].any() and a[:,:,:,2].any(),"Mixed channel sample")
        return make_packet("light-in-the-abyss",[2048,256,2048,2080,288,2080],a.tobytes())

def preflight(src,recovery,out):
    candidate(src,recovery,out)
    t=target();key=os.environ["ROBLOX_OPEN_CLOUD_API_KEY"]
    identity(t,key);b=backup(key,out)
    p=packet(src);cfg=config(t,"roundtrip",p["bounds"],p)
    source=compose(cfg);compile_task(source)
    result=run_task(U,P,key,source,read_version=VERSION,journal=out/"native-probe-journal.json")
    proof=validate_result(result,cfg,VERSION,"light-in-the-abyss",p)
    write(out/"native-probe.json",proof)
    need(proof["status"]=="roundtrip_pass" and proof["restored"] and proof["haloUnchanged"],"Native roundtrip failed")
    identity(t,key)
    write(out/"preflight.json",{"universeId":U,"placeId":P,"baseline":b,"candidate":CANDIDATE,"nativeRoundtrip":"pass","remoteMutationAuthorized":False})
    print("ABYSS_L1_PREFLIGHT_PASS",json.dumps(read(out/"preflight.json")),flush=True)

def publish(out):
    need(os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("L1_STAGING_APPROVED")=="true","Exact one-shot staging approval required")
    t=target();key=os.environ["ROBLOX_OPEN_CLOUD_API_KEY"]
    p=read(out/"preflight.json");b=p["baseline"];proof=read(out/"native-probe.json")
    need(p["universeId"]==U and p["placeId"]==P and p["candidate"]==CANDIDATE and p["nativeRoundtrip"]=="pass","Preflight identity")
    need(proof["status"]=="roundtrip_pass" and proof["restored"] and proof["haloUnchanged"],"Native proof")
    need(b["version"]==VERSION and b["stateDigest"]==BASE and b["file"] in ("baseline-v2.rbxl","baseline-v2.rbxlx"),"Backup scope")
    need(record(out/b["file"])=={"sha256":b["sha256"],"bytes":b["bytes"]},"Backup changed")
    need(record(out/"candidate.rbxl")==CANDIDATE,"Candidate changed")
    identity(t,key)
    result=_publish_verified_artifact(t,key,out/"candidate.rbxl",journal=out/"publish-journal.json")
    revision=int(result["revisionId"]);need(revision>VERSION,"Unexpected revision")
    observed=capture(t,key,read_version=revision)
    need(observed["loadedVersion"]==revision,"Published revision mismatch")
    roots={v["name"] for v in observed["records"].values() if v.get("service")=="Workspace" and len(v.get("path",[]))==1}
    need("StartArea" in roots and "Baseplate" not in roots and "ExplorationLab" not in roots,"Published scene mismatch")
    write(out/"published-inventory.json",observed)
    write(out/"publication.json",{"universeId":U,"placeId":P,"version":revision,"published":True,
         "stateDigest":observed["stateDigest"],"candidate":CANDIDATE,"nativeRoundtrip":"pass",
         "runtimeTerrainVerified":False,"clientVerified":False,"url":"https://www.roblox.com/games/"+P})
    print("ABYSS_L1_PUBLISHED",json.dumps(read(out/"publication.json")),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("mode",choices=["preflight","publish"]);a.add_argument("--out",type=Path,required=True)
    a.add_argument("--source",type=Path);a.add_argument("--recovery",type=Path)
    p=a.parse_args()
    if p.mode=="preflight":preflight(p.source,p.recovery,p.out)
    else:publish(p.out)
