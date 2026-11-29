"""Source-authored native flora: no external asset content, uploads or permissions.

Build real Model/Part instances into the candidate's ServerStorage. Preserve
exact local roots, dimensions, source identity and offline placement evidence.
The session runtime only aligns contact and moves certified models to Workspace.
This is original stylized native geometry, not a copy of a catalog component.
"""
from collections import defaultdict, Counter
from pathlib import Path
import json, math
import numpy as np
from spatial_core import canonical, digest, need
from l1_certification import name, script_source

SOURCE="game/tests/l1_native_ecology.py"
CONTACT_SHIFT=1.0
MAX_PARTS=35000

def unit(v):
    a=np.asarray(v,dtype=float);length=np.linalg.norm(a)
    need(length>0,"Zero plant axis")
    return a/length

def limb(name_,a,b,r,color):
    a,b=np.array(a,dtype=float),np.array(b,dtype=float)
    x=unit(b-a);ref=np.array([0,0,1.]) if abs(x[1])>.9 else np.array([0,1.,0])
    z=unit(np.cross(x,ref));y=unit(np.cross(z,x))
    return {"name":name_,"shape":"Cylinder","center":((a+b)/2).tolist(),
            "size":[float(np.linalg.norm(b-a)),2*r,2*r],"rotation":np.column_stack((x,y,z)).tolist(),
            "material":"Wood","color":color}

def crown(name_,pos,diameter,color):
    return {"name":name_,"shape":"Ball","center":list(pos),"size":[diameter]*3,
            "rotation":np.eye(3).tolist(),"material":"SmoothPlastic","color":color}

def variant(kind,v):
    bark=[.34,.24,.15] if v%2==0 else [.29,.22,.16]
    green=[[.28,.49,.24],[.35,.55,.27],[.23,.43,.22]][v]
    shade=[max(0,x-.045) for x in green];light=[min(1,x+.055) for x in green]
    lean=(-.4,0,.4)[v]
    if kind=="broadleaf":
        root=.43;parts=[
            limb("Trunk",(0,0,0),(0,5.6,0),root,bark),
            limb("Fork",(0,4.0,0),(1.45+lean,7.3,.35),.24,bark),
            limb("Branch",(0,4.7,0),(-1.55,6.6,-.55),.20,bark),
            crown("CrownCore",(lean,8.25,0),5.6,green),
            crown("CrownEast",(1.9+lean,7.45,.65),4.4,light),
            crown("CrownWest",(-2.0,7.25,-.45),4.5,shade),
            crown("CrownBack",(-.35,7.6,-1.8),3.8,green)]
    elif kind=="spire":
        root=.34;parts=[
            limb("Trunk",(0,0,0),(0,9.5,0),root,bark),
            crown("LowerCanopy",(lean,5.0,0),5.0,shade),
            crown("MiddleCanopy",(-.15,7.0,.2),4.1,green),
            crown("UpperCanopy",(.1,9.0,-.15),3.0,green),
            crown("Tip",(.05,10.5,0),1.9,light)]
    elif kind=="brush":
        root=.23;parts=[
            limb("RootStem",(0,0,0),(0,.95,0),root,bark),
            crown("FoliageCore",(0,1.65,0),2.7,green),
            crown("FoliageLeft",(-.9,1.2,.25),1.85,shade),
            crown("FoliageRight",(.85+lean*.4,1.35,-.25),2.0,light)]
    else:raise ValueError("Unknown native flora family")
    lo=np.full(3,np.inf);hi=-lo
    for part in parts:
        r=np.array(part["rotation"]);c=np.array(part["center"]);size=np.array(part["size"])
        need(np.all(size>=.1) and np.allclose(r.T@r,np.eye(3),atol=1e-8) and abs(np.linalg.det(r)-1)<1e-8,"Invalid plant geometry")
        extent=np.abs(r)@(size/2);lo=np.minimum(lo,c-extent);hi=np.maximum(hi,c+extent)
    need(lo[1]>=-1e-7 and abs(lo[1])<1e-7,"Root must meet exact local Y=0")
    need(len(parts)<=7 and len({p["name"] for p in parts})==len(parts),"Native model budget")
    dims=[float(2*max(abs(lo[0]),abs(hi[0]))),float(hi[1]),float(2*max(abs(lo[2]),abs(hi[2])))]
    body={"name":f"L1_{kind}_{v+1}","family":kind,"variant":v+1,
          "source":SOURCE,"kind":"original_native_model","dimensionsStuds":dims,
          "rootLocal":[0,0,0],"rootRadius":root,"partCount":len(parts),
          "externalAssetIds":[],"thirdPartyContent":False,"parts":parts}
    return {**body,"modelKey":digest(body)}

def catalog():
    return {a["modelKey"]:a for a in (variant(k,v) for k in ("broadleaf","spire","brush") for v in range(3))}

def reference(a):
    return {k:v for k,v in a.items() if k!="parts"}

def choose(rule,stable,models):
    family={"surface-tree":"broadleaf","surface-columnar-tree":"spire",
            "floor-bush":"brush","wall-bush":"brush","ceiling-bush":"brush"}[rule["id"]]
    options=sorted((a for a in models.values() if a["family"]==family),key=lambda a:a["variant"])
    return reference(options[int(stable[:8],16)%len(options)])

def scale_range(asset):
    return {"broadleaf":(.78,1.18),"spire":(.75,1.10),"brush":(.85,1.35)}[asset["family"]]

def part_props(part,row):
    basis=row["basis"];r=np.column_stack([basis["right"],basis["up"],basis["back"]])
    scale=row["scale"];anchor=np.array(row["anchorStuds"])
    p=anchor+r@(np.array(part["center"])*scale)
    rotation=r@np.array(part["rotation"]);size=np.array(part["size"])*scale
    need(np.all(size>=.05) and np.allclose(rotation.T@rotation,np.eye(3),atol=1e-7),"Native placement transform")
    # Independent, conservative bounds of each realized part. Model's nominal
    # bounds are padded for the bounded contact correction used by the session.
    extent=np.abs(rotation)@(size/2)
    bounds=row["bodyBounds"]
    need(all(p[i]-extent[i]>=bounds[i]-1e-6 and p[i]+extent[i]<=bounds[i+3]+1e-6 for i in range(3)),"Native part outside placement envelope")
    return {"Anchored":True,"CanCollide":False,"CanTouch":False,"CanQuery":False,
            "CastShadow":part["material"]=="Wood","Shape":part["shape"],"Material":part["material"],
            "Color":part["color"],"Size":size.tolist(),"CFrame":p.tolist()+rotation.ravel().tolist(),
            "TopSurface":"Smooth","BottomSurface":"Smooth"}

def compose(rows):
    models=catalog();regions=defaultdict(list);expected={};parts=0
    for row in rows:
        a=models[row["asset"]["modelKey"]]
        need(reference(a)==row["asset"],"Original model provenance mismatch")
        id=row["id"];need(id not in expected,"Duplicate native model")
        children=[{"Name":part["name"],"ClassName":"Part","Properties":part_props(part,row)} for part in a["parts"]]
        model={"Name":id,"ClassName":"Model","Children":children}
        contact={"id":id,"assetKey":a["modelKey"],"anchor":row["anchorStuds"],
                 "normal":row["normal"],"right":row["basis"]["right"],"back":row["basis"]["back"],
                 "radius":a["rootRadius"]*row["scale"]*.65,"partCount":len(children)}
        regions[tuple(row["region"])].append((model,contact))
        expected[id]=children;parts+=len(children)
    need(0<len(expected)<=5000 and parts<=MAX_PARTS,"Native flora scene budget")
    groups=[]
    for i,(region,items) in enumerate(sorted(regions.items())):
        label=f"Region{i:04d}"
        ordered=sorted(items,key=lambda x:x[0]["Name"])
        groups.append({"name":label,"region":list(region),"models":[m for m,_ in ordered],"contacts":[c for _,c in ordered]})
    contacts=[{"name":g["name"],"region":g["region"],"rows":g["contacts"]} for g in groups]
    meta={"groups":len(groups),"models":len(expected),"parts":parts,"contactShiftStuds":CONTACT_SHIFT,
          "catalogDigest":digest([models[k] for k in sorted(models)]),"contactManifestDigest":digest(contacts),
          "sourceNative":True,"externalAssetIds":[]}
    return groups,contacts,meta,expected

def embed(dest,data,rows):
    groups,contacts,meta,expected=compose(rows)
    store=dest/"src/ServerStorage/L1NativeEcology";store.mkdir(parents=True)
    for i,(g,c) in enumerate(zip(groups,contacts)):
        (store/(g["name"]+".model.json")).write_bytes(canonical({"ClassName":"Folder","Children":g["models"]})+b"\n")
        payload=canonical(c).decode("ascii");need(len(payload)<120000 and "]=]" not in payload,"Contact payload budget")
        (data/f"Props{i:04d}.luau").write_text("return [=["+payload+"]=]\n")
    return meta,contacts,expected

def props(item):
    return {n.get("name").lower():n for n in item.findall("./Properties/*") if n.get("name")}

def vector(node,keys):
    return np.array([float(node.findtext(k)) for k in keys])

def verify(root,meta,contacts,expected):
    stores=[i for i in root.iter("Item") if name(i)=="L1NativeEcology"]
    need(len(stores)==1 and stores[0].get("class")=="Folder","Missing embedded native flora")
    actual={};actual_contacts={};parts=0
    folder=stores[0];region_names=set()
    for region in folder.findall("Item"):
        label=name(region);need(region.get("class")=="Folder" and label not in region_names,"Native flora region")
        region_names.add(label);actual_contacts[label]=set()
        for model in region.findall("Item"):
            id=name(model);need(model.get("class")=="Model" and id in expected and id not in actual,"Native flora model identity")
            actual[id]=model;actual_contacts[label].add(id)
            planned={r["Name"]:r["Properties"] for r in expected[id]}
            children=model.findall("Item")
            need(len(children)==len(planned),"Native flora part count")
            seen=set()
            for part in children:
                n=name(part);need(part.get("class")=="Part" and n in planned and n not in seen and not part.findall("Item"),"Unexpected model content")
                seen.add(n);p=props(part);target=planned[n]
                for prop,value in (("anchored","true"),("cancollide","false"),("cantouch","false"),("canquery","false")):
                    need(p[prop].text.lower()==value,"Native flora physics mismatch")
                cf=vector(p["cframe"],["X","Y","Z"]+[f"R{i}{j}" for i in range(3) for j in range(3)])
                size=vector(p["size"],["X","Y","Z"])
                need(np.allclose(cf,target["CFrame"],rtol=0,atol=.001) and np.allclose(size,target["Size"],rtol=0,atol=.001),"Native flora geometry mismatch")
                need(int(p["shape"].text)=={"Ball":0,"Cylinder":2}[target["Shape"]],"Native flora shape mismatch")
                parts+=1
    need(len(actual)==meta["models"] and parts==meta["parts"] and len(region_names)==meta["groups"],"Incomplete native flora scene")
    embedded=[]
    for i in root.iter("Item"):
        n=name(i)
        if n and n.startswith("Props") and len(n)==9 and n[5:].isdigit():
            embedded.append((n,json.loads(script_source(i).text.split("[=[",1)[1].split("]=]",1)[0])))
    need([v for _,v in sorted(embedded)]==contacts,"Native contact manifest mismatch")
    need(all(actual_contacts[g["name"]]=={r["id"] for r in g["rows"]} for g in contacts),"Native model region mismatch")
    return {"models":len(actual),"parts":parts,"regions":len(region_names),"geometryVerified":True,
            "contactManifestVerified":True,"externalDependencies":0,"nativeGeometry":True}
