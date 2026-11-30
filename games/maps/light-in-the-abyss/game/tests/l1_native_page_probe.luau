-- Composed with the reviewed progressive materializer. Disposable v3 session only.
local Materializer=(function()
-- __RS_MATERIALIZER__
end)()
local H=game:GetService("HttpService")
local S=game:GetService("Stats")
local T=workspace.Terrain
local cfg=H:JSONDecode(__RS_PAGE_CONFIG__)
assert(tostring(game.GameId)==cfg.universeId and tostring(game.PlaceId)==cfg.placeId,"Wrong target")
assert(#cfg.pages==2 and cfg.pages[1].pageKey[2]+1==cfg.pages[2].pageKey[2],"Page topology")
local A,B=cfg.pages[1],cfg.pages[2]
assert(#A.rows==64 and #B.rows==64,"Full page scope")
local air,rock=Enum.Material.Air,Enum.Material.Rock
local names={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local offset=Vector3.new(88,72,64)*128
local labLo=Vector3.new(8192,8192,8192)
local labHi=labLo+Vector3.new(512,1024,512)
local function region(k)
    local lo=Vector3.new(k[1],k[2],k[3])*128+offset
    local hi=lo+Vector3.one*128
    assert(lo.X>=labLo.X and lo.Y>=labLo.Y and lo.Z>=labLo.Z and hi.X<=labHi.X and hi.Y<=labHi.Y and hi.Z<=labHi.Z,"Lab bounds")
    return Region3.new(lo,hi)
end
local function read(k)
    return T:ReadVoxelChannels(region(k),4,names)
end
local touched={}
local calls=0
local injected=false
local injectAt=nil
local startBudget=os.clock()
local function yieldBudget()
    if os.clock()-startBudget>=.008 then task.wait();startBudget=os.clock() end
end
local adapter={read=read,yieldBudget=yieldBudget}
function adapter.write(k,ch)
    touched[table.concat(k,",")]=k
    calls+=1
    T:WriteVoxelChannels(region(k),4,ch)
    if calls==injectAt then
        injected=true
        injectAt=nil
        error("CONTROLLED_FAILURE_AFTER_NATIVE_WRITE")
    end
end
local function memory()
    local m={luaHeapKiB=gcinfo()}
    local ok,v=pcall(function()return S:GetTotalMemoryUsageMb()end)
    if ok and type(v)=="number" and v>0 then m.totalMb=v end
    local success,tag=pcall(function()return S:GetMemoryUsageMbForTag(Enum.DeveloperMemoryTag.TerrainVoxels)end)
    if success and type(tag)=="number" and tag>=0 then m.terrainVoxelsMb=tag end
    return m
end
local function emptyBox(lo,hi)
    local size=(hi-lo)/4
    local d=T:ReadVoxelChannels(Region3.new(lo,hi),4,names)
    for x=1,size.X do for y=1,size.Y do for z=1,size.Z do
        assert(d.SolidMaterial[x][y][z]==air and math.floor(d.SolidOccupancy[x][y][z]*255+.5)==0 and math.floor(d.LiquidOccupancy[x][y][z]*255+.5)==0,"External halo changed or occupied")
    end end end
    yieldBudget()
    return size.X*size.Y*size.Z
end
local function externalHalo()
    -- Six faces, including edges/corners, tiled into bounded native reads.
    local count=0
    local low={labLo.X-4,labLo.Y-4,labLo.Z-4}
    local high={labHi.X+4,labHi.Y+4,labHi.Z+4}
    for axis=1,3 do
        local b=axis%3+1
        local c=b%3+1
        for _,side in ipairs({-1,1}) do
            for u=low[b],high[b]-4,128 do
                for v=low[c],high[c]-4,128 do
                    local l,h=table.clone(low),table.clone(high)
                    l[axis]=if side<0 then low[axis] else high[axis]-4
                    h[axis]=l[axis]+4
                    l[b]=u;h[b]=math.min(u+128,high[b])
                    l[c]=v;h[c]=math.min(v+128,high[c])
                    count+=emptyBox(Vector3.new(table.unpack(l)),Vector3.new(table.unpack(h)))
                end
            end
        end
    end
    return count
end
local function verify(page,empty)
    return Materializer.verifyPage(adapter,page,cfg.bounds,air,rock,empty)
end
-- Verify both pages and outside halo BEFORE the first mutation.
local pre=os.clock()
assert(verify(A,true)==64 and verify(B,true)==64,"Nonempty initial pages")
local haloSamples=externalHalo()
local metrics={preflightSeconds=os.clock()-pre}
local measurements={before=memory()}
local proof={firstPage=false,secondRollback=false,firstPreserved=false,bothPages=false,replayRejected=false,haloUnchanged=false}
local ok,err=pcall(function()
    local writer=Materializer.new(adapter,cfg.bounds,air,rock)
    local t=os.clock()
    local a=writer.apply(A)
    assert(a.ok and a.owners==64 and a.writes==64,"First page result")
    metrics.firstPageSeconds=os.clock()-t
    proof.firstPage=true;measurements.firstPage=memory()
    injectAt=calls+2
    t=os.clock()
    local b=writer.apply(B)
    assert(injected and not b.ok and b.restored and b.writesAttempted==2,"Injected page rollback failed")
    metrics.failedPageSeconds=os.clock()-t
    proof.secondRollback=true
    assert(not pcall(writer.apply,B),"Failed writer replay was accepted")
    proof.replayRejected=true
    assert(verify(A,false)==64 and verify(B,true)==64,"Failure affected neighboring page")
    proof.firstPreserved=true
    -- A NEW lab writer after a fully reconciled intentional failure only.
    local resumed=Materializer.new(adapter,cfg.bounds,air,rock)
    t=os.clock()
    local b2=resumed.apply(B)
    assert(b2.ok and b2.owners==64 and b2.writes==9,"Second page result")
    metrics.secondPageSeconds=os.clock()-t
    assert(verify(A,false)==64 and verify(B,false)==64,"Cross-page readback")
    proof.bothPages=true
    assert(externalHalo()==haloSamples,"Halo coverage changed")
    proof.haloUnchanged=true;measurements.bothPages=memory()
end)
injectAt=nil
local restored,restoreErr=pcall(function()
    local t=os.clock()
    local clear={SolidMaterial={},SolidOccupancy={},LiquidOccupancy={}}
    for x=1,32 do
        for _,name in ipairs(names) do clear[name][x]={} end
        for y=1,32 do
            clear.SolidMaterial[x][y]=table.create(32,air)
            clear.SolidOccupancy[x][y]=table.create(32,0)
            clear.LiquidOccupancy[x][y]=table.create(32,0)
        end
    end
    -- Only touched owners; never write the halo or use Terrain:Clear().
    for _,k in pairs(touched) do adapter.write(k,clear);yieldBudget() end
    assert(verify(A,true)==64 and verify(B,true)==64,"Cleanup readback")
    assert(externalHalo()==haloSamples,"Cleanup halo")
    metrics.cleanupSeconds=os.clock()-t
    measurements.restored=memory()
end)
local count=0
for _ in pairs(touched) do count+=1 end
return H:JSONEncode({schemaVersion=1,universeId=cfg.universeId,placeId=cfg.placeId,manifestDigest=cfg.manifestDigest,
    pageHashes=cfg.pageHashes,owners=128,knownCells=4194304,haloSamples=haloSamples,
    labBounds={8192,8192,8192,8704,9216,8704},proof=proof,
    attemptSucceeded=ok,restored=restored,touchedOwners=count,writeCalls=calls,
    timings=metrics,measurements=measurements,saved=false,published=false,clientVerified=false,
    diagnostic=if ok then nil else tostring(err):sub(1,300),
    restoreDiagnostic=if restored then nil else tostring(restoreErr):sub(1,300)})
