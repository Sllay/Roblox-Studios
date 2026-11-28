-- Portable motion math and authoritative policy; no Roblox globals.
local M={}
M.Config=table.freeze({
    walkSpeed=9,runSpeed=16,climbSpeed=5,climbReach=2.35,wallDistance=1.05,
    climbMaxNormalY=.28,staminaMax=100,staminaDrain=18,staminaRegen=12,
    staminaStart=12,commandLease=.55,climbCooldown=.45,
    landingMin=12,landingMax=62,ragdollImpact=62,ragdollSeconds=1.2,
    ragdollRecoverSpeed=5,blendRate=14,ikBlendRate=18,viewDistance=160,ikDistance=52,audioDistance=45,
    walkStride=5.4,runStride=8.6,stepMinInterval=.11,
})
M.Joints=table.freeze({"Root","Waist","Neck","LeftShoulder","LeftElbow","LeftWrist","LeftHip","LeftKnee","LeftAnkle","RightShoulder","RightElbow","RightWrist","RightHip","RightKnee","RightAnkle"})
M.ClimbMaterials=table.freeze({Rock=true,Slate=true,Basalt=true,Limestone=true,Sandstone=true,Cobblestone=true,Concrete=true,Brick=true})
local C=M.Config
local tau=2*math.pi
local function clamp(x,a,b)return math.max(a,math.min(b,x)) end
local function finite(x)return type(x)=="number" and x==x and math.abs(x)<math.huge end
function M.alpha(rate,dt)
    assert(finite(dt) and dt>=0,"Invalid dt")
    return 1-math.exp(-rate*dt)
end
function M.validCommand(kind,value)
    if kind=="controls" then
        if type(value)~="table" or not M.validCommand("climb",value.climb) or not M.validCommand("sprint",value.sprint) then return false end
        for k in pairs(value) do if k~="climb" and k~="sprint" then return false end end
        return true
    end
    return (kind=="climb" and finite(value) and (value==-1 or value==0 or value==1))
        or (kind=="sprint" and type(value)=="boolean")
end
function M.climbAllowed(material,normalY,distance,anchored,stamina,cooldown)
    return M.ClimbMaterials[material]==true and anchored==true and finite(normalY) and math.abs(normalY)<=C.climbMaxNormalY
        and finite(distance) and distance>=.05 and distance<=C.climbReach
        and finite(stamina) and stamina>=C.staminaStart and finite(cooldown) and cooldown<=0
end
function M.stamina(value,climbing,dt,grounded)
    return clamp(value+(if climbing then -C.staminaDrain elseif grounded then C.staminaRegen else 0)*clamp(dt,0,.1),0,C.staminaMax)
end
function M.impact(speed)
    if not finite(speed) then return 0,false end
    speed=math.max(0,speed)
    return clamp((speed-C.landingMin)/(C.landingMax-C.landingMin),0,1),speed>=C.ragdollImpact
end
function M.chooseMode(grounded,vertical,speed,swim,climb,ragdoll)
    if ragdoll then return "ragdoll" end
    if climb then return "climb" end
    if swim then return "swim" end
    if not grounded then return if vertical>1.5 then "jump" else "fall" end
    if speed<.6 then return "idle" end
    return if speed>C.walkSpeed*1.18 then "run" else "walk"
end
function M.phaseAdvance(old,mode,speed,dt)
    assert(finite(old) and old>=0 and finite(speed) and speed>=0 and finite(dt) and dt>=0,"Invalid phase input")
    local stride=if mode=="run" then C.runStride elseif mode=="walk" then C.walkStride elseif mode=="climb" then 3.2 elseif mode=="swim" then 5 else nil
    if not stride then return old,{} end
    local new=old+clamp(speed,0,25)*math.min(dt,.1)/stride
    local boundary=math.floor(new*2+.5)/2
    if math.abs(new-boundary)<1e-10 then new=boundary end
    local markers={}
    if mode=="walk" or mode=="run" then
        for i=math.floor(old*2)+1,math.floor(new*2) do
            table.insert(markers,if i%2==0 then "Left" else "Right")
        end
    end
    return new,markers
end
function M.stance(side,phase)
    -- At phase zero the left foot begins stance; right begins half cycle later.
    return ((phase+(if side=="Left" then 0 else .5))%1)<.58
end
function M.twoBone(l1,l2,distance)
    if not finite(l1) or not finite(l2) or not finite(distance) or l1<=.02 or l2<=.02 or distance<=.001 then return nil end
    local d=clamp(distance,math.abs(l1-l2)+.001,l1+l2-.001)
    local projection=(l1*l1+d*d-l2*l2)/(2*d)
    local height=math.sqrt(math.max(0,l1*l1-projection*projection))
    return {distance=d,projection=projection,height=height,clamped=math.abs(d-distance)>.0001}
end
local function set(p,name,x,y,z)p[name]={math.rad(x),math.rad(y or 0),math.rad(z or 0)} end
function M.pose(mode,phase,clock,speed,landing,landAge)
    local p={}
    for _,j in ipairs(M.Joints) do p[j]={0,0,0} end
    local a=tau*(phase%1)
    local sway=math.sin(a)
    local rootY=0
    if mode=="idle" then
        local breath=math.sin(clock*2.1)
        local shift=math.sin(clock*.42)
        set(p,"Waist",1.2*breath,1.5*shift,1.1*shift)
        set(p,"Neck",-1.1*breath,2.2*math.sin(clock*.53),0)
        rootY=.018*breath
        for _,s in ipairs({"Left","Right"}) do
            local sign=if s=="Left" then -1 else 1
            set(p,s.."Shoulder",1.5*breath,0,sign*3)
            set(p,s.."Elbow",-4-1.5*breath)
        end
    elseif mode=="walk" or mode=="run" then
        local running=mode=="run"
        local amp=if running then 42 else 26
        local lean=if running then -10 else -3
        set(p,"Waist",lean,5*sway,2.5*sway)
        set(p,"Neck",-lean*.5,-3*sway,-1.4*sway)
        rootY=-(if running then .095 else .055)*(1-math.cos(2*a))
        for _,s in ipairs({"Left","Right"}) do
            local q=a+(if s=="Left" then 0 else math.pi)
            local swing=math.cos(q)
            local lift=math.max(0,-math.sin(q))
            set(p,s.."Hip",amp*swing)
            set(p,s.."Knee",-(if running then 65 else 40)*lift-8)
            set(p,s.."Ankle",14*lift-6*swing)
            set(p,s.."Shoulder",-amp*.8*swing,0,if s=="Left" then -4 else 4)
            set(p,s.."Elbow",-(if running then 56 else 22)-10*math.max(0,swing))
        end
    elseif mode=="jump" or mode=="fall" then
        set(p,"Waist",if mode=="jump" then -8 else 8)
        for _,s in ipairs({"Left","Right"}) do
            set(p,s.."Hip",if mode=="jump" then 25 else -8)
            set(p,s.."Knee",if mode=="jump" then -32 else -18)
            set(p,s.."Shoulder",if mode=="jump" then 24 else 52,0,if s=="Left" then -14 else 14)
            set(p,s.."Elbow",-25)
        end
    elseif mode=="climb" then
        set(p,"Waist",-6)
        for _,s in ipairs({"Left","Right"}) do
            local q=a+(if s=="Left" then 0 else math.pi)
            set(p,s.."Shoulder",105+24*math.sin(q),0,if s=="Left" then -9 else 9)
            set(p,s.."Elbow",-35-25*math.max(0,math.cos(q)))
            set(p,s.."Hip",35+20*math.sin(q+math.pi))
            set(p,s.."Knee",-45-30*math.max(0,math.cos(q)))
        end
    elseif mode=="swim" then
        set(p,"Root",-65)
        for _,s in ipairs({"Left","Right"}) do
            local q=a+(if s=="Left" then 0 else math.pi)
            set(p,s.."Shoulder",75+55*math.sin(q),0,if s=="Left" then -20 else 20)
            set(p,s.."Elbow",-28)
            set(p,s.."Hip",18*math.sin(q));set(p,s.."Knee",-15-12*math.max(0,math.cos(q)))
        end
    end
    if (mode=="idle" or mode=="walk" or mode=="run") and landing>0 and landAge>=0 and landAge<.6 then
        local envelope=math.sin(math.pi*clamp(landAge/.6,0,1))*clamp(landing,0,1)
        rootY-=.38*envelope
        p.Waist[1]-=math.rad(15)*envelope
        for _,s in ipairs({"Left","Right"}) do
            p[s.."Hip"][1]+=math.rad(26)*envelope
            p[s.."Knee"][1]-=math.rad(48)*envelope
            p[s.."Ankle"][1]+=math.rad(20)*envelope
        end
    end
    return p,rootY
end
return M
