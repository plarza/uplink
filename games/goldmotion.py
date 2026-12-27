"""Poses of Studio v10 models: sequences read as one matrix per frame and bone."""

import struct

import numpy as np

FRAMES = 8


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
