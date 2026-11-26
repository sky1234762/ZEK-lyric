local now,writes,launches,updates,serial=0,0,0,0,0
local controls={}
noctalia={nowMs=function() return now end,pluginDataDir=function() return '/tmp/plugin' end,
 pluginDir=function() return '/tmp/plugin-code' end,mkdirAll=function() end,getConfig=function() return nil end,
 writeFile=function(path,data) writes=writes+1 end,runAsync=function(cmd,cb) launches=launches+1;cb() end,
 setUpdateInterval=function(ms) assert(ms==250) end,
 json={encode=function(data) controls=data;return '{}' end,decode=function(raw) return {serial=serial,revision=serial,raw=''} end},
 readFileAsync=function(path,cb) cb('{}');return true end,
 state={set=function(key,data) assert(key=='zek-lyric.mpris');updates=updates+1 end}}
dofile('service.luau')
for i=1,40 do now=now+250;serial=i;update() end
assert(launches==1 and writes==6 and updates==41)
assert(controls.online==true)
for i=1,40 do now=now+250;update() end
assert(launches==2,'stalled backend did not restart')
print('service lease, shared snapshots and stalled-backend watchdog OK')
