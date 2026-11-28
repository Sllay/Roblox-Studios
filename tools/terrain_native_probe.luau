-- Explicit isolated session only. No SavePlaceAsync, Terrain:Clear or publish.
local H = game:GetService("HttpService")
local cfg = H:JSONDecode(__RS_VOXEL_CONFIG__)
local T = workspace.Terrain
assert(tostring(game.GameId)==cfg.universeId and tostring(game.PlaceId)==cfg.placeId,"Wrong target")
assert(cfg.mode=="read" or cfg.mode=="roundtrip","Mode")
local b=cfg.bounds
local lo,hi=Vector3.new(b[1],b[2],b[3]),Vector3.new(b[4],b[5],b[6])
local size=(hi-lo)/4
assert(size.X>0 and size.Y>0 and size.Z>0 and size.X*size.Y*size.Z<=4096,"Budget")
for _,v in ipairs(b) do assert(v%4==0,"Alignment") end
local pad=Vector3.new(4,4,4)
local region=Region3.new(lo,hi)
local halo=Region3.new(lo-pad,hi+pad)
local channels={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local function read(r)
    return T:ReadVoxelChannels(r,4,channels)
end
local function q(v)
    return math.clamp(math.floor(v*255+.5),0,255)
end
local function rows(data,n)
    local result={}
    for x=1,n.X do for y=1,n.Y do for z=1,n.Z do
        table.insert(result,{data.SolidMaterial[x][y][z].Name,q(data.SolidOccupancy[x][y][z]),q(data.LiquidOccupancy[x][y][z])})
    end end end
    return result
end
local function equal(a,b)
    if #a~=#b then return false end
    for i,v in ipairs(a) do
        for j=1,3 do if v[j]~=b[i][j] then return false end end
    end
    return true
end
local function outer(data)
    local n=size+Vector3.new(2,2,2)
    local out={}
    for x=1,n.X do for y=1,n.Y do for z=1,n.Z do
        if x==1 or x==n.X or y==1 or y==n.Y or z==1 or z==n.Z then
            table.insert(out,{data.SolidMaterial[x][y][z].Name,q(data.SolidOccupancy[x][y][z]),q(data.LiquidOccupancy[x][y][z])})
        end
    end end end
    return out
end
local function output(r)
    r.schemaVersion=1
    r.universeId=cfg.universeId;r.placeId=cfg.placeId;r.bounds=b
    r.mode=cfg.mode;r.saved=false;r.published=false
    return H:JSONEncode(r)
end
local before=read(region)
local prior=rows(before,size)
if cfg.mode=="read" then
    return output({rows=prior,noSessionWrites=true})
end
-- Entire lab and one-voxel halo must be pristine before any session write.
local oldHalo=read(halo)
local haloSize=size+Vector3.new(2,2,2)
local oldAll=rows(oldHalo,haloSize)
for _,v in ipairs(oldAll) do
    assert(v[1]=="Air" and v[2]==0 and v[3]==0,"Nonempty lab or halo")
end
assert(#cfg.rows==#prior,"Input size")
local desired={SolidMaterial={},SolidOccupancy={},LiquidOccupancy={}}
local index=0
for x=1,size.X do
    for _,name in ipairs(channels) do desired[name][x]={} end
    for y=1,size.Y do
        for _,name in ipairs(channels) do desired[name][x][y]={} end
        for z=1,size.Z do
            index+=1
            local v=cfg.rows[index]
            local m=Enum.Material[v[1]]
            assert(m and m~=Enum.Material.Water and v[2]>=0 and v[2]<=255 and v[3]>=0 and v[3]<=255,"Invalid voxel")
            assert((v[2]==0)==(m==Enum.Material.Air) and (v[2]<255 or v[3]==0),"Channel invariant")
            desired.SolidMaterial[x][y][z]=m
            desired.SolidOccupancy[x][y][z]=v[2]/255
            desired.LiquidOccupancy[x][y][z]=v[3]/255
        end
    end
end
local started=os.clock()
local observed=nil
local haloUnchanged=false
local writeSeconds=0
local ok,err=pcall(function()
    T:WriteVoxelChannels(region,4,desired)
    writeSeconds=os.clock()-started
    observed=rows(read(region),size)
    haloUnchanged=equal(outer(oldHalo),outer(read(halo)))
end)
-- Restore only core, not halo. Never hide a halo mismatch by writing outside the patch.
local restored,restoreErr=pcall(function()
    T:WriteVoxelChannels(region,4,{SolidMaterial=before.SolidMaterial,SolidOccupancy=before.SolidOccupancy,LiquidOccupancy=before.LiquidOccupancy})
    assert(equal(oldAll,rows(read(halo),haloSize)),"Restore/halo mismatch")
end)
return output({rows=observed or {},noSessionWrites=false,attemptSucceeded=ok,
    haloUnchanged=haloUnchanged,restored=restored,writeSeconds=writeSeconds,
    diagnostic=if ok then nil else tostring(err):sub(1,200),
    restoreDiagnostic=if restored then nil else tostring(restoreErr):sub(1,200)})
