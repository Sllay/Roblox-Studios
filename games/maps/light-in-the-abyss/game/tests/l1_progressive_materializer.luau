-- R15 isolated progressive adapter. Not installed in the official game boot.
-- Terrain adapter has read(origin), write(origin, channels), yieldBudget().
-- Exactly one 32^3 native write buffer is allocated and reused.
local M={}
local N=32
local CELLS=N^3
local SIDE=128
local NAMES={"SolidMaterial","SolidOccupancy","LiquidOccupancy"}
local function key(k)
    return table.concat(k,",")
end
local function validKey(k)
    assert(type(k)=="table" and #k==3,"Owner key")
    for _,v in ipairs(k) do assert(type(v)=="number" and v%1==0,"Integer owner") end
end
local function decode(row)
    if row.kind=="air" or row.kind=="solid" then
        assert(row.runs==nil,"Uniform payload")
        return nil
    end
    assert(row.kind=="sampled" and type(row.runs)=="string" and #row.runs>0 and #row.runs%6==0 and #row.runs<=CELLS*6,"RLE format")
    local data=buffer.create(CELLS)
    local pos=0
    for i=1,#row.runs,6 do
        local count=assert(tonumber(string.sub(row.runs,i,i+3),16))
        local value=assert(tonumber(string.sub(row.runs,i+4,i+5),16))
        assert(count>0 and pos+count<=CELLS and value>=0 and value<=255,"RLE bound")
        buffer.fill(data,pos,value,count)
        pos+=count
    end
    assert(pos==CELLS,"RLE size")
    return data
end
local function valueAt(row,data,i)
    if data then return buffer.readu8(data,i) end
    return if row.kind=="solid" then 255 else 0
end
local function newChannels()
    local data={SolidMaterial={},SolidOccupancy={},LiquidOccupancy={}}
    for x=1,N do
        for _,name in ipairs(NAMES) do data[name][x]={} end
        for y=1,N do
            for _,name in ipairs(NAMES) do data[name][x][y]=table.create(N) end
        end
    end
    return data
end
local function fill(ch,row,decoded,air,rock)
    local i=0
    for x=1,N do for y=1,N do for z=1,N do
        local v=valueAt(row,decoded,i)
        ch.SolidMaterial[x][y][z]=if v==0 then air else rock
        ch.SolidOccupancy[x][y][z]=v/255
        ch.LiquidOccupancy[x][y][z]=0
        i+=1
    end end end
end
local function match(ch,row,decoded,air,rock)
    local i=0
    for x=1,N do for y=1,N do for z=1,N do
        local v=valueAt(row,decoded,i)
        local material=if v==0 then air else rock
        if ch.SolidMaterial[x][y][z]~=material or
            math.floor(ch.SolidOccupancy[x][y][z]*255+.5)~=v or
            math.floor(ch.LiquidOccupancy[x][y][z]*255+.5)~=0 then return false end
        i+=1
    end end end
    return true
end
local function validatePage(page,bounds)
    assert(page.schemaVersion==1,"Page schema")
    validKey(page.pageKey)
    local expected={}
    local count=0
    local p=page.pageKey
    for x=math.max(p[1]*4,bounds[1]/SIDE),math.min((p[1]+1)*4,bounds[4]/SIDE)-1 do
        for y=math.max(p[2]*4,bounds[2]/SIDE),math.min((p[2]+1)*4,bounds[5]/SIDE)-1 do
            for z=math.max(p[3]*4,bounds[3]/SIDE),math.min((p[3]+1)*4,bounds[6]/SIDE)-1 do
                expected[key({x,y,z})]=true
                count+=1
            end
        end
    end
    assert(count>0 and count<=64 and #page.rows==count,"Page size")
    for _,row in ipairs(page.rows) do
        validKey(row.key)
        local id=key(row.key)
        assert(expected[id],"Duplicate/foreign owner")
        expected[id]=nil
        assert(type(row.payloadSha256)=="string" and #row.payloadSha256==64 and string.match(row.payloadSha256,"^[0-9a-f]+$"),"Payload identity")
        decode(row) -- prevalidate all RLE before any write
    end
    assert(next(expected)==nil,"Missing owner")
end
-- Independent page readback, used by the disposable multi-page certificate.
function M.verifyPage(adapter,page,bounds,air,rock,empty)
    validatePage(page,bounds)
    local count=0
    for _,row in ipairs(page.rows) do
        local expected=if empty then {kind="air"} else row
        assert(match(adapter.read(row.key),expected,decode(expected),air,rock),"Independent page readback mismatch")
        count+=1
        adapter.yieldBudget()
    end
    return count
end
function M.new(adapter,bounds,air,rock)
    assert(type(bounds)=="table" and #bounds==6 and air~=rock,"Materializer config")
    for i=1,3 do
        assert(bounds[i]%SIDE==0 and bounds[i+3]%SIDE==0 and bounds[i]<bounds[i+3],"Envelope alignment")
    end
    local channels=newChannels()
    local completed={}
    local failed=false
    local busy=false
    local airRow={kind="air"}
    local api={}
    function api.apply(page)
        assert(not failed and not busy,"Materializer unavailable")
        validatePage(page,bounds)
        local id=key(page.pageKey)
        assert(not completed[id],"Duplicate page")
        busy=true
        local written={}
        local ok,err=pcall(function()
            -- Includes air owners. Never assume omitted air is empty.
            for _,row in ipairs(page.rows) do
                assert(match(adapter.read(row.key),airRow,nil,air,rock),"Nonempty page baseline")
                adapter.yieldBudget()
            end
            for _,row in ipairs(page.rows) do
                if row.kind~="air" then
                    fill(channels,row,decode(row),air,rock)
                    table.insert(written,row.key) -- before call: partial write may fail
                    adapter.write(row.key,channels)
                end
                adapter.yieldBudget()
            end
            -- Exact readback of every owner, including omitted air.
            for _,row in ipairs(page.rows) do
                assert(match(adapter.read(row.key),row,decode(row),air,rock),"Page readback mismatch")
                adapter.yieldBudget()
            end
        end)
        if not ok then
            failed=true
            local restored,restoreError=pcall(function()
                if #written>0 then
                    fill(channels,airRow,nil,air,rock)
                    for _,k in ipairs(written) do
                        adapter.write(k,channels)
                        adapter.yieldBudget()
                    end
                    for _,row in ipairs(page.rows) do
                        assert(match(adapter.read(row.key),airRow,nil,air,rock),"Rollback mismatch")
                        adapter.yieldBudget()
                    end
                end
            end)
            busy=false
            return {ok=false,restored=restored and #written>0,writesAttempted=#written,error=tostring(err),restoreError=if restored then nil else tostring(restoreError)}
        end
        completed[id]=true
        busy=false
        return {ok=true,owners=#page.rows,writes=#written}
    end
    return api
end
return M
