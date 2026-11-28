-- Server-only owner of the fixed character lifecycle. No client appearance input.
local Players=game:GetService("Players")
local StarterPlayer=game:GetService("StarterPlayer")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local Rig=require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("FixedBlockyRig"))
local Profile=require(ReplicatedStorage:WaitForChild("Game"):WaitForChild("CharacterProfile"))
local Motion=require(script.Parent:WaitForChild("MotionServer"))
local Runtime=require(script.Parent:WaitForChild("RuntimeService"))
local Controller={}
local started=false
local active={}
function Controller.start()
    assert(not started,"Character lifecycle already started")
    started=true
    Players.CharacterAutoLoads=false
    StarterPlayer.LoadCharacterAppearance=false
    assert(not StarterPlayer:FindFirstChild("StarterCharacter"),"Unexpected existing StarterCharacter")
    local template=Rig.build(Profile)
    assert(Rig.check(template,Profile,true).ok,"Invalid StarterCharacter")
    template.Parent=StarterPlayer
    local function add(player)
        if active[player] then return end
        local state={generation=0,loading=false,reservation=nil}
        active[player]=state
        local spawnCharacter
        local function onCharacter(model)
            state.generation+=1
            local generation=state.generation
            local h=model:WaitForChild("Humanoid",10)
            if not h or player.Character~=model or active[player]~=state then return end
            local result=Rig.check(model,Profile,true)
            if not result.ok then
                warn("FIXED_RIG_REJECT",player.UserId,table.concat(result.failures,","))
                model:Destroy()
                return -- fail closed; do not spin respawn on malformed engine output
            end
            if not state.reservation or not Runtime.finishSpawn(player,model,state.reservation) then
                model:Destroy();player:Kick("Nenhum ponto de nascimento seguro disponível.");return
            end
            state.reservation=nil
            Rig.applyPalette(model,Profile,Profile.defaultPalette)
            Motion.attach(player,model)
            h.Died:Once(function()
                Runtime.death(player,model)
                task.delay(Players.RespawnTime,function()
                    if active[player]==state and state.generation==generation and player.Parent==Players then
                        spawnCharacter(true)
                    end
                end)
            end)
        end
        spawnCharacter=function(afterDeath)
            if state.loading or player.Parent~=Players or active[player]~=state then return end
            state.loading=true
            state.reservation=Runtime.prepareSpawn(player,afterDeath==true)
            if not state.reservation then
                state.loading=false;player:Kick("Nenhum ponto seguro nesta camada.");return
            end
            local ok,err=pcall(function() player:LoadCharacterAsync() end)
            state.loading=false
            if not ok then
                warn("FIXED_RIG_SPAWN_FAILED",player.UserId,tostring(err))
                if player.Parent==Players then player:Kick("Falha ao carregar personagem.") end
            end
        end
        state.connection=player.CharacterAdded:Connect(onCharacter)
        task.spawn(function()
            local ok,why=Runtime.open(player)
            if not ok then
                if player.Parent==Players then player:Kick("Save indisponível: "..tostring(why)) end
                return
            end
            spawnCharacter(false)
        end)
    end
    Players.PlayerRemoving:Connect(function(player)
        local state=active[player]
        active[player]=nil
        if state and state.connection then state.connection:Disconnect() end
    end)
    Players.PlayerAdded:Connect(add)
    for _,player in ipairs(Players:GetPlayers()) do add(player) end
end
return Controller
