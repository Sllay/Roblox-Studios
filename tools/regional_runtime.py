"""R17: bounded multi-core delta journal/replay and explicit conflict-safe baseline migration.
No native terrain writes. Uses R08 packet/patch semantics, not another voxel encoder.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from spatial_core import ROOT,STEP,canonical,digest,fields,ident,need,overlaps,contains,bounds,unique
from terrain_compiler import decode,patch,apply_patch,make_packet,valid_cell,read_packet
MAX_CORES=64
MAX_ENTRIES=128
MAX_CHANGES=65536
MAX_BYTES=32*1024*1024

def core_map(packets):
    need(type(packets) is list and 1<=len(packets)<=MAX_CORES,"Core count")
    out={};world=None;total=0
    for p in packets:
        total+=len(decode(p));need(total<=MAX_BYTES,"Core payload budget");b=tuple(p["bounds"])
        need(not any(overlaps(b,q) for q in out),"Overlapping core ownership")
        if world is None:world=p["worldId"]
        need(world==p["worldId"],"World mismatch")
        out[b]=p
    return out,world

def baseline(packets):
    cores,world=core_map(packets)
    rows=[{"bounds":list(b),"payloadSha256":p["payloadSha256"]} for b,p in sorted(cores.items())]
    return cores,world,rows

def build(packets,world_version,changes,protected=()):
    ident(world_version);cores,world,rows=baseline(packets)
    need(type(changes) is list and len(changes)<=MAX_ENTRIES,"Delta count")
    need(type(protected) in (list,tuple) and len(protected)<=128,"Protected bounds count")
    protected=[list(bounds(b,True)) for b in protected]
    header={"schemaVersion":1,"worldId":world,"worldVersion":world_version,"baseline":rows,"protectedBounds":protected,
            "remoteMutationAuthorized":False}
    prev=digest(header);entries=[];ids=set();total=0
    for i,c in enumerate(changes,1):
        fields(c,("operationId","patch"));oid=ident(c["operationId"]);need(oid not in ids,"Duplicate operation");ids.add(oid)
        p=c["patch"];b=tuple(p["bounds"]);need(b in cores,"Unknown core")
        before=cores[b];after=apply_patch(before,p)
        need(p["changes"],"Empty delta")
        total+=len(p["changes"]);need(total<=MAX_CHANGES,"Change budget")
        n=before["dimensions"]
        for row in p["changes"]:
            q=row["index"];x=q//(n[1]*n[2]);y=(q//n[2])%n[1];z=q%n[2]
            low=[b[0]+x*STEP,b[1]+y*STEP,b[2]+z*STEP];box=low+[t+STEP for t in low]
            need(not any(overlaps(box,r) for r in protected),"Protected terrain change")
            # Compiled deltas obey capacity; never silently remove water for an edit.
            m,s,l=valid_cell(row["after"]);need(s+l<=255,"Solid/liquid capacity")
        body={"sequence":i,"operationId":oid,"previousDigest":prev,"patch":p}
        entry={**body,"entryDigest":digest(body)};entries.append(entry);prev=entry["entryDigest"];cores[b]=after
    result={**header,"entries":entries,"headDigest":prev,"changeCount":total}
    need(len(canonical(result))<=MAX_BYTES,"Delta journal byte budget")
    return {**result,"journalDigest":digest(result)},[p for _,p in sorted(cores.items())]

def replay(packets,journal):
    fields(journal,("schemaVersion","worldId","worldVersion","baseline","protectedBounds","remoteMutationAuthorized","entries","headDigest","changeCount","journalDigest"))
    need(journal["schemaVersion"]==1 and journal["remoteMutationAuthorized"] is False,"Journal scope")
    need(type(journal["entries"]) is list and len(journal["entries"])<=MAX_ENTRIES,"Delta count")
    built,after=build(packets,journal["worldVersion"],[{"operationId":e["operationId"],"patch":e["patch"]} for e in journal["entries"]],journal["protectedBounds"])
    need(built==journal,"Journal chain/baseline mismatch")
    return after

def reverse(packets,journal,baseline_packets):
    expected=replay(baseline_packets,journal)
    current,world,rows=baseline(packets);_,expected_world,wanted=baseline(expected)
    need(world==expected_world and rows==wanted,"Reverse baseline mismatch")
    for e in reversed(journal["entries"]):
        p=e["patch"];b=tuple(p["bounds"]);current[b]=apply_patch(current[b],p,reverse=True)
    _,_,rows=baseline(list(current.values()));_,_,original=baseline(baseline_packets)
    need(rows==original,"Reverse result mismatch")
    return [p for _,p in sorted(current.items())]

def migrate(old_base,journal,new_base,new_version):
    # Rebase only if every touched cell still satisfies its exact prior triple.
    # Unrelated new baseline changes survive. No guessing across topology changes.
    replay(old_base,journal);ident(new_version)
    need(new_version!=journal["worldVersion"],"Migration needs a new world version")
    cores,world,rows=baseline(new_base)
    need(world==journal["worldId"] and [x["bounds"] for x in rows]==[x["bounds"] for x in journal["baseline"]],"Migration requires identical core layout")
    changes=[]
    for e in journal["entries"]:
        p=e["patch"];b=tuple(p["bounds"]);before=cores[b];data=bytearray(decode(before))
        for c in p["changes"]:
            i=c["index"]*3
            need(list(data[i:i+3])==c["before"],"Delta migration conflict; preserve both baselines and review")
            data[i:i+3]=bytes(valid_cell(c["after"]))
        after=make_packet(world,b,data,evidence="offline_patched")
        changes.append({"operationId":e["operationId"],"patch":patch(before,after)});cores[b]=after
    return build(new_base,new_version,changes,journal["protectedBounds"])

def read_json(path):
    with Path(path).open("rb") as f:raw=f.read(MAX_BYTES+1)
    need(len(raw)<=MAX_BYTES,"Input byte budget")
    return json.loads(raw,object_pairs_hook=unique)

def lab():
    b=[0,0,0,16,16,16];data=bytes([0,0,0]*64);base=make_packet("runtime-lab",b,data)
    a=bytearray(data);a[0:3]=bytes([1,255,0]);first=make_packet("runtime-lab",b,a)
    a[3:6]=bytes([0,0,128]);second=make_packet("runtime-lab",b,a)
    journal,after=build([base],"v1",[{"operationId":"place-rock","patch":patch(base,first)},{"operationId":"add-water","patch":patch(first,second)}],[[12,12,12,16,16,16]])
    need(decode(replay([base],journal)[0])==decode(second),"Replay")
    need(decode(reverse(after,journal,[base])[0])==data,"Inverse")
    new=bytearray(data);new[-3:]=bytes([2,255,0]);newbase=make_packet("runtime-lab",b,new)
    migrated,out=migrate([base],journal,[newbase],"v2")
    need(decode(out[0])[-3:]==bytes([2,255,0]) and decode(out[0])[:6]==decode(second)[:6],"Migration preserves new baseline")
    return {"deltaEntries":len(journal["entries"]),"deltaChanges":journal["changeCount"],"journalDigest":journal["journalDigest"],
            "migrationDigest":migrated["journalDigest"],"inverseVerified":True,"untouchedNewBaselinePreserved":True}

def receipt():
    vm=shutil.which("luau");need(vm is not None,"Official Luau VM required")
    result=subprocess.run([vm,str(ROOT/"tests/luau/regional_runtime.luau")],cwd=ROOT,capture_output=True,text=True,check=True,timeout=45)
    m=re.search(r"^REGIONAL_RUNTIME_PASS assertions=(\d+) players=12 iterations=100 activeTotal=(\d+) seconds=([0-9.eE+-]+) engineVerified=false$",result.stdout,re.M)
    need(m is not None and int(m[1])>=1300,"Runtime proof")
    paths=["packages/roblox-common/src/RegionalRuntimeCore.luau","tests/luau/regional_runtime.luau","tools/regional_runtime.py"]
    body={"schemaVersion":1,"assertions":int(m[1]),"benchmark":{"players":12,"iterations":100,"totalActiveRegions":int(m[2]),"cpuSeconds":float(m[3])},
          "deltas":lab(),"sources":[{"path":p,"sha256":hashlib.sha256((ROOT/p).read_bytes()).hexdigest()} for p in paths],
          "engineVerified":False,"datastoreVerified":False,"clientVerified":False,"remoteMutationAuthorized":False}
    return {**body,"receiptDigest":digest(body)}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("lab");q.add_argument("--out",type=Path,required=True)
    for name in ("build","replay","migrate","reverse"):
        q=sub.add_parser(name);q.add_argument("--base",type=Path,action="append",required=True);q.add_argument("--out",type=Path,required=True)
        if name=="build":q.add_argument("--changes",type=Path,required=True);q.add_argument("--world-version",required=True)
        else:q.add_argument("--journal",type=Path,required=True)
        if name=="migrate":q.add_argument("--new-base",type=Path,action="append",required=True);q.add_argument("--new-version",required=True)
        if name=="reverse":q.add_argument("--current",type=Path,action="append",required=True)
    a=p.parse_args(argv)
    try:
        need(not a.out.exists() and not a.out.resolve().is_relative_to(ROOT/"games"),"New isolated output required")
        if a.command=="lab":r=receipt()
        else:
            need(len(a.base)<=MAX_CORES,"Core count");base=[read_packet(x) for x in a.base]
            if a.command=="build":
                req=read_json(a.changes);fields(req,("changes","protectedBounds"))
                j,after=build(base,a.world_version,req["changes"],req["protectedBounds"]);r={"journal":j,"packets":after}
            elif a.command=="replay":r={"packets":replay(base,read_json(a.journal))}
            elif a.command=="reverse":r={"packets":reverse([read_packet(x) for x in a.current],read_json(a.journal),base)}
            else:
                j,after=migrate(base,read_json(a.journal),[read_packet(x) for x in a.new_base],a.new_version);r={"journal":j,"packets":after}
        raw=canonical(r);need(len(raw)<=MAX_BYTES,"Output byte budget");a.out.parent.mkdir(parents=True,exist_ok=True)
        with a.out.open("xb") as f:f.write(raw+b"\n")
        print("REGIONAL_R17_PASS "+json.dumps(r if a.command=="lab" else {"sha256":hashlib.sha256(raw).hexdigest(),"remoteMutationAuthorized":False}))
        return 0
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2
if __name__=="__main__":raise SystemExit(main())
