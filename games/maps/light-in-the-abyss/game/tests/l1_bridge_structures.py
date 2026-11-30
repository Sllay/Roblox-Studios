"""Build isolated native bridge models from the accepted R15 survey.
No Place writes, terrain modifications, script injection, or asset imports.
Rojo XML readback is required; native physical traversal is not claimed.
"""
from __future__ import annotations
import argparse, json, math, subprocess, tempfile, hashlib, gzip
from collections import Counter, defaultdict
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image,ImageDraw
from l1_level_design import PLAN,audit
from l1_regional_sculpt import Field,write,bbox
from l1_route_survey import Survey
from spatial_core import digest,need,canonical,contains
from terrain_compiler import decode,coord_index,channel_stats
from l1_certification import name
from l1_native_ecology import props,vector

FIELD="f8cbc3465cec6e00c5e3c71cf64d68ab05561230c7e08eaa52786dd2244a73bc"
ENDPOINT_EPS=1e-9
WIDTH=12
THICK=.8
MAX_SECTION=24
MAX_ERROR=.08
OVERLAP=.12
POST_STEP=32
MAX_PARTS=4800
LANDING_BLEND=32
MAX_LANDING_LIFT=8
MAX_BEARING_DEPTH=8
MAX_GRADE=.5
REGION=128
UP=np.array([0.,1.,0.])

def unit(v):
    length=np.linalg.norm(v);need(length>1e-9,"Degenerate vector")
    return v/length
def frame(a,b):
    back=unit(b-a);right=unit(np.cross(UP,back));up=unit(np.cross(back,right))
    r=np.column_stack((right,up,back))
    need(np.allclose(r.T@r,np.eye(3),atol=1e-9) and np.linalg.det(r)>.999999,"Invalid frame")
    return r
def native_part(id,center,size,r,kind,shade=0):
    color={
      "deck":(.43+shade,.29+shade,.16+shade),
      "rail":(.30,.20,.12),"post":(.31,.23,.15),
      "brace":(.23,.17,.11)}[kind]
    return {"Name":id,"ClassName":"Part","Properties":{
        "Anchored":True,"CanCollide":kind in ("deck","rail","post"),
        "CanTouch":False,"CanQuery":True,"CastShadow":kind in ("deck","post"),
        "Shape":"Block","Material":"WoodPlanks" if kind=="deck" else "Wood",
        "Color":list(color),"Size":[float(v) for v in size],
        "CFrame":np.asarray(center).tolist()+r.ravel().tolist(),
        "TopSurface":"Smooth","BottomSurface":"Smooth"}}
def section_ranges(points):
    # Reduce parts without shifting the surveyed curve beyond 0.08 studs.
    i=0;rows=[]
    while i<len(points)-1:
        j=i+1
        while j+1<len(points):
            a,b=points[i],points[j+1]
            delta=b-a
            if np.linalg.norm(delta)>MAX_SECTION:break
            t=(points[i:j+2]-a)@delta/(delta@delta)
            e=np.max(np.linalg.norm(points[i:j+2]-(a+t[:,None]*delta),axis=1))
            if e>MAX_ERROR:break
            j+=1
        rows.append((i,j));i=j
    return rows
def canonical_centerline(row):
    points=np.array(row["deckCenterline"],dtype=float,copy=True)
    need(points.ndim==2 and points.shape[1]==3 and len(points)>2 and np.isfinite(points).all(),"Invalid surveyed centerline")
    ends=np.array([row["start"],row["end"]],dtype=float)
    need(ends.shape==(2,3) and np.isfinite(ends).all(),"Invalid surveyed endpoints")
    error=float(np.max(np.abs(points[[0,-1]]-ends)))
    # Strict absolute tolerance: no relative tolerance increasing with world
    # coordinates. Only canonicalize floating-point interpolation roundoff.
    need(error<=ENDPOINT_EPS,f"Endpoint drift: {error} studs")
    points[0]=ends[0];points[-1]=ends[1]
    return points,error

def endpoint_regression():
    row={"start":[1000.,-1200.,0.],"end":[-800.,-1400.,1500.],
         "deckCenterline":[[1000.,-1200.,0.],[100.,-1300.,750.],[-800.+1e-13,-1400.,1500.]]}
    p,e=canonical_centerline(row)
    need(e>0 and p[-1].tolist()==row["end"] and p[1].tolist()==row["deckCenterline"][1],"Canonical endpoint regression")
    row["deckCenterline"][-1][0]+=.00001
    try:canonical_centerline(row)
    except ValueError as exc:need("Endpoint drift" in str(exc),"Unexpected regression error")
    else:raise ValueError("Real endpoint drift accepted")
    return True

def compile_bridge(row):
    points,error=canonical_centerline(row)
    need(row["accepted"] and row["blockedProbes"]==0,"Unapproved span")
    parts=[];segments=[];walk=0.;next_post=0.
    for i,(lo,hi) in enumerate(section_ranges(points)):
        a,b=points[lo],points[hi];r=frame(a,b);right,up,back=r.T
        length=float(np.linalg.norm(b-a));mid=(a+b)/2
        need(length<=MAX_SECTION+.001,"Section length budget")
        # Walking top coincides with the surveyed centerline, not a floating slab.
        center=mid-up*THICK/2
        parts.append(native_part(f"Deck{i:04d}",center,[WIDTH,THICK,length+OVERLAP],r,"deck",((i*17)%7-3)*.009))
        # Two guardrails per side, with upper rail and intermediate beam.
        for sign in (-1,1):
            for h in (1.35,3.3):
                c=mid+right*(sign*5.55)+up*h
                parts.append(native_part(f"Rail{i:04d}_{sign}_{int(h*100)}",c,[.48,.55,length+OVERLAP],r,"rail"))
        while next_post<=walk+length+1e-8:
            t=max(0.,min(1.,(next_post-walk)/length));q=a+(b-a)*t
            for sign in (-1,1):
                c=q+right*(sign*5.55)+UP*1.7
                parts.append(native_part(f"Post{i:04d}_{int(next_post)}_{sign}",c,[.9,3.8,.9],np.eye(3),"post"))
            next_post+=POST_STEP
        segments.append({"start":lo,"end":hi,"length":length,"topA":a.tolist(),"topB":b.tolist(),"basis":r.tolist()})
        walk+=length
    # End posts independent of the regular cadence.
    r=frame(points[-2],points[-1])
    for sign in (-1,1):
        parts.append(native_part(f"EndPost{sign}",points[-1]+r[:,0]*(sign*5.55)+UP*1.7,[.9,3.8,.9],np.eye(3),"post"))
    return parts,segments,error

def inspect_parts(s,parts,segments,row):
    """Probe the actual model's walking/rail volume, not just its centerline.
    Terrain below deck can overlap near natural supported landings; only
    certify the occupied walking/rail envelope above the deck surface.
    Record below-deck and deep span intersection separately.
    """
    start=np.array(row["start"]);end=np.array(row["end"]);walk=0;blocked=[];buried=[];checks=0;by_end={"a":0,"b":0,"interior":0}
    for seg in segments:
        a=np.array(seg["topA"]);b=np.array(seg["topB"]);r=np.array(seg["basis"]);right,up,back=r.T
        length=seg["length"]
        for t in np.linspace(0,1,max(2,math.ceil(length/4)+1)):
            q=a+(b-a)*t
            shore=min(np.linalg.norm(q-start),np.linalg.norm(q-end))<=64
            # Upper surface and actual avatar/rail envelope; avoid pretending
            # a boundary voxel at the supported shore is exact collision.
            for w in (-5.5,0,5.5):
                for h in (2,6,10,14):
                    pos=q+right*w+UP*h;occ=s.cell(pos);checks+=1
                    if occ>64:
                        blocked.append({"position":pos.tolist(),"occupancy":occ})
                        da,db=np.linalg.norm((q-start)[[0,2]]),np.linalg.norm((q-end)[[0,2]])
                        by_end["a" if da<=LANDING_BLEND else "b" if db<=LANDING_BLEND else "interior"]+=1
                occ=s.cell(q+right*w-up*.4)
                if occ>64 and not shore:buried.append({"position":(q+right*w-up*.4).tolist(),"occupancy":occ})
        walk+=length
    # Serialized decks have continuous centerline, bounded grade, and no gap.
    need(all(a["topB"]==b["topA"] for a,b in zip(segments,segments[1:])),"Deck discontinuity")
    need(segments[0]["topA"]==row["start"] and segments[-1]["topB"]==row["end"],"Deck endpoints mismatch")
    return {"checks":checks,"blockedWalkingSamples":len(blocked),"blockedExamples":blocked[:24],"blockedByEnd":by_end,
            "deepDeckBodyOverlapSamples":len(buried),"deepOverlapExamples":buried[:24],
            "sections":len(segments),"walkLengthStuds":round(walk,3),
            "physicalContactVerified":False}

def adjusted_centerline(row,points,lifts):
    v=points[-1]-points[0];v[1]=0;v=unit(v)
    d=(points-points[0])@v;length=float(d[-1])
    need(length>2*LANDING_BLEND,"Landing transitions overlap")
    q=points.copy()
    q[:,1]+=lifts[0]*np.maximum(0,1-d/LANDING_BLEND)+lifts[1]*np.maximum(0,1-(length-d)/LANDING_BLEND)
    # Guarantee that the original span and XZ anchor positions stay fixed.
    need(np.array_equal(q[:,[0,2]],points[:,[0,2]]) and np.array_equal(q[(d>=LANDING_BLEND)&(length-d>=LANDING_BLEND)],points[(d>=LANDING_BLEND)&(length-d>=LANDING_BLEND)]),"Interior span changed")
    return {**row,"start":q[0].tolist(),"end":q[-1].tolist(),"deckCenterline":q.tolist()}

def bearing_depths(s,row,end):
    p=np.asarray(row["deckCenterline"]);right=frame(p[0],p[-1])[:,0]
    q=p[0] if end==0 else p[-1]
    result=[]
    for w in (-5.5,0,5.5):
        base=q+right*w
        depths=[s.cell(base-UP*d) for d in range(1,MAX_BEARING_DEPTH+1)]
        depth=next((d for d,occ in enumerate(depths,1) if occ>=128),None)
        result.append({"side":w,"depth":depth,"occupancies":depths})
    return result

def landing_bearings(parts,row,end,checks):
    # Structural timber seats underneath the raised lip, not extra Terrain.
    # Model feet extend into the first measured solid cell. This establishes
    # sampled geometric contact only, not a dynamic load-bearing proof.
    p=np.asarray(row["deckCenterline"]);right=frame(p[0],p[-1])[:,0]
    q=p[0] if end==0 else p[-1]
    for i,c in enumerate(checks):
        depth=c["depth"]
        need(depth is not None and depth<=MAX_BEARING_DEPTH,"Missing footing")
        bottom=depth+1.;top=.4
        center=q+right*c["side"]-UP*((top+bottom)/2)
        parts.append(native_part(f"LandingBearing{end}_{i}",center,[.8,bottom-top,.8],np.eye(3),"post"))

def build_supported_bridge(s,row):
    original,error=canonical_centerline(row)
    base=adjusted_centerline(row,original,[0,0])
    parts,segs,_=compile_bridge(base)
    initial=inspect_parts(s,parts,segs,base)
    lifts=[0,0];attempts=[]
    # Do not compensate for an interior collision by lifting a shore.
    need(initial["blockedByEnd"]["interior"]==0 and initial["deepDeckBodyOverlapSamples"]==0,"Interior bridge collision requires design review")
    for end,label in enumerate(("a","b")):
        if not initial["blockedByEnd"][label]:continue
        found=False
        for lift in range(1,MAX_LANDING_LIFT+1):
            trial=lifts.copy();trial[end]=lift
            cand=adjusted_centerline(row,original,trial)
            cp,cs,_=compile_bridge(cand);result=inspect_parts(s,cp,cs,cand)
            grade=max(abs(seg["topB"][1]-seg["topA"][1])/np.linalg.norm((np.array(seg["topB"])-seg["topA"])[[0,2]]) for seg in cs)
            contacts=bearing_depths(s,cand,end)
            good=not result["blockedByEnd"][label] and not result["blockedByEnd"]["interior"] and not result["deepDeckBodyOverlapSamples"] and grade<=MAX_GRADE and all(c["depth"] is not None for c in contacts)
            attempts.append({"end":label,"lift":lift,"blocked":result["blockedByEnd"][label],"grade":float(grade),"bearingDepths":[c["depth"] for c in contacts],"accepted":bool(good)})
            if good:lifts=trial;found=True;break
        need(found,"No bounded supported landing transition: "+row["id"]+" "+label)
    final=adjusted_centerline(row,original,lifts)
    parts,segs,_=compile_bridge(final)
    proof=inspect_parts(s,parts,segs,final)
    contacts=[bearing_depths(s,final,i) for i in (0,1)]
    for i in (0,1):
        need(all(c["depth"] is not None for c in contacts[i]),"No measured bearing under endpoint "+row["id"])
        if lifts[i]:landing_bearings(parts,final,i,contacts[i])
    grade=max(abs(seg["topB"][1]-seg["topA"][1])/np.linalg.norm((np.array(seg["topB"])-seg["topA"])[[0,2]]) for seg in segs)
    need(grade<=MAX_GRADE,"Bridge model grade")
    return parts,final,{"endpointRoundoffStuds":error,"initialBlockedWalkingSamples":initial["blockedWalkingSamples"],
        "landingLiftsStuds":lifts,"landingBlendStuds":LANDING_BLEND,"bearingDepths":contacts,
        "landingAttempts":attempts,"maxModelGrade":float(grade),"originalAnchors":[row["start"],row["end"]],
        "builtAnchors":[final["start"],final["end"]],**proof}

def region_of(part):
    p=part["Properties"]["CFrame"][:3]
    return tuple(math.floor(v/REGION) for v in p)
def model_tree(rows):
    groups=defaultdict(list)
    for id,parts in rows:
        for part in parts:
            k=region_of(part);groups[k].append({**part,"Name":id+"_"+part["Name"]})
    children=[]
    for k,parts in sorted(groups.items()):
        label="Region_"+"_".join(map(str,k))
        children.append({"Name":label,"ClassName":"Model","Children":parts})
    return {"ClassName":"Folder","Children":children}

def compile_and_readback(tree,out):
    expected={p["Name"]:p["Properties"] for g in tree["Children"] for p in g["Children"]}
    need(len(expected)==sum(len(g["Children"]) for g in tree["Children"]),"Duplicate native part")
    with tempfile.TemporaryDirectory(prefix="l1-bridge-model-") as tmp:
        tmp=Path(tmp)
        write(tmp/"L1Bridges.model.json",tree)
        write(tmp/"default.project.json",{"name":"L1Bridges","tree":{"$path":"L1Bridges.model.json"}})
        target=(out/"L1Bridges.rbxmx").resolve()
        subprocess.run(["rojo","build",str(tmp/"default.project.json"),"-o",str(target)],check=True)
    root=ET.parse(target).getroot();seen=set()
    for item in root.iter("Item"):
        cls=item.get("class");need(cls in ("Folder","Model","Part"),"Unexpected model class")
        if cls!="Part":continue
        n=name(item);need(n in expected and n not in seen and not item.findall("Item"),"Native bridge identity")
        seen.add(n);p=props(item);v=expected[n]
        for k in ("Anchored","CanCollide","CanTouch","CanQuery","CastShadow"):
            need(p[k.lower()].text.lower()==str(v[k]).lower(),"Native bridge collision policy")
        cf=vector(p["cframe"],["X","Y","Z"]+[f"R{i}{j}" for i in range(3) for j in range(3)])
        size=vector(p["size"],["X","Y","Z"])
        need(np.allclose(cf,v["CFrame"],rtol=0,atol=.001) and np.allclose(size,v["Size"],rtol=0,atol=.001),"Native bridge geometry changed during build")
    need(seen==set(expected),"Incomplete native bridge build")
    return {"parts":len(seen),"fileSha256":hashlib.sha256(target.read_bytes()).hexdigest(),"fileBytes":target.stat().st_size,"geometryReadback":True}

def cover_bridge_regions(field,tree,rows,out,probe_blocks):
    # Materialize only the model owners and immediate landing neighbors.
    # No inference about the uncompiled remainder of the L1 world.
    keys={tuple(map(int,g["Name"].removeprefix("Region_").split("_"))) for g in tree["Children"]}
    owner_count=len(keys)
    for row in rows:
        for pos in (row["start"],row["end"]):
            k=tuple(math.floor(v/REGION) for v in pos);keys.add(k)
            for axis in range(3):
                for direction in (-1,1):
                    q=list(k);q[axis]+=direction
                    if contains(field.p["bounds"],bbox(q)):keys.add(tuple(q))
    need(0<len(keys)<=384,"Bridge regional coverage budget")
    index=[];parity=0
    with (out/"bridge-region-packets.jsonl.gz").open("wb") as handle:
        with gzip.GzipFile(filename="",fileobj=handle,mode="wb",mtime=0) as archive:
            for k in sorted(keys):
                packet=field.packet(k);raw=decode(packet)
                index.append({"key":list(k),"packetDigest":packet["packetDigest"],"payloadSha256":packet["payloadSha256"],**channel_stats(packet)})
                # Compare compact model-probe blocks against complete owner
                # regions at exactly the same absolute native cell coordinates.
                for i in range(4):
                    for j in range(4):
                        for l in range(4):
                            block=(k[0]*4+i,k[1]*4+j,k[2]*4+l)
                            small=probe_blocks.get(block)
                            if small is None:continue
                            sp,sr=small
                            origin=[v//4 for v in sp["bounds"][:3]]
                            for x in range(8):
                                for y in range(8):
                                    for z in range(8):
                                        cell=(origin[0]+x,origin[1]+y,origin[2]+z)
                                        a=coord_index(sp,cell);b=coord_index(packet,cell)
                                        need(sr[a:a+3]==raw[b:b+3],"Bridge region/probe channel mismatch")
                                        parity+=1
                archive.write(canonical(packet)+b"\n")
    need(parity>0,"No compact/full region comparison")
    with gzip.open(out/"bridge-region-packets.jsonl.gz","rb") as handle:
        actual=[]
        for line in handle:
            packet=json.loads(line);decode(packet);actual.append(packet["packetDigest"])
    need(actual==[r["packetDigest"] for r in index],"Region packet archive mismatch")
    write(out/"bridge-region-index.json",index)
    return {"modelOwnerRegions":owner_count,"regionsCompiled":len(index),
            "knownCells":sum(r["voxels"] for r in index),"sharedCellsVerified":parity,
            "archiveVerified":True,"allModelOwnerRegionsCovered":True,"fullWorldCoverage":False}

def preview(rows,out):
    # Engineering elevations for the exact compiled centerlines, not game art.
    img=Image.new("RGB",(1280,880),(20,32,42));d=ImageDraw.Draw(img)
    d.text((20,15),"L1 BRIDGE STRUCTURES | measured centerlines | independent elevations (not to common scale)",fill="white")
    for i,row in enumerate(rows):
        p=np.asarray(row["deckCenterline"]);x=20+(i%2)*630;y=50+(i//2)*205
        horizontal=np.linalg.norm(p[:,[0,2]]-p[0,[0,2]],axis=1)
        scale=570/max(horizontal[-1],1);lo=min(p[:,1])-18;hi=max(p[:,1])+18
        vertical=min(scale*2,125/max(hi-lo,1))
        pts=[(x+20+float(h)*scale,y+145-(float(q)-lo)*vertical) for h,q in zip(horizontal,p[:,1])]
        d.line(pts,fill=(211,161,100),width=5)
        for a,b in (pts[0],pts[-1]):d.rectangle((a-6,b-3,a+6,b+12),fill=(145,153,138))
        d.text((x,y),row["id"]+" | "+str(round(row["spanStuds"]))+" studs",fill="white")
    img.save(out/"bridge-elevations.png")

def run(source,out):
    need(endpoint_regression(),"Endpoint regression")
    receipt=json.loads((source/"receipt.json").read_text());rows=json.loads((source/"bridge-survey.json").read_text())
    need(receipt["fieldDigest"]==FIELD and receipt["designGatePassed"] and receipt["verifiedOpenEndpoints"]==16 and receipt["passedRouteProbes"]==1386,"Incorrect survey baseline")
    p=json.loads(PLAN.read_text());nodes,routes,bridges,design=audit(p);field=Field(p,nodes,routes)
    need(field.dep==FIELD and receipt["designDigest"]==design["designDigest"],"Terrain changed since survey")
    need({r["id"] for r in rows}=={b["id"] for b in bridges} and len(rows)==8,"Bridge scope")
    out.mkdir(parents=True,exist_ok=False);s=Survey(field,out/"model-probe-packets.jsonl.gz")
    models=[];proof=[];built_rows=[]
    try:
        for row in rows:
            parts,built,report=build_supported_bridge(s,row)
            models.append((row["id"],parts));built_rows.append(built)
            proof.append({"id":row["id"],"parts":len(parts),**report})
    finally:s.close()
    tree=model_tree(models);count=sum(len(parts) for _,parts in models)
    # Real parts are split into bounded owner groups; no whole-bridge atomic streaming.
    need(count<=MAX_PARTS,"Native bridge part budget exceeded")
    write(out/"L1Bridges.model.json",tree)
    compiled=compile_and_readback(tree,out)
    coverage=cover_bridge_regions(field,tree,built_rows,out,s.cache)
    preview(built_rows,out)
    write(out/"built-bridge-survey.json",built_rows)
    report={"schemaVersion":1,"fieldDigest":FIELD,"sourceSurveyDigest":digest(receipt),"bridgeCount":8,
        "nativeParts":count,"endpointRoundoffMaxStuds":max(r["endpointRoundoffStuds"] for r in proof),"endpointRegressionPassed":True,"regions":len(tree["Children"]),"maxRegionParts":max(len(g["Children"]) for g in tree["Children"]),
        "maxSectionStuds":MAX_SECTION,"maxCenterlineDeviation":MAX_ERROR,"nativeModel":compiled,
        "blockedWalkingSamples":sum(r["blockedWalkingSamples"] for r in proof),
        "initialBlockedWalkingSamples":sum(r["initialBlockedWalkingSamples"] for r in proof),
        "adjustedLandings":sum(bool(v) for r in proof for v in r["landingLiftsStuds"]),
        "verifiedBearingColumns":sum(c["depth"] is not None for r in proof for end in r["bearingDepths"] for c in end),
        "maxLandingLiftStuds":max(v for r in proof for v in r["landingLiftsStuds"]),
        "deepDeckBodyOverlapSamples":sum(r["deepDeckBodyOverlapSamples"] for r in proof),
        "compiledProbeBlocks":len(s.rows),"regionalCoverage":coverage,"bridges":proof,"sourceNative":True,"externalAssetIds":[],
        "runtimePhysicsVerified":False,"clientVerified":False,"fullWorldCoverage":False,"publicationAuthorized":False}
    write(out/"receipt.json",report);print("L1_NATIVE_BRIDGES",json.dumps({k:v for k,v in report.items() if k!="bridges"},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--source",type=Path,required=True);a.add_argument("--out",type=Path,required=True);args=a.parse_args();run(args.source,args.out)
