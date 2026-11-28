"""R08 version-pinned native read or explicitly approved unsaved roundtrip in staging."""
import argparse
import json
import os
from pathlib import Path
import math
from cloud_tasks import run_task
from deploy import load_all,resolve,WorkspaceError
from scene_sync import compile_task
from spatial_core import canonical,need
from terrain_compiler import CODES,MATERIALS,make_packet,decode,grid_bounds,read_packet,compare

SOURCE=Path(__file__).with_suffix(".luau")
LIMIT=4096

def config(target,mode,b,packet=None):
    b,n=grid_bounds(b)
    need(math.prod(n)<=LIMIT,"Native lab voxel budget")
    need(target["environment"]=="staging" and mode in ("read","roundtrip"),"Staging-only probe")
    cfg={"universeId":target["universeId"],"placeId":target["placeId"],"mode":mode,"bounds":list(b)}
    if mode=="roundtrip":
        d=decode(packet)
        need(packet["bounds"]==list(b) and packet["evidenceLevel"]=="offline_compiled","Expected compiled packet")
        need(all(-127996<=x<=127996 for x in b),"Lab halo outside documented envelope")
        cfg["rows"]=[[MATERIALS[d[i]],d[i+1],d[i+2]] for i in range(0,len(d),3)]
    return cfg

def compose(cfg):
    payload=canonical(cfg).decode()
    src=SOURCE.read_text()
    need(src.count("__RS_VOXEL_CONFIG__")==1,"Configuration marker")
    for n in range(1,16):
        eq="="*n
        if "]"+eq+"]" not in payload:return src.replace("__RS_VOXEL_CONFIG__","["+eq+"["+payload+"]"+eq+"]")
    raise ValueError("Config encoding")

def validate_result(r,cfg,version,world_id,expected=None):
    need(r.get("schemaVersion")==1 and r.get("loadedVersion")==version and all(r.get(k)==cfg[k] for k in ("universeId","placeId","mode","bounds")),"Native report identity")
    need(r.get("saved") is False and r.get("published") is False,"Unexpected persistence")
    if cfg["mode"]=="roundtrip":
        if not (r.get("attemptSucceeded") is True and r.get("restored") is True and r.get("haloUnchanged") is True and r.get("noSessionWrites") is False):
            return {"status":"roundtrip_failed","evidenceLevel":"engine_readback","report":r,"remoteMutationAuthorized":False}
    else:need(r.get("noSessionWrites") is True,"Read-only report")
    _,n=grid_bounds(cfg["bounds"])
    rows=r["rows"];need(type(rows) is list and len(rows)==math.prod(n),"Native row count")
    data=bytearray()
    for v in rows:
        need(type(v) is list and len(v)==3 and v[0] in CODES and all(type(x) is int and 0<=x<=255 for x in v[1:]),"Unsupported native material/channel (custom slots not covered)")
        data.extend((CODES[v[0]],v[1],v[2]))
    packet=make_packet(world_id,cfg["bounds"],data,evidence="engine_readback")
    out={"status":"observed","evidenceLevel":"engine_readback","packet":packet,"loadedVersion":version,
         "saved":False,"published":False,"remoteMutationAuthorized":False}
    if expected is not None:
        c=compare(expected,packet)
        passed=c["maxSolidError"]<=2/255 and c["maxLiquidError"]<=2/255 and c["materialDifferences"]==0
        out.update(status="roundtrip_pass" if passed else "roundtrip_failed",comparison=c,restored=True,haloUnchanged=True,writeSeconds=r.get("writeSeconds"))
    return out

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game",required=True);p.add_argument("--place",required=True)
    p.add_argument("--read-version",type=int,required=True);p.add_argument("--journal",type=Path,required=True)
    p.add_argument("--world-id",required=True)
    sub=p.add_subparsers(dest="mode",required=True)
    rd=sub.add_parser("read");rd.add_argument("--bounds",type=int,nargs=6,required=True)
    rt=sub.add_parser("roundtrip");rt.add_argument("--packet",type=Path,required=True);rt.add_argument("--confirm-unsaved-lab",action="store_true")
    a=p.parse_args(argv)
    try:
        g,t=load_all();target=resolve(g,t,a.game,a.place,"staging")
        key=os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY","")
        need(bool(key) and a.read_version>=1,"Missing key or pinned version")
        from spatial_core import ident
        ident(a.world_id)
        expected=None
        if a.mode=="roundtrip":
            need(a.confirm_unsaved_lab,"Explicit isolated session mutation confirmation required")
            expected=read_packet(a.packet)
            need(expected["worldId"]==a.world_id,"World identity")
            b=expected["bounds"]
        else:b=a.bounds
        cfg=config(target,a.mode,b,expected);src=compose(cfg);compile_task(src)
        r=run_task(target["universeId"],target["placeId"],key,src,read_version=a.read_version,journal=a.journal)
        out=validate_result(r,cfg,a.read_version,a.world_id,expected)
        print("NATIVE_VOXEL "+json.dumps(out,ensure_ascii=False))
        return 3 if out["status"]=="roundtrip_failed" else 0
    except (ValueError,OSError,KeyError,TypeError,WorkspaceError) as exc:
        print(json.dumps({"status":"blocked_or_failed","error":str(exc),"remoteMutationAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
