-- Pure T1 survival policy; server owns samples and saved progress.
local M={}
M.Config=table.freeze({freeRise=8,rearmDrop=8,maxDose=100,recovery=.35,sampleInterval=.2,maxGap=.8,
    depthScale=512,dosePerStud=.7,maxHorizontalSpeed=48,maxUpSpeed=45,maxDownSpeed=260,slack=4})
local C=M.Config
local function finite(x)return type(x)=="number" and x==x and math.abs(x)<math.huge end
local function point(p)return type(p)=="table" and #p==3 and finite(p[1]) and finite(p[2]) and finite(p[3]) end
function M.validAnchor(cfg,layer,anchor)
    for _,a in ipairs(cfg.anchors) do
        if a.layerId==layer and a.id==anchor and a.enabled==true then return true end
    end
    return false
end
function M.deathOnce(state,model)
    if state.activeModel~=model or model==nil or state.dead then return false end
    state.dead=true
    return true
end
function M.intensity(world,p,relief)
    if not point(p) then return 0 end
    local depth=world.surfaceY-p[2]
    if depth<=0 then return 0 end
    local value=math.clamp(depth/C.depthScale,0,1)
    -- Smooth radial attenuation; overlap chooses strongest relief, not multiplicative decay.
    local reduction=0
    for _,zone in ipairs(relief or {}) do
        local dx,dy,dz=p[1]-zone.center[1],p[2]-zone.center[2],p[3]-zone.center[3]
        local q=math.clamp(1-math.sqrt(dx*dx+dy*dy+dz*dz)/zone.radius,0,1)
        reduction=math.max(reduction,zone.strength*q*q*(3-2*q))
    end
    return value*(1-math.clamp(reduction,0,1))
end
function M.new()
    return {dose=0,last=nil,lastTime=nil,low=nil,peak=nil}
end
function M.rebase(s,p,now)
    s.last=if point(p) then table.clone(p) else nil
    s.lastTime=if finite(now) then now else nil
    s.low=if s.last then p[2] else nil;s.peak=s.low
end
function M.stage(dose)
    if dose>=75 then return 3 elseif dose>=45 then return 2 elseif dose>=20 then return 1 end
    return 0
end
function M.speedMultiplier(dose)
    return 1-.2*math.clamp(dose/C.maxDose,0,1)
end
function M.advance(s,world,p,now,resting,eligible,relief)
    if not eligible or not point(p) or not finite(now) then M.rebase(s,nil,nil);return 0,"ineligible" end
    if not s.last or not s.lastTime then M.rebase(s,p,now);return 0,"baseline" end
    local dt=now-s.lastTime
    local dx,dy,dz=p[1]-s.last[1],p[2]-s.last[2],p[3]-s.last[3]
    if dt<=0 or dt>C.maxGap or math.sqrt(dx*dx+dz*dz)>C.maxHorizontalSpeed*dt+C.slack
        or dy>C.maxUpSpeed*dt+C.slack or -dy>C.maxDownSpeed*dt+C.slack then
        M.rebase(s,p,now);return 0,"discontinuity"
    end
    local priorPeak=s.peak
    if p[2]<=s.peak-C.rearmDrop then
        s.low=p[2];s.peak=p[2];priorPeak=p[2]
    else
        s.low=math.min(s.low,p[2]);s.peak=math.max(s.peak,p[2])
    end
    local credited=math.max(0,s.peak-math.max(priorPeak,s.low+C.freeRise))
    local mid={ (p[1]+s.last[1])/2,(p[2]+s.last[2])/2,(p[3]+s.last[3])/2 }
    local added=credited*M.intensity(world,mid,relief)*C.dosePerStud
    if added>0 then s.dose=math.min(C.maxDose,s.dose+added)
    elseif resting and math.abs(dy)<.5 then s.dose=math.max(0,s.dose-C.recovery*dt) end
    s.last=table.clone(p);s.lastTime=now
    return added,"sample"
end
return M
