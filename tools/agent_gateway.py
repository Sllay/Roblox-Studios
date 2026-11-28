"""T0-R02: typed read-only agent gateway. No subprocess dispatch or remote writes."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import capabilities as registry
import workspace
import deploy
import scene_sync
from scene_query import query_state
from assets.visual_lookup import lookup
from assets.intelligence import build_index as asset_index, search as asset_search

ROOT = Path(__file__).resolve().parents[1]
VERSION = 1
MAX_REQUEST = 256 * 1024
MAX_RESULT = 2 * 1024 * 1024
SLUG = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
PACK = re.compile(r"^[1-9][0-9]{0,29}$")
# Explicit reviewed adapter IDs and source paths. Never dispatch registry entry strings.
ADAPTERS = {
    "agent.capability_registry": ("tools/capabilities.py",),
    "project.workspace": ("tools/workspace.py",),
    "asset.visual": ("tools/assets/visual_lookup.py",),
    "asset.intelligence": ("tools/assets/intelligence.py","tools/assets/visual_lookup.py"),
    "scene.query": ("tools/scene_query.py","tools/scene_sync.py","tools/scene_snapshot.py","tools/deploy.py","tools/workspace.py"),
}
COMMON = ("tools/agent_gateway.py","tools/capabilities.py","tools/capabilities.json","tools/workspace.py")

class GatewayError(ValueError):
    pass

class Unavailable(GatewayError):
    pass

def need(condition, reason):
    if not condition:
        raise GatewayError(reason)

def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",",":"), allow_nan=False).encode("utf-8")

def digest(data):
    return hashlib.sha256(canonical(data)).hexdigest()

def unique_object(pairs):
    result={}
    for k,v in pairs:
        need(k not in result,"Duplicate JSON key")
        result[k]=v
    return result

def decode(raw):
    need(len(raw)<=MAX_REQUEST,"Request too large")
    def invalid_constant(value):
        raise GatewayError("Non-finite JSON")
    return json.loads(raw,object_pairs_hook=unique_object,parse_constant=invalid_constant)

def scoped_file(relative):
    p = ROOT / relative
    resolved = p.resolve()
    need(resolved.is_relative_to(ROOT.resolve()),"Path outside repository")
    need(resolved == p.absolute(),"Symlinked evidence path is not supported")
    if not resolved.is_file():
        raise Unavailable("Missing local evidence: "+str(relative))
    return resolved

def evidence(relative):
    p=scoped_file(relative)
    raw=p.read_bytes()
    return {"path":str(relative).replace("\\","/"),"sha256":hashlib.sha256(raw).hexdigest()}

def evidence_json(relative):
    p=scoped_file(relative)
    raw=p.read_bytes()
    item={"path":str(relative).replace("\\","/"),"sha256":hashlib.sha256(raw).hexdigest()}
    return json.loads(raw,object_pairs_hook=unique_object),item

def checked_fields(data, required, optional=()):
    need(type(data) is dict and set(required)<=set(data)<=set(required)|set(optional),"Invalid request fields")

def check_text(value, name, limit=1024, empty=False):
    need(isinstance(value,str) and len(value)<=limit and (empty or bool(value.strip())) and "\x00" not in value,"Invalid "+name)

def project_games(project):
    need(isinstance(project,str) and SLUG.fullmatch(project),"Invalid project slug")
    games=workspace.load_games()
    need(project in games,"Unknown project")
    return games

def strings(values,name):
    need(type(values) is list and len(values)<=32 and all(isinstance(v,str) and registry.TOKEN.fullmatch(v) for v in values),"Invalid "+name)
    need(len(values)==len(set(values)),"Duplicate "+name)

def request_data(raw):
    checked_fields(raw,["schemaVersion","project","intent","capabilityId","arguments"],["effects","forbiddenEffects"])
    need(type(raw["schemaVersion"]) is int and raw["schemaVersion"]==VERSION,"Unsupported request version")
    check_text(raw["intent"],"intent")
    need(isinstance(raw["capabilityId"],str) and registry.TOKEN.fullmatch(raw["capabilityId"]),"Invalid capability ID")
    need(type(raw["arguments"]) is dict,"Arguments must be an object")
    need(len(canonical(raw))<=MAX_REQUEST,"Request too large")
    for key in ("effects","forbiddenEffects"):
        strings(raw.get(key,[]),key)
    need(not set(raw.get("effects",[]))&set(raw.get("forbiddenEffects",[])),"Conflicting effects")
    return {**raw,"effects":raw.get("effects",[]),"forbiddenEffects":raw.get("forbiddenEffects",[])}

def assert_adapter_registry(rows):
    by_id={r["id"]:r for r in rows}
    need({r["id"] for r in rows if r["contract"]["binding"]=="gateway_readonly"}==set(ADAPTERS),"Gateway bindings differ from reviewed adapter allowlist")
    for id, paths in ADAPTERS.items():
        r=by_id[id]
        c=r["contract"]
        need(r["entry"]==paths[0] and r["mode"]=="offline" and r["status"]!="planned" and c["scope"]=="any" and not c["effects"] and not c["approvalRequired"] and c["inputKind"]=="typed_request","Unsafe gateway adapter registry mismatch")
    return by_id

def prepare(id, args, project, games):
    """Load local input once and return data + exact input digests. No network."""
    project_file="games/maps/"+project+"/game.manifest.json"
    manifest, manifest_ev=evidence_json(project_file)
    need(manifest==games[project],"Workspace manifest changed during preparation")
    ev=[manifest_ev]
    if id=="project.workspace":
        # Workspace validation reads all declared projects; result is scoped to request.
        return {"project":project,"manifest":manifest,"workspaceCount":len(games),"workspacePlaceCount":sum(len(g["places"]) for g in games.values()),"workspaceDigest":digest(games),"operation":args["operation"]},ev
    if id=="agent.capability_registry":
        if "project" in args:
            need(args["project"]==project,"Cross-project request")
        check_text(args["intent"],"discovery intent")
        strings(args.get("effects",[]),"effects")
        strings(args.get("forbidden",[]),"forbidden")
        need(1<=args.get("limit",10)<=100,"Discovery limit")
        need(not set(args.get("effects",[]))&set(args.get("forbidden",[])),"Conflicting effects")
        return args,ev
    need(args["game"]==project,"Cross-project request")
    if id=="asset.intelligence":
        check_text(args["query"],"query",256,empty=True)
        for k in ("biome","style"):
            if k in args:check_text(args[k],k,128)
        need(1<=args.get("limit",20)<=100,"Search limit")
        local=asset_index(ROOT,project)
        return local,ev+local["sources"]
    if id=="asset.visual":
        need(PACK.fullmatch(args["pack"]) is not None,"Invalid pack ID")
        for k in ("query","name","biome"):
            if k in args:
                check_text(args[k],k,256,empty=k=="query")
        relative="games/maps/"+project+"/game/assets/visual-reviews/"+args["pack"]+".json"
        data,item=evidence_json(relative)
        need(data.get("schemaVersion")==1 and str(data.get("packAssetId"))==args["pack"],"Visual memory identity mismatch")
        return data,ev+[item]
    if id=="scene.query":
        need(SLUG.fullmatch(args["place"]) is not None,"Invalid Place slug")
        for k in ("service","name","cls"):
            if k in args:
                check_text(args[k],k,256)
        need(1<=args.get("limit",50)<=500,"Query limit")
        try:
            targets=deploy.load_targets(project,games[project])
            target=deploy.resolve(games,{project:targets},project,args["place"],args["environment"])
        except workspace.WorkspaceError as exc:
            raise Unavailable(str(exc)) from exc
        # Preserve cross-game alias protection, not just per-project validation.
        _, all_targets=deploy.load_all()
        need(all_targets[project]==targets,"Deployment target changed during preparation")
        targets_ev=evidence("games/maps/"+project+"/deploy.targets.json")
        relative=scene_sync.state_path(target).relative_to(ROOT).as_posix()
        data,item=evidence_json(relative)
        need(data.get("schemaVersion")==1 and type(data.get("loadedVersion")) is int and data["loadedVersion"]>=1,"Invalid observed baseline")
        need(str(data.get("universeId"))==target["universeId"] and str(data.get("placeId"))==target["placeId"],"Baseline target mismatch")
        need(isinstance(data.get("records"),dict) and data.get("stateDigest")==scene_sync.sha(data["records"]),"Baseline digest mismatch")
        return data,ev+[targets_ev,item]
    raise GatewayError("No adapter")

def build_plan(raw, rows=None):
    req=request_data(raw)
    games=project_games(req["project"])
    rows=registry.load_v2() if rows is None else rows
    by_id=assert_adapter_registry(rows)
    id=req["capabilityId"]
    need(id in by_id,"Unknown capability")
    row=by_id[id]
    found=registry.discover(rows,req["intent"],project=req["project"],effects=req["effects"],forbidden=req["forbiddenEffects"],allow_staging=False,limit=100)
    match=next((m for m in found["matches"] if m["id"]==id),None)
    blockers=list(match["blockers"]) if match else ["capability_does_not_match_intent_or_effects"]
    # Never elevate discovery (including exact-id queries) to a write permission.
    if id not in ADAPTERS:
        blockers.append("no_reviewed_gateway_adapter")
    if row["mode"]!="offline" or row["contract"]["effects"] or row["contract"]["approvalRequired"]:
        blockers.append("non_readonly_operation")
    if req["effects"]:
        blockers.append("write_effects_not_supported")
    local=None
    refs=[]
    if id in ADAPTERS:
        registry.validate_request(rows,id,req["arguments"])
        need("game" not in req["arguments"] or req["arguments"]["game"]==req["project"],"Cross-project request")
        if not blockers:
            try:
                local,refs=prepare(id,req["arguments"],req["project"],games)
            except Unavailable as exc:
                blockers.append("missing_prerequisite:"+str(exc))
    refs=[evidence(path) for path in sorted(set(COMMON+ADAPTERS.get(id,())))]+refs
    if local is not None:
        input_digest=digest(local)
    else:
        input_digest=None
    plan={"schemaVersion":VERSION,"request":req,"registryDigest":digest(rows),"contractVersion":row["contract"]["version"],
          "dependencyOrder":registry.dependency_order(rows,id),"blockers":blockers,
          "inputDigest":input_digest,"evidence":refs,"status":"blocked" if blockers else "ready",
          "dispatchAllowed":not blockers,"remoteMutationAuthorized":False}
    plan["planDigest"]=digest(plan)
    return plan,local

def plan_request(raw):
    return build_plan(raw)[0]

def dispatch(id,args,local,project):
    if id=="project.workspace":
        return local
    if id=="agent.capability_registry":
        return registry.discover(registry.load_v2(),args["intent"],project=project,
                                 effects=args.get("effects",[]),forbidden=args.get("forbidden",[]),limit=args.get("limit",10))
    if id=="asset.intelligence":
        return asset_search(local,args["query"],biome=args.get("biome"),style=args.get("style"),max_height=args.get("maxHeight"),limit=args.get("limit",20))
    if id=="asset.visual":
        results=lookup(local,args["query"],args.get("biome"),args.get("name"))
        return {"results":results,"note":"Cached visual observations; not import approval."}
    if id=="scene.query":
        return query_state(local,service=args.get("service"),name=args.get("name"),cls=args.get("cls"),roots=args.get("roots",False),limit=args.get("limit",50))
    raise GatewayError("No adapter")

def execute_plan(plan):
    need(type(plan) is dict and "request" in plan and "planDigest" in plan,"Invalid plan")
    need(len(canonical(plan))<=MAX_REQUEST,"Plan too large")
    # Compare full recomputed plan, not just a user-editable digest or 'ready' bit.
    current,local=build_plan(plan["request"])
    need(canonical(plan)==canonical(current),"Stale or modified plan; regenerate")
    id=current["request"]["capabilityId"]
    if current["blockers"]:
        status="blocked"
        result=None
    else:
        result=dispatch(id,current["request"]["arguments"],local,current["request"]["project"])
        need(len(canonical(result))<=MAX_RESULT,"Result exceeds size limit")
        status="observed"
    receipt={"schemaVersion":VERSION,"capabilityId":id,"status":status,"planDigest":current["planDigest"],
             "evidence":[e["path"]+"#sha256="+e["sha256"] for e in current["evidence"]],
             "result":result,"blockers":current["blockers"],"remoteMutationAuthorized":False}
    row=next(r for r in registry.load_v2() if r["id"]==id)
    registry.validate_value(row["contract"]["outputSchema"],{k:receipt[k] for k in ("capabilityId","status","evidence")})
    receipt["receiptDigest"]=digest(receipt)
    return receipt

def handle(message):
    """Transport-neutral JSON request; CLI and future MCP adapter share this path."""
    checked_fields(message,["schemaVersion","method","params"])
    need(type(message["schemaVersion"]) is int and message["schemaVersion"]==VERSION,"Unsupported envelope version")
    method=message["method"]
    p=message["params"]
    if method=="discover":
        checked_fields(p,["project","intent"],["effects","forbiddenEffects","limit"])
        project_games(p["project"])
        check_text(p["intent"],"intent")
        strings(p.get("effects",[]),"effects")
        strings(p.get("forbiddenEffects",[]),"forbiddenEffects")
        rows=registry.load_v2()
        assert_adapter_registry(rows)
        return registry.discover(rows,p["intent"],project=p["project"],effects=p.get("effects",[]),forbidden=p.get("forbiddenEffects",[]),limit=p.get("limit",10))
    if method=="plan":
        return plan_request(p)
    if method=="execute":
        return execute_plan(p)
    raise GatewayError("Unknown method")

def input_json(filename):
    if filename=="-":
        raw=sys.stdin.buffer.read(MAX_REQUEST+1)
    else:
        with Path(filename).open("rb") as f:
            raw=f.read(MAX_REQUEST+1)
    return decode(raw)

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("method",choices=["discover","plan","execute","request"])
    p.add_argument("json_file",help="JSON request or - for stdin; results written to stdout")
    a=p.parse_args(argv)
    try:
        obj=input_json(a.json_file)
        msg=obj if a.method=="request" else {"schemaVersion":VERSION,"method":a.method,"params":obj}
        result=handle(msg)
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        return 3 if result.get("status")=="blocked" else 0
    except (ValueError,OSError,KeyError,TypeError,AttributeError,workspace.WorkspaceError) as exc:
        print(json.dumps({"schemaVersion":VERSION,"status":"failed","error":str(exc),"remoteMutationAuthorized":False},ensure_ascii=False))
        return 2

if __name__=="__main__":
    raise SystemExit(main())
