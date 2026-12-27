"""Bake supplied first-person rigs. Pass the destination Games directory."""
import hashlib
from io import BytesIO
import re
from pathlib import Path
from struct import pack, unpack_from
import sys

import numpy as np
from PIL import Image

import compact
import goldmotion
from goldactors import ROOT, triangles
from idworld import picture, texture
from idactors import Actor, Q3, ET, axis, diffuse, name, read

TFC = """tfc_crowbar tfc_12gauge tfc_shotgun tfc_nailgun tfc_supernailgun
tfc_rpg tfgl tfgl tfac tfc_sniper tfc_sniper flame tfc_rpg tfc_pistol
tfc_knife tfc_railgun tfc_spanner tfc_medkit""".split()


def bake(root, game, number, groups, clips):
    folder = root / 'actors' / str(game) / f'arm{number}'
    folder.mkdir(parents=True, exist_ok=True)

    def texture(image):
        rgba = image.convert('RGBA')
        key = hashlib.sha256(pack('<II', *rgba.size) + rgba.tobytes()).hexdigest()
        path = folder.parent / 'arms' / (key + '.avif')
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            rgba.save(path, quality=96, subsampling='4:4:4', speed=8, max_threads=1)
        return '../arms/' + key

    white = texture(Image.new('RGB', (1, 1), 'white'))
    mesh, table = [], []
    for image, vertices, *metal in groups:
        v = np.full((len(vertices), 8), .5, '<f4')
        v[:, :vertices.shape[1]] = vertices
        if metal:
            v[:, 6] = 1.5
        v.view('<u4')[:, 7] = len(table)
        mesh.append(v)
        table.append(f'{texture(image)}\t{texture(metal[0]) if metal else white}\n')
    mesh = np.concatenate(mesh)
    # Four (start, count, fps, stride) descriptors, then affine 3x4 half
    # matrices in frame-major order. Mesh.s is a rigid attachment index.
    header, frames = bytearray(), bytearray()
    for matrices, fps in clips:
        n, stride = matrices.shape[:2]
        assert mesh[:, 5].max() < stride and n and 0 < fps <= 256
        header.extend(pack('<IIfI', len(frames)//24, n, fps, stride))
        frames.extend(matrices[:, :, :3, :].astype('<f2').tobytes())
    (folder/'materials.tsv').write_text(''.join(table))
    (folder/'mesh.bin.lzma').write_bytes(compact.encode(mesh.tobytes()))
    (folder/'rig.lzma').write_bytes(compact.encode(header + frames))


NORMALS = {}


def fortress(number, weapon):
    data = (ROOT / f'tfc/tfc/models/v_{weapon}.mdl').read_bytes()
    h = unpack_from('<18i', data, 140)
    groups, exact = {}, {}
    for part in range(h[16]):
        model, = unpack_from('<i', data, h[17]+76*part+72)
        count, table, n, indices, vertices = unpack_from('<5i', data, model+72)
        bones = np.frombuffer(data, 'u1', n, indices)
        xyz = np.frombuffer(data, '<f4', n*3, vertices).reshape(-1, 3)
        normals, _, normal_at = unpack_from('<3i', data, model+92)
        normal = np.frombuffer(data, '<f4', normals*3, normal_at).reshape(-1, 3)
        for i in range(count):
            stream, ref = unpack_from('<ii', data, table+20*i+4)
            skin, = unpack_from('<H', data, h[15]+ref*2)
            flags, w, height, tex = unpack_from('<4i', data, h[11]+80*skin+64)
            end = tex + w*height
            image = Image.frombytes('P', (w, height), data[tex:end])
            image.putpalette(data[end:end+768])
            if data[h[11]+80*skin:][:7].lower() == b'dm_base':
                # Your own sleeve is blue, as everything of yours is.
                import tfcactors
                image = tfcactors.remap(image, 0x99, 0x90)
            if flags & 64:
                image.info['transparency'] = 255
            corners = np.asarray(list(triangles(data, stream))).reshape(-1, 4)
            idx = corners[:, 0]
            if len(idx):
                uv = corners[:, 2:]/[w, height]
                marker = np.full(len(idx), .5)
                if flags & 2:
                    # Chrome texcoords follow the skin's transformed Studio normals.
                    normals = normal[corners[:, 1]]
                    uv = normals[:, :2]
                    marker = normals[:, 2]+4
                groups.setdefault(skin, (image, []))[1].append(
                    np.column_stack((xyz[idx], uv, bones[idx], marker)))
                exact.setdefault(skin, []).append(normal[corners[:, 1]])
    seqs = {}
    for i in range(h[6]):
        s = h[7] + 176*i
        seqs[data[s:s+32].partition(b'\0')[0].decode().lower()] = s
    labels = {
        7: 'gidle gfire greload2 gdraw', 8: 'pidle pfire preload2 pdraw',
        11: 'autoidle autofire autoidle autodraw',
    }.get(number)
    if labels:
        names = labels.split()
    else:
        names = [next((k for k in options.split() if k in seqs), next(iter(seqs)))
                 for options in ('idle idle1 sm_idle', 'shoot fire fire1 attack1 slash shortuse',
                                 'reload rel_cycle', 'draw draw1 deploy')]
    clips = []
    for label in names:
        s = seqs[label]
        fps, = unpack_from('<f', data, s+32)
        goldmotion.FRAMES, = unpack_from('<i', data, s+56)
        clips.append((goldmotion.skeleton(data, h, *goldmotion.sequence(data, h, s, False)), fps))
    # The model's own normals, four signed bytes a corner in mesh order.
    n = np.concatenate([np.concatenate(exact[k]) for k in groups])
    n = np.column_stack((n/np.maximum(np.linalg.norm(n, axis=1), 1e-6)[:, None], np.zeros(len(n))))
    NORMALS[number] = np.rint(n*127).astype('i1').tobytes()
    return [(img, np.concatenate(parts)) for img, parts in groups.values()], clips


def tags(data):
    frames, count = unpack_from('<ii', data, 76)
    offset, values = unpack_from('<ii', data, 96)
    result = {}
    for i in range(count):
        m = np.zeros((frames, 3, 4))
        if data[:4] == b'IDPC':
            key = name(data[offset+i*64:][:64])
            for f in range(frames):
                t = unpack_from('<6h', data, values+(f*count+i)*12)
                m[f, :, 3] = np.array(t[:3])/64
                # MDC stores one revolution in 32700 units.
                m[f, :, :3] = axis(*(np.array(t[3:])*65536/32700)).T
        else:
            for f in range(frames):
                t = unpack_from('<64s12f', data, offset+(f*count+i)*112)
                key = name(t[0])
                m[f, :, 3] = t[1:4]
                m[f, :, :3] = np.reshape(t[4:], (3, 3)).T
        result[key] = m
    return result


def polished(files, shader):
    """ET's metal: a reflection, then paint whose alpha says how much of it to
    hide. Paint blended by its own alpha is multiplied by it here first."""
    stages = re.findall(r'\{([^{}]*)\}', shader)
    if len(stages) != 2 or 'tcgen environment' not in ' '.join(stages[0].split()):
        return None
    names = [re.search(r'\bmap\s+(\S+)', s) for s in stages]
    blend = re.search(r'blendfunc\s+(blend|gl_one\s+gl_one_minus_src_alpha)', stages[1])
    if not blend or not all(names):
        return None
    metal, paint = (picture(files, texture(files, n[1])) for n in names)
    rgba = np.asarray(paint, float).copy()
    if blend[1] == 'blend':
        rgba[:, :, :3] *= rgba[:, :, 3:]/255
    # Textures are stored multiplied by alpha, and nothing survives that at zero.
    rgba[:, :, 3] = np.maximum(rgba[:, :, 3], 32)
    paint = Image.fromarray(rgba.round().astype(np.uint8), 'RGBA')
    return paint, metal.convert('RGB')


def arena(actor, game, weapon, side="allied", twist=False):
    files = actor.files
    if game == 0:
        stem = f'models/weapons2/{weapon}/{weapon}'
        hand = stem+'_hand.md3'
        links = [('tag_weapon', stem+'.md3', None)]
        if stem+'_barrel.md3' in files:
            links.append(('tag_barrel', stem+'_barrel.md3', None))
        anim = [(0, 1, 16), (1, 6, 24), (0, 1, 16), (10, 5, 20)]
    else:
        script = re.sub('//[^\n]*', '', read(files, 'weapons/'+weapon+'.weap').decode('latin1').lower())
        cfg, hand = re.findall(r'(?:weaponconfig|handsmodel)\s+"([^"]+)"', script)
        first = script.split('firstperson')[1].split('thirdperson')[0]
        links = []
        for section in re.split(r'\bpart\s+\d+', first):
            model = re.search(r'\bmodel\s+"([^"]+)"', section)
            if not model:
                continue
            tag = re.search(r'\btag\s+"([^"]+)"', section)
            skin = re.search(r'\b' + side + r'skin\s+"([^"]+)"', section)
            links.append((tag[1] if tag else 'tag_weapon', model[1], skin[1] if skin else None))
        if weapon in ('k43', 'm1_garand_s'):
            links.append(('tag_scope', re.search(r'modmodel\s+0\s+"([^"]+)"', script)[1], None))
        config = read(files, cfg).decode('latin1')
        rows = re.findall(r'(?m)^\s*(\d+)\s+(\d+)\s+(\d+)', config)
        slots = (1, 3, 8, 10) if weapon == 'gpg40' else (0, 2, 7, 10 if twist == 'off' else 11 if twist else 6)
        anim = [tuple(map(int, rows[i])) for i in slots]
    poses = tags(read(files, hand))
    groups, matrices = [], []
    for joint, model, skin in links:
        if weapon in ("kar98", "k43") and joint in ("tag_barrel2", "tag_barrel5", "tag_barrel6"):
            continue
        if model not in files:
            model = model[:-1] + ('3' if model.endswith('c') else 'c')
        actor.parts.clear()
        actor.model(model, skin=actor.skin(skin) if skin else None)
        for shader, parts in actor.parts.items():
            shader = shader.lstrip("/")
            stages = actor.shaders.get(re.sub(r'\.(tga|jpg)$', '', shader), '')
            metal = ()
            if game == 2 and (found := polished(files, stages)):
                image, *metal = found
            else:
                if game == 2:
                    stages = re.sub(r'\{[^{}]*tcgen\s+environment[^{}]*\}', '', stages)
                image = diffuse(files, shader, stages)
                if game == 2 and image is not None:
                    image = image.convert('RGB')
            if image is None:
                raise ValueError((weapon, shader))
            v = np.concatenate(parts)
            groups.append((image, np.column_stack((v, np.full(len(v), len(matrices)))), *metal))
        if joint == 'tag_weapon':
            receiver = model
        if joint == 'tag_scope':
            # The animated hand's tag_scope is parked below the camera.
            # The scope is rigidly mounted on the receiver's own socket.
            sockets = tags(read(files, receiver))
            socket = sockets['tag_scope2' if 'tag_scope2' in sockets else 'tag_scope'][0]
            matrices.append(poses['tag_weapon'] @ np.vstack((socket, [0, 0, 0, 1])))
        elif joint not in poses:  # the silenced Colt's hand lacks one its gun has
            socket = tags(read(files, receiver))[joint][0]
            matrices.append(poses['tag_weapon'] @ np.vstack((socket, [0, 0, 0, 1])))
        else:
            matrices.append(poses[joint])
    all_frames = np.stack(matrices, axis=1)
    clips = []
    for start, count, fps in anim:
        clip = all_frames[start:start+count]
        clips.append((clip, fps) if len(clip) and fps else (all_frames[:1], 16))
    return groups, clips


def muzzle(actor, root, number, weapon):
    """ET's fire at the muzzle, 128 numbers up, and where the case comes out."""
    script = re.sub('//[^\n]*', '', read(actor.files, 'weapons/'+weapon+'.weap').decode('latin1').lower())
    hand = re.search(r'handsmodel\s+"([^"]+)"', script)
    model = re.search(r'flashmodel\s+"([^"]+)"', script.split('firstperson')[1].split('thirdperson')[0])
    poses = tags(read(actor.files, hand[1])) if hand else {}
    config = read(actor.files, re.search(r'weaponconfig\s+"([^"]+)"', script)[1]).decode('latin1')
    fire = int(re.findall(r'(?m)^\s*(\d+)\s+(\d+)\s+(\d+)', config)[3 if weapon == 'gpg40' else 2][0])
    if model and 'tag_flash' in poses:
        actor.parts.clear()
        actor.model(model[1])
        shader, parts = next(iter(actor.parts.items()))
        image = Image.open(BytesIO(read(actor.files, shader))) if shader in actor.files else \
            diffuse(actor.files, shader, actor.shaders.get(re.sub(r'\.(tga|jpg)$', '', shader), ''))
        image = image.convert('RGB')
        v = np.concatenate(parts)
        # CG_AddPlayerWeapon rolls each one by up to ten degrees.
        roll = np.zeros((8, 1, 4, 4))
        for i, a in enumerate(np.radians(np.linspace(-10, 10, 8))):
            roll[i, 0] = np.eye(4)
            roll[i, 0, 1:3, 1:3] = [[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]
        clip = (poses['tag_flash'][fire] @ roll[:, 0])[:, None]
        bake(root, 2, number+128, [(image, np.column_stack((v, np.zeros(len(v)))))], [(clip, 16)]*4)
    at = poses.get('tag_flash' if weapon == 'flamethrower' else 'tag_brass')
    return at[fire][:3, 3].tolist() if at is not None else [0.0]*3


def main(root):
    for game, arsenal in [(0, Q3), (2, ET), (3, TFC)]:
        actor = Actor('q3' if game == 0 else 'et') if game != 3 else None
        for i, w in enumerate(arsenal, 1):
            result = fortress(i, w) if game == 3 else arena(actor, game, 'pineapple' if game == 2 and w == 'grenade' else w)
            bake(root, game, i, *result)
            if game == 3:
                (root/f'actors/3/arm{i}/normals.bin').write_bytes(NORMALS[i])
            if game == 2:
                # Axis sleeves and gloves, 64 numbers up.
                bake(root, game, i + 64, *arena(actor, game, w, "axis"))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
