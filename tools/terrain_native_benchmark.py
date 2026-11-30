"""Bounded disposable native benchmark extending R08 probe; explicit approval.
Reuses version pin, target resolver, compiler and exclusive cloud-task journal.
"""
import argparse,gzip,hashlib,itertools,json,math,os
from pathlib import Path
from cloud_tasks import run_task,atomic_json
from deploy import load_all,resolve
from scene_sync import compile_task
from spatial_core import canonical,need,digest
from terrain_compiler import decode,CODES
SOURCE=Path(__file__).with_suffix(".luau")
FIELD="f8cbc3465cec6e00c5e3c71cf64d68ab05561230c7e08eaa52786dd2244a73bc"
MODEL="8deac4144a53686ca2d978e14af14e6fab7326bc09b994d7114c48261171e65a"
MODES=("split","grouped","mixed")
UNIVERSE="10769712427"
PLACE="85688010648427"

def encode(values):
    parts=[]
    for v,g in itertools.groupby(values):
        count=sum(1 for _ in g)
        while count:
            n=min(count,65535);parts.append(f"{n:04x}{v:02x}");count-=n
    result="".join(parts)
    need(b"".join(bytes([int(result[i+4:i+6],16)])*int(result[i:i+4],16) for i in range(0,len(result),6))==values,"RLE roundtrip")
    return result

def select_packet(bridges):
    receipt=json.loads((bridges/"receipt.json").read_text())
    need(receipt["fieldDigest"]==FIELD and receipt["nativeModel"]["fileSha256"]==MODEL and
         receipt["bridgeCount"]==8 and receipt["blockedWalkingSamples"]==receipt["deepDeckBodyOverlapSamples"]==0 and
         receipt["regionalCoverage"]["archiveVerified"],"Unapproved bridge source")
    index=json.loads((bridges/"bridge-region-index.json").read_text());expected={tuple(r["key"]):r for r in index}
    best=None;seen=set()
    with gzip.open(bridges/"bridge-region-packets.jsonl.gz","rb") as stream:
        for line in stream:
            packet=json.loads(line);raw=decode(packet)
            k=tuple(v//128 for v in packet["bounds"][:3]);r=expected[k]
            need(k not in seen and packet["payloadSha256"]==r["payloadSha256"] and packet["packetDigest"]==r["packetDigest"],"Packet index mismatch")
            seen.add(k);need(packet["dimensions"]==[32,32,32] and packet["worldId"]=="light-in-the-abyss","Benchmark sample scope")
            occ=raw[1::3]
            if 0 not in occ or 255 not in occ:continue
            need(not any(raw[2::3]) and all(m==(CODES["Rock"] if s else 0) for m,s in zip(raw[::3],occ)),"Mixed dry Rock/Air only")
            partial=sum(0<v<255 for v in occ)
            if best is None or partial>best[0]:
                best=(partial,packet,occ)
    need(seen==set(expected) and len(seen)==201 and best is not None and best[0]>0,"Missing verified mixed region")
    _,packet,occ=best
    return {"runs":encode(occ),"sourcePayloadSha256":packet["payloadSha256"],
            "sourceBounds":packet["bounds"],"sourcePacketDigest":packet["packetDigest"]}

def cfg_for(mode,mixed):
    need(mode in MODES,"Mode")
    cfg={"universeId":UNIVERSE,"placeId":PLACE,"mode":mode}
    if mode=="mixed":cfg.update(mixed)
    else:cfg["sourcePayloadSha256"]=hashlib.sha256(bytes((CODES["Rock"],255,0))*64**3).hexdigest()
    return cfg

def compose(cfg):
    payload=canonical(cfg).decode();src=SOURCE.read_text()
    need(src.count("__RS_BENCHMARK_CONFIG__")==1 and "]=]" not in payload,"Configuration marker")
    result=src.replace("__RS_BENCHMARK_CONFIG__","[=["+payload+"]=]")
    need(len(result.encode())<=150000,"Bounded cloud script size")
    compile_task(result)
    return result

def verify(r,cfg,version):
    n=32 if cfg["mode"]=="mixed" else 64
    need(r.get("schemaVersion")==1 and r.get("loadedVersion")==version and all(r.get(k)==cfg[k] for k in ("mode","universeId","placeId","sourcePayloadSha256")),"Benchmark identity")
    need(r.get("labOrigin")==[8192,8192,8192] and r.get("cellCount")==n**3 and r.get("haloCellCount")== (n+2)**3-n**3,"Lab bounds")
    need(r.get("saved") is False and r.get("published") is False and r.get("clientVerified") is False,"Unexpected scope")
    need(r.get("preflightEmpty") is True and r.get("attemptSucceeded") is True and r.get("attempted") is True and r.get("restored") is True,"Native benchmark/restore failed")
    checks=r["checks"];need(all(checks[k]==0 for k in ("solidBad","haloBad","materialBad","liquidBad")) and 0<=checks["maxSolidError"]<=2,"Native readback mismatch")
    def metric(v):return type(v) in (int,float) and math.isfinite(v) and v>=0
    need(len(r["writeCalls"])==(8 if cfg["mode"]=="split" else 1) and all(metric(v) for v in r["writeCalls"]),"Write timings")
    need(all(metric(r["timings"][k]) for k in ("prepare","write","readback","restoreAndVerify")),"Phase timings")
    need(all(metric(r["measurements"][k]["luaHeapKiB"]) for k in ("before","prepared","written","readback","restored")),"Heap measurement")
    return {**r,"evidenceLevel":"engine_readback","memoryIsPhaseSampleNotPeak":True,"fullWorldMaterialized":False,"remoteMutationAuthorized":False}

def main():
    a=argparse.ArgumentParser();a.add_argument("--bridges",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
    a.add_argument("--mode",choices=MODES);a.add_argument("--read-version",type=int,default=3);a.add_argument("--confirm-unsaved-lab",action="store_true")
    p=a.parse_args();p.out.mkdir(parents=True,exist_ok=False)
    mixed=select_packet(p.bridges)
    modes=(p.mode,) if p.mode else MODES
    for mode in modes:
        cfg=cfg_for(mode,mixed);source=compose(cfg)
        if not p.confirm_unsaved_lab:
            print("NATIVE_BENCHMARK_PREPARED",json.dumps({"mode":mode,"sourceBytes":len(source.encode()),"payloadSha256":cfg["sourcePayloadSha256"],"sourceBounds":cfg.get("sourceBounds"),"nativeExecuted":False}),flush=True)
            continue
        need(p.mode is not None and p.read_version==3,"Explicit single pinned v3 lab per attempt")
        g,t=load_all();target=resolve(g,t,"light-in-the-abyss","main","staging")
        need(target["universeId"]==UNIVERSE and target["placeId"]==PLACE and target["environment"]=="staging","Target identity")
        key=os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY","");need(bool(key),"Missing key")
        raw=run_task(UNIVERSE,PLACE,key,source,read_version=p.read_version,journal=p.out/"journal.json")
        atomic_json(p.out/"raw.json",raw)
        result=verify(raw,cfg,p.read_version);atomic_json(p.out/"receipt.json",result)
        print("NATIVE_BENCHMARK",json.dumps(result),flush=True)
if __name__=="__main__":main()
