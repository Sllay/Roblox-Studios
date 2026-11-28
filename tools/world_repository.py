"""Immutable content-addressed evidence and offline world snapshots (T0-R04)."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import tempfile
import zipfile

import agent_gateway as gateway
from agent_journal import Journal

VERSION=1
MAX_FILE=512*1024*1024
MAX_TOTAL=2*1024*1024*1024
MAX_FILES=20000
MAX_MANIFEST=16*1024*1024
MAX_HISTORY=256
HASH=re.compile(r"^[0-9a-f]{64}$")
COMMIT=re.compile(r"^[0-9a-f]{40}$")
SEGMENT=re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$")
DEFAULT=gateway.ROOT/"dist/world-repository"
ROLES={"source","world","evidence","journal"}
DENIED={"credentials","secrets","id_rsa","id_ed25519","token.json","credentials.json","secrets.json"}
COVERAGE={"source_only","structural_only","generated_world","evidence_only","mixed_offline"}

def need(ok,msg):
    if not ok:
        raise ValueError(msg)

def hash_id(value):
    need(isinstance(value,str) and HASH.fullmatch(value),"Invalid SHA-256")
    return value

def canonical(value):
    return gateway.canonical(value)

def parse(raw):
    return json.loads(raw,object_pairs_hook=gateway.unique_object,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("Non-finite JSON")))

def safe_path(value):
    need(isinstance(value,str) and 0<len(value)<=512 and "\\" not in value,"Invalid relative path")
    parts=value.split("/")
    need(all(SEGMENT.fullmatch(p) and not p.endswith(".") and p.lower() not in DENIED
             and not p.lower().startswith(("secret.","token.","credential."))
             and not p.lower().endswith((".pem",".key",".p12",".pfx",".wal",".shm","-wal","-shm","-journal"))
             and p.lower().split(".")[0] not in {"con","prn","aux","nul",*(f"com{i}" for i in range(1,10)),*(f"lpt{i}" for i in range(1,10))}
             for p in parts),"Unsafe or sensitive path")
    return PurePosixPath(value)

def checked_root(path):
    p=Path(path).absolute()
    need(p.resolve()==p,"Symlinked root is not supported")
    return p

def scoped_file(root,name):
    rel=safe_path(name)
    p=root.joinpath(*rel.parts)
    need(p.resolve()==p and p.is_file() and not p.is_symlink(),"Missing or unsafe file: "+name)
    return p

def fsync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def stream_copy(source,out,limit=MAX_FILE):
    h=hashlib.sha256()
    size=0
    while True:
        block=source.read(1024*1024)
        if not block: break
        size+=len(block)
        need(size<=limit,"Byte budget exceeded")
        h.update(block)
        if out is not None: out.write(block)
    return h.hexdigest(),size

def file_digest(path,limit=MAX_FILE):
    with path.open("rb") as f: return stream_copy(f,None,limit)

def atomic_object(path,source,expected=None,limit=MAX_FILE):
    """Publish immutable bytes only after verification, using a same-filesystem hard link."""
    path.parent.mkdir(parents=True,exist_ok=True)
    need(path.parent.resolve()==path.parent.absolute(),"Unsafe object directory")
    fd,temp=tempfile.mkstemp(prefix=".incoming-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as out:
            got,size=stream_copy(source,out,limit)
            out.flush();os.fsync(out.fileno())
        if expected is not None: need(got==expected,"Content digest mismatch")
        try:
            os.link(temp,path)
            fsync_dir(path.parent)
        except FileExistsError:
            need(not path.is_symlink() and path.is_file() and file_digest(path,limit)==(got,size),"Existing immutable object corrupt")
        return got,size
    finally:
        os.unlink(temp)

def validate_manifest(body):
    gateway.checked_fields(body,["schemaVersion","project","sourceCommit","parent","coverage","files"])
    need(type(body["schemaVersion"]) is int and body["schemaVersion"]==VERSION,"Unsupported manifest version")
    need(isinstance(body["project"],str) and gateway.SLUG.fullmatch(body["project"]),"Invalid project")
    need(isinstance(body["sourceCommit"],str) and COMMIT.fullmatch(body["sourceCommit"]),"Source commit required")
    if body["parent"] is not None: hash_id(body["parent"])
    need(body["coverage"] in COVERAGE,"Invalid coverage")
    files=body["files"]
    need(type(files) is list and 1<=len(files)<=MAX_FILES,"File count budget")
    seen=set();total=0;names=[]
    for f in files:
        gateway.checked_fields(f,["path","role","sha256","size"])
        rel=safe_path(f["path"])
        name=str(rel).casefold()
        need(name not in seen,"Duplicate path")
        seen.add(name);names.append(f["path"])
        need(f["role"] in ROLES,"Invalid role")
        hash_id(f["sha256"])
        need(type(f["size"]) is int and 0<=f["size"]<=MAX_FILE,"Invalid file size")
        total+=f["size"]
        need(total<=MAX_TOTAL,"Snapshot byte budget")
    for name in seen:
        parts=name.split("/")
        need(not any("/".join(parts[:i]) in seen for i in range(1,len(parts))),"File/directory path conflict")
    need(names==sorted(names),"Noncanonical file order")
    if body["coverage"]=="generated_world":
        need(any(f["role"]=="world" for f in files),"Generated world requires world files")
    if body["coverage"] in {"source_only","structural_only","evidence_only"}:
        roles={"source_only":{"source"},"structural_only":{"evidence"},"evidence_only":{"evidence","journal"}}[body["coverage"]]
        need(all(f["role"] in roles for f in files),"Coverage/role mismatch")
    need(len(canonical(body))<=MAX_MANIFEST,"Manifest byte budget")
    return body

class Store:
    def __init__(self,path,*,readonly=False):
        self.root=checked_root(path)
        self.readonly=readonly
        if not readonly:
            self.root.mkdir(parents=True,exist_ok=True)
        for name in ("objects","manifests","tmp"):
            p=self.root/name
            if not readonly:
                p.mkdir(exist_ok=True)
            need(p.is_dir() and p.resolve()==p,"Missing or symlinked store directory")

    def object_path(self,id):
        hash_id(id)
        return self.root/"objects"/id[:2]/id[2:]

    def manifest_path(self,id):
        return self.root/"manifests"/(hash_id(id)+".json")

    def put(self,path):
        need(not self.readonly,"Read-only store")
        # Spool once to derive address, then verify the immutable object at publish.
        fd,temp=tempfile.mkstemp(dir=self.root/"tmp")
        try:
            with os.fdopen(fd,"wb") as out, path.open("rb") as src:
                h,size=stream_copy(src,out)
                out.flush();os.fsync(out.fileno())
            with open(temp,"rb") as src: atomic_object(self.object_path(h),src,h)
            return h,size
        finally: os.unlink(temp)

    def get_manifest(self,id):
        p=self.manifest_path(id)
        need(p.is_file() and not p.is_symlink() and p.stat().st_size<=MAX_MANIFEST,"Missing or unsafe manifest")
        raw=p.read_bytes()
        need(hashlib.sha256(raw).hexdigest()==id,"Manifest digest mismatch")
        body=validate_manifest(parse(raw))
        need(canonical(body)==raw,"Noncanonical manifest")
        return body

    def lineage(self,id):
        history=[];seen=set();project=None
        while id is not None:
            need(id not in seen and len(history)<MAX_HISTORY,"History cycle or depth limit")
            seen.add(id)
            m=self.get_manifest(id)
            if project is None: project=m["project"]
            need(m["project"]==project,"Cross-project parent")
            history.append((id,m));id=m["parent"]
        return history

    def verify(self,id,history=False):
        rows=self.lineage(id)
        objects={}
        for _,m in (rows if history else rows[:1]):
            for f in m["files"]:
                old=objects.setdefault(f["sha256"],f["size"])
                need(old==f["size"],"Inconsistent object size")
        for h,size in objects.items():
            p=self.object_path(h)
            need(p.resolve()==p and p.is_file() and file_digest(p)==(h,size),"Missing or corrupt object: "+h)
        return {"snapshotId":id,"project":rows[0][1]["project"],"coverage":rows[0][1]["coverage"],"historyDepth":len(rows),"verifiedObjects":len(objects),"verifiedBytes":sum(objects.values()),"remoteMutationAuthorized":False}

    def snapshot(self,source,request):
        need(not self.readonly,"Read-only store")
        gateway.checked_fields(request,["schemaVersion","project","sourceCommit","parent","coverage","files"])
        root=checked_root(source)
        need(root.is_dir() and not self.root.is_relative_to(root),"Source must be separate from store")
        need(type(request["files"]) is list and 1<=len(request["files"])<=MAX_FILES,"File count budget")
        project=request["project"]
        if request["parent"] is not None:
            self.verify(request["parent"],history=True)
            need(self.get_manifest(request["parent"])["project"]==project,"Cross-project parent")
        files=[]
        total=0
        for f in request["files"]:
            gateway.checked_fields(f,["path","role"])
            p=scoped_file(root,f["path"])
            need(not p.name.lower().endswith((".db",".sqlite",".sqlite3")),"Use journal backup for SQLite")
            before=p.stat()
            need(before.st_size<=MAX_FILE and total+before.st_size<=MAX_TOTAL,"Snapshot byte budget")
            h,size=self.put(p)
            after=p.stat()
            need((before.st_ino,before.st_size,before.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns) and before.st_size==size,"Source changed during snapshot")
            total+=size
            files.append({"path":f["path"],"role":f["role"],"sha256":h,"size":size})
        body=validate_manifest({**request,"files":sorted(files,key=lambda f:f["path"])})
        return self._publish(body)

    def _publish(self,body):
        need(not self.readonly,"Read-only store")
        import io
        raw=canonical(validate_manifest(body))
        id=hashlib.sha256(raw).hexdigest()
        # Verify all referenced objects before publishing the manifest.
        for f in body["files"]:
            p=self.object_path(f["sha256"])
            need(p.resolve()==p and p.is_file() and file_digest(p)==(f["sha256"],f["size"]),"Missing or corrupt object")
        atomic_object(self.manifest_path(id),io.BytesIO(raw),id,MAX_MANIFEST)
        return self.verify(id,history=True)

    def diff(self,before,after):
        self.verify(before);self.verify(after)
        a,b=self.get_manifest(before),self.get_manifest(after)
        need(a["project"]==b["project"],"Cross-project diff")
        x={f["path"]:f for f in a["files"]};y={f["path"]:f for f in b["files"]}
        return {"before":before,"after":after,"added":sorted(y.keys()-x.keys()),"removed":sorted(x.keys()-y.keys()),"changed":sorted(k for k in x.keys()&y.keys() if x[k]!=y[k]),"unchanged":sum(x[k]==y[k] for k in x.keys()&y.keys())}

    def restore(self,id,destination):
        need(not self.readonly,"Read-only store")
        proof=self.verify(id,history=True)
        dest=checked_root(destination)
        need(not dest.exists() and not dest.is_symlink(),"Restore destination must not exist")
        need(not dest.is_relative_to(self.root) and not self.root.is_relative_to(dest),"Restore must be isolated from CAS")
        need(not dest.is_relative_to(gateway.ROOT/"games"),"Cannot restore into active game")
        dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=Path(tempfile.mkdtemp(prefix=".restore-",dir=dest.parent))
        try:
            for f in self.get_manifest(id)["files"]:
                p=tmp.joinpath(*safe_path(f["path"]).parts)
                p.parent.mkdir(parents=True,exist_ok=True)
                with self.object_path(f["sha256"]).open("rb") as src,p.open("xb") as out:
                    got,size=stream_copy(src,out)
                    out.flush();os.fsync(out.fileno())
                need((got,size)==(f["sha256"],f["size"]) and file_digest(p)==(got,size),"Restore verification failed")
            # A cooperative exclusive reservation prevents concurrent restores to this destination.
            lock=dest.parent/("."+dest.name+".restore-lock")
            fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            os.close(fd)
            try:
                need(not dest.exists() and not dest.is_symlink(),"Destination appeared during restore")
                os.rename(tmp,dest)
                fsync_dir(dest.parent)
            finally: lock.unlink()
            return {**proof,"restoredFiles":len(self.get_manifest(id)["files"]),"destination":str(dest),"engineRestored":False}
        finally:
            if tmp.exists(): shutil.rmtree(tmp)

    def export(self,id,destination):
        need(not self.readonly,"Read-only store")
        proof=self.verify(id,history=True)
        dest=checked_root(destination)
        need(not dest.exists() and not dest.is_relative_to(self.root),"Bundle destination must be new and outside store")
        dest.parent.mkdir(parents=True,exist_ok=True)
        rows=self.lineage(id)
        objects={f["sha256"]:f["size"] for _,m in rows for f in m["files"]}
        need(len(objects)<=MAX_FILES and sum(objects.values())<=MAX_TOTAL,"Bundle history byte budget")
        fd,temp=tempfile.mkstemp(dir=dest.parent)
        os.close(fd)
        try:
            with zipfile.ZipFile(temp,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
                z.writestr("bundle.json",canonical({"schemaVersion":1,"head":id}))
                for mid,_ in sorted(rows): z.write(self.manifest_path(mid),"manifests/"+mid+".json")
                for h in sorted(objects): z.write(self.object_path(h),"objects/"+h)
            with open(temp,"rb") as f: os.fsync(f.fileno())
            os.link(temp,dest);fsync_dir(dest.parent)
            h,size=file_digest(dest,MAX_TOTAL+MAX_HISTORY*MAX_MANIFEST+1024*1024*16)
            return {**proof,"bundleSha256":h,"bundleBytes":size}
        finally: os.unlink(temp)

    def import_bundle(self,path,expected_head,expected_bundle=None):
        need(not self.readonly,"Read-only store")
        hash_id(expected_head)
        path=checked_root(path)
        if expected_bundle is not None:
            need(file_digest(path,MAX_TOTAL+MAX_HISTORY*MAX_MANIFEST+1024*1024*16)[0]==hash_id(expected_bundle),"Bundle digest mismatch")
        with zipfile.ZipFile(path) as z:
            entries=z.infolist()
            need(len(entries)<=MAX_FILES+MAX_HISTORY+1,"Bundle entry budget")
            index={}
            for e in entries:
                need(e.filename not in index and not e.is_dir() and e.compress_type==zipfile.ZIP_STORED and not (e.flag_bits&1),"Unsupported bundle entry")
                need(stat.S_IFMT(e.external_attr>>16) in (0,stat.S_IFREG),"Nonregular bundle entry")
                need(e.filename=="bundle.json" or re.fullmatch(r"manifests/[0-9a-f]{64}\.json|objects/[0-9a-f]{64}",e.filename),"Unexpected bundle path")
                index[e.filename]=e
            need("bundle.json" in index and index["bundle.json"].file_size<=1024,"Missing bundle header")
            header=parse(z.read("bundle.json"))
            need(header=={"schemaVersion":1,"head":expected_head},"Bundle head mismatch")
            rows=[];seen=set();objects={};id=expected_head;project=None
            while id is not None:
                need(id not in seen and len(rows)<MAX_HISTORY,"Bundle history cycle or depth")
                seen.add(id);name="manifests/"+id+".json"
                need(name in index and index[name].file_size<=MAX_MANIFEST,"Missing manifest")
                raw=z.read(name)
                need(hashlib.sha256(raw).hexdigest()==id,"Bundle manifest digest mismatch")
                m=validate_manifest(parse(raw))
                need(canonical(m)==raw,"Noncanonical manifest")
                if project is None: project=m["project"]
                need(m["project"]==project,"Cross-project history")
                for f in m["files"]:
                    need(objects.setdefault(f["sha256"],f["size"])==f["size"],"Inconsistent object size")
                rows.append((id,m));id=m["parent"]
            need(len(objects)<=MAX_FILES and sum(objects.values())<=MAX_TOTAL,"Bundle byte budget")
            need(set(index)=={"bundle.json"}|{"manifests/"+mid+".json" for mid,_ in rows}|{"objects/"+h for h in objects},"Unexpected or missing bundle entries")
            for h,size in objects.items():
                name="objects/"+h
                need(index[name].file_size==size,"Bundle object size mismatch")
                with z.open(name) as src: atomic_object(self.object_path(h),src,h)
            # Parents first, head last. Failed imports never publish a new head.
            for mid,m in reversed(rows): self._publish(m)
        return self.verify(expected_head,history=True)

    def backup_journal(self,db,project,source_commit,parent=None):
        need(not self.readonly,"Read-only store")
        """Backup SQLite via its native online API, never copy live WAL files."""
        db=checked_root(db)
        need(db.is_file(),"Missing journal DB")
        fd,tmp=tempfile.mkstemp(dir=self.root/"tmp",suffix=".sqlite3")
        os.close(fd)
        try:
            src=sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=10)
            dst=sqlite3.connect(tmp)
            try: src.backup(dst)
            finally: dst.close();src.close()
            with Journal(tmp) as j:
                need(j.db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","Journal integrity check failed")
                need(not j.db.execute("PRAGMA foreign_key_check").fetchone(),"Journal foreign key violation")
                ids=j.db.execute("SELECT id,project FROM jobs ORDER BY id").fetchall()
                need(bool(ids) and all(r["project"]==project for r in ids),"Journal must contain only selected project")
                for r in ids: j.status(r["id"],True)
            # Close WAL before reading the consistent copy.
            h,size=self.put(Path(tmp))
            if parent is not None:
                self.verify(parent,history=True)
                need(self.get_manifest(parent)["project"]==project,"Cross-project parent")
            return self._publish({"schemaVersion":1,"project":project,"sourceCommit":source_commit,"parent":parent,"coverage":"evidence_only","files":[{"path":"journal/jobs.sqlite3","role":"journal","sha256":h,"size":size}]})
        finally:
            for suffix in ("","-wal","-shm"):
                p=Path(tmp+suffix)
                if p.exists(): p.unlink()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,default=DEFAULT)
    sub=p.add_subparsers(dest="command",required=True)
    s=sub.add_parser("snapshot");s.add_argument("source",type=Path);s.add_argument("request",type=Path)
    v=sub.add_parser("verify");v.add_argument("snapshot");v.add_argument("--history",action="store_true")
    d=sub.add_parser("diff");d.add_argument("before");d.add_argument("after")
    for name in ("restore","export"):
        a=sub.add_parser(name);a.add_argument("snapshot");a.add_argument("destination",type=Path)
    i=sub.add_parser("import");i.add_argument("bundle",type=Path);i.add_argument("--head",required=True);i.add_argument("--bundle-sha256")
    b=sub.add_parser("backup-journal");b.add_argument("db",type=Path);b.add_argument("--project",required=True);b.add_argument("--source-commit",required=True);b.add_argument("--parent")
    a=p.parse_args(argv)
    try:
        store=Store(a.store)
        if a.command=="snapshot":
            with a.request.open("rb") as f: raw=f.read(MAX_MANIFEST+1)
            need(len(raw)<=MAX_MANIFEST,"Request budget")
            result=store.snapshot(a.source,parse(raw))
        elif a.command=="verify": result=store.verify(a.snapshot,a.history)
        elif a.command=="diff": result=store.diff(a.before,a.after)
        elif a.command=="restore": result=store.restore(a.snapshot,a.destination)
        elif a.command=="export": result=store.export(a.snapshot,a.destination)
        elif a.command=="import": result=store.import_bundle(a.bundle,a.head,a.bundle_sha256)
        else: result=store.backup_journal(a.db,a.project,a.source_commit,a.parent)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (ValueError,OSError,KeyError,TypeError,sqlite3.Error,zipfile.BadZipFile) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"remoteMutationAuthorized":False}))
        return 2

if __name__=="__main__":
    raise SystemExit(main())
