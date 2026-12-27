"""Map lighting independent of material and vertex order, for actors and fog."""
import lzma
import re
import struct
import numpy as np


def encode(lumps,world,scripts):
    step = np.array(world.get("gridsize","64 64 128").split(),float)
    low,high = np.frombuffer(lumps[7],"<f4",6).reshape(2,3)
    start = np.ceil(low/step)
    dims = (np.floor(high/step)-start+1).astype(int)
    grid = bytes(lumps[15])
    if dims.prod()*8 != len(grid):
        dims[:] = 0
        grid = b''
    planes = np.frombuffer(lumps[2],'<f4').reshape(-1,4)
    sides = np.frombuffer(lumps[9],'<i4').reshape(-1,2)[:,0]
    brushes = np.frombuffer(lumps[8],'<i4').reshape(-1,3)
    fog = []
    for key,brush,_ in struct.iter_unpack('<64sii',lumps[12]):
        shader = scripts.get(key.split(b'\0')[0].decode('latin1').lower(),'')
        values = re.search(r'fogparms\s+\(([^)]+)\)\s*([\d.]+)',shader)
        if not values:
            continue
        colour = [float(c) for c in values[1].split()]
        depth = max(1,float(values[2]))
        lo,hi = [-1e6]*3,[1e6]*3
        if brush >= 0:
            first,n,_ = brushes[brush]
            for p in planes[sides[first:first+n]]:
                axis = np.argmax(abs(p[:3]))
                if p[axis] == 1: hi[axis] = p[3]
                if p[axis] == -1: lo[axis] = -p[3]
        fog.append(struct.pack('<12f',*lo,0,*hi,0,*colour,depth))
    header = struct.pack('<4s3I3fI3fI',b'ULG1',*dims,*(start*step),len(fog),*step,0)
    return lzma.compress(header+b''.join(fog)+grid,preset=0)
