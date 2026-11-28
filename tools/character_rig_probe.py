"""R15 staging-only structural comparison; never publish or spawn players."""
import argparse
import json
import os
from pathlib import Path
from cloud_tasks import run_task
from deploy import load_all,resolve,WorkspaceError
from scene_sync import compile_task
from spatial_core import canonical,need,number,load
from character_rig import PROFILE,validate
SOURCE=Path(__file__).with_suffix(".luau")
def validate_report(r,target,version,expected):
    need(r.get("schemaVersion")==1 and r.get("universeId")==target["universeId"] and r.get("placeId")==target["placeId"] and r.get("loadedVersion")==version,"Probe identity")
    need(r.get("profileId")==expected["profileId"] and r.get("noPlaceWrites") is True and all(r.get(k) is False for k in ("clientTested","physicsTested","spawnTested")),"Probe scope")
    check=r["fixedCheck"];fixed=r["fixed"]
    need(type(check.get("ok")) is bool and type(check.get("failures")) is list,"Check schema")
    number(r["fixedConstructionSeconds"],0,300);number(r["nativeConstructionSeconds"],0,300)
    passed=(check["ok"] and not check["failures"] and check.get("parts")==expected["bodyParts"]+1 and check.get("motors")==expected["motorJoints"]
        and check.get("sockets")==expected["sockets"] and fixed.get("rigType")=="R15" and fixed.get("animator") is True
        and fixed.get("parts")==expected["bodyParts"]+1 and fixed.get("motors")==expected["motorJoints"])
    native=r.get("native")
    native_ok=r.get("nativeSucceeded") is True and isinstance(native,dict) and native.get("rigType")=="R15" and native.get("parts",0)>=16
    return {**r,"status":"structural_comparison_pass" if passed and native_ok else "structural_comparison_failed",
            "evidenceLevel":"engine_readback","runtimeCertified":False,"remoteMutationAuthorized":False}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game",required=True);p.add_argument("--place",required=True)
    p.add_argument("--read-version",required=True,type=int);p.add_argument("--journal",required=True,type=Path)
    a=p.parse_args(argv)
    try:
        need(a.game=="light-in-the-abyss","Probe requires the game that owns this profile")
        g,t=load_all();target=resolve(g,t,a.game,a.place,"staging")
        key=os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY","")
        need(bool(key) and a.read_version>=1,"Missing key/version")
        cfg=canonical({"universeId":target["universeId"],"placeId":target["placeId"]}).decode()
        src=SOURCE.read_text().replace("__RS_RIG_CONFIG__","[==["+cfg+"]==]")
        compile_task(src)
        r=validate_report(run_task(target["universeId"],target["placeId"],key,src,read_version=a.read_version,journal=a.journal),target,a.read_version,validate(load(PROFILE)))
        print(json.dumps(r,allow_nan=False));return 0 if r["status"]=="structural_comparison_pass" else 3
    except (ValueError,OSError,KeyError,TypeError,WorkspaceError) as exc:
        print(json.dumps({"status":"blocked_or_failed","error":str(exc),"remoteMutationAuthorized":False}));return 2
if __name__=="__main__":raise SystemExit(main())
