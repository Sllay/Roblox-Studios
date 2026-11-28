"""R16 portable Luau motion assertions and reproducible evidence; no engine claims."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
from spatial_core import ROOT,need,digest
TEST=ROOT/"tests/luau/character_motion.luau"
SOURCES=[
    "packages/roblox-common/src/CharacterMotionCore.luau",
    "games/maps/light-in-the-abyss/game/places/main/src/ServerScriptService/MotionServer.luau",
    "games/maps/light-in-the-abyss/game/places/main/src/StarterPlayer/StarterPlayerScripts/MotionClient.client.luau",
    "games/maps/light-in-the-abyss/game/places/main/src/ReplicatedStorage/FootstepProfile.luau",
    "tests/luau/character_motion.luau",
]
def receipt():
    vm=shutil.which("luau");need(vm is not None,"Pinned official Luau VM required")
    r=subprocess.run([vm,str(TEST)],cwd=ROOT,capture_output=True,text=True,check=True,timeout=30)
    matches=re.findall(r"^MOTION_CORE_PASS assertions=(\d+) states=8 engineVerified=false$",r.stdout,re.M)
    need(len(matches)==1 and int(matches[0])>=4000,"Missing or incomplete executable motion evidence")
    body={"schemaVersion":1,"assertions":int(matches[0]),"states":8,"sources":[{"path":p,"sha256":hashlib.sha256((ROOT/p).read_bytes()).hexdigest()} for p in SOURCES],
          "evidenceLevel":"portable_luau_execution","engineVerified":False,"clientVerified":False,"audioAssetsResolved":False,"remoteMutationAuthorized":False}
    return {**body,"receiptDigest":digest(body)}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--out",type=Path);a=p.parse_args(argv)
    try:
        r=receipt()
        if a.out:
            need(not a.out.exists(),"New receipt required");a.out.parent.mkdir(parents=True,exist_ok=True)
            a.out.write_text(json.dumps(r,indent=2)+"\n")
        print("MOTION_R16_PASS "+json.dumps(r));return 0
    except (ValueError,OSError,subprocess.SubprocessError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2
if __name__=="__main__":raise SystemExit(main())
