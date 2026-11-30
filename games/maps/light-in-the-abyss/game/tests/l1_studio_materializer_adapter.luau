-- Only for a separately assembled disposable Studio test place.
-- Not connected to the official Boot or to any publication workflow.
local RunService=game:GetService("RunService")
local Terrain=workspace.Terrain
local channels={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local M={}
function M.new()
    assert(RunService:IsStudio() and RunService:IsServer(),"Disposable Studio server only")
    local started=os.clock()
    local function region(k)
        local lo=Vector3.new(k[1],k[2],k[3])*128
        return Region3.new(lo,lo+Vector3.one*128)
    end
    return {
        read=function(k) return Terrain:ReadVoxelChannels(region(k),4,channels) end,
        write=function(k,data) Terrain:WriteVoxelChannels(region(k),4,data) end,
        yieldBudget=function()
            if os.clock()-started>=.008 then task.wait();started=os.clock() end
        end,
    }
end
return M
