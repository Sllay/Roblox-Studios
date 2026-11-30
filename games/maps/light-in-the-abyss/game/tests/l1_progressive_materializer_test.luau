local Materializer=require("./l1_progressive_materializer")
local sha=string.rep("a",64)
local bounds={0,0,0,384,128,128}
local function row(x,kind,runs)
    return {key={x,0,0},kind=kind,payloadSha256=sha,runs=runs}
end
local page={schemaVersion=1,pageKey={0,0,0},rows={row(0,"solid"),row(1,"sampled","0001807ffe000001ff"),row(2,"air")}}
local function channels(value)
    local ch={SolidMaterial={},SolidOccupancy={},LiquidOccupancy={}}
    for x=1,32 do
        for _,name in ipairs({"SolidMaterial","SolidOccupancy","LiquidOccupancy"}) do ch[name][x]={} end
        for y=1,32 do
            ch.SolidMaterial[x][y]=table.create(32,if value==0 then "Air" else "Rock")
            ch.SolidOccupancy[x][y]=table.create(32,value/255)
            ch.LiquidOccupancy[x][y]=table.create(32,0)
        end
    end
    return ch
end
local function copy(ch)
    local result={}
    for name,rows in pairs(ch) do
        result[name]={}
        for x,ys in ipairs(rows) do
            result[name][x]={}
            for y,zs in ipairs(ys) do result[name][x][y]=table.clone(zs) end
        end
    end
    return result
end
local function lab(failOn,nonempty)
    local cells={}
    if nonempty then cells[2]=channels(255) end
    local empty=channels(0)
    local calls=0
    local firstBuffer=nil
    local adapter={}
    function adapter.read(k) return cells[k[1]] or empty end
    function adapter.write(k,ch)
        calls+=1
        if firstBuffer then assert(ch==firstBuffer,"Write buffer not reused") else firstBuffer=ch end
        cells[k[1]]=copy(ch)
        if calls==failOn then error("Injected failure after mutation") end
    end
    function adapter.yieldBudget() end
    return Materializer.new(adapter,bounds,"Air","Rock"),cells,function() return calls end
end
local m,c,n=lab()
local r=m.apply(page)
assert(r.ok and r.owners==3 and r.writes==2 and n()==2)
assert(c[0].SolidOccupancy[1][1][1]==1 and c[1].SolidOccupancy[1][1][1]==128/255 and c[1].SolidOccupancy[32][32][32]==1 and c[2]==nil)
assert(not pcall(m.apply,page),"Duplicate accepted")
local fail,fc,fn=lab(2)
local bad=fail.apply(page)
assert(not bad.ok and bad.restored and bad.writesAttempted==2 and fn()==4)
for x=0,1 do assert(fc[x].SolidOccupancy[1][1][1]==0 and fc[x].SolidMaterial[32][32][32]=="Air") end
assert(not pcall(fail.apply,page),"Failed session replay allowed")
local occupied,oc,on=lab(nil,true)
local blocked=occupied.apply(page)
assert(not blocked.ok and blocked.writesAttempted==0 and on()==0 and oc[2].SolidOccupancy[1][1][1]==1)
local invalid,_,inCalls=lab()
local missing={schemaVersion=1,pageKey={0,0,0},rows={page.rows[1],page.rows[2]}}
assert(not pcall(invalid.apply,missing) and inCalls()==0)
local dupe={schemaVersion=1,pageKey={0,0,0},rows={page.rows[1],page.rows[1],page.rows[3]}}
assert(not pcall(invalid.apply,dupe) and inCalls()==0)
local truncated={schemaVersion=1,pageKey={0,0,0},rows={page.rows[1],row(1,"sampled","0001ff"),page.rows[3]}}
assert(not pcall(invalid.apply,truncated) and inCalls()==0)
print("L1_PROGRESSIVE_MATERIALIZER_PASS buffer_reuse exact_readback partial_rollback nonempty_air duplicate missing invalid_rle")
