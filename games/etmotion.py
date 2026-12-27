"""Bake ET motion alongside idactors meshes or into a numbered staging directory.

uv run --with numpy --with pillow games/etmotion.py [staging-directory]
XZ stream, no payload header. Little-endian signed int16 [clip][8][vertex][xyz]
in mesh order. Divide by 64 for absolute positions in the idle mesh's space.
Loop idle and run, clamp jump and fire. Interpolate between adjacent samples.
"""
import argparse
import lzma
from pathlib import Path
from struct import unpack_from

import numpy as np

from idactors import Actor, OUT, axis, read

ROLES = ('soldier', 'medic', 'engineer', 'fieldops', 'cvops')
CLIPS = ('alert_idle_2h', 'alert_run_2h', 'jump_1step_2h', 'firing_machinegun',         'alert_crchidle_2h', 'alert_crch_2h', 'prone_mg_idle', 'prone_crawl',         'prone_mg_fire', 'prone_mg_reload', 'prone_rifle_idle', 'prone_rifle_fire',         'prone_mg42_idle', 'prone_mg42_fire', 'prone_knife_idle', 'prone_knife_attack')
SAMPLES = 8


def poses(files):
    base = 'animations/human/base/body.'
    data = read(files, base + 'mdx')
    magic, version, frames, count, start, info = unpack_from('<4sI64x4i', data)
    if (magic, version) != (b'MDXW', 2):
        raise ValueError('Unexpected ET skeleton format')
    hierarchy = [unpack_from('<i4xf', data, info + i*80 + 64) for i in range(count)]
    table = {}
    for line in read(files, base + 'aninc').decode('latin1').splitlines():
        fields = line.partition('//')[0].split()
        if fields and fields[0] in CLIPS:
            table[fields[0]] = tuple(map(int, fields[1:5]))

    for clip in CLIPS:
        first, length, loop, fps = table[clip]
        if not (0 <= first < first + length <= frames):
            raise ValueError(clip)
        # Include both endpoints for the jump. Cycles wrap to the first sample.
        indices = np.linspace(0, length if loop else length-1, SAMPLES, endpoint=not loop)
        print(clip, length / fps, 'seconds', first + indices.round().astype(int))
        for index in indices.round().astype(int):
            frame = start + (first + index) * (52 + count*12)
            root = np.array(unpack_from('<3f', data, frame+40))
            bones = []
            for i, (parent, distance) in enumerate(hierarchy):
                angles = unpack_from('<6h', data, frame+52+i*12)
                pos = root if parent < 0 else bones[parent][0] + distance*axis(*angles[4:])[0]
                bones.append((pos, axis(*angles[:3]).T))
            yield bones


def bake(role, skeletons):
    actor = Actor('et')
    frames = []
    for bones in skeletons:
        actor.parts.clear()
        actor.soldier(role, bones)
        points = np.concatenate([part for group in actor.parts.values() for part in group])
        xyz = points[:, :3]
        if not frames:
            # Same transform as Actor.write. Recentring each frame would erase
            # the stride and the vertical motion of the hips during the jump.
            low, high = xyz.min(0), xyz.max(0)
            center = (low + high)/2
            center[2] = low[2]
            scale = 64/(high-low)[2]
            uv = points[:, 3:]
        elif not np.array_equal(uv, points[:, 3:]):
            raise ValueError(f'{role} changed vertex order')
        frames.append((xyz - center)*scale)
    packed = np.rint(np.stack(frames)*64)
    if not np.all(np.abs(packed) < 32768):
        raise ValueError(f'{role} outside signed fixed-point range')
    return packed.astype('<i2')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', nargs='?', type=Path)
    stage = parser.parse_args().stage
    skeletons = list(poses(Actor('et').files))
    for number, role in enumerate(ROLES, 1):
        folder = OUT / '2' / f'player{number}'
        dest = stage / f'{number}.bin.lzma' if stage else folder / 'motion.bin.lzma'
        motion = bake(role, skeletons)
        mesh = np.frombuffer(lzma.decompress((folder/'mesh.bin.lzma').read_bytes()), '<f4').reshape(-1, 8)
        np.testing.assert_allclose(motion[0]/64, mesh[:, :3], atol=1/128, rtol=0)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(lzma.compress(motion.tobytes(), format=lzma.FORMAT_XZ, preset=0))
        print(role, motion.shape, dest, dest.stat().st_size)


if __name__ == '__main__':
    main()
