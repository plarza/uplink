"""Players and the weapons in their hands, as the original Studio data.

actors/1/playerN/rig.bin holds one skin's skeleton, hit boxes and every
sequence deathmatch can show. The channels are the model's own run-length
data, unchanged. The client poses and draws from it, the server traces shots
through the same pose. Meshes are bone-local: s is the bone, t the normal.

    u32 'CSR1', bones, boxes, slots, anchors[4]
    bone    i32 parent, u32 lower body, f32 value[6], scale[6]
    box     u32 bone, group, f32 low[3], high[3]
    slot    u32 offset, frames, blends, loop, f32 fps, movement
    offset points at blends*bones*6 u16 channel offsets, each relative to
    its bone's row, followed by the runs.
"""
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import compact
import goldmotion
from goldactors import GUNS, ROOT, triangles

SKINS = "terror urban leet gsg9 arctic sas guerilla gign".split()
BASE = """idle1 crouch_idle walk run crouchrun jump longjump swim treadwater
head_flinch gut_flinch death1 death2 death3 head gutshot left back right
forward crouch_die""".split()
HOLDS = "onehanded carbine rifle ak47 mp5 shotgun m249 dualpistols knife grenade".split()
ANCHORS = ["Bip01 R Hand", "Bip01 L Hand", "Bip01 R Forearm", "Bip01 L Forearm"]


def text(raw):
    return bytes(raw).split(b'\0')[0].decode()


def pack_normal(n):
    """Three signed ten bit axes. The top bits stay clear, so never a NaN."""
    n = n/np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
    q = np.rint(n*511).astype(int) & 1023
    return (q[:, 0] | q[:, 1] << 10 | q[:, 2] << 20).astype('<u4')


def meshes(data, h, save, groups=None, paint=None):
    """Bone-local vertices of the default body, one material per skin."""
    pages, first, table_ = paint or (data, h[11], h[15])
    materials, out = {}, {}
    for part in range(h[16]):
        model, = struct.unpack_from('<i', data, h[17]+76*part+72)
        count, table, n, info, at, m, ninfo, nat = struct.unpack_from('<8i', data, model+72)
        bones = np.frombuffer(data, 'u1', n, info)
        nbones = np.frombuffer(data, 'u1', m, ninfo)
        xyz = np.frombuffer(data, '<f4', 3*n, at).reshape(-1, 3)
        normals = np.frombuffer(data, '<f4', 3*m, nat).reshape(-1, 3)
        for i in range(count):
            stream, ref = struct.unpack_from('<ii', data, table+20*i+4)
            skin, = struct.unpack_from('<H', pages, table_+ref*2)
            flags, w, height, tex = struct.unpack_from('<4i', pages, first+80*skin+64)
            if skin not in materials:
                end = tex+w*height
                image = Image.frombytes('P', (w, height), pages[tex:end])
                image.putpalette(pages[end:end+768])
                if flags & 64:
                    image.info['transparency'] = 255
                materials[skin] = len(materials), save(image)
            corners = np.asarray(list(triangles(data, stream))).reshape(-1, 4)
            if not len(corners):
                continue
            v = np.zeros((len(corners), 8), '<f4')
            v[:, :3] = xyz[corners[:, 0]]
            v[:, 3:5] = corners[:, 2:]/[w, height]
            v[:, 5] = bones[corners[:, 0]]
            v.view('<u4')[:, 6] = pack_normal(normals[corners[:, 1]])
            v.view('<u4')[:, 7] = materials[skin][0]
            out.setdefault(skin, []).append(v)
    # One run of triangles per material keeps every model to a few draws.
    return np.concatenate([np.concatenate(out[k]) for k in materials if k in out]), \
        [t for _, t in materials.values()]


def names(data, h):
    return [text(data[h[1]+112*i:][:32]) for i in range(h[0])]


def rig(data, h):
    seqs = {}
    for i in range(h[6]):
        s = h[7]+176*i
        seqs.setdefault(text(data[s:s+32]).lower(), s)
    order = sorted({struct.unpack_from('<i', data, s+124)[0] for s in seqs.values()}
                   | {struct.unpack_from('<i', data, h[7]+176*i+124)[0] for i in range(h[6])})
    limit = dict(zip(order, order[1:]+[h[12] if h[12] > order[-1] else h[11]]))
    slots = list(BASE)
    for hold in HOLDS:
        for stance in ('ref', 'crouch'):
            aim = f'{stance}_aim_{hold}'
            shoot = f'{stance}_shoot_{hold}'
            for name, spare in ((aim, None), (shoot, aim), (f'{stance}_reload_{hold}', aim),
                                (f'{stance}_shoot2_{hold}', shoot)):
                slots.append(name if name in seqs else spare)
    bones = names(data, h)
    head = 32+56*h[0]+32*h[4]+24*len(slots)
    body, at = bytearray(), {}
    table = bytearray()
    for name in slots:
        s = seqs[name]
        fps, flags = struct.unpack_from('<fi', data, s+32)
        frames, = struct.unpack_from('<i', data, s+56)
        moves, = struct.unpack_from('<f', data, s+76)
        blends, anim = struct.unpack_from('<ii', data, s+120)
        if anim not in at:
            at[anim] = head+len(body)
            body += data[anim:limit[anim]]
            body += bytes(-len(body) % 4)
        table += struct.pack('<4I2f', at[anim], frames, blends, flags & 1, fps, moves)
    skeleton = bytearray()
    lower = 1
    for i in range(h[0]):
        b = h[1]+112*i
        parent, = struct.unpack_from('<i', data, b+32)
        # The renderer's own rule for which bones follow the legs.
        if bones[i] == 'Bip01 Spine':
            lower = 0
        elif parent >= 0 and bones[parent] == 'Bip01 Pelvis':
            lower = 1
        skeleton += struct.pack('<iI', parent, lower)+data[b+64:b+112]
    boxes = b''.join(bytes(data[h[5]+32*i:h[5]+32*i+32]) for i in range(h[4]))
    return (struct.pack('<4s7I', b'CSR1', h[0], h[4], len(slots), *(bones.index(a) for a in ANCHORS))
            + skeleton+boxes+table+body)


def load(path):
    data = path.read_bytes()
    assert data[:8] == b'IDST\x0a\0\0\0', path
    return data, struct.unpack_from('<18i', data, 140)


def server(folder):
    """The same rigs, uncompressed, where every CS arena finds them."""
    for n, name in enumerate(SKINS, 1):
        (folder/f'cs-rig{n}.bin').write_bytes(rig(*load(ROOT/f'cs16/cstrike/models/player/{name}/{name}.mdl')))


def held(data, h):
    """Rest matrix of each bone in the hand that carries it, and that hand."""
    bones = names(data, h)
    out = []
    goldmotion.FRAMES = 1
    pose = goldmotion.skeleton(data, h, *goldmotion.sequence(data, h, h[7], False))[0]
    for i in range(h[0]):
        j = i
        while j >= 0 and bones[j] not in ANCHORS:
            j, = struct.unpack_from('<i', data, h[1]+112*j+32)
        if j < 0:
            j = next((k for k, b in enumerate(bones) if b == ANCHORS[0]), 0)
        anchor = ANCHORS.index(bones[j]) if bones[j] in ANCHORS else 0
        out.append((anchor, np.linalg.inv(pose[j]) @ pose[i]))
    return out


def bake(actors, only=None):
    pool = actors/'studio'
    pool.mkdir(parents=True, exist_ok=True)

    def save(image):
        rgba = image.convert('RGBA')
        tag = hashlib.sha256(rgba.tobytes()+struct.pack('<II', *image.size)).hexdigest()
        path = pool/(tag+'.avif')
        if not path.exists():
            rgba.save(path, quality=96, subsampling='4:4:4', speed=8, max_threads=1)
        return '../studio/'+tag

    white = save(Image.new('RGB', (1, 1), 'white'))

    def write(folder, mesh, paints):
        folder.mkdir(parents=True, exist_ok=True)
        (folder/'materials.tsv').write_text(''.join(f'{p}\t{white}\n' for p in paints))
        (folder/'mesh.bin.lzma').write_bytes(compact.encode(mesh.tobytes()))

    for n, name in enumerate(SKINS, 1):
        data, h = load(ROOT/f'cs16/cstrike/models/player/{name}/{name}.mdl')
        write(actors/f'player{n}', *meshes(data, h, save))
        (actors/f'player{n}/rig.bin').write_bytes(rig(data, h))
    # The same weapons lying on the ground, and the two vests.
    for n, name in enumerate([g[2:] for g in GUNS[1]]+['kevlar', 'assault'], 1):
        data, h = load(ROOT/f'cs16/cstrike/models/w_{name}.mdl')
        mesh, paints = meshes(data, h, save)
        goldmotion.FRAMES = 1
        pose = goldmotion.skeleton(data, h, *goldmotion.sequence(data, h, h[7], False))[0]
        m = pose[mesh[:, 5].astype(int)]
        mesh[:, :3] = np.einsum('nij,nj->ni', m[:, :3, :3], mesh[:, :3])+m[:, :3, 3]
        mesh[:, 5:7] = .5
        write(actors/f'item{n}', mesh, paints)
    # Models that maps place and that move, for client/game_cs_props.blood.
    from worldprops import MOVING, pages
    for name, n in MOVING.items():
        path = ROOT/f'cs16/cstrike/models/{name}.mdl'
        write(actors/f'item{n}', *meshes(*load(path), save, paint=pages(path)))
    for n, name in enumerate(GUNS[1], 1):
        data, h = load(ROOT/f'cs16/cstrike/models/{name}.mdl')
        mesh, paints = meshes(data, h, save)
        normal = mesh.view('<u4')[:, 6]
        axes = np.stack([((normal >> s & 1023).astype(int) ^ 512)-512 for s in (0, 10, 20)], 1)/511
        rest = held(data, h)
        for b in np.unique(mesh[:, 5]).astype(int):
            pick = mesh[:, 5] == b
            anchor, m = rest[b]
            mesh[pick, :3] = mesh[pick, :3] @ m[:3, :3].T+m[:3, 3]
            normal[pick] = pack_normal(axes[pick] @ m[:3, :3].T)
            mesh[pick, 5] = 56+anchor
        write(actors/f'held{n}', mesh, paints)


if __name__ == '__main__':
    bake(Path(sys.argv[1])/'actors/1')
