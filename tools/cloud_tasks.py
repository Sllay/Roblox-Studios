"""Shared Open Cloud transport; resume a known task by GET, never replay POST."""
from __future__ import annotations
import json,re,time,hashlib,os,tempfile,urllib.request,urllib.parse
from pathlib import Path
from scene_inspector import request_api
from workspace import WorkspaceError

def atomic_json(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".receipt-")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            json.dump(data,out,sort_keys=True);out.write("\n");out.flush();os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def target_prefix(universe,place):
    if not all(re.fullmatch(r"[1-9][0-9]*",str(x)) for x in (universe,place)):
        raise WorkspaceError("Invalid Universe/Place ID")
    return f"universes/{universe}/places/{place}/"

def validate_path(path,universe,place,version=None):
    prefix=target_prefix(universe,place)
    match=re.fullmatch(re.escape(prefix)+r"versions/([1-9][0-9]*)/luau-execution-sessions/[A-Za-z0-9_-]+/tasks/[A-Za-z0-9_-]+",path if isinstance(path,str) else "")
    if not match or (version is not None and int(match.group(1))!=version):
        raise WorkspaceError("Unexpected task path or version")
    return int(match.group(1))

def poll_task(path,key):
    """Retry only idempotent reads; never resubmit a task."""
    for delay in (8,16,32,None):
        try:return request_api(path,key)
        except WorkspaceError as exc:
            if "HTTP 429" not in str(exc) or delay is None:raise
            print(f"Rate-limited reading task; retry GET in {delay}s",flush=True)
            time.sleep(delay)

def _binary_uri(uri):
    # Presigned URL comes from an authenticated Roblox API result. Never log
    # its query string, send the Roblox API key to it, or follow redirects.
    if not isinstance(uri,str):raise WorkspaceError("Missing binary transfer URL")
    p=urllib.parse.urlsplit(uri)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.fragment or p.port not in (None,443):
        raise WorkspaceError("Invalid binary transfer URL")
    host=p.hostname.lower()
    if not any(host==d or host.endswith("."+d) for d in ("amazonaws.com","roblox.com","rbxcdn.com","blob.core.windows.net","storage.googleapis.com")):
        raise WorkspaceError("Unrecognized signed storage host")
    return uri

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def _binary_transfer(uri,method,*,data=None,max_bytes=8*1024*1024):
    if type(max_bytes) is not int or not 0<max_bytes<=100*1024*1024:
        raise WorkspaceError("Invalid binary transfer budget")
    uri=_binary_uri(uri)
    if data is not None and not 0<len(data)<=max_bytes:raise WorkspaceError("Binary input exceeds budget")
    req=urllib.request.Request(uri,data=data,headers={"Content-Type":"application/octet-stream"} if method=="PUT" else {},method=method)
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req,timeout=60) as response:
            if method=="PUT":return b""
            content=response.read(max_bytes+1)
            if not 0<len(content)<=max_bytes:raise WorkspaceError("Binary output exceeds budget")
            return content
    except (urllib.error.URLError,TimeoutError,OSError,ValueError):
        raise WorkspaceError("Signed binary transfer failed; inspect task journal without resubmitting") from None

def _validate_binary_input(path,universe):
    if not isinstance(path,str) or not re.fullmatch(r"universes/"+re.escape(str(universe))+r"/luau-execution-session-task-binary-inputs/[A-Za-z0-9_-]+",path):
        raise WorkspaceError("Unexpected binary input identity")
    return path

def create_binary_input(universe,key,file,*,journal,max_bytes=8*1024*1024):
    file=Path(file);journal=Path(journal)
    if not re.fullmatch(r"[1-9][0-9]*",str(universe)) or type(max_bytes) is not int or not 0<max_bytes<=100*1024*1024:
        raise WorkspaceError("Invalid binary input scope")
    with file.open("rb") as f:data=f.read(max_bytes+1)
    if not 0<len(data)<=max_bytes:raise WorkspaceError("Binary input size")
    receipt={"schemaVersion":1,"universeId":universe,"size":len(data),"sha256":hashlib.sha256(data).hexdigest(),"status":"creation_unknown","retryAllowed":False}
    journal.parent.mkdir(parents=True,exist_ok=True)
    try:
        with journal.open("x",encoding="utf-8") as out:
            json.dump(receipt,out,sort_keys=True);out.flush();os.fsync(out.fileno())
    except FileExistsError:raise WorkspaceError("Existing binary input journal; reconcile before creation") from None
    r=request_api(f"universes/{universe}/luau-execution-session-task-binary-inputs",key,payload={"size":len(data)})
    path=_validate_binary_input(r.get("path"),universe)
    receipt.update(status="upload_unknown",binaryInputPath=path);atomic_json(journal,receipt)
    _binary_transfer(r.get("uploadUri"),"PUT",data=data,max_bytes=max_bytes)
    receipt.update(status="uploaded");atomic_json(journal,receipt)
    return path

def resume_task(universe,place,key,path,*,read_version=None,binary_output=None,max_binary_bytes=8*1024*1024):
    version=validate_path(path,universe,place,read_version)
    for _ in range(45):
        task=poll_task(path,key)
        if task.get("path",path)!=path:raise WorkspaceError("Poll task identity mismatch")
        state=task.get("state")
        if state=="COMPLETE":
            if task.get("error"):raise WorkspaceError(str(task["error"]))
            results=(task.get("output") or {}).get("results")
            if not isinstance(results,list) or len(results)!=1 or not isinstance(results[0],str):
                raise WorkspaceError("Expected exactly one JSON return value")
            try:data=json.loads(results[0])
            except ValueError as exc:raise WorkspaceError("Invalid task JSON") from exc
            if not isinstance(data,dict) or data.get("universeId")!=universe or data.get("placeId")!=place:
                raise WorkspaceError("Cloud result target mismatch")
            data["loadedVersion"]=version
            if binary_output is not None:
                if data.get("attemptSucceeded") is not True or (data.get("proof") or {}).get("restored") is not True:
                    raise WorkspaceError("Refusing binary output from unsuccessful or unrestored lab")
                content=_binary_transfer(task.get("binaryOutputUri"),"GET",max_bytes=max_binary_bytes)
                if len(content)!=data.get("binaryBytes"):raise WorkspaceError("Binary output size mismatch")
                target=Path(binary_output);target.parent.mkdir(parents=True,exist_ok=True)
                with target.open("xb") as f:
                    f.write(content);f.flush();os.fsync(f.fileno())
                data["binaryOutputSha256"]=hashlib.sha256(content).hexdigest()
            return data
        if state not in ("QUEUED","PROCESSING","PENDING"):
            raise WorkspaceError(f"Cloud task failed: {task.get('error',state)}")
        time.sleep(3)
    raise WorkspaceError("Cloud task timed out; do not retry a write without verifying its outcome")

def run_task(universe,place,key,source,*,read_version=None,journal=None,binary_input=None,binary_output=None,max_binary_bytes=8*1024*1024):
    prefix=target_prefix(universe,place)
    if binary_input is not None:_validate_binary_input(binary_input,universe)
    if binary_input is not None or binary_output is not None:
        if read_version is None or journal is None:raise WorkspaceError("Binary task requires exact version and exclusive journal")
    if binary_output is not None and Path(binary_output).exists():raise WorkspaceError("Binary output already exists")
    if read_version is not None and (type(read_version) is not int or read_version<1):
        raise WorkspaceError("Invalid historical read version")
    endpoint=prefix+(f"versions/{read_version}/" if read_version is not None else "")+"luau-execution-session-tasks"
    receipt={"schemaVersion":1,"universeId":universe,"placeId":place,"sourceSha256":hashlib.sha256(source.encode()).hexdigest(),"readVersion":read_version,"status":"submission_unknown","retryAllowed":False}
    if journal is not None:
        journal=Path(journal);journal.parent.mkdir(parents=True,exist_ok=True)
        # Exclusive creation: an interrupted or finished attempt is never overwritten.
        try:
            with journal.open("x",encoding="utf-8") as out:
                json.dump(receipt,out,sort_keys=True);out.flush();os.fsync(out.fileno())
        except FileExistsError as exc:raise WorkspaceError("Existing task journal; reconcile before new submission") from exc
    payload={"script":source,"timeout":"90s"}
    if binary_input is not None:payload["binaryInput"]=binary_input
    if binary_output is not None:payload["enableBinaryOutput"]=True
    task=request_api(endpoint,key,payload=payload)
    path=task.get("path")
    validate_path(path,universe,place,read_version)
    receipt.update(status="submitted",taskPath=path)
    if journal is not None:atomic_json(journal,receipt)
    print(f"Cloud task: {path}",flush=True)
    result=resume_task(universe,place,key,path,read_version=read_version,binary_output=binary_output,max_binary_bytes=max_binary_bytes)
    receipt.update(status="task_complete",loadedVersion=result["loadedVersion"],resultSha256=hashlib.sha256(json.dumps(result,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest())
    if journal is not None:atomic_json(journal,receipt)
    return result
