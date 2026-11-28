"""R15 fixed blocky character schema, offline validation and generated Luau profile."""
import argparse
import json
import math
from pathlib import Path
from spatial_core import ROOT,fields,ident,need,number,vec,load,digest

PARTS={"HumanoidRootPart","LowerTorso","UpperTorso","Head"}|{s+p for s in ("Left","Right") for p in ("UpperArm","LowerArm","Hand","UpperLeg","LowerLeg","Foot")}
GRAPH={"Root":("HumanoidRootPart","LowerTorso"),"Waist":("LowerTorso","UpperTorso"),"Neck":("UpperTorso","Head")}
for s in ("Left","Right"):
    for j,a,b in (("Shoulder","UpperTorso","UpperArm"),("Elbow","UpperArm","LowerArm"),("Wrist","LowerArm","Hand"),("Hip","LowerTorso","UpperLeg"),("Knee","UpperLeg","LowerLeg"),("Ankle","LowerLeg","Foot")):
        GRAPH[s+j]=(a if a.endswith("Torso") else s+a,s+b)
SOCKETS={"head","face","chest","back","waist"}|{s+"-"+p for s in ("left","right") for p in ("hand","shoulder","forearm","thigh","foot")}
COLORS={"skin","cloth","boot"}
PROFILE=ROOT/"games/maps/light-in-the-abyss/docs/fixtures/character-profile.json"
MODULE=ROOT/"games/maps/light-in-the-abyss/game/places/main/src/ReplicatedStorage/CharacterProfile.luau"

def validate(p):
    fields(p,("schemaVersion","id","rigType","hipHeight","parts","joints","sockets","palettes","defaultPalette"))
    need(type(p["schemaVersion"]) is int and p["schemaVersion"]==1 and p["rigType"]=="R15","Profile version/rig")
    ident(p["id"]);number(p["hipHeight"],.1,10)
    parts={}
    need(type(p["parts"]) is list and len(p["parts"])==len(PARTS),"Body part count")
    for r in p["parts"]:
        fields(r,("name","size","center","palette"))
        n=r["name"];need(n in PARTS and n not in parts,"Part identity")
        size=vec(r["size"]);pos=vec(r["center"])
        need(all(.1<=x<=8 for x in size) and all(abs(x)<=16 for x in pos),"Part geometry")
        need(r["palette"] in ({"hidden"} if n=="HumanoidRootPart" else COLORS),"Part palette")
        parts[n]=r
    joints=set();children=set()
    need(type(p["joints"]) is list and len(p["joints"])==len(GRAPH),"Joint count")
    for j in p["joints"]:
        fields(j,("name","parent","child","pivot"))
        n=j["name"];need(n in GRAPH and n not in joints and GRAPH[n]==(j["parent"],j["child"]),"Incorrect R15 joint topology")
        need(j["child"] not in children,"Multiple parent joints")
        joints.add(n);children.add(j["child"]);v=vec(j["pivot"])
        # Pivot must touch/lie near both boxes, within bounded joint tolerance.
        for k in ("parent","child"):
            b=parts[j[k]]
            need(all(abs(v[i]-b["center"][i])<=b["size"][i]/2+.25+1e-8 for i in range(3)),"Joint pivot outside connected body part")
    need(children==PARTS-{"HumanoidRootPart"},"Disconnected body")
    sockets=set()
    need(type(p["sockets"]) is list and len(p["sockets"])==len(SOCKETS),"Socket count")
    for s in p["sockets"]:
        fields(s,("id","part","offset"));n=s["id"]
        need(n in SOCKETS and n not in sockets and s["part"] in PARTS-{"HumanoidRootPart"},"Socket identity")
        sockets.add(n);v=vec(s["offset"]);b=parts[s["part"]]
        need(all(abs(v[i])<=b["size"][i]/2+.1+1e-8 for i in range(3)),"Socket outside body")
        expected={"head":"Head","face":"Head","chest":"UpperTorso","back":"UpperTorso","waist":"LowerTorso"}
        if n not in expected:
            side,kind=n.split("-");expected[n]=side.title()+{"hand":"Hand","shoulder":"UpperArm","forearm":"LowerArm","thigh":"UpperLeg","foot":"Foot"}[kind]
        need(s["part"]==expected[n],"Socket on wrong body part")
    need(type(p["palettes"]) is dict and 1<=len(p["palettes"])<=16 and p["defaultPalette"] in p["palettes"],"Palette table")
    for n,c in p["palettes"].items():
        ident(n);fields(c,COLORS)
        for rgb in c.values():need(type(rgb) is list and len(rgb)==3 and all(type(x) is int and 0<=x<=255 for x in rgb),"RGB")
    # Symmetry and exact bottom plane relative to root HipHeight.
    for k,b in parts.items():
        if k.startswith("Left"):
            r=parts["Right"+k[4:]]
            need(b["size"]==r["size"] and b["center"]==[-r["center"][0],r["center"][1],r["center"][2]],"Asymmetric body")
    root=parts["HumanoidRootPart"];floor=root["center"][1]-root["size"][1]/2-p["hipHeight"]
    for s in ("LeftFoot","RightFoot"):
        b=parts[s];need(abs(b["center"][1]-b["size"][1]/2-floor)<1e-8,"Foot/hip-height mismatch")
    return {"schemaVersion":1,"profileId":p["id"],"profileDigest":digest(p),"bodyParts":len(parts)-1,"rootParts":1,
        "motorJoints":len(joints),"sockets":len(sockets),"heightStuds":max(r["center"][1]+r["size"][1]/2 for r in parts.values())-floor,
        "floorY":floor,"nativeR15CompatibleCandidate":True,"engineVerified":False,"clientVerified":False}

def module_text(raw):
    # Preserve source bytes: avoid a second manually maintained profile.
    validate(json.loads(raw))
    need("]==]" not in raw,"Unsafe Luau literal")
    return '-- Generated from character-profile.json by tools/character_rig.py; do not edit.\nlocal HttpService = game:GetService("HttpService")\nreturn HttpService:JSONDecode([==[\n'+raw+']==])\n'

def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--profile",type=Path,default=PROFILE);a.add_argument("--module",type=Path,default=MODULE)
    a.add_argument("--check",action="store_true");opts=a.parse_args(argv)
    try:
        raw=opts.profile.read_text();r=validate(load(opts.profile))
        if opts.check:need(opts.module.read_text()==module_text(raw),"Generated module differs")
        else:need(not opts.module.exists(),"Refusing overwrite; generate to a new output or use --check");opts.module.write_text(module_text(raw))
        print(json.dumps(r,allow_nan=False));return 0
    except (ValueError,KeyError,TypeError,OSError) as exc:
        print(json.dumps({"status":"failed","error":str(exc)}));return 2
if __name__=="__main__":raise SystemExit(main())
