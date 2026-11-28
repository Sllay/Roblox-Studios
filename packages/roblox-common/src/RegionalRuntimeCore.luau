-- R17 portable 3D logical activation and fenced save policy. No engine globals.
local M={}
local function finite(x)return type(x)=="number" and x==x and math.abs(x)<math.huge end
local function int(x,lo,hi)return finite(x) and x%1==0 and x>=lo and x<=hi end
local function id(x)return type(x)=="string" and #x>0 and #x<=64 and string.match(x,"^[%w_%-]+$")~=nil end
local function fields(t,keys)
    if type(t)~="table" then return false end
    local allowed={}
    for _,k in ipairs(keys) do allowed[k]=true;if t[k]==nil then return false end end
    for k in pairs(t) do if not allowed[k] then return false end end
    return true
end
local function point(v)
    return type(v)=="table" and #v==3 and finite(v[1]) and finite(v[2]) and finite(v[3])
end
local function inside(b,v)
    return v[1]>=b[1] and v[1]<b[4] and v[2]>=b[2] and v[2]<b[5] and v[3]>=b[3] and v[3]<b[6]
end
function M.key(x,y,z)return tostring(x)..":"..tostring(y)..":"..tostring(z) end
function M.cell(v,step)return math.floor(v[1]/step),math.floor(v[2]/step),math.floor(v[3]/step) end
function M.activation(cfg,players,previous,now)
    assert(int(cfg.regionStuds,16,256) and cfg.regionStuds%4==0 and int(cfg.budget,1,4096),"Activation config")
    assert(int(cfg.nearRadius,0,2) and int(cfg.fallSamples,1,16) and finite(cfg.gravity) and cfg.gravity>=0 and cfg.gravity<=500
        and finite(cfg.lookaheadSeconds) and cfg.lookaheadSeconds>=0 and cfg.lookaheadSeconds<=3 and finite(cfg.graceSeconds) and cfg.graceSeconds>=0 and cfg.graceSeconds<=30,"Activation config")
    assert(type(cfg.bounds)=="table" and #cfg.bounds==6 and #players<=64 and finite(now),"Activation scope")
    for i=1,3 do assert(finite(cfg.bounds[i]) and finite(cfg.bounds[i+3]) and cfg.bounds[i]<cfg.bounds[i+3] and cfg.bounds[i]%cfg.regionStuds==0 and cfg.bounds[i+3]%cfg.regionStuds==0,"Aligned region bounds") end
    local step=cfg.regionStuds
    local candidates,ids,outside={},{},{}
    local function add(x,y,z,priority,demand)
        if not inside(cfg.bounds,{x*step,y*step,z*step}) then return end
        local k=M.key(x,y,z)
        local r=candidates[k]
        if not r then r={key=k,x=x,y=y,z=z,priority=priority,players={},lastDemand=now};candidates[k]=r
        else r.priority=math.min(r.priority,priority) end
        if demand then r.players[demand]=true end
    end
    for _,p in ipairs(players) do
        assert(id(p.id) and not ids[p.id] and point(p.position) and point(p.velocity) and type(p.falling)=="boolean","Player sample")
        ids[p.id]=true
        if inside(cfg.bounds,p.position) then
            local x,y,z=M.cell(p.position,step)
            add(x,y,z,0,p.id)
            local r=cfg.nearRadius
            for dx=-r,r do for dy=-r,r do for dz=-r,r do
                add(x+dx,y+dy,z+dz,if dx==0 and dy==0 and dz==0 then 0 else 2,p.id)
            end end end
            if p.falling then
                local vx=math.clamp(p.velocity[1],-100,100)
                local vy=math.clamp(p.velocity[2],-220,0)
                local vz=math.clamp(p.velocity[3],-100,100)
                -- Subdivide each predicted segment so it never jumps a region
                -- merely because velocity is high. Include a 3x3x3 neighbor halo.
                local last=p.position
                for i=1,cfg.fallSamples do
                    local t=cfg.lookaheadSeconds*i/cfg.fallSamples
                    local nxt={p.position[1]+vx*t,p.position[2]+vy*t-.5*cfg.gravity*t*t,p.position[3]+vz*t}
                    local d=math.max(math.abs(nxt[1]-last[1]),math.abs(nxt[2]-last[2]),math.abs(nxt[3]-last[3]))
                    local slices=math.max(1,math.ceil(d/(step/2)))
                    for j=1,slices do
                        local a=j/slices
                        local kx,ky,kz=M.cell({last[1]+(nxt[1]-last[1])*a,last[2]+(nxt[2]-last[2])*a,last[3]+(nxt[3]-last[3])*a},step)
                        for dx=-1,1 do for dy=-1,1 do for dz=-1,1 do
                            add(kx+dx,ky+dy,kz+dz,if dx==0 and dy==0 and dz==0 then 1 else 3,p.id)
                        end end end
                    end
                    last=nxt
                end
            end
        else table.insert(outside,p.id) end
    end
    for k,r in pairs(previous) do
        if not candidates[k] and now-r.lastDemand<=cfg.graceSeconds and inside(cfg.bounds,{r.x*step,r.y*step,r.z*step}) then
            candidates[k]={key=k,x=r.x,y=r.y,z=r.z,priority=4,players={},lastDemand=r.lastDemand}
        end
    end
    local rows={}
    for _,r in pairs(candidates) do
        local demand=0;for _ in pairs(r.players) do demand+=1 end;r.demand=demand
        table.insert(rows,r)
    end
    table.sort(rows,function(a,b)
        if a.priority~=b.priority then return a.priority<b.priority end
        if a.demand~=b.demand then return a.demand>b.demand end
        return a.key<b.key
    end)
    local active,entered,left,missing={}, {}, {},{}
    for i,r in ipairs(rows) do
        -- Never evict a player's current region to satisfy a discretionary cap.
        if i<=cfg.budget or r.priority==0 then
            active[r.key]=r;if not previous[r.key] then table.insert(entered,r.key) end
        else table.insert(missing,r.key) end
    end
    for k in pairs(previous) do if not active[k] then table.insert(left,k) end end
    table.sort(entered);table.sort(left);table.sort(outside)
    local count=0;for _ in pairs(active) do count+=1 end
    return {active=active,entered=entered,left=left,deferred=missing,outside=outside,count=count,overBudget=count>cfg.budget}
end
function M.newSave(world,layer,anchor)
    assert(id(world) and id(layer) and id(anchor),"Save identity")
    return {schemaVersion=2,worldVersion=world,layerId=layer,anchorId=anchor,deaths=0,revision=0,leaseToken="",leaseUntil=0,lastOperation=""}
end
function M.validSave(r)
    return fields(r,{"schemaVersion","worldVersion","layerId","anchorId","deaths","revision","leaseToken","leaseUntil","lastOperation"})
        and r.schemaVersion==2 and id(r.worldVersion) and id(r.layerId) and id(r.anchorId)
        and int(r.deaths,0,1000000000) and int(r.revision,0,9007199254740000)
        and type(r.leaseToken)=="string" and #r.leaseToken<=128
        and int(r.leaseUntil,0,9007199254740000)
        and ((r.leaseToken=="")== (r.leaseUntil==0))
        and type(r.lastOperation)=="string" and #r.lastOperation<=128
end
function M.migrate(raw,cfg,now)
    if raw==nil then return M.newSave(cfg.worldVersion,cfg.defaultLayer,cfg.defaultAnchor),"new" end
    local r=raw
    if type(raw)=="table" and raw.schemaVersion==1 then
        if not fields(raw,{"schemaVersion","worldVersion","layer","anchor","deaths","revision"})
            or not id(raw.worldVersion) or not id(raw.layer) or not id(raw.anchor)
            or not int(raw.deaths,0,1000000000) or not int(raw.revision,0,9007199254740000) then return nil,"invalid_legacy" end
        r=M.newSave(raw.worldVersion,raw.layer,raw.anchor);r.deaths=raw.deaths;r.revision=raw.revision
    elseif not M.validSave(raw) then return nil,"invalid_or_future_schema" end
    if r.worldVersion==cfg.worldVersion then return table.clone(r),"same_world" end
    if r.leaseToken~="" and r.leaseUntil>now then return nil,"locked_old_world" end
    local map=cfg.migrations[r.worldVersion]
    local dest=map and map[r.layerId..":"..r.anchorId]
    if not dest or not id(dest.layerId) or not id(dest.anchorId) then return nil,"migration_required" end
    local out=table.clone(r);out.worldVersion=cfg.worldVersion;out.layerId=dest.layerId;out.anchorId=dest.anchorId
    out.leaseToken="";out.leaseUntil=0;out.lastOperation=""
    return out,"mapped"
end
function M.acquire(raw,cfg,token,now)
    assert(type(token)=="string" and #token>0 and #token<=128 and int(now,1,9007199254740000),"Lease request")
    assert(int(cfg.leaseSeconds,30,600),"Lease duration")
    local r,reason=M.migrate(raw,cfg,now)
    if not r then return nil,reason end
    if r.leaseToken==token and r.leaseUntil>now then return r,"already_acquired" end
    if r.leaseToken~="" and r.leaseUntil>now then return nil,"locked" end
    r.leaseToken=token;r.leaseUntil=now+cfg.leaseSeconds;r.revision+=1;r.lastOperation=""
    if not M.validSave(r) then return nil,"invalid_acquire" end
    return r,"acquired"
end
function M.commit(raw,cfg,token,revision,op,desired,now,release)
    if not M.validSave(raw) or raw.worldVersion~=cfg.worldVersion then return nil,"baseline" end
    if not id(op) or type(token)~="string" or token=="" or not int(now,1,9007199254740000) or type(release)~="boolean" then return nil,"request" end
    -- Idempotence for ambiguous responses. Never replay another session's operation.
    if raw.lastOperation==op and raw.revision==revision+1 and ((raw.leaseToken==token and raw.leaseUntil>now) or (release and raw.leaseToken=="")) then
        return table.clone(raw),"already_committed"
    end
    if raw.leaseToken~=token or raw.leaseUntil<=now or raw.revision~=revision then return nil,"fenced" end
    if not fields(desired,{"layerId","anchorId","deaths"}) or not id(desired.layerId) or not id(desired.anchorId)
        or not int(desired.deaths,raw.deaths,1000000000) then return nil,"invalid_save" end
    local out=table.clone(raw);out.layerId=desired.layerId;out.anchorId=desired.anchorId;out.deaths=desired.deaths
    out.revision+=1;out.lastOperation=op
    out.leaseToken=if release then "" else token;out.leaseUntil=if release then 0 else now+cfg.leaseSeconds
    if not M.validSave(out) then return nil,"invalid_result" end
    return out,"committed"
end
function M.spawnOrder(anchors,layer,preferred,nonce)
    assert(id(layer) and int(nonce,0,1000000000),"Spawn request")
    local rows,seen={},{}
    for _,a in ipairs(anchors) do
        assert(id(a.id) and id(a.layerId) and not seen[a.id],"Anchor identity");seen[a.id]=true
        if a.layerId==layer and a.enabled==true then table.insert(rows,a.id) end
    end
    table.sort(rows)
    if #rows==0 then return rows end
    local ordered={}
    if preferred then
        for i,k in ipairs(rows) do if k==preferred then table.insert(ordered,k);table.remove(rows,i);break end end
    end
    if #rows>0 then
        local start=nonce%#rows
        for i=0,#rows-1 do table.insert(ordered,rows[(start+i)%#rows+1]) end
    end
    return ordered
end
return M
