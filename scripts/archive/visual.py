"""Sparse visual overlay. Run with the project's games directory on PYTHONPATH."""
import argparse
import csv
import hashlib
import lzma
import math
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import compact


def sky_quality(a, b, dims):
    w, h = dims
    x, y = [np.frombuffer(p, 'u1').reshape(h, w, 4).astype('f8') for p in (a, b)]
    assert np.array_equal(x[:, :, 3], y[:, :, 3])
    assert np.array_equal(x[x[:, :, 3] != 255], y[x[:, :, 3] != 255])
    diff = x[:, :, :3] - y[:, :, :3]
    peak = np.abs(diff).max()
    mse = (diff**2).mean()
    psnr = 10 * math.log10(255**2/mse) if mse else math.inf

    def blocks(rgb):
        luma = rgb[:, :, :3] @ np.array([.2126, .7152, .0722])
        padded = np.pad(luma, ((0, -h % 8), (0, -w % 8)), mode='edge')
        return padded.reshape(-1, 8, padded.shape[1]//8, 8).transpose(0, 2, 1, 3).reshape(-1, 64)

    u, v = blocks(x), blocks(y)
    m, n = u.mean(1), v.mean(1)
    cov = ((u-m[:, None])*(v-n[:, None])).mean(1)
    c1, c2 = (.01*255)**2, (.03*255)**2
    ssim = ((2*m*n+c1)/(m*m+n*n+c1) * (2*cov+c2)/(u.var(1)+v.var(1)+c2)).mean()
    return peak, psnr, ssim


def transform(job):
    path, kind, dims, args = job
    rel = path.relative_to(args.root)
    old = path.read_bytes()
    payload = lzma.decompress(old)
    before = compact.restore(payload)
    after = subprocess.run([args.exe, kind], input=before, stdout=subprocess.PIPE, check=True).stdout
    assert len(before) == len(after)
    psnr = ssim = ''
    eligible = True
    if kind == 'sky':
        peak, psnr, ssim = sky_quality(before, after, dims)
        eligible = peak <= 3 and psnr >= 44 and ssim >= .99
        # Reuse the source's winning layout when available.
        if payload.startswith(b'UPK1'):
            _, stride, delta, planar = struct.unpack_from('<4sIII', payload)
            assert stride == 4
            p = np.frombuffer(after, 'u1').reshape(-1, 4).copy()
            p[:, [0, 2]] -= p[:, 1:2]
            if delta:
                p[1:] -= p[:-1].copy()
            candidate = compact.encode(payload[:16] + (p.T if planar else p).tobytes())
        else:
            candidate = compact.encode(after)
    else:
        if kind == 'mesh':
            a, b = [np.frombuffer(p, '<u4').reshape(-1, 8) for p in (before, after)]
            assert np.array_equal(a[:, :3], b[:, :3]) and np.array_equal(a[:, 7], b[:, 7])
            peak = np.abs(a[:, 3:7].view('<f4') - b[:, 3:7].view('<f4')).max()
            assert peak <= 1/131072
        else:
            a, b = [np.frombuffer(p, '<i2').astype('i4') for p in (before, after)]
            peak = np.abs(a-b).max()/64
            assert peak <= 1/32
        if payload.startswith(b'UPK1'):
            _, stride, count, planar = struct.unpack_from('<4sIII', payload)
            assert stride == (32 if kind == 'mesh' else 6)
            end = 16 + stride*count
            rows = np.frombuffer(payload[16:end], 'u1')
            if planar:
                rows = rows.reshape(stride, count).T
            rounded = subprocess.run([args.exe, kind], input=rows.tobytes(), stdout=subprocess.PIPE, check=True).stdout
            if planar:
                rounded = np.frombuffer(rounded, 'u1').reshape(count, stride).T.tobytes()
            candidate = compact.encode(payload[:16] + rounded + payload[end:])
        else:
            candidate = compact.encode(after)
    assert compact.restore(lzma.decompress(candidate)) == after
    accepted = eligible and len(candidate) < len(old)
    if accepted:
        dst = args.output / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(candidate)
    return (kind, str(rel), len(old), len(candidate) if accepted else len(old), peak, psnr, ssim,
            hashlib.sha256(old).hexdigest(), hashlib.sha256(candidate if accepted else old).hexdigest())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('exe', type=Path)
    args = parser.parse_args()
    root = args.root / 'Games'
    dims = {}
    for f in (root/'sky').glob('*.sky'):
        w, h, key = f.read_text().split()
        dims[key] = int(w), int(h)
    jobs = [(f, 'sky', dims[f.name.split('.')[0]], args) for f in (root/'sky').glob('*.rgba.lzma')]
    jobs += [(f, 'mesh', None, args) for f in root.glob('*/mesh.bin.lzma') if f.parent.name.isdecimal()]
    jobs += [(f, 'motion', None, args) for f in (root/'actors').rglob('motion.bin.lzma')]
    jobs.sort(key=lambda j: -j[0].stat().st_size)
    args.output.mkdir()
    with (args.output/'metrics.csv').open('w') as out, ThreadPoolExecutor(4) as pool:
        writer = csv.writer(out)
        writer.writerow('kind path original result peak psnr ssim source_sha256 result_sha256'.split())
        for row in pool.map(transform, jobs):
            writer.writerow(row)
            out.flush()
    (args.output/'ready').touch()


if __name__ == '__main__':
    main()
