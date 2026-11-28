"""Persistent DAG execution for the reviewed read-only Agent Gateway (T0-R03)."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
import agent_gateway as gateway

VERSION=1
MAX_STEPS=32
MAX_JOB=8*1024*1024
MAX_ATTEMPTS=3
STEP=re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
HASH=re.compile(r"^[0-9a-f]{64}$")
FINAL={"observed","blocked","failed"}
DEFAULT_DB=gateway.ROOT/"dist/agent-journal/jobs.sqlite3"

def need(ok,msg):
    if not ok:
        raise ValueError(msg)

def dump(value):
    return gateway.canonical(value).decode("utf-8")

def read(value):
    return json.loads(value,object_pairs_hook=gateway.unique_object)

def check_id(value):
    need(isinstance(value,str) and HASH.fullmatch(value),"Invalid job digest")

def validate_spec(raw):
    gateway.checked_fields(raw,["schemaVersion","project","steps"])
    need(type(raw["schemaVersion"]) is int and raw["schemaVersion"]==VERSION,"Unsupported job version")
    gateway.project_games(raw["project"])
    steps=raw["steps"]
    need(type(steps) is list and 1<=len(steps)<=MAX_STEPS,"Invalid step count")
    need(len(gateway.canonical(raw))<=MAX_JOB,"Job size limit")
    ids=set()
    plans=set()
    normalized=[]
    for s in steps:
        gateway.checked_fields(s,["id","dependsOn","plan"])
        i=s["id"]
        need(isinstance(i,str) and STEP.fullmatch(i) and i not in ids,"Duplicate or invalid step")
        ids.add(i)
        deps=s["dependsOn"]
        need(type(deps) is list and all(isinstance(d,str) and STEP.fullmatch(d) for d in deps) and len(deps)==len(set(deps)),"Invalid dependencies")
        p=s["plan"]
        need(type(p) is dict and isinstance(p.get("request"),dict),"Missing typed plan")
        req=p["request"]
        need(req.get("project")==raw["project"],"Cross-project job")
        need(req.get("capabilityId") in gateway.ADAPTERS and not req.get("effects"),"Only reviewed read-only adapters")
        need(p.get("remoteMutationAuthorized") is False,"Remote mutation forbidden")
        check_id(p.get("planDigest"))
        need(gateway.digest({k:v for k,v in p.items() if k!="planDigest"})==p["planDigest"],"Plan digest mismatch")
        need(p["planDigest"] not in plans,"Duplicate plan in job")
        plans.add(p["planDigest"])
        normalized.append({"id":i,"dependsOn":sorted(deps),"plan":p})
    graph={s["id"]:s["dependsOn"] for s in normalized}
    seen=set()
    active=set()
    def visit(i):
        need(i in graph,"Unknown dependency")
        need(i not in active,"Dependency cycle")
        if i not in seen:
            active.add(i)
            for d in graph[i]:
                visit(d)
            active.remove(i)
            seen.add(i)
    for i in sorted(graph):
        visit(i)
    return {"schemaVersion":VERSION,"project":raw["project"],"steps":sorted(normalized,key=lambda s:s["id"])}

DDL="""
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, project TEXT NOT NULL, spec TEXT NOT NULL,
    created_ns INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
    job TEXT NOT NULL REFERENCES jobs(id), id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','running','reconcile_required','observed','blocked','failed')),
    attempt INTEGER NOT NULL DEFAULT 0, token TEXT, receipt TEXT, diagnostic TEXT,
    PRIMARY KEY(job,id)
);
CREATE TABLE IF NOT EXISTS project_locks (
    project TEXT PRIMARY KEY, job TEXT NOT NULL, step TEXT NOT NULL, token TEXT NOT NULL,
    FOREIGN KEY(job,step) REFERENCES steps(job,id)
);
CREATE TABLE IF NOT EXISTS events (
    job TEXT NOT NULL REFERENCES jobs(id), seq INTEGER NOT NULL, body TEXT NOT NULL,
    digest TEXT NOT NULL, PRIMARY KEY(job,seq)
);
"""

class Journal:
    def __init__(self,path,*,readonly=False):
        self.path=Path(path)
        self.readonly=readonly
        if readonly:
            need(self.path.is_file(),"Missing journal")
            self.db=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True,timeout=10,isolation_level=None)
        else:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            self.db=sqlite3.connect(self.path,timeout=10,isolation_level=None)
        self.db.row_factory=sqlite3.Row
        try:
            self.db.execute("PRAGMA foreign_keys=ON")
            self.db.execute("PRAGMA busy_timeout=10000")
            if readonly:
                self.db.execute("PRAGMA query_only=ON")
                need(self.db.execute("PRAGMA user_version").fetchone()[0]==VERSION,"Unsupported journal schema")
                return
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=FULL")
            # No implicit-commit executescript inside an active transaction.
            with self.tx():
                version=self.db.execute("PRAGMA user_version").fetchone()[0]
                need(version in (0,VERSION),"Unsupported journal schema")
                if version==0:
                    for statement in DDL.split(";"):
                        if statement.strip():
                            self.db.execute(statement)
                    self.db.execute("PRAGMA user_version=1")
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*exc):
        self.db.close()

    @contextmanager
    def tx(self,write=True):
        need(not (write and self.readonly),"Read-only journal")
        self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    def _job(self,id):
        check_id(id)
        row=self.db.execute("SELECT * FROM jobs WHERE id=?",(id,)).fetchone()
        need(row is not None,"Unknown job")
        spec=read(row["spec"])
        need(gateway.digest(spec)==id and spec["project"]==row["project"],"Job integrity mismatch")
        return row,spec

    def _steps(self,id):
        return {r["id"]:dict(r) for r in self.db.execute("SELECT * FROM steps WHERE job=? ORDER BY id",(id,))}

    def _event(self,id,kind,detail):
        prev=self.db.execute("SELECT seq,digest FROM events WHERE job=? ORDER BY seq DESC LIMIT 1",(id,)).fetchone()
        seq=prev["seq"]+1 if prev else 1
        body={"jobId":id,"seq":seq,"previous":prev["digest"] if prev else None,"kind":kind,"detail":detail,"timeNs":time.time_ns()}
        self.db.execute("INSERT INTO events VALUES(?,?,?,?)",(id,seq,dump(body),gateway.digest(body)))

    def _verify_receipt(self,receipt,plan):
        need(type(receipt) is dict and receipt.get("status") in {"observed","blocked"},"Invalid gateway receipt")
        need(receipt.get("remoteMutationAuthorized") is False and receipt.get("planDigest")==plan["planDigest"] and receipt.get("capabilityId")==plan["request"]["capabilityId"],"Receipt identity mismatch")
        need(gateway.digest({k:v for k,v in receipt.items() if k!="receiptDigest"})==receipt.get("receiptDigest"),"Receipt digest mismatch")

    def _verify(self,id,spec,steps):
        need(set(steps)=={s["id"] for s in spec["steps"]},"Step inventory mismatch")
        prev=None
        seq=0
        for row in self.db.execute("SELECT * FROM events WHERE job=? ORDER BY seq",(id,)):
            seq+=1
            body=read(row["body"])
            need(row["seq"]==seq and body.get("seq")==seq and body.get("jobId")==id and body.get("previous")==prev and gateway.digest(body)==row["digest"],"Audit chain mismatch")
            prev=row["digest"]
        need(seq>0,"Missing audit chain")
        for s in spec["steps"]:
            state=steps[s["id"]]
            if state["status"] in {"observed","blocked"}:
                need(state["receipt"] is not None,"Missing terminal receipt")
                r=read(state["receipt"])
                self._verify_receipt(r,s["plan"])
                need(r["status"]==state["status"],"Receipt status mismatch")
            else:
                need(state["receipt"] is None,"Unexpected receipt")
            if state["status"] in {"running","reconcile_required"}:
                lock=self.db.execute("SELECT * FROM project_locks WHERE project=?",(spec["project"],)).fetchone()
                need(lock is not None and (lock["job"],lock["step"],lock["token"])==(id,s["id"],state["token"]),"Missing fenced project lock")
        return seq,prev

    def submit(self,raw):
        spec=validate_spec(raw)
        id=gateway.digest(spec)
        # A completed identical job can be retrieved even after its source changes.
        # New jobs must verify every pinned plan against current sources.
        with self.tx():
            existing=self.db.execute("SELECT id FROM jobs WHERE id=?",(id,)).fetchone()
            if existing:
                row,stored=self._job(id)
                self._verify(id,stored,self._steps(id))
                return {"jobId":id,"reused":True}
        for s in spec["steps"]:
            p=s["plan"]
            need(gateway.canonical(gateway.plan_request(p["request"]))==gateway.canonical(p),"Stale or modified submitted plan")
        with self.tx():
            if self.db.execute("SELECT id FROM jobs WHERE id=?",(id,)).fetchone():
                row,stored=self._job(id)
                self._verify(id,stored,self._steps(id))
                return {"jobId":id,"reused":True}
            self.db.execute("INSERT INTO jobs VALUES(?,?,?,?)",(id,spec["project"],dump(spec),time.time_ns()))
            for s in spec["steps"]:
                self.db.execute("INSERT INTO steps(job,id,status) VALUES(?,?,'pending')",(id,s["id"]))
            self._event(id,"submitted",{"specDigest":id,"steps":len(spec["steps"])})
        return {"jobId":id,"reused":False}

    def status(self,id,include_receipts=False):
        with self.tx(False):
            _,spec=self._job(id)
            states=self._steps(id)
            count,head=self._verify(id,spec,states)
            lock=self.db.execute("SELECT * FROM project_locks WHERE project=?",(spec["project"],)).fetchone()
            items=[]
            for s in spec["steps"]:
                state=states[s["id"]]
                item={"id":s["id"],"dependsOn":s["dependsOn"],"status":state["status"],"attempt":state["attempt"],"attemptToken":state["token"],"diagnostic":state["diagnostic"],"planDigest":s["plan"]["planDigest"],"waitingOn":[d for d in s["dependsOn"] if states[d]["status"]!="observed"]}
                if include_receipts and state["receipt"]:
                    item["receipt"]=read(state["receipt"])
                items.append(item)
            statuses={s["status"] for s in items}
            if "reconcile_required" in statuses or "running" in statuses:
                status="requires_reconciliation" if "reconcile_required" in statuses else "running"
            elif statuses=={"observed"}:
                status="complete"
            elif any(s["status"]=="pending" and not s["waitingOn"] for s in items):
                status="waiting_for_lock" if lock else "pending"
            else:
                status="blocked"
            return {"schemaVersion":VERSION,"jobId":id,"project":spec["project"],"status":status,"steps":items,"auditEvents":count,"auditHead":head,"projectLock":dict(lock) if lock else None,"remoteMutationAuthorized":False}

    def claim(self,id):
        with self.tx():
            _,spec=self._job(id)
            states=self._steps(id)
            self._verify(id,spec,states)
            if self.db.execute("SELECT 1 FROM project_locks WHERE project=?",(spec["project"],)).fetchone():
                return None
            for s in spec["steps"]:
                row=states[s["id"]]
                if row["status"]!="pending" or any(states[d]["status"]!="observed" for d in s["dependsOn"]):
                    continue
                need(row["attempt"]<MAX_ATTEMPTS,"Attempt limit")
                token=uuid.uuid4().hex
                self.db.execute("UPDATE steps SET status='running',attempt=attempt+1,token=?,diagnostic=NULL WHERE job=? AND id=?",(token,id,s["id"]))
                self.db.execute("INSERT INTO project_locks VALUES(?,?,?,?)",(spec["project"],id,s["id"],token))
                self._event(id,"claimed",{"step":s["id"],"token":token,"attempt":row["attempt"]+1,"planDigest":s["plan"]["planDigest"]})
                return {"jobId":id,"step":s["id"],"token":token,"plan":s["plan"]}
            return None

    def _owned(self,claim):
        _,spec=self._job(claim["jobId"])
        states=self._steps(claim["jobId"])
        self._verify(claim["jobId"],spec,states)
        state=states.get(claim["step"])
        need(state is not None and state["status"] in {"running","reconcile_required"} and state["token"]==claim["token"],"Stale attempt fence")
        lock=self.db.execute("SELECT * FROM project_locks WHERE project=?",(spec["project"],)).fetchone()
        need(lock is not None and (lock["job"],lock["step"],lock["token"])==(claim["jobId"],claim["step"],claim["token"]),"Lock ownership mismatch")
        step=next(s for s in spec["steps"] if s["id"]==claim["step"])
        return spec,state,step

    def finish(self,claim,receipt):
        with self.tx():
            spec,state,step=self._owned(claim)
            need(state["status"]=="running","Attempt requires reconciliation")
            self._verify_receipt(receipt,step["plan"])
            self.db.execute("UPDATE steps SET status=?,receipt=?,token=NULL WHERE job=? AND id=?",(receipt["status"],dump(receipt),claim["jobId"],claim["step"]))
            self.db.execute("DELETE FROM project_locks WHERE project=? AND token=?",(spec["project"],claim["token"]))
            self._event(claim["jobId"],"finished",{"step":claim["step"],"token":claim["token"],"status":receipt["status"],"receiptDigest":receipt["receiptDigest"]})

    def interrupted(self,claim,error_type):
        with self.tx():
            _,state,_=self._owned(claim)
            need(state["status"]=="running","Attempt not running")
            need(isinstance(error_type,str) and re.fullmatch(r"[A-Za-z0-9_]{1,80}",error_type),"Invalid diagnostic type")
            self.db.execute("UPDATE steps SET status='reconcile_required',diagnostic=? WHERE job=? AND id=?",(error_type,claim["jobId"],claim["step"]))
            # Keep lock; neither exception nor timeout proves no effects.
            self._event(claim["jobId"],"interrupted",{"step":claim["step"],"token":claim["token"],"errorType":error_type})

    def recover(self,id,step,token,*,confirm_stopped=False):
        need(confirm_stopped is True,"Confirm previous worker stopped")
        claim={"jobId":id,"step":step,"token":token}
        # Fence is checked twice, before and after independent validation.
        with self.tx(False):
            spec,state,s=self._owned(claim)
            p=s["plan"]
        allowed=False
        diagnostic="readonly_plan_stale_or_unavailable"
        try:
            req=p["request"]
            allowed=(req["capabilityId"] in gateway.ADAPTERS and not req.get("effects")
                and p.get("remoteMutationAuthorized") is False
                and gateway.canonical(gateway.plan_request(req))==gateway.canonical(p))
        except (ValueError,OSError,KeyError,TypeError,gateway.workspace.WorkspaceError):
            pass
        with self.tx():
            spec,state,s=self._owned(claim)
            if allowed and state["attempt"]<MAX_ATTEMPTS:
                status="pending"
                diagnostic="readonly_retry_after_reconciliation"
            else:
                status="failed"
                if allowed:
                    diagnostic="attempt_limit"
            self.db.execute("UPDATE steps SET status=?,token=NULL,diagnostic=? WHERE job=? AND id=?",(status,diagnostic,id,step))
            self.db.execute("DELETE FROM project_locks WHERE project=? AND token=?",(spec["project"],token))
            self._event(id,"reconciled",{"step":step,"token":token,"status":status,"diagnostic":diagnostic,"remoteReplay":False})
        return self.status(id)

    def run(self,id):
        while True:
            claim=self.claim(id)
            if claim is None:
                return self.status(id)
            try:
                receipt=gateway.execute_plan(claim["plan"])
                self.finish(claim,receipt)
            except Exception as exc:
                # Do not persist API text, credentials, traceback or arbitrary exception message.
                self.interrupted(claim,type(exc).__name__)
                return self.status(id)

    def events(self,id):
        with self.tx(False):
            _,spec=self._job(id)
            self._verify(id,spec,self._steps(id))
            return [{"event":read(r["body"]),"digest":r["digest"]} for r in self.db.execute("SELECT * FROM events WHERE job=? ORDER BY seq",(id,))]

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path,default=DEFAULT_DB)
    sub=p.add_subparsers(dest="command",required=True)
    submit=sub.add_parser("submit")
    submit.add_argument("file",type=Path)
    for name in ("status","run","events"):
        a=sub.add_parser(name)
        a.add_argument("job")
        if name=="status":
            a.add_argument("--receipts",action="store_true")
    rec=sub.add_parser("recover")
    rec.add_argument("job")
    rec.add_argument("step")
    rec.add_argument("token")
    rec.add_argument("--confirm-stopped",action="store_true")
    a=p.parse_args(argv)
    try:
        with Journal(a.db) as j:
            if a.command=="submit":
                with a.file.open("rb") as f:
                    raw=f.read(MAX_JOB+1)
                need(len(raw)<=MAX_JOB,"Job size limit")
                result=j.submit(read(raw))
            elif a.command=="run":
                result=j.run(a.job)
            elif a.command=="status":
                result=j.status(a.job,a.receipts)
            elif a.command=="events":
                result={"events":j.events(a.job)}
            else:
                result=j.recover(a.job,a.step,a.token,confirm_stopped=a.confirm_stopped)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 3 if result.get("status") in {"blocked","requires_reconciliation","waiting_for_lock","running"} else 0
    except (ValueError,OSError,KeyError,TypeError,sqlite3.Error,gateway.workspace.WorkspaceError) as exc:
        print(json.dumps({"status":"failed","error":type(exc).__name__,"remoteMutationAuthorized":False}))
        return 2

if __name__=="__main__":
    raise SystemExit(main())
