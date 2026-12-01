"""Consolidate certified subtractive overlays without regenerating untouched pages."""
from __future__ import annotations
import argparse,hashlib,json,shutil,itertools,math,copy
from pathlib import Path
from collections import Counter,defaultdict
from l1_regional_package import sha_file,validate_row,rle,unrle,page_key,write
from l1_materialization_plan import FIELD,GEOMETRY,geometry_digest,UNIFORM_SHA,CELLS
from l1_native_page_probe import SOURCE_MANIFEST
from l1_bridge_structures import compile_and_readback
from terrain_compiler import decode,patch,apply_patch,CODES
from spatial_core import digest,need

PRIOR="6a2eb9f5c40b8ee7532c2a022b109f83e4d40ccece1901211a622e3c3444e286"
def read_receipt(p):
    r=json.loads((p/"receipt.json").read_text())
    need(r["receiptDigest"]==digest({k:v for k,v in r.items() if k!="receiptDigest"}),"Overlay receipt")
    need(r["sourceManifestDigest"]==SOURCE_MANIFEST and r["baseFieldDigest"]==FIELD and r["baseGeometryDigest"]==GEOMETRY,"Overlay base")
    return r
def exact_bytes(row):
    v=validate_row(row)
    if row["kind"]=="sampled":occ=unrle(row["runs"])
    else:occ=bytes([255 if row["kind"]=="solid" else 0])*CELLS
    raw=bytearray(CELLS*3);raw[0::3]=bytes(CODES["Rock"] if v else 0 for v in occ);raw[1::3]=occ
    return bytes(raw)
def safe_file(folder,rel):
    p=folder/rel;need(p.resolve().is_relative_to(folder.resolve()),"Artifact path");return p
def read_overlay(folder,r):
    result={}
    for d in r["changedOwners"]:
        k=tuple(d["key"]);p=safe_file(folder,d["file"])
        need(k not in result and sha_file(p)==d["sha256"],"Overlay owner digest")
        o=json.loads(p.read_text());need(tuple(o["key"])==k,"Owner identity")
        a,b=o["before"],o["after"];raw,new=decode(a),decode(b)
        need(a["bounds"]==b["bounds"]==[v*128 for v in k]+[(v+1)*128 for v in k],"Owner bounds")
        need(a["payloadSha256"]==d["beforeSha256"] and b["payloadSha256"]==d["afterSha256"],"Owner payload")
        need(o["patch"]==patch(a,b) and len(o["patch"]["changes"])==d["changedCells"],"Patch identity")
        need(all(x["after"][1]<=x["before"][1] for x in o["patch"]["changes"]),"Non-subtractive edit")
        need(decode(apply_patch(a,o["patch"]))==new and decode(apply_patch(b,o["patch"],reverse=True))==raw,"Patch reversibility")
        result[k]=(raw,new,d)
    need(sum(x[2]["changedCells"] for x in result.values())==r["changedCells"],"Changed cell accounting")
    return result
def assert_model_roundoff(old,new):
    # Exact ordering, identities and non-geometric properties. Float64
    # roundoff is permitted solely in CFrame/Size, with absolute 1e-9 bound.
    # The caller separately requires byte-identical certified native XML.
    need(set(old)==set(new) and old["ClassName"]==new["ClassName"] and len(old["Children"])==len(new["Children"]),"Model root mismatch")
    need({k:v for k,v in old.items() if k!="Children"}=={k:v for k,v in new.items() if k!="Children"},"Model root properties")
    changed=0;maximum=0.
    for a,b in zip(old["Children"],new["Children"]):
        need({k:v for k,v in a.items() if k!="Children"}=={k:v for k,v in b.items() if k!="Children"} and len(a["Children"])==len(b["Children"]),"Model owner mismatch")
        for p,q in zip(a["Children"],b["Children"]):
            need({k:v for k,v in p.items() if k!="Properties"}=={k:v for k,v in q.items() if k!="Properties"},"Part identity changed")
            x,y=p["Properties"],q["Properties"]
            need(set(x)==set(y),"Part properties changed")
            for k in x:
                if k not in ("CFrame","Size"):
                    need(x[k]==y[k],"Non-geometric property changed: "+k)
                else:
                    need(len(x[k])==len(y[k])==(12 if k=="CFrame" else 3),"Geometry dimensions")
                    need(all(type(v) in (int,float) and math.isfinite(v) for v in x[k]+y[k]),"Nonfinite model geometry")
                    error=max(abs(u-v) for u,v in zip(x[k],y[k]))
                    need(error<=1e-9,"Real model geometry changed")
                    maximum=max(maximum,error)
            changed+=p!=q
    return {"partsWithNumericRoundoff":changed,"maxAbsoluteError":maximum}
def regression():
    old={"ClassName":"Folder","Children":[{"Name":"Region","ClassName":"Model","Children":[{"Name":"P","ClassName":"Part","Properties":{"CFrame":[1.]*12,"Size":[1.,2.,3.],"CanCollide":True}}]}]}
    new=copy.deepcopy(old);new["Children"][0]["Children"][0]["Properties"]["CFrame"][0]+=1e-13
    need(assert_model_roundoff(old,new)["partsWithNumericRoundoff"]==1,"Roundoff regression")
    for prop,value in (("Size",[1.,2.,3.00001]),("CanCollide",False)):
        bad=copy.deepcopy(new);bad["Children"][0]["Children"][0]["Properties"][prop]=value
        try:assert_model_roundoff(old,bad)
        except ValueError:pass
        else:raise ValueError("Model difference escaped regression")
def merge_models(base,previous,current,out,m,prior,r):
    bp=base/"L1Bridges.rbxmx";ap=current/"L1Bridges.rbxmx"
    need(sha_file(bp)==m["bridgeModel"]["sha256"] and sha_file(ap)==r["additionalNativeModel"]["fileSha256"],"Model source hash")
    btree=json.loads((base/"L1Bridges.model.json").read_text());atree=json.loads((current/"L1Bridges.model.json").read_text())
    oldtree=json.loads((previous/"L1Bridges.model.json").read_text())
    need(sha_file(previous/"L1Bridges.rbxmx")==prior["additionalNativeModel"]["fileSha256"]==r["additionalNativeModel"]["fileSha256"] and (previous/"L1Bridges.rbxmx").read_bytes()==ap.read_bytes(),"Previously accepted native model changed")
    roundoff=assert_model_roundoff(oldtree,atree)
    # Merge the original approved model tree, not a newly rounded variant.
    atree=oldtree
    print("L1_BRIDGE_MODEL_EXACT_NATIVE_PARITY",json.dumps(roundoff),flush=True)
    groups={};names=set()
    for tree in (btree,atree):
        need(tree["ClassName"]=="Folder","Model root")
        for g in tree["Children"]:
            need(g["ClassName"]=="Model","Region group")
            target=groups.setdefault(g["Name"],{"Name":g["Name"],"ClassName":"Model","Children":[]})
            for part in g["Children"]:
                need(part["ClassName"]=="Part" and part["Name"] not in names,"Duplicate/invalid bridge part")
                names.add(part["Name"]);target["Children"].append(part)
    need(len(names)==3356+1442,"Bridge part population")
    tree={"ClassName":"Folder","Children":[groups[k] for k in sorted(groups)]}
    write(out/"L1Bridges.model.json",tree);proof=compile_and_readback(tree,out)
    need(proof["parts"]==4798 and proof["geometryReadback"],"Combined native model readback")
    return {"path":"L1Bridges.rbxmx","sha256":proof["fileSha256"],"parts":proof["parts"],"bridgeCount":11,
        "sourceModelSha256":[m["bridgeModel"]["sha256"],r["additionalNativeModel"]["fileSha256"]],"geometryReadback":True,"priorNativeByteIdentical":True,"sourceJsonRoundoff":roundoff}
def run(source,bridge_source,prior_source,sculpt,out):
    regression()
    m=json.loads((source/"manifest.json").read_text());need(m["manifestDigest"]==SOURCE_MANIFEST==digest({k:v for k,v in m.items() if k!="manifestDigest"}),"Source manifest")
    need(m["geometryDigest"]==GEOMETRY and m["fieldDigest"]==FIELD and m["owners"]==114688,"Source scope")
    prior=read_receipt(prior_source);r=read_receipt(sculpt)
    need(prior["receiptDigest"]==PRIOR and [e for e in r["acceptedEdits"] if e["id"]!="bore-p-south"]==prior["acceptedEdits"] and sum(e["id"]=="bore-p-south" for e in r["acceptedEdits"])==1,"Previously accepted edit changed")
    need({b["id"] for b in r["pillarBores"]}=={"bore-p-north","bore-p-east","bore-p-south","bore-p-west"},"All four pillar openings required")
    need(r["protected"]=={"routeProbes":1386,"protectedBridges":11,"bearingColumns":66} and r["newBridges"]==prior["newBridges"],"Protected geometry changed")
    old=read_overlay(prior_source,prior);delta=read_overlay(sculpt,r)
    need(all(k in delta and delta[k][:2]==v[:2] for k,v in old.items()),"Previously approved overlay payload changed")
    grouped=defaultdict(dict)
    for k,v in delta.items():grouped[page_key(k)][k]=v
    out.mkdir(parents=True,exist_ok=False);(out/"pages").mkdir()
    original=[];updated=[];descriptors=[];counts=Counter();seen=set();changed_pages=0
    for desc in m["pages"]:
        key=tuple(desc["key"]);p=safe_file(source,desc["file"])
        need(sha_file(p)==desc["sha256"] and p.stat().st_size==desc["bytes"],"Source page hash")
        page=json.loads(p.read_text());need(tuple(page["pageKey"])==key and len(page["rows"])==desc["rows"],"Source page identity")
        dest=safe_file(out,desc["file"]);edits=grouped.pop(key,{})
        for i,row in enumerate(page["rows"]):
            k=tuple(row["key"]);need(k not in seen and page_key(k)==key,"Duplicate or misplaced owner");seen.add(k)
            original.append({x:row[x] for x in ("key","kind","payloadSha256")})
            if k in edits:
                before,after,d=edits.pop(k)
                need(exact_bytes(row)==before and hashlib.sha256(before).hexdigest()==row["payloadSha256"],"Overlay baseline mismatch")
                occ=after[1::3];need(not any(after[2::3]) and all(a==(CODES["Rock"] if b else 0) for a,b in zip(after[::3],occ)),"Dry channel material")
                kind="air" if not any(occ) else "solid" if all(v==255 for v in occ) else "sampled"
                row={"key":list(k),"kind":kind,"payloadSha256":d["afterSha256"]}
                if kind=="sampled":row["runs"]=rle(occ)
                need(exact_bytes(row)==after,"New row native parity");page["rows"][i]=row
            updated.append({x:row[x] for x in ("key","kind","payloadSha256")});counts[row["kind"]]+=1
        need(not edits,"Unmatched overlay owner")
        if any(tuple(v["key"]) in delta for v in page["rows"]):
            write(dest,page);changed_pages+=1
        else:
            shutil.copyfile(p,dest);need(sha_file(dest)==desc["sha256"],"Untouched page changed")
        descriptors.append({**desc,"sha256":sha_file(dest),"bytes":dest.stat().st_size})
    expected=set(itertools.product(*(range(m["bounds"][i]//128,m["bounds"][i+3]//128) for i in range(3))))
    need(not grouped and seen==expected and len(seen)==114688,"Incomplete world coverage")
    need(geometry_digest(original)==GEOMETRY,"Baseline geometry drift")
    changed=[tuple(a["key"]) for a,b in zip(original,updated) if a!=b]
    need(set(changed)==set(delta) and len(changed)==len(delta),"Unexpected changed geometry")
    model=merge_models(bridge_source,prior_source,sculpt,out,m,prior,r)
    result={**{k:v for k,v in m.items() if k!="manifestDigest"},"fieldDigest":r["overlayFieldDigest"],
        "geometryDigest":geometry_digest(updated),"baseManifestDigest":SOURCE_MANIFEST,"baseFieldDigest":FIELD,
        "sourceOverlayReceiptDigest":r["receiptDigest"],"pages":descriptors,"counts":dict(counts),"bridgeModel":model,
        "maxPageBytes":max(d["bytes"] for d in descriptors),"changedOwners":len(changed),"changedPages":changed_pages,
        "unchangedPages":len(descriptors)-changed_pages,"changedCells":r["changedCells"],"pillarBores":4,
        "fullDryPackageVerified":True,"fullRecompiledCoverage":False,"nativeTerrainMaterialized":False,"publicationAuthorized":False}
    need(result["geometryDigest"]!=GEOMETRY and result["maxPageBytes"]<=2*1024*1024,"Final geometry or page budget")
    write(out/"manifest.json",{**result,"manifestDigest":digest(result)})
    write(out/"sculpt-receipt.json",r)
    print("L1_CONSOLIDATED_DRY_PACKAGE",json.dumps({k:v for k,v in result.items() if k!="pages"}|{"manifestDigest":digest(result)},sort_keys=True),flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser()
    for k in ("source","bridge-source","prior-source","sculpt","out"):a.add_argument("--"+k,type=Path,required=True)
    p=a.parse_args();run(p.source,p.bridge_source,p.prior_source,p.sculpt,p.out)
