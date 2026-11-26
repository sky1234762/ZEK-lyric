local M={}
function M.new(host,changed)
    local self={running=false,active=false,error=nil}
    local values,target={},{}
    for i=1,32 do values[i]=0;target[i]=0 end
    local function lease() return host.pluginDataDir()..'/spectrum-'..tostring(host.nowMs())..'-'..tostring(math.random(1,1000000000))..'.json' end
    local control=lease()
    local generation=0
    local lastWrite,retry,lastSample=-10000,0,0
    local function quote(s) return "'"..s:gsub("'","'\\''").."'" end
    function self:update(active)
        local now=host.nowMs()
        local toggled=active~=self.active
        if toggled then lastSample=now end
        if active and self.running and now-lastSample>8000 then
            self.running=false;control=lease();lastWrite=-10000
        end
        self.active=active
        if not active then
            for i=1,32 do target[i]=0;values[i]=0 end
            self.error=nil
        end
        if (self.running or active) and (toggled or now-lastWrite>=1000) then
            host.writeFile(control,host.json.encode({active=active}));lastWrite=now
        end
        if active and not self.running and now>=retry then
            generation=generation+1
            local token=generation
            lastSample=now
            self.running=host.runStream('exec python3 '..quote(host.pluginDir()..'/spectrum.py')..' '..quote(control),function(line)
                if token~=generation then return end
                local ok,data=pcall(host.json.decode,line)
                if not ok or type(data)~='table' or type(data.bands)~='table' or #data.bands~=32 then return end
                if not self.active then return end
                self.error=data.error
                for i=1,32 do target[i]=math.max(0,math.min(1,tonumber(data.bands[i]) or 0)) end
                lastSample=host.nowMs()
                changed()
            end)
            if not self.running then retry=now+5000;self.error='音频采集启动失败' end
        end
    end
    function self:values(dt)
        local stale=host.nowMs()-lastSample>2000
        for i=1,32 do
            local nextValue=stale and 0 or target[i]
            local speed=nextValue>values[i] and 60 or 180
            local blend=1-math.exp(-math.max(0,dt)/speed)
            values[i]=values[i]+(nextValue-values[i])*blend
        end
        return values
    end
    return self
end
return M
