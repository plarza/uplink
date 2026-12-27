"""UST3 material programs. Geometry and frame textures share one name table."""
import re
import struct

from PIL import Image

RECORD = struct.Struct('<4I60f')
MODS = dict(scale=(1,2), scroll=(2,2), rotate=(3,1), turb=(4,4), stretch=(5,5), transform=(6,6))
WAVES = ('none','sin','square','triangle','sawtooth','inversesawtooth')
BLENDS = {'add':1, 'one one':1, 'blend':2, 'src_alpha one_minus_src_alpha':2,
          'filter':3, 'dst_color zero':3, 'zero src_color':3,
          'src_alpha one':4, 'one one_minus_src_alpha':5,
          # Nothing clears the alpha the original would read back, so it is one.
          'dst_color one_minus_dst_alpha':3,
          'one_minus_src_alpha src_alpha':10, 'dst_color src_alpha':11,
          'zero one_minus_src_color':12, 'zero one_minus_src_alpha':13,
          'zero src_alpha':14, 'one src_alpha':15,
          'dst_color one':6, 'one_minus_dst_color one':7, 'dst_color src_color':8, 'src_color dst_color':9}


def numbers(text, key, default):
    m = re.search(r'\b'+key+r'\s+([^{}\n]+)', text)
    if m:
        try:
            a = list(map(float,m[1].split()[:len(default)]))
            if len(a) == len(default):
                return a
        except ValueError:
            pass
    return default


def modifiers(stage):
    """tcMod lines as written: they do not commute."""
    ops = []
    for name, rest in re.findall(r'\btcmod\s+(\w+)\s+([^\n{}]+)', stage):
        if name not in MODS or len(ops) == 28:
            continue
        kind, count = MODS[name]
        words = rest.split()
        if name == 'stretch' and words[0] in WAVES:
            words[0] = WAVES.index(words[0])
        try:
            values = [float(w) for w in words[:count]]
        except ValueError:
            continue
        ops += [kind, *(values+[0]*6)[:6]]
    return (ops+[0]*28)[:28]


def shape(shader, params):
    """What deformVertexes does beside a wave along the normal."""
    kind, vector = 0, [0,0,0]
    move = re.search(r'deformvertexes\s+move\s+(\S+)\s+(\S+)\s+(\S+)\s+(\w+)([^\n]*)', shader)
    bulge = re.search(r'deformvertexes\s+bulge\s+(\S+)\s+(\S+)\s+(\S+)', shader)
    if move and move[4] in WAVES:
        kind, vector = 1, [float(x) for x in move.groups()[:3]]
        params[22:28] = [0, WAVES.index(move[4]), *([float(x) for x in move[5].split()[:4]]+[0]*4)[:4]]
    elif bulge:
        kind, vector = 2, [float(x) for x in bulge.groups()]
    elif re.search(r'deformvertexes\s+autosprite2', shader):
        kind = 3
    return [kind+(16 if 'polygonoffset' in shader else 0), *vector]


def constant(text, key):
    m = re.search(r'\b'+key+r'\s+const\s+\(?\s*([\d.]+)(?:\s+([\d.]+)\s+([\d.]+))?', text)
    return [float(x) for x in m.groups() if x] if m else None


def colour(stage):
    rgb = constant(stage,'rgbgen')
    return [16,*rgb,0] if rgb and len(rgb) == 3 else wave(stage,r'rgbgen\s+wave')


def opacity(stage, fade=False):
    # The alpha slot also carries a pulsing texture (16 up) or a highlight (8).
    # No stage in the supplied maps wants two of the three.
    a = constant(stage,'alphagen')
    if a:
        return [0,a[0],0,0,0]
    if fade and re.search(r'\balphagen\s+vertex', stage):
        return [10,0,0,0,0]
    far = re.search(r'\balphagen\s+portal(?:\s+([\d.]+))?', stage)
    if far:
        return [9,float(far[1] or 256),0,0,0]
    if 'lightingspecular' in stage:
        return [8,0,0,0,0]
    return wave(stage,r'alphagen\s+wave')


def wave(text, key):
    match = re.search(r'\b'+key+r'\s+(\w+)', text)
    if match and match[1] in WAVES:
        return [WAVES.index(match[1]), *numbers(text, key+r'\s+\w+', [1,0,0,0])]
    return [0,1,0,0,0]


def program(shader, resolve, fade=False, doubled=False):
    # Faded: the vertices carry how much of each layer shows (flag 2048).
    stages = re.findall(r'\{([^{}]*)\}', shader)
    if not re.search(r'\b(animmap|blendfunc|tcmod|deformvertexes|tcgen|wave|alphafunc)\b',shader):
        return []
    result, bright = [], []
    for stage in stages:
        match = re.search(r'\b(map|lightmap|clampmap|animmap)\s+([^\n]+)',stage)
        if not match:
            continue
        names = match[2].split()
        fps = 0
        if match[1] == 'animmap':
            try:
                fps = float(names.pop(0))
            except (ValueError, IndexError):
                return []
        else:
            names = names[:1]
        if not names:
            return []
        if names[0] == '$lightmap':
            # It multiplies all that is there. Over a solid first layer that is
            # every layer that adds to it; else it darkens what shows through too.
            if result and result[0][1] == 0:
                for _,blend,params in result:
                    if blend in (0,1,2,4,5,10):
                        params[1] = 1
            elif result:
                # As a filter it counts once: what it darkens has been doubled.
                once = [16,.5,.5,.5,0] if doubled else [0,1,0,0,0]
                filters = [0,1,0,0, 1,1,0,0, 0,0,0,0, *once, 0,1,0,0,0, *result[0][2][22:32], *[0]*28]
                result.append(([resolve('$whiteimage',False)],3,filters))
            continue
        blend = re.search(r'\bblendfunc\s+(\w+(?:\s+gl_\w+)?)',stage)
        if blend:
            key = ' '.join(blend[1].replace('gl_', '').split())
            if key not in BLENDS and key != 'one zero':
                return []
            blend = BLENDS.get(key,0)
        else:
            blend = 0
        lit = int(bool(re.search(r'rgbgen\s+(?:(?:exact)?vertex|lightingdiffuse)',stage)))
        shine = False
        if not result and blend in (3,11) and '$lightmap' in shader:
            shine = blend == 11 and 'lightingspecular' in stage
            blend, lit = 0, 1
        frames = [resolve(name,blend in (2,4,5,10,11,13,14,15) or 'alphafunc' in stage) for name in names]
        if not all(frames):
            return []
        flags = int(match[1]=='clampmap') | (2 if re.search(r'tcgen\s+environment',stage) else 0)
        if 'alphafunc' in stage:
            flags |= 4 if 'gt0' in stage else 8
        deform = numbers(shader,r'deformvertexes\s+wave',[0])[0]
        params = [fps, lit, flags, *numbers(stage,r'tcmod\s+rotate',[0]),
                  *numbers(stage,r'tcmod\s+scale',[1,1]), *numbers(stage,r'tcmod\s+scroll',[0,0]),
                  *numbers(stage,r'tcmod\s+turb',[0,0,0,0]),
                  *colour(stage), *([0,1,0,0,0] if shine else opacity(stage,fade)),
                  deform,*wave(shader,r'deformvertexes\s+wave\s+\S+')]
        if re.search(r'deformvertexes\s+autosprite\s',shader):
            params[2] |= 1024
            params[4:7] = [1,1,1]
        params += shape(shader,params)
        params += modifiers(stage)
        params[2] |= 2048*fade
        if doubled and not lit and re.search(r'rgbgen\s+identity\b',stage) and blend in (0,1,2,4,5,10):
            bright.append(params)
        result.append((frames,blend,params))
        if shine:
            # The texture's alpha says how glossy each part of it is.
            white = resolve(names[0],'gloss')
            glint = [0,1,0,0, 1,1,0,0, 0,0,0,0, 0,1,0,0,0, 8,0,0,0,0, deform,*params[23:]]
            result.append(([white],4,glint))
    # Quake III's display doubles what it is given. "identity" is given whole,
    # everything else unlit is halved first. Light maps already count it.
    for params in bright:
        if not params[1]:
            params[12:17] = [16,2,2,2,0]
    return result


def holed(out, stem):
    """Whether any of this texture is meant to be seen through."""
    with Image.open(out/(stem+'.png')) as image:
        return image.mode in ('RGBA','LA','PA') and image.getchannel('A').getextrema()[0] < 128


def write(out, materials, programs, owners=None):
    records = []
    for index, (paint, light) in enumerate(materials.copy()):
        owner = (owners or {}).get(index, -1)
        stages = programs.get(paint, ())
        if owner >= 0 and not stages:
            # A moving grate keeps its holes.
            stages = surface(paint)
            stages[0][2][2] |= 8*holed(out,paint)
        for frames, blend, params in stages:
            params = list(params)
            params[2] += (owner+1)*4096
            records.append(RECORD.pack(index,len(materials),len(frames),blend,*params))
            materials.extend((frame,light) for frame in frames)
    if records:
        (out/'stages.bin').write_bytes(struct.pack('<4sI', b'UST3',len(records))+b''.join(records))


def surface(stem, fps=0, frames=None, scroll=0, water=False, blend=0, alpha=1, style=0):
    params = [fps, 1, (16 if water else 0) + style*32, 0, 1, 1, scroll, 0,
              0,0,0,0, 0,1,0,0,0, 0,alpha,0,0,0, 0,0,1,0,0,0, *[0]*32]
    return [(frames or [stem],blend,params)]
