"""Versioned, offline capability discovery. Never dispatches or authorizes actions."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODES = {"offline", "read", "staging_write"}
STATES = {"implemented", "live_verified", "planned"}
LEGACY = ("id", "entry", "mode", "status", "purpose", "requires", "produces")
TOKEN = re.compile(r"^[a-z][a-z0-9_.-]*$")
CODE = {".py", ".lua", ".luau", ".sh", ".ps1", ".js", ".mjs", ".cjs", ".ts", ".rs", ".go", ".rb", ".cmd", ".bat"}
SCOPES = {"any", "mapa-principal", "legacy", "historical"}
SCHEMA_TYPES = {"object", "array", "string", "integer", "boolean"}

def require(condition, message):
    if not condition:
        raise ValueError(message)

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def normalize(value):
    return " ".join(re.findall(r"[a-z0-9]+", "".join(
        c for c in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(c))))

def strings(value, label, nonempty=False):
    require(isinstance(value, list) and (not nonempty or bool(value)) and
            all(isinstance(v, str) and v.strip() for v in value), label)
    require(len(value) == len(set(value)), "Duplicate " + label)

def validate_schema(schema):
    require(isinstance(schema, dict) and schema.get("type") in SCHEMA_TYPES, "Invalid schema type")
    kind = schema["type"]
    allowed = {"type", "enum"}
    if kind == "object":
        allowed |= {"properties", "required", "additionalProperties"}
        props = schema.get("properties")
        require(isinstance(props, dict) and all(isinstance(k, str) and k for k in props), "Invalid properties")
        keys = schema.get("required")
        strings(keys, "required schema fields")
        require(set(keys) <= set(props) and schema.get("additionalProperties") is False, "Invalid object schema")
        for s in props.values():
            validate_schema(s)
    elif kind == "array":
        allowed.add("items")
        validate_schema(schema.get("items"))
    elif kind == "integer":
        allowed.add("minimum")
        if "minimum" in schema:
            require(type(schema["minimum"]) is int, "Invalid minimum")
    require(set(schema) <= allowed, "Unsupported schema keyword")
    if "enum" in schema:
        require(isinstance(schema["enum"], list) and bool(schema["enum"]), "Invalid enum")
        for item in schema["enum"]:
            validate_value({"type":kind, **{k:v for k,v in schema.items() if k not in {"type","enum"}}}, item)

def validate_value(schema, value, path="$"):
    kind = schema["type"]
    types = {"object":dict, "array":list, "string":str, "integer":int, "boolean":bool}
    require(type(value) is types[kind], path + ": expected " + kind)
    if "enum" in schema:
        require(value in schema["enum"], path + ": enum")
    if kind == "integer" and "minimum" in schema:
        require(value >= schema["minimum"], path + ": minimum")
    if kind == "object":
        props = schema["properties"]
        require(set(schema["required"]) <= set(value), path + ": missing required fields")
        require(set(value) <= set(props), path + ": unknown fields")
        for k, v in value.items():
            validate_value(props[k], v, path+"."+k)
    if kind == "array":
        for i, v in enumerate(value):
            validate_value(schema["items"], v, path+"["+str(i)+"]")

def checked_path(root, raw, prefix):
    require(isinstance(raw, str) and raw.startswith(prefix) and
            "\\" not in raw and not any(x in ("", ".", "..") for x in raw.split("/")), "Invalid path: "+str(raw))
    p = (root / raw).resolve()
    require(p.is_relative_to((root / prefix).resolve()) and p.is_file(), "Missing or escaped file: "+raw)

def validate_registry(data, root=ROOT):
    require(isinstance(data, dict) and data.get("schemaVersion") == 2, "Capability schema")
    rows = data.get("capabilities")
    require(isinstance(rows, list) and rows, "Empty registry")
    ids = set()
    entries, keys, ownership = {}, {}, {}
    aliases = {}
    for r in rows:
        require(isinstance(r, dict) and set(LEGACY) <= set(r), "Incomplete legacy record")
        i = r["id"]
        require(isinstance(i,str) and TOKEN.fullmatch(i) and i not in ids, "Duplicate or invalid capability: "+str(i))
        ids.add(i)
        require(r["mode"] in MODES and r["status"] in STATES, "Capability mode/state")
        require(isinstance(r["purpose"],str) and r["purpose"].strip(), "Missing purpose")
        strings(r["requires"], "requires")
        strings(r["produces"], "produces", True)
        if r["status"] == "planned":
            require(r["entry"] is None, "Planned capability executable")
        else:
            checked_path(root, r["entry"], "tools/")
            require(r["entry"] not in entries, "Duplicate entry: "+r["entry"])
            entries[r["entry"]] = i
        if r["mode"] == "staging_write" and r["status"] != "planned":
            require({"scene.sync","quality.gate"} <= set(r["requires"]), "Unsafe writer dependencies")
        c = r.get("contract")
        require(isinstance(c,dict), "Missing contract "+i)
        require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+",c.get("version","")), "Invalid contract version")
        key = c.get("intentKey")
        require(isinstance(key,str) and TOKEN.fullmatch(key) and key not in keys, "Duplicate or invalid intentKey")
        keys[key] = i
        require(c.get("scope") in SCOPES, "Invalid scope")
        for k in ("aliases","limitations","permissions"):
            strings(c.get(k), k, True)
        for k in ("effects","forbiddenEffects","components","workflows"):
            strings(c.get(k), k)
        require(all(TOKEN.fullmatch(e) for e in c["effects"]+c["forbiddenEffects"]), "Invalid effect")
        require(not set(c["effects"]) & set(c["forbiddenEffects"]), "Contradictory effects")
        require(type(c.get("approvalRequired")) is bool, "Invalid approval")
        if r["mode"] == "staging_write":
            require(c["approvalRequired"] and {"reviewed_staging_authorization","current_baseline","quality_gate"} <= set(c["permissions"]), "Missing writer policy")
        require(c.get("binding") in {"manual","library","planned","gateway_readonly"}, "Invalid binding")
        require((r["status"] == "planned") == (c["binding"] == "planned"), "Binding/status mismatch")
        require(c.get("inputKind") in {"typed_request","unbound"}, "Invalid input kind")
        if c["binding"] == "gateway_readonly":
            require(r["mode"]=="offline" and r["status"]!="planned" and c["inputKind"]=="typed_request" and not c["effects"] and not c["approvalRequired"] and c["scope"]=="any", "Unsafe gateway binding")
        for k in ("inputSchema","outputSchema"):
            validate_schema(c[k])
            require(c[k]["type"] == "object", "Expected object contract")
        review = c.get("reuseReview")
        if review is not None:
            require(isinstance(review,dict) and isinstance(review.get("reason"),str) and review["reason"].strip(), "Invalid reuse review")
            strings(review.get("compared"), "reuse review compared", True)
        for raw in c["aliases"]:
            alias = normalize(raw)
            require(bool(alias), "Empty normalized alias")
            aliases.setdefault(alias, []).append(i)
        for path, prefix in [(x,"tools/") for x in c["components"]]+[(x,".github/workflows/") for x in c["workflows"]]:
            checked_path(root,path,prefix)
            require(path not in ownership, "Duplicate component owner: "+path)
            ownership[path] = i
    for r in rows:
        i, c = r["id"], r["contract"]
        require(set(r["requires"]) <= ids and i not in r["requires"], "Unknown dependency")
        review = c.get("reuseReview")
        if review is not None:
            require(set(review["compared"]) <= ids-{i}, "Unknown reuse comparison")
    for path in entries:
        require(path not in ownership, "Entry also registered as component: "+path)
    # Overlapping aliases are allowed only for explicitly differentiated alternatives.
    for alias, owners in aliases.items():
        require(len(owners)==len(set(owners)), "Repeated alias in capability: "+alias)
        if len(owners)>1:
            for i in owners:
                c = next(r["contract"] for r in rows if r["id"]==i)
                review = c.get("reuseReview")
                require(review and set(owners)-{i} <= set(review["compared"]), "Undeclared alias overlap: "+alias)
    by_id = {r["id"]:r for r in rows}
    visited, visiting = set(), set()
    def visit(i):
        require(i not in visiting, "Dependency cycle: "+i)
        if i in visited:
            return
        visiting.add(i)
        for d in by_id[i]["requires"]:
            visit(d)
        visiting.remove(i)
        visited.add(i)
    for i in by_id:
        visit(i)
    return rows

def load_v2(root=ROOT):
    return validate_registry(read_json(root/"tools/capabilities.json"), root)

def legacy_projection(rows):
    return [{k:r[k] for k in LEGACY} for r in rows]

def load():
    """Compatibility: legacy callers receive the original fields."""
    return legacy_projection(load_v2())

def dependency_order(rows, capability_id):
    by_id = {r["id"]:r for r in rows}
    require(capability_id in by_id, "Unknown capability "+capability_id)
    seen, result = set(), []
    def visit(i):
        if i in seen:
            return
        seen.add(i)
        for d in by_id[i]["requires"]:
            visit(d)
        result.append(i)
    visit(capability_id)
    return result

def availability(row, project=None, allow_staging=False):
    c = row["contract"]
    blockers = []
    if row["status"] == "planned":
        blockers.append("planned")
    if c["scope"] == "historical":
        blockers.append("historical_non_reusable")
    elif c["scope"] == "legacy":
        blockers.append("scope_requires_review")
    elif c["scope"] != "any" and project != c["scope"]:
        blockers.append("project_scope_mismatch")
    if row["mode"] == "staging_write" and not allow_staging:
        blockers.append("staging_write_not_selected")
    if "unknown.legacy" in c["effects"]:
        blockers.append("unknown_mutation_scope")
    if c["binding"] == "library":
        blockers.append("library_not_cli")
    return blockers

def discover(rows, intent, *, project=None, effects=(), forbidden=(), allow_staging=False, limit=10):
    require(isinstance(intent,str), "Intent must be text")
    query = normalize(intent)
    require(bool(query) and type(limit) is int and 1 <= limit <= 100, "Invalid discovery request")
    require(all(isinstance(e,str) and TOKEN.fullmatch(e) for e in list(effects)+list(forbidden)), "Invalid requested effect")
    require(not set(effects)&set(forbidden), "Contradictory requested effects")
    qtokens=set(query.split())
    matches=[]
    for r in rows:
        c=r["contract"]
        if effects and not set(effects)<=set(c["effects"]):
            continue
        if set(forbidden)&set(c["effects"]) or (forbidden and "unknown.legacy" in c["effects"]):
            continue
        score, reasons=0,[]
        if normalize(r["id"])==query:
            score=1000
            reasons.append("exact_id")
        for alias in c["aliases"]:
            a=normalize(alias)
            if a==query:
                weight=100
            elif " "+a+" " in " "+query+" ":
                weight=60+len(a.split())
            else:
                continue
            score=max(score,weight)
            reasons.append("alias:"+alias)
        if not score:
            # Token overlap is deliberately weaker and requires two shared tokens.
            tokens=set(normalize(r["purpose"]+" "+" ".join(c["aliases"])).split())
            overlap=qtokens & tokens
            if len(overlap)>=2:
                score=10+len(overlap)
                reasons.append("tokens:"+",".join(sorted(overlap)))
        if effects:
            score=max(score,5)
            reasons.append("required_effects")
        if not score:
            continue
        order=dependency_order(rows,r["id"])
        blockers=availability(r,project,allow_staging)
        by_id={x["id"]:x for x in rows}
        for dep in order[:-1]:
            d=by_id[dep]
            if d["status"]=="planned":
                blockers.append("planned_dependency:"+dep)
            scope=d["contract"]["scope"]
            if scope=="historical" or (scope not in {"any","legacy"} and scope!=project):
                blockers.append("dependency_scope_review:"+dep)
            elif scope=="legacy":
                blockers.append("dependency_scope_review:"+dep)
        matches.append({"id":r["id"],"score":score,"reasons":reasons,
                        "blockers":blockers,"dependencyOrder":order,"capability":r})
    matches.sort(key=lambda m:(-m["score"],bool(m["blockers"]),m["id"]))
    return {"schemaVersion":2,"intent":intent,"project":project,
            "executionAuthorized":False,"matches":matches[:limit],
            "status":"matches" if matches else "no_match",
            "note":"Discovery only; review source, scope, target, explicit effects and authorization before execution."}

def validate_request(rows, capability_id, value):
    row=next((r for r in rows if r["id"]==capability_id),None)
    require(row is not None,"Unknown capability")
    c=row["contract"]
    require(c["inputKind"]=="typed_request","Input contract is not bound; inspect source")
    validate_value(c["inputSchema"],value)
    # Structural request validation does not imply that the CLI binding or write is safe.
    if row["mode"]=="staging_write" and value.get("operation")=="apply":
        require(value.get("confirmStaging") is True,"Explicit staging confirmation required in request")
        if capability_id=="terrain.build":
            require(type(value.get("expectedVersion")) is int,"Expected version required")
        if capability_id in {"terrain.paint","scene.support"}:
            require(bool(value.get("baseline")),"Reviewed baseline required")
    return {"schemaVersion":2,"id":capability_id,"valid":True,"executionAuthorized":False}

def watched(path):
    return (path.startswith(".github/workflows/") and Path(path).suffix in {".yml",".yaml"}) or (
        path.startswith("tools/") and Path(path).suffix in CODE)

def inventory(rows, paths, baseline):
    require(baseline.get("schemaVersion")==1 and isinstance(baseline.get("baselineCommit"),str)
            and re.fullmatch(r"[0-9a-f]{40}",baseline["baselineCommit"]), "Invalid historical inventory")
    strings(baseline.get("paths"), "historical inventory paths")
    require(all(watched(p) for p in baseline["paths"]), "Invalid historical path")
    old=set(baseline["paths"])
    owners={}
    for r in rows:
        for p in ([r["entry"]] if r["entry"] else [])+r["contract"]["components"]+r["contract"]["workflows"]:
            owners[p]=r["id"]
    records=[]
    for p in sorted(set(paths)):
        if not watched(p):
            continue
        owner=owners.get(p)
        state="registered" if owner else "historical_unclassified" if p in old else "unregistered_new"
        records.append({"path":p,"status":state,"owner":owner})
    return {"schemaVersion":2,"baselineCommit":baseline["baselineCommit"],"records":records,
            "counts":{s:sum(x["status"]==s for x in records) for s in ("registered","historical_unclassified","unregistered_new")}}

def tracked_paths(root=ROOT):
    return subprocess.check_output(["git","ls-files","-z"],cwd=root).decode("utf-8").split("\0")

def inventory_search(report, query, limit=25):
    q=normalize(query)
    require(q and type(limit) is int and 1<=limit<=100, "Invalid inventory query")
    words=set(q.split())
    result=[]
    for record in report["records"]:
        label=normalize(record["path"])
        overlap=words & set(label.split())
        if q in label or overlap:
            result.append((int(q in label)*100+len(overlap),record))
    result.sort(key=lambda p:(-p[0],p[1]["path"]))
    return [r for _,r in result[:limit]]

def gap_review(rows, intent, project=None):
    found=discover(rows,intent,project=project,allow_staging=True,limit=100)
    return {"schemaVersion":2,"intent":intent,"matches":found["matches"],
            "decision":"review_reuse_or_extend" if found["matches"] else "document_gap_before_creation",
            "executionAuthorized":False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--id")
    p.add_argument("--mode",choices=sorted(MODES))
    p.add_argument("--ready",action="store_true")
    p.add_argument("--v2",action="store_true")
    actions=p.add_mutually_exclusive_group()
    actions.add_argument("--discover")
    actions.add_argument("--inventory",action="store_true")
    actions.add_argument("--inventory-query")
    actions.add_argument("--guard",action="store_true")
    actions.add_argument("--gap")
    actions.add_argument("--validate-request",type=Path)
    p.add_argument("--project")
    p.add_argument("--effect",action="append",default=[])
    p.add_argument("--forbid-effect",action="append",default=[])
    p.add_argument("--allow-staging",action="store_true",help="Include staging-write candidates; never authorizes execution")
    p.add_argument("--limit",type=int,default=10)
    a=p.parse_args(argv)
    try:
        rows=load_v2()
        require(1<=a.limit<=100,"--limit must be 1..100")
        if a.inventory or a.guard or a.inventory_query:
            result=inventory(rows,tracked_paths(),read_json(ROOT/"tools/capability_inventory_baseline.json"))
            if a.inventory_query:
                result["records"]=inventory_search(result,a.inventory_query,a.limit)
                result["note"]="Historical files are leads only, not authorized commands."
            if a.guard:
                result["records"]=[x for x in result["records"] if x["status"]=="unregistered_new"]
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return int(a.guard and bool(result["counts"]["unregistered_new"]))
        if a.validate_request:
            require(bool(a.id),"--id required")
            result=validate_request(rows,a.id,read_json(a.validate_request))
        elif a.gap:
            result=gap_review(rows,a.gap,a.project)
            inv=inventory(rows,tracked_paths(),read_json(ROOT/"tools/capability_inventory_baseline.json"))
            result["historicalLeads"]=[r for r in inventory_search(inv,a.gap,25) if r["status"]=="historical_unclassified"]
        elif a.discover:
            selected=[r for r in rows if (not a.id or a.id==r["id"]) and (not a.mode or a.mode==r["mode"])]
            # Dependencies must remain available in the full graph; filter after ranking.
            result=discover(rows,a.discover,project=a.project,effects=a.effect,forbidden=a.forbid_effect,
                            allow_staging=a.allow_staging,limit=100)
            allowed={r["id"] for r in selected if not a.ready or r["status"]!="planned"}
            result["matches"]=[m for m in result["matches"] if m["id"] in allowed][:a.limit]
            result["status"]="matches" if result["matches"] else "no_match"
        else:
            selected=[r for r in rows if (not a.id or r["id"]==a.id) and
                      (not a.mode or r["mode"]==a.mode) and (not a.ready or r["status"]!="planned")]
            result={"schemaVersion":2 if a.v2 else 1,"capabilities":selected if a.v2 else legacy_projection(selected)}
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        p.exit(2,"Capability registry: "+str(exc)+"\n")

if __name__=="__main__":
    raise SystemExit(main())
