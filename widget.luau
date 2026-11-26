local L = require('./lib/lyrics.luau')
local Gradient = require('./lib/gradient.luau')
local images = Gradient.new(noctalia)
local Panel = require('./lib/panel.luau')
local spectrum = require('./lib/spectrum.luau').new(noctalia,function() if update then update() end end)
local state = {player=nil,lines={},message='正在连接 MPRIS…',phase='idle',revision=0,sampledAt=noctalia.nowMs()}
local lastRaw, lastTranslation = nil, nil
local translations = {}
local demoStarted = noctalia.nowMs()
local function receive(data)
    if type(data) ~= 'table' then return end
    if data.translation ~= lastTranslation then
        lastTranslation = data.translation
        translations = L.parse(data.translation)
    end
    state.player, state.message, state.phase = data.player, data.message or '', data.phase
    state.revision, state.sampledAt = data.revision or 0, noctalia.nowMs()
    if data.raw ~= lastRaw then
        lastRaw = data.raw
        state.lines = L.parse(data.raw)
    end
end
noctalia.state.watch('zek-lyric.mpris', function(data) receive(data); if update then update() end end)
receive(noctalia.state.get('zek-lyric.mpris'))
local config = nil
local current, scroll, from, elapsed = 0, 0, 0, 10000
local revision, lastFrame = -1, noctalia.nowMs()
local function settings()
    local primary = L.color(noctalia.getColor('primary'), '#89b4fa')
    local errorColor = L.color(noctalia.getColor('error'), '#f38ba8')
    return {
        size=L.clamp(tonumber(noctalia.getConfig('font_size')) or 44,20,96),
        gradient=noctalia.getConfig('color_mode') == 'gradient',
        panelBackground=noctalia.getConfig('background') ~= false,
        spectrum=noctalia.getConfig('audio_visualizer') == true,
        font=noctalia.getSetting('shell.font_family') or 'sans-serif',
        color1=L.color(noctalia.getConfig('lyric_color'), primary, noctalia.getColor),
        color2=L.color(noctalia.getConfig('lyric_color_end'), errorColor, noctalia.getColor),
        translation=noctalia.getConfig('show_translation') ~= false,
        translationSize=L.clamp(tonumber(noctalia.getConfig('translation_size')) or 26,12,64),width=noctalia.getConfig('width') or 620,
        duration=noctalia.getConfig('animation_ms') or 480,offset=noctalia.getConfig('offset_ms') or 0,
        reduced=noctalia.getConfig('reduced_motion'),hide=noctalia.getConfig('hide_idle'),
        hideStopped=noctalia.getConfig('hide_when_not_playing') == true,demo=noctalia.getConfig('demo')}
end
local function draw(dt)
    local p, lines = state.player, state.lines
    if config.demo then
        p = {title='桌面歌词预览',artists={'ZEK-lyric'},status='Playing',positionMs=(noctalia.nowMs()-demoStarted)%12000,lengthMs=12000}
        lines = L.parse('[00:00]让旋律轻轻落在桌面\n[00:04]文字沿着节拍缓缓向前\n[00:08]此刻的光停在这一行')
    end
    if revision ~= state.revision then
        revision, current, scroll, from, elapsed = state.revision, 0, 0, 0, 10000
    end
    local visible = (p ~= nil or not config.hide)
        and (not config.hideStopped or (p ~= nil and p.status == 'Playing'))
    local audioActive=visible and config.panelBackground and config.spectrum and p~=nil and p.status=='Playing' and not config.demo
    spectrum:update(audioActive)
    desktopWidget.setVisible(visible)
    if not visible then
        desktopWidget.setNeedsFrameTick(false)
        return
    end
    local advance = p and p.status=='Playing' and not config.demo and math.max(0,noctalia.nowMs()-state.sampledAt) * (p.rate or 1) or 0
    local position = p and math.max(0,(p.positionMs or 0)+advance+config.offset) or 0
    local index = L.index(lines, position)
    if index ~= current then
        from, current, elapsed = scroll, index, 0
        if config.reduced or math.abs(index-scroll)>3 then from,scroll,elapsed=index,index,config.duration end
    end
    elapsed = elapsed + dt
    if config.reduced then from, elapsed = current, config.duration end
    scroll = from + (current-from)*L.ease(elapsed/config.duration)
    local size, width = config.size, config.width
    local textHeight = math.max(48,size*1.2)
    local hasTranslation = config.translation and #translations>0 and not config.demo
    local rowHeight = textHeight + (hasTranslation and config.translationSize*1.4 or 0)
    local rows = {}
    local first = math.max(1,math.floor(scroll)-1)
    for i=first, math.min(#lines,first+4) do
        local distance = math.abs(i-scroll)
        local translated = hasTranslation and L.translation(translations,lines[i].time) or nil
        local function label(color)
            return {text=lines[i].text,fontSize=size,fontWeight='bold',shadow=true,
                maxWidth=width-36,flexGrow=0,height=textHeight,width=width-36,
                color=color,textAlign='center'}
        end
        local content
        if config.gradient then
            local image=images:get({text=lines[i].text,size=size,width=width-36,height=textHeight,
                color1=config.color1,color2=config.color2,font=config.font})
            if image then
                content=ui.image({path=image.path,width=width-36,height=textHeight,fit='contain',flexGrow=0})
            else
                -- Keep shaped, readable text while a new color/font batch is prepared.
                content=ui.label(label(config.color1))
            end
        else
            content=ui.label(label(config.color1))
        end
        local children={content}
        if translated and translated~='' and translated~=lines[i].text then
            children[#children+1]=ui.label({text=translated,fontSize=config.translationSize,
                color=config.color1,shadow=true,textAlign='center',width=width-36,maxWidth=width-36,
                height=config.translationSize*1.4,flexGrow=0})
        end
        rows[#rows+1]=ui.column({key='line-'..revision..'-'..i,height=rowHeight,width=width-36,gap=0,
            translateY=(i-scroll)*rowHeight-(#rows)*rowHeight+rowHeight,
            scale=1-0.12*L.clamp(distance,0,1),opacity=math.max(0,1-distance*0.45),flexGrow=0},children)
    end
    if #lines == 0 then rows = {ui.label({text=state.message,fontSize=24,color='on_surface_variant',shadow=true,maxWidth=width-36})} end
    if visible then
        local height=rowHeight*3+68
        local foreground=ui.column({width=width,height=height,gap=8,padding=18,align='center',flexGrow=0}, {
            ui.label({key='title',text=p and ((p.title or '')..'  ·  '..table.concat(p.artists or {},', ')) or '桌面歌词',
                height=24,flexGrow=0,fontSize=18,color='on_surface_variant',shadow=true,maxWidth=width-36,maxLines=1}),
            ui.column({key='viewport',width=width-36,height=rowHeight*3,clip=true,align='center',gap=0,flexGrow=0},rows),
        })
        desktopWidget.render(Panel.compose(ui,foreground,config,width,height,spectrum:values(dt)))
    end
    images:flush()
    -- Fetching continues in the service even when this widget has no frames.
    desktopWidget.setNeedsFrameTick(visible and not config.reduced and
        (audioActive or (p and p.status=='Playing' and #lines>0) or elapsed<config.duration))
end
function update()
    config = settings()
    desktopWidget.setWantsSecondTicks(true)
    local now = noctalia.nowMs()
    draw(math.max(0,now-lastFrame))
    lastFrame = now
end
function onFrameTick(_)
    if not config then update(); return end
    local now = noctalia.nowMs()
    draw(math.max(0,now-lastFrame))
    lastFrame = now
end
