"""Cells of floor that ring underfoot. games/q3steel.py OUT -> OUT/files/arena/steel<map>.bin"""
import struct
import sys
from pathlib import Path

import numpy as np

import idworld
from q3models import patched

METALSTEPS, STEP, RISE = 0x1000, 32, 16


def cells(data):
    lumps = [struct.unpack_from('<2i', data, 8+i*8) for i in range(17)]
    part = lambda i: data[lumps[i][0]:lumps[i][0]+lumps[i][1]]
    flags = [struct.unpack_from('<2i', part(1), i*72+64)[0] for i in range(lumps[1][1]//72)]
    xyz = np.frombuffer(part(10), '<f4').reshape(-1, 11)[:, :3]
    index = np.frombuffer(part(11), '<i4')
    found = set()
    for i in range(lumps[13][1]//104):
        shader, _, kind, first, count, at, n = struct.unpack_from('<7i', part(13), i*104)
        if not flags[shader] & METALSTEPS or kind not in (1, 3) or not n:
            continue
        for a, b, c in xyz[first+index[at:at+n]].reshape(-1, 3, 3):
            normal = np.cross(b-a, c-a)
            size = np.linalg.norm(normal)
            if size < 1e-3 or abs(normal[2])/size < .7:
                continue
            lo, hi = np.min((a, b, c), 0)[:2], np.max((a, b, c), 0)[:2]
            m = np.array([b[:2]-a[:2], c[:2]-a[:2]]).T
            if abs(np.linalg.det(m)) < 1e-3:
                continue
            inverse = np.linalg.inv(m)
            for x in range(int(lo[0]//STEP), int(hi[0]//STEP)+1):
                for y in range(int(lo[1]//STEP), int(hi[1]//STEP)+1):
                    u, v = inverse @ (np.array([(x+.5)*STEP, (y+.5)*STEP])-a[:2])
                    if u >= -.02 and v >= -.02 and u+v <= 1.02:
                        z = a[2]+u*(b[2]-a[2])+v*(c[2]-a[2])
                        found.add((x+32768, y+32768, int(np.floor(z/RISE+.5))+32768))
    return sorted(found)


def main(root):
    files, _ = patched()
    out = root/'files/arena'
    out.mkdir(parents=True, exist_ok=True)
    total = 0
    for row in Path(__file__).with_name('maps.tsv').read_text().splitlines():
        ident, game, stem = row.split()
        if game != 'q3':
            continue
        found = cells(idworld.read(files, f'maps/{stem}.bsp'))
        total += len(found)
        (out/f'steel{ident}.bin').write_bytes(np.array(found, '<u2').tobytes())
    print(total, 'metal cells')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
