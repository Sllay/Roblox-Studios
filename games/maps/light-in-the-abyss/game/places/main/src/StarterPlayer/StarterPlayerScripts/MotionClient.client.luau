-- Per-observer pose evaluation. Motor6D.Transform is not network replicated.
local Players=game:GetService("Players")
local RunService=game:GetService("RunService")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local ContextActionService=game:GetService("ContextActionService")
local Debris=game:GetService("Debris")
local UserInputService=game:GetService("UserInputService")
local GuiService=game:GetService("GuiService")
local Core=require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("CharacterMotionCore"))
local C=Core.Config
local folder=ReplicatedStorage:WaitForChild("Game")
local profile=require(folder:WaitForChild("CharacterProfile"))
local audio=require(folder:WaitForChild("FootstepProfile"))
local Controls=require(folder:WaitForChild("CharacterControls"))
local remote=folder:WaitForChild("MotionIntent")
local localPlayer=Players.LocalPlayer
local states={}
local input=Controls.new()
local activeSounds=0
local stepSignal=Instance.new("BindableEvent");stepSignal.Name="FootstepContact";stepSignal.Parent=script
local function send()
    local value=Controls.poll(input,os.clock())
    if value then remote:FireServer("controls",value) end
end
local function action(name,state)
    if state~=Enum.UserInputState.Begin and state~=Enum.UserInputState.End and state~=Enum.UserInputState.Cancel then return Enum.ContextActionResult.Pass end
    local down=state==Enum.UserInputState.Begin
    if down and UserInputService:GetFocusedTextBox() then return Enum.ContextActionResult.Pass end
    if not Controls.set(input,name,down) then return Enum.ContextActionResult.Pass end
    send()
    return Enum.ContextActionResult.Sink
end
ContextActionService:BindAction("AbyssClimbUp",action,true,Enum.KeyCode.E,Enum.KeyCode.ButtonR2)
ContextActionService:BindAction("AbyssClimbDown",action,true,Enum.KeyCode.Q,Enum.KeyCode.ButtonL2)
ContextActionService:BindAction("AbyssSprint",action,true,Enum.KeyCode.LeftShift,Enum.KeyCode.ButtonL3)
ContextActionService:SetTitle("AbyssClimbUp","Subir")
ContextActionService:SetTitle("AbyssClimbDown","Descer")
ContextActionService:SetTitle("AbyssSprint","Correr")
ContextActionService:SetPosition("AbyssClimbUp",UDim2.fromScale(.78,.48))
ContextActionService:SetPosition("AbyssClimbDown",UDim2.fromScale(.66,.57))
ContextActionService:SetPosition("AbyssSprint",UDim2.fromScale(.78,.68))
local function rays(model)
    local p=RaycastParams.new();p.FilterType=Enum.RaycastFilterType.Exclude
    p.FilterDescendantsInstances={model};p.RespectCanCollide=true;p.CollisionGroup="AbyssCharacter";p.IgnoreWater=true
    return p
end
local function clear(s)
    for _,m in pairs(s.motors) do if m.Parent and m.Enabled then m.Transform=CFrame.identity end end
    s.transforms={};s.targets={};s.base={};s.ik={};s.rootY=0;s.visible=false
end
local function init(model)
    if not model or model:GetAttribute("RigProfileId")~=profile.id then return nil end
    local root=model:FindFirstChild("HumanoidRootPart");local h=model:FindFirstChildOfClass("Humanoid")
    if not root or not h then return nil end
    local motors={}
    for _,j in ipairs(profile.joints) do
        local part=model:FindFirstChild(j.child)
        local m=part and part:FindFirstChild(j.name)
        if not m or not m:IsA("Motor6D") then return nil end
        motors[j.name]=m
    end
    local animate=model:FindFirstChild("Animate")
    if animate and animate:IsA("LocalScript") then animate.Disabled=true end
    local animator=h:FindFirstChildOfClass("Animator")
    if animator then for _,t in ipairs(animator:GetPlayingAnimationTracks()) do t:Stop(.15) end end
    return {model=model,root=root,h=h,motors=motors,rays=rays(model),transforms={},targets={},
        phase=0,clock=0,rootY=0,lastStep=0,visible=false}
end
local function rotationBetween(a,b)
    if a.Magnitude<1e-5 or b.Magnitude<1e-5 then return CFrame.identity end
    a=a.Unit;b=b.Unit
    local dot=math.clamp(a:Dot(b),-1,1)
    local cross=a:Cross(b)
    if cross.Magnitude<1e-5 then
        if dot>0 then return CFrame.identity end
        local axis=a:Cross(if math.abs(a.Y)<.9 then Vector3.yAxis else Vector3.xAxis)
        return CFrame.fromAxisAngle(axis.Unit,math.pi)
    end
    return CFrame.fromAxisAngle(cross.Unit,math.acos(dot))
end
local function forward(s)
    local frames={HumanoidRootPart=s.root.CFrame}
    for _,j in ipairs(profile.joints) do
        local m=s.motors[j.name]
        frames[j.child]=frames[j.parent]*m.C0*(s.transforms[j.name] or CFrame.identity)*m.C1:Inverse()
    end
    return frames
end
local function pivot(s,frames,name)
    local m=s.motors[name]
    return frames[m.Part0.Name]*m.C0*(s.transforms[name] or CFrame.identity)
end
local function turn(s,frames,name,from,to,weight)
    local m=s.motors[name]
    local basis=frames[m.Part0.Name]*m.C0
    local delta=rotationBetween(basis:VectorToObjectSpace(from),basis:VectorToObjectSpace(to))
    local t=s.transforms[name] or CFrame.identity
    s.transforms[name]=t:Lerp(delta*t,weight)
end
local function solve(s,first,second,last,target,pole,weight)
    local f=forward(s)
    local a=pivot(s,f,first).Position;local b=pivot(s,f,second).Position;local c=pivot(s,f,last).Position
    local toward=target-a;local dist=toward.Magnitude
    local result=Core.twoBone((b-a).Magnitude,(c-b).Magnitude,dist)
    if not result or dist<.001 then return end
    local direction=toward.Unit
    local bend=pole-direction*pole:Dot(direction)
    if bend.Magnitude<.001 then return end
    local goal=a+direction*result.distance
    local middle=a+direction*result.projection+bend.Unit*result.height
    turn(s,f,first,b-a,middle-a,weight)
    f=forward(s);b=pivot(s,f,second).Position;c=pivot(s,f,last).Position
    turn(s,f,second,c-b,goal-b,weight)
end
local function groundHit(s,pos)
    local h=workspace:Raycast(pos+Vector3.new(0,.8,0),Vector3.new(0,-2.1,0),s.rays)
    if h and h.Normal.Y>.5 then return h end
    return nil
end
local function footIK(s,side,mode)
    local f=forward(s);local name=side.."Ankle"
    local ankle=pivot(s,f,name).Position
    local stance=mode=="idle" or Core.stance(side,s.phase)
    if not stance then s.targets[side]=nil;return end
    local h=groundHit(s,ankle)
    if not h then s.targets[side]=nil;return end
    local target=h.Position+h.Normal*.2
    local old=s.targets[side]
    -- Keep a planted target during stance while reachable and supported;
    -- re-sample when moving platform/large displacement invalidates it.
    if old and (old-target).Magnitude<.55 then
        local support=groundHit(s,old)
        if support and (support.Position+support.Normal*.2-old).Magnitude<.12 then target=old end
    end
    s.targets[side]=target
    solve(s,side.."Hip",side.."Knee",name,target,s.root.CFrame.LookVector,.82)
    -- Rotate the foot toward the measured normal with a limited correction.
    f=forward(s)
    local foot=f[side.."Foot"]
    if foot then turn(s,f,name,foot.UpVector,h.Normal,.5) end
end
local function handIK(s,side,normal)
    local f=forward(s)
    local wrist=pivot(s,f,side.."Wrist").Position
    local hit=workspace:Raycast(wrist+normal*.4,-normal*1.6,s.rays)
    if hit and Core.ClimbMaterials[hit.Material.Name] and math.abs(hit.Normal.Y)<=C.climbMaxNormalY then
        solve(s,side.."Shoulder",side.."Elbow",side.."Wrist",hit.Position+hit.Normal*.32,
            s.root.CFrame.RightVector*(if side=="Left" then -1 else 1)-Vector3.yAxis*.3,.85)
    end
end
local function footstep(s,side,now)
    if now-s.lastStep<C.stepMinInterval then return end
    local f=forward(s);local foot=f[side.."Foot"]
    if not foot then return end
    local h=groundHit(s,foot.Position)
    if not h or (foot.Position-h.Position).Magnitude>1.15 then return end
    s.lastStep=now
    local material=h.Material.Name
    local cue=audio.materialCues[material] or audio.defaultCue
    stepSignal:Fire(s.model,side,material,cue,h.Position)
    local id=audio.approvedAssets[cue]
    if not id or activeSounds>=16 then return end
    local part=s.model:FindFirstChild(side.."Foot")
    if not part then return end
    local sound=Instance.new("Sound")
    sound.SoundId="rbxassetid://"..id;sound.Volume=.45
    sound.RollOffMode=Enum.RollOffMode.InverseTapered;sound.RollOffMinDistance=4;sound.RollOffMaxDistance=45
    sound.Parent=part;activeSounds+=1
    sound.Destroying:Once(function() activeSounds=math.max(0,activeSounds-1) end)
    sound.Ended:Once(function() sound:Destroy() end)
    Debris:AddItem(sound,5);sound:Play()
end
local function update(s,dt,camera,now,allowIK)
    local model=s.model
    if model:GetAttribute("RagdollActive") or s.h.Health<=0 or (s.root.Position-camera).Magnitude>C.viewDistance then
        if s.visible then clear(s) end
        return
    end
    local animate=model:FindFirstChild("Animate")
    if animate and animate:IsA("LocalScript") and not animate.Disabled then animate.Disabled=true end
    local mode=model:GetAttribute("MotionMode") or "idle"
    local vel=s.root.AssemblyLinearVelocity
    local speed=if mode=="climb" then math.abs(vel.Y) elseif mode=="swim" then vel.Magnitude else Vector3.new(vel.X,0,vel.Z).Magnitude
    local phase,markers=Core.phaseAdvance(s.phase,mode,speed,dt)
    s.phase=phase%1;s.clock+=dt
    if mode~=s.mode then s.targets={};s.mode=mode;markers={} end
    local strength=model:GetAttribute("LandingStrength") or 0
    local age=workspace:GetServerTimeNow()-(model:GetAttribute("LandingAt") or 0)
    local pose,y=Core.pose(mode,s.phase,s.clock,speed,strength,age)
    local dose=math.clamp((model:GetAttribute("CurseDose") or 0)/100,0,1)
    if mode=="idle" or mode=="walk" or mode=="run" then
        pose.Waist[1]-=math.rad(7)*dose
        pose.Neck[1]+=math.rad(3)*dose
        pose.Waist[3]+=math.rad(1.5)*dose*math.sin(s.clock*2.8)
    end
    local alpha=Core.alpha(C.blendRate,dt)
    s.rootY+=(y-s.rootY)*alpha
    for _,j in ipairs(profile.joints) do
        local angles=pose[j.name];local target=CFrame.Angles(angles[1],angles[2],angles[3])
        if j.name=="Root" then target=CFrame.new(0,s.rootY,0)*target end
        -- Base pose blending remains independent of IK corrections.
        s.base=s.base or {}
        s.base[j.name]=(s.base[j.name] or CFrame.identity):Lerp(target,alpha)
        s.transforms[j.name]=s.base[j.name]
    end
    if allowIK and (mode=="idle" or mode=="walk" or mode=="run") then
        for _,side in ipairs({"Left","Right"}) do footIK(s,side,mode) end
    elseif allowIK and mode=="climb" then
        local n=model:GetAttribute("ClimbNormal")
        if typeof(n)=="Vector3" and n.Magnitude>.5 then
            for _,side in ipairs({"Left","Right"}) do handIK(s,side,n.Unit) end
        end
    end
    if not allowIK then s.targets={} end
    s.ik=s.ik or {}
    local ikAlpha=Core.alpha(C.ikBlendRate,dt)
    for name,m in pairs(s.motors) do
        local correction=s.base[name]:Inverse()*s.transforms[name]
        s.ik[name]=(s.ik[name] or CFrame.identity):Lerp(correction,ikAlpha)
        s.transforms[name]=s.base[name]*s.ik[name]
        if m.Enabled then m.Transform=s.transforms[name] end
    end
    if (s.root.Position-camera).Magnitude<=C.audioDistance then
        for _,side in ipairs(markers) do footstep(s,side,now) end
    end
    s.visible=true
end
local function remove(player)
    local s=states[player]
    if s then clear(s);states[player]=nil end
end
Players.PlayerRemoving:Connect(remove)
RunService.PreSimulation:Connect(function(dt)
    dt=math.min(dt,.1)
    local now=os.clock()
    send()
    local camera=workspace.CurrentCamera
    if not camera then return end
    local position=camera.CFrame.Position
    local nearby={}
    for _,player in ipairs(Players:GetPlayers()) do
        local model=player.Character;local s=states[player]
        if s and (s.model~=model or not s.model.Parent) then remove(player);s=nil end
        if not s then s=init(model);states[player]=s end
        if s then
            table.insert(nearby,{player=player,state=s,distance=(s.root.Position-position).Magnitude})
        end
    end
    table.sort(nearby,function(a,b)
        if a.distance==b.distance then return a.player.UserId<b.player.UserId end
        return a.distance<b.distance
    end)
    local remoteIK=0
    for _,r in ipairs(nearby) do
        local allow=r.player==localPlayer or (r.distance<=C.ikDistance and remoteIK<3)
        if allow and r.player~=localPlayer then remoteIK+=1 end
        update(r.state,dt,position,now,allow)
    end
end)
local function clearInput()
    Controls.clear(input);send()
end
localPlayer.CharacterRemoving:Connect(clearInput)
localPlayer.CharacterAdded:Connect(clearInput)
UserInputService.WindowFocusReleased:Connect(clearInput)
UserInputService.TextBoxFocused:Connect(clearInput)
GuiService.MenuOpened:Connect(clearInput)
