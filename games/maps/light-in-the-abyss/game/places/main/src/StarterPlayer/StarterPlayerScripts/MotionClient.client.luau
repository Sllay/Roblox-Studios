-- Keep native Roblox PlayerModule, Animate and Animator. Only send extra
-- sprint/climb intents, add a native climb clip when available, and report
-- approximate material contacts. No manual pose/Motor6D writers.
local Players=game:GetService("Players")
local RunService=game:GetService("RunService")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local ContextActionService=game:GetService("ContextActionService")
local UserInputService=game:GetService("UserInputService")
local GuiService=game:GetService("GuiService")
local Debris=game:GetService("Debris")
local Core=require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("CharacterMotionCore"))
local folder=ReplicatedStorage:WaitForChild("Game")
local Controls=require(folder:WaitForChild("CharacterControls"))
local audio=require(folder:WaitForChild("FootstepProfile"))
local remote=folder:WaitForChild("MotionIntent")
local player=Players.LocalPlayer
local input=Controls.new()
local sources={}
local buttons={}
local held={}
local activeSounds=0
local stepSignal=Instance.new("BindableEvent")
stepSignal.Name="FootstepContact";stepSignal.Parent=script
local actions={
    {name="AbyssClimbUp",title="Subir",keys={Enum.KeyCode.E,Enum.KeyCode.ButtonR2}},
    {name="AbyssClimbDown",title="Descer",keys={Enum.KeyCode.Q,Enum.KeyCode.ButtonL2}},
    {name="AbyssSprint",title="Correr",keys={Enum.KeyCode.LeftShift,Enum.KeyCode.ButtonL3}},
}
local function send()
    local value=Controls.poll(input,os.clock())
    if value then remote:FireServer("controls",value) end
end
local function setSource(name,key,down)
    local state=sources[name]
    if not state then return false end
    state[key]=if down then true else nil
    local pressed=next(state)~=nil
    Controls.set(input,name,pressed)
    local button=buttons[name]
    if button then button.BackgroundTransparency=if pressed then .08 else .32 end
    send()
    return true
end
local function clearInput()
    table.clear(held)
    for _,state in pairs(sources) do table.clear(state) end
    for _,button in pairs(buttons) do button.BackgroundTransparency=.32 end
    Controls.clear(input);send()
end
local function action(name,state,obj)
    if state~=Enum.UserInputState.Begin and state~=Enum.UserInputState.End and state~=Enum.UserInputState.Cancel then return Enum.ContextActionResult.Pass end
    if state==Enum.UserInputState.Begin and UserInputService:GetFocusedTextBox() then return Enum.ContextActionResult.Pass end
    if setSource(name,if obj then tostring(obj.KeyCode) else "unknown",state==Enum.UserInputState.Begin) then return Enum.ContextActionResult.Sink end
    return Enum.ContextActionResult.Pass
end
for _,a in ipairs(actions) do
    sources[a.name]={}
    -- Do not create ContextActionService touch buttons over native jump.
    ContextActionService:BindAction(a.name,action,false,table.unpack(a.keys))
end

-- A single safe-area stack in the upper-middle right; native thumbstick and
-- jump remain untouched. Real touch identities support simultaneous holds.
local gui=Instance.new("ScreenGui")
gui.Name="AbyssExtraControls";gui.ResetOnSpawn=false
gui.IgnoreGuiInset=false;gui.ScreenInsets=Enum.ScreenInsets.CoreUISafeInsets
gui.DisplayOrder=4;gui.Enabled=UserInputService.TouchEnabled
gui.Parent=player:WaitForChild("PlayerGui")
local canvas=Instance.new("Frame")
canvas.Name="SafeArea";canvas.BackgroundTransparency=1;canvas.Size=UDim2.fromScale(1,1);canvas.Parent=gui
for i,a in ipairs(actions) do
    local button=Instance.new("TextButton")
    button.Name=a.name;button.Text=a.title
    button.AnchorPoint=Vector2.new(0,0);button.AutoButtonColor=false
    button.BackgroundColor3=Color3.fromRGB(28,39,46);button.BackgroundTransparency=.32
    button.TextColor3=Color3.fromRGB(242,247,249);button.TextSize=12
    button.Font=Enum.Font.GothamMedium
    button.BorderSizePixel=0
    local corner=Instance.new("UICorner");corner.CornerRadius=UDim.new(0,10);corner.Parent=button
    button.Parent=canvas;buttons[a.name]=button
    button.InputBegan:Connect(function(obj)
        if obj.UserInputType~=Enum.UserInputType.Touch or UserInputService:GetFocusedTextBox() then return end
        if held[obj] then return end
        held[obj]=a.name;setSource(a.name,obj,true)
    end)
end
local function resize()
    local size=canvas.AbsoluteSize
    local layout=Controls.touchLayout(size.X,size.Y)
    for i,a in ipairs(actions) do
        local button=buttons[a.name]
        button.Visible=layout~=nil
        if layout then
            button.Size=UDim2.fromOffset(layout.width,layout.height)
            button.Position=UDim2.fromOffset(layout.x,layout.y+(i-1)*(layout.height+layout.gap))
        end
    end
    if not layout then clearInput() end
end
canvas:GetPropertyChangedSignal("AbsoluteSize"):Connect(resize);resize()
UserInputService.InputEnded:Connect(function(obj)
    local name=held[obj]
    if name then held[obj]=nil;setSource(name,obj,false) end
end)
player.CharacterRemoving:Connect(clearInput)
player.CharacterAdded:Connect(clearInput)
UserInputService.WindowFocusReleased:Connect(clearInput)
UserInputService.TextBoxFocused:Connect(clearInput)
GuiService.MenuOpened:Connect(clearInput)

local current,humanoid,root,climbTrack,climbAttempted
local phase,lastStep=0,0
local function releaseTrack()
    if climbTrack then climbTrack:Stop(.15);climbTrack:Destroy();climbTrack=nil end
end
local function changeCharacter(model)
    releaseTrack()
    current=model;humanoid=model and model:FindFirstChildOfClass("Humanoid")
    root=model and model:FindFirstChild("HumanoidRootPart")
    climbAttempted=false;phase=0;lastStep=0
end
local function nativeClimb(mode)
    if mode~="climb" or humanoid.Health<=0 then
        if climbTrack and climbTrack.IsPlaying then climbTrack:Stop(.15) end
        return
    end
    if not climbTrack and not climbAttempted then
        local animate=current:FindFirstChild("Animate")
        local clipFolder=animate and animate:FindFirstChild("climb")
        local clip=clipFolder and clipFolder:FindFirstChildWhichIsA("Animation",true)
        local animator=humanoid:FindFirstChildOfClass("Animator")
        if clip and animator then
            climbAttempted=true
            local ok,track=pcall(function()return animator:LoadAnimation(clip)end)
            if ok then
                climbTrack=track;climbTrack.Priority=Enum.AnimationPriority.Action
                climbTrack.Looped=true
            else warn("ABYSS_NATIVE_CLIMB_CLIP_UNAVAILABLE") end
        end
    end
    if climbTrack then
        if not climbTrack.IsPlaying then climbTrack:Play(.15) end
        climbTrack:AdjustSpeed(math.clamp(math.abs(root.AssemblyLinearVelocity.Y)/5,.25,2))
    end
end
local function footstep(side,now)
    if now-lastStep<Core.Config.stepMinInterval then return end
    local foot=current:FindFirstChild(side.."Foot")
    if not foot or not foot:IsA("BasePart") then return end
    local p=RaycastParams.new()
    p.FilterType=Enum.RaycastFilterType.Exclude;p.FilterDescendantsInstances={current}
    p.RespectCanCollide=true;p.IgnoreWater=true
    local hit=workspace:Raycast(foot.Position+Vector3.new(0,.3,0),Vector3.new(0,-1.5,0),p)
    if not hit or hit.Normal.Y<.5 then return end
    lastStep=now
    local material=hit.Material.Name
    local cue=audio.materialCues[material] or audio.defaultCue
    stepSignal:Fire(current,side,material,cue,hit.Position)
    -- Default Roblox character sounds remain enabled. No extra audio unless
    -- the material-specific asset is explicitly approved.
    local id=audio.approvedAssets[cue]
    if not id or activeSounds>=4 then return end
    local sound=Instance.new("Sound")
    sound.SoundId="rbxassetid://"..id;sound.Volume=.35
    sound.RollOffMaxDistance=45;sound.Parent=foot;activeSounds+=1
    sound.Destroying:Once(function()activeSounds=math.max(0,activeSounds-1)end)
    sound.Ended:Once(function()sound:Destroy()end)
    Debris:AddItem(sound,5);sound:Play()
end
local acc=0
RunService.Heartbeat:Connect(function(dt)
    send()
    acc+=dt;if acc<.05 then return end
    local elapsed=math.min(acc,.1);acc=0
    local model=player.Character
    if model~=current or not humanoid or not root then changeCharacter(model) end
    if not current or not humanoid or not root or current:GetAttribute("AvatarSource")~="roblox_native_r15" then return end
    local mode=current:GetAttribute("MotionMode")
    nativeClimb(mode)
    if humanoid.Health<=0 or (mode~="walk" and mode~="run") or humanoid.FloorMaterial==Enum.Material.Air then
        phase=0;return
    end
    local v=root.AssemblyLinearVelocity
    local speed=Vector3.new(v.X,0,v.Z).Magnitude
    local nextPhase,markers=Core.phaseAdvance(phase,mode,speed,elapsed)
    phase=nextPhase%1
    -- Approximate contact cadence, not a claim of animation-marker parity.
    for _,side in ipairs(markers) do footstep(side,os.clock()) end
end)
