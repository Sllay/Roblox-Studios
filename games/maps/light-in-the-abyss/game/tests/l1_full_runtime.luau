-- Full L1 dry geography candidate. Studio or exact staging target only.
-- No persistent terrain writes; no Terrain:Clear, no RC01 preview barriers.
local RunService=game:GetService("RunService")
local Http=game:GetService("HttpService")
local Terrain=workspace.Terrain
local Data=script.Parent:WaitForChild("L1GeometryData")
local Geometry={}
local N=32
local channels={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
-- Time-slice CPU work rather than assuming every batch of four tiles costs
-- the same. Engine calls themselves are synchronous and cannot be preempted.
local budgetStart=os.clock()
local function yieldBudget()
    if os.clock()-budgetStart>=.008 then
        task.wait()
        budgetStart=os.clock()
    end
end
local function elapsed(start)return math.floor((os.clock()-start)*1000+.5)end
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
-- Presentation only: the verified liquid channel remains authoritative.
-- Each fall is a non-colliding, texture-independent vertical beam in a
-- verified clear column, with a bounded mist emitter at the lower endpoint.
local function presentWaterfalls(rows)
    assert(#rows<=64,"Waterfall presentation budget")
    assert(not workspace:FindFirstChild("L1Waterfalls"),"Duplicate waterfall group")
    local group=Instance.new("Folder")
    group.Name="L1Waterfalls"
    for _,row in ipairs(rows) do
        local upper=Vector3.new(table.unpack(row.top))
        local lower=Vector3.new(table.unpack(row.bottom))
        assert(upper.X==lower.X and upper.Z==lower.Z and upper.Y>lower.Y,"Waterfall geometry")
        assert(row.width>0 and row.width<=4 and math.abs(upper.Y-lower.Y-row.dropStuds)<0.01,"Waterfall size")
        local anchor=Instance.new("Part")
        anchor.Name=row.id
        anchor.Size=Vector3.new(0.1,0.1,0.1)
        anchor.Position=lower
        anchor.Transparency=1
        anchor.Anchored=true
        anchor.CanCollide=false
        anchor.CanTouch=false
        anchor.CanQuery=false
        anchor.CastShadow=false
        anchor.Parent=group
        local top=Instance.new("Attachment")
        top.Name="Upper"
        top.Position=upper-lower
        top.Parent=anchor
        local bottom=Instance.new("Attachment")
        bottom.Name="Lower"
        bottom.Parent=anchor
        local sheet=Instance.new("Beam")
        sheet.Name="WaterSheet"
        sheet.Attachment0=top
        sheet.Attachment1=bottom
        sheet.FaceCamera=true
        sheet.Width0=row.width*0.84
        sheet.Width1=row.width
        sheet.Color=ColorSequence.new(Color3.fromRGB(173,222,235),Color3.fromRGB(221,242,246))
        sheet.Transparency=NumberSequence.new({
            NumberSequenceKeypoint.new(0,0.23),
            NumberSequenceKeypoint.new(0.6,0.44),
            NumberSequenceKeypoint.new(1,0.22),
        })
        sheet.LightEmission=0.12
        sheet.LightInfluence=0.8
        sheet.Segments=8
        sheet.Parent=anchor
        local mist=Instance.new("ParticleEmitter")
        mist.Name="ImpactMist"
        mist.Rate=8
        mist.Lifetime=NumberRange.new(0.35,0.65)
        mist.Speed=NumberRange.new(1.5,3)
        mist.SpreadAngle=Vector2.new(45,45)
        mist.Acceleration=Vector3.new(0,-4,0)
        mist.Color=ColorSequence.new(Color3.fromRGB(221,242,246))
        mist.Size=NumberSequence.new({
            NumberSequenceKeypoint.new(0,0.3),
            NumberSequenceKeypoint.new(1,1.5),
        })
        mist.Transparency=NumberSequence.new({
            NumberSequenceKeypoint.new(0,0.55),
            NumberSequenceKeypoint.new(1,1),
        })
        mist.Parent=bottom
    end
    group.Parent=workspace
    workspace:SetAttribute("L1WaterfallCount",#rows)
end

-- Original native models are already serialized in the candidate. No asset
-- loading, external permissions, or unreviewed model pivot guesses.
local function activateNativeEcology(meta,spawn)
    assert(meta.sourceNative and #meta.externalAssetIds==0 and meta.models>0 and meta.models<=5000,"Native ecology manifest")
    assert(meta.parts<=35000 and meta.contactShiftStuds==1 and meta.groups>0,"Native ecology budget")
    local store=game:GetService("ServerStorage"):WaitForChild("L1NativeEcology")
    assert(#store:GetChildren()==meta.groups and not workspace:FindFirstChild("L1Ecology"),"Native ecology folders")
    local target=Instance.new("Folder")
    target.Name="L1Ecology"
    local params=RaycastParams.new()
    params.FilterType=Enum.RaycastFilterType.Include
    params.FilterDescendantsInstances={Terrain}
    params.IgnoreWater=false
    local ids={}
    local total,parts,placed,rejected=0,0,0,0
    local contactStart=os.clock()
    local reasons={}
    local function reject(reason)
        rejected+=1
        reasons[reason]=(reasons[reason] or 0)+1
    end
    local ordered={}
    for i=0,meta.groups-1 do
        local record=Http:JSONDecode(require(Data:WaitForChild(string.format("Props%04d",i))))
        local a=record.rows[1].anchor
        local distance=(Vector3.new(a[1],a[2],a[3])-spawn).Magnitude
        table.insert(ordered,{record=record,distance=distance})
    end
    table.sort(ordered,function(a,b)
        if a.distance==b.distance then return a.record.name<b.record.name end
        return a.distance<b.distance
    end)
    target.Parent=workspace
    for _,entry in ipairs(ordered) do
        local record=entry.record
        local folder=store:WaitForChild(record.name)
        assert(folder:IsA("Folder") and #folder:GetChildren()==#record.rows and #record.rows<=24,"Native region content")
        local out=Instance.new("Folder")
        out.Name=record.name
        for _,row in ipairs(record.rows) do
            local model=folder:FindFirstChild(row.id)
            assert(model and model:IsA("Model") and not ids[row.id],"Native model identity")
            ids[row.id]=true
            total+=1
            local children=model:GetChildren()
            assert(#children==row.partCount,"Native model part count")
            for _,part in ipairs(children) do
                assert(part:IsA("Part") and part.Anchored and not part.CanCollide and not part.CanTouch and not part.CanQuery,"Native model physics")
                assert(#part:GetChildren()==0,"Unexpected native model child")
            end
            parts+=#children
            local anchor=Vector3.new(table.unpack(row.anchor))
            local normal=Vector3.new(table.unpack(row.normal))
            local right=Vector3.new(table.unpack(row.right))
            local back=Vector3.new(table.unpack(row.back))
            assert(math.abs(normal.Magnitude-1)<.001 and row.radius>0 and row.radius<=1,"Native contact profile")
            local offsets={Vector3.zero,right*row.radius,-right*row.radius,back*row.radius,-back*row.radius}
            local lo,hi,center=math.huge,-math.huge,0
            local valid=true
            local reason="contact_missing"
            for j,offset in ipairs(offsets) do
                local result=workspace:Raycast(anchor+offset+normal*2,-normal*4,params)
                if not result or result.Instance~=Terrain then
                    valid=false
                    reason="contact_missing"
                    break
                end
                if result.Material==Enum.Material.Water or result.Normal:Dot(normal)<.7 then
                    valid=false
                    reason="wet_or_steep"
                    break
                end
                local shift=(result.Position-anchor-offset):Dot(normal)
                if math.abs(shift)>.85 then
                    valid=false
                    reason="outside_reserved_shift"
                    break
                end
                if j==1 then center=shift end
                lo=math.min(lo,shift)
                hi=math.max(hi,shift)
            end
            if valid and hi-lo>.45 then
                valid=false
                reason="uneven_root"
            end
            if valid then
                local correction=center-.08
                assert(math.abs(correction)<=meta.contactShiftStuds,"Contact correction exceeds verified envelope")
                model:TranslateBy(normal*correction)
                model.ModelStreamingMode=Enum.ModelStreamingMode.Atomic
                model.Parent=out
                placed+=1
            else
                -- Retain the serialized model in ServerStorage for inspection;
                -- do not plant it on an unverified surface.
                reject(reason)
            end
        end
        out.Parent=target
        workspace:SetAttribute("L1EcologyPlaced",placed)
        workspace:SetAttribute("L1EcologyRejected",rejected)
        yieldBudget()
    end
    assert(total==meta.models and parts==meta.parts and placed+rejected==total,"Native ecology accounting")
    workspace:SetAttribute("L1EcologyContactMs",elapsed(contactStart))
    workspace:SetAttribute("L1EcologyEmbedded",total)
    workspace:SetAttribute("L1EcologyPlaced",placed)
    workspace:SetAttribute("L1EcologyRejected",rejected)
    print("L1_NATIVE_ECOLOGY_SESSION "..Http:JSONEncode({embedded=total,placed=placed,rejected=rejected,parts=parts,reasons=reasons}))
end

function Geometry.start()
    assert(RunService:IsServer() and (RunService:IsStudio() or (tostring(game.GameId)=="10769712427" and tostring(game.PlaceId)=="85688010648427")),"L1 candidate staging only")
    assert(workspace:GetAttribute("L1GeometryReady")==nil,"Already initialized")
    local startedAt=os.clock();budgetStart=startedAt
    workspace:SetAttribute("L1BootPhase","manifest")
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
    workspace:SetAttribute("L1BootPhase","preflight")
    local preflightStart=os.clock()
    for i,row in ipairs(rows) do
        local old=Terrain:ReadVoxelChannels(region(row.origin),4,channels)
        for x=1,N do for y=1,N do for z=1,N do
            assert(old.SolidOccupancy[x][y][z]==0 and old.LiquidOccupancy[x][y][z]==0 and old.SolidMaterial[x][y][z]==Enum.Material.Air,"Nonempty candidate terrain")
        end end end
        yieldBudget()
    end
    workspace:SetAttribute("L1PreflightMs",elapsed(preflightStart))
    workspace:SetAttribute("L1BootPhase","terrain")
    local terrainStart=os.clock()
    for i,row in ipairs(rows) do
        local o=row.origin
        if row.kind=="solid" then
            Terrain:FillBlock(CFrame.new(o[1]+64,o[2]+64,o[3]+64),Vector3.new(128,128,128),Enum.Material.Rock)
        else
            Terrain:WriteVoxelChannels(region(o),4,decode(row.runs,row.materialRuns,row.liquidRuns,meta.palette))
        end
        yieldBudget()
    end
    workspace:SetAttribute("L1TerrainWriteMs",elapsed(terrainStart))
    local start=workspace:WaitForChild("StartArea")
    local p=Vector3.new(meta.spawn[1],meta.spawn[2],meta.spawn[3])
    start.Floor.Position=p+Vector3.new(0,-.5,0);start.Floor.Transparency=1;start.Floor.CanCollide=false;start.Floor.CanQuery=false
    start.Spawn.Position=p+Vector3.new(0,.5,0);start.Spawn.Transparency=1
    start.Spawn.CanCollide=false;start.Spawn.CanQuery=false;start.Spawn.CanTouch=false
    local decal=start.Spawn:FindFirstChildWhichIsA("Decal");if decal then decal.Transparency=1 end
    if meta.waterfalls then presentWaterfalls(meta.waterfalls) end
    -- Character startup can proceed after terrain and the spawn marker are
    -- ready. Decoration is noncolliding, so contact checks need not gate it.
    workspace:SetAttribute("L1GeometryReady",true)
    workspace:SetAttribute("L1TerrainReadyMs",elapsed(startedAt))
    workspace:SetAttribute("L1BootPhase","terrain_ready")
    print("L1_FULL_GEOGRAPHY_SESSION_READY tiles="..#rows)
    if meta.nativeEcology then
        task.defer(function()
            workspace:SetAttribute("L1EcologyReady",false)
            local ok,err=pcall(activateNativeEcology,meta.nativeEcology,p)
            workspace:SetAttribute("L1EcologyReady",ok)
            workspace:SetAttribute("L1BootPhase",if ok then "complete" else "ecology_failed")
            if not ok then warn("L1_ECOLOGY_ACTIVATION_FAILED",tostring(err)) end
        end)
    else
        workspace:SetAttribute("L1BootPhase","complete")
    end
end
return Geometry
