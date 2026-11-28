-- Isolated Studio Play preview only. No SavePlaceAsync, publish, Terrain:Clear or remote writes.
local RunService=game:GetService("RunService")
local HttpService=game:GetService("HttpService")
local T=workspace.Terrain
local Preview={}
local channels={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local function q(v) return math.clamp(math.floor(v*255+.5),0,255) end
local function region(b) return Region3.new(Vector3.new(b[1],b[2],b[3]),Vector3.new(b[4],b[5],b[6])) end
local function read(r) return T:ReadVoxelChannels(r,4,channels) end
local function dimensions(b) return (b[4]-b[1])/4,(b[5]-b[2])/4,(b[6]-b[3])/4 end
local function checkAir(data,nx,ny,nz)
    for x=1,nx do for y=1,ny do for z=1,nz do
        assert(data.SolidMaterial[x][y][z]==Enum.Material.Air and q(data.SolidOccupancy[x][y][z])==0 and q(data.LiquidOccupancy[x][y][z])==0,"Preview requires pristine terrain")
    end end end
end
local function decode(row,palette)
    local nx,ny,nz=dimensions(row.bounds)
    assert(nx==8 and ny==8 and nz==8,"Chunk dimensions")
    local data={SolidMaterial={},SolidOccupancy={},LiquidOccupancy={}}
    local pos,remaining=1,0
    local m,s,l
    for x=1,nx do
        for _,name in ipairs(channels) do data[name][x]={} end
        for y=1,ny do
            for _,name in ipairs(channels) do data[name][x][y]={} end
            for z=1,nz do
                if remaining==0 then
                    local run=row.runs[pos];assert(run,"Truncated RLE")
                    remaining=run[1];m=Enum.Material[palette[run[2]+1]];s=run[3];l=run[4]
                    assert(remaining%1==0 and remaining>0 and remaining<=512 and m and m~=Enum.Material.Water,"Run material")
                    assert(s%1==0 and l%1==0 and s>=0 and s<=255 and l>=0 and l<=255 and ((s==0)==(m==Enum.Material.Air)) and (s<255 or l==0),"Channel invariant")
                    pos+=1
                end
                data.SolidMaterial[x][y][z]=m
                data.SolidOccupancy[x][y][z]=s/255
                data.LiquidOccupancy[x][y][z]=l/255
                remaining-=1
            end
        end
    end
    assert(remaining==0 and pos==#row.runs+1,"Excess RLE")
    return data
end
local function verify(a,b,nx,ny,nz,tolerance)
    for x=1,nx do for y=1,ny do for z=1,nz do
        assert(a.SolidMaterial[x][y][z]==b.SolidMaterial[x][y][z],"Material readback mismatch")
        assert(math.abs(q(a.SolidOccupancy[x][y][z])-q(b.SolidOccupancy[x][y][z]))<=tolerance,"Solid readback mismatch")
        assert(math.abs(q(a.LiquidOccupancy[x][y][z])-q(b.LiquidOccupancy[x][y][z]))<=tolerance,"Liquid readback mismatch")
    end end end
end
local function barrier(parent,name,pos,size)
    local part=Instance.new("Part");part.Name=name;part.Anchored=true;part.CanCollide=true;part.CanTouch=false;part.CanQuery=false;part.Transparency=1;part.Position=pos;part.Size=size;part.Parent=parent
end
function Preview.start()
    assert(RunService:IsStudio(),"L1 preview is Studio-only")
    assert(not RunService:IsRunning() or RunService:IsServer(),"Server preview only")
    local cfg=HttpService:JSONDecode("__L1_PREVIEW_PAYLOAD__")
    assert(cfg.schemaVersion==1 and cfg.worldId=="light-in-the-abyss" and cfg.remoteMutationAuthorized==false and #cfg.chunks<=192,"Preview scope")
    assert(not workspace:FindFirstChild("L1PreviewBounds"),"Preview already initialized")
    local seen={};local before={};local desired={}
    -- All chunks decoded and preflighted before the first write.
    for i,row in ipairs(cfg.chunks) do
        local b=row.bounds;assert(#b==6,"Bounds")
        for _,v in ipairs(b) do assert(v%32==0,"Chunk alignment") end
        local key=table.concat(b,",");assert(not seen[key],"Duplicate chunk");seen[key]=true
        local nx,ny,nz=dimensions(b)
        desired[i]=decode(row,cfg.palette)
        before[i]=read(region(b));checkAir(before[i],nx,ny,nz)
        if i%8==0 then task.wait() end
    end
    local attempted=0
    local ok,err=pcall(function()
        for i,row in ipairs(cfg.chunks) do
            attempted=i
            T:WriteVoxelChannels(region(row.bounds),4,desired[i])
            if i%8==0 then task.wait() end
        end
        -- Verify after all writes, including possible changes across chunk faces.
        for i,row in ipairs(cfg.chunks) do
            local nx,ny,nz=dimensions(row.bounds)
            verify(desired[i],read(region(row.bounds)),nx,ny,nz,2)
            if i%8==0 then task.wait() end
        end
    end)
    if not ok then
        local restored=true
        for i=attempted,1,-1 do
            local success=pcall(function()
                local r=region(cfg.chunks[i].bounds)
                T:WriteVoxelChannels(r,4,before[i])
            end)
            restored=restored and success
        end
        for i=1,#cfg.chunks do
            local success=pcall(function()
                local nx,ny,nz=dimensions(cfg.chunks[i].bounds)
                verify(before[i],read(region(cfg.chunks[i].bounds)),nx,ny,nz,0)
            end)
            restored=restored and success
        end
        error("L1_PREVIEW_FAILED restored="..tostring(restored).." "..tostring(err))
    end
    local start=workspace:WaitForChild("StartArea")
    local p=Vector3.new(cfg.spawnStuds[1],cfg.spawnStuds[2],cfg.spawnStuds[3])
    start.Floor.Position=p+Vector3.new(0,.5,0);start.Spawn.Position=p+Vector3.new(0,1.5,0)
    local b=cfg.previewBounds;local cx=(b[1]+b[4])/2;local cz=(b[3]+b[6])/2
    local cy=(b[2]+b[5])/2;local h=b[5]-b[2];local w=b[4]-b[1];local d=b[6]-b[3]
    local folder=Instance.new("Folder");folder.Name="L1PreviewBounds";folder.Parent=workspace
    barrier(folder,"West",Vector3.new(b[1]-.5,cy,cz),Vector3.new(1,h,d))
    barrier(folder,"East",Vector3.new(b[4]+.5,cy,cz),Vector3.new(1,h,d))
    barrier(folder,"North",Vector3.new(cx,cy,b[3]-.5),Vector3.new(w,h,1))
    barrier(folder,"South",Vector3.new(cx,cy,b[6]+.5),Vector3.new(w,h,1))
    barrier(folder,"Bottom",Vector3.new(cx,b[2]-.5,cz),Vector3.new(w,1,d))
    print("L1_PREVIEW_NATIVE_READBACK_PASS studio_play_only chunks="..#cfg.chunks.." digest="..cfg.payloadDigest)
end
return Preview
