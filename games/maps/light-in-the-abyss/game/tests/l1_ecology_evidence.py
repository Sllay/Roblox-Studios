"""R08: consume exact wet/painted L1 R07 packets, not the synthetic T0 lab."""
import argparse, copy, json
from collections import Counter
from pathlib import Path
from l1_water_evidence import source as water_source, validate_scope
from l1_macro_evidence import DOC, ROOT
from spatial_core import canonical, digest, load, need, overlaps
from terrain_compiler import read_packet, decode
from world_observatory import Volume
from assets.intelligence import build_index
from ecology_compiler import plan as ecology_plan, output as ecology_output, reviewed_asset, cells_for
from composition_atmosphere import compile_composition, output as composition_output, vista_reservations, trace

DRY=(0,0,0)
def read(path):
    return json.loads(path.read_text())
def write(path,obj):
    path.write_bytes(canonical(obj)+b"\n")
def choose_vista(v):
    # Prefer a horizontal rock face from dry air; otherwise a vertical view.
    for axis,sign in ((0,1),(2,1),(0,-1),(2,-1),(1,-1)):
        for k in v.cells():
            if v.get(k)!=DRY:continue
            for length in (6,5,4,3):
                dest=list(k);dest[axis]+=sign*length;dest=tuple(dest)
                if not v.has(dest) or v.get(dest)[1]<128:continue
                mark={"id":"local-rock-face","cell":list(dest),"label":"Local rock formation","kind":"geology"}
                view={"id":"local-clear-view","originCell":list(k),"landmarkId":mark["id"],"required":True,"reserveStuds":3}
                if trace(v,view,mark,[])["visible"]:return mark,view
    raise ValueError("No clear local vista in known volume")

def make_composition(v,row,settings):
    mark,view=choose_vista(v);view["reserveStuds"]=settings["vistaReserveStuds"]
    b=list(v.bounds);mid=(b[0]+b[3])//2;child=[*b];child[0]=mid
    return {"schemaVersion":1,"project":"light-in-the-abyss","worldId":v.world_id,"bounds":b,
            "zones":[{"id":row["id"],"parent":None,"bounds":b,"budget":row["budget"],"blendStuds":0,"atmosphere":row["atmosphere"]},
                     {"id":"local-wetland","parent":row["id"],"bounds":child,"budget":row["budget"],"blendStuds":8,"atmosphere":row["localAtmosphere"]}],
            "landmarks":[mark],"vistas":[view],"lights":[]}

def generate(water_dir,out):
    w,_,search,fields=water_source();validate_scope(w,search)
    prev=read(water_dir/"receipt.json")
    need(prev["receiptDigest"]==digest({k:v for k,v in prev.items() if k!="receiptDigest"}),"Invalid R07 receipt")
    need(prev["worldDigest"]==w.world_digest and prev["searchDigest"]==digest(search) and prev["materialProfileDigest"]==digest(fields),"Stale R07 evidence")
    cfg=load(DOC/"l1/ecology-profile.json");settings=load(DOC/"l1/ecology-composition.json")
    index=build_index(ROOT,cfg["project"])
    for r in cfg["rules"]:reviewed_asset(index,r["assetModelKey"])
    out.mkdir(parents=True,exist_ok=False)
    receipts=[];surface=Counter();assets=Counter()
    for row in settings["regions"]:
        region=next(x for x in search["regions"] if x["id"]==row["id"])
        proof=next(x for x in prev["regions"] if x["id"]==row["id"])
        files=sorted((water_dir/row["id"]).glob("*-final.json"))
        need(len(files)==proof["packetCount"],"Missing final R07 packets")
        packets=[read_packet(p) for p in files]
        v=Volume(packets,region["bounds"])
        need(v.receipt()["completeCoverage"] and v.receipt()["volumeSha256"]==proof["finalVolumeSha256"],"R07 volume mismatch")
        comp=make_composition(v,row,settings);profile=copy.deepcopy(cfg)
        reserves=[x["bounds"] for x in vista_reservations(comp)]
        wet=[]
        for k in v.cells():
            if v.get(k)[2]>0:
                wet.append(k);gap=settings["waterClearanceStuds"]
                reserves.append([x*4-gap for x in k]+[(x+1)*4+gap for x in k])
        need(len(wet)==proof["wetCells"],"R07 water mismatch")
        profile["reservedBounds"]=reserves
        p=ecology_plan(v,fields,profile,index)
        # Recheck every accepted support, dry body, exclusion, water and vista.
        for i,item in enumerate(p["placements"]):
            need(all(v.get(k)[1]==255 and v.get(k)[2]==0 for k in cells_for(item["supportBounds"])),"Unsupported prop")
            need(all(v.get(k)==DRY for k in cells_for(item["bodyBounds"])),"Prop intersects solid/water")
            need(not any(overlaps(item["exclusionBounds"],b) for b in reserves),"Prop intersects reserve")
            need(not any(overlaps(item["exclusionBounds"],other["exclusionBounds"]) for other in p["placements"][:i]),"Prop spacing violation")
        composition=compile_composition(v,p,comp,index)
        need(composition["status"]=="offline_pass" and not composition["budgetViolations"] and not composition["blockedRequiredVistas"],"Composition gate")
        need(len(p["placements"])>0,"No eligible placements in selected ROI")
        target=out/row["id"];target.mkdir()
        e=ecology_output(p,target/"ecology");a=composition_output(composition,target/"composition")
        write(target/"ecology-profile.json",profile);write(target/"composition-profile.json",comp)
        surface.update(p["countsBySurface"]);assets.update(x["asset"]["name"] for x in p["placements"])
        receipts.append({"id":row["id"],"knownCells":v.known,"volumeSha256":proof["finalVolumeSha256"],
                         "wetCellsPreserved":len(wet),"candidates":p["candidates"],"placements":len(p["placements"]),
                         "countsBySurface":p["countsBySurface"],"rejected":p["rejected"],"meshParts":sum(x["meshPartsEstimate"] for x in composition["placements"]),
                         "zones":len(composition["zones"]),"clearVistas":sum(x["visible"] for x in composition["vistas"]),
                         "budgetViolations":len(composition["budgetViolations"]),"ecologyDigest":p["planDigest"],
                         "compositionDigest":composition["compositionDigest"],"ecologyManifest":e["manifestDigest"],"compositionManifest":a["manifestDigest"]})
    need(surface["floor"]>0 and surface["wall"]>0,"Missing floor or wall ecology")
    result={"schemaVersion":1,"worldDigest":w.world_digest,"r07Receipt":prev["receiptDigest"],"assetIndexDigest":index["indexDigest"],
            "regions":receipts,"knownCells":sum(x["knownCells"] for x in receipts),"placements":sum(surface.values()),
            "countsBySurface":dict(surface),"assetCounts":dict(assets),"meshPartsEstimate":sum(x["meshParts"] for x in receipts),
            "clearVistas":sum(x["clearVistas"] for x in receipts),"budgetViolations":0,"wetCellsPreserved":sum(x["wetCellsPreserved"] for x in receipts),
            "detailAssetsDeferred":settings["detailAssetsDeferred"],"ceilingPlacementObserved":surface["ceiling"]>0,
            "assetImportAuthorized":False,"runtimeContactVerified":False,"clientRendered":False,"audioAssetsResolved":False,"fullVoxelCoverage":False,"remoteMutationAuthorized":False}
    result["receiptDigest"]=digest(result);write(out/"receipt.json",result);return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--water",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    print("T1_R08_ECOLOGY_PASS",json.dumps(generate(a.water,a.out),sort_keys=True))
