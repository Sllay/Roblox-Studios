-- Read-only engine envelope/Vector3 precision observations. No terrain or instance writes.
local HttpService = game:GetService("HttpService")
local terrain = workspace.Terrain
local ext = terrain.MaxExtents
local function xyz(v)
    return {v.X, v.Y, v.Z}
end
local readings = {}
local min, max = ext.Min, ext.Max
local cells = {
    Vector3.new(0,0,0),
    Vector3.new(0,min.Y,0),
    Vector3.new(0,max.Y-1,0),
    Vector3.new(min.X,0,0),
    Vector3.new(max.X-1,0,0),
    Vector3.new(0,0,min.Z),
    Vector3.new(0,0,max.Z-1),
}
for _, cell in ipairs(cells) do
    local p = cell*4
    local ok, result = pcall(function()
        local region = Region3.new(p,p+Vector3.new(4,4,4))
        local data = terrain:ReadVoxelChannels(region,4,{"SolidMaterial","SolidOccupancy","LiquidOccupancy"})
        return {solid = data.SolidOccupancy[1][1][1], liquid = data.LiquidOccupancy[1][1][1], material = data.SolidMaterial[1][1][1].Name}
    end)
    table.insert(readings,{cell=xyz(cell),ok=ok,value=if ok then result else nil,diagnostic=if ok then nil else tostring(result):sub(1,200)})
end
local precision = {}
for _, y in ipairs({0, -10000, -30000, -60000, -100000, min.Y*4+4, max.Y*4-4}) do
    local base = Vector3.new(0,y,0)
    local increments = {}
    for _, delta in ipairs({0.001,0.01,0.1,1,4}) do
        local nextPosition = Vector3.new(0,y+delta,0)
        table.insert(increments,{requested=delta,observed=nextPosition.Y-base.Y})
    end
    table.insert(precision,{y=y,increments=increments})
end
return HttpService:JSONEncode({
    schemaVersion=1,universeId=tostring(game.GameId),placeId=tostring(game.PlaceId),
    maxExtentsCells={min=xyz(min),max=xyz(max)},resolution=4,readings=readings,
    precision=precision,fallenPartsDestroyHeight=workspace.FallenPartsDestroyHeight,
    noPlaceWrites=true,physicsTested=false,clientTested=false
})
