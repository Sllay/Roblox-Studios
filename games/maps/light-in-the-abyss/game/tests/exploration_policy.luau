local P=require("../places/main/src/ReplicatedStorage/ExplorationPolicy")
local C=require("../places/main/src/ReplicatedStorage/ExplorationProfile")
local a=P.environment(C,0);assert(a.brightness==2.2 and a.fogEndStuds==900)
local b=P.environment(C,128);assert(b.brightness==1.7 and b.fogEndStuds==540)
local d=P.environment(C,512);assert(d.brightness==1.2 and d.fogEndStuds==300)
assert(P.environment(C,-50).brightness==a.brightness)
assert(P.environment(C,900).brightness==d.brightness)
assert(math.abs(P.environment(C,64).brightness-1.95)<1e-8)
for y=-50,600 do
    local v=P.environment(C,y);assert(v.fogEndStuds>v.fogStartStuds)
    if y>0 then assert(v.brightness<=P.environment(C,y-1).brightness+1e-8) end
end
assert(math.abs(P.environment(C,127.999).brightness-P.environment(C,128.001).brightness)<1e-5)
assert(#P.selectCues(a.audioCueGains,C.approvedAssets,3)==0)
local x=P.selectCues({a=.6,b=.6,c=.9,d=1,e=1},{a="1",b="2",c="3",d="bad"},2)
assert(#x==2 and x[1].cue=="c" and x[2].cue=="a")
assert(P.navigation(5,"climb",30,2):find("30%%") and P.navigation(5,"climb",30,2):find("Maldição 2"))
assert(P.navigation(nil,"walk",100,0)==nil and P.navigation(1,"invalid",0,0)==nil)
local t=P.newTelemetry()
assert(P.summary(t)==nil and not P.record(t,0,"idle") and not P.record(t,0/0,"idle"))
for _=1,95 do P.record(t,.016,"walk") end
for _=1,5 do P.record(t,.05,"swim") end
local r=P.summary(t);assert(r.frames==100 and math.abs(r.meanMs-17.7)<1e-8 and r.slowFraction==.05 and r.p95UpperMs==16)
assert(r.modes.walk==95 and r.modes.swim==5)
local q=P.newTelemetry();P.record(q,2,"fall");assert(P.summary(q).p95Overflow)
print("T1_R04_EXPLORATION_POLICY_PASS engineVerified=false audioAssetsResolved=false")
