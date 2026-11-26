#!/usr/bin/env python3
"""Shape each whole lyric once; paint continuous gradients without strip clipping."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

import cairo
import gi
gi.require_version('Pango', '1.0')
gi.require_version('PangoCairo', '1.0')
from gi.repository import Pango, PangoCairo

SCALE = 3


def rgba(value):
    if not isinstance(value, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?', value):
        raise ValueError('invalid resolved color')
    value = value[1:]
    if len(value) == 6:
        value += 'ff'
    return tuple(int(value[i:i+2], 16)/255 for i in (0, 2, 4, 6))


def render(spec, directory):
    text = spec['text']
    if not isinstance(text, str) or len(text.encode()) > 16384:
        raise ValueError('lyric line too long')
    width, height, size = (float(spec[k]) for k in ('width', 'height', 'size'))
    if not all(math.isfinite(x) for x in (width, height, size)) or not (1 <= width <= 1200 and 1 <= height <= 200 and 20 <= size <= 96):
        raise ValueError('invalid text geometry')
    start, end = rgba(spec['color1']), rgba(spec['color2'])
    font = str(spec.get('font') or 'sans-serif')[:200]
    key = hashlib.sha256(json.dumps(['horizontal-v3',text,width,height,size,start,end,font,SCALE],ensure_ascii=False).encode()).hexdigest()
    meta = directory/(key+'.json')
    image_path = directory/(key+'.png')
    if meta.is_file() and image_path.is_file():
        os.utime(meta, None)
        return json.loads(meta.read_text())
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(width*SCALE), math.ceil(height*SCALE))
    ctx = cairo.Context(surface)
    ctx.scale(SCALE, SCALE)
    layout = PangoCairo.create_layout(ctx)
    description = Pango.FontDescription()
    description.set_family(font)
    description.set_weight(Pango.Weight.BOLD)
    description.set_absolute_size(size*Pango.SCALE)
    layout.set_font_description(description)
    layout.set_single_paragraph_mode(True)
    layout.set_text(text, -1)
    layout.set_width(int((width-8)*Pango.SCALE))
    layout.set_ellipsize(Pango.EllipsizeMode.END)
    layout.set_alignment(Pango.Alignment.CENTER)
    ink, logical = layout.get_extents()
    y = (height-logical.height/Pango.SCALE)/2-logical.y/Pango.SCALE
    left = max(0, 4+ink.x/Pango.SCALE)
    right = min(width, left+ink.width/Pango.SCALE)
    ctx.move_to(4, y)
    PangoCairo.layout_path(ctx, layout)
    glyphs = ctx.copy_path()
    # One shadow and one continuous gradient, shaping the complete line only once.
    ctx.new_path()
    ctx.save()
    ctx.translate(0, 1)
    ctx.append_path(glyphs)
    ctx.set_source_rgba(0,0,0,.5)
    ctx.fill()
    ctx.restore()
    gradient = cairo.LinearGradient(left, 0, max(left+1, right), 0)
    for offset, color in [(0,start),(1,end)]:
        gradient.add_color_stop_rgba(offset, *color)
    ctx.new_path()
    ctx.append_path(glyphs)
    ctx.set_source(gradient)
    ctx.fill()
    with tempfile.NamedTemporaryFile(dir=directory, suffix='.tmp', delete=False) as output:
        tmp = Path(output.name)
    try:
        surface.write_to_png(str(tmp))
        os.replace(tmp, image_path)
    finally:
        tmp.unlink(missing_ok=True)
    result = {'path':str(image_path),'left':left,'right':right}
    with tempfile.NamedTemporaryFile(mode='w',dir=directory,suffix='.tmp',delete=False) as output:
        json.dump(result, output)
        tmp = Path(output.name)
    os.replace(tmp, meta)
    return result


def main():
    directory = Path(sys.argv[1]);directory.mkdir(parents=True,exist_ok=True)
    specs = json.loads(sys.argv[2])
    if not isinstance(specs,list) or len(specs)>5:
        raise ValueError('expected up to five visible lines')
    results = [render(spec,directory) for spec in specs]
    # Bound the on-disk cache; all widget instances share content-addressed files.
    for old in sorted(directory.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[64:]:
        for suffix in ('.png','.json'):
            (directory/(old.stem+suffix)).unlink(missing_ok=True)
    print(json.dumps(results,ensure_ascii=False))

if __name__ == '__main__':
    main()
