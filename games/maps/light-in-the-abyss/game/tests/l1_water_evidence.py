"""R07: compile composed L1, use existing drainage/field tools without editing solid occupancy."""
import argparse, json, math
from collections import Counter
from pathlib import Path
from l1_detail_evidence import source as detail_source, inspect as inspect_detail
from l1_macro_evidence import DOC
from spatial_core import canonical, digest, load, overlaps, need
from terrain_compiler import compile_chunk, decode, apply_patch, cell_rows, MATERIALS
from world_observatory import Volume, bundle
from hydrology import bed_map, drainage, apply as apply_water, solve_river
from environment_fields import Environment, paint_targets

def source():
    w,_,base_profile,_=detail_source()
    folder=DOC/"l1"
    return w,base_profile,load(folder/"water-search.json"),load(folder/"material-fields.json")

def validate_scope(w,search):
    need(search["schemaVersion"]==1 and search["worldId"]==w.id,"L1 water identity")
    need(search["protectOriginalRoutes"] is True,"Route protection required")
    macro=load(DOC/"l1/macro-plan.json")
    # Full horizontal corridors (not merely centerline) are excluded.
    protected=[]
    for r in macro["routes"]:
        shape=w.features[r["featureId"]]["shape"];b=shape["bounds"]
        protected.append([b[0]-8,w.bounds[1],b[2]-8,b[3]+8,w.bounds[4],b[5]+8])
    protected.append([-124,w.bounds[1],-80,40,w.bounds[4],128])
    seen=set()
    for region in search["regions"]:
        b=region["bounds"]
        need(region["id"] not in seen,"Duplicate water ROI");seen.add(region["id"])
        need(all(b[i]%w.width==0 for i in range(6)),"ROI must align with owned chunks")
        need(all(w.bounds[i]<=b[i]<b[i+3]<=w.bounds[i+3] for i in range(3)),"ROI outside world")
        need(not any(overlaps(b,p) for p in protected),"Water ROI overlaps protected route")
        need(math.prod((b[i+3]-b[i])//4 for i in range(3))<=32768,"Hydrology ROI budget")
        need(region["selection"] in ("authored_anchors","maximum_supported_drop"),"Unknown selection")

def choose_river(v,region):
    common={k:region[k] for k in ("id","bedBandY","depthStuds","maxDropStuds","relativeDischarge")}
    if region["selection"]=="authored_anchors":
        row={**common,"sourceXZ":region["sourceXZ"],"outletXZ":region["outletXZ"]}
        _,proof=solve_river(v,row)
        need(len(proof["profile"])>=region["minimumPathCells"],"Surface stream too short")
        return row
    beds=bed_map(v,region["bedBandY"])
    # Choose only interior columns with a real descending route. Tie-break by coordinates.
    interior=[k for k in sorted(beds) if v.origin[0]<k[0]<v.end[0]-1 and v.origin[2]<k[1]<v.end[2]-1]
    best=None
    for outlet in interior:
        distances,next_step=drainage(v,beds,outlet,region["maxDropStuds"]//4)
        for source in interior:
            drop=beds[source]-beds[outlet]
            if drop<=0 or source not in distances:continue
            if distances[source]-drop+1<region["minimumPathCells"]:continue
            score=(-drop,distances[source],source,outlet)
            if best is None or score<best[0]:best=(score,source,outlet)
    need(best is not None,"No descending supported channel in terrace ROI; revise search window")
    _,source,outlet=best
    row={**common,"sourceXZ":list(source),"outletXZ":list(outlet)}
    _,proof=solve_river(v,row)
    need(bool(proof["waterfalls"]),"No actual drop in chosen channel")
    return row

def write(path,value):
    path.write_bytes(canonical(value)+b"\n")

def generate(out):
    w,base_profile,search,fields=source();validate_scope(w,search)
    detail=inspect_detail()
    need(detail["worldDigest"]==w.world_digest,"Wrong composed field")
    out=Path(out);out.mkdir(parents=True,exist_ok=False)
    regions=[]
    for region in search["regions"]:
        target=out/region["id"];target.mkdir()
        keys=w.chunk_keys(region["bounds"])
        need(1<=len(keys)<=64,"Packet budget")
        baseline=[compile_chunk(w,k,base_profile) for k in keys]
        dry=Volume(baseline,region["bounds"])
        need(dry.receipt()["completeCoverage"],"Unknown dry cells")
        river=choose_river(dry,region)
        plan={"schemaVersion":1,"worldId":w.id,"rivers":[river],"lakes":[]}
        water,flow=apply_water(dry,baseline,plan)
        wet=[x[0] for x in water]
        wet_volume=Volume(wet,dry.bounds)
        before_fields=Environment(dry,fields);after_fields=Environment(wet_volume,fields)
        painted=paint_targets(after_fields,wet)
        materials=Counter();changes=0;unresolved=0
        for i,(old,(water_packet,water_patch),(final,paint_patch,proof)) in enumerate(zip(baseline,water,painted)):
            a,b,z=decode(old),decode(water_packet),decode(final)
            need(a[1::3]==b[1::3]==z[1::3],"Solid volume changed")
            need(a[::3]==b[::3] and b[2::3]==z[2::3],"Channel ownership violation")
            need(decode(apply_patch(apply_patch(final,paint_patch,reverse=True),water_patch,reverse=True))==a,"Chain rollback failed")
            for _,cell in cell_rows(final,z):
                if cell[1]:materials[MATERIALS[cell[0]]]+=1
            changes+=proof["changedMaterials"]
            unresolved+=sum(n for k,n in proof["decisions"].items() if k.startswith("unresolved:"))
            for label,obj in (("baseline",old),("water",water_packet),("water-patch",water_patch),("final",final),("material-patch",paint_patch)):
                write(target/f"{i:03d}-{label}.json",obj)
        increases=0
        for x in flow["wetCells"]:
            cell=tuple(x["cell"]);a=before_fields.sample(cell)["moisture"];b=after_fields.sample(cell)["moisture"]
            if a is not None and b is not None and b>a:increases+=1
        need(flow["wetCellCount"]>0 and changes>0 and increases>0,"No measurable water/material/field change")
        final_volume=Volume([x[0] for x in painted],dry.bounds)
        observation=bundle(final_volume,target/"observatory",before=dry,include_iso=False)
        write(target/"selected-plan.json",plan);write(target/"flow.json",flow)
        regions.append({"id":region["id"],"packetCount":len(keys),"knownCells":dry.known,
                        "wetCells":flow["wetCellCount"],"liquidVolumeStud3":flow["liquidVolumeStud3"],
                        "waterfalls":sum(len(x["waterfalls"]) for x in flow["features"]),
                        "sourceXZ":river["sourceXZ"],"outletXZ":river["outletXZ"],"changedMaterials":changes,
                        "materials":dict(materials),"unresolvedMaterialCells":unresolved,"moistureIncreases":increases,
                        "solidPreserved":True,"liquidPreservedByPaint":True,"inverseVerified":True,
                        "unsupportedLiquidCells":flow["unsupportedLiquidCells"],"solidIntersectionCount":flow["solidIntersectionCount"],
                        "hydrologyDigest":flow["planDigest"],"finalVolumeSha256":final_volume.receipt()["volumeSha256"],
                        "observatoryManifestDigest":observation["manifestDigest"]})
    receipt={"schemaVersion":1,"worldDigest":w.world_digest,"searchDigest":digest(search),"materialProfileDigest":digest(fields),
             "regions":regions,"knownCells":sum(x["knownCells"] for x in regions),
             "wetCells":sum(x["wetCells"] for x in regions),"waterfallDescriptors":sum(x["waterfalls"] for x in regions),
             "changedMaterials":sum(x["changedMaterials"] for x in regions),"containedLakes":0,
             "lakeStatus":"deferred_until_contained_basin_is_verified","engineVerified":False,
             "physicsSimulated":False,"nativeTerrainWritten":False,"fullVoxelCoverage":False}
    receipt["receiptDigest"]=digest(receipt);write(out/"receipt.json",receipt)
    return receipt
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",required=True,type=Path);a=p.parse_args()
    print("T1_R07_WATER_PASS",json.dumps(generate(a.out),sort_keys=True))
