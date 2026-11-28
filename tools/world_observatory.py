"""R09: evidence-bound voxel observatory. Offline data visualizations, never game renders."""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

from PIL import Image,ImageDraw
from spatial_core import STEP,ROOT,bounds,canonical,digest,need
from terrain_compiler import MATERIALS,decode,cell_rows,read_packet

VERSION=1
MAX_CELLS=524288
MAX_AXIS=512
MAX_PACKETS=128
MAX_ISO=65536
UNKNOWN=(255,0,0)
AXES={"x":0,"y":1,"z":2}
AIR=(23,32,43)
MISSING=(194,71,145)
WATER=(55,143,215)
COLORS={
    "Rock":(139,144,151),"Grass":(89,151,81),"Ground":(148,111,77),
    "Mud":(108,82,61),"Sand":(218,194,137),"Slate":(90,104,122),
    "Basalt":(73,76,83),"Limestone":(193,192,173),"Sandstone":(190,139,90),
    "Snow":(237,242,247),"Ice":(153,205,229),"Glacier":(109,168,211),
    "CrackedLava":(208,94,47),"Asphalt":(73,78,85),"Pavement":(151,155,159),
    "Cobblestone":(126,132,140),"Concrete":(169,172,174),"Brick":(168,91,74),
    "Salt":(227,222,211),"LeafyGrass":(65,130,71),"WoodPlanks":(160,116,73)
}
DIFF_COLORS={"unknown":MISSING,"unchanged":(48,56,65),"added":(70,184,115),
             "removed":(224,88,76),"solid":(239,160,63),"liquid":WATER,
             "material":(193,162,239),"multiple":(245,215,99)}

class Volume:
    def __init__(self,packets,roi):
        self.bounds=bounds(roi,True)
        self.origin=tuple(x//STEP for x in self.bounds[:3])
        self.end=tuple(x//STEP for x in self.bounds[3:])
        self.shape=tuple(self.end[i]-self.origin[i] for i in range(3))
        n=math.prod(self.shape)
        need(all(x<=MAX_AXIS for x in self.shape) and n<=MAX_CELLS,"Observatory ROI budget; subdivide")
        need(type(packets) is list and 1<=len(packets)<=MAX_PACKETS,"Packet count budget")
        self.data=bytearray(bytes(UNKNOWN)*n)
        self.world_id=None;self.sources={};self.known=0
        for p in packets:
            raw=decode(p)
            if self.world_id is None:self.world_id=p["worldId"]
            need(p["worldId"]==self.world_id,"Cross-world packet")
            self.sources[p["packetDigest"]]={"packetDigest":p["packetDigest"],"payloadSha256":p["payloadSha256"],
                "bounds":p["bounds"],"reportedEvidenceLevel":p["evidenceLevel"]}
            for k,v in cell_rows(p,raw):
                if not self.has(k):continue
                i=self.index(k)
                old=tuple(self.data[i:i+3])
                need(old==UNKNOWN or old==v,"Conflicting overlapping packets")
                if old==UNKNOWN:self.known+=1
                self.data[i:i+3]=bytes(v)
        need(self.known>0,"No packet coverage in ROI")

    def has(self,k):
        return all(self.origin[i]<=k[i]<self.end[i] for i in range(3))

    def index(self,k):
        a,b,c=(k[i]-self.origin[i] for i in range(3))
        return (a*self.shape[1]*self.shape[2]+b*self.shape[2]+c)*3

    def get(self,k):
        if not self.has(k):return UNKNOWN
        i=self.index(k);return tuple(self.data[i:i+3])

    def cells(self):
        return itertools.product(*(range(self.origin[i],self.end[i]) for i in range(3)))

    def receipt(self):
        return {"worldId":self.world_id,"bounds":list(self.bounds),"shape":list(self.shape),
            "knownCells":self.known,"unknownCells":math.prod(self.shape)-self.known,
            "completeCoverage":self.known==math.prod(self.shape),
            "sources":[self.sources[k] for k in sorted(self.sources)],
            "volumeSha256":hashlib.sha256(self.data).hexdigest(),
            "evidenceLevel":"offline_visualization","nativeSourceIndependentlyVerified":False,"clientRendered":False}

def plane(v,axis):
    need(axis in AXES,"Axis must be x/y/z")
    a=AXES[axis]
    u,w={0:(2,1),1:(0,2),2:(0,1)}[a]
    cols=range(v.origin[u],v.end[u])
    rows=range(v.end[w]-1,v.origin[w]-1,-1) if w==1 else range(v.origin[w],v.end[w])
    return a,u,w,cols,rows

def position(a,u,w,t,x,y):
    p=[0,0,0];p[a]=t;p[u]=x;p[w]=y
    return tuple(p)

def section(v,axis,cell):
    a,u,w,cols,rows=plane(v,axis)
    need(type(cell) is int and v.origin[a]<=cell<v.end[a],"Slice outside ROI")
    values=[v.get(position(a,u,w,cell,x,y)) for y in rows for x in cols]
    return {"axis":axis,"cell":cell,"centerStuds":cell*STEP+2,
        "horizontalAxis":"xyz"[u],"verticalAxis":"xyz"[w],"rowOrder":"descending" if w==1 else "ascending",
        "width":len(cols),"height":len(rows),"values":values}

def projection(v,axis,side="max",threshold=1):
    a,u,w,cols,rows=plane(v,axis)
    need(side in ("min","max") and type(threshold) is int and 1<=threshold<=255,"Projection options")
    ray=range(v.end[a]-1,v.origin[a]-1,-1) if side=="max" else range(v.origin[a],v.end[a])
    values=[];depths=[];statuses=[]
    for y in rows:
        for x in cols:
            hit=(0,0,0);depth=None;status="empty"
            for t in ray:
                c=v.get(position(a,u,w,t,x,y))
                if c==UNKNOWN:
                    hit=UNKNOWN;status="unknown_occlusion";break
                if max(c[1:])>=threshold:
                    hit=c;depth=t*STEP+2;status="hit";break
            values.append(hit);depths.append(depth);statuses.append(status)
    return {"axis":axis,"side":side,"threshold":threshold,"horizontalAxis":"xyz"[u],"verticalAxis":"xyz"[w],
        "rowOrder":"descending" if w==1 else "ascending","width":len(cols),"height":len(rows),
        "values":values,"depthStuds":depths,"statuses":statuses,"counts":dict(Counter(statuses))}

def column_intervals(v,x,z,threshold=128):
    need(type(x) is int and type(z) is int and v.origin[0]<=x<v.end[0] and v.origin[2]<=z<v.end[2],"Column outside ROI")
    need(type(threshold) is int and 1<=threshold<=255,"Threshold")
    runs=[]
    for y in range(v.origin[1],v.end[1]):
        c=v.get((x,y,z))
        kind="unknown" if c==UNKNOWN else "solid" if c[1]>=threshold else "liquid" if c[2]>=threshold else "air_or_below_threshold"
        if runs and runs[-1]["kind"]==kind:runs[-1]["maxYStuds"]=(y+1)*STEP
        else:runs.append({"kind":kind,"minYStuds":y*STEP,"maxYStuds":(y+1)*STEP})
    return {"xCell":x,"zCell":z,"threshold":threshold,"intervals":runs,
            "note":"Thresholded voxel intervals, not exact walkable surfaces or collision."}

def diff_kind(a,b):
    if UNKNOWN in (a,b):return "unknown"
    if a==b:return "unchanged"
    if a[1]==0 and b[1]>0 and a[2]==b[2]:return "added"
    if a[1]>0 and b[1]==0 and a[2]==b[2]:return "removed"
    changed=[name for i,name in enumerate(("material","solid","liquid")) if a[i]!=b[i]]
    return changed[0] if len(changed)==1 else "multiple"

def difference(before,after):
    need(before.bounds==after.bounds and before.world_id==after.world_id,"Diff scope mismatch")
    counts=Counter();channels=Counter();changed_bounds=None
    for k in before.cells():
        a,b=before.get(k),after.get(k)
        kind=diff_kind(a,b);counts[kind]+=1
        if kind in ("unknown","unchanged"):continue
        for i,name in enumerate(("material","solid","liquid")):channels[name]+=a[i]!=b[i]
        lo=tuple(x*STEP for x in k);hi=tuple((x+1)*STEP for x in k)
        changed_bounds=list(lo+hi) if changed_bounds is None else [min(changed_bounds[i],lo[i]) for i in range(3)]+[max(changed_bounds[i+3],hi[i]) for i in range(3)]
    return {"counts":dict(counts),"channelChanges":dict(channels),"changedBounds":changed_bounds,
            "comparableCells":math.prod(before.shape)-counts["unknown"],
            "completeComparison":counts["unknown"]==0}

def diff_section(before,after,axis,cell):
    need(before.bounds==after.bounds and before.world_id==after.world_id,"Diff scope mismatch")
    a=section(before,axis,cell);b=section(after,axis,cell)
    return {**a,"values":[diff_kind(x,y) for x,y in zip(a["values"],b["values"])]}

def color(c):
    if c==UNKNOWN:return MISSING
    m,s,l=c
    base=COLORS.get(MATERIALS[m],AIR)
    # Diagnostic blend only, not lighting, opacity or native terrain material appearance.
    return tuple(round(base[i]*(s/255)+WATER[i]*(l/255)*(1-s/255)+AIR[i]*(1-s/255)*(1-l/255)) for i in range(3))

def panel(data,path,title,*,kind="voxel"):
    w,h=data["width"],data["height"]
    scale=max(1,min(16,1000//max(w,h)))
    im=Image.new("RGB",(w,h))
    if kind=="diff":pixels=[DIFF_COLORS[x] for x in data["values"]]
    elif kind=="depth":
        depths=[x for x in data["depthStuds"] if x is not None]
        lo=min(depths,default=0);hi=max(depths,default=0)
        pixels=[MISSING if s=="unknown_occlusion" else AIR if z is None else (g,g,g)
                for z,s,g in ((z,s,round(50+205*(z-lo)/max(1,hi-lo)) if z is not None else 0)
                for z,s in zip(data["depthStuds"],data["statuses"]))]
    else:pixels=[color(x) for x in data["values"]]
    im.putdata(pixels);im=im.resize((w*scale,h*scale),Image.Resampling.NEAREST)
    canvas=Image.new("RGB",(max(570,im.width+20),im.height+96),(19,25,32))
    d=ImageDraw.Draw(canvas)
    d.text((10,8),title,fill="white")
    d.text((10,25),"OFFLINE VOXEL DATA | NOT ROBLOX RENDER",fill=(177,196,211))
    axis=data["horizontalAxis"]+" right / "+data["verticalAxis"]+(" down (descending)" if data["rowOrder"]=="descending" else " down (ascending)")
    d.text((10,42),axis+" | 4 studs per cell",fill=(177,196,211))
    canvas.paste(im,(10,60))
    legend="Magenta: unknown | gray: unchanged | green: add | red: remove" if kind=="diff" else "Magenta: unknown | dark: empty | grayscale: hit coordinate" if kind=="depth" else "Magenta: unknown | dark: air | blue: liquid | diagnostic material colors"
    d.text((10,im.height+70),legend,fill="white")
    canvas.save(path)

def iso(v,path,threshold=128):
    need(math.prod(v.shape)<=MAX_ISO,"Isometric view budget; use smaller ROI")
    # Camera at +X,+Y,+Z; only exposed camera-facing faces. Unknown neighbors
    # do not become confirmed voids. Approximate opaque thresholded voxel cubes.
    need(type(threshold) is int and 1<=threshold<=255,"Threshold")
    occupied={}
    for k in v.cells():
        c=v.get(k)
        if c!=UNKNOWN and max(c[1:])>=threshold:occupied[k]=c
    side=max(v.shape)
    unit=max(2,min(12,680//(side*3)))
    width=max(570,(v.shape[0]+v.shape[2])*unit+20)
    height=(v.shape[0]+v.shape[2])*unit//2+v.shape[1]*unit+110
    im=Image.new("RGB",(width,height),(19,25,32));d=ImageDraw.Draw(im)
    def proj(p):
        x,y,z=[p[i]-v.origin[i] for i in range(3)]
        return (width//2+(x-z)*unit,60+(x+z)*unit//2+(v.shape[1]-y)*unit)
    faces=[(0,((1,0,0),(1,0,1),(1,1,1),(1,1,0)),.72),
           (2,((0,0,1),(0,1,1),(1,1,1),(1,0,1)),.85),
           (1,((0,1,0),(1,1,0),(1,1,1),(0,1,1)),1.0)]
    for k,c in sorted(occupied.items(),key=lambda item:(sum(item[0]),item[0])):
        for axis,vertices,shade in faces:
            neighbor=list(k);neighbor[axis]+=1
            if tuple(neighbor) in occupied:continue
            col=color(c)
            if v.has(neighbor) and v.get(neighbor)==UNKNOWN:col=MISSING
            d.polygon([proj(tuple(k[i]+q[i] for i in range(3))) for q in vertices],fill=tuple(round(x*shade) for x in col))
    d.text((10,8),"ISOMETRIC | THRESHOLDED VOXELS | NOT ENGINE MESH",fill="white")
    d.text((10,26),f"Threshold {threshold}/255 | known {v.known}/{math.prod(v.shape)} cells",fill=(177,196,211))
    d.text((10,height-22),"Cut boundaries are artificial. Unknown faces marked magenta; no collision proof.",fill="white")
    im.save(path)
    return {"threshold":threshold,"visibleCandidateVoxels":len(occupied),"method":"opaque_thresholded_voxel_faces","nativeMesh":False}

def write_json(path,value):path.write_bytes(canonical(value)+b"\n")

def bundle(v,out,*,before=None,threshold=128,column=None,include_iso=True):
    out=Path(out).absolute()
    need(out.resolve()==out and not out.exists() and not out.is_relative_to(ROOT/"games"),"Output must be a new isolated directory")
    need(before is None or before.bounds==v.bounds and before.world_id==v.world_id,"Diff scope mismatch")
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".observatory-",dir=out.parent))
    try:
        for axis in AXES:
            a=AXES[axis];center=(v.origin[a]+v.end[a])//2
            s=section(v,axis,center)
            panel(s,tmp/f"slice-{axis}.png",f"Slice {axis.upper()} = {s['centerStuds']} studs")
            write_json(tmp/f"slice-{axis}.json",s)
            p=projection(v,axis,threshold=threshold)
            panel(p,tmp/f"projection-{axis}.png",f"Projection from +{axis.upper()} | first occupied cell")
            panel(p,tmp/f"depth-{axis}.png",f"Hit coordinate along {axis.upper()} (not surface-relative depth)",kind="depth")
            write_json(tmp/f"projection-{axis}.json",p)
            if before is not None:
                ds=diff_section(before,v,axis,center)
                panel(ds,tmp/f"diff-{axis}.png",f"Change slice {axis.upper()} = {s['centerStuds']} studs",kind="diff")
                write_json(tmp/f"diff-{axis}.json",ds)
        if column is None:column=((v.origin[0]+v.end[0])//2,(v.origin[2]+v.end[2])//2)
        write_json(tmp/"column.json",column_intervals(v,*column,threshold=threshold))
        manifest={"schemaVersion":VERSION,"volume":v.receipt(),"threshold":threshold,
                  "comparison":difference(before,v) if before is not None else None,
                  "before":before.receipt() if before is not None else None,
                  "isometric":iso(v,tmp/"isometric.png",threshold) if include_iso else None,
                  "clientRendered":False,"remoteMutationAuthorized":False}
        manifest["files"]=[{"path":f.name,"bytes":f.stat().st_size,"sha256":hashlib.sha256(f.read_bytes()).hexdigest()} for f in sorted(tmp.iterdir())]
        manifest["manifestDigest"]=digest(manifest)
        write_json(tmp/"manifest.json",manifest)
        need(not out.exists(),"Output appeared during generation")
        os.rename(tmp,out)
        return manifest
    finally:
        if tmp.exists():shutil.rmtree(tmp)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--packet",type=Path,action="append",required=True)
    p.add_argument("--before",type=Path,action="append",default=[])
    p.add_argument("--bounds",nargs=6,type=int,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--threshold",type=int,default=128);p.add_argument("--column",nargs=2,type=int)
    p.add_argument("--no-isometric",action="store_true")
    a=p.parse_args(argv)
    try:
        need(len(a.packet)<=MAX_PACKETS and len(a.before)<=MAX_PACKETS,"Packet count budget")
        v=Volume([read_packet(x) for x in a.packet],a.bounds)
        b=Volume([read_packet(x) for x in a.before],a.bounds) if a.before else None
        report=bundle(v,a.out,before=b,threshold=a.threshold,column=a.column,include_iso=not a.no_isometric)
        print(json.dumps(report,ensure_ascii=False,allow_nan=False))
        return 0
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"clientRendered":False}));return 2

if __name__=="__main__":raise SystemExit(main())
