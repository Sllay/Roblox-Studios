"""RC01 scoped staging adapter. No production, no generic release override."""
import argparse, gzip, io, hashlib, json, os, re, shutil, struct, subprocess, tempfile, urllib.request, urllib.error, urllib.parse
from pathlib import Path
import xml.etree.ElementTree as ET
from l1_certification import script_source,name,unrle
from spatial_core import canonical,digest,need
from terrain_compiler import make_packet,MATERIALS
from deploy import load_all,resolve,_publish_verified_artifact
from scene_sync import require_current,compile_task,capture
from cloud_tasks import run_task
from terrain_native_probe import config,compose,validate_result
from world_repository import file_digest
from release_safety import verify_receipt
U="10769712427";P="85688010648427";VERSION=1
BASE="0b52f3641643afdc4d547d83339161f79b57ed38dfe03eb0dc67ce0aeffa96cd"
PREVIEW="a6418d9b262d4eb89d9bd4c4855258520ca866d8ec57f1867c3067be52532ef0"
PAYLOAD="e9da372bb9afd9c5de92c5e28173474dce006ba18f43ab85f6598aa5dfc30078"
RECEIPT="0ad58e07b195f49cc247f20d7b04c8cf71d7321901e4c0ce763d22b695939f33"
def read(p):return json.loads(Path(p).read_text())
def write(p,v):Path(p).write_bytes(canonical(v)+b"\n")
def target():
    g,t=load_all();v=resolve(g,t,"light-in-the-abyss","main","staging")
    need(v["universeId"]==U and v["placeId"]==P and not v["fullPlaceBuildAuthoritative"],"Wrong RC01 target")
    need(t["light-in-the-abyss"]["environments"]["production"]["universeId"] is None,"Unexpected production")
    return v
def adapt(src,out):
    r=read(src/"receipt.json");verify_receipt(r)
    need(r["receiptDigest"]==RECEIPT and r["previewPayloadDigest"]==PAYLOAD and r["previewChunks"]==188,"Unexpected R09 proof")
    p=src/"L1-studio-preview.rbxlx";need(file_digest(p)[0]==PREVIEW,"Preview hash")
    cfg=read(src/"preview-payload.json")
    need(cfg["payloadDigest"]==PAYLOAD and digest({k:v for k,v in cfg.items() if k!="payloadDigest"})==PAYLOAD and cfg["remoteMutationAuthorized"] is False,"Payload proof")
    tree=ET.parse(p);root=tree.getroot()
    boot=next(i for i in root.iter("Item") if name(i)=="Boot")
    module=next(i for i in root.iter("Item") if name(i)=="L1Preview")
    guard='assert(tostring(game.GameId)=="'+U+'" and tostring(game.PlaceId)=="'+P+'","RC01 staging target only")'
    b=script_source(boot);m=script_source(module)
    old='if not game:GetService("RunService"):IsStudio() then error("L1 preview is Studio-only") end'
    need(b.text.count(old)==1,"Boot guard changed")
    b.text=b.text.replace(old,guard)
    old='assert(RunService:IsStudio(),"L1 preview is Studio-only")'
    need(m.text.count(old)==1,"Preview guard changed")
    m.text=m.text.replace(old,guard)
    m.text=m.text.replace('print("L1_PREVIEW_NATIVE_READBACK_PASS studio_play_only chunks="','workspace:SetAttribute("AbyssRC01Ready",true)\n    print("L1_PREVIEW_NATIVE_READBACK_PASS staging_session chunks="')
    need("AbyssRC01Ready" in m.text and json.loads(m.text.split("[=[",1)[1].split("]=]",1)[0])==cfg,"Embedded data changed")
    out.mkdir(parents=True,exist_ok=False)

    (out/"Boot.generated.luau").write_text(b.text)
    (out/"L1Preview.generated.luau").write_text(m.text)
    write(out/"payload.json",cfg)
    for f in ("Boot.generated.luau","L1Preview.generated.luau"):
        subprocess.run(["luau-compile","--null",str(out/f)],check=True)
    # Use Rojo's serializers directly, never submit hand-rewritten XML.
    project=Path(__file__).resolve().parents[1]/"places/main"
    with tempfile.TemporaryDirectory(prefix="rc01-build-",dir=project.parent) as temp:
        build=Path(temp);shutil.copytree(project,build,dirs_exist_ok=True)
        source=build/"src/ServerScriptService"
        (source/"Boot.server.luau").write_text(b.text)
        (source/"L1Preview.luau").write_text(m.text)
        (build/"src/Workspace/ExplorationLab.model.json").unlink()
        for suffix in ("rbxlx","rbxl"):
            subprocess.run(["rojo","build",str(build/"default.project.json"),"-o",str((out/("candidate."+suffix)).resolve())],check=True)
    compiled=ET.parse(out/"candidate.rbxlx").getroot()
    for expected,source_text in (("Boot",b.text),("L1Preview",m.text)):
        actual=[script_source(i).text for i in compiled.iter("Item") if name(i)==expected]
        need(actual==[source_text],"Rojo source mismatch: "+expected)
    need(not any(name(i)=="ExplorationLab" and i.get("class")=="Model" for i in compiled.iter("Item")),"Lab leaked")
    need((out/"candidate.rbxl").read_bytes().startswith(b"<roblox!"),"Invalid binary signature")
    sha,n=file_digest(out/"candidate.rbxl")
    write(out/"candidate.json",{"sha256":sha,"bytes":n,"previewReceipt":RECEIPT,"payloadDigest":PAYLOAD,"universeId":U,"placeId":P,"format":"rbxl","coverage":"partial_session_generation","fullVoxelCoverage":False,"assetsEmbedded":False})
def verify_baseline(t,key):
    r=require_current(t,key,expected=VERSION)
    need(r["stateDigest"]==BASE and r["loadedVersion"]==VERSION,"Baseline changed; review, no publish")
    roots={v["name"] for v in r["records"].values() if v.get("service")=="Workspace" and len(v.get("path",[]))==1}
    need(roots=={"Camera","Baseplate","Terrain","SpawnLocation"},"Unexpected Workspace roots")
    return r
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def unwrap_backup(data):
    limit=128*1024*1024
    need(len(data)<=limit,"Backup size budget")
    if data.startswith(bytes.fromhex("1f8b")):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
            data=f.read(limit+1)
    elif data.startswith(bytes.fromhex("28b52ffd")):
        import zstandard
        with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data)) as f:
            data=f.read(limit+1)
    need(len(data)<=limit,"Decoded backup size budget")
    return data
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
    path=out/("baseline-v1."+suffix);path.write_bytes(data)
    sha,n=file_digest(path)
    return {"file":path.name,"sha256":sha,"bytes":n,"version":VERSION,"stateDigest":BASE}
def preflight(out):
    t=target();key=os.environ["ROBLOX_OPEN_CLOUD_API_KEY"]
    verify_baseline(t,key);b=backup(key,out)
    cfg=read(out/"payload.json")
    raw=next(unrle(row["runs"]) for row in cfg["chunks"] if any(run[3]>0 for run in row["runs"]))
    packet=make_packet("light-in-the-abyss",[2048,256,2048,2080,288,2080],raw)
    conf=config(t,"roundtrip",packet["bounds"],packet);source=compose(conf);compile_task(source)
    result=run_task(U,P,key,source,read_version=VERSION,journal=out/"native-probe-journal.json")
    proof=validate_result(result,conf,VERSION,"light-in-the-abyss",packet)
    write(out/"native-probe.json",proof)
    need(proof["status"]=="roundtrip_pass" and proof["restored"] and proof["haloUnchanged"],"Native channel probe failed")
    verify_baseline(t,key)
    candidate=read(out/"candidate.json")
    write(out/"preflight.json",{"universeId":U,"placeId":P,"baseline":b,"candidate":candidate,"nativeRoundtrip":"pass","remoteMutationAuthorized":False})
    print("ABYSS_RC01_PREFLIGHT_PASS",json.dumps({"baseline":b,"candidate":candidate}),flush=True)
def publish(out):
    need(os.environ.get("GITHUB_REF")=="refs/heads/main" and os.environ.get("GITHUB_RUN_ATTEMPT")=="1" and os.environ.get("RC01_PUBLISH_APPROVED")=="true","One-shot staging approval required")
    t=target();key=os.environ["ROBLOX_OPEN_CLOUD_API_KEY"]
    p=read(out/"preflight.json");candidate=read(out/"candidate.json")
    need(p["candidate"]==candidate and p["nativeRoundtrip"]=="pass" and p["placeId"]==P and p["universeId"]==U,"Preflight identity")
    b=p["baseline"];need(b["version"]==VERSION and b["stateDigest"]==BASE and b["file"] in ("baseline-v1.rbxl","baseline-v1.rbxlx"),"Backup scope")
    need(file_digest(out/b["file"])==(b["sha256"],b["bytes"]),"Backup changed")
    need(file_digest(out/"candidate.rbxl")==(candidate["sha256"],candidate["bytes"]),"Candidate changed")
    verify_baseline(t,key)
    result=_publish_verified_artifact(t,key,out/"candidate.rbxl",journal=out/"publish-journal.json")
    revision=int(result["revisionId"]);need(revision>VERSION,"Unexpected revision")
    observed=capture(t,key,read_version=revision)
    need(observed["loadedVersion"]==revision,"Readback revision mismatch")
    roots={v["name"] for v in observed["records"].values() if v.get("service")=="Workspace" and len(v.get("path",[]))==1}
    need("StartArea" in roots and "Baseplate" not in roots and "ExplorationLab" not in roots,"Published scene mismatch")
    write(out/"published-inventory.json",observed)
    write(out/"publication.json",{"universeId":U,"placeId":P,"version":revision,"published":True,"stateDigest":observed["stateDigest"],"candidate":candidate,"nativeRoundtrip":"pass","clientVerified":False,"runtimeTerrainVerified":False,"url":"https://www.roblox.com/games/"+P})
    print("ABYSS_RC01_PUBLISHED",json.dumps(read(out/"publication.json")),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("mode",choices=["adapt","preflight","publish"]);a.add_argument("--out",type=Path,required=True);a.add_argument("--source",type=Path)
    p=a.parse_args()
    if p.mode=="adapt":adapt(p.source,p.out)
    elif p.mode=="preflight":preflight(p.out)
    else:publish(p.out)
