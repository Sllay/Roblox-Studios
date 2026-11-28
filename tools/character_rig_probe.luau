-- Staging version-pinned unparented structural construction benchmark only.
local H=game:GetService("HttpService")
local cfg=H:JSONDecode(__RS_RIG_CONFIG__)
assert(tostring(game.GameId)==cfg.universeId and tostring(game.PlaceId)==cfg.placeId,"Wrong target")
local R=game:GetService("ReplicatedStorage")
local rig=require(R:WaitForChild("PlatformShared"):WaitForChild("FixedBlockyRig"))
local profile=require(R:WaitForChild("Game"):WaitForChild("CharacterProfile"))
local players=game:GetService("Players")
local function summary(model)
    local parts,motors,constraints,sockets=0,0,0,0
    for _,c in ipairs(model:GetDescendants()) do
        if c:IsA("BasePart") then parts+=1 end
        if c:IsA("Motor6D") then motors+=1 end
        if c:IsA("AnimationConstraint") then constraints+=1 end
        if c:IsA("Attachment") then sockets+=1 end
    end
    local h=model:FindFirstChildOfClass("Humanoid")
    return {parts=parts,motors=motors,animationConstraints=constraints,attachments=sockets,
        rigType=h and h.RigType.Name or "missing",animator=h~=nil and h:FindFirstChildOfClass("Animator")~=nil}
end
local start=os.clock()
local fixed=rig.build(profile)
local fixedSeconds=os.clock()-start
local fixedSummary=summary(fixed)
local check=rig.check(fixed,profile,true)
fixed:Destroy()
local desc=Instance.new("HumanoidDescription")
desc.HeightScale=1;desc.WidthScale=1;desc.DepthScale=1;desc.HeadScale=1
desc.BodyTypeScale=0;desc.ProportionScale=0
start=os.clock()
local ok,native=pcall(function()
    return players:CreateHumanoidModelFromDescriptionAsync(desc,Enum.HumanoidRigType.R15)
end)
local nativeSeconds=os.clock()-start
desc:Destroy()
local nativeSummary=nil
if ok then nativeSummary=summary(native);native:Destroy() end
return H:JSONEncode({schemaVersion=1,universeId=cfg.universeId,placeId=cfg.placeId,profileId=profile.id,
    fixed=fixedSummary,fixedCheck=check,fixedConstructionSeconds=fixedSeconds,
    native=nativeSummary,nativeSucceeded=ok,nativeConstructionSeconds=nativeSeconds,
    diagnostic=if ok then nil else tostring(native):sub(1,200),
    noPlaceWrites=true,clientTested=false,physicsTested=false,spawnTested=false})
