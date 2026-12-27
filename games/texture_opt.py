# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow==13.0.0", "numpy", "opencv-python-headless"]
# ///
"""uv run games/texture_opt.py OUTPUT [--root dist/compact/Games]

Build a sparse replacement bank keyed by SHA256 of the original bytes.
Use a fresh output directory. Redirect stdout to keep a per-file CSV audit.
The reference is the shipped AVIF decode, not the pre-build source art.
"""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from math import log10
from pathlib import Path
import re
import sys

import cv2 as cv
import numpy as np
from PIL import AvifImagePlugin, Image

cv.setNumThreads(1)
AvifImagePlugin.DEFAULT_MAX_THREADS = 1


def entries(root):
    bank = (root / 'textures.bin').read_bytes()
    spans = set()
    for table in root.rglob('materials.tsv'):
        for token in table.read_bytes().split():
            match = re.fullmatch(rb'@(\d+):(\d+)', token)
            if not match:
                raise ValueError((table, token))
            spans.add(tuple(map(int, match.groups())))
    pos = 0
    for offset, size in sorted(spans):
        if offset != pos or size <= 0:
            raise ValueError(f'invalid texture range at {offset}')
        pos += size
    if pos != len(bank):
        raise ValueError('material references do not cover bank')
    for offset, size in sorted(spans, key=lambda pair: (-pair[1], pair[0])):
        yield bank[offset:offset + size]


def blur(x):
    return cv.GaussianBlur(x, (11, 11), 1.5)


def metrics(x, y):
    # RGB bounds include chroma errors that grayscale SSIM cannot see.
    mse = cv.norm(x, y, cv.NORM_L2SQR) / x.size
    psnr = 10 * log10(255**2 / mse) if mse else float('inf')
    a, b = (cv.cvtColor(i, cv.COLOR_RGB2GRAY).astype(np.float32) for i in (x, y))
    # Symmetric gradient similarity penalizes blur and new ringing.
    energy = error = 0
    for dx, dy in ((1, 0), (0, 1)):
        u, v = (cv.Sobel(i, -1, dx, dy) for i in (a, b))
        energy += cv.norm(u, cv.NORM_L2SQR) + cv.norm(v, cv.NORM_L2SQR)
        error += cv.norm(u, v, cv.NORM_L2SQR)
    edge = 1 - error / max(energy, 1)
    # Five-scale MS-SSIM with a box lowpass before each 2x decimation.
    # Check native SSIM separately, including the worst 1% of windows.
    score = 1.
    for level, weight in enumerate((.0448, .2856, .3001, .2363, .1333)):
        ma, mb = blur(a), blur(b)
        cs = (2 * (blur(a*b) - ma*mb) + 58.5225) / (
            blur(a*a) - ma*ma + blur(b*b) - mb*mb + 58.5225)
        if level in (0, 4):
            local = cs * ((2*ma*mb + 6.5025) / (ma*ma + mb*mb + 6.5025))
            if level == 0:
                native = float(local.mean())
                k = local.size // 100
                tail = float(np.partition(local.ravel(), k)[k])
            else:
                cs = local
        score *= max(0., min(1., float(cs.mean()))) ** weight
        if level < 4:
            a, b = (cv.resize(i, None, fx=.5, fy=.5, interpolation=cv.INTER_AREA)
                    for i in (a, b))
    return score, native, tail, edge, psnr


def optimize(blob, output):
    digest = sha256(blob).hexdigest()
    source = Image.open(BytesIO(blob))
    size = len(blob)
    row = digest, size, *source.size
    if source.mode != 'RGB' or min(source.size) < 128 or source.n_frames != 1:
        return *row, size, 'protected', 1, 1, 1, 1, float('inf')
    x = np.asarray(source)
    for quality in (68, 74, 78):
        stream = BytesIO()
        source.save(stream, 'AVIF', quality=quality, speed=8, max_threads=1,
                    subsampling='4:4:4')
        data = stream.getvalue()
        if len(data) >= size:
            break
        candidate = Image.open(BytesIO(data))
        if candidate.mode != source.mode or candidate.size != source.size:
            raise ValueError(digest)
        scores = metrics(x, np.asarray(candidate))
        if all(v >= floor for v, floor in zip(scores, (.99, .975, .875, .98, 36))):
            dest = output / (digest + '.avif')
            tmp = dest.with_suffix('.tmp')
            tmp.write_bytes(data)
            tmp.replace(dest)
            return *row, len(data), quality, *scores
    return *row, size, 'original', 1, 1, 1, 1, float('inf')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--root', type=Path, default=Path('dist/compact/Games'))
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if any(args.output.iterdir()):
        parser.error('use an empty output directory')
    audit = csv.writer(sys.stdout)
    audit.writerow('sha256 bytes width height result quality ms_ssim ssim p01 edge psnr'.split())
    before = after = 0
    with ThreadPoolExecutor(4) as pool:
        for row in pool.map(lambda blob: optimize(blob, args.output), entries(args.root)):
            audit.writerow(row)
            before += row[1]
            after += row[4]
    print(f'{before:,} -> {after:,} bytes ({1-after/before:.2%} saved)', file=sys.stderr)


if __name__ == '__main__':
    main()
