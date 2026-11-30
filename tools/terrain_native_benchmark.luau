-- Version-pinned disposable lab only. No persistent writes.
local H=game:GetService("HttpService")
local S=game:GetService("Stats")
local T=workspace.Terrain
local cfg=H:JSONDecode(__RS_BENCHMARK_CONFIG__)
assert(tostring(game.GameId)==cfg.universeId and tostring(game.PlaceId)==cfg.placeId,"Wrong target")
assert(cfg.mode=="split" or cfg.mode=="grouped" or cfg.mode=="mixed","Mode")
local n=if cfg.mode=="mixed" then 32 else 64
local origin=Vector3.new(8192,8192,8192)
local pad=Vector3.new(4,4,4)
local hi=origin+Vector3.one*(n*4)
local halo=Region3.new(origin-pad,hi+pad)
local core=Region3.new(origin,hi)
local names={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local function read(r)
    return T:ReadVoxelChannels(r,4,names)
end
local function q(v)
    return math.clamp(math.floor(v*255+.5),0,255)
end
local function memory()
    local result={luaHeapKiB=gcinfo()}
    local ok,total=pcall(function() return S:GetTotalMemoryUsageMb() end)
    if ok and type(total)=="number" and total>0 then result.totalMb=total end
    local enabled,tracking=pcall(function() return S.MemoryTrackingEnabled end)
    result.trackingEnabled=enabled and tracking==true
    if result.trackingEnabled then
        local success,value=pcall(function() return S:GetMemoryUsageMbForTag(Enum.DeveloperMemoryTag.TerrainVoxels) end)
        if success and type(value)=="number" and value>=0 then result.terrainVoxelsMb=value end
    end
    return result
end
local function air(data,x,y,z)
    return data.SolidMaterial[x][y][z]==Enum.Material.Air and q(data.SolidOccupancy[x][y][z])==0 and q(data.LiquidOccupancy[x][y][z])==0
end
local function preflight()
    local d=read(halo)
    for x=1,n+2 do for y=1,n+2 do for z=1,n+2 do
        assert(air(d,x,y,z),"Nonempty lab or halo")
    end end end
end
local expected=nil
if cfg.mode=="mixed" then
    assert(type(cfg.runs)=="string" and #cfg.runs%6==0,"Mixed RLE")
    expected=buffer.create(n^3)
    local pos=0
    for i=1,#cfg.runs,6 do
        local count=assert(tonumber(string.sub(cfg.runs,i,i+3),16))
        local value=assert(tonumber(string.sub(cfg.runs,i+4,i+5),16))
        assert(count>0 and pos+count<=n^3,"RLE bounds")
        buffer.fill(expected,pos,value,count)
        pos+=count
    end
    assert(pos==n^3,"RLE size")
end
local function expectedAt(x,y,z)
    if expected then return buffer.readu8(expected,((x-1)*n+(y-1))*n+z-1) end
    return 255
end
local function build(side,clear)
    local d={SolidMaterial={},SolidOccupancy={},LiquidOccupancy={}}
    for x=1,side do
        for _,name in ipairs(names) do d[name][x]={} end
        for y=1,side do
            for _,name in ipairs(names) do d[name][x][y]={} end
            for z=1,side do
                local value=if clear then 0 else expectedAt(x,y,z)
                d.SolidMaterial[x][y][z]=if value==0 then Enum.Material.Air else Enum.Material.Rock
                d.SolidOccupancy[x][y][z]=value/255
                d.LiquidOccupancy[x][y][z]=0
            end
        end
    end
    return d
end
local side=if cfg.mode=="split" then 32 else n
local function writeTiles(data)
    local times={}
    for x=0,n-1,side do for y=0,n-1,side do for z=0,n-1,side do
        local lo=origin+Vector3.new(x,y,z)*4
        local r=Region3.new(lo,lo+Vector3.one*(side*4))
        local t=os.clock()
        T:WriteVoxelChannels(r,4,data)
        table.insert(times,os.clock()-t)
    end end end
    return times
end
local function verify()
    local d=read(halo)
    local bad,haloBad,materialBad,liquidBad,maxError=0,0,0,0,0
    for x=1,n+2 do for y=1,n+2 do for z=1,n+2 do
        if x==1 or y==1 or z==1 or x==n+2 or y==n+2 or z==n+2 then
            if not air(d,x,y,z) then haloBad+=1 end
        else
            local v=expectedAt(x-1,y-1,z-1)
            local e=math.abs(q(d.SolidOccupancy[x][y][z])-v)
            maxError=math.max(maxError,e)
            if e>2 then bad+=1 end
            local m=if v==0 then Enum.Material.Air else Enum.Material.Rock
            if d.SolidMaterial[x][y][z]~=m then materialBad+=1 end
            if q(d.LiquidOccupancy[x][y][z])~=0 then liquidBad+=1 end
        end
    end end end
    return {solidBad=bad,haloBad=haloBad,materialBad=materialBad,liquidBad=liquidBad,maxSolidError=maxError}
end
local t=os.clock()
preflight()
local preflightSeconds=os.clock()-t
local measurements={before=memory()}
local timings={}
local checks=nil
local writeCalls={}
local attempted=false
local ok,err=pcall(function()
    local start=os.clock()
    local desired=build(side,false)
    timings.prepare=os.clock()-start
    measurements.prepared=memory()
    attempted=true
    start=os.clock()
    writeCalls=writeTiles(desired)
    timings.write=os.clock()-start
    measurements.written=memory()
    desired=nil
    start=os.clock()
    checks=verify()
    timings.readback=os.clock()-start
    measurements.readback=memory()
end)
-- Always restore after any attempted write, including partial failure.
-- Only core is restored; an altered halo is never hidden by writing it.
local restored,restoreErr=pcall(function()
    local start=os.clock()
    if attempted then writeTiles(build(side,true)) end
    preflight()
    timings.restoreAndVerify=os.clock()-start
    measurements.restored=memory()
end)
return H:JSONEncode({
    schemaVersion=1,universeId=cfg.universeId,placeId=cfg.placeId,mode=cfg.mode,
    sourcePayloadSha256=cfg.sourcePayloadSha256,cellCount=n^3,haloCellCount=(n+2)^3-n^3,
    labOrigin={8192,8192,8192},preflightEmpty=true,preflightSeconds=preflightSeconds,
    attemptSucceeded=ok,attempted=attempted,restored=restored,checks=checks,
    writeCalls=writeCalls,timings=timings,measurements=measurements,
    saved=false,published=false,clientVerified=false,
    diagnostic=if ok then nil else tostring(err):sub(1,300),
    restoreDiagnostic=if restored then nil else tostring(restoreErr):sub(1,300)
})
