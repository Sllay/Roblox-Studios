-- Keep Roblox Classic camera and native collision/zoom. Only local landing offset.
local Players=game:GetService("Players")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local RunService=game:GetService("RunService")
local player=Players.LocalPlayer
local Controls=require(ReplicatedStorage:WaitForChild("Game"):WaitForChild("CharacterControls"))
local Motion=require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("CharacterMotionCore"))
local current
local offset=0
local function reset()
    if current and current.Parent then current.CameraOffset=Vector3.zero end
    current=nil;offset=0
end
player.CharacterRemoving:Connect(reset)
RunService:BindToRenderStep("AbyssLandingCamera",Enum.RenderPriority.Camera.Value-1,function(dt)
    local model=player.Character
    local humanoid=model and model:FindFirstChildOfClass("Humanoid")
    if current~=humanoid then reset();current=humanoid end
    if not current then return end
    local camera=workspace.CurrentCamera
    if not camera or camera.CameraSubject~=current or camera.CameraType~=Enum.CameraType.Custom or current.Health<=0 then
        current.CameraOffset=Vector3.zero;offset=0;return
    end
    local age=workspace:GetServerTimeNow()-(model:GetAttribute("LandingAt") or 0)
    local target=Controls.cameraDrop(model:GetAttribute("LandingStrength") or 0,age,model:GetAttribute("MotionMode"))
    offset+=(target-offset)*Motion.alpha(Controls.CameraRate,math.clamp(dt,0,.1))
    current.CameraOffset=Vector3.new(0,offset,0)
end)
