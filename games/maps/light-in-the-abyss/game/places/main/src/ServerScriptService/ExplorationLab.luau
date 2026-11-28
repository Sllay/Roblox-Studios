-- Studio Play-only native water fixture. Never save or touch live terrain.
local RunService=game:GetService("RunService")
local Lab={}
function Lab.start()
    if not RunService:IsStudio() then return end
    if not workspace:FindFirstChild("ExplorationLab") then return end
    local terrain=workspace.Terrain
    local region=Region3.new(Vector3.new(60,-24,-12),Vector3.new(84,-12,12))
    local _,occupancy=terrain:ReadVoxels(region,4)
    for _,plane in ipairs(occupancy) do for _,row in ipairs(plane) do for _,value in ipairs(row) do
        if value>0 then warn("ABYSS_LAB_WATER_SKIPPED occupied");return end
    end end end
    terrain:FillBlock(CFrame.new(72,-18,0),Vector3.new(24,12,24),Enum.Material.Water)
    print("ABYSS_LAB_WATER_CREATED studio_play_only")
end
return Lab
