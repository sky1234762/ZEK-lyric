-- Pure timeline helpers; compatible with Luau and Lua for offline testing.
local M = {}
function M.clamp(x, a, b) return math.max(a, math.min(b, x)) end
local function stamp(m, s) return tonumber(m) * 60000 + tonumber(s) * 1000 end
function M.parse(raw)
    if type(raw) ~= "string" or #raw > 1024 * 1024 then return {} end
    local offset = tonumber(raw:match('%[offset:([%+%-]?%d+)%]')) or 0
    local lines = {}
    raw = raw:gsub('^\239\187\191', '')
    for sourceRow in (raw .. '\n'):gmatch('(.-)\n') do
        local row = sourceRow:gsub('\r', '')
        local times, rest = {}, row
        while true do
            local m, s, tail = rest:match('^%s*%[(%d+):(%d+%.?%d*)%](.*)$')
            if not m then break end
            times[#times + 1] = stamp(m, s) + offset
            rest = tail
        end
        if #times > 0 then
            local text, words, cursor = '', {}, 1
            while true do
                local a, b, m, s = rest:find('<(%d+):(%d+%.?%d*)>', cursor)
                if not a then text = text .. rest:sub(cursor); break end
                text = text .. rest:sub(cursor, a - 1)
                words[#words + 1] = {time = stamp(m, s) + offset, first = #text + 1}
                cursor = b + 1
            end
            for i, word in ipairs(words) do
                word.last = words[i + 1] and words[i + 1].first - 1 or #text
            end
            for _, time in ipairs(times) do
                lines[#lines + 1] = {time = time, text = text, words = words, order = #lines + 1}
            end
        end
        if #lines >= 5000 then break end
    end
    table.sort(lines, function(a,b)
        if a.time == b.time then return a.order < b.order end
        return a.time < b.time
    end)
    local merged = {}
    for _, line in ipairs(lines) do
        local previous = merged[#merged]
        if previous and previous.time == line.time then
            if line.text ~= previous.text and line.text ~= '' then
                previous.text = previous.text .. ' / ' .. line.text
                previous.words = {} -- translation shares the line timestamp
            end
        else merged[#merged + 1] = line end
    end
    return merged
end
function M.index(lines, position)
    local low, high, found = 1, #lines, 0
    while low <= high do
        local mid = math.floor((low + high) / 2)
        if lines[mid].time <= position then found = mid; low = mid + 1
        else high = mid - 1 end
    end
    return found
end
function M.ease(t) return 1 - (1 - M.clamp(t,0,1)) ^ 3 end
-- Match translation timestamps without changing the original lyric timeline.
function M.translation(lines, time)
    local i = M.index(lines, time + 300)
    if i > 0 and math.abs(lines[i].time-time) <= 300 then return lines[i].text end
    return nil
end
function M.color(value, fallback, resolve)
    if type(value)~='string' then return fallback end
    value=value:match('^%s*(.-)%s*$')
    if value:match('^#%x%x%x$') then
        value='#'..value:sub(2,2):rep(2)..value:sub(3,3):rep(2)..value:sub(4,4):rep(2)
    end
    if value:match('^#%x%x%x%x%x%x$') or value:match('^#%x%x%x%x%x%x%x%x$') then return value end
    if resolve and value:match('^[%a_][%w_]*$') then
        local ok,color=pcall(resolve,value)
        if ok then return M.color(color,fallback) end
    end
    return fallback
end
function M.mix(a,b,t)
    local channels={}
    for i=2,6,2 do
        local x,y=tonumber(a:sub(i,i+1),16),tonumber(b:sub(i,i+1),16)
        channels[#channels+1]=string.format('%02x',math.floor(x+(y-x)*t+0.5))
    end
    local alpha = #a==9 and a:sub(8,9) or ''
    return '#'..table.concat(channels)..alpha
end
return M
