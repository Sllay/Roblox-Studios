"""T0-R05: deterministic, project-scoped handoff from canonical Git and local evidence."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sqlite3

import agent_gateway as gateway
import capabilities as registry
from agent_journal import Journal
from world_repository import Store

ROOT=gateway.ROOT
VERSION=1
DEFAULT_BUDGET=256*1024
MAX_BUDGET=512*1024
MAX_DOC=2*1024*1024
MAX_IDS=16
RUN=re.compile(r"^[A-Z][A-Z0-9]*-R[0-9]{2,3}$")
COMMIT=re.compile(r"^[0-9a-f]{40}$")
COMPLETE={"complete","complete_documental"}
STATUSES=COMPLETE|{"pending","in_progress","blocked","failed","verified_offline","verified_engine","verified_runtime"}
SHARED=("AGENTS.md","tools/capabilities.json","tools/project_context.py","docs/PROJECT_CONTEXT.md")
LOCAL=("AGENTS.md","GDD.md","ARCHITECTURE.md","game.manifest.json")
ADVANCED=("WORLD_STATE.json","docs/T0_BACKLOG.json","docs/ROADMAP.md","docs/DECISIONS.md","docs/CHECKPOINT_PROTOCOL.md")

def need(ok,msg):
    if not ok: raise ValueError(msg)

def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,stderr=subprocess.PIPE)

def head():
    h=git("rev-parse","HEAD").decode().strip()
    need(COMMIT.fullmatch(h),"Invalid Git HEAD")
    return h

def hash_bytes(raw):
    return hashlib.sha256(raw).hexdigest()

def path_for(project,name):
    return "games/maps/"+project+"/"+name

def source(path):
    # All paths come from static allowlists or validated RUN IDs, not arbitrary user input.
    f=gateway.scoped_file(path)
    git("ls-files","--error-unmatch","--",path)
    need(f.stat().st_size<=MAX_DOC,"Context source too large")
    raw=f.read_bytes()
    need(len(raw)<=MAX_DOC,"Context source too large")
    return {"path":path,"sha256":hash_bytes(raw),"bytes":len(raw)},raw.decode("utf-8")

def validate_state(s,b,project):
    need(s.get("schemaVersion")==1 and s.get("project")==project,"World State identity")
    need(b.get("schemaVersion")==1 and s["engineering"]["season"]==b["season"],"Backlog identity")
    e=s["engineering"]
    rows=b["runs"]
    need(type(rows) is list and 1<=len(rows)<=256,"Backlog size")
    by={}
    for row in rows:
        id=row["id"]
        need(isinstance(id,str) and RUN.fullmatch(id) and id not in by,"Invalid/duplicate RUN")
        need(row["status"] in STATUSES,"Unknown RUN status")
        deps=row["dependsOn"]
        need(type(deps) is list and all(isinstance(x,str) for x in deps) and len(deps)==len(set(deps)),"Invalid RUN dependencies")
        by[id]=row
    seen=set();active=set()
    def visit(id):
        need(id in by and id not in active,"Invalid RUN dependency graph")
        if id not in seen:
            active.add(id)
            for d in by[id]["dependsOn"]:visit(d)
            active.remove(id);seen.add(id)
    for id in by:visit(id)
    for row in rows:
        if row["status"] in COMPLETE:
            need(all(by[d]["status"] in COMPLETE for d in row["dependsOn"]),"Completed RUN has unfinished dependency")
    for field,status in (("completedDocumental","complete_documental"),("completedImplementation","complete")):
        values=e[field]
        need(type(values) is list and len(values)==len(set(values)) and set(values)=={id for id,row in by.items() if row["status"]==status},"World State/backlog completion mismatch")
    current=e["currentRun"]
    need(current in by and e["zone"]==by[current]["zone"],"Current RUN/zone mismatch")
    need(s["checkpoint"]==e["lastCheckpoint"],"Checkpoint mismatch")
    need(s["evidence"]["checkpoint"]=="docs/checkpoints/"+current+".md","Checkpoint path mismatch")
    current_row=by[current]
    waiting=[d for d in current_row["dependsOn"] if by[d]["status"] not in COMPLETE]
    ready=[r["id"] for r in rows if r["status"]=="pending" and all(by[d]["status"] in COMPLETE for d in r["dependsOn"])]
    # Do not infer permission from completion, nor skip a candidate awaiting CI.
    if s.get("status")=="engineering_candidate" or s["evidence"].get("validationStatus")=="ci_pending":
        action="validate_current_candidate"
    elif waiting or current_row["status"] in {"blocked","failed"}:
        action="resolve_blockers"
    elif current_row["status"] in COMPLETE:
        action="select_reviewed_next_run"
    else:
        action="review_current_run"
    return {"currentRun":current,"zone":e["zone"],"checkpoint":s["checkpoint"],"currentStatus":current_row["status"],
            "nextAction":e["nextAction"],"resumeMode":action,"waitingOn":waiting,"readyCandidates":ready,
            "completed":len(e["completedDocumental"])+len(e["completedImplementation"]),"total":len(rows),
            "currentAcceptance":current_row["acceptance"],"currentBlockers":current_row["blockers"],
            "globalBlockers":s["blockers"],"runtimeCertification":e["runtimeCertification"],
            "runs":[{k:r[k] for k in ("id","zone","title","status","dependsOn","maturity","blockers","evidence")} for r in rows]}

def request(project,intent=None,budget=DEFAULT_BUDGET):
    need(isinstance(project,str) and gateway.SLUG.fullmatch(project),"Invalid project slug")
    need(type(budget) is int and 32*1024<=budget<=MAX_BUDGET,"Context byte budget")
    if intent is not None:gateway.check_text(intent,"intent",1024)
    return {"project":project,"intent":intent,"budget":budget}

def safe_jobs(db,project,ids):
    need(len(ids)<=MAX_IDS and len(ids)==len(set(ids)),"Job ID budget")
    need(db is not None and Path(db).is_file(),"Journal unavailable")
    result=[]
    with Journal(db,readonly=True) as j:
        for id in sorted(ids):
            st=j.status(id,True)
            need(st["project"]==project,"Cross-project job")
            # No raw arguments, result payload, token, filesystem path or exception text.
            steps=[]
            for step in st["steps"]:
                item={k:step[k] for k in ("id","dependsOn","status","attempt","planDigest","waitingOn")}
                if step.get("receipt"):
                    item["receiptDigest"]=step["receipt"]["receiptDigest"]
                steps.append(item)
            result.append({"jobId":id,"status":st["status"],"steps":steps,"auditHead":st["auditHead"],"auditEvents":st["auditEvents"],
                           "reconciliationRequired":st["status"] in {"running","requires_reconciliation"}})
    return result

def safe_snapshots(store,project,ids):
    need(len(ids)<=MAX_IDS and len(ids)==len(set(ids)),"Snapshot ID budget")
    need(store is not None,"CAS unavailable")
    cas=Store(store,readonly=True)
    result=[]
    for id in sorted(ids):
        m=cas.get_manifest(id)
        need(m["project"]==project,"Cross-project snapshot")
        proof=cas.verify(id,history=True)
        result.append({**proof,"sourceCommit":m["sourceCommit"],"parent":m["parent"],"fileCount":len(m["files"])})
    return result

def build(project,intent=None,budget=DEFAULT_BUDGET,*,db=None,jobs=(),store=None,snapshots=()):
    req=request(project,intent,budget)
    start=head()
    sources={}
    contents={}
    observed={}
    def load(path,inline=False):
        ref,text=source(path)
        sources[path]=ref
        observed[path]=text
        if inline:contents[path]=text
        return text
    for name in SHARED:
        load(name,inline=name=="AGENTS.md")
    for name in LOCAL:
        load(path_for(project,name),inline=True)
    manifest=json.loads(contents[path_for(project,"game.manifest.json")])
    need(manifest.get("schemaVersion")==1 and manifest.get("slug")==project and manifest.get("platform")=="roblox","Manifest identity")
    root=ROOT/"games/maps"/project
    has_state=(root/"WORLD_STATE.json").exists()
    has_backlog=(root/"docs/T0_BACKLOG.json").exists()
    need(has_state==has_backlog,"Incomplete advanced context")
    engineering=None
    world=None
    if has_state:
        for name in ADVANCED:
            load(path_for(project,name),inline=name in {"docs/DECISIONS.md","docs/CHECKPOINT_PROTOCOL.md"})
        s=json.loads(observed[path_for(project,"WORLD_STATE.json")])
        b=json.loads(observed[path_for(project,"docs/T0_BACKLOG.json")])
        active_backlog=s["engineering"]["backlog"]
        if active_backlog!="docs/T0_BACKLOG.json":
            need(active_backlog=="docs/T1_BACKLOG.json" and s["engineering"]["season"]=="T1","Unknown active backlog")
            active=json.loads(load(path_for(project,active_backlog)))
            need(b["season"]=="T0" and all(r["status"] in COMPLETE for r in b["runs"]) and active.get("historicalBacklog")=="docs/T0_BACKLOG.json","Unclosed historical backlog")
            b={**active,"runs":b["runs"]+active["runs"]}
            load(path_for(project,"docs/WORLD_MANIFEST.json"))
            for key in ("macroSpec","macroPlan","macroMaterials","detailRecipes","detailPlan","waterSearch","materialFields","ecologyProfile","ecologyComposition","certificationPolicy"):
                if s["world"].get(key):load(path_for(project,s["world"][key]))
        if s["world"].get("redesign"):
            design=s["world"]["redesign"]
            need(design.get("plan")=="docs/l1/level-design-v2.json","Unknown redesign plan")
            load(path_for(project,design["plan"]))
        engineering=validate_state(s,b,project)
        current=engineering["currentRun"]
        load(path_for(project,"docs/checkpoints/"+current+".md"),inline=True)
        # Preserve exact historical receipts, not an invented recheck of GitHub.
        receipts=[]
        for row in b["runs"]:
            if row["status"] in COMPLETE:
                load(path_for(project,"docs/checkpoints/"+row["id"]+".md"))
                receipts.append({k:row[k] for k in ("id","status","maturity","evidence","blockers","verifiedCommit","mergeCommit") if k in row})
        engineering["recordedReceipts"]=receipts
        world={k:s[k] for k in ("world","deployment","assets","character")}
        world["evidence"]=s["evidence"]
    rows=registry.load_v2()
    matches=registry.discover(rows,intent,project=project,limit=8)["matches"] if intent else []
    cap_summary=[{"id":m["id"],"score":m["score"],"blockers":m["blockers"],"dependencyOrder":m["dependencyOrder"],"contractVersion":m["capability"]["contract"]["version"],"effects":m["capability"]["contract"]["effects"],"binding":m["capability"]["contract"]["binding"]} for m in matches]
    js=safe_jobs(db,project,jobs) if jobs else []
    ss=safe_snapshots(store,project,snapshots) if snapshots else []
    # Detect relevant working tree modifications instead of treating HEAD as the bytes read.
    dirty=git("status","--porcelain=v1","-z","--untracked-files=all","--","AGENTS.md","tools", "docs", "games/maps/"+project).decode("utf-8")
    need(head()==start,"Git HEAD changed during context collection")
    for path,ref in sources.items():
        need(source(path)[0]==ref,"Context source changed during collection")
    packet={"schemaVersion":VERSION,"request":req,"sourceCommit":start,
            "scope":"advanced" if has_state else "basic_only",
            "workingTreeDirty":bool(dirty),"engineering":engineering,"worldState":world,
            "manifest":manifest,"sources":[sources[k] for k in sorted(sources)],
            "documents":contents,"capabilityRegistryDigest":gateway.digest(rows),
            "capabilities":{"count":len(rows),"matches":cap_summary,"executionAuthorized":False},
            "jobs":js,"snapshots":ss,
            "evidenceAvailability":{"journal":"verified_selected" if jobs else "not_requested","cas":"verified_selected" if snapshots else "not_requested","remoteCI":"recorded_only_not_rechecked","runtime":"not_observed"},
            "remoteMutationAuthorized":False,
            "limitations":["Context does not grant execution or deployment permission.","Review referenced full documents before editing.","Git commit does not attest dirty working-tree bytes; source hashes bind observed content.","Remote CI records and historical snapshots are not current Roblox state."]}
    if not has_state:packet["limitations"].append("Project has no advanced World State/backlog; do not infer a RUN.")
    if dirty:packet["limitations"].append("Scoped checkout has local changes; review diff before reuse.")
    # No silent truncation of mandatory rules, identity, blockers, or evidence.
    packet["contextDigest"]=gateway.digest(packet)
    size=len(gateway.canonical(packet))
    need(size<=budget,f"Context exceeds budget: {size} bytes required, {budget} allowed; increase explicit byte budget")
    return packet

def verify(packet,*,db=None,store=None):
    need(type(packet) is dict and packet.get("schemaVersion")==VERSION,"Invalid context packet")
    need(len(gateway.canonical(packet))<=MAX_BUDGET,"Context packet too large")
    need(gateway.digest({k:v for k,v in packet.items() if k!="contextDigest"})==packet.get("contextDigest"),"Context digest mismatch")
    req=packet["request"]
    current=build(req["project"],req["intent"],req["budget"],db=db,jobs=[x["jobId"] for x in packet["jobs"]],store=store,snapshots=[x["snapshotId"] for x in packet["snapshots"]])
    need(gateway.canonical(current)==gateway.canonical(packet),"Stale or modified context; rebuild")
    return {"contextDigest":packet["contextDigest"],"verified":True,"project":req["project"],"sourceCommit":packet["sourceCommit"],"remoteMutationAuthorized":False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path);p.add_argument("--store",type=Path)
    sub=p.add_subparsers(dest="command",required=True)
    b=sub.add_parser("build")
    b.add_argument("--project",required=True);b.add_argument("--intent");b.add_argument("--budget",type=int,default=DEFAULT_BUDGET)
    b.add_argument("--job",action="append",default=[]);b.add_argument("--snapshot",action="append",default=[])
    v=sub.add_parser("verify");v.add_argument("packet",type=Path)
    a=p.parse_args(argv)
    try:
        if a.command=="build":
            result=build(a.project,a.intent,a.budget,db=a.db,jobs=a.job,store=a.store,snapshots=a.snapshot)
        else:
            with a.packet.open("rb") as f: raw=f.read(MAX_BUDGET+1)
            need(len(raw)<=MAX_BUDGET,"Context packet too large")
            result=verify(json.loads(raw,object_pairs_hook=gateway.unique_object),db=a.db,store=a.store)
        # Compact output matches the byte budget used to validate.
        print(gateway.canonical(result).decode("utf-8"))
        return 0
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError,sqlite3.Error,gateway.workspace.WorkspaceError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}))
        return 2

if __name__=="__main__":raise SystemExit(main())
