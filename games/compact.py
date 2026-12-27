"""Build the shipping resource directory from the editable map bakes.

Only use this on build output. All transforms are reversible, except removal
of cube batches already skipped by the client when a sky atlas is present.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import lzma
import os
from pathlib import Path
import shutil
import struct
import tempfile

import numpy as np

MAGIC = b'UPK1'


def encode(raw):
    return lzma.compress(raw, filters=[dict(id=lzma.FILTER_LZMA2, preset=5, pb=0)])


def indexed(raw, stride):
    # First-use order keeps neighboring indices close. Compress each byte
    # lane of modular index deltas separately, without rounding any floats.
    records = np.frombuffer(raw, 'V'+str(stride))
    _, first, inverse = np.unique(records, return_index=True, return_inverse=True)
    order = first.argsort()
    rows = records[first[order]].view('u1').reshape(-1, stride)
    indices = order.argsort()[inverse].astype('<u4').ravel()
    delta = np.diff(indices, prepend=np.uint32(0)).astype('<u4')
    tail = delta.view('u1').reshape(-1, 4).T.tobytes()
    for planar in (0, 1):
        header = struct.pack('<4sIII', MAGIC, stride, len(rows), planar)
        yield encode(header + (rows.T if planar else rows).tobytes() + tail)


def atlas(raw):
    # Preserve transparent RGB and premultiplied alpha exactly.
    pixels = np.frombuffer(raw, 'u1').reshape(-1, 4).copy()
    pixels[:, [0, 2]] -= pixels[:, 1:2]
    for delta in (0, 1):
        if delta:
            pixels[1:] -= pixels[:-1].copy()
        for planar in (0, 1):
            header = struct.pack('<4sIII', MAGIC, 4, delta, planar)
            yield encode(header + (pixels.T if planar else pixels).tobytes())


def restore(data):
    if not data.startswith(MAGIC):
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


def compress(job):
    src, dest, data, kind = job
    original = src.read_bytes()
    if data is None:
        data = original if kind == 4 else lzma.decompress(original)
    choices = [encode(data)]
    if kind == 4:
        choices.extend(atlas(data))
    elif kind in (6, 32) and len(data) >= 4096:
        choices.extend(indexed(data, kind))
    if kind != 4 and len(original) < min(map(len, choices)) and lzma.decompress(original) == data:
        choices.append(original)
    result = min(choices, key=len)
    if restore(lzma.decompress(result)) != data:
        raise ValueError(f'round trip failed: {src}')
    dest.write_bytes(result)
    return len(original), len(result)


def visible(data, rows):
    # Mirror legacy_sky exactly. Keep run ordering and every surviving
    # vertex attribute, changing only the now-dense material table index.
    v = np.frombuffer(data, '<u4').reshape(-1, 8)
    ids = v[:, 7]
    starts = np.r_[0, np.flatnonzero(np.diff(ids))+1, len(v)]
    keep = np.ones(len(v), dtype=bool)
    for a, b in zip(starts[:-1], starts[1:]):
        if b-a == 6 and np.all((v[a:b, :3] & 0x7fffffff) == 0x46800000):
            keep[a:b] = False
    retained = v[keep]
    used, new = np.unique(retained[:, 7], return_inverse=True)
    retained[:, 7] = new
    if not np.array_equal(used[retained[:, 7]], ids[keep]):
        raise ValueError('material order changed')
    return retained.tobytes(), [rows[i] for i in used]


def bundle_textures(out):
    # Single mapped file avoids thousands of APFS tail blocks, ZIP entries
    # and signature records. References are exact AVIF byte ranges.
    refs = {}
    with (out/'textures.bin').open('wb') as stream:
        for file in sorted((out/'textures').glob('*.avif')):
            blob = file.read_bytes()
            refs[file.stem] = f'@{stream.tell()}:{len(blob)}'
            stream.write(blob)
    for table in out.rglob('materials.tsv'):
        lines = ['\t'.join(refs[Path(stem).name] for stem in line.split('\t'))
                 for line in table.read_text().splitlines()]
        table.write_text('\n'.join(lines)+'\n')
    shutil.rmtree(out/'textures')


def bake(root, out, jobs):
    textures = out/'textures'
    textures.mkdir()
    names = {}
    work = []
    for table in sorted(root.rglob('materials.tsv')):
        folder = table.parent
        target = out/folder.relative_to(root)
        target.mkdir(parents=True)
        rows = table.read_text().splitlines()
        mesh = folder/'mesh.bin.lzma'
        raw = None
        if folder.name.isdecimal():
            if not (root/'sky'/(folder.name+'.sky')).is_file():
                raise ValueError(f'missing sky for {folder}')
            for name in ('stages.bin', 'movers.bin'):
                if (folder/name).is_file():
                    shutil.copyfile(folder/name, target/name)
            if not (folder/'stages.bin').is_file():
                raw, rows = visible(lzma.decompress(mesh.read_bytes()), rows)
            shutil.copyfile(folder/'preview.jpg', target/'preview.jpg')
            if (folder/'cs-zones.bin').exists():
                shutil.copyfile(folder/'cs-zones.bin', target/'cs-zones.bin')
            work.append((folder/'collision.bin.lzma', target/'collision.bin.lzma', None, 0))
        work.append((mesh, target/mesh.name, raw, 32))
        motion = folder/'motion.bin.lzma'
        if motion.exists():
            work.append((motion, target/motion.name, None, 6))
        lines = []
        for row in rows:
            pair = []
            for stem in row.split('\t'):
                src = (folder/(stem+'.avif')).resolve()
                if src not in names:
                    blob = src.read_bytes()
                    key = sha256(blob).hexdigest()[:16]
                    dest = textures/(key+'.avif')
                    if dest.exists():
                        if dest.read_bytes() != blob:
                            raise ValueError('texture name collision')
                    else:
                        dest.write_bytes(blob)
                    names[src] = textures/key
                pair.append(os.path.relpath(names[src], target))
            lines.append('\t'.join(pair))
        (target/table.name).write_text('\n'.join(lines)+'\n')
    for group in ('sky', 'hud'):
        (out/group).mkdir()
        for src in (root/group).iterdir():
            if src.suffix == '.rgba':
                work.append((src, out/group/(src.name+'.lzma'), None, 4))
            elif src.suffix in ('.sky', '.params'):
                shutil.copyfile(src, out/group/src.name)
    bundle_textures(out)
    work.sort(key=lambda job:job[0].stat().st_size, reverse=True)
    with ProcessPoolExecutor(jobs) as pool:
        sizes = list(pool.map(compress, work))
    print(f'{len(work)} verified streams, {sum(a for a,b in sizes):,} -> {sum(b for a,b in sizes):,} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, default=Path('dist'))
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    from pack import publish
    with tempfile.TemporaryDirectory(dir=args.dist) as tmp:
        out = Path(tmp)/'Games'
        out.mkdir()
        bake(args.dist/'Games', out, args.jobs)
        publish(out, args.dist/'compact/Games')
