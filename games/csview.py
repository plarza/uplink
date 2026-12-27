"""Bake the supplied first-person Studio models into Games/actors/1/viewN."""
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image
import compact
import goldmotion
from csrig import pack_normal
import hud
import tempfile
from goldactors import GUNS, ROOT, triangles


def animation(data, h, name):
    # Each clip has its original frame count and sample rate. A vertex
    # carries one rigid bone index, shared by every clip and both hands.
    clips = {}
    frames = bytearray()
    for i in range(h[6]):
        seq = h[7] + 176*i
        label = data[seq:seq+32].split(b'\0')[0].decode()
        fps, = struct.unpack_from('<f', data, seq+32)
        count, = struct.unpack_from('<i', data, seq+56)
        goldmotion.FRAMES = count
        pose = goldmotion.sequence(data, h, seq, False)
        bones = goldmotion.skeleton(data, h, *pose)
        clips[label] = struct.pack('<IIIf', len(frames)//24, count, h[0], fps)
        frames.extend(bones[:, :, :3].astype('<f2').tobytes())
    slots = []
    for alt in (False, True):
        suffix = '_unsil' if name in ('usp','m4a1') and not alt else ''
        def choose(*names):
            return next((clips[k+suffix] for k in names if k+suffix in clips), None)
        idle = choose('idle','idle1')
        fire = choose('shoot1','shoot','midslash1','throw','shoot_left1')
        draw = choose('draw','deploy')
        assert idle and fire and draw, name
        slots += [idle, fire, choose('reload','insert') or idle, draw,
                  choose('stab','shoot_right1','shoot2') or fire,
                  clips.get('add_silencer' if alt else 'detach_silencer', idle),
                  choose('pullpin','midslash2','shoot3') or fire,
                  choose('shoot_empty','shootlast') or fire]
    return b''.join(slots) + frames


def bake(root, number, name):
    data = (ROOT/'cs16/cstrike/models'/f'v_{name}.mdl').read_bytes()
    assert data[:8] == b'IDST\x0a\0\0\0'
    h = struct.unpack_from('<18i', data, 140)
    folder = root/f'view{number}'
    folder.mkdir(exist_ok=True, parents=True)
    def texture(image):
        tag = hashlib.sha256(image.convert('RGBA').tobytes()+struct.pack('<II', *image.size)).hexdigest()
        path = root/'studio'/(tag+'.avif')
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            image.convert('RGBA').save(path, quality=96, subsampling='4:4:4', speed=8)
        return '../studio/'+tag
    white = texture(Image.new('RGB',(1,1),'white'))
    materials = {}
    mesh = bytearray()
    for part in range(h[16]):
        model, = struct.unpack_from('<i', data, h[17]+76*part+72)
        count, table, n, indices, vertices, norms, _, normal_at = struct.unpack_from('<8i', data, model+72)
        normals = np.frombuffer(data,'<f4',3*norms,normal_at).reshape(-1,3)
        bones = np.frombuffer(data,'u1',n,indices)
        xyz = np.frombuffer(data,'<f4',3*n,vertices).reshape(-1,3)
        for i in range(count):
            stream, ref = struct.unpack_from('<ii',data,table+20*i+4)
            skin, = struct.unpack_from('<H',data,h[15]+ref*2)
            flags,w,height,tex = struct.unpack_from('<4i',data,h[11]+80*skin+64)
            if skin not in materials:
                end = tex+w*height
                image = Image.frombytes('P',(w,height),data[tex:end])
                image.putpalette(data[end:end+768])
                if flags & 64:
                    image.info['transparency'] = 255
                materials[skin] = (len(materials), texture(image))
            corners = np.asarray(list(triangles(data,stream))).reshape(-1,4)
            if not len(corners):
                continue
            out = np.zeros((len(corners),8),'<f4')
            out[:,:3] = xyz[corners[:,0]]
            out[:,3:5] = corners[:,2:]/[w,height]
            out[:,5] = bones[corners[:,0]]
            out.view('<u4')[:,6] = pack_normal(normals[corners[:,1]])
            out.view('<u4')[:,7] = materials[skin][0]
            mesh.extend(out.tobytes())
    (folder/'materials.tsv').write_text(''.join(f'{paint}\t{white}\n' for _,paint in materials.values()))
    (folder/'mesh.bin.lzma').write_bytes(compact.encode(mesh))
    (folder/'studio.lzma').write_bytes(compact.encode(animation(data,h,name)))


if __name__ == '__main__':
    target = Path(sys.argv[1])/'hud'
    target.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        hud.sheet(Path(tmp),1,hud.gold(ROOT/'cs16','cstrike',hud.CS,'weapon_'))
        raw = Path(tmp)/'1.rgba'
        (target/'1.rgba.lzma').write_bytes(compact.encode(raw.read_bytes()))
    for n, model in enumerate(GUNS[1],1):
        bake(Path(sys.argv[1])/'actors/1', n, model[2:])
