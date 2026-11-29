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
-- Safe-area-relative geometry, reserving lower screen for native joystick/jump.
function M.touchLayout(width,height)
    if type(width)~="number" or type(height)~="number" or width~=width or height~=height or width<240 or height<220 or width>10000 or height>10000 then return nil end
    local gap=6
    local size=math.min(52,math.max(38,math.floor(height*.105)))
    local total=3*size+2*gap
    local maxBottom=math.floor(height*.61)
    if total+8>maxBottom then return nil end
    local y=math.max(8,math.min(math.floor(height*.23),maxBottom-total))
    local w=math.min(66,math.max(54,math.floor(width*.10)))
    return {x=math.floor(width-w-12),y=y,width=w,height=size,gap=gap}
end
function M.cameraDrop(strength,age,mode)
    if mode=="ragdoll" or mode=="swim" or mode=="climb" or type(strength)~="number" or type(age)~="number"
        or strength~=strength or age~=age or age<0 or age>=.6 then return 0 end
    return -M.CameraMaxDrop*math.clamp(strength,0,1)*math.sin(math.pi*age/.6)
end
return M
