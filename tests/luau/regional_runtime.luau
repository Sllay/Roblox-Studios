local M=require("../../packages/roblox-common/src/RegionalRuntimeCore")
local n=0
local function check(ok,msg)assert(ok,msg);n+=1 end
local C={regionStuds=64,budget=64,nearRadius=1,fallSamples=8,gravity=196.2,lookaheadSeconds=1.5,graceSeconds=5,bounds={-1024,-2048,-1024,1024,1024,1024}}
local function player(id,x,y,z,vy)
    return {id=id,position={x,y,z},velocity={0,vy,0},falling=vy<0}
end
local a=M.activation(C,{player("1",-1,1,-1,0),player("2",900,-900,900,-140)},{},1)
check(a.active["-1:0:-1"]~=nil,"negative coordinate")
check(a.active["14:-15:14"]~=nil,"separated player")
check(a.active["14:-16:14"]~=nil,"fall prediction")
check(a.count<=C.budget,"budget")
local b=M.activation(C,{player("1",-1,1,-1,0)},a.active,2)
check(b.active["14:-15:14"]~=nil,"grace")
local c=M.activation(C,{},b.active,10)
check(c.count==0 and #c.left>0,"deactivate")
local tiny=table.clone(C);tiny.budget=1
local t=M.activation(tiny,{player("1",0,0,0,0),player("2",512,512,512,0)},{},1)
check(t.overBudget and t.active["0:0:0"] and t.active["8:8:8"],"mandatory regions cannot be evicted")
check(#M.activation(C,{player("1",2048,0,0,0)},{},1).outside==1,"outside envelope")
local samples={}
for i=1,12 do table.insert(samples,player(tostring(i),-960+(i-1)*128,512-(i-1)*128,0,-100)) end
local start=os.clock()
local total=0
for i=1,100 do
    local r=M.activation(C,samples,{},i)
    check(r.count<=64,"bounded activation")
    total+=r.count
    for _,s in ipairs(samples) do check(r.active[M.key(M.cell(s.position,64))]~=nil,"all players retained") end
end
local elapsed=os.clock()-start
local cfg={worldVersion="v2",defaultLayer="l1",defaultAnchor="a",leaseSeconds=120,migrations={v1={["l1:old"]={layerId="l1",anchorId="a"}}}}
local r,why=M.acquire(nil,cfg,"serverA",100)
check(r and why=="acquired" and r.revision==1,"new save")
check(M.acquire(r,cfg,"serverB",101)==nil,"concurrent lock")
local same=M.acquire(r,cfg,"serverA",101);check(same.revision==r.revision,"retry acquire")
local progress={layerId="l1",anchorId="b",deaths=1}
local saved=M.commit(r,cfg,"serverA",r.revision,"op-a",progress,110,false)
check(saved and saved.deaths==1 and saved.revision==2,"commit")
local retry=M.commit(saved,cfg,"serverA",r.revision,"op-a",progress,111,false)
check(retry and retry.revision==2,"idempotent ambiguous response")
check(M.commit(saved,cfg,"serverA",1,"op-b",progress,112,false)==nil,"stale revision")
local takeover=M.acquire(saved,cfg,"serverB",231)
check(takeover and takeover.leaseToken=="serverB","expired takeover")
check(M.commit(takeover,cfg,"serverA",2,"op-c",progress,232,false)==nil,"fencing")
local release=M.commit(takeover,cfg,"serverB",takeover.revision,"op-d",progress,232,true)
check(release and release.leaseToken=="" and release.leaseUntil==0,"release")
check(M.commit(release,cfg,"serverB",takeover.revision,"op-d",progress,233,true)~=nil,"release retry")
local migrated=M.acquire({schemaVersion=1,worldVersion="v1",layer="l1",anchor="old",deaths=7,revision=9},cfg,"serverC",300)
check(migrated and migrated.anchorId=="a" and migrated.deaths==7 and migrated.revision==10,"migration")
check(M.acquire({schemaVersion=3},cfg,"serverD",300)==nil,"future schema")
check(M.acquire({schemaVersion=1,worldVersion="unknown",layer="l1",anchor="old",deaths=7,revision=9},cfg,"serverD",300)==nil,"unknown migration")
check(M.commit(migrated,cfg,"serverC",migrated.revision,"op-e",{layerId="l1",anchorId="a",deaths=0},301,false)==nil,"no death counter rollback")
local anchors={{id="a",layerId="l1",enabled=true},{id="b",layerId="l1",enabled=true},{id="c",layerId="l2",enabled=true}}
local order=M.spawnOrder(anchors,"l1","b",0)
check(#order==2 and order[1]=="b","same layer preferred")
check(#M.spawnOrder(anchors,"l3",nil,0)==0,"no unsafe cross-layer fallback")
print("REGIONAL_RUNTIME_PASS assertions="..n.." players=12 iterations=100 activeTotal="..total.." seconds="..elapsed.." engineVerified=false")
