-- Only cache misses launch a bounded batch render; frames reuse complete images.
local M = {}
function M.new(host)
    local cache, queue, order = {}, {}, {}
    local busy, retryAt = false, 0
    local function quote(value) return "'" .. value:gsub("'", "'\\''") .. "'" end
    local self = {}
    function self:get(spec)
        local key = host.json.encode(spec)
        if cache[key] then return cache[key] end
        if #queue < 5 then
            for _, item in ipairs(queue) do if item.key==key then return nil end end
            queue[#queue+1]={key=key,spec=spec}
        end
        return nil
    end
    function self:flush()
        if busy or #queue==0 or host.nowMs()<retryAt then queue={};return end
        local batch, specs = queue, {}
        queue={}
        for _, item in ipairs(batch) do specs[#specs+1]=item.spec end
        busy=true
        local command = 'python3 ' .. quote(host.pluginDir() .. '/render_gradient.py') .. ' '
            .. quote(host.pluginDataDir() .. '/gradient-v2') .. ' ' .. quote(host.json.encode(specs))
        local accepted=host.runAsync(command,function(result)
            busy=false
            local ok, data=pcall(host.json.decode,result.stdout or '')
            if result.exitCode~=0 or not ok or type(data)~='table' or #data~=#batch then
                retryAt=host.nowMs()+5000
                return
            end
            for i,item in ipairs(batch) do
                local image=data[i]
                if type(image)=='table' and type(image.path)=='string'
                    and type(image.left)=='number' and type(image.right)=='number' then
                    cache[item.key]=image;order[#order+1]=item.key
                end
            end
            while #order>16 do cache[table.remove(order,1)]=nil end
        end,10000)
        if accepted==false then busy=false;retryAt=host.nowMs()+5000 end
    end
    return self
end
return M
