"""Project BSP30 decals onto nearby faces and retain animated sprite billboards."""
import struct
from PIL import Image
import worldstages


def sprite_frames(path):
    data = path.read_bytes()
    magic,version,kind,fmt,_,w,h,n = struct.unpack_from('<4s3if3i',data)
    if (magic,version)!=(b'IDSP',2):
        return
    offset = 42+3*struct.unpack_from('<H',data,40)[0]
    palette = data[42:offset]
    for _ in range(n):
        group = struct.unpack_from('<i',data,offset)[0]
        offset += 4
        count = 1
        if group:
            count = struct.unpack_from('<i',data,offset)[0]
            offset += 4+4*count
        for _ in range(count):
            left,top,width,height = struct.unpack_from('<4i',data,offset)
            offset += 16
            pixels = data[offset:offset+width*height]
            offset += width*height
            image = Image.frombytes('P',(width,height),pixels)
            image.putpalette(palette)
            if fmt==2:
                image = Image.new('RGBA',(width,height),tuple(palette[-3:]))
                image.putalpha(Image.frombytes('L',(width,height),pixels))
            elif fmt==3:
                image.info['transparency'] = 255
            yield image.convert('RGBA'),kind,(left,top)


def billboards(mod,entities,out,batches,programs,aliases):
    paths = {}
    for folder in (mod.parent/'valve',mod):
        for path in (folder/'sprites').glob('*.spr'):
            paths['sprites/'+path.name.lower()] = path
    cache = {}
    for e in entities:
        if e.get('classname') not in ('env_glow','env_sprite','cycler_sprite'):
            continue
        if e.get('targetname') and not int(e.get('spawnflags',0))&1:
            continue
        path = paths.get(e.get('model','').lower())
        if not path or 'origin' not in e:
            continue
        if path not in cache:
            frames = []
            for image,kind,(left,top) in sprite_frames(path):
                stem = f'spr{len(cache)}_{len(frames)}'
                image.save(out/(stem+'.png'),compress_level=1)
                frames.append(stem)
            if not frames:
                continue
            cache[path] = frames,kind,left,top,image.width,image.height
        frames,kind,left,top,w,h = cache[path]
        mode = int(e.get('rendermode',0))
        alpha = float(e.get('renderamt',255))/255 if mode else 1
        if not alpha: continue
        colour = [float(v)/255 for v in e.get('rendercolor','255 255 255').split()]
        if not any(colour): colour = [1,1,1]
        scale = float(e.get('scale',1)) or 1
        name = f'billboard{len(programs)}'
        program = worldstages.surface(frames[0],abs(float(e.get('framerate',10))),frames,
                                      blend=4 if mode in (3,5) else 2,alpha=alpha)
        params = program[0][2]
        params[1] = 0
        params[2] = 1025 | (2048 if kind in (0,1) else 0)
        params[4:7] = colour
        origin = tuple(map(float,e['origin'].split()))
        # What the client's billboards need to know of a GoldSrc sprite.
        params[33:36] = origin
        params[36] = 3 if mode != 3 else 2 if int(e.get('renderfx',0)) == 14 else 1
        aliases[name] = frames[0]
        programs[name] = program
        batches[name,'white'] = [[(*origin,u,v,(left+w*u)*scale,(top-h*v)*scale)
                                  for u,v in ((0,0),(1,0),(1,1),(0,1))]]


def beams(mod,entities,out,batches,programs,aliases):
    """env_beam that starts lit: two crossed strips, as wide as measured on rock2."""
    from pathlib import Path
    import numpy as np
    spots = {e['targetname']: np.array(e['origin'].split(),float) for e in entities if 'targetname' in e and 'origin' in e}
    cache = {}
    for e in entities:
        flags = int(e.get('spawnflags') or 0)
        if e.get('classname') != 'env_beam' or not flags & 1 or flags & 12: continue
        a, b = (spots.get(e.get(k,'')) for k in ('LightningStart','LightningEnd'))
        name = Path(e.get('texture','')).name.lower()
        path = next((p for root in (mod,mod.parent/'valve') for p in (root/'sprites').glob('*.spr') if p.name.lower() == name), None)
        if a is None or b is None or path is None or not (b-a).any(): continue
        if path not in cache:
            image = next(sprite_frames(path))[0]
            cache[path] = f'beam{len(cache)}'
            image.save(out/(cache[path]+'.png'),compress_level=1)
        stem = f'ray{len(programs)}'
        program = worldstages.surface(cache[path],blend=4,alpha=float(e.get('renderamt') or 255)/384)
        program[0][2][1] = 0
        program[0][2][2] = 1025
        program[0][2][4:7] = [float(v)/255 for v in e.get('rendercolor','255 255 255').split()]
        aliases[stem], programs[stem] = cache[path], program
        along = (b-a)/np.linalg.norm(b-a)
        side = np.cross(along,(0,0,1) if abs(along[2]) < .9 else (1,0,0)); side /= np.linalg.norm(side)
        half = float(e.get('BoltWidth') or 10)*.16
        batches[stem,'white'] = [[(*(p+s*half*n),(s+1)/2,v,.5,.5) for p,s,v in ((a,-1,0),(a,1,0),(b,1,1),(b,-1,1))]
                                 for n in (side,np.cross(along,side))]


def decals(mod,entities,out,batches,surfaces):
    import numpy as np
    from goldworld import archives
    decals = [e for e in entities if e.get('classname')=='infodecal'
              and 'origin' in e and 'texture' in e and not e.get('targetname')]
    if not decals or not surfaces: return
    wad = archives(mod)[0].get('decals.wad',{})
    polys = [np.array([p[:3] for p in row[-1]]) for row in surfaces]
    lo = np.array([p.min(0) for p in polys])
    hi = np.array([p.max(0) for p in polys])
    cache = {}
    for e in decals:
        name = e['texture'].lower().encode('latin1')
        if name not in wad: continue
        if name not in cache:
            path,pos,size = wad[name]
            with path.open('rb') as f:
                f.seek(pos)
                raw = f.read(size)
            w,h,start,_,_,last = struct.unpack_from('<6I',raw,16)
            palette = last+w*h//64+2
            colour = tuple(raw[palette+765:palette+768])
            pixels = raw[start:start+w*h]
            if colour == (0,0,255):
                image = Image.frombytes('P',(w,h),pixels)
                image.putpalette(raw[palette:palette+768])
                image.info['transparency'] = 255
                image = image.convert('RGBA')
            else:
                image = Image.new('RGBA',(w,h),colour)
                image.putalpha(Image.frombytes('L',(w,h),pixels))
            stem = f'decal{len(cache)}'
            image.save(out/(stem+'.png'),compress_level=1)
            cache[name] = stem,w,h
        stem,w,h = cache[name]
        origin = np.array(e['origin'].split(),float)
        # It runs on over the neighbours that lie in its plane.
        reach = max(w,h)*.75
        for index in np.flatnonzero(((origin>=lo-reach)&(origin<=hi+reach)).all(axis=1)):
            poly = polys[index]
            # All corners, for the first three may stand in one line.
            normal = np.cross(poly[1:-1]-poly[0],poly[2:]-poly[0]).sum(0)
            length = np.linalg.norm(normal)
            if not length: continue
            # The front of a face, whichever side of it the map put the mark.
            normal /= -length
            if abs(normal@(origin-poly[0]))>4: continue
            right = np.cross([0,0,1],normal) if abs(normal[2])<.99 else np.array([1.,0.,0.])
            right /= np.linalg.norm(right)
            down = np.cross(right,normal)
            uv = (poly-origin)@np.column_stack([right/w,down/h])+.5
            clipped = list(np.column_stack([poly+normal*.0625,uv]))
            for axis in (3,4):
                for edge in (0,1):
                    points,clipped = clipped,[]
                    for i,b in enumerate(points):
                        a = points[i-1]
                        if (a[axis]<edge)!=(b[axis]<edge):
                            clipped.append(a+(b-a)*((edge-a[axis])/(b[axis]-a[axis])))
                        if (b[axis]>=edge) != bool(edge): clipped.append(b)
            if len(clipped)>=3:
                batches.setdefault((stem,'white'),[]).append([(*v,.5,.5) for v in clipped])
