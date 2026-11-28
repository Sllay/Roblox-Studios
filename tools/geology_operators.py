"""R10 geology recipes compile to R07 features; route diagnostics consume R08 voxels."""
from __future__ import annotations
import argparse
from collections import deque
import itertools
import json
import math
from pathlib import Path

from spatial_core import World,ROOT,STEP,bounds,canonical,fields,ident,need,number,vec,load,digest,invalidation,shape_bounds
from terrain_compiler import compile_chunk
from world_observatory import Volume,UNKNOWN,bundle

MAX_RECIPES=64
MAX_PARTS=16
MAX_ROUTE_CELLS=65536
MAX_ROUTES=16
MAX_LAB_CHUNKS=64

def point(x):return list(vec(x))
def radius(x):return number(x,STEP,64000)
def span(b):return bounds(b)
def box(b):return {"kind":"box","bounds":list(span(b))}
def ellipsoid(c,r):return {"kind":"ellipsoid","center":point(c),"radii":point(r)}
def capsule(a,b,r):return {"kind":"capsule","a":point(a),"b":point(b),"radius":radius(r)}
def tapered(center,lo,hi,r0,r1):
    return {"kind":"tapered_column","centerXZ":center,"minY":lo,"maxY":hi,"bottomRadius":r0,"topRadius":r1}

def expand_recipe(r):
    fields(r,("id","node","orderBase","kind","parameters"),("noise",))
    id=ident(r["id"]);ident(r["node"])
    order=r["orderBase"]
    need(type(order) is int and 0<=order<=1000000-MAX_PARTS,"Recipe order base")
    p=r["parameters"];k=r["kind"];parts=[]
    def add(name,shape,op="union",rough=True):
        f={"id":ident(id+"-"+name),"node":r["node"],"order":order+len(parts),"op":op,"shape":shape}
        if rough and "noise" in r:f["noise"]=r["noise"]
        shape_bounds(shape)
        parts.append(f)
    if k=="pillar":
        fields(p,("centerXZ","minY","maxY","bottomRadius","topRadius"))
        add("body",tapered(p["centerXZ"],p["minY"],p["maxY"],radius(p["bottomRadius"]),radius(p["topRadius"])))
    elif k=="terrace":
        fields(p,("centerXZ","minY","stepHeight","radii"))
        c=p["centerXZ"];need(type(c) is list and len(c)==2,"Terrace XZ")
        radii=p["radii"];need(type(radii) is list and 2<=len(radii)<=MAX_PARTS,"Terrace levels")
        radii=[radius(x) for x in radii]
        need(all(a>b for a,b in zip(radii,radii[1:])),"Terrace radii must descend")
        y=number(p["minY"]);h=number(p["stepHeight"],STEP,32000)
        # Nested columns share a base, so no cracks between step levels.
        for i,r0 in enumerate(radii):add(f"step{i:02d}",tapered(c,y,y+h*(i+1),r0,r0))
    elif k=="arch":
        fields(p,("bounds","axis","openingCenter","openingRadius","springY"))
        b=span(p["bounds"]);axis=p["axis"];need(axis in ("x","z"),"Arch passage axis")
        a=0 if axis=="x" else 2;u=2 if a==0 else 0
        center=number(p["openingCenter"]);r0=radius(p["openingRadius"]);spring=number(p["springY"])
        need(b[u]+STEP<=center-r0 and center+r0<=b[u+3]-STEP,"Arch side support too thin")
        need(b[1]+STEP<=spring and spring+r0<=b[4]-STEP,"Arch roof too thin")
        add("mass",box(b))
        # Through-cut: rectangular lower opening, circular crown extruded along axis.
        cut=list(b);cut[a]-=STEP;cut[a+3]+=STEP;cut[u]=center-r0;cut[u+3]=center+r0;cut[1]-=STEP;cut[4]=spring
        add("opening",box(cut),"subtract",False)
        start=[0,0,0];end=[0,0,0];start[a]=b[a]-r0-STEP;end[a]=b[a+3]+r0+STEP
        start[u]=end[u]=center;start[1]=end[1]=spring
        add("crown",capsule(start,end,r0),"subtract",False)
    elif k=="cave":
        fields(p,("points","radius"))
        points=p["points"];need(type(points) is list and 2<=len(points)<=MAX_PARTS+1,"Cave points")
        for i,(a,b) in enumerate(zip(points,points[1:])):add(f"tunnel{i:02d}",capsule(a,b,p["radius"]),"subtract")
    elif k=="overhang":
        fields(p,("supportBounds","shelfCenter","shelfRadii"))
        add("support",box(p["supportBounds"]))
        add("shelf",ellipsoid(p["shelfCenter"],p["shelfRadii"]))
    elif k=="island":
        fields(p,("center","radii"))
        add("body",ellipsoid(p["center"],p["radii"]))
    elif k=="slope":
        fields(p,("bounds","axis","lowTop","highTop","operation"))
        need(p["operation"] in ("union","subtract"),"Slope operation")
        add("ramp",{"kind":"ramp","bounds":list(span(p["bounds"])),"axis":p["axis"],"lowTop":p["lowTop"],"highTop":p["highTop"]},p["operation"])
    else:raise ValueError("Unknown geology recipe")
    need(1<=len(parts)<=MAX_PARTS,"Recipe part budget")
    return parts

def compile_recipes(base,recipe):
    original=World(base)
    fields(recipe,("schemaVersion","worldId","recipes"))
    need(type(recipe["schemaVersion"]) is int and recipe["schemaVersion"]==1 and recipe["worldId"]==original.id,"Recipe identity")
    rows=recipe["recipes"];need(type(rows) is list and 1<=len(rows)<=MAX_RECIPES,"Recipe count")
    ids=set();ranges=[];features=list(original.ordered);mapping=[]
    for row in sorted(rows,key=lambda x:x["id"]):
        id=ident(row["id"]);need(id not in ids,"Duplicate recipe ID");ids.add(id)
        parts=expand_recipe(row)
        # Reserve stable slots, even if a later edit changes the number of parts.
        lo=row["orderBase"];hi=lo+MAX_PARTS
        need(all(hi<=a or lo>=b for a,b in ranges),"Recipe order slots overlap")
        need(all(not lo<=f["order"]<hi for f in original.ordered),"Recipe order slots collide with base")
        ranges.append((lo,hi));features.extend(parts)
        mapping.append({"id":id,"kind":row["kind"],"featureIds":[f["id"] for f in parts],"orderBase":lo})
    w=World({**original.spec,"features":features})
    return w,{"schemaVersion":1,"baseWorldDigest":original.world_digest,"recipeDigest":digest(sorted(rows,key=lambda x:x["id"])),
              "worldDigest":w.world_digest,"recipes":mapping,"featureCount":len(features),"invalidation":invalidation(original,w),
              "evidenceLevel":"offline","remoteMutationAuthorized":False}

def route(volume,request):
    fields(request,("id","start","end","kind","solidThreshold","liquidThreshold","clearanceCells"))
    id=ident(request["id"]);start=vec(request["start"],True);end=vec(request["end"],True)
    need(request["kind"] in ("dry_air","solid"),"Route kind")
    s,l,c=(request[k] for k in ("solidThreshold","liquidThreshold","clearanceCells"))
    need(type(s) is int and 1<=s<=255 and type(l) is int and 1<=l<=255 and type(c) is int and 0<=c<=2,"Route threshold/clearance")
    need(math.prod(volume.shape)<=MAX_ROUTE_CELLS,"Connectivity ROI budget")
    need(volume.has(start) and volume.has(end),"Route anchors outside ROI")
    need(request["kind"]!="solid" or c==0,"Solid connectivity clearance unsupported")
    offsets=list(itertools.product(range(-c,c+1),repeat=3))
    cache={}
    def passable(k):
        if k in cache:return cache[k]
        result=True
        for d in offsets:
            v=volume.get(tuple(k[i]+d[i] for i in range(3)))
            if v==UNKNOWN or (v[1]<s if request["kind"]=="solid" else v[1]>=s or v[2]>=l):
                result=False;break
        cache[k]=result;return result
    q=deque();prev={}
    if passable(start) and passable(end):q.append(start);prev[start]=None
    while q and end not in prev:
        k=q.popleft()
        for a in range(3):
            for d in (-1,1):
                v=list(k);v[a]+=d;v=tuple(v)
                if v not in prev and volume.has(v) and passable(v):
                    prev[v]=k;q.append(v)
    path=[]
    if end in prev:
        k=end
        while k is not None:path.append(list(k));k=prev[k]
        path.reverse()
    return {"id":id,"kind":request["kind"],"connected":bool(path),"pathCells":path,"visitedCells":len(prev),
            "completeCoverage":volume.receipt()["completeCoverage"],"clearanceCells":c,
            "method":"6_neighbor_thresholded_voxel_connectivity","runtimeTraversabilityCertified":False}

def inspect_lab(world,profile,lab):
    fields(lab,("bounds","routes"))
    roi=bounds(lab["bounds"],True)
    keys=world.chunk_keys(roi)
    need(1<=len(keys)<=MAX_LAB_CHUNKS,"Lab chunk budget")
    need(math.prod((roi[i+3]-roi[i])//STEP for i in range(3))<=MAX_ROUTE_CELLS,"Lab ROI budget")
    req=lab["routes"];need(type(req) is list and 1<=len(req)<=MAX_ROUTES,"Route count")
    need(len({r["id"] for r in req})==len(req),"Duplicate route ID")
    v=Volume([compile_chunk(world,k,profile) for k in keys],roi)
    routes=[route(v,r) for r in req]
    return v,{"schemaVersion":1,"worldDigest":world.world_digest,"volume":v.receipt(),"routes":routes,
              "allConnected":all(r["connected"] for r in routes),"runtimeTraversabilityCertified":False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",type=Path,required=True);p.add_argument("--recipes",type=Path,required=True)
    p.add_argument("--profile",type=Path);p.add_argument("--lab",type=Path);p.add_argument("--out",type=Path)
    a=p.parse_args(argv)
    try:
        w,r=compile_recipes(load(a.base),load(a.recipes))
        if a.lab:
            need(a.profile is not None and a.out is not None,"Lab requires profile and output")
            v,proof=inspect_lab(w,load(a.profile),load(a.lab))
            manifest=bundle(v,a.out)
            r.update(lab=proof,observatoryManifestDigest=manifest["manifestDigest"])
        else:need(a.profile is None and a.out is None,"Profile/output require lab")
        print(json.dumps({"world":w.spec,"receipt":r},ensure_ascii=False,allow_nan=False))
        return 3 if a.lab and not r["lab"]["allConnected"] else 0
    except (ValueError,OSError,TypeError,KeyError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
