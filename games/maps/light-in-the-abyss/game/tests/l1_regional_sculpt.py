"""R15 regional native-channel sculpt candidate; never writes Roblox.
Bounded regions only, no dense-world allocation or fake full-world coverage.
"""
from __future__ import annotations
import argparse, hashlib, json, math, sys, time
from pathlib import Path
from collections import Counter
import numpy as np
from PIL import Image, ImageDraw
from l1_level_design import PLAN,audit,polar,radius
from spatial_core import canonical,digest,need,radial_profile_radius,contains
from terrain_compiler import compile_sampled_region,decode,compare,patch,apply_patch,coord_index,channel_stats
from world_observatory import Volume, section, COLORS, AIR

VERSION="l1-regional-sculpt-v2"
SIDE=128
HALO=8
def write(p,v):p.write_bytes(canonical(v)+b"\n")
def key(p):return tuple(math.floor(float(v)/SIDE) for v in p)
def bbox(k,halo=0):return tuple(i*SIDE-halo for i in k)+tuple((i+1)*SIDE+halo for i in k)
def rough(x,y,z):
    # Aperiodic-in-practice low-amplitude 3D relief, not material bands.
    return (7*np.sin(x/53+z/87+y/131)*np.cos(z/59-y/79)
           +4*np.sin(x/19-z/31+y/43)*np.sin(z/23+y/37)
           +2*np.sin(x/9+y/17+z/13))
class Field:
    def __init__(self,p,nodes,routes,caves=True):
        self.p=p;self.nodes=nodes;self.routes=routes;self.segments={};self.caves=[];self.approaches={}
        self.dep=digest({"operatorVersion":VERSION,"plan":p,"routes":routes,"caves":caves})
        for route in routes:
            for a,b in zip(route["points"],route["points"][1:]):self.add(a,b,14,24,"trail")
        if caves:
            for name,az in (("t2-northeast",60),("t3-southwest",240)):
                a=np.asarray(nodes[name],float);t=math.radians(az);v=np.array([math.sin(t),0,-math.cos(t)])
                lateral=np.array([math.cos(t),0,math.sin(t)])
                points=[a-v*10,a+v*66,a+v*128+lateral*42,a+v*170+lateral*86]
                self.caves.append({"id":name+"-gallery","points":[v.tolist() for v in points]})
                for l,r in zip(points,points[1:]):self.add(l,r,15,26,"gallery")
        # Access corridors are cut only in the existing mass. They do not
        # create decks, fill gaps, or change the surrounding macro silhouette.
        island_by_id={i["id"]:i for i in p["islands"]}
        for bridge in p["bridgeIntents"]:
            for end,other in (("a","b"),("b","a")):
                name=bridge[end];origin=np.array(nodes[name],dtype=float)
                target=np.array(nodes[bridge[other]],dtype=float)
                v=target-origin;v[1]=0;distance=float(np.linalg.norm(v));v/=distance
                island=island_by_id.get(name)
                if island:
                    limit=min(max(island["radii"])*1.5,distance*.4)
                    origin[1]-=p["bridgePolicy"]["islandApproachFloorOffset"]
                elif name.startswith("t"):
                    limit=min(p["bridgePolicy"]["wallApproachMax"],distance*.65)
                else:continue
                stop=origin+v*limit
                self.add(origin,stop,16,26,"bridge-approach")
                self.approaches[bridge["id"]+":"+end]={"origin":origin.tolist(),"direction":v.tolist(),"limit":float(limit),"sourceNode":name}
    def add(self,a,b,width,height,kind):
        a,b=np.asarray(a,float),np.asarray(b,float)
        lo=np.minimum(a,b)-[width,4,width];hi=np.maximum(a,b)+[width,height+4,width]
        seg=(a,b,width,height,kind)
        for i in range(math.floor(lo[0]/SIDE),math.floor(hi[0]/SIDE)+1):
            for j in range(math.floor(lo[1]/SIDE),math.floor(hi[1]/SIDE)+1):
                for k in range(math.floor(lo[2]/SIDE),math.floor(hi[2]/SIDE)+1):
                    self.segments.setdefault((i,j,k),[]).append(seg)
    def base(self,x,y,z):
        p=self.p;d=np.clip(-y,0,p["depth"]);a=np.arctan2(x,-z);r=np.hypot(x,z)
        wall=radial_profile_radius(p["profile"],p["wallVariation"],p["depth"],d,a,array=np)
        relief=rough(x,y,z)
        # Maintain the tall initial throat; depth below the L2 interface is
        # intentionally reserved. Surface remains continuous outside the opening.
        top=12+8*np.sin(x/287)*np.cos(z/211)+4*np.sin((x+z)/107)
        mass=np.maximum(wall-r+relief,y-top)
        for i in p["pillars"]:
            cx,ty,cz=polar(i["radius"],i["topDepth"],math.radians(i["angle"]))
            t=np.clip((ty-y)/(i["baseDepth"]-i["topDepth"]),0,1)
            rad=i["topRadius"]+(i["baseRadius"]-i["topRadius"])*t
            dx=x-cx;dz=z-cz;theta=np.arctan2(dx,dz)
            body=np.hypot(dx,dz)-rad*(1+.09*np.sin(3*theta+y/71))+.6*relief
            cap=ty+5*np.sin(dx/47)*np.cos(dz/39)
            body=np.maximum(np.maximum(body,y-cap),-i["baseDepth"]-y)
            mass=np.minimum(mass,body)
        for i in p["islands"]:
            cx,ty,cz=polar(i["radius"],i["topDepth"],math.radians(i["angle"]))
            rx,ry,rz=i["radii"];dx=x-cx;dz=z-cz
            # Flatten a broad, irregular top instead of an ellipsoid point.
            body=(np.sqrt((dx/rx)**2+((y-(ty-.62*ry))/ry)**2+(dz/rz)**2)-1)*min(rx,ry,rz)+.45*relief
            cap=ty+5*np.sin(dx/33)*np.cos(dz/43)
            mass=np.minimum(mass,np.maximum(body,y-cap))
        lo,hi=p["bounds"][:3],p["bounds"][3:]
        for q,l,h in zip((x,y,z),lo,hi):mass=np.maximum(mass,np.maximum(l-q,q-h))
        return mass
    def sample(self,x,y,z,region=None):
        mass=self.base(x,y,z)
        if region is None:
            region=(float(np.min(x)),float(np.min(y)),float(np.min(z)),float(np.max(x)),float(np.max(y)),float(np.max(z)))
        segs={}
        for i in range(math.floor(region[0]/SIDE),math.floor(region[3]/SIDE)+1):
            for j in range(math.floor(region[1]/SIDE),math.floor(region[4]/SIDE)+1):
                for k in range(math.floor(region[2]/SIDE),math.floor(region[5]/SIDE)+1):
                    for s in self.segments.get((i,j,k),[]):segs[id(s)]=s
        for a,b,width,height,kind in segs.values():
            if any(max(a[n],b[n])+[width,height,width][n]<region[n] or min(a[n],b[n])-[width,0,width][n]>region[n+3] for n in range(3)):continue
            dx,dz=b[0]-a[0],b[2]-a[2];den=dx*dx+dz*dz
            if den<1e-8:continue
            t=np.clip(((x-a[0])*dx+(z-a[2])*dz)/den,0,1)
            side=np.hypot(x-(a[0]+dx*t),z-(a[2]+dz*t))
            floor=a[1]+(b[1]-a[1])*t
            # Subtraction only: never invent a suspended terrain deck. Rounded
            # arch above shoulder height, with full width near the walk surface.
            ceiling=height-6*np.minimum(1,(side/width)**2)
            cut=np.maximum(np.maximum(side-width,floor-y),y-floor-ceiling)
            mass=np.maximum(mass,-cut)
        return mass
    def packet(self,k,halo=0,carved=True):
        b=bbox(k,halo);need(contains(self.p["bounds"],b),"Region outside design")
        fn=(lambda x,y,z:self.sample(x,y,z,b)) if carved else self.base
        return compile_sampled_region(self.p["worldId"],b,fn,{"field":self.dep,"carved":carved})
def scalar(field,p):
    return float(field.sample(*[np.asarray(x) for x in p]))
def native_cell(packet,point,raw=None):
    k=tuple(math.floor(v/4) for v in point)
    i=coord_index(packet,k);return tuple((decode(packet) if raw is None else raw)[i:i+3])
def route_probes(field,packets,routes):
    # Only report points with actual packet coverage. No centerline projection
    # is accepted as a physical traversal proof; failed supports remain visible.
    data={k:decode(v) for k,v in packets.items()};passed=0;failed=[];unknown=0;total=0
    for r in routes:
        for index in (32,64,96,128,160,192,224):
            a=np.asarray(r["points"][index]);d=np.asarray(r["points"][index+1])-np.asarray(r["points"][index-1])
            lateral=np.array([-d[2],0,d[0]])/math.hypot(d[0],d[2])
            for side in (-8,0,8):
                pos=a+lateral*side
                q=[pos+[0,h,0] for h in (-10,-6,6,10,14)]
                if any(key(x) not in packets for x in q):unknown+=1;continue
                total+=1
                v=[native_cell(packets[key(x)],x,data[key(x)])[1] for x in q]
                if min(v[:2])>=128 and max(v[2:])<=64:passed+=1
                else:failed.append({"a":r["a"],"b":r["b"],"sample":index,"side":side,"position":pos.tolist(),"occupancies":v})
    return {"coveredProbes":total,"passed":passed,"failed":len(failed),"outsideCompiledCoverage":unknown,"failures":failed}
def run(out):
    p=json.loads(PLAN.read_text());nodes,routes,bridge,design=audit(p);field=Field(p,nodes,routes)
    # Two neighboring owner regions per sector, sampled at two depths, plus
    # explicit landmark and cave regions. Coverage is intentionally bounded.
    targets=[]
    for sector in p["sectors"]:
        for label in ("t1","t3"):
            route=next(r for r in routes if r["a"]==label+"-"+sector["id"] and r["kind"]=="attached_descent")
            targets.append(route["points"][128])
    landmark_targets=[]
    for i in p["islands"]+p["pillars"]:
        pos=nodes[i["id"]]
        # Include the actual solid cap below its nominal top, including
        # landmarks whose top falls exactly on a tile boundary.
        landmark_targets.append((pos[0],pos[1]-12,pos[2]))
    targets.extend(landmark_targets)
    for c in field.caves:targets.append(c["points"][2])
    keys=set()
    for v in targets:
        k=key(v);keys.add(k);keys.add((k[0]+1,k[1],k[2]))
    need(len(keys)<=64,"Preview region budget")
    out.mkdir(parents=True,exist_ok=False);folder=out/"packets";folder.mkdir()
    packets={};rows=[];start=time.perf_counter()
    for k in sorted(keys):
        packet=field.packet(k);packets[k]=packet
        write(folder/("region-%d_%d_%d.json"%k),packet)
        rows.append({"key":list(k),"digest":packet["packetDigest"],"payload":packet["payloadSha256"],**channel_stats(packet)})
    # Full native-cell overlap on independent halo compiles, including negative
    # ownership; use existing packet compare, not seam proxies.
    seams=[]
    for k in sorted(keys):
        other=(k[0]+1,k[1],k[2])
        if other in keys and len(seams)<6:
            a=field.packet(k,HALO);b=field.packet(other,HALO);r=compare(a,b)
            need(r["equal"],"Regional halo mismatch");seams.append({"a":list(k),"b":list(other),**r})
    need(len(seams)==6,"Missing halo proofs")
    chosen=key(targets[0]);before=field.packet(chosen,carved=False);after=packets[chosen];delta=patch(before,after)
    need(delta["changes"],"Trail carve fixture empty")
    need(all(r["after"][1]<=r["before"][1] for r in delta["changes"]),"Unexpected added terrain in trail cut")
    need(decode(apply_patch(before,delta))==decode(after) and decode(apply_patch(after,delta,reverse=True))==decode(before),"Reversible sculpt failure")
    write(out/"trail-cut-patch.json",delta)
    # Compare scalar/vector radial operator at absolute coordinates.
    for a in np.linspace(-math.pi,math.pi,19):
        for d in (0,512,584,1024,1600,2650,3072):
            need(abs(radius(p,d,float(a))-float(radial_profile_radius(p["profile"],p["wallVariation"],p["depth"],np.asarray(d),np.asarray(a),array=np)))<1e-8,"Radial operator parity")
    probes=route_probes(field,packets,routes)
    need(probes["coveredProbes"]>0 and probes["passed"]>0,"No supported route probes in compiled regions")
    # Independently compile a compact native packet at each landmark feature
    # probe. Keep exact packet proof even outside the preview region collection.
    landmarks=[];probe_folder=out/"landmark-packets";probe_folder.mkdir()
    def point_packet(name,point,expected):
        origin=tuple(math.floor(v/4)*4 for v in point)
        box=tuple(v-4 for v in origin)+tuple(v+8 for v in origin)
        packet=compile_sampled_region(p["worldId"],box,lambda x,y,z:field.sample(x,y,z,box),{"field":field.dep,"landmark":name})
        v=native_cell(packet,point)[1]
        ok=v>=128 if expected=="solid" else v<=64
        write(probe_folder/(name+".json"),packet)
        landmarks.append({"id":name,"point":list(point),"expected":expected,"occupancy":v,"verified":ok,"packetDigest":packet["packetDigest"]})
    for i in p["islands"]:
        x,y,z=nodes[i["id"]]
        point_packet(i["id"]+"-cap",(x,y-16,z),"solid")
        point_packet(i["id"]+"-above",(x,y+20,z),"air")
        point_packet(i["id"]+"-underside",(x,y-2*i["radii"][1]-24,z),"air")
    for i in p["pillars"]:
        x,y,z=nodes[i["id"]];a=math.radians(i["angle"])
        point_packet(i["id"]+"-cap",(x,y-20,z),"solid")
        point_packet(i["id"]+"-above",(x,y+20,z),"air")
        # Sample a point strictly within both the tapered root and the
        # uncarved wall, not merely the radius of the nominal blockout.
        d=i["baseDepth"]-12;rr=i["radius"]+i["baseRadius"]*.65
        point_packet(i["id"]+"-root",polar(rr,d,a),"solid")
    for c in field.caves:
        pos=np.asarray(c["points"][2]);name=c["id"]
        point_packet(name+"-floor",pos+[0,-8,0],"solid")
        point_packet(name+"-interior",pos+[0,12,0],"air")
    write(out/"landmark-probes.json",landmarks)
    # Actual packet sections, not concept or engine renders.
    img=Image.new("RGB",(6*160,4*188),(20,30,40));draw=ImageDraw.Draw(img)
    for j,(k,packet) in enumerate(sorted(packets.items())[:24]):
        v=Volume([packet],packet["bounds"]);sl=section(v,"x",k[0]*32+16)
        im=Image.new("RGB",(sl["width"],sl["height"]))
        im.putdata([COLORS.get("Rock") if c[1]>127 else AIR for c in sl["values"]]);im=im.resize((144,144),Image.Resampling.NEAREST)
        x=j%6*160+8;y=j//6*188+8;img.paste(im,(x,y));draw.text((x,y+147),str(k),fill=(230,235,240))
    img.save(out/"native-channel-sections.png")
    report={"schemaVersion":1,"designDigest":design["designDigest"],"fieldDigest":field.dep,
      "regionsCompiled":len(rows),"knownCells":sum(r["voxels"] for r in rows),"worldCells":design["denseGridCellsAvoided"],
      "fullCoverage":False,"seams":seams,"reversibleSubtractionVerified":True,"removedOrReducedVoxels":len(delta["changes"]),
      "routeProbes":{k:v for k,v in probes.items() if k!="failures"},"caveIntents":field.caves,"bridgeApproachCuts":field.approaches,
      "landmarkProbes":{"total":len(landmarks),"passed":sum(r["verified"] for r in landmarks),"failed":[r["id"] for r in landmarks if not r["verified"]]},
      "physicalTraversalVerified":False, "allSampledRoutesPassed":probes["failed"]==0,
      "elapsedOfflineSeconds":round(time.perf_counter()-start,3),"regions":rows,
      "bridgeSurveyVerified":False,"engineVerified":False,"clientVerified":False,"publicationAuthorized":False}
    write(out/"route-probes.json",probes);write(out/"receipt.json",report)
    print("L1_REGIONAL_SCULPT",json.dumps({k:v for k,v in report.items() if k!="regions"},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",type=Path,required=True);run(a.parse_args().out)
