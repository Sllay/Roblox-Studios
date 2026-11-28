-- Fixed R15-compatible Motor6D block geometry; no avatar asset loading.
-- Shared constructor: caller must be authoritative server for player spawning.
local Rig = {}
local function xyz(v)
    return Vector3.new(v[1],v[2],v[3])
end
local function rgb(v)
    return Color3.fromRGB(v[1],v[2],v[3])
end
local function attachment(part,name,cf)
    local a=Instance.new("Attachment")
    a.Name=name
    a.CFrame=cf
    a.Parent=part
    return a
end
function Rig.build(profile)
    assert(profile.schemaVersion==1 and profile.rigType=="R15","Unsupported rig profile")
    local model=Instance.new("Model")
    model.Name="StarterCharacter"
    model:SetAttribute("RigProfileId",profile.id)
    model:SetAttribute("RigSchemaVersion",profile.schemaVersion)
    local parts={}
    local palette=profile.palettes[profile.defaultPalette]
    for _,r in ipairs(profile.parts) do
        local part=Instance.new("Part")
        part.Name=r.name
        part.Size=xyz(r.size)
        part.CFrame=CFrame.new(xyz(r.center))
        part.TopSurface=Enum.SurfaceType.Smooth
        part.BottomSurface=Enum.SurfaceType.Smooth
        part.Material=Enum.Material.SmoothPlastic
        part.Anchored=false
        part.CanCollide=r.name=="Head" or r.name=="UpperTorso" or r.name=="LowerTorso"
        part.CanTouch=true
        part.CanQuery=true
        part.Massless=r.name~="HumanoidRootPart"
        if r.palette=="hidden" then
            part.Transparency=1
            part.CanCollide=false
            part.RootPriority=127
        else
            part.Color=rgb(palette[r.palette])
        end
        part.Parent=model
        parts[r.name]=part
    end
    for _,r in ipairs(profile.joints) do
        local a,b=parts[r.parent],parts[r.child]
        local pivot=CFrame.new(xyz(r.pivot))
        local c0=a.CFrame:ToObjectSpace(pivot)
        local c1=b.CFrame:ToObjectSpace(pivot)
        attachment(a,r.name.."RigAttachment",c0)
        attachment(b,r.name.."RigAttachment",c1)
        local m=Instance.new("Motor6D")
        m.Name=r.name
        m.Part0=a
        m.Part1=b
        m.C0=c0
        m.C1=c1
        m.Parent=b
    end
    for _,r in ipairs(profile.sockets) do
        local a=attachment(parts[r.part],"AbyssSocket_"..r.id,CFrame.new(xyz(r.offset)))
        a:SetAttribute("SocketId",r.id)
    end
    local h=Instance.new("Humanoid")
    h.Name="Humanoid"
    h.RigType=Enum.HumanoidRigType.R15
    h.AutomaticScalingEnabled=false
    h.HipHeight=profile.hipHeight
    h.RequiresNeck=true
    h.BreakJointsOnDeath=false
    h.Parent=model
    local animator=Instance.new("Animator")
    animator.Parent=h
    model.PrimaryPart=parts.HumanoidRootPart
    return model
end
function Rig.check(model,profile,checkAppearance)
    local failures={}
    local function check(ok,reason)
        if not ok then table.insert(failures,reason) end
    end
    local h=model:FindFirstChildOfClass("Humanoid")
    check(h~=nil and h.RigType==Enum.HumanoidRigType.R15,"rig_type")
    check(h~=nil and not h.AutomaticScalingEnabled,"automatic_scaling")
    check(h~=nil and math.abs(h.HipHeight-profile.hipHeight)<.001,"hip_height")
    check(h~=nil and h:FindFirstChildOfClass("Animator")~=nil,"animator")
    local expected={}
    local parts=0
    local motors=0
    local sockets=0
    for _,r in ipairs(profile.parts) do
        expected[r.name]=true
        local part=model:FindFirstChild(r.name)
        if part and part:IsA("Part") then
            parts+=1
            check((part.Size-xyz(r.size)).Magnitude<.001,"size:"..r.name)
        else
            check(false,"part:"..r.name)
        end
    end
    check(model.PrimaryPart==model:FindFirstChild("HumanoidRootPart") and model.PrimaryPart~=nil,"primary_part")
    for _,r in ipairs(profile.joints) do
        local a,b=model:FindFirstChild(r.parent),model:FindFirstChild(r.child)
        local m=b and b:FindFirstChild(r.name)
        if m and m:IsA("Motor6D") then
            motors+=1
            check(m.Part0==a and m.Part1==b,"motor:"..r.name)
            local c0=profile.parts -- offsets checked against rest profile, not animated world transforms
            local pa,pb
            for _,s in ipairs(c0) do
                if s.name==r.parent then pa=xyz(s.center) end
                if s.name==r.child then pb=xyz(s.center) end
            end
            check((m.C0.Position-(xyz(r.pivot)-pa)).Magnitude<.001 and (m.C1.Position-(xyz(r.pivot)-pb)).Magnitude<.001,"pivot:"..r.name)
        else
            check(false,"joint:"..r.name)
        end
    end
    for _,r in ipairs(profile.sockets) do
        local part=model:FindFirstChild(r.part)
        local a=part and part:FindFirstChild("AbyssSocket_"..r.id)
        if a and a:IsA("Attachment") then
            sockets+=1
            check((a.Position-xyz(r.offset)).Magnitude<.001,"socket_offset:"..r.id)
        else
            check(false,"socket:"..r.id)
        end
    end
    if checkAppearance then
        for _,child in ipairs(model:GetChildren()) do
            check(not child:IsA("Accessory") and not child:IsA("CharacterAppearance") and not child:IsA("CharacterMesh"),"external_appearance:"..child.Name)
            if child:IsA("BasePart") then check(expected[child.Name]==true,"extra_body:"..child.Name) end
        end
        for _,child in ipairs(model:GetDescendants()) do
            check(not child:IsA("SpecialMesh") and not child:IsA("SurfaceAppearance") and not child:IsA("WrapLayer"),"external_geometry:"..child.Name)
        end
    end
    return {ok=#failures==0,failures=failures,parts=parts,motors=motors,sockets=sockets}
end
function Rig.applyPalette(model,profile,paletteId)
    local palette=profile.palettes[paletteId]
    assert(palette~=nil,"Unknown internal palette")
    assert(Rig.check(model,profile,false).ok,"Invalid body")
    for _,r in ipairs(profile.parts) do
        if r.palette~="hidden" then
            model[r.name].Color=rgb(palette[r.palette])
        end
    end
    model:SetAttribute("InternalPalette",paletteId)
end
function Rig.socket(model,profile,id)
    for _,r in ipairs(profile.sockets) do
        if r.id==id then
            local part=model:FindFirstChild(r.part)
            local a=part and part:FindFirstChild("AbyssSocket_"..id)
            if a and a:IsA("Attachment") then return a end
        end
    end
    return nil
end
return Rig
