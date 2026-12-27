"""Stand the studio models a GoldSrc map places (trees, lamps, bones) in its mesh."""
import struct

import numpy as np
from PIL import Image

import worldstages

PLACED = ('cycler', 'cycler_sprite', 'item_generic', 'env_model')
RAMP = 64
# Models that move, and the actor each is drawn with: actors/1/itemN.
MOVING = {'chick': 64, 'orange': 65}


def motion(path):
    """Every bone's matrix in every frame of the first sequence, and its rate."""
    import goldmotion

    data = path.read_bytes()
    header = struct.unpack_from('<18i', data, 140)
    goldmotion.FRAMES = struct.unpack_from('<i', data, header[7]+56)[0]
    pose = goldmotion.skeleton(data, header, *goldmotion.sequence(data, header, header[7], False))[0:]
    return header[0], pose[:, :, :3, :].astype('<f4'), struct.unpack_from('<f', data, header[7]+32)[0]


def moving(props, out):
    """props.bin: the kinds that move, where each stands, then their frames."""
    kinds, rows, frames = {}, [], []
    for e, path in props:
        if path not in kinds:
            kinds[path] = len(kinds)
            frames.append((MOVING[path.stem.lower()], *motion(path)))
        origin = [float(v) for v in e['origin'].split()]
        yaw = float(e['angles'].split()[1]) if 'angles' in e else float(e.get('angle', 0))
        # The wire holds a rate in eight signed bits, sixteen to one.
        rows.append(struct.pack('<I5f', kinds[path], *origin, yaw, min(float(e.get('framerate', 1)) or 1, 127/16)))
    at, table = 12+20*len(frames)+24*len(rows), b''
    for actor, bones, pose, fps in frames:
        table += struct.pack('<4If', actor, bones, len(pose), at, fps)
        at += pose.nbytes
    (out/'props.bin').write_bytes(struct.pack('<4s2I', b'CSP1', len(frames), len(rows))+table+b''.join(rows)
                                  +b''.join(p.tobytes() for _, _, p, _ in frames))


def floor_light(data, x, y, z):
    """The client's floor_light: ambient, direct and the way to the light."""
    nx, ny = struct.unpack_from('<2I', data, 4)
    fx, fy = struct.unpack_from('<2f', data, 16)
    step, = struct.unpack_from('<f', data, 32)
    cx = int(np.clip((x-fx)/step+.5, 0, nx-1))
    cy = int(np.clip((y-fy)/step+.5, 0, ny-1))
    rows = 80+4*(nx*ny+1)
    for dx, dy in ((0,0),(1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,-1),(1,-1),(-1,1)):
        if not (0 <= cx+dx < nx and 0 <= cy+dy < ny):
            continue
        for i in range(*struct.unpack_from('<2I', data, 80+4*((cy+dy)*nx+cx+dx))):
            height, sx, sy, r, g, b, sun = struct.unpack_from('<h2b4B', data, rows+8*i)
            if height > z+1:
                continue
            colour = np.array([r, g, b])/255
            to = np.array([-sx/127, -sy/127, 0])
            to[2] = max(0, 1-to @ to)**.5
            if sun:
                colour = np.array(struct.unpack_from('<3f', data, 64))/255
                to = -np.array(struct.unpack_from('<3f', data, 48))
            total = min(1, colour.max())
            if total <= 0:
                return np.zeros(3), np.zeros(3), to
            rest = min(.1*total, .5)
            hue = colour/colour.max()
            return hue*rest, hue*min(.9*total, 1-rest), to/np.linalg.norm(to)
    return np.ones(3), np.zeros(3), np.array([0, 0, 1.])


def pages(path):
    """Where a model's textures are: itself, or the file beside it."""
    data = path.read_bytes()
    if not struct.unpack_from('<i', data, 180)[0]:
        beside = path.with_name(path.stem+'T.mdl')
        data = (beside if beside.exists() else path.with_name(path.stem+'t.mdl')).read_bytes()
    return data, struct.unpack_from('<i', data, 184)[0], struct.unpack_from('<i', data, 200)[0]


def model(path):
    """Posed triangles of the first frame: (texture, flags, position, uv, normal)."""
    from goldactors import pose, triangles

    data = path.read_bytes()
    header = struct.unpack_from('<18i', data, 140)
    skins, first, table = pages(path)
    matrices = pose(data, header, False)
    images, groups = {}, []
    for part in range(header[16]):
        body, = struct.unpack_from('<i', data, header[17]+76*part+72)
        meshes, start, n, bones, points, m, turns, normals = struct.unpack_from('<8i', data, body+72)
        if not meshes:
            continue
        own = np.frombuffer(data, 'u1', n, bones)
        xyz = np.frombuffer(data, '<f4', 3*n, points).reshape(n, 3)
        xyz = np.einsum('nij,nj->ni', matrices[own, :3, :3], xyz)+matrices[own, :3, 3]
        way = np.frombuffer(data, '<f4', 3*m, normals).reshape(m, 3)
        way = np.einsum('nij,nj->ni', matrices[np.frombuffer(data, 'u1', m, turns), :3, :3], way)
        for mesh in range(meshes):
            offset, ref = struct.unpack_from('<ii', data, start+20*mesh+4)
            skin, = struct.unpack_from('<H', skins, table+ref*2)
            flags, w, h, pixels = struct.unpack_from('<4i', skins, first+80*skin+64)
            if skin not in images:
                end = pixels+w*h
                image = Image.frombytes('P', (w, h), skins[pixels:end])
                image.putpalette(skins[end:end+768])
                if flags & 64:
                    image.info['transparency'] = 255
                images[skin] = image.convert('RGBA')
            corners = np.asarray(list(triangles(data, offset))).reshape(-1, 4)
            if len(corners):
                groups.append((skin, flags, xyz[corners[:, 0]], corners[:, 2:]/[w, h], way[corners[:, 1]]))
    return images, groups


def place(mod, entities, out, batches, programs, aliases, light):
    from goldworld import rotation

    paths = {}
    for folder in (mod.parent/'valve', mod):
        for path in (folder/'models').rglob('*.mdl'):
            paths[path.relative_to(folder).as_posix().lower()] = path
    props = [e for e in entities if e.get('classname') in PLACED and 'origin' in e
             and e.get('model', '').lower().endswith('.mdl')]
    props = [(e, paths.get(e['model'].lower().lstrip('/'))) for e in props]
    props = [(e, path) for e, path in props if path]
    lively = [(e, path) for e, path in props if path.stem.lower() in MOVING and int(e.get('rendermode', 0)) in (0, 4)]
    if lively:
        moving(lively, out)
        props = [p for p in props if p not in lively]
    if not props:
        return
    cache, ramp = {}, np.zeros((4*len(props), RAMP, 3))
    for row, (e, path) in enumerate(props):
        if path not in cache:
            images, groups = model(path)
            for skin, image in images.items():
                image.save(out/f'prop{len(cache)}_{skin}.png', compress_level=1)
            cache[path] = len(cache), groups
        index, groups = cache[path]
        origin = np.array([float(v) for v in e['origin'].split()])
        turn = [float(v) for v in e['angles'].split()] if 'angles' in e else [0, float(e.get('angle', 0)), 0]
        spin = rotation(*turn)
        axes = np.array([spin(*v) for v in np.eye(3)])
        ambient, direct, to = floor_light(light, *origin)
        facing = np.linspace(-1, 1, RAMP)[:, None]
        # Studio light is absolute. The world shader stops at one and a half
        # times white and doubles what the texture holds.
        shade = np.clip(ambient+direct*(1-np.maximum(0, (.5-facing)/1.5)), 0, 1)
        full = np.maximum(shade.max(1, keepdims=True), 1e-6)
        # A model takes the light's colour after the gamma, a wall under it.
        ramp[4*row:4*row+4] = full*(shade/full)**(1/.651)/(2*.656)
        mode = int(e.get('rendermode', 0))
        alpha = float(e.get('renderamt', 255))/255 if mode in (1, 2, 3, 5) else 1
        for skin, flags, xyz, uv, way in groups:
            stem = f'prop{index}_{skin}'
            blend = 4 if flags & 32 or mode in (3, 5) else 2 if mode in (1, 2) else 0
            if blend:
                name = f'{stem}_{mode}_{alpha:g}'
                programs[name], aliases[name] = worldstages.surface(stem, blend=blend, alpha=alpha), stem
                stem = name
            at = xyz @ axes+origin
            across = (np.clip((way @ axes) @ to, -1, 1)*.5+.5)*(RAMP-1)/RAMP+.5/RAMP
            down = (4*row+2)/len(ramp)
            corners = np.column_stack((at, uv, across, np.full(len(at), down)))
            batches.setdefault((stem, 'lm0'), []).extend(
                [tuple(map(float, c)) for c in corners[i:i+3]] for i in range(0, len(corners), 3))
    Image.fromarray(np.round(ramp*255).astype('u1')).save(out/'lm0.png', compress_level=1)
