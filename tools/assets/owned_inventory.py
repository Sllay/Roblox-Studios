"""Bounded public-inventory coverage probe, not an account-wide Creator Store entitlement API."""
from __future__ import annotations
import argparse
import json
import re
import urllib.error
import urllib.parse
import urllib.request

TYPES={"model":10,"audio":3,"mesh":4,"decal":13,"animation":24}
ID=re.compile(r"^[1-9][0-9]{0,19}$")
HOST="https://inventory.roblox.com"
MAX_RESPONSE=2*1024*1024

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def ident(value):
    if type(value) is int:value=str(value)
    if not isinstance(value,str) or not ID.fullmatch(value):raise ValueError("Invalid positive decimal identifier")
    return value

def fetch_page(user,kind,cursor):
    params={"limit":100,"sortOrder":"Asc"}
    if cursor:params["cursor"]=cursor
    url=HOST+"/v2/users/"+ident(user)+"/inventory/"+str(TYPES[kind])+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers={"Accept":"application/json","User-Agent":"Roblox-Studios/InventoryCoverage"})
    # No cookies, auth secrets, redirects, purchase or permission mutations.
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=20) as r:
        raw=r.read(MAX_RESPONSE+1)
    if len(raw)>MAX_RESPONSE:raise ValueError("Inventory response limit")
    return json.loads(raw)

def probe(user,kinds,max_pages=5,*,fetch=fetch_page):
    user=ident(user)
    if not isinstance(kinds,(list,tuple)) or not kinds or len(set(kinds))!=len(kinds) or any(k not in TYPES for k in kinds):raise ValueError("Invalid types")
    if type(max_pages) is not int or not 1<=max_pages<=20:raise ValueError("Invalid page budget")
    reports=[];stop=False
    for kind in kinds:
        rows={};cursor=None;seen=set();pages=0;status="page_budget";invalid=0
        if stop:
            reports.append({"type":kind,"status":"not_attempted_after_rate_limit","pages":0,"items":[],"invalidRows":0,"completePagination":False})
            continue
        for _ in range(max_pages):
            try:
                data=fetch(user,kind,cursor)
                if type(data) is not dict or type(data.get("data")) is not list or "nextPageCursor" not in data:raise ValueError("Unexpected inventory schema")
                pages+=1
                for item in data["data"]:
                    try:
                        id=ident(item["assetId"])
                        name=item.get("assetName",item.get("name",""))
                        if not isinstance(name,str):raise ValueError("Invalid name")
                        rows[id]={"assetId":id,"name":name[:160],"type":kind,"observation":"public_inventory_listed","rightsVerified":False}
                    except (ValueError,TypeError,KeyError,AttributeError):invalid+=1
                cursor=data["nextPageCursor"]
                if cursor is None or cursor=="":
                    status="pagination_complete" if not invalid else "malformed_rows";break
                if not isinstance(cursor,str) or len(cursor)>2048 or cursor in seen:
                    status="invalid_or_repeated_cursor";break
                seen.add(cursor)
            except urllib.error.HTTPError as exc:
                status={401:"access_denied",403:"private_or_access_denied",429:"rate_limited",404:"endpoint_or_user_unavailable"}.get(exc.code,"http_"+str(exc.code))
                if exc.code==429:stop=True
                break
            except (OSError,ValueError,TypeError,KeyError):
                status="request_or_schema_failed";break
        reports.append({"type":kind,"status":status,"pages":pages,"items":[rows[k] for k in sorted(rows)],"invalidRows":invalid,"completePagination":status=="pagination_complete"})
    return {"schemaVersion":1,"method":"legacy_public_inventory_by_asset_type","requestedTypes":list(kinds),
        "coverage":reports,"completeAccountInventory":False,"creatorStoreEntitlementsVerified":False,
        "importAuthorized":False,"note":"Pagination is only for this visible endpoint and type. Private, group-owned, uploaded or acquired Creator Store assets may be absent. No inference of ownership from absence."}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--user-id",required=True);p.add_argument("--type",action="append",choices=sorted(TYPES),required=True)
    p.add_argument("--max-pages",type=int,default=5);a=p.parse_args(argv)
    try:
        report=probe(a.user_id,a.type,a.max_pages)
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return 0 if all(x["completePagination"] for x in report["coverage"]) else 3
    except (ValueError,OSError) as exc:
        print(json.dumps({"status":"failed","error":str(exc),"importAuthorized":False}));return 2

if __name__=="__main__":raise SystemExit(main())
