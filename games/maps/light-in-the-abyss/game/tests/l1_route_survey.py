"""R15 complete planned probe coverage and bridge landing/span survey.
Exact native-channel packets for bounded 32-stud blocks, no full-world allocation.
A survey may reject a design; successful execution does not approve rejected routes.
"""
from __future__ import annotations
import argparse, gzip, json, math, time
from collections import Counter
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from l1_level_design import PLAN,audit,metrics
from l1_regional_sculpt import Field,write,native_cell,scalar
from terrain_compiler import compile_sampled_region,decode,coord_index
from spatial_core import canonical,digest,need,contains

BLOCK=32
WALL_FOLLOW_STEP=8
WALL_FOLLOW_MAX_RISE=4
DROP_SCAN_STEP=4
DROP_SCAN_MAX=64
DROP_MIN_STREAK=3
class Survey:
    def __init__(self,field,out):
        self.field=field;self.cache={};self.rows=[];self.out=out
        self.handle=out.open("wb")
        self.archive=gzip.GzipFile(filename="",fileobj=self.handle,mode="wb",mtime=0)
    def close(self):
        self.archive.close()
        self.handle.close()
    def cell(self,p):
        p=tuple(float(v) for v in p)
        k=tuple(math.floor(v/BLOCK) for v in p)
        if k not in self.cache:
            need(len(self.cache)<16000,"Survey block budget exceeded; subdivide the survey")
            b=tuple(v*BLOCK for v in k)+tuple((v+1)*BLOCK for v in k)
            need(contains(self.field.p["bounds"],b),"Survey outside world envelope")
            packet=compile_sampled_region(self.field.p["worldId"],b,
                lambda x,y,z:self.field.sample(x,y,z,b),{"field":self.field.dep,"surveyBlock":list(k)})
            raw=decode(packet)
            self.cache[k]=(packet,raw)
            self.rows.append({"key":list(k),"packetDigest":packet["packetDigest"],"payloadSha256":packet["payloadSha256"]})
            self.archive.write(canonical(packet)+b"\n")
        packet,raw=self.cache[k]
        return native_cell(packet,p,raw)[1]
    def support(self,p,lateral):
        rows=[]
        for w in (-8,0,8):
            q=np.asarray(p)+lateral*w
            values=[self.cell(q+[0,h,0]) for h in (-10,-6,6,10,14)]
            rows.append({"side":w,"occupancies":values,"pass":min(values[:2])>=128 and max(values[2:])<=64})
        return rows

def unit_xz(a,b):
    v=np.asarray(b,float)-a;v[1]=0
    n=np.linalg.norm(v);need(n>1e-6,"Degenerate XZ direction")
    return v/n
def lateral(v):return np.array([-v[2],0,v[0]])
def routes_report(s,routes):
    rows=[]
    for r in routes:
        points=r["points"];checks=[]
        for i in (32,64,96,128,160,192,224):
            q=np.asarray(points[i],float);v=unit_xz(np.asarray(points[i-1]),points[i+1])
            for c in s.support(q,lateral(v)):checks.append({"index":i,"position":q.tolist(),**c})
        failed=[c for c in checks if not c["pass"]]
        rows.append({"a":r["a"],"b":r["b"],"kind":r["kind"],"probes":len(checks),
                     "passed":len(checks)-len(failed),"failures":failed})
    need(len(rows)==66 and sum(r["probes"] for r in rows)==1386,"Complete planned probe count")
    return rows

def floor_candidate(s,q,lat,nominal_y):
    # Search the actual field, then validate quantized support across the
    # full proposed deck footprint; no synthetic platforms or height fudge.
    for y in sorted(range(math.floor(nominal_y)-24,math.floor(nominal_y)+25,4),key=lambda y:abs(y-nominal_y)):
        pos=np.array([q[0],y,q[2]],float)
        if scalar(s.field,pos+[0,-8,0])>=0 or scalar(s.field,pos+[0,10,0])<0:continue
        check=s.support(pos,lat)
        if all(r["pass"] for r in check):return pos
    return None

def landing(s,origin,target,limit):
    o=np.asarray(origin,float);v=unit_xz(o,target);lat=lateral(v)
    # Find the furthest contiguous supported landing along the proposed span.
    # Stop at first gap after support; never hop over terrain obstructions.
    last=None;gap=False;run=0
    for d in range(0,int(limit)+1,8):
        q=o+v*d
        pos=floor_candidate(s,q,lat,o[1] if last is None else last[1])
        if pos is None:
            if last is not None:gap=True;break
            if d>=16:break
            continue
        if last is not None and abs(pos[1]-last[1])>4:break
        last=pos;run+=1
    return last,{"supportStations":run,"edgeGapObserved":gap,"searchLimit":limit}

def fixed_landing(s,approach):
    origin=np.asarray(approach["origin"],float);v=np.asarray(approach["direction"],float);lat=lateral(v)
    last=None;run=0;first_gap=None;gap_streak=0;failures=[]
    for d in range(0,int(approach["limit"])+1,4):
        q=origin+v*d
        checks=s.support(q,lat)
        supported=all(r["pass"] for r in checks)
        drop=all(max(r["occupancies"][:2])<=64 for r in checks)
        if supported:
            if first_gap is not None:break # do not jump over a gap to another ledge
            last=q;run+=1;continue
        if last is None:
            failures.append({"distance":d,"checks":checks})
            if d>=8:break
            continue
        if first_gap is None:first_gap=d
        failures.append({"distance":d,"checks":checks})
        gap_streak=gap_streak+1 if drop else 0
        # Partial footprint loss at the lip is expected. Prove actual open
        # space beyond the lip, rather than calling a blocked ceiling a gap.
        if gap_streak>=3 and d-first_gap<=s.field.p["bridgePolicy"]["edgeGapCheckStuds"]:
            return last,{"supportStations":run,"edgeGapObserved":True,"searchLimit":approach["limit"],
                         "firstUnsupportedStuds":first_gap,"openDropStations":gap_streak,"method":"fixed_cut_approach"}
        if d-first_gap>s.field.p["bridgePolicy"]["edgeGapCheckStuds"]:break
    return last,{"supportStations":run,"edgeGapObserved":False,"searchLimit":approach["limit"],
                 "firstUnsupportedStuds":first_gap,"openDropStations":gap_streak,"method":"fixed_cut_approach","failureExamples":failures[:4]}

def confirm_open_drop(s,last,v):
    """Prove an open lip: both support and headroom must be air.
    A failed floor test or an obstruction is NOT evidence of a cliff.
    Bounded 4-stud stations; require three consecutive open cross sections.
    """
    lat=lateral(v);streak=0;trace=[]
    for off in range(DROP_SCAN_STEP,DROP_SCAN_MAX+1,DROP_SCAN_STEP):
        q=np.asarray(last)+v*off
        checks=s.support(q,lat)
        is_open=all(max(r["occupancies"])<=64 for r in checks)
        trace.append({"offset":off,"open":is_open,"occupancies":[r["occupancies"] for r in checks]})
        streak=streak+1 if is_open else 0
        if streak>=DROP_MIN_STREAK:
            return {"verified":True,"firstOpenOffset":off-(DROP_MIN_STREAK-1)*DROP_SCAN_STEP,"stations":trace}
    return {"verified":False,"stations":trace}

def follow_wall_landing(s,approach):
    """Follow the existing gently descending shelf from the connected trail.
    Each next station must be reachable from the preceding supported station.
    Search at most 4 studs vertically per 8-stud horizontal advance. Never
    skip over a gap and never alter Terrain to make a test pass.
    """
    origin=np.asarray(approach["origin"],float);v=np.asarray(approach["direction"],float);lat=lateral(v)
    last=origin.copy();trace=[];drop=None;failure=None
    for d in range(0,int(approach["limit"])+1,WALL_FOLLOW_STEP):
        q=origin+v*d;candidate=None
        for off in ((0,) if not trace else (0,-2,2,-4,4)):
            need(abs(off)<=WALL_FOLLOW_MAX_RISE,"Landing vertical search budget")
            q[1]=last[1]+off
            checks=s.support(q,lat)
            if all(r["pass"] for r in checks):
                candidate=q.copy()
                trace.append({"distance":d,"position":candidate.tolist(),"occupancies":[r["occupancies"] for r in checks]})
                break
        if candidate is None:
            failure=d
            if trace:drop=confirm_open_drop(s,last,v)
            break
        last=candidate
    # A bounded search that runs out of stations does not prove an edge.
    verified=bool(drop and drop["verified"] and len(trace)>=3)
    return (last if trace else None),{"method":"connected_surface_follow","supportStations":len(trace),
        "edgeGapObserved":verified,"searchLimit":approach["limit"],"firstUnsupportedStuds":failure,
        "supportTrace":trace,"dropProof":drop,
        "maxSampledStepGrade":max((abs(b["position"][1]-a["position"][1])/WALL_FOLLOW_STEP for a,b in zip(trace,trace[1:])),default=0)}

def bridge_report(s,p,nodes,bridges):
    landmarks={i["id"]:i for i in p["pillars"]+p["islands"]}
    def limit(id):
        i=landmarks.get(id)
        if i is None:return 128
        return int(1.3*i.get("topRadius",max(i.get("radii",[0]))))
    rows=[]
    for b in bridges:
        a,c=b["a"],b["b"];o,t=nodes[a],nodes[c]
        ap=s.field.approaches.get(b["id"]+":a");bp=s.field.approaches.get(b["id"]+":b")
        def resolve_landing(name,approach,origin,target):
            if approach and name.startswith("t"):
                return follow_wall_landing(s,approach)
            pos,receipt=fixed_landing(s,approach) if approach else landing(s,origin,target,limit(name))
            if pos is not None:
                # Independently verify the legacy cap-edge detector; preserve
                # its landing but do not accept an obstructed end as open air.
                direction=unit_xz(np.asarray(origin,float),target)
                drop=confirm_open_drop(s,pos,direction)
                receipt["dropProof"]=drop
                receipt["edgeGapObserved"]=bool(receipt["edgeGapObserved"] and drop["verified"])
            return pos,receipt
        x,ax=resolve_landing(a,ap,o,t)
        z,zx=resolve_landing(c,bp,t,o)
        row={"id":b["id"],"a":a,"b":c,"landingA":ax,"landingB":zx,"accepted":False}
        if x is None or z is None:
            row["reason"]="missing_supported_landing";rows.append(row);continue
        row["start"]=x.tolist();row["end"]=z.tolist()
        v=unit_xz(x,z);lat=lateral(v);length=math.hypot(z[0]-x[0],z[2]-x[2])
        if length<24:
            row["reason"]="span_too_short";rows.append(row);continue
        # Straight/slightly sagging authored deck envelope, not a physical
        # rope simulation. Probe interior every <=4 studs at three widths.
        n=math.ceil(length/4);sag=min(16,length*.008);points=[];blocked=[]
        shore=min(24/length,.12)
        for j in range(n+1):
            t=j/n;q=x+(z-x)*t
            # Horizontal shore transitions avoid dipping the deck into the
            # lip immediately after departing a supported landing.
            u=max(0,min(1,(t-shore)/(1-2*shore)))
            q[1]=x[1]+(z[1]-x[1])*u-4*sag*u*(1-u)
            points.append(q.tolist())
            if j==0 or j==n:continue
            for w in (-6,0,6):
                for h in (2,6,10,14):
                    pos=q+lat*w+[0,h,0]
                    # Cheap continuous field rejection is conservative only
                    # as a prefilter; every clearance sample gets native data.
                    occ=s.cell(pos)
                    if occ>64:blocked.append({"station":j,"side":w,"height":h,"position":pos.tolist(),"occupancy":occ})
        met=metrics(points);row.update(met)
        row.update({"spanStuds":round(length,3),"sagStuds":sag,"spanStations":n-1,
                    "clearanceProbes":(n-1)*12,"blockedProbes":len(blocked),"blockedExamples":blocked[:24],
                    "deckCenterline":points,"clearanceSampled":True})
        if not ax["edgeGapObserved"] or not zx["edgeGapObserved"]:row["reason"]="landing_edge_not_established"
        elif blocked:row["reason"]="terrain_intersection"
        elif met["maxSampledGrade"]>p["bridgePolicy"]["maxGrade"]:row["reason"]="deck_grade"
        else:row["accepted"]=True;row["reason"]="sampled_geometry_pass"
        rows.append(row)
    return rows

def render(field,out):
    # Coarse *analytical field* cuts; not engine captures, and not voxel coverage.
    img=Image.new("RGB",(1280,680),(20,32,42));draw=ImageDraw.Draw(img)
    for i,z_axis in enumerate((False,True)):
        q=np.linspace(-4096,4096,512);y=np.linspace(128,-3328,512)
        # Bounded batches to avoid evaluating every route segment over a plane.
        result=np.empty((512,512),dtype=bool)
        for j in range(0,512,8):
            for k in range(0,512,16):
                u=q[k:k+16][None,:];v=y[j:j+8][:,None]
                x,z=(np.zeros_like(u),u) if z_axis else (u,np.zeros_like(u))
                result[j:j+8,k:k+16]=field.sample(x,v,z)<0
        rgb=np.empty((512,512,3),np.uint8);rgb[:]=[32,56,72];rgb[result]=[139,144,151]
        panel=Image.fromarray(rgb).resize((600,540),Image.Resampling.NEAREST)
        img.paste(panel,(25+i*625,80));draw.text((25+i*625,55),"E-W section" if not z_axis else "N-S section",fill="white")
    draw.text((25,18),"LIGHT IN THE ABYSS | R15 analytical dry sculpt sections | not engine render",fill="white")
    draw.text((25,640),"Gray: solid field. Blue: air. No hydrology, vegetation or lighting applied.",fill="white")
    img.save(out/"sculpt-sections.png")

def crosscheck(s,baseline):
    # Compare every compiled compact block that overlaps a previous 128-stud
    # preview region. Both grids have the same absolute 4-stud cell ownership.
    refs={}
    for path in sorted((baseline/"packets").glob("region-*.json")):
        packet=json.loads(path.read_text())
        k=tuple(v//128 for v in packet["bounds"][:3])
        refs[k]=(packet,decode(packet))
    need(len(refs)==48,"Expected R15 preview packet set")
    receipt=json.loads((baseline/"receipt.json").read_text())
    need(receipt["fieldDigest"]==s.field.dep,"Survey field differs from previous regional pass")
    blocks=shared=0
    for k,(packet,raw) in s.cache.items():
        ref=refs.get(tuple(v//4 for v in k))
        if ref is None:continue
        old,old_raw=ref
        origin=[v//4 for v in packet["bounds"][:3]]
        for i in range(8):
            for j in range(8):
                for l in range(8):
                    cell=(origin[0]+i,origin[1]+j,origin[2]+l)
                    a=coord_index(packet,cell);b=coord_index(old,cell)
                    need(raw[a:a+3]==old_raw[b:b+3],"Compact/full region channel mismatch")
                    shared+=1
        blocks+=1
    need(blocks>0 and shared>0,"No previous region overlap")
    return {"blocks":blocks,"cells":shared,"equal":True}

def landing_regression():
    # Synthetic counterexamples deliberately separate a gentle shelf from a
    # headroom obstruction and a finite search that never reaches a cliff.
    class Fixture:
        def __init__(self,mode):self.mode=mode
        def support(self,q,lat):
            x,y=float(q[0]),float(q[1])
            if self.mode=="obstruction" and x>=24:values=[255,255,255,255,255]
            elif self.mode=="cliff" and x>=48:values=[0,0,0,0,0]
            elif self.mode=="isolated_air" and int(round(x/4))%2==0:values=[0,0,0,0,0]
            elif abs(y+x*.25)<=.01:values=[255,255,0,0,0]
            else:values=[255,0,255,255,255]
            return [{"side":w,"occupancies":values,"pass":min(values[:2])>=128 and max(values[2:])<=64} for w in (-8,0,8)]
    spec={"origin":[0,0,0],"direction":[1,0,0],"limit":80}
    x,r=follow_wall_landing(Fixture("cliff"),spec)
    need(r["edgeGapObserved"] and r["supportStations"]==6 and np.allclose(x,[40,-10,0]),"Sloped shelf regression")
    x,r=follow_wall_landing(Fixture("obstruction"),spec)
    need(not r["edgeGapObserved"] and r["firstUnsupportedStuds"]==24,"Obstruction mislabeled as cliff")
    x,r=follow_wall_landing(Fixture("no_edge"),spec)
    need(not r["edgeGapObserved"] and r["firstUnsupportedStuds"] is None,"Search exhaustion mislabeled as cliff")
    need(not confirm_open_drop(Fixture("isolated_air"),np.array([0,0,0]),np.array([1,0,0]))["verified"],"Discontinuous air mislabeled as open drop")
    return {"slopedShelf":True,"obstructionRejected":True,"searchExhaustionRejected":True,"discontinuousAirRejected":True}

def run(out,baseline):
    regression=landing_regression()
    p=json.loads(PLAN.read_text());nodes,routes,bridges,design=audit(p);field=Field(p,nodes,routes)
    out.mkdir(parents=True,exist_ok=False);start=time.perf_counter()
    s=Survey(field,out/"survey-packets.jsonl.gz")
    try:
        rr=routes_report(s,routes)
        br=bridge_report(s,p,nodes,bridges)
    finally:s.close()
    # Read back the exact stored packets, not just the in-memory cache.
    with gzip.open(out/"survey-packets.jsonl.gz","rb") as f:
        observed=[]
        for line in f:
            packet=json.loads(line);decode(packet);observed.append(packet["packetDigest"])
    need(observed==[r["packetDigest"] for r in s.rows],"Survey packet archive mismatch")
    parity=crosscheck(s,baseline)
    render(field,out)
    write(out/"route-survey.json",rr);write(out/"bridge-survey.json",br);write(out/"packet-index.json",s.rows)
    total=sum(r["probes"] for r in rr);passed=sum(r["passed"] for r in rr)
    accepted=sum(r["accepted"] for r in br)
    report={"schemaVersion":1,"fieldDigest":field.dep,"designDigest":design["designDigest"],
      "plannedRouteProbes":total,"passedRouteProbes":passed,"failedRouteProbes":total-passed,
      "unknownRouteProbes":0,"routesSampled":len(rr),"routesWithFailures":sum(bool(r["failures"]) for r in rr),
      "landingRegression":regression,"verifiedOpenEndpoints":sum(bool(r[end].get("dropProof",{}).get("verified")) for r in br for end in ("landingA","landingB") if r[end].get("dropProof")),
      "bridgeIntents":len(br),"bridgeAcceptedBySampledSurvey":accepted,"bridgeRejected":len(br)-accepted,
      "bridgeRejectionReasons":dict(Counter(r["reason"] for r in br if not r["accepted"])),
      "compiledSurveyBlocks":len(s.rows),"knownCells":len(s.rows)*(BLOCK//4)**3,
      "packetArchiveVerified":True,"previewRegionParity":parity,"designGatePassed":passed==total and accepted==len(br),
      "fullWorldCoverage":False,"physicalTraversalVerified":False,"engineVerified":False,
      "clientVerified":False,"publicationAuthorized":False,"elapsedSeconds":round(time.perf_counter()-start,3)}
    write(out/"receipt.json",report);print("L1_ROUTE_SURVEY",json.dumps(report,sort_keys=True),flush=True)
    print("L1_ROUTE_FAILURES",json.dumps([r for r in rr if r["failures"]],sort_keys=True),flush=True)
    def summarize_bridge(r):
        row={k:v for k,v in r.items() if k not in ("deckCenterline","blockedExamples")}
        for end in ("landingA","landingB"):
            row[end]={k:v for k,v in row[end].items() if k not in ("supportTrace","dropProof")}
            drop=r[end].get("dropProof")
            row[end]["dropProofVerified"]=bool(drop and drop["verified"])
            if drop:row[end]["firstOpenOffset"]=drop.get("firstOpenOffset")
        return row
    print("L1_BRIDGE_RESULTS",json.dumps([summarize_bridge(r) for r in br],sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",type=Path,required=True);a.add_argument("--baseline",type=Path,required=True);args=a.parse_args();run(args.out,args.baseline)
