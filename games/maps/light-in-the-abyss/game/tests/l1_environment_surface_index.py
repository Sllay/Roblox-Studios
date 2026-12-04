"""R16 environmental source index from R15 exact dry package.
Full sampled columns with all vertical floors/ceilings; no geometry changes.
A vertical candidate is not an approved prop contact, water body, or walkable route.
"""
from __future__ import annotations
import argparse,gzip,hashlib,itertools,json,resource,time
from collections import Counter
from pathlib import Path
import numpy as np
from l1_native_persistence_plan import source_manifest,read_page,MANIFEST,GEOMETRY
from l1_regional_package import validate_row,unrle,sha_file,write
from l1_materialization_plan import geometry_digest,CELLS
from spatial_core import digest,need,canonical

STRIDE=4 # voxels, 16 studs horizontally
OFFSET=2 # sample at actual voxel centers, not interpolated
SUPPORT=128
CLEAR=64
def transitions(v):
    """Boundary index: floor has 2 supported cells below and 3 clear above.
    Ceiling is the inverse. No extrapolation outside the known vertical domain.
    """
    need(v.ndim==3 and v.dtype==np.uint8 and v.shape[1]>=5,"Column tensor")
    a,b,c,d,e=(v[:,i:v.shape[1]-4+i,:] for i in range(5))
    floor=(a>=SUPPORT)&(b>=SUPPORT)&(c<=CLEAR)&(d<=CLEAR)&(e<=CLEAR)
    ceiling=(a<=CLEAR)&(b<=CLEAR)&(c<=CLEAR)&(d>=SUPPORT)&(e>=SUPPORT)
    return floor,ceiling
def regression():
    v=np.zeros((1,24,1),np.uint8)
    v[:,0:4,:]=255;v[:,9:13,:]=255;v[:,19:,:]=255
    f,c=transitions(v)
    need((np.flatnonzero(f)+2).tolist()==[4,13],"Multiple floor regression")
    need((np.flatnonzero(c)+3).tolist()==[9,19],"Ceiling regression")
    v[:,4:7,:]=65
    f,_=transitions(v);need((np.flatnonzero(f)+2).tolist()==[13],"Clearance regression")
    v[:]=0;v[:,0:1,:]=255;v[:,-1:,:]=255
    f,c=transitions(v);need(not f.any() and not c.any(),"Insufficient support/unknown boundary")
    # Vertical owner boundary is deliberately not a candidate boundary.
    v=np.zeros((1,64,1),np.uint8);v[:,:32,:]=255
    f,_=transitions(v);need((np.flatnonzero(f)+2).tolist()==[32],"Cross-owner seam")
    print("L1_ENV_SURFACE_REGRESSIONS_PASS",flush=True)
def scan(source,out):
    regression();start=time.monotonic();m=source_manifest(source);bounds=m["bounds"]
    need(all(n%128==0 for n in bounds),"Aligned source envelope")
    index={tuple(d["key"]):d for d in m["pages"]};need(len(index)==len(m["pages"])==2048,"Page keys")
    low=[n//128 for n in bounds[:3]];high=[n//128 for n in bounds[3:]]
    need(low[0]%4==low[2]%4==high[0]%4==high[2]%4==0,"Horizontal slab alignment")
    height=(high[1]-low[1])*32
    out.mkdir(parents=True,exist_ok=False);(out/"slabs").mkdir()
    seen=set();page_seen=set();rows=[];slabs=[];totals=Counter();bands=Counter()
    for px,pz in itertools.product(range(low[0]//4,high[0]//4),range(low[2]//4,high[2]//4)):
        # At most 32*896*32 bytes of sampled vertical occupancy at a time;
        # each complete vertical stack crosses page/owner boundaries.
        v=np.empty((32,height,32),np.uint8)
        slab_seen=set()
        for py in range(low[1]//4,(high[1]-1)//4+1):
            pk=(px,py,pz);desc=index[pk];page=read_page(source,desc)
            need(pk not in page_seen,"Duplicate page");page_seen.add(pk)
            for row in page["rows"]:
                k=tuple(row["key"]);need(k not in seen and all(low[i]<=k[i]<high[i] for i in range(3)),"Duplicate/outside owner")
                need(tuple(n//4 for n in k)==pk,"Wrong owner page")
                validate_row(row);seen.add(k);slab_seen.add(k)
                rows.append({x:row[x] for x in ("key","kind","payloadSha256")})
                x=(k[0]-px*4)*8;y=(k[1]-low[1])*32;z=(k[2]-pz*4)*8
                if row["kind"]=="sampled":
                    v[x:x+8,y:y+32,z:z+8]=np.frombuffer(unrle(row["runs"]),dtype=np.uint8).reshape(32,32,32)[OFFSET::STRIDE,:,OFFSET::STRIDE]
                else:v[x:x+8,y:y+32,z:z+8]=255 if row["kind"]=="solid" else 0
        need(slab_seen==set(itertools.product(range(px*4,px*4+4),range(low[1],high[1]),range(pz*4,pz*4+4))),"Incomplete slab")
        floor,ceiling=transitions(v);fc=floor.sum(axis=1);cc=ceiling.sum(axis=1)
        counts={"columns":1024,"floorCandidates":int(floor.sum()),"ceilingCandidates":int(ceiling.sum()),
                "multiFloorColumns":int((fc>1).sum()),"columnsWithFloor":int((fc>0).sum()),
                "multiCeilingColumns":int((cc>1).sum())}
        # Compact deterministic gzip JSON lines; world coordinates are exact
        # sampled voxel centers horizontally and cell boundary Y vertically.
        path=out/"slabs"/f"s_{px}_{pz}.jsonl.gz"
        with path.open("wb") as raw:
            with gzip.GzipFile(fileobj=raw,mode="wb",filename="",mtime=0) as gz:
                for mask,dy,kind in ((floor,2,"floor"),(ceiling,3,"ceiling")):
                    for x,y,z in np.argwhere(mask):
                        X=px*512+int(x)*16+OFFSET*4+2
                        Y=bounds[1]+(int(y)+dy)*4
                        Z=pz*512+int(z)*16+OFFSET*4+2
                        gz.write(canonical([X,Y,Z,kind])+b"\n")
                        bands[(kind,(-Y)//256)]+=1
        totals.update(counts)
        slabs.append({"key":[px,pz],"file":str(path.relative_to(out)),"sha256":sha_file(path),"bytes":path.stat().st_size,"counts":counts})
    need(page_seen==set(index) and len(seen)==m["owners"] and geometry_digest(rows)==GEOMETRY,"Source coverage")
    need(totals["columns"]==262144 and totals["floorCandidates"]>0 and totals["ceilingCandidates"]>0 and totals["multiFloorColumns"]>0,"Surface coverage")
    result={"schemaVersion":1,"sourceManifestDigest":MANIFEST,"geometryDigest":GEOMETRY,"bounds":bounds,
        "horizontalStrideStuds":16,"verticalVoxelStuds":4,"horizontalSampleOffsetStuds":10,
        "supportCells":2,"clearanceCells":3,"supportByteMin":SUPPORT,"clearanceByteMax":CLEAR,
        "columns":totals["columns"],"counts":dict(totals),"slabs":slabs,
        "depthBands":[{"kind":k,"depthStartStuds":b*256,"count":n} for (k,b),n in sorted(bands.items())],
        "sourceOwnersVerified":len(seen),"sampledVerticalCells":totals["columns"]*height,
        "completeSampledColumns":True,"allVoxelSurfacesEnumerated":False,"horizontalFootprintVerified":False,
        "physicalContactVerified":False,"waterPlacementVerified":False,"sourceGeometryChanged":False,"publicationAuthorized":False}
    write(out/"manifest.json",{**result,"manifestDigest":digest(result)})
    print("L1_ENV_SURFACE_INDEX",json.dumps({k:v for k,v in result.items() if k!="slabs"}|{"slabs":len(slabs),"manifestDigest":digest(result),"seconds":round(time.monotonic()-start,3),"peakRssKiB":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--source",type=Path,required=True);a.add_argument("--out",type=Path,required=True)
    p=a.parse_args();scan(p.source,p.out)
