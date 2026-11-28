-- Portable game input state and bounded camera feedback; no engine globals.
local M={}
M.Refresh=.18
M.MinInterval=.08
M.CameraRate=12
M.CameraMaxDrop=.32
function M.new()
    return {up=false,down=false,sprint=false,dirty=true,lastSent=-math.huge}
end
function M.set(s,action,pressed)
    assert(type(pressed)=="boolean","Pressed state")
    local key=if action=="AbyssClimbUp" then "up" elseif action=="AbyssClimbDown" then "down" elseif action=="AbyssSprint" then "sprint" else nil
    if not key then return false end
    if s[key]~=pressed then s[key]=pressed;s.dirty=true end
    return true
end
function M.clear(s)
    s.up=false;s.down=false;s.sprint=false;s.dirty=true
end
function M.snapshot(s)
    return {climb=(if s.up then 1 else 0)-(if s.down then 1 else 0),sprint=s.sprint}
end
function M.poll(s,now)
    local elapsed=now-s.lastSent
    if elapsed<M.MinInterval then return nil end
    local active=s.up or s.down or s.sprint
    if not s.dirty and (not active or elapsed<M.Refresh) then return nil end
    s.dirty=false;s.lastSent=now
    return M.snapshot(s)
end
function M.cameraDrop(strength,age,mode)
    if mode=="ragdoll" or mode=="swim" or mode=="climb" or type(strength)~="number" or type(age)~="number"
        or strength~=strength or age~=age or age<0 or age>=.6 then return 0 end
    return -M.CameraMaxDrop*math.clamp(strength,0,1)*math.sin(math.pi*age/.6)
end
return M
