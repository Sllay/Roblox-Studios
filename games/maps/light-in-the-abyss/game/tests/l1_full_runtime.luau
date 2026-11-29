-- Full L1 dry geography candidate. Studio or exact staging target only.
-- No persistent terrain writes; no Terrain:Clear, no RC01 preview barriers.
local RunService=game:GetService("RunService")
local Http=game:GetService("HttpService")
local Terrain=workspace.Terrain
local Data=script.Parent:WaitForChild("L1GeometryData")
local Geometry={}
local N=32
local channels={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local function region(origin)
    local p=Vector3.new(origin[1],origin[2],origin[3])
    return Region3.new(p,p+Vector3.new(128,128,128))
end
local function reader(runs)
    local pos,left,value=1,0,0
    return function()
        if left==0 then
            assert(pos+5<=#runs,"Truncated channel RLE")
            left=assert(tonumber(string.sub(runs,pos,pos+3),16))
            value=assert(tonumber(string.sub(runs,pos+4,pos+5),16))
            assert(left>0 and value>=0 and value<=255,"Invalid channel RLE")
            pos+=6
        end
        left-=1
        return value
    end,function() assert(left==0 and pos==#runs+1,"Channel RLE length mismatch") end
end
local function decode(runs,materialRuns,liquidRuns,palette)
    local nextMaterial,finishMaterial,nextLiquid,finishLiquid
    if materialRuns then nextMaterial,finishMaterial=reader(materialRuns) end
    if liquidRuns then nextLiquid,finishLiquid=reader(liquidRuns) end
    local materials,solid,liquid={},{},{}
    local pos,left,value=1,0,0
    for x=1,N do
        materials[x]={};solid[x]={};liquid[x]={}
        for y=1,N do
            materials[x][y]={};solid[x][y]={};liquid[x][y]={}
            for z=1,N do
                if left==0 then
                    assert(pos+5<=#runs,"Truncated RLE")
                    left=assert(tonumber(string.sub(runs,pos,pos+3),16))
                    value=assert(tonumber(string.sub(runs,pos+4,pos+5),16))
                    assert(left>0 and value>=0 and value<=255,"Invalid RLE")
                    pos+=6
                end
                local code=if nextMaterial then nextMaterial() else (if value==0 then 0 else 1)
                local water=if nextLiquid then nextLiquid() else 0
                assert((code==0)==(value==0) and (value==0 or water==0),"Invalid environment channels")
                local mat=if palette then Enum.Material[palette[code+1]] else (if code==0 then Enum.Material.Air else Enum.Material.Rock)
                assert(mat,"Unknown material")
                materials[x][y][z]=mat
                solid[x][y][z]=value/255;liquid[x][y][z]=water/255
                left-=1
            end
        end
    end
    assert(left==0 and pos==#runs+1,"RLE length mismatch")
    if finishMaterial then finishMaterial() end
    if finishLiquid then finishLiquid() end
    return {SolidMaterial=materials,SolidOccupancy=solid,LiquidOccupancy=liquid}
end
function Geometry.start()
    assert(RunService:IsServer() and (RunService:IsStudio() or (tostring(game.GameId)=="10769712427" and tostring(game.PlaceId)=="85688010648427")),"L1 candidate staging only")
    assert(workspace:GetAttribute("L1GeometryReady")==nil,"Already initialized")
    local meta=Http:JSONDecode(require(Data:WaitForChild("Manifest")))
    assert(meta.schemaVersion==1 and meta.tileStuds==128 and meta.groups>0 and meta.tiles>0,"Manifest")
    local seen={};local rows={}
    for i=0,meta.groups-1 do
        local group=Http:JSONDecode(require(Data:WaitForChild(string.format("Tile%04d",i))))
        for _,row in ipairs(group) do
            local o=row.origin
            for a=1,3 do assert(o[a]%128==0 and o[a]>=meta.bounds[a] and o[a]+128<=meta.bounds[a+3],"Tile outside world") end
            local key=table.concat(o,",");assert(not seen[key],"Duplicate tile");seen[key]=true
            assert(row.kind=="solid" or (row.kind=="mixed" and type(row.runs)=="string"),"Tile kind")
            assert(not row.materialRuns or (row.kind=="mixed" and type(row.materialRuns)=="string" and meta.palette),"Material payload")
            assert(not row.liquidRuns or (row.kind=="mixed" and type(row.liquidRuns)=="string"),"Liquid payload")
            table.insert(rows,row)
        end
    end
    assert(#rows==meta.tiles,"Tile count")
    -- Candidate is built with empty native Terrain. Check every write region for
    -- preexisting occupancy before touching it. No retry after partial failure;
    -- this is ephemeral server generation, not persisted mutation.
    for i,row in ipairs(rows) do
        local old=Terrain:ReadVoxelChannels(region(row.origin),4,channels)
        for x=1,N do for y=1,N do for z=1,N do
            assert(old.SolidOccupancy[x][y][z]==0 and old.LiquidOccupancy[x][y][z]==0 and old.SolidMaterial[x][y][z]==Enum.Material.Air,"Nonempty candidate terrain")
        end end end
        if i%4==0 then task.wait() end
    end
    for i,row in ipairs(rows) do
        local o=row.origin
        if row.kind=="solid" then
            Terrain:FillBlock(CFrame.new(o[1]+64,o[2]+64,o[3]+64),Vector3.new(128,128,128),Enum.Material.Rock)
        else
            Terrain:WriteVoxelChannels(region(o),4,decode(row.runs,row.materialRuns,row.liquidRuns,meta.palette))
        end
        if i%4==0 then task.wait() end
    end
    local start=workspace:WaitForChild("StartArea")
    local p=Vector3.new(meta.spawn[1],meta.spawn[2],meta.spawn[3])
    start.Floor.Position=p+Vector3.new(0,-.5,0);start.Floor.Transparency=1;start.Floor.CanCollide=false;start.Floor.CanQuery=false
    start.Spawn.Position=p+Vector3.new(0,.5,0);start.Spawn.Transparency=1
    local decal=start.Spawn:FindFirstChildWhichIsA("Decal");if decal then decal.Transparency=1 end
    workspace:SetAttribute("L1GeometryReady",true)
    print("L1_FULL_GEOGRAPHY_SESSION_READY tiles="..#rows)
end
return Geometry
