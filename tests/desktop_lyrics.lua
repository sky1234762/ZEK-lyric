local L=dofile('lib/lyrics.luau')
local Gradient=dofile('lib/gradient.luau')
local Panel=dofile('lib/panel.luau')
local Spectrum=dofile('lib/spectrum.luau')
local parsed=L.parse('[offset:-250]\n[00:02.00][00:03.000]hello\n[00:01.5]你好\n[00:01.5]translation')
assert(#parsed==3 and parsed[1].time==1250 and parsed[1].text=='你好 / translation')
assert(L.index(parsed,0)==0 and L.index(parsed,2000)==2 and L.index(parsed,4000)==3)
local palette={primary='#123456',error='#abcdef'}
local now,tree,watch,frames,visible=0,nil,nil,false,true
local cfg={font_size=44,width=620,animation_ms=480,offset_ms=0,hide_idle=true}
require=function(path) if path=='./lib/spectrum.luau' then return Spectrum end; if path=='./lib/panel.luau' then return Panel end; if path=='./lib/gradient.luau' then return Gradient end;assert(path=='./lib/lyrics.luau');return L end
local queuedRenders={}
local streams,leaseValue={},nil
local encoded={}
local function encode(value)
    if value.active~=nil then leaseValue=value.active;return tostring(value.active) end
    if value.text then
        return table.concat({value.text,value.color1,value.color2,value.size,value.width,value.height,value.font},'|')
    end
    encoded[#encoded+1]=value;return tostring(#encoded)
end
noctalia={writeFile=function() end,runStream=function(command,callback) streams[#streams+1]=callback;return true end,getSetting=function() return 'sans-serif' end,
 pluginDir=function() return '/plugin' end,pluginDataDir=function() return '/data' end,
 json={encode=encode,decode=function(value) return value end},
 runAsync=function(command,callback)
  queuedRenders[#queuedRenders+1]={callback=callback,specs=encoded[#encoded]}
  return true end,
 getColor=function(role) return palette[role] end,nowMs=function() return now end,getConfig=function(k) return cfg[k] end,
 state={get=function() return nil end,watch=function(_,cb) watch=cb end}}
ui=setmetatable({}, {__index=function(_,kind) return function(props,children) return {props=props,children=children} end end})
desktopWidget={setVisible=function(v) visible=v end,setNeedsFrameTick=function(v) frames=v end,
 setWantsSecondTicks=function() end,render=function(t) tree=t end}
dofile('widget.luau');update();assert(not visible)
for i=1,20 do
 now=now+500
 watch({revision=i,phase='ready',player={title='song '..i,artists={'A'},status='Playing',positionMs=4500},raw='[00:00]first '..i..'\n[00:04]second '..i})
 assert(visible and frames and tree.children[2].children[2].children[1].props.text=='second '..i)
 assert(tree.children[2].children[2].children[1].props.fontSize==44)
end
watch({revision=21,phase='idle',raw='',message='等待播放器'})
assert(not visible and not frames)
cfg.reduced_motion=true
watch({revision=22,phase='ready',raw='[00:00]after hidden',player={title='new',artists={},status='Playing',positionMs=0}})
assert(visible and not frames and tree.children[2].children[1].children[1].props.text=='after hidden')
print('timeline and renderer: 20 backend song snapshots, hide/reconnect OK')

assert(L.mix('#ff0000','#0000ff',0)=='#ff0000')
assert(L.mix('#ff0000','#0000ff',1)=='#0000ff')
assert(L.color('broken','#89b4fa')=='#89b4fa')
assert(L.translation(L.parse('[00:01.20]译词'),1000)=='译词')
assert(L.translation(L.parse('[00:02]下一句'),1000)==nil)
cfg.follow_theme_colors=false
cfg.lyric_color='#ff0000';cfg.lyric_color_end='#0000ff';cfg.font_size=56
cfg.translation_size=30;cfg.show_translation=true
watch({revision=23,phase='ready',raw='[00:00]Original',translation='[00:00]中文译词',player={title='new',artists={},status='Paused',positionMs=0}})
local row=tree.children[2].children[1]
assert(row.children[1].props.color=='#ff0000' and row.children[1].props.fontSize==56)
assert(row.children[2].props.text=='中文译词' and row.children[2].props.fontSize==30)
cfg.show_translation=false;update()
assert(#tree.children[2].children[1].children==1)
local function finishRender()
    local job=table.remove(queuedRenders,1)
    assert(job,'expected asynchronous render')
    local results={}
    for _,spec in ipairs(job.specs) do
        results[#results+1]={path=spec.color2..'-fill.png',left=30,right=200}
    end
    job.callback({exitCode=0,stdout=results})
    update()
end
cfg.color_mode='gradient';update()
assert(#queuedRenders==1)
-- Pending work uses a readable single label, not horizontal bands.
assert(tree.children[2].children[1].children[1].props.text=='Original')
finishRender()
local layer=tree.children[2].children[1].children[1]
assert(layer.props.path=='#0000ff-fill.png')
assert(not layer.children,'gradient must be a single whole-line image')
for i=1,30 do now=now+16;onFrameTick('0.016') end
assert(#queuedRenders==0,'animation regenerated gradient images')
cfg.show_translation=true
watch({revision=24,phase='ready',raw='[00:00]No translation',player={title='next',artists={},status='Paused',positionMs=0}})
assert(#tree.children[2].children[1].children==1,'old translation leaked across tracks')
finishRender()
cfg.follow_theme_colors=true;cfg.lyric_color=nil;cfg.lyric_color_end=nil;cfg.color_mode='solid';update()
assert(tree.children[2].children[1].children[1].props.color=='#123456')
cfg.color_mode='gradient';update();finishRender()
layer=tree.children[2].children[1].children[1]
assert(layer.props.path=='#abcdef-fill.png')
palette.primary='#654321';palette.error='#fedcba';update();finishRender()
layer=tree.children[2].children[1].children[1]
assert(layer.props.path=='#fedcba-fill.png')
cfg.follow_theme_colors=true;cfg.lyric_color='secondary';cfg.lyric_color_end='tertiary'
palette.secondary='#f01020';palette.tertiary='#1020f0';update();finishRender()
assert(tree.children[2].children[1].children[1].props.path=='#1020f0-fill.png')
palette.secondary='#80ab90';palette.tertiary='#a09080';update();finishRender()
assert(tree.children[2].children[1].children[1].props.path=='#a09080-fill.png')
assert(L.color('secondary','#000000',noctalia.getColor)=='#80ab90')
assert(L.color('missing','#000000',noctalia.getColor)=='#000000')
assert(L.color('#abc','#000000')=='#aabbcc')
assert(L.color('#abcdef80','#000000')=='#abcdef80')
assert(L.mix('#abcdef80','#000000',.3):sub(8)=='80')
print('whole-line image cache, theme roles, font settings, translation toggle: OK')

cfg.color_mode='solid'
-- Playback visibility is independent of the old no-player-only setting.
cfg.hide_idle=false;cfg.hide_when_not_playing=true
watch({revision=300,phase='idle',raw='',message='等待播放器'})
assert(not visible and not frames)
local function playback(status)
    watch({revision=301,phase='ready',raw='[00:00]Playback state',
        player={title='state',artists={},status=status,positionMs=0}})
end
for _,status in ipairs({'Paused','Stopped','Unknown'}) do
    playback(status);assert(not visible and not frames)
end
playback('Playing');assert(visible,'resume did not wake the widget')
playback('Paused');assert(not visible)
cfg.hide_when_not_playing=false;update();assert(visible,'disabling auto-hide did not restore paused lyrics')
watch({revision=302,phase='idle',raw='',message='等待播放器'});assert(visible)
cfg.hide_when_not_playing=true;update();assert(not visible)
cfg.demo=true;update();assert(visible,'explicit animation preview should stay visible')
print('auto-hide on pause/stop/no-player, resume, disabled setting and demo: OK')

-- Spectrum comes from actual supplied audio frames, not a simulated animation.
cfg.demo=false;cfg.audio_visualizer=true;cfg.hide_when_not_playing=true
playback('Playing');assert(#streams==1 and leaseValue==true)
local samples={};for i=1,32 do samples[i]=i/32 end
streams[1]({bands=samples});now=now+200;update()
local audioLayer=tree.children[1]
assert(audioLayer.props.key=='spectrum-layer')
local bars=audioLayer.children[1].children
assert(#bars==32 and bars[32].props.height>bars[1].props.height)
assert(tree.props.radius==20)
playback('Paused');assert(not visible and leaseValue==false)
playback('Playing');assert(visible and #streams==1 and leaseValue==true)
cfg.audio_visualizer=false;update();assert(leaseValue==false)
assert(tree.props.key~='panel-root')
print('32 real spectrum values, rounded panel and stop/resume switch: OK')

cfg.audio_visualizer=true;cfg.background=false
playback('Playing');assert(tree.props.key~='panel-root' and leaseValue==false)
cfg.background=true;update();assert(tree.props.key=='panel-root' and leaseValue==true)
assert(tree.children[1].props.height+tree.children[2].props.height==tree.props.height)
assert(tree.children[2].props.translateY==-1)
cfg.audio_visualizer=false;update();assert(tree.props.key~='panel-root' and leaseValue==false)
print('background switch controls spectrum without extra layout height: OK')
