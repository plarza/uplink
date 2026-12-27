"""ET soldiers for both sides and the portrait heads.

uv run --with numpy --with pillow games/etactors.py OUT
OUT/files/actors/2/head{1..10}: hud head and hat in head.md3 units. 1..5 Allied, 6..10 Axis.
OUT/files/actors/2/body{1..10}: skinned soldiers. OUT/files/actors/2/hold{1..24}: the weapons in
their hands. Positions are in the bind pose (frame 666 of body.mdx). The lightmap floats carry
three bones and two weights (6, 6, 6, 7, 7 bits, first bone lowest) and a signed 10:10:10 normal.
OUT/files/et/anim.bin: skeleton, clips and script tables, see etrig.py.
"""
import lzma
from pathlib import Path
import re
from struct import unpack_from
import sys

import numpy as np
from PIL import Image

import arms
import etrig
from idactors import ET, Actor, axis, diffuse, read

ROLES = ('soldier', 'medic', 'engineer', 'fieldops', 'cvops')
OPTIONS = dict(quality=80, speed=8, max_threads=1, subsampling='4:4:4')


def head(actor, side, role):
    hud = 'models/players/hud/'
    face = 'field' if role == 'fieldops' else role
    skin = actor.skin(f'models/players/temperate/{side}/{role}/body_{role}.skin')
    tags = actor.model(hud+'head.md3', skin=actor.skin(f'{hud}{side}_{face}.skin'))
    hat = skin.get('md3_hat')
    if hat:
        custom = hat[:-4]+'_'+role+'.skin'
        actor.model(hat, skin=actor.skin(custom) if custom in actor.files else None, transform=tags['tag_mouth'])


def write(actor, path):
    path.mkdir(parents=True, exist_ok=True)
    points = np.concatenate([part for group in actor.parts.values() for part in group])
    mesh = np.full((len(points), 8), .5, '<f4')
    mesh[:, :5] = points[:, :5]
    Image.new('RGB', (1, 1), 'white').save(path/'white.avif', **OPTIONS)
    start = 0
    with (path/'materials.tsv').open('w') as table:
        for i, (shader, group) in enumerate(actor.parts.items()):
            end = start + sum(map(len, group))
            mesh.view('<u4')[start:end, 7] = i
            start = end
            stem = re.sub(r'\.(tga|jpg)$', '', shader)
            image = diffuse(actor.files, shader, actor.shaders.get(stem, ''))
            if image is None:
                raise ValueError((path, shader))
            image.save(path/f'tex{i}.avif', **OPTIONS)
            print(f'tex{i}\twhite', file=table)
    (path/'mesh.bin.lzma').write_bytes(lzma.compress(mesh.tobytes(), preset=6))


BIND = 666
# cg_players.c hangs these on the body. The hat rides the head.
TAGS = {'md3_beltr': 'tag_bright', 'md3_beltl': 'tag_bleft', 'md3_belt': 'tag_ubelt', 'md3_back': 'tag_back',
        'md3_weapon': 'tag_weapon', 'md3_weapon2': 'tag_weapon2'}


def bind(files):
    data = read(files, 'animations/human/base/body.mdx')
    _, _, _, count, start, info = unpack_from('<4sI64x4i', data)
    at = start + BIND*(52 + count*12)
    bones = []
    for i in range(count):
        parent, _, length = unpack_from('<iff', data, info + i*80 + 64)
        angles = unpack_from('<6h', data, at + 52 + i*12)
        pos = (np.array(unpack_from('<3f', data, at+40)) if parent < 0
               else bones[parent][0] + length*axis(*angles[4:])[0])
        bones.append((pos, axis(*angles[:3]).T))
    return bones


class Figure:
    """Unindexed triangles of bind-pose position, texture, bones and normal, by material."""

    def __init__(self, bones):
        self.actor = Actor('et')
        self.bones = bones
        self.tags = {}
        self.parts = {}

    def add(self, shader, xyz, uv, packed, triangles):
        a, b, c = (xyz[triangles[:, i]] for i in range(3))
        face = np.cross(c-a, b-a)
        _, same = np.unique(np.round(xyz, 2), axis=0, return_inverse=True)
        same = same.reshape(-1)
        normal = np.zeros((same.max()+1, 3))
        for i in range(3):
            np.add.at(normal, same[triangles[:, i]], face)
        normal = normal[same]
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
        q = np.rint(normal*511).astype(np.int64) & 1023
        bits = (q[:, 0] | q[:, 1] << 10 | q[:, 2] << 20).astype(np.uint32)
        rows = np.zeros((len(xyz), 7), '<u4')
        rows[:, :3] = np.ascontiguousarray(xyz, '<f4').view('<u4')
        rows[:, 3:5] = np.ascontiguousarray(uv, '<f4').view('<u4')
        rows[:, 5] = packed
        rows[:, 6] = bits
        self.parts.setdefault(shader, []).append(rows[triangles].reshape(-1, 7))

    def body(self, side, role):
        folder = f'models/players/temperate/{side}/{role}/'
        skin = self.actor.skin(folder + f'body_{role}.skin')
        data = read(self.actor.files, folder + 'body.mdm')
        surfaces, offset, tags, at = unpack_from('<4i', data, 80)
        for _ in range(surfaces):
            name = data[offset+4:offset+68].split(b'\0')[0].decode('latin1').lower()
            n, vertices, count, tri, _, _, _, end = unpack_from('<8i', data, offset+144)
            p = offset + vertices
            xyz, uv, packed = np.zeros((n, 3)), np.empty((n, 2)), np.empty(n, np.uint32)
            for i in range(n):
                uv[i] = unpack_from('<2f', data, p+12)
                weights, = unpack_from('<i', data, p+20)
                p += 24
                rows = []
                for _ in range(weights):
                    bone, w, *local = unpack_from('<if3f', data, p)
                    p += 20
                    rows.append((w, bone))
                    pos, rot = self.bones[bone]
                    xyz[i] += w*(pos + local @ rot)
                rows = sorted(rows, reverse=True)[:3]
                total = sum(w for w, _ in rows)
                b = [bone for _, bone in rows] + [0, 0]
                w = [int(round(127*w/total)) for w, _ in rows] + [0, 0]
                packed[i] = b[0] | b[1] << 6 | b[2] << 12 | w[1] << 18 | w[2] << 25
            triangles = np.frombuffer(data, '<i4', count*3, offset+tri).reshape(-1, 3)
            self.add(skin[name], xyz, uv, packed, triangles)
            offset += end
        for _ in range(tags):
            t = unpack_from('<64s9fi3f3i', data, at)
            pos, rot = self.bones[t[10]]
            self.tags[t[0].split(b'\0')[0].decode()] = (t[10], (np.array(t[11:14]) @ rot + pos,
                                                               np.reshape(t[1:10], (3, 3)) @ rot))
            at += t[-1]
        hud = 'models/players/hud/'
        face = 'field' if role == 'fieldops' else role
        bone, place = self.tags['tag_head']
        # Bone 53 is bone 6 with the head's own turn applied.
        bone = 53
        head = self.rigid(hud + 'head.md3', bone, place, self.actor.skin(f'{hud}{side}_{face}.skin'))
        for key, path in skin.items():
            if not key.startswith('md3_'):
                continue
            custom = path[:-4] + '_' + role + '.skin'
            dress = self.actor.skin(custom) if custom in self.actor.files else None
            if key == 'md3_hat':
                self.rigid(path, bone, head['tag_mouth'], dress)
            elif key in TAGS:
                self.rigid(path, *self.tags[TAGS[key]], dress)

    def rigid(self, path, bone, place, skin=None):
        mark = Actor.__new__(Actor)
        mark.files, mark.shaders = self.actor.files, self.actor.shaders
        rows = []
        mark.add = lambda shader, xyz, uv, data, start, count: rows.append(
            (shader, np.array(xyz), np.array(uv), np.frombuffer(data, '<i4', count*3, start).reshape(-1, 3)))
        tags = mark.model(path, skin=skin, transform=place)
        for shader, xyz, uv, triangles in rows:
            self.add(shader, xyz, uv, np.full(len(xyz), bone, np.uint32), triangles)
        return tags

    def write(self, path):
        path.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (1, 1), 'white').save(path/'white.avif', **OPTIONS)
        out = []
        with (path/'materials.tsv').open('w') as table:
            for i, (shader, group) in enumerate(self.parts.items()):
                rows = np.concatenate(group)
                out.append(np.column_stack((rows, np.full(len(rows), i, np.uint32))).astype('<u4'))
                stem = re.sub(r'\.(tga|jpg)$', '', shader)
                if found := arms.polished(self.actor.files, self.actor.shaders.get(stem, '')):
                    # Too small in someone else's hands to follow the eye: an even shine.
                    rgba = np.asarray(found[0], float)
                    shine = np.asarray(found[1], float).mean((0, 1))*(1-rgba[:, :, 3:]/255)
                    image = Image.fromarray((rgba[:, :, :3]+shine).clip(0, 255).astype(np.uint8), 'RGB')
                else:
                    image = diffuse(self.actor.files, shader, self.actor.shaders.get(stem, ''))
                if image is None:
                    raise ValueError((path, shader))
                image.save(path/f'tex{i}.avif', **OPTIONS)
                print(f'tex{i}\twhite', file=table)
        mesh = np.concatenate(out).tobytes()
        (path/'mesh.bin.lzma').write_bytes(lzma.compress(mesh, preset=6))
        return len(mesh)//32


def build(out):
    root = out/'files/actors/2'
    for s, side in enumerate(('allied', 'axis')):
        for r, role in enumerate(ROLES, 1):
            actor = Actor('et')
            head(actor, side, role)
            write(actor, root/f'head{s*5+r}')
    bones = bind(actor.files)
    for s, side in enumerate(('allied', 'axis')):
        for r, role in enumerate(ROLES, 1):
            soldier = Figure(bones)
            soldier.body(side, role)
            print(side, role, soldier.write(root/f'body{s*5+r}'), list(soldier.parts))
    # Allied soldiers throw the pineapple. Axis models that differ sit 64 numbers up.
    for i, weapon in [*enumerate(ET, 1), (ET.index('grenade')+65, 'grenade'), (ET.index('grenade')+1, 'pineapple')]:
        script = read(actor.files, 'weapons/'+weapon+'.weap').decode('latin1').lower()
        model = re.search(r'\bmodel\s+"([^"]+)"', script.split('thirdperson')[-1])[1]
        held = Figure(bones)
        skin = actor.skin('models/multiplayer/satchel/satchel_allied.skin') if weapon == 'satchel' else None
        held.rigid(model, *soldier.tags['tag_weapon'], skin)
        print(weapon, model, held.write(root/f'hold{i}'))
        if i in (3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 15, 16):
            # On the ground a gun lies on its side, half as large again (CG_Item).
            lying = Actor('et')
            pick = re.search(r'(?m)^\s*pickupmodel\s+"([^"]+)"', script)
            lying.model(pick[1] if pick else model, transform=(np.array([0.0, 0.0, 1.5]), 1.5*np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])))
            write(lying, root/f'item{i}')
        flash = re.search(r'(?m)^\s*flashmodel\s+"([^"]+)"', script.split('thirdperson')[-1])
        if flash and i <= 24:
            # The fire at the muzzle, 128 numbers up, on the gun's own tag.
            at = arms.tags(read(actor.files, model if model in actor.files else model[:-1]+'c')).get('tag_flash')
            origin, turn = soldier.tags['tag_weapon'][1]
            if at is not None:
                at = at[0]
                origin, turn = at[:3, 3] @ turn + origin, at[:3, :3].T @ turn
            fire = Figure(bones)
            fire.rigid(flash[1], soldier.tags['tag_weapon'][0], (origin, turn))
            fire.write(root/f'hold{i+128}')
    # Pliers in the hand and binoculars at the eyes.
    for i, weapon in ((26, 'pliers'), (27, 'binocs')):
        held = Figure(bones)
        held.rigid(f'models/multiplayer/{weapon}/{weapon}.md3', *soldier.tags['tag_weapon'])
        print(weapon, held.write(root/f'hold{i}'))
    for side, number in (('allied', 26), ('axis', 90)):
        arms.bake(out/'files', 2, number, *arms.arena(actor, 2, 'pliers', side))
    # A covert ops' smoke, and his pistol with the silencer on or going on.
    smoke = Actor('et')
    smoke.model('models/multiplayer/smokebomb/smokebomb.md3')
    write(smoke, root/'missile84')
    for i, model in ((28, 'multiplayer/smokebomb/smokebomb'), (29, 'weapons2/colt/silenced'), (93, 'weapons2/silencer/silencer')):
        held = Figure(bones)
        held.rigid(f'models/{model}.md3', *soldier.tags['tag_weapon'])
        print(model, held.write(root/f'hold{i}'))
    for side, more, pistol in (('allied', 0, 'silenced_colt'), ('axis', 64, 'silenced_luger')):
        arms.bake(out/'files', 2, 28+more, *arms.arena(actor, 2, 'smokegrenade', side))
        arms.bake(out/'files', 2, 29+more, *arms.arena(actor, 2, pistol, side))
        arms.bake(out/'files', 2, 30+more, *arms.arena(actor, 2, pistol, side, True))
        arms.bake(out/'files', 2, 31+more, *arms.arena(actor, 2, pistol, side, 'off'))
    # Whose mine it is, for its owner's eyes.
    for i, side in enumerate(('allied', 'axis')):
        marker = Actor('et')
        marker.model(f'models/multiplayer/mine_marker/{side}_marker.md3')
        for group in marker.parts.values():
            for part in group:  # what lies still points its nose at the sky
                part[:, :3] = part[:, [1, 2, 0]]
        write(marker, root/f'missile{82+i}')
    # The barrel of a mounted gun turns about its own origin, and its fire is 40 units ahead.
    level = (np.zeros(3), np.eye(3))
    for number, model, at in ((96, 'models/multiplayer/mg42/mg42.md3', 0.0), (97, 'models/weapons2/machinegun/mg42_flash.md3', 40.0)):
        gun = Figure(bones)
        gun.rigid(model, 0, (np.array([at, 0.0, 0.0]), level[1]))
        print(model, gun.write(root/f'hold{number}'))
    # Pictures of fire for whoever burns: sixteen frames, then the blue one.
    fire = Figure(bones)
    for name in [f'sprites/clnfire/spr{i:03}.tga' for i in range(16)] + ['sprites/inferno_blue.tga']:
        fire.add(name, np.zeros((3, 3)), np.zeros((3, 2)), np.zeros(3, np.uint32), np.array([[0, 1, 2]]))
    print('fire', fire.write(root/'hold98'))
    # Flags in the wind: one mesh, then every corner of every frame in 64ths of a unit,
    # then which way each of those faces. The maps scale the small ones to 0.4.
    for number, side in ((201, 'axis'), (202, 'allied'), (203, 'neutral'), (204, None)):
        path = 'models/mapobjects/cmarker/cmarker_flag.md3' if side else 'models/mapobjects/flag/flag_fg.md3'
        moves = []
        for frame in range(191):
            cloth = Actor('et')
            cloth.model(path, frame, cloth.skin(f'models/mapobjects/cmarker/{side}_cflag.skin') if side else None)
            moves.append(np.concatenate([p for group in cloth.parts.values() for p in group])[:, :3])
            if not frame:
                write(cloth, root/f'item{number}')
        moves = np.array(moves)*(.4 if side else 1)
        # The file has its own normals, as two angles in the fourth short.
        data, facing = read(actor.files, path), []
        at = unpack_from('<i', data, 100)[0]
        surfaces = unpack_from('<i', data, 84)[0]
        for _ in range(surfaces):
            _, _, _, n, count, tri, _, _, xyz, end = unpack_from('<10i', data, at+68)
            order = np.frombuffer(data, '<i4', count*3, at+tri)
            turn = np.frombuffer(data, '<u2', 191*n*4, at+xyz).reshape(191, n, 4)[:, :, 3]*(np.pi/128)
            up, round_ = np.floor(turn/(2*np.pi))*(np.pi/128), turn % (2*np.pi)
            facing.append(np.stack((np.cos(up)*np.sin(round_), np.sin(up)*np.sin(round_), np.cos(round_)), -1)[:, order])
            at += end
        facing = np.concatenate(facing, axis=1)
        motion = np.rint(moves*64).astype('<i2').tobytes() + np.rint(facing*16384).astype('<i2').tobytes()
        if number in (201, 204):  # the small ones all blow the same way
            (root/f'item{number}/motion.bin.lzma').write_bytes(lzma.compress(motion, preset=6))
        print('flag', number, len(moves[0]))
    cases = [[0.0]*3]
    for i, weapon in enumerate(ET, 1):
        cases.append(arms.muzzle(actor, out/'files', i, weapon))
        for side, number in (('allied', i), ('axis', i + 64)):
            arms.bake(out/'files', 2, number, *arms.arena(actor, 2, 'pineapple' if weapon == 'grenade' and side == 'allied' else weapon, side))
    # Where each gun throws its cases, then the two cases themselves.
    shells = []
    for shell in ('sm_shell', 'm_shell'):
        actor.parts.clear()
        actor.model(f'models/weapons2/shells/{shell}.md3')
        shells += [np.concatenate(p) for p in actor.parts.values()]
    assert [len(s) for s in shells] == [48, 48]
    (out/'files/et').mkdir(parents=True, exist_ok=True)
    (out/'files/et/cases.bin').write_bytes(np.array(cases, '<f4').tobytes() + np.concatenate(shells).astype('<f4').tobytes())
    # What windows, crates and walls fall into: ten pieces of 84 corners.
    shards = []
    for piece in [*(f'gibs/wood/wood{i}' for i in range(1, 5)), 'shards/glass2', 'shards/metal2', *(f'mapobjects/debris/brick{i}' for i in range(1, 5))]:
        actor.parts.clear()
        path = f'models/{piece}.md3'
        actor.model(path if path in actor.files else path[:-1] + 'c')
        points = np.concatenate([p for group in actor.parts.values() for p in group])[:, :5]
        assert len(points) <= 84
        shards.append(np.concatenate([points, np.repeat(points[:1], 84 - len(points), 0)]))
    (out/'files/et/shards.bin').write_bytes(np.array(shards, '<f4').tobytes())
    data, order = etrig.build(actor.files, bones, soldier.tags['tag_head'][1])
    (out/'files/et').mkdir(parents=True, exist_ok=True)
    (out/'files/et/anim.bin').write_bytes(data)
    print(len(data), len(order))


if __name__ == '__main__':
    build(Path(sys.argv[1]))
