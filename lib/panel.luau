-- One foreground and an optional 32-band layer; no image/background fetches.
local M = {}
function M.compose(ui, foreground, config, width, height, values)
    foreground.props.radius = 20
    if not config.panelBackground or not config.spectrum then return foreground end
    local bars = {}
    local bandWidth = (width - 40 - 31*3)/32
    local function mix(a,b,t)
        local channels={}
        for i=2,6,2 do
            local x,y=tonumber(a:sub(i,i+1),16),tonumber(b:sub(i,i+1),16)
            channels[#channels+1]=string.format('%02x',math.floor(x+(y-x)*t+.5))
        end
        return '#'..table.concat(channels)
    end
    for i=1,32 do
        local value=values[i] or 0
        bars[i]=ui.box({key='band-'..i,width=bandWidth,height=math.max(1,value*height*.42),
            fill=mix(config.color1,config.color2,(i-1)/31),radius=2,
            opacity=value>.001 and .3 or 0,flexGrow=0})
    end
    foreground.props.height=height-1
    foreground.props.translateY=-1
    return ui.column({key='panel-root',width=width,height=height,gap=0,padding=0,
        clip=true,radius=20}, {
        ui.column({key='spectrum-layer',width=width,height=1,gap=0,padding=0,clip=false,flexGrow=0}, {
            ui.row({key='spectrum-bands',width=width-40,height=height-40,translateX=20,translateY=20,
                gap=3,align='end',flexGrow=0},bars),
        }),
        foreground,
    })
end
return M
