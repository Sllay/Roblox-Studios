-- Two separate disposable engine sessions, no persisted place mutation.
-- Compose from the pinned final dry package; no undocumented Terrain fields.
local H=game:GetService("HttpService")
local S=game:GetService("SerializationService")
local T=workspace.Terrain
local cfg=H:JSONDecode(__RS_PERSISTENCE_CONFIG__)
assert(tostring(game.GameId)==cfg.universeId and tostring(game.PlaceId)==cfg.placeId,"Target")
assert(cfg.mode=="export" or cfg.mode=="import","Mode")
assert(#cfg.rows==2,"Fixture scope")
local AIR,ROCK=Enum.Material.Air,Enum.Material.Rock
local names={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local lo=Vector3.new(8192,8192,8192)
local dims=Vector3.new(64,32,32)
local hi=lo+dims*4
local one=Vector3.one
local lab=Region3.new(lo-one*4,hi+one*4)
local expected={}
for n,row in ipairs(cfg.rows) do
    assert(row.kind=="sampled" and type(row.runs)=="string" and #row.runs%6==0,"RLE")
    local b=buffer.create(32768)
    local pos=0
    for i=1,#row.runs,6 do
        local count=assert(tonumber(row.runs:sub(i,i+3),16))
        local value=assert(tonumber(row.runs:sub(i+4,i+5),16))
        assert(count>0 and pos+count<=32768,"RLE overflow")
        buffer.fill(b,pos,value,count);pos+=count
    end
    assert(pos==32768,"RLE length")
    expected[n]=b
end
local function verify(empty)
    local d=T:ReadVoxelChannels(lab,4,names)
    local cells,halo=0,0
    for x=1,66 do for y=1,34 do for z=1,34 do
        local interior=x>1 and x<66 and y>1 and y<34 and z>1 and z<34
        local v=0
        if interior then
            cells+=1
            if not empty then
                local a=x-2
                local ix=((a%32)*32+(y-2))*32+z-2
                v=buffer.readu8(expected[math.floor(a/32)+1],ix)
            end
        else halo+=1 end
        assert(d.SolidMaterial[x][y][z]==(if v==0 then AIR else ROCK),"Material mismatch")
        assert(math.floor(d.SolidOccupancy[x][y][z]*255+.5)==v,"Solid mismatch")
        assert(math.floor(d.LiquidOccupancy[x][y][z]*255+.5)==0,"Liquid mismatch")
    end end end
    assert(cells==65536,"Cell accounting")
    return halo
end
local function writeCore(empty)
    local data={SolidMaterial={},SolidOccupancy={},LiquidOccupancy={}}
    for x=1,32 do
        for _,n in ipairs(names) do data[n][x]={} end
        for y=1,32 do
            for _,n in ipairs(names) do data[n][x][y]=table.create(32) end
        end
    end
    for n=1,2 do
        for x=1,32 do for y=1,32 do for z=1,32 do
            local v=if empty then 0 else buffer.readu8(expected[n],((x-1)*32+y-1)*32+z-1)
            data.SolidMaterial[x][y][z]=if v==0 then AIR else ROCK
            data.SolidOccupancy[x][y][z]=v/255
            data.LiquidOccupancy[x][y][z]=0
        end end end
        local a=lo+Vector3.new((n-1)*128,0,0)
        T:WriteVoxelChannels(Region3.new(a,a+one*128),4,data)
    end
end
local function ivec(v) return Vector3int16.new(v.X,v.Y,v.Z) end
local origin=lo/4
local function exactRegion()
    -- Probe the documented API's boundary convention without a write.
    for _,adjustment in ipairs({0,1}) do
        local r=T:CopyRegion(Region3int16.new(ivec(origin),ivec(origin+dims-one*adjustment)))
        if r.SizeInCells==dims then return r,adjustment end
        r:Destroy()
    end
    error("CopyRegion extent does not match fixture")
end
local function decodeRegion(b)
    assert(typeof(b)=="buffer" and buffer.len(b)>0 and buffer.len(b)<=8388608,"Native binary budget")
    local objects=S:DeserializeInstancesAsync(b)
    assert(#objects==1 and objects[1]:IsA("TerrainRegion") and #objects[1]:GetChildren()==0,"Unexpected serialized objects")
    local r=objects[1]
    assert(r.SizeInCells==dims,"Serialized region extent")
    return r
end
local function paste(b)
    local r=decodeRegion(b)
    T:PasteRegion(r,ivec(origin),true)
    r:Destroy()
end
local halo=verify(true)
local binary=nil
local timings={}
local proof={sourceVerified=false,serialized=false,deserialized=false,pasteVerified=false,restored=false}
local adjusted=nil
local arg=({...})[1]
local t=os.clock()
local ok,err=pcall(function()
    if cfg.mode=="export" then
        writeCore(false)
        assert(verify(false)==halo)
        proof.sourceVerified=true;timings.writeAndVerify=os.clock()-t
        t=os.clock()
        local r
        r,adjusted=exactRegion()
        r.Name="L1CertifiedTerrainRegion";r.Archivable=true
        binary=S:SerializeInstancesAsync({r})
        r:Destroy()
        assert(typeof(binary)=="buffer" and buffer.len(binary)>0 and buffer.len(binary)<=8388608,"Serialized binary size")
        proof.serialized=true;timings.copySerialize=os.clock()-t
        -- Destroy the original cells before validating reconstruction.
        writeCore(true);assert(verify(true)==halo)
        t=os.clock();paste(binary);proof.deserialized=true
        assert(verify(false)==halo);proof.pasteVerified=true;timings.pasteAndVerify=os.clock()-t
    else
        assert(type(arg)=="table" and typeof(arg.BinaryInput)=="buffer","Missing binary input")
        binary=arg.BinaryInput
        paste(binary);proof.deserialized=true
        assert(verify(false)==halo);proof.pasteVerified=true;timings.pasteAndVerify=os.clock()-t
    end
end)
local cleanup,cleanupError=pcall(function()
    local started=os.clock()
    writeCore(true)
    assert(verify(true)==halo)
    timings.cleanup=os.clock()-started
end)
proof.restored=cleanup
local result={schemaVersion=1,universeId=cfg.universeId,placeId=cfg.placeId,manifestDigest=cfg.manifestDigest,
    sourceHashes={cfg.rows[1].payloadSha256,cfg.rows[2].payloadSha256},mode=cfg.mode,
    cells=65536,haloCells=halo,sourceBounds={8192,8192,8192,8448,8320,8320},
    proof=proof,attemptSucceeded=ok,binaryBytes=if binary then buffer.len(binary) else 0,
    copyBoundaryAdjustment=adjusted,timings=timings,saved=false,published=false,
    error=if ok then nil else tostring(err):sub(1,240),
    cleanupError=if cleanup then nil else tostring(cleanupError):sub(1,240)}
if cfg.mode=="export" and ok and cleanup then
    return {BinaryOutput=binary,ReturnValues={H:JSONEncode(result)}}
end
return H:JSONEncode(result)
