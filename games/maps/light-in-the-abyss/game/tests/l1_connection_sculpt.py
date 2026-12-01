"""R15 bounded connection sculpture trials and reversible native-channel overlay.
Only use the exact accepted package as baseline. Subtractive edits, no full
world reallocation, no publication. Failed trials are rejected, not installed.
"""
from __future__ import annotations
import argparse,copy,functools,gzip,hashlib,json,math,time
from pathlib import Path
import numpy as np
from l1_level_design import PLAN,audit,polar
from l1_regional_sculpt import Field,bbox,SIDE
from l1_route_survey import bridge_report,routes_report,unit_xz,lateral
from l1_bridge_structures import build_supported_bridge,bearing_depths,compile_bridge,inspect_parts,model_tree,compile_and_readback
from l1_connection_review import Archive
from l1_materialization_plan import FIELD,GEOMETRY
from l1_native_page_probe import SOURCE_MANIFEST
from terrain_compiler import decode,patch,apply_patch,CODES
from spatial_core import canonical,digest,need

MAX_CHANGED_OWNERS=256
def write(p,x):p.write_bytes(canonical(x)+b"\n")
def fork(field,edits):
    f=copy.copy(field)
    f.segments={k:list(v) for k,v in field.segments.items()}
    f.approaches=copy.deepcopy(field.approaches)
    f.edits=list(getattr(field,"edits",[]))+edits
    for e in edits:
        f.add(e["start"],e["end"],e["halfWidth"],e["height"],e["kind"])
        if "approach" in e:f.approaches[e["approach"]["key"]]=e["approach"]["value"]
    f.dep=digest({"baseField":FIELD,"overlayVersion":1,"edits":f.edits})
    return f

class Trial(Archive):
    def __init__(self,base,field):
        # Original source stays authoritative for every unchanged owner.
        self.base=base;self.field=field;self.verified=set();self.probes=0
        self.changed={k for k,v in field.segments.items() if len(v)>len(base.field.segments.get(k,()))}
        need(len(self.changed)<=MAX_CHANGED_OWNERS,"Edit owner budget")
    @functools.lru_cache(maxsize=128)
    def region(self,k):
        if k not in self.changed:return self.base.region(k)
        packet=self.field.packet(k);raw=decode(packet);occ=raw[1::3]
        before=self.base.region(k)
        old=np.full(len(occ),before,dtype=np.uint8) if isinstance(before,int) else np.frombuffer(before,dtype=np.uint8)
        need(np.all(np.frombuffer(occ,dtype=np.uint8)<=old) and not any(raw[2::3]),"Non-subtractive sculpt")
        self.verified.add(k)
        return occ

def approach(field,nodes,intent,end):
    name=intent[end];other=intent["b" if end=="a" else "a"]
    origin=np.array(nodes[name],float);target=np.array(nodes[other],float);v=unit_xz(origin,target)
    d=np.linalg.norm((target-origin)[[0,2]])
    if name.startswith("i-"):
        island=next(i for i in field.p["islands"] if i["id"]==name)
        need(island["access"]=="bridge","Isolated island")
        origin[1]-=field.p["bridgePolicy"]["islandApproachFloorOffset"]
        length=min(max(island["radii"])*1.5,d*.4)
    else:
        need(name.endswith("-gallery"),"Unknown new bridge endpoint")
        # Start at the original connected trail, not at an unsupported cave
        # mouth. The existing gallery still extends inward from this junction.
        origin=np.array(nodes[name.removesuffix("-gallery")],float)
        length=min(field.p["bridgePolicy"]["wallApproachMax"],d*.65)
    return {"id":intent["id"]+":"+end,"kind":"additional-bridge-approach","start":origin.tolist(),
        "end":(origin+v*length).tolist(),"halfWidth":16,"height":26,
        "approach":{"key":intent["id"]+":"+end,"value":{"origin":origin.tolist(),"direction":v.tolist(),"limit":float(length),"sourceNode":name}}}

def protection(s,p,nodes,routes,old_intents,anchors,built,bearings):
    rr=routes_report(s,routes)
    need(all(r["passed"]==r["probes"] for r in rr),"Existing trail support lost")
    survey=bridge_report(s,p,nodes,old_intents)
    for r in survey:
        need(r["accepted"],"Existing bridge access lost: "+r["id"])
        need(np.allclose([r["start"],r["end"]],anchors[r["id"]],rtol=0,atol=1e-6),"Existing bridge landing shifted: "+r["id"])
    for row in built:
        for end in (0,1):
            current=bearing_depths(s,row,end)
            need([c["depth"] for c in current]==[c["depth"] for c in bearings[row["id"]][end]],"Existing bearing depth changed: "+row["id"])
        # Subtractive changes cannot add obstacles; still check the built
        # deck's actual envelope using the existing native model compiler.
        parts,segs,_=compile_bridge(row);proof=inspect_parts(s,parts,segs,row)
        need(proof["blockedWalkingSamples"]==proof["deepDeckBodyOverlapSamples"]==0,"Existing deck envelope")
    return {"routeProbes":1386,"protectedBridges":len(built),"bearingColumns":6*len(built)}

def bore_options(s,p,i):
    x,_,z=polar(i["radius"],i["topDepth"],math.radians(i["angle"]))
    out=[]
    # Nearer the cap for pillars which merge into the wall lower down.
    # Test tangential and oblique axes before radial, keeping the cap intact.
    for fraction in (.25,.15,.10,.20,.35,.40,.55):
        d=i["topDepth"]+(i["baseDepth"]-i["topDepth"])*fraction
        r=i["topRadius"]+(i["baseRadius"]-i["topRadius"])*fraction
        center=np.array([x,-d,z])
        for angle in (90,45,135,0):
            a=math.radians(i["angle"]+angle);v=np.array([math.sin(a),0,-math.cos(a)])
            lat=lateral(v);extent=math.ceil(r*1.65/4)*4
            ts=list(range(-extent,extent+1,4))
            cells=[[s.cell(center+v*t+lat*w+[0,h,0]) for w in (-8,0,8) for h in (0,8,16)] for t in ts]
            solid=[all(v>=128 for v in c) for c in cells]
            air=[all(v<=64 for v in c) for c in cells]
            core=[j for j,t in enumerate(ts) if abs(t)<=r*.55]
            reserve=[s.cell(center+lat*w+[0,h,0]) for w in (-8,0,8) for h in (-32,48)]
            if not (all(solid[j] for j in core) and all(air[:3]+air[-3:]) and min(reserve)>=128):continue
            # Do not carve across a second mass separated from the main core.
            occupied=[j for j,c in enumerate(cells) if any(v>64 for v in c)]
            if occupied and any(air[j] for j in range(min(occupied),max(occupied)+1)):continue
            out.append({"id":"bore-"+i["id"],"kind":"pillar-through-bore","start":(center-v*extent).tolist(),
                "end":(center+v*extent).tolist(),"halfWidth":8,"height":20,"center":center.tolist(),
                "axisDegrees":angle,"depthFraction":fraction,"coreRadius":r*.55})
    if i["id"]=="p-south" and not out:
        # Archive inspection: the centered chord meets adjacent continental
        # mass. Two bounded off-axis chords at 8% depth retain the roof/floor
        # reserve, have air at both ends, and avoid the neighboring mass.
        # Re-evaluate exact current voxels, never accept coordinates alone.
        fraction=.08
        r=i["topRadius"]+(i["baseRadius"]-i["topRadius"])*fraction
        d=i["topDepth"]+(i["baseDepth"]-i["topDepth"])*fraction
        angle=75
        a=math.radians(i["angle"]+angle)
        v=np.array([math.sin(a),0,-math.cos(a)]);lat=lateral(v)
        for shift in (48,64):
            center=np.array([x,-d,z])+lat*shift
            extent=math.ceil((math.sqrt((r*1.13+8)**2-shift**2)+20)/4)*4
            ts=list(range(-extent,extent+1,4))
            cells=[[s.cell(center+v*t+lat*w+[0,h,0]) for w in (-8,0,8) for h in (0,8,16)] for t in ts]
            solid=[min(c)>=128 for c in cells];air=[max(c)<=64 for c in cells]
            core=[j for j,t in enumerate(ts) if abs(t)<=r*.45]
            reserve=[s.cell(center+lat*w+[0,h,0]) for w in (-8,0,8) for h in (-32,48)]
            if not (all(solid[j] for j in core) and all(air[:3]+air[-3:]) and min(reserve)>=128):continue
            occupied=[j for j,c in enumerate(cells) if max(c)>64]
            if any(air[j] for j in range(min(occupied),max(occupied)+1)):continue
            # Check side rock reserve at the center, beyond the bore width.
            if min(s.cell(center+lat*w+[0,h,0]) for w in (-32,32) for h in (4,12))<128:continue
            out.append({"id":"bore-p-south","kind":"pillar-through-bore","start":(center-v*extent).tolist(),
                "end":(center+v*extent).tolist(),"halfWidth":8,"height":20,"center":center.tolist(),
                "axisDegrees":angle,"depthFraction":fraction,"lateralOffsetStuds":shift,"coreRadius":r*.45})
    return out

def bore_check(s,e):
    a=np.asarray(e["start"]);b=np.asarray(e["end"]);c=np.asarray(e["center"]);v=unit_xz(a,b);lat=lateral(v)
    extent=np.linalg.norm(b-a)/2
    tests=0
    # A continuous clear through-opening, including both mouths; floor and
    # roof reserve are checked within the solid structural core only.
    for t in np.linspace(-extent,extent,math.ceil(2*extent/4)+1):
        q=c+v*t
        for w in (-4,0,4):
            pos=q+lat*w
            need(max(s.cell(pos+[0,h,0]) for h in (6,10,14))<=64,"Bore headroom blocked")
            tests+=3
            if abs(t)<=e["coreRadius"]:
                need(min(s.cell(pos+[0,h,0]) for h in (-10,-6,28,40))>=128,"Bore roof/floor reserve lost")
                tests+=4
    return tests

def run(source,bridge_source,out):
    start=time.monotonic();p=json.loads(PLAN.read_text());nodes,routes,old_intents,_=audit(p)
    base_field=Field(p,nodes,routes);base=Archive(source,base_field)
    for c in base_field.caves:nodes[c["id"]]=c["points"][0]
    receipt=json.loads((bridge_source/"receipt.json").read_text())
    need(receipt["fieldDigest"]==FIELD and receipt["bridgeCount"]==8 and receipt["verifiedBearingColumns"]==48 and receipt["blockedWalkingSamples"]==0,"Prior bridge evidence")
    model=bridge_source/"L1Bridges.rbxmx"
    need(hashlib.sha256(model.read_bytes()).hexdigest()==base.m["bridgeModel"]["sha256"]==receipt["nativeModel"]["fileSha256"],"Prior model identity")
    built=json.loads((bridge_source/"built-bridge-survey.json").read_text())
    anchors={r["id"]:r["originalAnchors"] for r in receipt["bridges"]}
    bearings={r["id"]:r["bearingDepths"] for r in receipt["bridges"]}
    protected=list(old_intents);need(len(built)==len(anchors)==8,"Prior bridge count")
    initial=protection(base,p,nodes,routes,protected,anchors,built,bearings)
    field=base_field;accepted=[];rejected=[];new_models=[];new_proofs=[]
    # Prefer shorter, originally unobstructed island spans. Select at most two
    # island links and one gallery link; do not link the two glider-only islands.
    proposals=[("i-east","i-south"),("i-south","i-west"),("t3-southwest-gallery","i-west"),("t3-southwest-gallery","i-north")]
    gallery=False
    for a,b in proposals:
        if gallery and a.endswith("-gallery"):continue
        intent={"id":"b-new-"+a+"-"+b,"a":a,"b":b}
        edits=[approach(field,nodes,intent,end) for end in ("a","b")]
        trial_field=fork(field,edits);s=Trial(base,trial_field)
        try:
            row=bridge_report(s,p,nodes,[intent])[0]
            need(row["accepted"],row["reason"]+"; blocked="+str(row.get("blockedProbes")))
            parts,final,proof=build_supported_bridge(s,row)
            need(proof["blockedWalkingSamples"]==proof["deepDeckBodyOverlapSamples"]==0,"New deck envelope")
            check=protection(s,p,nodes,routes,protected,anchors,built,bearings)
        except ValueError as e:
            rejected.append({"id":intent["id"],"reason":str(e)});continue
        field=trial_field;accepted.extend(edits);protected.append(intent)
        anchors[intent["id"]]=[row["start"],row["end"]];built.append(final);bearings[intent["id"]]=proof["bearingDepths"]
        new_models.append((intent["id"],parts));new_proofs.append({"id":intent["id"],"proof":proof,"priorProtection":check})
        gallery=gallery or a.endswith("-gallery")
        print("L1_CONNECTION_SCULPT_BRIDGE",intent["id"],flush=True)
    bores=[]
    for i in p["pillars"]:
        opts=bore_options(Trial(base,field),p,i)
        done=False
        for e in opts[:8]:
            trial_field=fork(field,[e]);s=Trial(base,trial_field)
            try:
                checks=bore_check(s,e);preserved=protection(s,p,nodes,routes,protected,anchors,built,bearings)
            except ValueError as err:
                rejected.append({"id":e["id"],"depthFraction":e["depthFraction"],"axisDegrees":e["axisDegrees"],"reason":str(err)});continue
            field=trial_field;accepted.append(e);bores.append({"id":e["id"],"checks":checks,"protection":preserved,"status":"sampled_through_opening"});done=True
            print("L1_CONNECTION_SCULPT_BORE",e["id"],flush=True);break
        if not done:rejected.append({"id":"bore-"+i["id"],"reason":"no protected through-opening in bounded options","options":len(opts)})
    final=Trial(base,field)
    proof=protection(final,p,nodes,routes,protected,anchors,built,bearings)
    out.mkdir(parents=True,exist_ok=False);folder=out/"overlay";folder.mkdir()
    changes=[];changed_cells=0
    for k in sorted(final.changed):
        before=base_field.packet(k);after=field.packet(k)
        old=decode(before);new=decode(after)
        archived=base.region(k)
        need(old[1::3]==(bytes([archived])*32768 if isinstance(archived,int) else archived),"Base archive exact parity")
        if old==new:continue
        delta=patch(before,after)
        need(delta["changes"] and all(r["after"][1]<=r["before"][1] for r in delta["changes"]),"Subtractive patch")
        need(decode(apply_patch(before,delta))==new and decode(apply_patch(after,delta,reverse=True))==old,"Reversible patch")
        path=folder/("owner_"+"_".join(map(str,k))+".json")
        write(path,{"key":list(k),"before":before,"after":after,"patch":delta})
        changes.append({"key":list(k),"beforeSha256":before["payloadSha256"],"afterSha256":after["payloadSha256"],"file":str(path.relative_to(out)),"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"changedCells":len(delta["changes"])})
        changed_cells+=len(delta["changes"])
    # Sample up to 12 edited-region shared halos using two independent compiles.
    seams=[]
    for k in sorted(final.changed):
        for axis in range(3):
            q=list(k);q[axis]+=1;q=tuple(q)
            if q not in final.changed:continue
            if len(seams)>=12:break
            from terrain_compiler import compare
            result=compare(field.packet(k,8),field.packet(q,8))
            need(result["equal"],"Edited halo mismatch");seams.append({"a":list(k),"b":list(q),**result})
    if changes:need(bool(seams),"Missing edited halo proof")
    native=None
    if new_models:
        tree=model_tree(new_models);need(sum(len(x[1]) for x in new_models)<=4800,"New bridge part budget")
        write(out/"L1Bridges.model.json",tree);native=compile_and_readback(tree,out)
        # Separate additional model; original model is not overwritten in the game.
    report={"schemaVersion":1,"baseFieldDigest":FIELD,"baseGeometryDigest":GEOMETRY,"sourceManifestDigest":SOURCE_MANIFEST,
        "overlayFieldDigest":field.dep,"acceptedEdits":accepted,"rejected":rejected,"newBridges":new_proofs,
        "pillarBores":bores,"protected":proof,"initialProtection":initial,"changedOwners":changes,"changedCells":changed_cells,
        "independentHaloProofs":seams,"additionalNativeModel":native,
        "fullRecompiledCoverage":False,"nativeTerrainMaterialized":False,"physicalTraversalVerified":False,"publicationAuthorized":False}
    write(out/"receipt.json",{**report,"receiptDigest":digest(report)})
    print("L1_CONNECTION_SCULPT",json.dumps({"newBridges":[x["id"] for x in new_proofs],"bores":[x["id"] for x in bores],"rejected":rejected,"changedOwners":len(changes),"changedCells":changed_cells,"protected":proof,"haloProofs":len(seams),"seconds":round(time.monotonic()-start,3),"nativeTerrainMaterialized":False},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser()
    for k in ("source","bridge-source","out"):a.add_argument("--"+k,type=Path,required=True)
    args=a.parse_args();run(args.source,args.bridge_source,args.out)
