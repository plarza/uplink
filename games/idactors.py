"""Bake retail id Tech 3 actors: players of Quake III and the weapons in their hands and ET's."""
from collections import defaultdict
import lzma
import re
from struct import unpack_from

import numpy as np
from PIL import Image

from idworld import archives, canonical, diffuse, read

Q3 = "gauntlet machinegun shotgun grenadel rocketl lightning railgun plasma bfg".split()
ET = ("knife luger mp40 thompson panzerfaust mg42 flamethrower mortar grenade "
      "k43 fg42 sten m1_garand_s colt kar98 m1_garand dynamite landmine satchel "
      "syringe medpack ammopack smokemarker gpg40").split()


def name(raw):
    return canonical(raw.partition(b'\0')[0].decode('latin1'))


def axis(pitch, yaw, roll=0):
    angles = np.array([pitch, yaw, roll]) * (np.pi / 32768)
    sp, sy, sr = np.sin(angles)
    cp, cy, cr = np.cos(angles)
    return np.array([[cp*cy, cp*sy, -sp],
                     [sr*sp*cy-cr*sy, sr*sp*sy+cr*cy, sr*cp],
                     [cr*sp*cy+sr*sy, cr*sp*sy-sr*cy, cr*cp]])


class Actor:
    def __init__(self, game):
        self.files, self.shaders = archives(game, False)
        self.parts = defaultdict(list)

    def skin(self, path):
        lines = read(self.files, path).decode('latin1').splitlines()
        return {canonical(k.strip()): canonical(v.strip()) for line in lines
                if ',' in line for k, v in [line.split(',', 1)]}

    def add(self, shader, xyz, uv, data, start, count):
        triangles = np.frombuffer(data, '<i4', count*3, start)
        self.parts[shader].append(np.column_stack((xyz, uv))[triangles])

    def model(self, path, frame=0, skin=None, transform=None):
        """MD3 or MDC. Retail MDC weapon frame zero is always a base frame."""
        if path not in self.files:
            path = path[:-1] + 'c'
        data = read(self.files, path)
        mdc = data[:4] == b'IDPC'
        assert data[:4] == b'IDP3' or (mdc and frame == 0)
        frames, nt, ns = unpack_from('<3i', data, 76)
        assert frame < frames
        offset = unpack_from('<i', data, 104 if mdc else 100)[0]
        origin, rot = transform if transform is not None else (np.zeros(3), np.eye(3))
        tags = {}
        if not mdc:
            tag_start = unpack_from('<i', data, 96)[0]
            for i in range(nt):
                t = unpack_from('<64s12f', data, tag_start+(frame*nt+i)*112)
                tags[name(t[0])] = (t[1:4] @ rot + origin, np.reshape(t[4:], (3,3)) @ rot)
        for _ in range(ns):
            surface = name(data[offset+4:offset+68])
            if mdc:
                _, _, _, _, n, count, tri, sh, st, xyz, _, base, _, end = unpack_from('<14i', data, offset+68)
                assert unpack_from('<h', data, offset+base)[0] == 0
            else:
                _, _, _, n, count, tri, sh, st, xyz, end = unpack_from('<10i', data, offset+68)
            shader = (skin or {}).get(surface, name(data[offset+sh:offset+sh+64]))
            uv = np.frombuffer(data, '<f4', n*2, offset+st).reshape(n, 2)
            points = np.frombuffer(data, '<i2', n*4, offset+xyz+frame*n*8).reshape(n, 4)
            self.add(shader, points[:, :3]/64 @ rot + origin, uv, data, offset+tri, count)
            offset += end
        return tags

    def weapon(self, game, weapon):
        if game == 'q3':
            path = f'models/weapons2/{weapon}/{weapon}.md3'
        else:
            script = read(self.files, 'weapons/'+weapon+'.weap').decode('latin1').lower()
            third = script.split('thirdperson')[-1]
            path = re.search(r'\bmodel\s+"([^"]+)"', third)[1]
            # Pickup meshes are authored along +X, unlike the carried variants.
            path = {
                'mg42': 'models/multiplayer/mg42/mg42_pickup.md3',
                'mortar': 'models/multiplayer/mortar/mortar_pickup.md3',
                'panzerfaust': 'models/weapons2/panzerfaust/pf.mdc',
                'k43': 'models/multiplayer/kar98/kar98_scope_pickup.md3',
                'm1_garand_s': 'models/multiplayer/m1_garand/m1_garand_scope_pickup.md3',
                'gpg40': 'models/multiplayer/kar98/kar98_gren_pickup.md3',
            }.get(weapon, path)
        skin = self.skin('models/multiplayer/satchel/satchel_allied.skin') if weapon == 'satchel' else None
        vertical = {'knife', 'grenade', 'dynamite', 'satchel', 'medpack', 'ammopack', 'smokemarker'}
        transform = (np.zeros(3), axis(16384, 0)) if weapon in vertical else None
        tags = self.model(path, skin=skin, transform=transform)
        barrel = path[:-4] + '_barrel.md3'
        if weapon == 'fg42':
            barrel = barrel[:-1] + 'c'
        if barrel in self.files and 'tag_barrel' in tags:
            self.model(barrel, transform=tags['tag_barrel'])

    def write(self, path):
        """A player is 56 units tall, a gun 24 long."""
        path.mkdir(parents=True, exist_ok=True)
        points = np.concatenate([part for group in self.parts.values() for part in group])
        xyz = points[:, :3]
        low, high = xyz.min(0), xyz.max(0)
        player = path.name.startswith('player')
        dim = 2 if player else 0
        center = (low + high)/2
        center[dim] = low[dim]
        scale = (56 if player else 24)/(high-low)[dim]
        mesh = np.full((len(points), 8), .5, '<f4')
        mesh[:, :3] = (xyz-center)*scale
        mesh[:, 3:5] = points[:, 3:]
        options = dict(quality=80, speed=8, max_threads=1, subsampling='4:4:4')
        Image.new('RGB', (1,1), 'white').save(path/'white.avif', **options)
        start = 0
        with (path/'materials.tsv').open('w') as table:
            for i, (shader, group) in enumerate(self.parts.items()):
                end = start + sum(map(len, group))
                mesh.view('<u4')[start:end, 7] = i
                start = end
                image = diffuse(self.files, shader, self.shaders.get(re.sub(r'\.(tga|jpg)$', '', shader), ''))
                if image is None:
                    raise ValueError((path, shader))
                image.save(path/f'tex{i}.avif', **options)
                print(f'tex{i}\twhite', file=table)
        with lzma.open(path/'mesh.bin.lzma', 'wb', preset=0) as stream:
            stream.write(mesh.tobytes())


def guns(root):
    for game, number, arsenal in [('q3',0,Q3), ('et',2,ET)]:
        for i, weapon in enumerate(arsenal, 1):
            gun = Actor(game)
            gun.weapon(game, weapon)
            gun.write(root/str(number)/f'gun{i}')
