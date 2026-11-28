"""Explicit staging-only, version-pinned read-only envelope probe."""
import argparse
import json
import os
from pathlib import Path
from cloud_tasks import run_task
from deploy import load_all,resolve,WorkspaceError
from scene_sync import compile_task
from spatial_core import ROOT

SOURCE=Path(__file__).with_suffix(".luau")

def validate(r,target,version):
    if (r.get("schemaVersion")!=1 or r.get("universeId")!=target["universeId"]
        or r.get("placeId")!=target["placeId"] or r.get("loadedVersion")!=version
        or r.get("noPlaceWrites") is not True or r.get("physicsTested") is not False
        or r.get("clientTested") is not False or r.get("resolution")!=4
        or not isinstance(r.get("readings"),list) or len(r["readings"])!=7
        or not isinstance(r.get("precision"),list) or len(r["precision"])!=7):
        raise WorkspaceError("Envelope report scope/schema mismatch")
    return {**r,"evidenceLevel":"engine_readback","remoteMutationAuthorized":False,
            "allReadProbesPassed":all(x.get("ok") is True for x in r["readings"])}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game",required=True);p.add_argument("--place",required=True)
    p.add_argument("--read-version",type=int,required=True);p.add_argument("--journal",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        g,t=load_all();target=resolve(g,t,a.game,a.place,"staging")
        key=os.environ.get("ROBLOX_OPEN_CLOUD_API_KEY","")
        if not key or a.read_version<1:raise WorkspaceError("Missing key or pinned version")
        source=SOURCE.read_text();compile_task(source)
        result=validate(run_task(target["universeId"],target["placeId"],key,source,read_version=a.read_version,journal=a.journal),target,a.read_version)
        print("SPATIAL_ENVELOPE "+json.dumps(result,ensure_ascii=False))
        return 0 if result["allReadProbesPassed"] else 3
    except (WorkspaceError,ValueError,OSError,KeyError) as exc:
        print(json.dumps({"status":"blocked_or_failed","error":str(exc),"remoteMutationAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
