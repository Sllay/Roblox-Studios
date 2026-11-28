-- Client-only atmosphere, approved audio, minimal exploration HUD and local metrics.
local Players=game:GetService("Players")
local Lighting=game:GetService("Lighting")
local SoundService=game:GetService("SoundService")
local RunService=game:GetService("RunService")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local HttpService=game:GetService("HttpService")
local Debris=game:GetService("Debris")
local player=Players.LocalPlayer
local folder=ReplicatedStorage:WaitForChild("Game")
local Profile=require(folder:WaitForChild("ExplorationProfile"))
local Policy=require(folder:WaitForChild("ExplorationPolicy"))
local gui=Instance.new("ScreenGui");gui.Name="AbyssNavigation";gui.ResetOnSpawn=false;gui.Parent=player:WaitForChild("PlayerGui")
local label=Instance.new("TextLabel")
label.Name="Status";label.AnchorPoint=Vector2.new(.5,0);label.Position=UDim2.fromScale(.5,.035)
label.Size=UDim2.new(.92,0,0,36);label.BackgroundTransparency=1;label.TextColor3=Color3.new(1,1,1)
label.TextStrokeTransparency=.25;label.Font=Enum.Font.GothamMedium;label.TextScaled=true;label.TextWrapped=true;label.Visible=false;label.Parent=gui
local limit=Instance.new("UITextSizeConstraint");limit.MinTextSize=10;limit.MaxTextSize=15;limit.Parent=label
local loops={};local shots=0;local lastModel,lastMode,lastLanding,lastStage=nil,nil,nil,0
local function playShot(cue,volume,root)
    local selected=Policy.selectCues({[cue]=volume},Profile.approvedAssets,1)
    if #selected==0 or shots>=Profile.maxOneShots or not root then return end
    local sound=Instance.new("Sound");sound.SoundId="rbxassetid://"..selected[1].id
    sound.Volume=selected[1].gain;sound.RollOffMaxDistance=40;sound.Parent=root;shots+=1
    sound.Destroying:Once(function() shots=math.max(0,shots-1) end)
    sound.Ended:Once(function() sound:Destroy() end)
    Debris:AddItem(sound,6);sound:Play()
end
local function audio(gains,alpha)
    local wanted={}
    for _,r in ipairs(Policy.selectCues(gains,Profile.approvedAssets,Profile.maxLoops)) do wanted[r.cue]=r end
    -- Remove obsolete loops before admitting new ones; absolute voice cap.
    for cue,sound in pairs(loops) do
        local r=wanted[cue]
        local target=if r then r.gain else 0
        sound.Volume+=(target-sound.Volume)*alpha
        if not r and sound.Volume<.005 then sound:Destroy();loops[cue]=nil end
    end
    local count=0;for _ in pairs(loops) do count+=1 end
    for _,r in ipairs(Policy.selectCues(gains,Profile.approvedAssets,Profile.maxLoops)) do
        if not loops[r.cue] and count<Profile.maxLoops then
            local sound=Instance.new("Sound");sound.Name="Abyss_"..r.cue;sound.SoundId="rbxassetid://"..r.id
            sound.Looped=true;sound.Volume=0;sound.Parent=SoundService;sound:Play();loops[r.cue]=sound;count+=1
        end
    end
end
local function color(rgb)return Color3.fromRGB(rgb[1],rgb[2],rgb[3]) end
local stats=Policy.newTelemetry();local elapsed,update=0,0
RunService.RenderStepped:Connect(function(dt)
    local model=player.Character
    local mode=model and model:GetAttribute("MotionMode")
    Policy.record(stats,dt,mode)
    elapsed+=dt;update+=dt
    if elapsed>=Profile.telemetrySeconds then
        local summary=Policy.summary(stats)
        if summary then print("ABYSS_CLIENT_TELEMETRY "..HttpService:JSONEncode(summary)) end
        elapsed=0;stats=Policy.newTelemetry()
    end
    if update<.1 then return end
    local alpha=1-math.exp(-3*math.min(update,.5));update=0
    local depth=player:GetAttribute("DepthStuds")
    local env=Policy.environment(Profile,depth or 0)
    Lighting.Ambient=Lighting.Ambient:Lerp(color(env.ambientRGB),alpha)
    Lighting.OutdoorAmbient=Lighting.OutdoorAmbient:Lerp(color(env.ambientRGB),alpha)
    Lighting.FogColor=Lighting.FogColor:Lerp(color(env.fogRGB),alpha)
    -- End first when expanding, start first when contracting to preserve a valid range.
    local start=Lighting.FogStart+(env.fogStartStuds-Lighting.FogStart)*alpha
    local finish=Lighting.FogEnd+(env.fogEndStuds-Lighting.FogEnd)*alpha
    Lighting.FogStart=math.min(start,Lighting.FogEnd-.01)
    Lighting.FogEnd=math.max(finish,Lighting.FogStart+.01)
    Lighting.Brightness+=(env.brightness-Lighting.Brightness)*alpha
    audio(env.audioCueGains,alpha)
    local root=model and model:FindFirstChild("HumanoidRootPart")
    local h=model and model:FindFirstChildOfClass("Humanoid")
    local stage=model and model:GetAttribute("CurseStage") or 0
    local text=if h and h.Health>0 then Policy.navigation(depth,mode,model:GetAttribute("ClimbStamina"),stage) else nil
    label.Visible=text~=nil;if text then label.Text=text end
    local landing=model and model:GetAttribute("LandingAt")
    if model~=lastModel then lastModel=model;lastMode=mode;lastLanding=landing;lastStage=stage;return end
    if mode~=lastMode and Profile.modeCues[mode] then playShot(Profile.modeCues[mode],.28,root) end
    if landing and landing~=lastLanding and workspace:GetServerTimeNow()-landing<.7 then
        playShot(Profile.landingCue,math.clamp(model:GetAttribute("LandingStrength") or 0,0,1)*.55,root)
    end
    if stage>lastStage then playShot(Profile.curseCue,.35,root) end
    lastMode=mode;lastLanding=landing;lastStage=stage
end)
