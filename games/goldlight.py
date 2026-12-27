"""What GoldSrc lights Studio models with, per map, for actors and view models.

R_LightPoint reads the lightmap of the first world floor under an entity. The
direction comes from four more samples 16 units away. Where the sun is
visible its colour and vector replace both. All of it depends only on x, y and
the floor, so each 32 unit column stores its floors from the top down.

    u32 'UGL1', nx, ny, floors
    f32 x, y, f32 1 if the map's lightmaps hold half range, u32 0 (no fog volumes)
    f32 step, 0, 0, 0
    f32 sun direction, 0
    f32 sun colour 0..255, 0
    u32 first floor of each column (nx*ny+1)
    i16 z, i8 dx, i8 dy, u8 r, g, b, sun    per floor
"""
import re
import struct
import sys
from pathlib import Path

import numpy as np

STEP = 32


def lumps(data):
    return [data[p:p+n] for p, n in struct.iter_unpack('<ii', data[4:124])]


def read(data):
    l = lumps(data)
    v = np.frombuffer(l[3], '<f4').reshape(-1, 3)
    edges = np.frombuffer(l[12], '<u2').reshape(-1, 2)
    surf = np.frombuffer(l[13], '<i4')
    planes = np.frombuffer(l[1], np.dtype([('n', '<f4', 3), ('d', '<f4'), ('t', '<i4')]))
    infos = np.frombuffer(l[6], np.dtype([('v', '<f4', (2, 4)), ('tex', '<i4'), ('flags', '<i4')]))
    offs = np.frombuffer(l[2], '<i4', struct.unpack_from('<i', l[2])[0], 4)
    names = [bytes(l[2][o:o+16]).split(b'\0')[0].decode('latin1').lower() if o >= 0 else '' for o in offs]
    first, count = struct.unpack_from('<ii', l[14], 56)
    faces = []
    for i in range(first, first+count):
        plane, side, edge, n, info, styles, light = struct.unpack_from('<HhiHH4si', l[7], 20*i)
        s = surf[edge:edge+n]
        poly = v[np.where(s >= 0, edges[abs(s), 0], edges[abs(s), 1])]
        normal = planes[plane]['n']*(-1 if side else 1)
        faces.append((poly, normal, infos[info]['v'], names[infos[info]['tex']], styles, light))
    return faces, l[8], bytes(l[0]).decode('latin1')


def sun(text):
    for block in re.findall(r'\{((?:[^{}"]|"[^"]*")*)\}', text):
        e = dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
        if e.get('classname') != 'light_environment':
            continue
        angles = [float(a) for a in e.get('angles', '0 0 0').split()]
        yaw = float(e.get('angle', 0))
        yaw = angles[1] if yaw == 0 else yaw
        pitch = float(e['pitch']) if float(e.get('pitch', 0)) else angles[0]
        if yaw == -1:
            pitch = -90
        # The engine negates a light's pitch before it takes the forward vector.
        p, y = np.radians([pitch, yaw])
        c = [float(x) for x in e.get('_light', '0').split()]
        c = c*3 if len(c) == 1 else c
        colour = np.array(c[:3])*(c[3]/255 if len(c) == 4 else 1)
        colour = (np.clip(colour, 0, None)/114)**.6*264
        return np.array([np.cos(p)*np.cos(y), np.cos(p)*np.sin(y), np.sin(p)]), np.trunc(colour)
    return np.array([0, 0, -1.]), np.zeros(3)


class Floors:
    def __init__(self, faces, light):
        self.items = []
        for poly, normal, axes, name, styles, offset in faces:
            if normal[2] <= .01 or offset < 0 or name in ('sky', 'aaatrigger') or name.startswith('!'):
                continue
            st = poly @ axes[:, :3].T+axes[:, 3]
            low = np.floor(st.min(0)/16).astype(int)
            w, h = np.ceil(st.max(0)/16).astype(int)-low+1
            map_ = np.frombuffer(light, 'u1', w*h*3, offset).reshape(h, w, 3) if styles[0] == 0 \
                else np.zeros((h, w, 3), 'u1')
            self.items.append((poly, normal, axes, low, map_))

    def sample(self, x, y):
        """All floors at each point, as (point index, z, rgb) rows."""
        rows = []
        order = np.argsort(x, kind='stable')
        sx = x[order]
        for poly, normal, axes, low, map_ in self.items:
            lo, hi = poly.min(0), poly.max(0)
            near = order[np.searchsorted(sx, lo[0]):np.searchsorted(sx, hi[0], 'right')]
            near = near[(y[near] >= lo[1]) & (y[near] <= hi[1])]
            if not len(near):
                continue
            p = np.stack([x[near], y[near]], 1)
            nxt = np.roll(poly, -1, 0)
            e = (nxt-poly)[:, :2]
            side = e[:, 0]*(p[:, None, 1]-poly[:, 1])-e[:, 1]*(p[:, None, 0]-poly[:, 0])
            inside = (side <= .01).all(1) | (side >= -.01).all(1)
            near, p = near[inside], p[inside]
            if not len(near):
                continue
            z = poly[0, 2]-((p-poly[0, :2]) @ normal[:2])/normal[2]
            st = np.column_stack((p, z)) @ axes[:, :3].T+axes[:, 3]
            luxel = np.clip((st/16).astype(int)-low, 0, np.array(map_.shape[1::-1])-1)
            rows.append(np.column_stack((near, z, map_[luxel[:, 1], luxel[:, 0]])))
        rows = np.concatenate(rows) if rows else np.zeros((0, 5))
        return rows[np.lexsort((-rows[:, 1], rows[:, 0]))]


def under(rows, index, z):
    """Light on the first floor at or below z in the given columns."""
    key = rows[:, 0]*65536+32768-rows[:, 1]
    at = np.searchsorted(key, index*65536+32768-z-.1)
    ok = at < len(rows)
    ok[ok] = rows[at[ok], 0] == index[ok]
    out = np.zeros((len(index), 3))
    out[ok] = rows[at[ok], 2:]
    return out


def sky(faces, origins, direction):
    from embreex import rtcore_scene
    from embreex.mesh_construction import TriangleMesh
    tris, is_sky = [], []
    for poly, _, _, name, _, _ in faces:
        for i in range(2, len(poly)):
            tris.append(poly[[0, i-1, i]])
            is_sky.append(name == 'sky')
    scene = rtcore_scene.EmbreeScene()
    TriangleMesh(scene, np.array(tris, 'f4'))
    hit = scene.run(origins.astype('f4'), np.broadcast_to(-direction, origins.shape).astype('f4').copy())
    return (hit >= 0) & np.array(is_sky)[hit]


def encode(data, half=True):
    faces, light, text = read(memoryview(data))
    vector, colour = sun(text)
    floors = Floors(faces, light)
    points = np.concatenate([f[0] for f in floors.items])
    low = np.floor(points.min(0)[:2]/STEP)*STEP
    nx, ny = (np.ceil((points.max(0)[:2]-low)/STEP)+1).astype(int)
    x = low[0]+STEP*(np.arange(nx*ny) % nx)
    y = low[1]+STEP*(np.arange(nx*ny)//nx)
    rows = floors.sample(x, y)
    index = rows[:, 0].astype(int)
    # Quarter samples in the engine's order, brightness over 768.
    grad = []
    for dx, dy in ((16, 16), (-16, 16), (-16, -16), (16, -16)):
        around = floors.sample(x+dx, y+dy)
        grad.append(under(around, index, rows[:, 1]+36).sum(1)/768)
    gx = grad[0]-grad[1]-grad[2]+grad[3]
    gy = grad[0]+grad[1]-grad[2]-grad[3]
    length = np.sqrt(gx*gx+gy*gy+1)
    lit = np.zeros(len(rows), bool)
    if colour.any():
        lit = sky(faces, np.column_stack((x[index], y[index], rows[:, 1]+36)), vector)
    out = np.zeros(len(rows), np.dtype([('z', '<i2'), ('d', 'i1', 2), ('c', 'u1', 3), ('s', 'u1')]))
    out['z'] = np.floor(rows[:, 1])
    out['d'] = np.rint(np.column_stack((gx/length, gy/length))*127)
    out['c'] = rows[:, 2:]
    out['s'] = lit*255
    start = np.searchsorted(index, np.arange(nx*ny+1)).astype('<u4')
    return (struct.pack('<4s3I3fI', b'UGL1', nx, ny, len(rows), *low, float(half), 0)
            + struct.pack('<4f4f4f', STEP, 0, 0, 0, *vector, 0, *colour, 0)
            + start.tobytes()+out.tobytes())


def main(out):
    """OUT/<map id>/lighting.lzma for every GoldSrc map in maps.tsv."""
    import lzma
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(2) as pool:
        for name, size, packed in pool.map(one, [(out, *r) for r in maps()]):
            print(name, size, packed, flush=True)


def maps():
    from goldworld import MODS, ROOT
    for line in (Path(__file__).parent/'maps.tsv').read_text().splitlines():
        f = line.split('\t')
        if len(f) >= 3 and f[1] in MODS:
            mod = ROOT/MODS[f[1]]
            path = mod/'maps'/(f[2]+'.bsp')
            if not path.is_file():
                path = ROOT/'retail/cs16/client-v25/cstrike/maps'/(f[2]+'.bsp')
            yield f[0], path


def one(job):
    import compact
    out, ident, path = job
    raw = encode(Path(path).read_bytes())
    folder = Path(out)/ident
    folder.mkdir(parents=True, exist_ok=True)
    packed = compact.encode(raw)
    (folder/'lighting.lzma').write_bytes(packed)
    return f'{ident} {Path(path).stem}', len(raw), len(packed)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
