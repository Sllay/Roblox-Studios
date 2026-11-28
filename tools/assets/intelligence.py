"""R06: derived shared asset intelligence; candidates only, never import authorization."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT/"tools") not in sys.path:sys.path.insert(0,str(ROOT/"tools"))
from assets.visual_lookup import lookup,normalize

SLUG=re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
ID=re.compile(r"^[1-9][0-9]{0,19}$")
SHA=re.compile(r"^[0-9a-f]{64}$")
MAX_JSON=4*1024*1024
MAX_BINARY=64*1024*1024
MAX_ROWS=10000
# Curated bilingual search vocabulary, not inferred species or visual approval.
VOCAB={
    "tree":("tree","trees","arvore","arvores","tronco","canopy","copa"),
    "pine":("pine","pinheiro","conifera","conifer","abeto","conicas","conica","taiga"),
    "bush":("bush","bushes","shrub","arbusto","arbustos","sub-bosque"),
    "stone":("stone","rock","pedra","pedras","rocha"),
    "stick":("stick","twig","graveto","gravetos"),
    "log":("log","fallen log","tronco caido","madeira"),
    "stylized":("stylized","estilizado","estilizada","cartoon"),
    "house":("house","casa","casas","building","construcao"),
    "forest":("forest","floresta","bosque"),
    "grass":("grass","grama","capim"),
    "flower":("flower","flor","flores"),
    "crystal":("crystal","cristal","cristais"),
}
STOP={"uma","um","de","do","da","para","buscar","procuro","quero","encontrar","a","o","the","an"}

def need(ok,msg):
    if not ok:raise ValueError(msg)

def canonical(v):
    return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()

def sha(v):return hashlib.sha256(canonical(v)).hexdigest()

def unique(pairs):
    d={}
    for k,v in pairs:
        need(k not in d,"Duplicate JSON key")
        d[k]=v
    return d

def slug(value):
    need(isinstance(value,str) and SLUG.fullmatch(value),"Invalid project slug")
    return value

def asset_id(value):
    if type(value) is int:value=str(value)
    need(isinstance(value,str) and ID.fullmatch(value),"Invalid decimal asset ID")
    return value

def safe_file(root,path):
    need(isinstance(path,str) and "\\" not in path and not path.startswith("/") and all(x not in ("",".","..") for x in path.split("/")),"Unsafe source path")
    p=root/path
    need(p.resolve()==p and p.is_file(),"Missing or unsafe source: "+path)
    return p

def read_source(root,path,sources):
    p=safe_file(root,path)
    need(p.stat().st_size<=MAX_JSON,"JSON source too large")
    raw=p.read_bytes()
    need(len(raw)<=MAX_JSON,"JSON source too large")
    sources[path]={"path":path,"sha256":hashlib.sha256(raw).hexdigest()}
    data=json.loads(raw,object_pairs_hook=unique)
    need(type(data) is dict,"Expected source object")
    return data

def dimensions(v):
    if type(v) is list and len(v)==3 and all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in v):
        return v
    return None

def selector(v):
    need(type(v) is list and 1<=len(v)<=32,"Invalid selector")
    for x in v:
        need(type(x) is dict and set(x)=={"class","index","name"} and type(x["index"]) is int and x["index"]>=1 and isinstance(x["name"],str) and isinstance(x["class"],str),"Invalid selector segment")
    return v

def project_sources(root,project,sources):
    prefix="games/maps/"+slug(project)
    manifest=read_source(root,prefix+"/game.manifest.json",sources)
    need(manifest.get("slug")==project,"Project identity mismatch")
    path=prefix+"/game/assets/catalog.json"
    cat=read_source(root,path,sources)
    need(cat.get("schemaVersion")==1 and type(cat.get("assets")) is list,"Invalid catalog")
    records=[]
    packs={}
    for a in cat["assets"]:
        id=asset_id(a["id"])
        need(id not in packs,"Duplicate catalog asset")
        packs[id]=a
        access=a.get("access") or {}
        records.append({"key":"roblox:"+id,"assetId":id,"kind":"catalog_asset","name":a.get("name",id),"sourceProject":project,
            "source":path,"description":a.get("note",a.get("reviewNote","")),"biomes":[a["biome"]] if a.get("biome") else [],
            "reviewStatus":a.get("reviewStatus","unknown"),"historicalSecurity":a.get("securityStatus","unknown"),
            "historicalAccess":{k:access[k] for k in ("status","universeId","placeId","loadedVersion","verificationRun","userAcquired") if k in access},
            "acquisitionRecorded":access.get("userAcquired") is True,"dimensions":dimensions((a.get("auditSummary") or {}).get("dimensions"))})
    folder=root/prefix/"game/assets/visual-reviews"
    if folder.exists():
        need(folder.resolve()==folder and folder.is_dir(),"Unsafe visual directory")
        for file in sorted(folder.glob("*.json")):
            path=file.relative_to(root).as_posix()
            v=read_source(root,path,sources)
            id=asset_id(v["packAssetId"])
            need(file.stem==id and v.get("schemaVersion")==1,"Pack identity mismatch")
            parent=packs.get(id,{})
            # Reuse reviewed records from existing visual memory, not a second visual inference.
            for r in lookup(v):
                sel=selector(r["selector"])
                need(SHA.fullmatch(r["modelKey"]) and SHA.fullmatch(r["evidenceKey"]),"Missing reviewed fingerprint")
                vis=r["visual"];tech=r["technical"]
                key="component:"+id+":"+sha(sel)
                records.append({"key":key,"assetId":id,"kind":"pack_component","name":r["name"],"sourceProject":project,"source":path,
                    "selector":sel,"modelKey":r["modelKey"],"evidenceKey":r["evidenceKey"],"sourceRun":r["sourceRun"],
                    "description":vis.get("description"),"style":vis.get("observed",{}).get("style"),
                    "biomes":vis.get("inferred",{}).get("suitableBiomes",[]),"avoidBiomes":vis.get("inferred",{}).get("avoidBiomes",[]),
                    "moodTags":vis.get("inferred",{}).get("moodTags",[]),"resembles":vis.get("inferred",{}).get("resembles"),
                    "visualConfidence":vis.get("confidence"),"visualScope":vis.get("evidenceScope"),"reviewStatus":vis["status"],
                    "dimensions":dimensions(tech.get("boundsApproxStuds")),"meshParts":tech.get("meshParts"),"pbr":tech.get("pbr"),
                    "scripts":tech.get("scripts"),"historicalSecurity":r.get("securityStatus","unknown"),
                    "acquisitionRecorded":(parent.get("access") or {}).get("userAcquired") is True,
                    "historicalImport":r.get("importStatus","unknown")})
            for r in v.get("auxiliaryModelsDetails",[]):
                records.append({"key":"auxiliary:"+id+":"+sha([r["parentFolder"],r["name"]]),"assetId":id,
                    "kind":"auxiliary","name":r["name"],"sourceProject":project,"source":path,"description":r["parentFolder"],
                    "reviewStatus":r["classification"]})
    return records

def global_sources(root,sources):
    records=[]
    approved=root/"asset-library/approved"
    if not approved.exists():return records
    need(approved.resolve()==approved,"Unsafe approved library")
    for f in sorted(approved.glob("*/*/release-manifest.json")):
        path=f.relative_to(root).as_posix()
        m=read_source(root,path,sources)
        if m.get("status")!="approved":continue
        name,rev=f.parts[-3:-1]
        records.append({"key":"local:"+name+":"+rev,"kind":"local_release","name":name+" "+rev,"source":path,
            "reviewStatus":"approved_release_recorded","description":m.get("technicalValidation"),"localRelease":f.parent.relative_to(root).as_posix(),
            "sourceRun":m.get("sourceRun"),"fileManifest":m.get("files",[]),"sourceProject":None})
    receipts=root/"asset-library/roblox-receipts/s08-props"
    if receipts.exists():
        need(receipts.resolve()==receipts,"Unsafe receipts directory")
        for f in sorted(receipts.glob("*.json")):
            path=f.relative_to(root).as_posix()
            r=read_source(root,path,sources)
            op=r.get("operation") or {};result=op.get("response") or {}
            if r.get("state")!="created" or op.get("done") is not True or result.get("assetType")!="Model":continue
            id=asset_id(r["assetId"])
            need(asset_id(result.get("assetId"))==id,"Upload receipt ID mismatch")
            src=r.get("source")
            need(isinstance(src,str) and src.startswith("asset-library/approved/"),"Receipt source not approved library")
            source_file=safe_file(root,src)
            match=False
            if source_file.stat().st_size<=MAX_BINARY:
                with source_file.open("rb") as b:
                    h=hashlib.file_digest(b,"sha256").hexdigest()
                sources[src]={"path":src,"sha256":h}
                match=h==r.get("sha256") and source_file.stat().st_size==r.get("bytes")
            records.append({"key":"roblox:"+id,"assetId":id,"kind":"uploaded_model","name":result.get("displayName",r["id"]),
                "source":path,"sourceProject":None,"localSource":src,"sourceMatchesReceipt":match,"uploadSha256":r.get("sha256"),
                "revisionId":result.get("revisionId"),"historicalModeration":(result.get("moderationResult") or {}).get("moderationState"),
                "reviewStatus":"upload_recorded","description":r["id"]})
    return records

def build_index(root,project):
    root=Path(root).resolve();project=slug(project);sources={}
    policy_path="games/maps/"+project+"/game/assets/reuse-policy.json"
    refs=[]
    if (root/policy_path).exists():
        policy=read_source(root,policy_path,sources)
        need(set(policy)=={"schemaVersion","project","referenceProjects"} and policy["schemaVersion"]==1 and policy["project"]==project,"Invalid reuse policy")
        refs=policy["referenceProjects"]
        need(type(refs) is list and len(refs)<=8 and len(refs)==len(set(refs)) and project not in refs,"Invalid reference projects")
        for x in refs:slug(x)
    records=project_sources(root,project,sources)
    for reference in sorted(refs):records+=project_sources(root,reference,sources)
    records+=global_sources(root,sources)
    need(len(records)<=MAX_ROWS,"Index exceeds row budget")
    grouped={}
    for r in records:grouped.setdefault(r["key"],[]).append(r)
    entries=[]
    for key,observations in sorted(grouped.items()):
        signatures={(r.get("modelKey"),r.get("evidenceKey")) for r in observations if r["kind"]=="pack_component"}
        kinds=sorted({r["kind"] for r in observations})
        entries.append({"key":key,"kinds":kinds,"observations":observations,
            "conflictingVisualEvidence":len(signatures)>1,"requiresFreshAudit":True,"requiresRightsReview":True,
            "importAuthorized":False,"targetAccess":"unverified","automaticPurchaseAuthorized":False})
    result={"schemaVersion":1,"project":project,"referenceProjects":sorted(refs),"entries":entries,
            "sources":[sources[k] for k in sorted(sources)],
            "coverage":{"catalog":"selected_project_and_explicit_references","globalLibrary":"approved_release_manifests_and_s08_prop_upload_receipts",
                        "ownedInventory":"not_live_verified","completeAccountInventory":False,"actualTargetPermissions":"unverified"},
            "importAuthorized":False}
    return {**result,"indexDigest":sha(result)}

def tokens(value):
    return set(re.findall(r"[a-z0-9]+",normalize(value)))

def expand(query):
    q=tokens(query)-STOP
    terms=[]
    for t in sorted(q):
        variants={t}
        for key,aliases in VOCAB.items():
            if any(t in tokens(a) and len(tokens(a))==1 for a in aliases):
                variants|={x for a in aliases for x in tokens(a)}
                variants.add(key)
        terms.append(variants)
    return terms

def search(index,query,*,biome=None,style=None,max_height=None,limit=20,include_auxiliary=False):
    need(isinstance(query,str) and len(query)<=256,"Invalid search query")
    need(type(limit) is int and 1<=limit<=100,"Search limit")
    need(max_height is None or type(max_height) in (int,float) and math.isfinite(max_height) and max_height>0,"Invalid height limit")
    need(type(include_auxiliary) is bool,"Invalid auxiliary flag")
    for value in (biome,style):
        need(value is None or isinstance(value,str) and 0<len(value)<=128,"Invalid filter")
    terms=expand(query)
    results=[]
    for entry in index["entries"]:
        matches=[]
        for r in entry["observations"]:
            if r["kind"]=="auxiliary" and not include_auxiliary:continue
            if biome and normalize(biome) not in [normalize(x) for x in r.get("biomes",[])]:continue
            if biome and normalize(biome) in [normalize(x) for x in r.get("avoidBiomes",[])]:continue
            if style and not all(t & tokens(r.get("style") or "") for t in expand(style)):continue
            if max_height is not None and (not r.get("dimensions") or r["dimensions"][1]>max_height):continue
            fields=[r.get(k) for k in ("name","description","style","resembles","biomes","moodTags")]
            text=normalize(json.dumps(fields,ensure_ascii=False))
            words=tokens(text)
            if any(not variants&words for variants in terms):continue
            score=10*len(terms)+sum(5 for v in terms if v&tokens(r["name"]))
            if r["kind"]=="pack_component":score+=4
            if r["kind"] in {"local_release","uploaded_model"}:score+=3
            if r["sourceProject"]==index["project"]:score+=2
            matches.append((score,r))
        if matches:
            score,r=max(matches,key=lambda item:(item[0],item[1]["source"]))
            results.append({"key":entry["key"],"score":score,"match":r,"observations":entry["observations"],
                "conflictingVisualEvidence":entry["conflictingVisualEvidence"],"importAuthorized":False,
                "targetAccess":"unverified","requiresFreshAudit":True,"requiresRightsReview":True,
                "blockedByKnownScripts":any(type(o.get("scripts")) is int and o["scripts"]>0 for o in entry["observations"])})
    results.sort(key=lambda r:(-r["score"],r["key"]))
    return {"schemaVersion":1,"project":index["project"],"query":query,"indexDigest":index["indexDigest"],
            "total":len(results),"results":results[:limit],"truncated":len(results)>limit,
            "coverage":index["coverage"],"importAuthorized":False,"searchMethod":"curated_bilingual_tokens_and_reviewed_labels"}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game",required=True);p.add_argument("--query")
    p.add_argument("--biome");p.add_argument("--style");p.add_argument("--max-height",type=float)
    p.add_argument("--limit",type=int,default=20);p.add_argument("--include-auxiliary",action="store_true")
    a=p.parse_args(argv)
    try:
        index=build_index(ROOT,a.game)
        result=index if a.query is None else search(index,a.query,biome=a.biome,style=a.style,max_height=a.max_height,limit=a.limit,include_auxiliary=a.include_auxiliary)
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        return 0
    except (ValueError,OSError,KeyError,TypeError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"importAuthorized":False}))
        return 2

if __name__=="__main__":raise SystemExit(main())
