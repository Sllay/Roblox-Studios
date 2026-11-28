local M=require("../../packages/roblox-common/src/CharacterMotionCore")
local C=M.Config
local n=0
local function check(ok,message)
    assert(ok,message);n+=1
end
local function near(a,b,e)return math.abs(a-b)<(e or 1e-8) end
check(M.validCommand("climb",1) and M.validCommand("climb",-1) and M.validCommand("climb",0),"directions")
for _,v in ipairs({2,-2,.5,0/0,math.huge,"1",true,{}}) do check(not M.validCommand("climb",v),"invalid direction") end
check(M.validCommand("sprint",true) and not M.validCommand("sprint",1) and not M.validCommand("ragdoll",true),"intent schema")
check(M.climbAllowed("Rock",0,1,true,20,0),"valid surface")
check(not M.climbAllowed("Grass",0,1,true,20,0),"material")
check(not M.climbAllowed("Rock",.7,1,true,20,0),"slope")
check(not M.climbAllowed("Rock",0,3,true,20,0),"reach")
check(not M.climbAllowed("Rock",0,1,false,20,0),"moving target")
check(not M.climbAllowed("Rock",0,1,true,2,0),"stamina")
check(not M.climbAllowed("Rock",0,1,true,20,1),"cooldown")
check(near(M.stamina(100,true,.1,false),98.2),"drain")
check(near(M.stamina(10,false,.1,true),11.2),"ground regen")
check(M.stamina(10,false,.1,false)==10,"no air regen")
check(M.stamina(.1,true,1,false)==0 and M.stamina(100,false,1,true)==100,"bounds")
local a,r=M.impact(10);check(a==0 and not r,"light")
a,r=M.impact(37);check(near(a,.5) and not r,"medium")
a,r=M.impact(80);check(a==1 and r,"heavy")
check(M.chooseMode(true,0,0,false,false,false)=="idle","idle")
check(M.chooseMode(true,0,8,false,false,false)=="walk","walk")
check(M.chooseMode(true,0,15,false,false,false)=="run","run")
check(M.chooseMode(false,5,0,false,false,false)=="jump","jump")
check(M.chooseMode(false,-5,0,false,false,false)=="fall","fall")
check(M.chooseMode(false,0,0,true,false,false)=="swim","swim")
check(M.chooseMode(false,0,0,false,true,false)=="climb","climb")
check(M.chooseMode(true,0,0,true,true,true)=="ragdoll","priority")
local phase=0;local steps={}
for _=1,60 do
    local nextPhase,markers=M.phaseAdvance(phase,"walk",C.walkStride,1/60)
    phase=nextPhase
    for _,s in ipairs(markers) do table.insert(steps,s) end
end
check(near(phase,1),"distance phase")
check(#steps==2 and steps[1]=="Right" and steps[2]=="Left","alternating markers")
local phase2=0
for _=1,30 do phase2=M.phaseAdvance(phase2,"walk",C.walkStride,1/30) end
check(near(phase,phase2),"frame independence")
check(M.stance("Left",0) and not M.stance("Right",.25),"stance")
local ik=M.twoBone(1,1,1.5)
check(ik and near(ik.projection,.75) and near(ik.height^2+ik.projection^2,1),"IK geometry")
check(M.twoBone(1,1,5).clamped,"IK unreachable")
check(M.twoBone(1,1,0)==nil,"IK degenerate")
check(near((1-M.alpha(14,1/60))^60,1-M.alpha(14,1)),"blend")
for _,mode in ipairs({"idle","walk","run","jump","fall","climb","swim","ragdoll"}) do
    for i=0,32 do
        local p,y=M.pose(mode,i/32,i/10,9,.7,.3)
        for _,j in ipairs(M.Joints) do
            check(p[j] and #p[j]==3 and math.abs(p[j][1])<=math.pi and math.abs(p[j][2])<=math.pi and math.abs(p[j][3])<=math.pi,"finite pose")
        end
        check(y<=.1 and y>=-.6,"root compression")
    end
end
local _,normalY=M.pose("idle",0,0,0,0,0)
local _,landY=M.pose("idle",0,0,0,1,.3)
check(landY<normalY,"impact compression")
print("MOTION_CORE_PASS assertions="..n.." states=8 engineVerified=false")
