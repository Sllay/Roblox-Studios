-- Roblox-generated R15, not an authored body. Server owns spawn lifecycle.
local Players=game:GetService("Players")
local StarterPlayer=game:GetService("StarterPlayer")
local Motion=require(script.Parent:WaitForChild("MotionServer"))
local Runtime=require(script.Parent:WaitForChild("RuntimeService"))
local Controller={}
local active={}
local started=false
local required={"HumanoidRootPart","Head","UpperTorso","LowerTorso","LeftUpperArm","LeftLowerArm","LeftHand","RightUpperArm","RightLowerArm","RightHand","LeftUpperLeg","LeftLowerLeg","LeftFoot","RightUpperLeg","RightLowerLeg","RightFoot"}
local function check(model)
    if not model or not model:IsA("Model") then return nil,"missing_model" end
    local h=model:FindFirstChildOfClass("Humanoid")
    if not h or h.RigType~=Enum.HumanoidRigType.R15 then return nil,"not_R15" end
    for _,name in ipairs(required) do
        local part=model:FindFirstChild(name)
        if not part or not part:IsA("BasePart") then return nil,"missing_"..name end
    end
    local root=model.HumanoidRootPart
    if not h:FindFirstChildOfClass("Animator") then return nil,"missing_native_animator" end
    if model:GetAttribute("RigProfileId")~=nil then return nil,"legacy_fixed_rig" end
    return h,root
end
local function createNativeTemplate()
    -- The official factory provides Roblox's default R15 parts, attachments
    -- and motor axes. No hand-authored mesh, Motor6D or body package ID.
    local d=Instance.new("HumanoidDescription")
    d.UseAvatarSettings=false
    d.BodyTypeScale=0
    d.ProportionScale=0
    d.HeightScale=1;d.WidthScale=1;d.DepthScale=1;d.HeadScale=1
    local ok,model=pcall(function()
        return Players:CreateHumanoidModelFromDescriptionAsync(d,Enum.HumanoidRigType.R15)
    end)
    d:Destroy()
    assert(ok and typeof(model)=="Instance","Native R15 generation failed: "..tostring(model))
    local generated=model:FindFirstChildOfClass("Humanoid")
    if generated and not generated:FindFirstChildOfClass("Animator") then Instance.new("Animator").Parent=generated end
    local h,root=check(model)
    if not h then model:Destroy();error("Native template invalid: "..tostring(root)) end
    model.Name="StarterCharacter"
    model.PrimaryPart=root
    h.AutoRotate=true
    h.BreakJointsOnDeath=false
    model:SetAttribute("AvatarSource","roblox_native_r15")
    return model
end
function Controller.start()
    assert(not started,"Character lifecycle already started")
    started=true
    Players.CharacterAutoLoads=false
    StarterPlayer.LoadCharacterAppearance=false
    assert(not StarterPlayer:FindFirstChild("StarterCharacter"),"Unexpected authored StarterCharacter")
    local template=createNativeTemplate()
    Runtime.configureNativeBody(template)
    template.Parent=StarterPlayer
    local function add(player)
        if active[player] then return end
        local state={generation=0,loading=false}
        active[player]=state
        local function spawnCharacter(afterDeath)
            if state.loading or player.Parent~=Players or active[player]~=state then return end
            state.loading=true
            state.generation+=1
            local generation=state.generation
            local reservation=Runtime.prepareSpawn(player,afterDeath==true)
            if not reservation then
                state.loading=false;player:Kick("Nenhum ponto seguro nesta camada.");return
            end
            -- Complete the engine's load (including spawn placement) before
            -- finalizing the safe reservation. CharacterAdded fires earlier.
            local ok,err=pcall(function() player:LoadCharacterAsync() end)
            state.loading=false
            if active[player]~=state or player.Parent~=Players or state.generation~=generation then return end
            if not ok then
                warn("NATIVE_R15_SPAWN_FAILED",player.UserId,tostring(err))
                player:Kick("Falha ao carregar personagem.");return
            end
            local model=player.Character
            local h,root=check(model)
            if not h then
                warn("NATIVE_R15_REJECT",player.UserId,tostring(root))
                if model then model:Destroy() end
                player:Kick("Personagem R15 indisponível.");return
            end
            h.AutoRotate=true
            h.BreakJointsOnDeath=false
            model:SetAttribute("AvatarSource","roblox_native_r15")
            if not Runtime.finishSpawn(player,model,reservation) then
                model:Destroy();player:Kick("Nenhum ponto de nascimento seguro disponível.");return
            end
            Motion.attach(player,model)
            print("ABYSS_NATIVE_R15_READY",player.UserId,h.RigType.Name,h.HipHeight,root.CFrame.LookVector)
            local handled=false
            local function died()
                if handled then return end
                handled=true
                Runtime.death(player,model)
                task.delay(Players.RespawnTime,function()
                    if active[player]==state and state.generation==generation and player.Parent==Players then
                        spawnCharacter(true)
                    end
                end)
            end
            h.Died:Once(died)
            if h.Health<=0 then died() end
        end
        task.spawn(function()
            local ok,why=Runtime.open(player)
            if not ok then
                if player.Parent==Players then player:Kick("Save indisponível: "..tostring(why)) end
                return
            end
            spawnCharacter(false)
        end)
    end
    Players.PlayerRemoving:Connect(function(player) active[player]=nil end)
    Players.PlayerAdded:Connect(add)
    for _,player in ipairs(Players:GetPlayers()) do add(player) end
end
return Controller
