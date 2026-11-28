-- Pure coordinate contract; no Roblox engine dependency or transition authority.
local M={}
local function finite(x)
    return type(x)=="number" and x==x and math.abs(x)<math.huge
end
local function point(p)
    return type(p)=="table" and #p==3 and finite(p[1]) and finite(p[2]) and finite(p[3])
end
function M.inside(b,p)
    return point(p) and p[1]>=b[1] and p[1]<b[4] and p[2]>=b[2] and p[2]<b[5] and p[3]>=b[3] and p[3]<b[6]
end
function M.depth(profile,p)
    if not point(p) then return nil end
    return profile.surfaceY-p[2]
end
function M.owner(profile,p,step)
    if not M.inside(profile.bounds,p) then return nil end
    assert(finite(step) and step>0 and step%profile.voxelStuds==0,"Grid step")
    return {math.floor(p[1]/step),math.floor(p[2]/step),math.floor(p[3]/step)}
end
function M.layer(profile,p)
    if not M.inside(profile.bounds,p) then return nil,"outside_candidate" end
    for _,layer in ipairs(profile.layers) do
        if layer.bounds and M.inside(layer.bounds,p) then return layer.id,"candidate" end
    end
    return nil,"unassigned"
end
return M
