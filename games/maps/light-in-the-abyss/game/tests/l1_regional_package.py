"""Build a verified progressive dry-terrain package from accepted R15 shards.
No dense voxel array, no regenerated field, no Place build or publication.
Pages are spatial 4^3 owner groups, including explicit air ownership.
"""
from __future__ import annotations
import argparse,gzip,hashlib,itertools,json,math,resource,time
from pathlib import Path
from collections import Counter,defaultdict
from l1_materialization_plan import geometry_digest,GEOMETRY,FIELD,UNIFORM_SHA,SIDE,CELLS
from l1_level_design import digest,need
from spatial_core import canonical
from terrain_compiler import decode,CODES

PAGE=4
MAX_PAGE_BYTES=2*1024*1024
def sha_file(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda:f.read(1<<20),b""):h.update(data)
    return h.hexdigest()
def write(path,obj):path.write_bytes(canonical(obj)+b"\n")
def page_key(key):return tuple(v//PAGE for v in key)
def filename(k):return "p_"+"_".join(str(v) for v in k)+".json"
def rle(data):
    parts=[]
    for v,seq in itertools.groupby(data):
        n=sum(1 for _ in seq)
        need(0<n<=CELLS,"RLE run length")
        parts.append(f"{n:04x}{v:02x}")
    return "".join(parts)
def unrle(s):
    need(isinstance(s,str) and 0<len(s)<=CELLS*6 and len(s)%6==0,"Invalid RLE width")
    out=bytearray()
    for i in range(0,len(s),6):
        n=int(s[i:i+4],16);v=int(s[i+4:i+6],16)
        need(n>0 and len(out)+n<=CELLS,"Invalid RLE run")
        out.extend(bytes([v])*n)
    need(len(out)==CELLS,"RLE length")
    return bytes(out)
def to_row(row,packet):
    raw=decode(packet)
    occ=raw[1::3]
    need(len(occ)==CELLS and not any(raw[2::3]),"Dry packet required")
    need(all(m==(CODES["Rock"] if s else 0) for m,s in zip(raw[::3],occ)),"Non-Rock solid channel")
    need(packet["payloadSha256"]==row["payloadSha256"] and packet["packetDigest"]==row["packetDigest"],"Packet identity")
    need(packet["bounds"]==[v*SIDE for v in row["key"]]+[(v+1)*SIDE for v in row["key"]],"Packet owner")
    encoded=rle(occ)
    need(unrle(encoded)==occ,"RLE roundtrip")
    return {"key":row["key"],"kind":"sampled","payloadSha256":row["payloadSha256"],"runs":encoded}
def validate_row(row):
    kind=row["kind"]
    need(type(row["key"]) is list and len(row["key"])==3 and all(type(v) is int for v in row["key"]),"Owner key")
    if kind=="sampled":
        need(set(row)=={"key","kind","payloadSha256","runs"},"Unexpected row fields")
        occ=unrle(row["runs"])
        data=bytearray(CELLS*3)
        data[0::3]=bytes(CODES["Rock"] if v else 0 for v in occ)
        data[1::3]=occ
        h=hashlib.sha256(data).hexdigest()
    else:
        need(kind in UNIFORM_SHA and set(row)=={"key","kind","payloadSha256"},"Uniform row fields")
        h=UNIFORM_SHA[kind]
    need(h==row["payloadSha256"],"Native channel digest mismatch")
    return h
def package(source,shards,out):
    start=time.monotonic()
    receipt=json.loads((source/"receipt.json").read_text())
    need(receipt["receiptDigest"]==digest({k:v for k,v in receipt.items() if k!="receiptDigest"}),"Receipt digest")
    need(receipt["fieldDigest"]==FIELD and receipt["geometryDigest"]==GEOMETRY and receipt["fullDryVoxelCoverage"] and receipt["unknownCells"]==0,"Coverage identity")
    path=source/"world-index.json.gz"
    need(sha_file(path)==receipt["regionIndexSha256"],"Index file digest")
    with gzip.open(path,"rb") as f:rows=json.load(f)
    need(digest(rows)==receipt["regionIndexDigest"] and geometry_digest(rows)==GEOMETRY,"Index geometry")
    bykey={tuple(r["key"]):r for r in rows}
    bounds=receipt["bounds"];expected=set(itertools.product(*(range(bounds[i]//SIDE,bounds[i+3]//SIDE) for i in range(3))))
    need(len(bykey)==len(rows)==114688 and set(bykey)==expected,"Owner coverage")
    out.mkdir(parents=True,exist_ok=False);pages=out/"pages";pages.mkdir()
    # One source shard at a time. Each shard spans four X owners, precisely
    # one page column, so pages are finalized before reading the next shard.
    written=set();descriptors=[];counts=Counter();max_bytes=0
    for i,desc in enumerate(receipt["shards"]):
        need(desc["artifact"]==f"coverage-{i:02d}","Shard order")
        folder=shards/desc["artifact"];report=json.loads((folder/"receipt.json").read_text())
        ix=json.loads((folder/"index.json").read_text())
        archive=folder/"sampled-packets.jsonl.gz"
        need(report["fieldDigest"]==FIELD and report["archiveVerified"] and report["shard"]==i and
             digest(ix)==report["indexDigest"]==desc["indexDigest"] and
             sha_file(archive)==report["archiveSha256"]==desc["archiveSha256"],"Shard integrity")
        need(len(ix)==desc["regions"]==7168,"Shard owners")
        pending={}
        for row in ix:
            key=tuple(row["key"])
            need(key not in written and key not in pending and row==bykey[key],"Shard owner identity")
            pending[key]=row
        grouped=defaultdict(list);seen=set()
        with gzip.open(archive,"rb") as f:
            for line in f:
                packet=json.loads(line);key=tuple(v//SIDE for v in packet["bounds"][:3])
                need(key in pending and key not in seen and pending[key]["kind"]=="sampled","Unknown/duplicate sampled packet")
                grouped[page_key(key)].append(to_row(pending[key],packet));seen.add(key)
        need(seen=={k for k,r in pending.items() if r["kind"]=="sampled"},"Missing sampled packet")
        for k,row in pending.items():
            if row["kind"]!="sampled":grouped[page_key(k)].append({x:row[x] for x in ("key","kind","payloadSha256")})
        for k,group in sorted(grouped.items()):
            group.sort(key=lambda r:r["key"])
            page={"schemaVersion":1,"pageKey":list(k),"rows":group}
            # Edge pages may have fewer owners on a future envelope.
            keys={tuple(r["key"]) for r in group}
            page_expected=set(itertools.product(*(range(max(k[j]*PAGE,bounds[j]//SIDE),min((k[j]+1)*PAGE,bounds[j+3]//SIDE)) for j in range(3))))
            need(keys==page_expected and len(keys)==len(group) and not written&keys,"Page ownership")
            file=pages/filename(k);write(file,page)
            n=file.stat().st_size;need(n<=MAX_PAGE_BYTES,"Page byte budget")
            loaded=json.loads(file.read_text());need(loaded==page,"Page serialization")
            for row in loaded["rows"]:validate_row(row);counts[row["kind"]]+=1
            written.update(keys);max_bytes=max(max_bytes,n)
            descriptors.append({"key":list(k),"file":"pages/"+file.name,"sha256":sha_file(file),"rows":len(group),"bytes":n})
        print("L1_REGIONAL_PACKAGE_SHARD",i,"owners",len(written),flush=True)
    need(written==expected and dict(counts)==receipt["counts"],"Package full coverage")
    model=source/receipt["bridgeModel"]["path"]
    need(sha_file(model)==receipt["bridgeModel"]["sha256"],"Bridge identity")
    (out/model.name).write_bytes(model.read_bytes())
    manifest={"schemaVersion":1,"worldId":receipt["worldId"],"bounds":bounds,"ownerStuds":SIDE,"pageOwnersPerAxis":PAGE,
        "fieldDigest":FIELD,"geometryDigest":GEOMETRY,"sourceReceiptDigest":receipt["receiptDigest"],
        "pages":sorted(descriptors,key=lambda d:d["key"]),"counts":dict(counts),"owners":len(written),
        "knownCells":len(written)*CELLS,"maxPageBytes":max_bytes,"bridgeModel":receipt["bridgeModel"],
        "maxCellsPerWrite":CELLS,"nativeTerrainMaterialized":False,"publicationAuthorized":False}
    write(out/"manifest.json",{**manifest,"manifestDigest":digest(manifest)})
    print("L1_REGIONAL_PACKAGE",json.dumps({k:v for k,v in manifest.items() if k!="pages"}|{"pageCount":len(descriptors),"seconds":round(time.monotonic()-start,3),"peakRssKiB":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},sort_keys=True),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("source","shards","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();package(a.source,a.shards,a.out)
