-- R17: one server-owned save session, version mapping and safe spawn.
local Players=game:GetService("Players")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local DataStoreService=game:GetService("DataStoreService")
local HttpService=game:GetService("HttpService")
local RunService=game:GetService("RunService")
local CollectionService=game:GetService("CollectionService")
local Game=ReplicatedStorage:WaitForChild("Game")
local World=require(Game:WaitForChild("WorldManifest"))
local Coordinates=require(Game:WaitForChild("WorldCoordinates"))
local Survival=require(Game:WaitForChild("SurvivalPolicy"))
local Core=require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("RegionalRuntimeCore"))
local C=require(script.Parent:WaitForChild("RuntimeProfile"))
local Runtime={}
local states={}
local memory={}
local reservations={}
local store
local closing=false
local started=false
local nativeBody=nil
local function key(player)return "u_"..tostring(player.UserId) end
local function copyProgress(r)return {layerId=r.layerId,anchorId=r.anchorId,deaths=r.deaths} end
local function update(k,transform)
    if store then return store:UpdateAsync(k,transform) end
    local nextValue=transform(memory[k])
    if nextValue~=nil then memory[k]=nextValue end
    return nextValue
end
local function perform(k,transform)
    -- Identical operation closure for ambiguous responses. Never use SetAsync.
    for attempt=1,3 do
        local reason
        local ok,result=pcall(function()
            return update(k,function(old)
                local value,why=transform(old,os.time());reason=why
                return value
            end)
        end)
        if ok then return result,reason end
        warn("ABYSS_SAVE_RETRY",attempt,tostring(result))
        if attempt<3 then task.wait(attempt) end
    end
    return nil,"storage_unavailable"
end
function Runtime.open(player)
    if closing or states[player] then return false,"closing_or_duplicate" end
    local s={token=HttpService:GenerateGUID(false),busy=true,closed=false,leaveRequested=false}
    states[player]=s
    local r,why=perform(key(player),function(old,now)
        local value,reason=Core.acquire(old,C,s.token,now)
        if value and not Survival.validAnchor(C,value.layerId,value.anchorId) then return nil,"unknown_layer_or_anchor" end
        return value,reason
    end)
    s.busy=false
    if not r then states[player]=nil;return false,why end
    s.record=r;s.progress=copyProgress(r)
    if s.leaveRequested or player.Parent~=Players or closing then
        Runtime.close(player)
        return false,"left_during_load"
    end
    player:SetAttribute("SaveMode",C.persistenceMode)
    player:SetAttribute("WorldVersion",C.worldVersion)
    player:SetAttribute("LayerId",r.layerId)
    return true
end
local function save(player,s,release)
    if s.busy or s.closed or not s.record then return false,"busy_or_closed" end
    s.busy=true
    local op=HttpService:GenerateGUID(false)
    local expected=s.record.revision
    local desired=table.clone(s.progress)
    if not Survival.validAnchor(C,desired.layerId,desired.anchorId) then s.busy=false;return false,"unknown_layer_or_anchor" end
    local r,why=perform(key(player),function(old,now)return Core.commit(old,C,s.token,expected,op,desired,now,release) end)
    s.busy=false
    if not r then
        -- After an ambiguous failure no new operation may overwrite the
        -- unknown revision. Stop this session and let the lease expire.
        s.closed=true
        warn("ABYSS_SAVE_FENCED",player.UserId,tostring(why))
        if player.Parent==Players then player:Kick("Não foi possível confirmar o save. Reconecte mais tarde.") end
        return false,why
    end
    s.record=r
    if release then s.closed=true
    elseif s.leaveRequested then task.defer(Runtime.close,player) end
    return true
end
function Runtime.close(player)
    local s=states[player]
    if not s then return end
    s.leaveRequested=true
    local untilTime=os.clock()+18
    while s.busy and os.clock()<untilTime do task.wait(.1) end
    if s.busy then return end -- in-flight load handles leaveRequested
    if states[player]~=s then return end
    if not s.closed and s.record then save(player,s,true) end
    if not s.busy then states[player]=nil;reservations[player]=nil end
end
-- Derive the spawn envelope once from the engine's actual R15 body.
-- Only the root/body geometry is measured; no hardcoded custom rig offsets.
function Runtime.configureNativeBody(model)
    assert(not nativeBody and not next(states),"Native body must be configured before sessions")
    local root=model:FindFirstChild("HumanoidRootPart")
    local h=model:FindFirstChildOfClass("Humanoid")
    assert(root and h and h.RigType==Enum.HumanoidRigType.R15,"Native body profile")
    local box,size=model:GetBoundingBox()
    local localCenter=root.CFrame:PointToObjectSpace(box.Position)
    local lift=h.HipHeight+root.Size.Y/2
    assert(lift>=1 and lift<=5 and size.X<=5 and size.Y<=8 and size.Z<=4,"Unexpected native avatar envelope")
    local feet={}
    for _,name in ipairs({"LeftFoot","RightFoot"}) do
        local foot=model:FindFirstChild(name)
        assert(foot and foot:IsA("BasePart"),"Native foot missing")
        local localFoot=root.CFrame:PointToObjectSpace(foot.Position)
        for _,dx in ipairs({-.3,.3}) do
            for _,dz in ipairs({-.3,.3}) do
                table.insert(feet,Vector3.new(localFoot.X+foot.Size.X*dx,0,localFoot.Z+foot.Size.Z*dz))
            end
        end
    end
    nativeBody={lift=lift,center=localCenter,size=size,feet=feet}
end
local function fullWorld()
    return workspace:GetAttribute("L1GeometryReady")==true
end
local function anchorPart(a)
    local m=workspace:FindFirstChild(a.modelName)
    local part=m and m:FindFirstChild(a.partName)
    if part and part:IsA("SpawnLocation") and part.Anchored and part.Enabled and (part.CanCollide or fullWorld()) then return part end
    return nil
end
local function unsafe(instance)
    local current=instance
    while current and current~=workspace do
        if CollectionService:HasTag(current,"AbyssUnsafeSpawn") then return true end
        current=current.Parent
    end
    return false
end
local function clearSpawn(player,part,offset,layer)
    if not part.Parent or not part.Enabled or not part.Anchored or (not part.CanCollide and not fullWorld()) or unsafe(part) then return nil end
    assert(nativeBody,"Native body profile unavailable")
    local origin=part.Position+offset+Vector3.new(0,6,0)
    local rays=RaycastParams.new();rays.FilterType=Enum.RaycastFilterType.Exclude
    local excluded=if player.Character then {player.Character} else {}
    if fullWorld() then table.insert(excluded,part) end
    rays.FilterDescendantsInstances=excluded
    rays.IgnoreWater=false;rays.RespectCanCollide=true
    local hit=workspace:Raycast(origin,Vector3.new(0,-16,0),rays)
    if not hit or hit.Material==Enum.Material.Water or hit.Normal.Y<.85
        or (fullWorld() and hit.Instance~=workspace.Terrain)
        or not (hit.Instance==workspace.Terrain or (hit.Instance:IsA("BasePart") and hit.Instance.Anchored)) then return nil end
    local floor=hit.Position
    local pos=floor+Vector3.new(0,nativeBody.lift+.12,0)
    if unsafe(hit.Instance) or Coordinates.layer(World,{pos.X,pos.Y,pos.Z})~=layer then return nil end
    -- A full-body box plus terrain rays. Keep support probes separate from
    -- arm/head clearance, so a foot is never forced to fit an arm footprint.
    local overlap=OverlapParams.new();overlap.FilterType=Enum.RaycastFilterType.Exclude
    overlap.FilterDescendantsInstances=excluded;overlap.RespectCanCollide=true
    local bodyCenter=pos+nativeBody.center
    local bodySize=nativeBody.size+Vector3.new(.15,0,.15)
    local bottom=math.max(floor.Y+.15,bodyCenter.Y-bodySize.Y/2)
    local top=bodyCenter.Y+bodySize.Y/2+.12
    if top<=bottom then return nil end
    local box=CFrame.new(bodyCenter.X,(bottom+top)/2,bodyCenter.Z)
    if #workspace:GetPartBoundsInBox(box,Vector3.new(bodySize.X,top-bottom,bodySize.Z),overlap)>0 then return nil end
    for _,x in ipairs({-bodySize.X/2,0,bodySize.X/2}) do
        for _,z in ipairs({-bodySize.Z/2,0,bodySize.Z/2}) do
            local q=Vector3.new(bodyCenter.X+x,bottom,bodyCenter.Z+z)
            if workspace:Raycast(q,Vector3.new(0,top-bottom,0),rays) then return nil end
        end
    end
    for _,foot in ipairs(nativeBody.feet) do
        local q=floor+foot+Vector3.new(0,.45,0)
        local below=workspace:Raycast(q,Vector3.new(0,-1,0),rays)
        if not below or below.Normal.Y<.8 or below.Material==Enum.Material.Water or unsafe(below.Instance)
            or (fullWorld() and below.Instance~=workspace.Terrain)
            or math.abs(below.Position.Y-floor.Y)>.45 then return nil end
    end
    local now=os.clock()
    for other,r in pairs(reservations) do
        if other~=player and r.expires>now and (r.position-pos).Magnitude<4 then return nil end
    end
    for _,other in ipairs(Players:GetPlayers()) do
        if other~=player and other.Character then
            local root=other.Character:FindFirstChild("HumanoidRootPart")
            if root and (root.Position-pos).Magnitude<4 then return nil end
        end
    end
    return pos
end
function Runtime.prepareSpawn(player,afterDeath)
    local s=states[player]
    if not s or not s.progress or s.closed or closing then return nil end
    local order=Core.spawnOrder(C.anchors,s.progress.layerId,if afterDeath then nil else s.progress.anchorId,
        (player.UserId%100000+s.progress.deaths)%1000000000)
    local offsets={Vector3.zero,Vector3.new(5,0,0),Vector3.new(-5,0,0),Vector3.new(0,0,5),Vector3.new(0,0,-5),
        Vector3.new(5,0,5),Vector3.new(-5,0,5),Vector3.new(5,0,-5),Vector3.new(-5,0,-5)}
    for _,id in ipairs(order) do
        for _,a in ipairs(C.anchors) do
            if a.id==id then
                local part=anchorPart(a)
                if part then
                    for _,offset in ipairs(offsets) do
                        local pos=clearSpawn(player,part,offset,s.progress.layerId)
                        if pos then
                            local r={anchorId=id,layerId=s.progress.layerId,part=part,offset=offset,position=pos,expires=os.clock()+45}
                            reservations[player]=r;player.RespawnLocation=part
                            return r
                        end
                    end
                end
            end
        end
    end
    return nil
end
function Runtime.finishSpawn(player,model,r)
    local s=states[player]
    if not s or s.closed or reservations[player]~=r or r.expires<=os.clock() then return false end
    if r.layerId~=s.progress.layerId or not Survival.validAnchor(C,r.layerId,r.anchorId) then return false end
    local pos=clearSpawn(player,r.part,r.offset,r.layerId)
    local root=model:FindFirstChild("HumanoidRootPart")
    if not pos or not root or player.Character~=model then reservations[player]=nil;return false end
    local h=model:FindFirstChildOfClass("Humanoid")
    if not h or h.RigType~=Enum.HumanoidRigType.R15 or math.abs(h.HipHeight+root.Size.Y/2-nativeBody.lift)>.05 then
        reservations[player]=nil;return false
    end
    -- Use native -Z forward; never invert input or alter motor axes.
    local target=CFrame.lookAt(pos,pos+Vector3.new(0,0,-1))
    model:PivotTo(target*root.CFrame:Inverse()*model:GetPivot())
    h.AutoRotate=true
    root.AssemblyLinearVelocity=Vector3.zero;root.AssemblyAngularVelocity=Vector3.zero
    s.progress.anchorId=r.anchorId;reservations[player]=nil
    s.activeModel=model;s.dead=false;s.exposure=Survival.new()
    model:SetAttribute("CurseDose",0);model:SetAttribute("CurseStage",0);model:SetAttribute("CurseIntensity",0)
    player:SetAttribute("DeathCount",s.progress.deaths)
    return true
end
function Runtime.death(player,model)
    local s=states[player]
    if s and not s.closed and Survival.deathOnce(s,model) then
        s.progress.deaths=math.min(1000000000,s.progress.deaths+1)
        s.exposure=nil;s.dirtyDeath=true
        player:SetAttribute("DeathCount",s.progress.deaths)
    end
end
local function updateExposure(player,s,now)
    local model=s.activeModel
    if s.closed or s.dead or not s.exposure or not model or model~=player.Character or not model.Parent then return end
    local h=model:FindFirstChildOfClass("Humanoid");local root=model:FindFirstChild("HumanoidRootPart")
    if not h or h.Health<=0 or not root or not root:IsA("BasePart") then return end
    local p=root.Position;local xyz={p.X,p.Y,p.Z}
    local mode=model:GetAttribute("MotionMode")
    local eligible=Coordinates.layer(World,xyz)==s.progress.layerId and mode~="ragdoll"
    local rest=mode=="idle" and h.FloorMaterial~=Enum.Material.Air and root.AssemblyLinearVelocity.Magnitude<1
    Survival.advance(s.exposure,World,xyz,now,rest,eligible,C.curseRelief)
    local dose=math.floor(s.exposure.dose*10+.5)/10
    local intensity=if eligible then Survival.intensity(World,xyz,C.curseRelief) else 0
    model:SetAttribute("CurseDose",dose);model:SetAttribute("CurseStage",Survival.stage(s.exposure.dose))
    model:SetAttribute("CurseIntensity",math.floor(intensity*100+.5)/100)
end
function Runtime.start()
    assert(not started,"Runtime already started");started=true
    assert(C.persistenceMode=="session-only" or C.persistenceMode=="datastore","Unknown persistence mode")
    if C.persistenceMode=="datastore" then
        assert(not RunService:IsStudio() and C.persistentTarget~=nil and game.PlaceId==C.persistentTarget.placeId and game.GameId==C.persistentTarget.universeId,"Persistent writes require reviewed exact live target")
        store=DataStoreService:GetDataStore(C.dataStoreName)
    end
    Players.PlayerRemoving:Connect(Runtime.close)
    task.spawn(function()
        while not closing do
            local now=os.clock()
            for player,s in pairs(states) do
                updateExposure(player,s,now)
                if s.dirtyDeath and s.record and not s.busy and not s.closed and not s.leaveRequested then
                    s.dirtyDeath=false;task.spawn(save,player,s,false)
                end
            end
            task.wait(Survival.Config.sampleInterval)
        end
    end)
    task.spawn(function()
        while not closing do
            task.wait(C.autosaveSeconds)
            if closing then break end
            for player,s in pairs(states) do
                if s.record and not s.busy and not s.closed and not s.leaveRequested then
                    task.spawn(save,player,s,false)
                end
            end
        end
    end)
    game:BindToClose(function()
        closing=true
        for player in pairs(states) do task.spawn(Runtime.close,player) end
        local deadline=os.clock()+25
        while next(states) and os.clock()<deadline do task.wait(.1) end
    end)
end
return Runtime
