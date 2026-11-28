
"""Offline query for the last published-state inventory; no Roblox API call."""
import argparse,json
from scene_sync import ROOT,read,state_path,require
from deploy import load_all,resolve
def query_state(d, *, service=None, name=None, cls=None, roots=False, limit=50):
    """Query a supplied observed-state dictionary; caller verifies its provenance."""
    require(type(limit) is int and 1<=limit<=500,"Query limit")
    results=[]
    for key,row in d["records"].items():
        if service and row.get("service")!=service:continue
        if name and name.casefold() not in row.get("name","").casefold():continue
        if cls and row.get("class")!=cls:continue
        if roots and len(row.get("path",[]))!=1:continue
        results.append({"key":key,**row})
    return {"loadedVersion":d["loadedVersion"],"stateDigest":d["stateDigest"],"count":len(results),"results":results[:limit],"truncated":len(results)>limit}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--game",default="mapa-principal");p.add_argument("--place",default="main")
    p.add_argument("--environment",choices=["staging","production"],default="staging")
    p.add_argument("--service");p.add_argument("--name");p.add_argument("--class",dest="cls");p.add_argument("--roots",action="store_true");p.add_argument("--limit",type=int,default=50)
    a=p.parse_args();games,targets=load_all();t=resolve(games,targets,a.game,a.place,a.environment)
    d=read(state_path(t))
    result=query_state(d,service=a.service,name=a.name,cls=a.cls,roots=a.roots,limit=a.limit)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
