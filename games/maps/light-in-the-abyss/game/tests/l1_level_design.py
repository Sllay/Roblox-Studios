"""Concept-to-blockout fixture. Shared Spatial Core digest/coordinate conventions.
Analytical design surfaces and sampled route centerlines only, not native voxels.
"""
from __future__ import annotations
import argparse, math, json, sys
from pathlib import Path
from collections import Counter, deque
from xml.sax.saxutils import escape
ROOT=Path(__file__).resolve().parents[5]
sys.path.insert(0,str(ROOT/"tools"))
from spatial_core import canonical,digest,need,bounds,contains
PLAN=Path(__file__).resolve().parents[2]/"docs/l1/level-design-v2.json"
TAU=2*math.pi

def clamp(v,a=0,b=1):return max(a,min(b,v))
def fade(p,d):
    a,b,c,e=p["wallVariation"]["depthWarpFade"]
    return clamp(min((d-a)/(b-a),(e-d)/(e-c)))
def warped(p,d,a):
    return clamp(d+p["wallVariation"]["depthWarpStuds"]*fade(p,d)*math.sin(2*a+.6),0,p["depth"])
def radius(p,d,a):
    q=warped(p,d,a);v=p["wallVariation"];w=v["terraceWidthVariation"]
    widths=[p["profile"][i-1]["r"]-p["profile"][i]["r"] for i in range(2,11,2)]
    varied=[width*(1+w["primary"]*math.sin(2*a+i*w["phaseStep"])+w["secondary"]*math.sin(3*a+i*w["secondaryPhaseStep"]+w["secondaryPhase"])) for i,width in enumerate(widths)]
    scale=sum(widths)/sum(varied)
    rs=[p["profile"][0]["r"]];k=0
    for i in range(1,len(p["profile"])):
        diff=p["profile"][i-1]["r"]-p["profile"][i]["r"]
        if i%2==0 and i<=10:diff=varied[k]*scale;k+=1
        rs.append(rs[-1]-diff)
    r=rs[-1]
    for i,(lo,hi) in enumerate(zip(p["profile"],p["profile"][1:])):
        if q<=hi["d"]:
            r=rs[i]+(rs[i+1]-rs[i])*(q-lo["d"])/(hi["d"]-lo["d"]);break
    return r+v["amplitude"]*(.55*math.sin(3*a+d*v["phasePerDepth"])+.3*math.sin(5*a-1)+.15*math.sin(7*a+2))*(1-v["amplitudeDepthFade"]*d/p["depth"])
def level_depth(p,mid,a):
    d=mid
    for _ in range(32):
        d=mid-p["wallVariation"]["depthWarpStuds"]*fade(p,d)*math.sin(2*a+.6)
    need(abs(warped(p,d,a)-mid)<.01,"Terrace inverse failed")
    return d
def polar(r,d,a):return (r*math.sin(a),-d,-r*math.cos(a))
def trail_point(p,d,a):return polar(radius(p,d,a)+p["trail"]["wallInset"],d,a)
def metrics(points):
    segments=[(math.hypot(b[0]-a[0],b[2]-a[2]),abs(b[1]-a[1])) for a,b in zip(points,points[1:])]
    need(all(x>0 for x,y in segments),"Degenerate route")
    return {"lengthStuds":round(sum(math.hypot(x,y) for x,y in segments),3),"maxSampledGrade":round(max(y/x for x,y in segments),6)}
def sample_route(p,m0,m1,a,b,ring=False):
    d0=level_depth(p,m0,a);d1=level_depth(p,m1,b)
    points=[]
    for k in range(p["trail"]["routeSamples"]+1):
        t=k/p["trail"]["routeSamples"];az=a+(b-a)*t
        d=level_depth(p,m0,az) if ring else d0+(d1-d0)*t
        points.append(trail_point(p,d,az))
    return points,metrics(points)
def audit(p):
    need(p["worldId"]=="light-in-the-abyss" and p["status"]=="candidate_not_art_approved","Design scope")
    bounds(p["bounds"],True)
    need(p["profile"][0]["d"]==0 and p["profile"][-1]["d"]==p["depth"],"Depth coverage")
    need(all(b["d"]>a["d"] and b["r"]<=a["r"] for a,b in zip(p["profile"],p["profile"][1:])),"Profile")
    need(p["openingDiameter"]==2*p["profile"][0]["r"],"Opening")
    need(p["trail"]["wallInset"]-p["trail"]["width"]/2>=p["trail"]["minWallSupport"],"Radial support reserve")
    # Native-resolution scale accounting, not allocation.
    cells=math.prod((p["bounds"][i+3]-p["bounds"][i])//p["voxelStuds"] for i in range(3))
    sectors=p["sectors"];n=len(sectors);mids=[0]+[sum(t["d"])/2 for t in p["terraces"]]
    labels=["surface"]+[t["id"] for t in p["terraces"]]
    nodes={};routes=[]
    def key(k,j):return labels[k]+"-"+sectors[j%n]["id"]
    def angle(j):return math.radians(sectors[j%n]["angle"])+TAU*(j//n)
    for k,mid in enumerate(mids):
        for j in range(n):
            a=angle(j);nodes[key(k,j)]=trail_point(p,level_depth(p,mid,a),a)
            points,met=sample_route(p,mid,mid,a,angle(j+1),True)
            need(met["maxSampledGrade"]<=p["trail"]["maxGrade"],"Ring grade")
            routes.append({"a":key(k,j),"b":key(k,j+1),"kind":"terrace_ring","points":points,**met})
            if k==len(mids)-1:continue
            for off in (1,2,3):
                target=j+off*(1 if k%2==0 else -1)
                points,met=sample_route(p,mid,mids[k+1],a,angle(target))
                if met["maxSampledGrade"]<=p["trail"]["maxGrade"]:
                    routes.append({"a":key(k,j),"b":key(k+1,target),"kind":"attached_descent","points":points,**met});break
            else:raise ValueError("No feasible sampled descent")
    # A node is reachable by proposed centerlines; terrain carving remains pending.
    adj={k:set() for k in nodes}
    for r in routes:adj[r["a"]].add(r["b"]);adj[r["b"]].add(r["a"])
    seen=set();q=deque([key(0,0)])
    while q:
        v=q.popleft()
        if v in seen:continue
        seen.add(v);q.extend(adj[v]-seen)
    need(seen==set(nodes),"Disconnected proposed trail graph")
    island_gaps={};pillar_roots={}
    for i in p["islands"]:
        a=math.radians(i["angle"]);x,y,z=polar(i["radius"],i["topDepth"],a);rx,ry,rz=i["radii"]
        nodes[i["id"]]=(x,y,z);gap=math.inf
        for k in range(21):
            t=k/20;d=i["topDepth"]+2*ry*t;f=math.sqrt(max(0,1-(2*t-1)**2))
            for j in range(72):
                b=TAU*j/72;X=x+rx*f*math.cos(b);Z=z+rz*f*math.sin(b)
                gap=min(gap,radius(p,d,math.atan2(X,-Z))-math.hypot(X,Z))
        need(gap>64,"Island too close to wall in sampled blockout")
        island_gaps[i["id"]]=round(gap,3)
    for i in p["pillars"]:
        a=math.radians(i["angle"]);nodes[i["id"]]=polar(i["radius"],i["topDepth"],a)
        overlap=i["radius"]+i["baseRadius"]-radius(p,i["baseDepth"],a)
        topgap=radius(p,i["topDepth"],a)-i["radius"]-i["topRadius"]
        need(overlap>64 and topgap>64,"Pillar ground/top separation")
        pillar_roots[i["id"]]={"sampledRootOverlap":round(overlap,3),"sampledTopGap":round(topgap,3)}
    bridge=[]
    for r in p["bridgeIntents"]:
        a,b=nodes[r["a"]],nodes[r["b"]];met=metrics([a,b])
        need(met["maxSampledGrade"]<=p["bridgePolicy"]["maxGrade"],"Bridge endpoint grade")
        bridge.append({**r,**met,"clearanceSurveyVerified":False,"landingVerified":False})
    need(all(not any(i["id"] in (r["a"],r["b"]) for r in bridge) for i in p["islands"] if i["access"]=="glider_future"),"Isolated island unexpectedly linked")
    return nodes,routes,bridge,{"designDigest":digest(p),"sampledTrailNodes":len(seen),"trailKinds":dict(Counter(r["kind"] for r in routes)),
        "maxSampledTrailGrade":max(r["maxSampledGrade"] for r in routes),"islandWallGapsStuds":island_gaps,
        "pillarRootSamples":pillar_roots,"bridgeEndpointGrades":{r["id"]:r["maxSampledGrade"] for r in bridge},
        "denseGridCellsAvoided":cells,"nativeTerrainVerified":False,"bridgeClearanceVerified":False,
        "physicalTraversalVerified":False,"clientVerified":False,"artApproved":False,"remoteMutationAuthorized":False}
def export_obj(p,out):
    # Geometry of the analytical field, not final Terrain/props. Open boundary
    # at L2, closed caps on pillars/islands; trail and bridge intents separate.
    vertices=[];faces=[]
    def rings(rows,closed=False):
        start=len(vertices)+1;n=len(rows[0]);vertices.extend(v for row in rows for v in row)
        for k in range(len(rows)-1):
            for j in range(n):
                a=start+k*n+j;b=start+k*n+(j+1)%n;c=b+n;d=a+n
                faces.extend([(a,b,c),(a,c,d)])
        if closed:
            for k in (0,len(rows)-1):
                for j in range(1,n-1):faces.append((start+k*n,start+k*n+j,start+k*n+j+1))
    a=[TAU*j/144 for j in range(144)]
    depths=sorted(set(range(0,p["depth"]+1,16))|{r["d"] for r in p["profile"]})
    rings([[polar(radius(p,d,t),d,t) for t in a] for d in depths])
    rings([[polar(radius(p,0,t),0,t) for t in a],[polar(4000,0,t) for t in a]])
    for i in p["pillars"]:
        x,y,z=polar(i["radius"],i["topDepth"],math.radians(i["angle"]))
        rows=[]
        for k in range(17):
            u=k/16;r=i["topRadius"]+(i["baseRadius"]-i["topRadius"])*u
            rows.append([(x+r*math.cos(t),-i["topDepth"]-(i["baseDepth"]-i["topDepth"])*u,z+r*math.sin(t)) for t in a[::4]])
        rings(rows,True)
    for i in p["islands"]:
        x,y,z=polar(i["radius"],i["topDepth"],math.radians(i["angle"]));rx,ry,rz=i["radii"]
        rows=[]
        for k in range(17):
            t=math.pi*k/16
            rows.append([(x+rx*math.sin(t)*math.cos(b),y-ry+ry*math.cos(t),z+rz*math.sin(t)*math.sin(b)) for b in a[::4]])
        rings(rows)
    with out.open("w") as f:
        f.write("# L1 analytical design blockout; studs, +Y up; not Roblox Terrain\n")
        for v in vertices:f.write("v %.4f %.4f %.4f\n"%v)
        for face in faces:f.write("f %d %d %d\n"%face)
    return {"vertices":len(vertices),"triangles":len(faces)}
def export_svg(p,nodes,routes,bridge,out):
    # Orthographic top projection and actual radial wall sections.
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="800" viewBox="0 0 1280 800">',
           '<rect width="1280" height="800" fill="#172633"/>',
           '<g font-family="Arial,sans-serif" fill="#f1f4f2"><text x="35" y="42" font-size="26" font-weight="bold">Light in the Abyss — L1 blockout v2</text><text x="35" y="68" font-size="14">Analytical geometry • studs • provisional design, not engine render</text>']
    def path(points,fill,stroke,width=1):
        data=" ".join(f"{x:.1f},{y:.1f}" for x,y in points)
        return f'<polyline points="{data}" fill="{fill}" stroke="{stroke}" stroke-width="{width}"/>'
    def top(v):return (350+v[0]*.087,410+v[2]*.087)
    parts.append('<text x="35" y="105" font-size="17">Top view / 360°</text>')
    for k,mid in enumerate([0]+[sum(t["d"])/2 for t in p["terraces"]]):
        pts=[top(polar(radius(p,level_depth(p,mid,a),a),mid,a)) for a in [TAU*j/180 for j in range(181)]]
        parts.append(path(pts,["#587345","#77944a","#688940","#54773c","#42643b","#344e39"][k],"#a9c57d",1))
    for r in routes:
        if r["kind"]=="attached_descent":parts.append(path([top(v) for v in r["points"][::8]],"none","#d9bd7d",1))
    for r in bridge:parts.append(path([top(nodes[r["a"]]),top(nodes[r["b"]])],"none","#e9a35b",1.5))
    for i in p["pillars"]+p["islands"]:
        x,y=top(nodes[i["id"]]);rad=i.get("topRadius",i.get("radii",[100])[0])*.087
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rad:.1f}" fill="#bdd56b" stroke="#1e3836"/><text x="{x+rad+3:.1f}" y="{y:.1f}" font-size="10">{escape(i["id"])}</text>')
    for panel,a in enumerate((0,math.pi/2)):
        cx=970;sy=130+panel*320;scale=.073;dy=.082
        parts.append(f'<text x="708" y="{sy-14}" font-size="17">Section {"N–S" if panel==0 else "E–W"}</text>')
        for side in (-1,1):
            az=a+(math.pi if side<0 else 0)
            pts=[(cx+side*radius(p,d,az)*scale,sy+d*dy) for d in range(0,p["depth"]+1,16)]
            pts+=[(cx+side*4000*scale,sy+p["depth"]*dy),(cx+side*4000*scale,sy),pts[0]]
            parts.append(path(pts,"#68766d","#a9c57d",1.5))
        for d in [0,512,1024,1536,2048,2560,3072]:
            parts.append(f'<text x="674" y="{sy+d*dy+4:.1f}" font-size="10">{d}</text>')
        parts.append(f'<line x1="{cx}" y1="{sy}" x2="{cx}" y2="{sy+3072*dy}" stroke="#a3c7d9" stroke-dasharray="3 6" opacity=".4"/>')
    parts.append('<text x="35" y="770" font-size="13">Tan: proposed attached trails • Orange: bridge intents • Green: island/pillar tops • L2 reserved</text></g></svg>')
    out.write_text("".join(parts),encoding="utf-8")
def main():
    a=argparse.ArgumentParser();a.add_argument("--out",type=Path,required=True);args=a.parse_args()
    p=json.loads(PLAN.read_text());nodes,routes,bridge,report=audit(p)
    args.out.mkdir(parents=True,exist_ok=False)
    report["blockoutMesh"]=export_obj(p,args.out/"blockout.obj")
    export_svg(p,nodes,routes,bridge,args.out/"blockout.svg")
    (args.out/"route-intents.json").write_bytes(canonical({"nodes":nodes,"routes":routes,"bridges":bridge})+b"\n")
    (args.out/"receipt.json").write_bytes(canonical(report)+b"\n")
    print("L1_LEVEL_DESIGN_BLOCKOUT",json.dumps(report,sort_keys=True))
if __name__=="__main__":main()
