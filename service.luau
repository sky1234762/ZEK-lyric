-- One backend for all desktop instances. A lease ends it after plugin disable.
local directory = noctalia.pluginDataDir() .. '/runtime-1.1.2'
local control = directory .. '/control.json'
local snapshot = directory .. '/snapshot.json'
local key = 'zek-lyric.mpris'
local lastControl, lastLaunch, lastSerial, lastSeen = -10000, -10000, nil, noctalia.nowMs()
local reading, readAt, readToken = false, 0, 0
local function quote(value) return "'" .. value:gsub("'", "'\\''") .. "'" end
noctalia.mkdirAll(directory)
function update()
    local now = noctalia.nowMs()
    if now-lastControl >= 2000 then
        noctalia.writeFile(control, noctalia.json.encode({online=noctalia.getConfig('online') ~= false,
            dir=noctalia.getConfig('lyrics_dir') or '~/Music/Lyrics',file=noctalia.getConfig('lrc_file') or ''}))
        lastControl = now
    end
    if (lastSerial == nil or now-lastSeen > 8000) and now-lastLaunch >= 10000 then
        lastLaunch = now
        noctalia.runAsync('python3 ' .. quote(noctalia.pluginDir() .. '/backend.py') .. ' --daemon --state-dir ' .. quote(directory), function() end)
    end
    if reading and now-readAt < 3000 then return end
    readToken = readToken + 1
    local token = readToken
    reading, readAt = true, now
    local accepted = noctalia.readFileAsync(snapshot, function(raw)
        if token ~= readToken then return end
        reading = false
        local ok, data = pcall(noctalia.json.decode, raw or '')
        if ok and type(data) == 'table' and data.serial ~= lastSerial then
            lastSerial, lastSeen = data.serial, noctalia.nowMs()
            noctalia.state.set(key, data)
        elseif noctalia.nowMs()-lastSeen > 8000 then
            noctalia.state.set(key, {revision=0,raw='',phase='error',message='MPRIS 后端没有响应 · 请检查 backend.log'})
        end
    end)
    if accepted == false then reading = false end
end
noctalia.setUpdateInterval(250)
update()
