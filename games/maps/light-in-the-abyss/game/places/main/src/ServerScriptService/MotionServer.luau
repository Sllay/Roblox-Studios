-- Server owns locomotion modes, stamina, validated wall contacts and ragdoll.
local Players=game:GetService("Players")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local RunService=game:GetService("RunService")
local PhysicsService=game:GetService("PhysicsService")
local Core=require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("CharacterMotionCore"))
local C=Core.Config
local Survival=require(ReplicatedStorage:WaitForChild("Game"):WaitForChild("SurvivalPolicy"))
local Motion={}
local states={}
local started=false
local remote
local NORMAL="AbyssCharacter"
local RAGDOLL="AbyssRagdoll"
local function setupGroups()
    for _,name in ipairs({NORMAL,RAGDOLL}) do
        if not PhysicsService:IsCollisionGroupRegistered(name) then PhysicsService:RegisterCollisionGroup(name) end
    end
    PhysicsService:CollisionGroupSetCollidable(NORMAL,NORMAL,false)
    PhysicsService:CollisionGroupSetCollidable(RAGDOLL,RAGDOLL,false)
    PhysicsService:CollisionGroupSetCollidable(NORMAL,RAGDOLL,false)
    PhysicsService:CollisionGroupSetCollidable(RAGDOLL,"Default",true)
    PhysicsService:CollisionGroupSetCollidable(NORMAL,"Default",true)
end
local function own(part,server)
    if not part.Parent or not part:CanSetNetworkOwnership() then return false end
    local ok,owned=pcall(function()
        if server then
            part:SetNetworkOwner(nil)
            return part:GetNetworkOwner()==nil
        end
        part:SetNetworkOwnershipAuto()
        return true
    end)
    return ok and owned
end
local function params(model)
    local r=RaycastParams.new()
    r.FilterType=Enum.RaycastFilterType.Exclude
    r.FilterDescendantsInstances={model}
    r.RespectCanCollide=true
    r.CollisionGroup=NORMAL
    r.IgnoreWater=true
    return r
end
local function staticWall(hit)
    return hit and (hit.Instance==workspace.Terrain or (hit.Instance:IsA("BasePart") and hit.Instance.Anchored and hit.Instance.CanCollide))
end
local function contact(s,direction)
    local root=s.root
    local forward=root.CFrame.LookVector
    local horizontal=Vector3.new(forward.X,0,forward.Z)
    if horizontal.Magnitude<.5 then return nil end
    local dir=horizontal.Unit*C.climbReach
    local a=workspace:Raycast(root.Position+Vector3.new(0,.6,0),dir,s.rays)
    local b=workspace:Raycast(root.Position+Vector3.new(0,if direction>0 then 1.65 else -.9,0),dir,s.rays)
    if not staticWall(a) or not staticWall(b) then return nil end
    if not Core.climbAllowed(a.Material.Name,a.Normal.Y,a.Distance,true,C.staminaMax,0)
       or not Core.climbAllowed(b.Material.Name,b.Normal.Y,b.Distance,true,C.staminaMax,0)
       or a.Normal:Dot(b.Normal)<.75 then return nil end
    local normal=Vector3.new(a.Normal.X,0,a.Normal.Z).Unit
    -- Sweep a conservative central body box along movement; never accept a client target.
    local travel=Vector3.new(0,direction*.65,0)
    local blocker=workspace:Blockcast(root.CFrame,Vector3.new(1.2,3.2,.65),travel,s.rays)
    if blocker then return nil end
    return {normal=normal,distance=a.Distance}
end
local function setMode(s,mode)
    if s.model:GetAttribute("MotionMode")~=mode then s.model:SetAttribute("MotionMode",mode) end
end
local function detach(s,now)
    if not s.climb then return end
    local c=s.climb;s.climb=nil
    c.folder:Destroy();c.anchor:Destroy()
    s.h.PlatformStand=c.platform;s.h.AutoRotate=c.rotate
    s.model:SetAttribute("ClimbNormal",nil)
    s.cooldownUntil=now+C.climbCooldown
    own(s.root,false)
    if s.h.Health>0 then s.h:ChangeState(Enum.HumanoidStateType.Freefall) end
end
local function beginClimb(s,hit)
    local root=s.root
    if not own(root,true) then return false end
    local folder=Instance.new("Folder");folder.Name="AbyssClimbRuntime";folder.Parent=s.model
    local anchor=Instance.new("Attachment");anchor.Name="AbyssClimbRoot";anchor.Parent=root
    local mover=Instance.new("LinearVelocity")
    mover.Attachment0=anchor;mover.RelativeTo=Enum.ActuatorRelativeTo.World
    mover.VelocityConstraintMode=Enum.VelocityConstraintMode.Vector
    mover.ForceLimitsEnabled=true
    mover.MaxForce=math.clamp(root.AssemblyMass*workspace.Gravity*3,1000,100000)
    mover.VectorVelocity=Vector3.zero;mover.Parent=folder
    local orient=Instance.new("AlignOrientation")
    orient.Attachment0=anchor;orient.Mode=Enum.OrientationAlignmentMode.OneAttachment
    orient.RigidityEnabled=false;orient.Responsiveness=25;orient.MaxTorque=20000
    orient.CFrame=CFrame.lookAt(Vector3.zero,-hit.normal);orient.Parent=folder
    s.climb={folder=folder,anchor=anchor,mover=mover,orient=orient,platform=s.h.PlatformStand,rotate=s.h.AutoRotate}
    s.h.AutoRotate=false;s.h.PlatformStand=true
    s.model:SetAttribute("ClimbNormal",hit.normal)
    s.fallSpeed=0
    return true
end
local function ragdoll(s,now,terminal)
    if s.rag then
        s.rag.terminal=s.rag.terminal or terminal
        return
    end
    detach(s,now)
    s.climbDir=0;s.climbLease=0;s.sprint=false;s.sprintLease=0
    local folder=Instance.new("Folder");folder.Name="AbyssRagdollRuntime";folder.Parent=s.model
    local restore={parts={},motors={},attachments={},terminal=terminal,untilTime=now+C.ragdollSeconds,
        neck=s.h.RequiresNeck,rotate=s.h.AutoRotate,platform=s.h.PlatformStand}
    restore.folder=folder;s.rag=restore
    s.h.RequiresNeck=false;s.h.AutoRotate=false;s.h.PlatformStand=true
    s.model:SetAttribute("RagdollActive",true);setMode(s,"ragdoll")
    for _,part in ipairs(s.model:GetChildren()) do
        if part:IsA("BasePart") then
            table.insert(restore.parts,{part=part,collision=part.CanCollide,group=part.CollisionGroup,massless=part.Massless})
            part.CollisionGroup=RAGDOLL
            part.CanCollide=part~=s.root
            part.Massless=false
        end
    end
    for _,m in ipairs(s.model:GetDescendants()) do
        if m:IsA("Motor6D") and m.Part0 and m.Part1 and m.Part0~=s.root and m.Part1~=s.root then
            local a=Instance.new("Attachment");a.CFrame=m.C0;a.Parent=m.Part0
            local b=Instance.new("Attachment");b.CFrame=m.C1;b.Parent=m.Part1
            table.insert(restore.attachments,a);table.insert(restore.attachments,b)
            local joint=Instance.new("BallSocketConstraint")
            joint.Attachment0=a;joint.Attachment1=b
            joint.LimitsEnabled=true;joint.TwistLimitsEnabled=true
            local hingeLike=string.find(m.Name,"Knee") or string.find(m.Name,"Elbow")
            joint.UpperAngle=if hingeLike then 75 elseif m.Name=="Neck" then 30 else 55
            joint.TwistLowerAngle=if hingeLike then -10 else -30
            joint.TwistUpperAngle=if hingeLike then 10 else 30
            joint.MaxFrictionTorque=8;joint.Parent=folder
            table.insert(restore.motors,{motor=m,enabled=m.Enabled})
            m.Enabled=false
        end
    end
    for _,r in ipairs(restore.parts) do own(r.part,true) end
    s.h:ChangeState(Enum.HumanoidStateType.Physics)
end
local function recoveryPose(s)
    local root=s.root
    if root.AssemblyLinearVelocity.Magnitude>C.ragdollRecoverSpeed then return nil end
    for _,r in ipairs(s.rag.parts) do
        if r.part.AssemblyLinearVelocity.Magnitude>C.ragdollRecoverSpeed then return nil end
    end
    local hit=workspace:Raycast(root.Position+Vector3.new(0,.4,0),Vector3.new(0,-4.5,0),s.rays)
    if not hit or hit.Normal.Y<.8 or not staticWall(hit) then return nil end
    local height=s.h.HipHeight+root.Size.Y/2
    local pos=hit.Position+Vector3.new(0,height+.12,0)
    local f=root.CFrame.LookVector;f=Vector3.new(f.X,0,f.Z)
    if f.Magnitude<.1 then f=Vector3.new(0,0,-1) end
    local cf=CFrame.lookAt(pos,pos+f.Unit)
    local overlap=OverlapParams.new();overlap.FilterType=Enum.RaycastFilterType.Exclude
    overlap.FilterDescendantsInstances={s.model};overlap.RespectCanCollide=true;overlap.CollisionGroup=NORMAL
    -- A bounded upright envelope, plus terrain sweeps (overlap queries alone
    -- cannot certify terrain). Never recover into a known obstruction.
    local body=CFrame.new(pos+Vector3.new(0,-.2,0))*cf.Rotation
    if #workspace:GetPartBoundsInBox(body,Vector3.new(3.2,5.25,1.3),overlap)>0 then return nil end
    for _,x in ipairs({-1.3,0,1.3}) do
        for _,z in ipairs({-.5,.5}) do
            local base=cf:PointToWorldSpace(Vector3.new(x,-height+.18,z))
            if workspace:Raycast(base,Vector3.new(0,5.4,0),s.rays) then return nil end
        end
    end
    return cf
end
local function recover(s,now)
    local r=s.rag
    if not r or r.terminal or now<r.untilTime then return false end
    local pose=recoveryPose(s)
    if not pose then return false end
    -- Bounded placement at measured support; only performed on server.
    for _,x in ipairs(r.parts) do x.part.AssemblyLinearVelocity=Vector3.zero;x.part.AssemblyAngularVelocity=Vector3.zero end
    s.model:PivotTo(pose*s.root.CFrame:Inverse()*s.model:GetPivot())
    for _,x in ipairs(r.motors) do x.motor.Transform=CFrame.identity;x.motor.Enabled=x.enabled end
    r.folder:Destroy()
    for _,a in ipairs(r.attachments) do a:Destroy() end
    for _,x in ipairs(r.parts) do x.part.CanCollide=x.collision;x.part.CollisionGroup=x.group;x.part.Massless=x.massless end
    s.h.RequiresNeck=r.neck;s.h.AutoRotate=r.rotate;s.h.PlatformStand=r.platform
    s.rag=nil;s.fallSpeed=0;s.wasGrounded=true;s.cooldownUntil=now+C.climbCooldown
    s.model:SetAttribute("RagdollActive",false)
    s.h:ChangeState(Enum.HumanoidStateType.GettingUp)
    own(s.root,false)
    return true
end
local function remove(player)
    local s=states[player]
    if not s then return end
    states[player]=nil
    for _,c in ipairs(s.connections) do c:Disconnect() end
    if s.climb then detach(s,os.clock()) end
    if s.rag then
        s.rag.folder:Destroy()
        for _,a in ipairs(s.rag.attachments) do a:Destroy() end
    end
end
function Motion.attach(player,model)
    assert(started,"Motion not started")
    remove(player)
    local h=model:FindFirstChildOfClass("Humanoid")
    local root=model:FindFirstChild("HumanoidRootPart")
    assert(h and root and root:IsA("BasePart"),"Invalid motion rig")
    local s={player=player,model=model,h=h,root=root,rays=params(model),connections={},
        stamina=C.staminaMax,climbDir=0,climbLease=0,sprint=false,sprintLease=0,
        cooldownUntil=0,lastCommand=0,tokens=12,tokenTime=os.clock(),fallSpeed=0,wasGrounded=false}
    states[player]=s
    for _,part in ipairs(model:GetChildren()) do if part:IsA("BasePart") then part.CollisionGroup=NORMAL end end
    h.AutoRotate=true
    h.BreakJointsOnDeath=false
    h.WalkSpeed=C.walkSpeed
    model:SetAttribute("MotionMode","idle");model:SetAttribute("RagdollActive",false)
    model:SetAttribute("ClimbStamina",C.staminaMax);model:SetAttribute("LandingStrength",0)
    model:SetAttribute("LandingAt",0)
    table.insert(s.connections,h.Died:Connect(function() ragdoll(s,os.clock(),true) end))
    table.insert(s.connections,model.Destroying:Connect(function() if states[player]==s then remove(player) end end))
end
local function step(s,dt,now)
    if not s.model.Parent or s.player.Character~=s.model then remove(s.player);return end
    if s.h.Health<=0 then ragdoll(s,now,true);return end
    if s.rag then
        recover(s,now)
        return
    end
    local vel=s.root.AssemblyLinearVelocity
    local speed=Vector3.new(vel.X,0,vel.Z).Magnitude
    local swim=s.h:GetState()==Enum.HumanoidStateType.Swimming
    local support=workspace:Raycast(s.root.Position,Vector3.new(0,-(s.h.HipHeight+s.root.Size.Y/2+.2),0),s.rays)
    local grounded=not swim and (s.h.FloorMaterial~=Enum.Material.Air or (support~=nil and support.Normal.Y>.5 and math.abs(vel.Y)<=4))
    local want=s.climbDir~=0 and now<=s.climbLease and not swim and s.stamina>0
    local hit=if want then contact(s,s.climbDir) else nil
    if s.climb and not hit then detach(s,now) end
    if not s.climb and hit and s.stamina>=C.staminaStart and now>=s.cooldownUntil then beginClimb(s,hit) end
    if s.climb and hit then
        local c=s.climb
        c.orient.CFrame=CFrame.lookAt(Vector3.zero,-hit.normal)
        local correction=math.clamp((hit.distance-C.wallDistance)*5,-2,2)
        c.mover.VectorVelocity=Vector3.new(0,C.climbSpeed*s.climbDir,0)-hit.normal*correction
        s.model:SetAttribute("ClimbNormal",hit.normal)
        s.stamina=Core.stamina(s.stamina,true,dt,false)
        if s.stamina<=0 then detach(s,now) else setMode(s,"climb") end
        s.wasGrounded=false;s.fallSpeed=0
    else
        s.stamina=Core.stamina(s.stamina,false,dt,grounded)
        local sprint=s.sprint and now<=s.sprintLease
        s.h.WalkSpeed=(if sprint then C.runSpeed else C.walkSpeed)*Survival.speedMultiplier(s.model:GetAttribute("CurseDose") or 0)
        if swim then s.fallSpeed=0
        elseif not grounded then s.fallSpeed=math.max(s.fallSpeed,-vel.Y)
        elseif not s.wasGrounded then
            local strength,heavy=Core.impact(s.fallSpeed)
            if strength>0 then s.model:SetAttribute("LandingStrength",strength);s.model:SetAttribute("LandingAt",workspace:GetServerTimeNow()) end
            s.fallSpeed=0
            if heavy then ragdoll(s,now,false);return end
        end
        s.wasGrounded=grounded
        setMode(s,Core.chooseMode(grounded,vel.Y,speed,swim,false,false))
    end
    local stamina=math.floor(s.stamina+.5)
    if s.model:GetAttribute("ClimbStamina")~=stamina then s.model:SetAttribute("ClimbStamina",stamina) end
end
function Motion.start()
    assert(not started,"Motion already started");started=true
    setupGroups()
    local gameFolder=ReplicatedStorage:WaitForChild("Game")
    assert(not gameFolder:FindFirstChild("MotionIntent"),"Unexpected motion remote")
    remote=Instance.new("RemoteEvent");remote.Name="MotionIntent";remote.Parent=gameFolder
    remote.OnServerEvent:Connect(function(player,kind,value,...)
        local s=states[player]
        if not s or player.Character~=s.model or s.h.Health<=0 or s.rag or select("#",...)~=0 or not Core.validCommand(kind,value) then return end
        local now=os.clock()
        s.tokens=math.min(12,s.tokens+(now-s.tokenTime)*12);s.tokenTime=now
        if s.tokens<1 then return end
        s.tokens-=1
        if kind=="controls" then
            s.climbDir=value.climb;s.sprint=value.sprint
            s.climbLease=now+C.commandLease;s.sprintLease=now+C.commandLease
        elseif kind=="climb" then s.climbDir=value;s.climbLease=now+C.commandLease
        else s.sprint=value;s.sprintLease=now+C.commandLease end
    end)
    Players.PlayerRemoving:Connect(remove)
    local acc=0
    RunService.Heartbeat:Connect(function(dt)
        acc+=dt
        if acc<.05 then return end
        local elapsed=math.min(acc,.1);acc=0
        local now=os.clock()
        for _,s in pairs(states) do step(s,elapsed,now) end
    end)
end
return Motion
