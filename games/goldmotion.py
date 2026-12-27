"""Bake Studio v10 players alongside goldactors meshes.

motion.bin.lzma decompresses to little-endian int16[4][8][vertex_count][3]. Clip order is
idle, run, jump, fire. Divide XYZ by 64 for absolute mesh-local positions.
Loop the first two clips, clamp the others. UVs and materials stay in mesh.bin.
"""

import lzma
import struct
import sys
from pathlib import Path

import numpy as np
from goldactors import DIST, GAMES, MODS, PLAYERS, ROOT, load, triangles

FRAMES = 8
FIRE = {
    "terror": "ak47",
    "urban": "carbine",
    "scout": "mp5",
    "sniper": "sniper",
    "soldier": "rpg",
    "demo": "shotgun",
    "medic": "medkit",
    "hvyweapon": "AC",
    "pyro": "egon",
    "spy": "knife",
    "engineer": "shotgun",
    "civilian": "crowbar",
}


def channel(data, offset, count):
    """A run stores its distinct prefix, then holds its last value."""
    out = np.empty(count, dtype=np.int16)
    start = 0
    while start < count:
        valid, total = struct.unpack_from("BB", data, offset)
        if not 0 < valid <= total:
            raise ValueError(f"invalid Studio channel at {offset}")
        values = np.frombuffer(data, "<i2", valid, offset + 2)
        out[start : start + valid] = values[: count - start]
        out[start + valid : start + total] = values[-1]
        start += total
        offset += 2 + valid * 2
    return out


def quaternion(angles):
    x, y, z = np.moveaxis(np.sin(angles / 2), -1, 0)
    a, b, c = np.moveaxis(np.cos(angles / 2), -1, 0)
    return np.stack(
        (
            x * b * c - a * y * z,
            a * y * c + x * b * z,
            a * b * z - x * y * c,
            a * b * c + x * y * z,
        ),
        axis=-1,
    )


def interpolate(first, second, t):
    p, q = first
    r, s = second
    dot = (q * s).sum(-1, keepdims=True)
    s = np.where(dot < 0, -s, s)
    angle = np.arccos(np.minimum(abs(dot), 1))

    # sinc keeps coincident orientations well-defined.
    def weight(u):
        return u * np.sinc(u * angle / np.pi)

    rotation = (weight(1 - t) * q + weight(t) * s) / np.sinc(angle / np.pi)
    return p + t * (r - p), rotation


def sequence(data, header, seq, loop):
    n, table = header[:2]
    count = struct.unpack_from("<i", data, seq + 56)[0]
    blends, anim = struct.unpack_from("<ii", data, seq + 120)
    if struct.unpack_from("<i", data, seq + 156)[0] or blends not in (1, 2, 9):
        raise ValueError("expected embedded player animation")
    times = np.linspace(0, count - 1, FRAMES, endpoint=not loop)
    left = times.astype(int)
    right = np.minimum(left + 1, count - 1)

    def sample(blend):
        values = np.empty((count, n, 6))
        for i in range(n):
            bone = table + 112 * i
            values[:, i] = struct.unpack_from("<6f", data, bone + 64)
            scales = struct.unpack_from("<6f", data, bone + 88)
            base = anim + (blend * n + i) * 12
            for j, offset in enumerate(struct.unpack_from("<6H", data, base)):
                if offset:
                    values[:, i, j] += channel(data, base + offset, count) * scales[j]

        def pose(indices):
            v = values[indices]
            return v[..., :3], quaternion(v[..., 3:])

        return interpolate(pose(left), pose(right), (times - left)[:, None, None])

    if blends == 2:
        # TFC stores opposing aim pitches. CS stores a 3x3 grid with neutral center.
        start, end = struct.unpack_from("<f4xf", data, seq + 136)
        return interpolate(sample(0), sample(1), -start / (end - start))
    return sample(blends // 2)


def skeleton(data, header, position, rotation):
    x, y, z, w = np.moveaxis(rotation, -1, 0)
    matrices = np.zeros((*position.shape[:2], 4, 4))
    matrices[..., :3, 3] = position
    matrices[..., 3, 3] = 1
    matrices[..., :3, :3] = np.stack(
        (
            1 - 2 * (y * y + z * z),
            2 * (x * y - z * w),
            2 * (x * z + y * w),
            2 * (x * y + z * w),
            1 - 2 * (x * x + z * z),
            2 * (y * z - x * w),
            2 * (x * z - y * w),
            2 * (y * z + x * w),
            1 - 2 * (x * x + y * y),
        ),
        axis=-1,
    ).reshape(*position.shape[:2], 3, 3)
    for i in range(header[0]):
        parent = struct.unpack_from("<i", data, header[1] + 112 * i + 32)[0]
        if parent >= 0:
            matrices[:, i] = matrices[:, parent] @ matrices[:, i]
    return matrices


def geometry(data, header):
    # Skin unique vertices once, then expand in goldactors' sorted material order.
    points, bones, groups = [], [], {}
    first = 0
    for part in range(header[16]):
        model = struct.unpack_from("<i", data, header[17] + part * 76 + 72)[0]
        meshes, table, n, indices, vertices = struct.unpack_from(
            "<5i", data, model + 72
        )
        bones.append(np.frombuffer(data, "u1", n, indices))
        points.append(np.frombuffer(data, "<f4", n * 3, vertices).reshape(n, 3))
        for mesh in range(meshes):
            offset, ref = struct.unpack_from("<ii", data, table + mesh * 20 + 4)
            skin = struct.unpack_from("<H", data, header[15] + ref * 2)[0]
            corners = np.asarray(list(triangles(data, offset))).reshape(-1, 4)
            groups.setdefault(skin, []).append(first + corners[:, 0])
        first += n
    return (
        np.concatenate(points),
        np.concatenate(bones),
        np.concatenate([v for k in sorted(groups) for v in groups[k]]),
    )


def bake(game, name):
    folder = ROOT / MODS[GAMES[game]] / "models/player" / name
    data = (folder / f"{name}.mdl").read_bytes()
    header = struct.unpack_from("<18i", data, 140)
    sequences = {}
    for i in range(header[6]):
        seq = header[7] + i * 176
        sequences[data[seq : seq + 32].partition(b"\0")[0].decode().lower()] = seq
    labels = ["idle1", "run"] if game == 1 else ["idle", "run2"]
    labels.extend(["jump", "ref_shoot_" + FIRE[name].lower()])
    points, bones, order = geometry(data, header)
    rest = np.concatenate([v[:, :3] for _, v in load(game, name, True)])
    low, high = rest.min(0), rest.max(0)
    origin = (low + high) / 2
    origin[2] = low[2]
    scale = 64 / (high[2] - low[2])
    clips = []
    for index, label in enumerate(labels):
        matrices = skeleton(
            data, header, *sequence(data, header, sequences[label], index < 2)
        )
        xyz = (
            np.einsum("fnij,nj->fni", matrices[:, bones, :3, :3], points)
            + matrices[..., :3, 3][:, bones]
        )[:, order]
        if index == 0:
            np.testing.assert_allclose(xyz[0], rest, atol=1e-5)
        packed = np.rint((xyz - origin) * scale * 64)
        if not np.all((packed >= -32768) & (packed <= 32767)):
            raise ValueError(f"{name}/{label} exceeds fixed point range")
        clips.append(packed.astype("<i2"))
    return np.stack(clips)


def main(dist=DIST):
    for game, models in PLAYERS.items():
        for index, name in enumerate(models, 1):
            path = dist / "Games/actors" / str(game) / f"player{index}/motion.bin.lzma"
            frames = bake(game, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(lzma.compress(frames.tobytes(), preset=0))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DIST)
