"""XZ for the authored tree. Files there may also hold UPK1, a layout of rows or pixels that packs smaller."""
import lzma
import struct

import numpy as np


def encode(raw):
    return lzma.compress(raw, filters=[dict(id=lzma.FILTER_LZMA2, preset=5, pb=0)])


def restore(data):
    if not data.startswith(b'UPK1'):
        return data
    _, stride, count, planar = struct.unpack_from('<4sIII', data)
    x = np.frombuffer(data, 'u1', offset=16)
    if stride == 4:
        pixels = (x.reshape(4, -1).T if planar else x.reshape(-1, 4)).copy()
        if count:
            np.cumsum(pixels, axis=0, dtype='u1', out=pixels)
        pixels[:, [0, 2]] += pixels[:, 1:2]
        return pixels.tobytes()
    n = count * stride
    rows = x[:n].reshape(stride, count).T if planar else x[:n].reshape(count, stride)
    delta = x[n:].reshape(4, -1).T.copy().view('<u4').ravel()
    return rows[delta.cumsum(dtype='<u4')].tobytes()


def read(path):
    """The plain bytes of a file of the authored tree."""
    data = path.read_bytes()
    return restore(lzma.decompress(data)) if path.suffix == '.lzma' else data
