"""uv run --with numpy --with pillow games/q3motion.py dist/Games/actors/0/player1

Motion is frame-major signed 16-bit XYZ in mesh order, at 1/64 map units.
"""
import argparse
import lzma
from pathlib import Path

import numpy as np

from idactors import Actor
from idworld import read

BASE = 'models/players/sarge/'
CLIPS = ('LEGS_IDLE', 'LEGS_WALK', 'LEGS_RUN', 'LEGS_JUMP', 'TORSO_ATTACK')


def animations(files, base=BASE):
    cfg = read(files, base + 'animation.cfg').decode('latin1')
    rows = {}
    for line in cfg.splitlines():
        values, _, comment = line.partition('//')
        if values.strip()[:1].isdigit():
            rows[comment.split()[0]] = tuple(map(int, values.split()))
    # The lower MD3 omits the torso-only section of the shared timeline.
    skip = rows['LEGS_WALKCR'][0] - rows['TORSO_GESTURE'][0]
    return {key: (start - skip if key.startswith('LEGS_') else start, count, loop, fps)
            for key, (start, count, loop, fps) in rows.items()}


def vertices(actor):
    return np.concatenate([part for group in actor.parts.values() for part in group])


def bake(out, mesh, base=BASE):
    actor = Actor('q3')
    cfg = animations(actor.files, base)
    tag = None
    for part, frame, joint in [('lower',cfg['LEGS_IDLE'][0],'tag_torso'), ('upper',cfg['TORSO_STAND'][0],'tag_head'), ('head',0,None)]:
        skin = actor.skin(base + part + '_default.skin')
        tag = actor.model(base + part + '.md3', frame, skin, tag).get(joint)
    if mesh is None:
        actor.write(0, out.name)
    rest = vertices(actor)
    # Use Actor.write's single player transform throughout, including airborne poses.
    xyz = rest[:, :3]
    low, high = xyz.min(0), xyz.max(0)
    center = (low + high) / 2
    center[2] = low[2]
    scale = 56 / (high - low)[2]
    reference = ((xyz - center) * scale).astype('<f4')
    if mesh:
        with lzma.open(mesh, 'rb') as stream:
            existing = np.frombuffer(stream.read(), '<f4').reshape(-1, 8)
        np.testing.assert_array_equal(existing[:, :3], reference)
        np.testing.assert_array_equal(existing[:, 3:5], rest[:, 3:])

    skins = {part: actor.skin(base + part + '_default.skin')
             for part in ('lower', 'upper', 'head')}
    frames = []
    for key, length in zip(CLIPS, (10,12,11,10,6)):
        first, count, _, _ = cfg[key]
        for sample in range(length):
            frame = first + sample * abs(count) // length
            actor.parts.clear()
            legs = frame if key.startswith('LEGS_') else cfg['LEGS_IDLE'][0]
            torso = frame if key.startswith('TORSO_') else cfg['TORSO_STAND'][0]
            lower = actor.model(base + 'lower.md3', legs, skins['lower'])
            upper = actor.model(base + 'upper.md3', torso, skins['upper'], lower['tag_torso'])
            actor.model(base + 'head.md3', 0, skins['head'], upper['tag_head'])
            points = vertices(actor)
            np.testing.assert_array_equal(points[:, 3:], rest[:, 3:])
            frames.append((points[:, :3] - center) * scale)

    data = np.asarray(frames, dtype='<f4')
    np.testing.assert_array_equal(data[0], reference)
    if not np.isfinite(data).all():
        raise ValueError('Invalid player vertex')
    out.mkdir(parents=True, exist_ok=True)
    packed = np.rint(data * 64)
    if packed.min() < -32768 or packed.max() > 32767:
        raise ValueError('Motion exceeds signed vertex range')
    (out / 'motion.bin.lzma').write_bytes(lzma.compress(packed.astype('<i2').tobytes(), preset=0))
    print(f'{len(data)} frames, {len(rest)} vertices, {data.nbytes} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--mesh', type=Path, help='Check against an existing mesh.bin.lzma')
    args = parser.parse_args()
    bake(args.output, args.mesh)
