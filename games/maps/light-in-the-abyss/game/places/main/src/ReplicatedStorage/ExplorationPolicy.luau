-- Pure interpolation, cue budgeting, navigation feedback and bounded frame histogram.
local P={}
local function finite(x)return type(x)=="number" and x==x and math.abs(x)<math.huge end
local function lerp(a,b,t)return a+(b-a)*t end
function P.environment(profile,depth)
    local bands=profile.bands
    assert(#bands>0,"Missing bands")
    depth=if finite(depth) then depth else bands[1].depth
    local a,b=bands[1],bands[1]
    for i=2,#bands do
        assert(bands[i].depth>bands[i-1].depth,"Unordered bands")
        if depth>=bands[i-1].depth then a,b=bands[i-1],bands[i] end
    end
    local t=if a==b then 0 else math.clamp((depth-a.depth)/(b.depth-a.depth),0,1)
    t=t*t*(3-2*t)
    local out={audioCueGains={}}
    for _,key in ipairs({"ambientRGB","fogRGB"}) do
        out[key]={}
        for j=1,3 do out[key][j]=lerp(a[key][j],b[key][j],t) end
    end
    for _,key in ipairs({"fogStartStuds","fogEndStuds","brightness"}) do out[key]=lerp(a[key],b[key],t) end
    for _,v in ipairs(a.audioCues) do out.audioCueGains[v.cueId]=(out.audioCueGains[v.cueId] or 0)+v.gain*(1-t) end
    for _,v in ipairs(b.audioCues) do out.audioCueGains[v.cueId]=(out.audioCueGains[v.cueId] or 0)+v.gain*t end
    return out
end
function P.selectCues(gains,approved,maxCount)
    local rows={}
    for cue,gain in pairs(gains) do
        local asset=approved[cue]
        if finite(gain) and gain>.001 and type(asset)=="string" and string.match(asset,"^%d+$") and #asset<=20 then
            table.insert(rows,{cue=cue,id=asset,gain=math.clamp(gain,0,1)})
        end
    end
    table.sort(rows,function(a,b) return if a.gain==b.gain then a.cue<b.cue else a.gain>b.gain end)
    while #rows>maxCount do table.remove(rows) end
    return rows
end
local labels={idle="Parado",walk="Caminhando",run="Correndo",jump="Saltando",fall="Caindo",climb="Escalando",swim="Nadando",ragdoll="Impacto"}
function P.navigation(depth,mode,stamina,stage)
    if not finite(depth) or not labels[mode] then return nil end
    local text=string.format("%d studs de profundidade  |  %s",math.floor(math.max(0,depth)+.5),labels[mode])
    if mode=="climb" and finite(stamina) then text..=string.format("  |  Fôlego %d%%",math.clamp(math.floor(stamina+.5),0,100)) end
    if finite(stage) and stage>=1 then text..=string.format("  |  Maldição %d",math.clamp(math.floor(stage),1,3)) end
    return text
end
local thresholds={8,16,20,25,33.333,50,66.667,100,200,500,1000}
function P.newTelemetry()
    return {count=0,totalMs=0,slow=0,hist=table.create(#thresholds+1,0),modes={}}
end
function P.record(s,dt,mode)
    if not finite(dt) or dt<=0 then return false end
    local ms=dt*1000
    if not finite(ms) then return false end
    s.count+=1;s.totalMs+=ms
    if ms>33.333 then s.slow+=1 end
    local bucket=#thresholds+1
    for i,v in ipairs(thresholds) do if ms<=v then bucket=i;break end end
    s.hist[bucket]+=1
    local key=if labels[mode] then mode else "unknown"
    s.modes[key]=(s.modes[key] or 0)+1
    return true
end
function P.summary(s)
    if s.count==0 then return nil end
    local n=0;local p95=nil
    for i,v in ipairs(s.hist) do n+=v;if n>=math.ceil(s.count*.95) then p95=thresholds[i];break end end
    return {frames=s.count,meanMs=s.totalMs/s.count,slowFraction=s.slow/s.count,p95UpperMs=p95,p95Overflow=p95==nil,modes=table.clone(s.modes)}
end
return P
