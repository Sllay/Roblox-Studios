"""T1-R09: same-run L1 chain, real partial snapshot recovery and separate Studio preview."""
import argparse, copy, hashlib, itertools, json, math, shutil, subprocess, tempfile
from pathlib import Path
import xml.etree.ElementTree as ET
from l1_macro_evidence import DOC, ROOT
from l1_detail_evidence import source as detail_source
from l1_water_evidence import source as water_source
from spatial_core import canonical,digest,load,need,overlaps
from terrain_compiler import compile_chunk,decode,read_packet,apply_patch,MATERIALS
from world_observatory import Volume
from world_repository import Store,file_digest
from ecology_compiler import verify_plan
from release_safety import verify_bundle,plan as release_plan
from deploy import load_all
from project_context import head

def read(p):return json.loads(Path(p).read_text())
def write(p,v):Path(p).write_bytes(canonical(v)+b"\n")
def receipt(p,key="receiptDigest"):
    r=read(p);need(r[key]==digest({k:v for k,v in r.items() if k!=key}),"Invalid receipt: "+str(p));return r
def rle(data):
    rows=[]
    for cell,group in itertools.groupby(tuple(data[i:i+3]) for i in range(0,len(data),3)):
        rows.append([sum(1 for _ in group),*cell])
    return rows
def unrle(rows):
    return b"".join(bytes(r[1:])*r[0] for r in rows)
def payload(packets,policy):
    rows=[];bounds=[]
    for p in sorted(packets,key=lambda p:p["bounds"]):
        need(p["dimensions"]==[8,8,8],"Expected owned 8-cell chunk")
        need(not any(overlaps(p["bounds"],b) for b in bounds),"Overlapping preview chunks");bounds.append(p["bounds"])
        d=decode(p);runs=rle(d);need(unrle(runs)==d,"RLE roundtrip")
        rows.append({"bounds":p["bounds"],"runs":runs,"packetDigest":p["packetDigest"]})
    need(0<len(rows)<=policy["preview"]["maxChunks"],"Preview budget")
    out={"schemaVersion":1,"worldId":policy["worldId"],"palette":list(MATERIALS),"previewBounds":policy["preview"]["bounds"],
         "spawnStuds":policy["preview"]["spawnStuds"],"chunks":rows,"remoteMutationAuthorized":False}
    return {**out,"payloadDigest":digest(out)}
def name(item):
    p=item.find("./Properties/string[@name='Name']")
    return p.text if p is not None else None
def script_source(item):
    # Rojo/rbx_xml may serialize Source as string, while Studio XML commonly
    # uses ProtectedString. Preserve the observed encoding, reject ambiguity.
    nodes=item.findall("./Properties/*[@name='Source']")
    need(len(nodes)==1 and nodes[0].tag in ("string","ProtectedString") and bool(nodes[0].text),
         "Missing/unsupported script source: "+str([(p.tag,p.get("name")) for p in item.findall("./Properties/*")]))
    return nodes[0]
def preview_place(source,destination,cfg):
    tree=ET.parse(source);root=tree.getroot()
    ss=next(i for i in root.findall("Item") if i.get("class")=="ServerScriptService")
    workspace=next(i for i in root.findall("Item") if i.get("class")=="Workspace")
    lab=next(i for i in workspace.findall("Item") if name(i)=="ExplorationLab")
    workspace.remove(lab)
    boot=next(i for i in ss.findall("Item") if name(i)=="Boot")
    source_node=script_source(boot)
    hook='require(script.Parent:WaitForChild("ExplorationLab")).start()'
    need(source_node.text.count(hook)==1,"Unexpected boot hook")
    original=source_node.text.replace(hook,'require(script.Parent:WaitForChild("L1Preview")).start()')
    guard='if not game:GetService("RunService"):IsStudio() then error("L1 preview is Studio-only") end\n'
    if original.startswith("--!strict\n"):
        source_node.text="--!strict\n"+guard+original[len("--!strict\n"):]
    else:source_node.text=guard+original
    template=(Path(__file__).parent/"l1_preview_template.luau").read_text()
    marker='"__L1_PREVIEW_PAYLOAD__"'
    need(template.count(marker)==1,"Payload marker")
    data=canonical(cfg).decode("ascii");need("]=]" not in data,"Unsafe long string")
    lua=template.replace(marker,"[=["+data+"]=]")
    need(not any(i.get("referent")=="RBXL1PREVIEW" for i in root.iter("Item")),"Referent collision")
    module=ET.SubElement(ss,"Item",{"class":"ModuleScript","referent":"RBXL1PREVIEW"})
    props=ET.SubElement(module,"Properties");ET.SubElement(props,"string",{"name":"Name"}).text="L1Preview"
    ET.SubElement(props,source_node.tag,{"name":"Source"}).text=lua
    tree.write(destination,encoding="utf-8",xml_declaration=True)
    # Verify embedded data after serialization rather than assuming XML succeeded.
    again=ET.parse(destination).getroot()
    item=next(i for i in again.iter("Item") if name(i)=="L1Preview")
    actual=script_source(item).text
    need(actual==lua and json.loads(actual.split("[=[",1)[1].split("]=]",1)[0])==cfg,"Preview data mismatch")
    need(not any(name(i)=="ExplorationLab" and i.get("class")=="Model" for i in again.iter("Item")),"Lab leaked into preview")
    return lua,source_node.text
def certify(args):
    policy=load(DOC/"l1/certification-policy.json")
    w,_,profile,recipe=detail_source()
    macro=receipt(args.macro/"receipt.json");detail=receipt(args.detail/"receipt.json")
    water=receipt(args.water/"receipt.json");eco=receipt(args.ecology/"receipt.json")
    need(macro["worldDigest"]==recipe["baseWorldDigest"] and detail["worldDigest"]==water["worldDigest"]==eco["worldDigest"]==w.world_digest,"World chain mismatch")
    need(eco["r07Receipt"]==water["receiptDigest"],"Water/ecology chain mismatch")
    need(detail["connectionSamples"]>0 and eco["budgetViolations"]==0,"Incomplete integrated evidence")
    release,build,rollback=verify_bundle(args.release/"release-r18")
    commit=head();need(release["sourceCommit"]==commit,"Release source mismatch")
    games,targets=load_all();staging=release_plan(args.release/"release-r18","staging",games,targets)
    need(staging["status"]=="blocked" and not staging["remoteMutationAuthorized"],"Unsafe release")
    need(all(staging["target"][k]==v for k,v in policy["staging"].items()),"Wrong staging")
    dry=[];wet=[];known=0;placements=0
    for row in water["regions"]:
        folder=args.water/row["id"];a=sorted(folder.glob("*-baseline.json"));z=sorted(folder.glob("*-final.json"))
        need(len(a)==len(z)==row["packetCount"],"Packet count")
        before=[read_packet(p) for p in a];after=[read_packet(p) for p in z]
        for i,(p,q) in enumerate(zip(before,after)):
            mp=read(folder/f"{i:03d}-material-patch.json");wp=read(folder/f"{i:03d}-water-patch.json")
            need(decode(apply_patch(apply_patch(q,mp,reverse=True),wp,reverse=True))==decode(p),"R07 inverse mismatch")
            need(decode(q)[1::3]==decode(p)[1::3],"Geometry changed")
        erow=next(x for x in eco["regions"] if x["id"]==row["id"])
        comp=receipt(args.ecology/row["id"]/"composition/composition.json","compositionDigest")
        # R13 output file name is placements.json (full plan). Discover by digest, never by assumption.
        candidates=[]
        for path in (args.ecology/row["id"]/"ecology").glob("*.json"):
            p=read(path)
            if p.get("planDigest")==erow["ecologyDigest"] and "placements" in p:candidates.append(p)
        need(len(candidates)==1,"Missing full ecology plan")
        ep=candidates[0];verify_plan(ep)
        need(comp["compositionDigest"]==erow["compositionDigest"] and comp["ecologyPlanDigest"]==ep["planDigest"] and comp["status"]=="offline_pass","Composition chain mismatch")
        need(ep["volumeSha256"]==row["finalVolumeSha256"]==erow["volumeSha256"],"Ecology volume mismatch")
        region=next(x for x in load(DOC/"l1/water-search.json")["regions"] if x["id"]==row["id"])
        v=Volume(after,region["bounds"]);need(v.receipt()["completeCoverage"] and v.receipt()["volumeSha256"]==row["finalVolumeSha256"],"Wet volume mismatch")
        dry.extend(before);wet.extend(after);known+=v.known;placements+=len(ep["placements"])
    need(known==water["knownCells"]==eco["knownCells"] and placements==eco["placements"],"Aggregate mismatch")
    corridor=policy["preview"]["bounds"];keys=w.chunk_keys(corridor)
    corridor_packets=[compile_chunk(w,k,profile) for k in keys]
    need(all(not overlaps(p["bounds"],q["bounds"]) for p in corridor_packets for q in wet),"Preview scope overlaps water")
    cfg=payload(corridor_packets+wet,policy)
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=False)
    preview=out/"L1-studio-preview.rbxlx"
    lua,boot=preview_place(args.release/"release-r18/candidate.rbxlx",preview,cfg)
    write(out/"preview-payload.json",cfg)
    (out/"L1Preview.generated.luau").write_text(lua);(out/"Boot.generated.luau").write_text(boot)
    # Real partial dry/final snapshot chain; both preserve the exact continuous corridor.
    with tempfile.TemporaryDirectory() as d:
        folder=Path(d).resolve();src=folder/"source";src.mkdir()
        store=Store(folder/"cas");write(src/"packets.json",corridor_packets+dry)
        write(src/"world-scope.json",{"worldDigest":w.world_digest,"coverage":"selected_owned_chunks_only","fullVoxelCoverage":False})
        def snapshot(parent):
            files=[{"path":p.name,"role":"world" if p.name=="packets.json" else "evidence"} for p in sorted(src.iterdir())]
            return store.snapshot(src,{"schemaVersion":1,"project":w.id,"sourceCommit":commit,"parent":parent,"coverage":"generated_world","files":files})["snapshotId"]
        prior=snapshot(None);write(src/"packets.json",corridor_packets+wet)
        write(src/"water-receipt.json",water);write(src/"ecology-receipt.json",eco)
        shutil.copyfile(preview,src/"preview.rbxlx")
        current=snapshot(prior);transfer=store.export(current,out/"l1-partial-history.zip")
        other=Store(folder/"independent");other.import_bundle(out/"l1-partial-history.zip",current,transfer["bundleSha256"])
        for id,expected in ((prior,corridor_packets+dry),(current,corridor_packets+wet)):
            dest=folder/id;other.restore(id,dest);need(read(dest/"packets.json")==expected,"Independent restore mismatch")
        need(file_digest(folder/current/"preview.rbxlx")==file_digest(preview),"Preview restore mismatch")
    total=math.prod((w.bounds[i+3]-w.bounds[i])//4 for i in range(3));covered=len(cfg["chunks"])*512
    result={"schemaVersion":1,"sourceCommit":commit,"worldDigest":w.world_digest,"macroReceipt":macro["receiptDigest"],"detailReceipt":detail["receiptDigest"],
            "waterReceipt":water["receiptDigest"],"ecologyReceipt":eco["receiptDigest"],"releaseReceipt":release["receiptDigest"],"officialArtifact":build["artifact"],
            "previewArtifact":{"sha256":file_digest(preview)[0],"bytes":file_digest(preview)[1]},"previewPayloadDigest":cfg["payloadDigest"],
            "previewChunks":len(cfg["chunks"]),"corridorChunks":len(keys),"previewKnownCells":covered,"worldCells":total,
            "fullVoxelCoverage":False,"waterCells":water["wetCells"],"offlinePlacements":placements,"assetsEmbedded":False,
            "baselineSnapshot":prior,"finalSnapshot":current,"historyBundleSha256":transfer["bundleSha256"],"independentRestoreVerified":True,
            "engineVerified":False,"clientVerified":False,"nativeTerrainWritten":False,"runtimePreviewPrepared":True,"publishStatus":"blocked",
            "requiredGates":policy["requiredGates"],"releaseBlockers":staging["blockers"],"remoteMutationAuthorized":False}
    result["receiptDigest"]=digest(result);write(out/"receipt.json",result);return result
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("macro","detail","water","ecology","release","out"):p.add_argument("--"+key,type=Path,required=True)
    a=p.parse_args();print("T1_R09_INTEGRATED_OFFLINE_PASS",json.dumps(certify(a),sort_keys=True))
