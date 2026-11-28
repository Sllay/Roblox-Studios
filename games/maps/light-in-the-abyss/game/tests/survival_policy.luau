local P=require("../places/main/src/ReplicatedStorage/SurvivalPolicy")
local W=require("../places/main/src/ReplicatedStorage/WorldManifest")
local R=require("../../../../../packages/roblox-common/src/RegionalRuntimeCore")
local cfg={worldVersion=W.worldVersion,defaultLayer="l1",defaultAnchor="lab-start",leaseSeconds=120,
    anchors={{id="lab-start",layerId="l1",enabled=true},{id="closed",layerId="l1",enabled=false}},
    migrations={["lab-v1"]={["lab:lab-start"]={layerId="l1",anchorId="lab-start"}}}}
assert(P.validAnchor(cfg,"l1","lab-start") and not P.validAnchor(cfg,"l2","lab-start"))
assert(not P.validAnchor(cfg,"l1","closed"))
local legacy=R.acquire({schemaVersion=1,worldVersion="lab-v1",layer="lab",anchor="lab-start",deaths=5,revision=3},cfg,"lease",100)
assert(legacy and legacy.layerId=="l1" and legacy.deaths==5)
assert(R.acquire(legacy,cfg,"other",101)==nil)
local committed=R.commit(legacy,cfg,"lease",legacy.revision,"death",{layerId="l1",anchorId="lab-start",deaths=6},101,true)
assert(committed and committed.deaths==6)
local retry=R.commit(committed,cfg,"lease",legacy.revision,"death",{layerId="l1",anchorId="lab-start",deaths=6},102,true)
assert(retry and retry.revision==committed.revision)
local model={};local state={activeModel=model,dead=false}
assert(P.deathOnce(state,model));assert(not P.deathOnce(state,model));assert(not P.deathOnce(state,{}))
local s=P.new();local time=0
local function step(y,rest,eligible)
    time+=.2;return P.advance(s,W,{0,y,0},time,rest,eligible~=false,{})
end
step(-256,false)
for _=1,10 do
    step(-253,false);step(-250,false);step(-253,false);step(-256,false)
end
assert(s.dose==0,"repeated ordinary jumps")
for y=-255,-220 do step(y,false) end
assert(s.dose>0,"sustained ascent")
local dose=s.dose
step(-400,false);assert(s.dose==dose,"discontinuity preserves dose")
step(-399,false,false);assert(s.dose==dose,"ineligible preserves dose")
step(-398,false);assert(s.dose==dose,"rebase")
step(-398,true);assert(s.dose<dose,"rest recovery")
assert(P.intensity(W,{0,1,0},{})==0)
assert(P.intensity(W,{0,-256,0},{})==.5)
assert(P.intensity(W,{0,-256,0},{{center={0,-256,0},radius=32,strength=1}})==0)
assert(P.stage(19.9)==0 and P.stage(20)==1 and P.stage(45)==2 and P.stage(75)==3)
assert(P.speedMultiplier(0)==1 and math.abs(P.speedMultiplier(100)-.8)<1e-8)
assert(#R.spawnOrder(cfg.anchors,"l2",nil,0)==0)
print("T1_R03_SURVIVAL_POLICY_PASS engineVerified=false datastoreVerified=false")
