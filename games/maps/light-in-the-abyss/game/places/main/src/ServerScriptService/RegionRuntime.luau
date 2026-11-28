-- Region activation is a logical signal, not destructive terrain streaming.
local Players=game:GetService("Players")
local ReplicatedStorage=game:GetService("ReplicatedStorage")
local Core=require(ReplicatedStorage:WaitForChild("PlatformShared"):WaitForChild("RegionalRuntimeCore"))
local C=require(script.Parent:WaitForChild("RuntimeProfile"))
local World=require(ReplicatedStorage:WaitForChild("Game"):WaitForChild("WorldManifest"))
local Coordinates=require(ReplicatedStorage:WaitForChild("Game"):WaitForChild("WorldCoordinates"))
local Region={}
local active={}
local started=false
local event=Instance.new("BindableEvent")
Region.Changed=event.Event
function Region.isActive(key)return active[key]~=nil end
function Region.start()
    assert(not started,"Region activation already started");started=true
    task.spawn(function()
        while true do
            local samples={}
            for _,player in ipairs(Players:GetPlayers()) do
                local m=player.Character
                local root=m and m:FindFirstChild("HumanoidRootPart")
                local h=m and m:FindFirstChildOfClass("Humanoid")
                if root and h and h.Health>0 then
                    local p,v=root.Position,root.AssemblyLinearVelocity
                    local xyz={p.X,p.Y,p.Z}
                    local layer=Coordinates.layer(World,xyz)
                    player:SetAttribute("ObservedLayerId",layer)
                    player:SetAttribute("DepthStuds",Coordinates.depth(World,xyz))
                    table.insert(samples,{id=tostring(player.UserId),position={p.X,p.Y,p.Z},velocity={v.X,v.Y,v.Z},
                        falling=(h.FloorMaterial==Enum.Material.Air and v.Y<0 and m:GetAttribute("MotionMode")~="climb" and h:GetState()~=Enum.HumanoidStateType.Swimming)})
                else
                    player:SetAttribute("ObservedLayerId",nil)
                    player:SetAttribute("DepthStuds",nil)
                end
            end
            local r=Core.activation(C.activation,samples,active,os.clock())
            active=r.active
            for _,k in ipairs(r.entered) do event:Fire(k,true) end
            for _,k in ipairs(r.left) do event:Fire(k,false) end
            script:SetAttribute("ActiveRegionCount",r.count)
            script:SetAttribute("DeferredRegionCount",#r.deferred)
            script:SetAttribute("OutsideEnvelopePlayers",#r.outside)
            script:SetAttribute("OverBudget",r.overBudget)
            task.wait(.25)
        end
    end)
end
return Region
