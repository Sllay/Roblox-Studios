"""Read-only feasibility survey of omitted R15 connections and pillar bores.
Use exact accepted package occupancy and the existing R15 landing/span survey.
No field changes or new bridge acceptance; candidates need subsequent design.
"""
import argparse,functools,itertools,json,math
from pathlib import Path
import numpy as np
from l1_level_design import PLAN,audit,polar
from l1_regional_sculpt import Field
from l1_route_survey import bridge_report
from l1_regional_package import sha_file,validate_row,unrle,page_key
from l1_materialization_plan import GEOMETRY,FIELD
from l1_native_page_probe import SOURCE_MANIFEST
from spatial_core import digest,need

class Archive:
    def __init__(self,source,field):
        self.source=source;self.field=field
        self.m=json.loads((source/"manifest.json").read_text())
        need(self.m["manifestDigest"]==SOURCE_MANIFEST==digest({k:v for k,v in self.m.items() if k!="manifestDigest"}),"Package identity")
        need(self.m["geometryDigest"]==GEOMETRY and field.dep==FIELD==self.m["fieldDigest"],"Field identity")
        self.index={tuple(r["key"]):r for r in self.m["pages"]}
        self.verified=set();self.probes=0
    @functools.lru_cache(maxsize=32)
    def page(self,k):
        r=self.index[k];p=self.source/r["file"]
        need(p.resolve().is_relative_to(self.source.resolve()) and sha_file(p)==r["sha256"],"Page digest")
        data=json.loads(p.read_text());need(tuple(data["pageKey"])==k,"Page identity")
        return {tuple(r["key"]):r for r in data["rows"]}
    @functools.lru_cache(maxsize=128)
    def region(self,k):
        row=self.page(page_key(k))[k];validate_row(row);self.verified.add(k)
        if row["kind"]=="sampled":return unrle(row["runs"])
        return 255 if row["kind"]=="solid" else 0
    def cell(self,pos):
        c=tuple(math.floor(float(v)/4) for v in pos);k=tuple(v//32 for v in c)
        local=tuple(v%32 for v in c);raw=self.region(k);self.probes+=1
        return raw if isinstance(raw,int) else raw[(local[0]*32+local[1])*32+local[2]]
    def support(self,q,lat):
        out=[]
        for side in (-8,0,8):
            p=np.asarray(q)+lat*side
            v=[self.cell(p+[0,h,0]) for h in (-10,-6,6,10,14)]
            out.append({"side":side,"occupancies":v,"pass":min(v[:2])>=128 and max(v[2:])<=64})
        return out

def bore_review(s,p):
    results=[]
    # Candidate horizontal through-bores, not cuts. Test air on both sides,
    # continuous central stone, roof/floor reserve at the core, outside top.
    for i in p["pillars"]:
        x,_,z=polar(i["radius"],i["topDepth"],math.radians(i["angle"]))
        options=[]
        for fraction in (.25,.4,.55):
            d=i["topDepth"]+(i["baseDepth"]-i["topDepth"])*fraction
            r=i["topRadius"]+(i["baseRadius"]-i["topRadius"])*fraction
            center=np.array([x,-d,z]);radial=np.array([math.sin(math.radians(i["angle"])),0,-math.cos(math.radians(i["angle"]))])
            for name,v in (("tangential",np.array([-radial[2],0,radial[0]])),("radial",radial)):
                lateral=np.array([-v[2],0,v[0]])
                extent=math.ceil(r*1.65/4)*4
                positions=list(range(-extent,extent+1,4))
                samples=[]
                for t in positions:
                    q=center+v*t
                    samples.append([s.cell(q+lateral*w+[0,h,0]) for w in (-8,0,8) for h in (0,8,16)])
                solid=[all(v>=128 for v in row) for row in samples]
                air=[all(v<=64 for v in row) for row in samples]
                core=[j for j,t in enumerate(positions) if abs(t)<=r*.55]
                reserve=[s.cell(center+lateral*w+[0,h,0]) for w in (-8,0,8) for h in (-32,48)]
                passed=all(solid[j] for j in core) and all(air[:3]+air[-3:]) and min(reserve)>=128
                options.append({"axis":name,"center":center.tolist(),"start":(center-v*extent).tolist(),"end":(center+v*extent).tolist(),"plannedHalfWidthStuds":8,"plannedHeightStuds":20,"solidCoreStations":sum(solid[j] for j in core),"requiredCoreStations":len(core),"outerAir":all(air[:3]+air[-3:]),"roofFloorReserve":reserve,"candidate":passed})
        candidates=[r for r in options if r["candidate"]]
        results.append({"pillar":i["id"],"candidates":candidates,"tested":len(options),"status":"candidate_review" if candidates else "needs_redesign"})
    return results

def run(source,out):
    p=json.loads(PLAN.read_text());nodes,routes,_,_=audit(p);field=Field(p,nodes,routes)
    s=Archive(source,field)
    accessible=[i["id"] for i in p["islands"] if i["access"]=="bridge"]
    isolated=[i["id"] for i in p["islands"] if i["access"]=="glider_future"]
    new_nodes=dict(nodes)
    cave_ids=[]
    for cave in field.caves:
        name=cave["id"];new_nodes[name]=cave["points"][0];cave_ids.append(name)
    intents=[];rejected=[]
    for a,b in list(itertools.combinations(accessible,2))+list(itertools.product(cave_ids,accessible)):
        dx,dy,dz=np.asarray(new_nodes[b])-np.asarray(new_nodes[a])
        grade=abs(float(dy))/math.hypot(dx,dz)
        row={"id":"review-"+a+"-"+b,"a":a,"b":b,"endpointGrade":grade}
        if grade<=p["bridgePolicy"]["maxGrade"]:intents.append(row)
        else:rejected.append({**row,"reason":"endpoint_grade"})
    results=bridge_report(s,p,new_nodes,intents)
    bores=bore_review(s,p)
    report={"schemaVersion":1,"sourceManifestDigest":SOURCE_MANIFEST,"fieldDigest":FIELD,"geometryDigest":GEOMETRY,
        "reviewedConnectionIntents":len(intents)+len(rejected),"isolatedIslandsPreserved":isolated,
        "gradeRejected":rejected,"bridgeSurveys":results,"pillarBores":bores,"exactArchiveRegions":len(s.verified),"voxelProbes":s.probes,
        "fieldModified":False,"newBridgeModelsBuilt":False,"nativePhysicsVerified":False,"publicationAuthorized":False}
    out.mkdir(parents=True,exist_ok=False);(out/"connection-review.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print("L1_CONNECTION_REVIEW",json.dumps({"intents":report["reviewedConnectionIntents"],"sampledAccepted":[r["id"] for r in results if r["accepted"]],
        "rejections":{r["id"]:r["reason"] for r in results if not r["accepted"]},"gradeRejected":len(rejected),
        "pillarCandidateCounts":{r["pillar"]:len(r["candidates"]) for r in bores},"regions":len(s.verified),"probes":s.probes,"fieldModified":False},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--source",type=Path,required=True);a.add_argument("--out",type=Path,required=True);args=a.parse_args();run(args.source,args.out)
