"""Read-only audit of compact source assets and matching server data.

uv run --with numpy --with pillow python games/verify.py [--dist dist] [--strict]
Unused files are warnings unless --strict. Optional packs are checked when present.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
import lzma
import os
from pathlib import Path
import re
import struct
import sys
import time

import numpy as np
from PIL import AvifImagePlugin, Image

import effects
from compact import restore

ROOT = Path(__file__).resolve().parents[1]
TITLES = ('q3', 'cs', 'et', 'tfc')
SPAWNS = set('info_player_deathmatch info_player_start info_player_teamspawn '
             'team_CTF_redspawn team_CTF_bluespawn team_CTF_redplayer team_CTF_blueplayer'.split())


def check(ok, message):
    if not ok:
        raise ValueError(message)


def manifest():
    maps = {}
    for line in (ROOT / 'games/maps.tsv').read_text().splitlines():
        ident, game, name = line.split('\t')
        number = int(ident)
        check(str(number) == ident and 0 <= number < 256 * len(TITLES)
              and TITLES[number // 256] == game, f'invalid map ID: {line}')
        check(ident not in maps and name and name not in maps.values(), f'duplicate or empty: {line}')
        maps[ident] = name
    catalog = (ROOT / 'client/game_catalog.blood').read_text()
    pairs = re.findall(r'\((\d+),\s*"([^"]+)"\)', catalog)
    check(pairs == list(maps.items()), f'client catalog mismatch: {set(pairs) ^ set(maps.items())} (check order too)')
    server = (ROOT / 'server/game_process.blood').read_text()
    accepted = {str(int(title)*256+i)
                for titles, count in re.findall(r'([\d |]+)=>\s*map % 256 < (\d+)', server)
                for title in titles.split('|') for i in range(int(count))}
    check(maps and accepted == maps.keys(), f'server valid_map mismatch: {accepted ^ maps.keys()}')
    return maps


def unpack(path):
    decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    data = decoder.decompress(path.read_bytes(), max_length=(1 << 29) + 1)
    check(data and len(data) <= 1 << 29 and decoder.eof and not decoder.unused_data,
          f'{path.name}: invalid, oversized or trailing XZ data')
    return restore(data)


def atlas_path(folder, stem):
    compressed = folder/(stem+'.rgba.lzma')
    return compressed if compressed.exists() else folder/(stem+'.rgba')


def pixels(path):
    return unpack(path) if path.suffix == '.lzma' else path.read_bytes()


def collision(data):
    check(data and len(data) % 4 == 0, 'empty or truncated collision')
    words = np.frombuffer(data, '<u4')
    # Brush headers interleave variable numbers of four-float planes.
    mask = np.ones(len(words), dtype=bool)
    at = marks = 0
    while at < len(words):
        count = int(words[at])
        if count == 4 and len(words)-at > 16:
            four = words[at+1:at+17].view('<f4').reshape(4, 4)
            if (four == four[0]).all() and tuple(four[0, :3]) == (0, 0, 1) and four[0, 3] > 65536:
                marks += 4  # no brush: what those after it stop
        if count < 4 or count > (len(words)-at-1)//4:
            raise ValueError(f'bad brush size {count} at byte {4*at}')
        mask[at] = False
        at += 1 + count*4
    planes = words[mask].view('<f4').reshape(-1, 4)
    with np.errstate(all='ignore'):
        length = np.linalg.norm(planes[:, :3], axis=1)
        valid = (length > 0) & (length < 1e30) & (abs(planes[:, 3]) < 1e30*np.minimum(length, 1))
    check(valid.all(), f'invalid collision plane {valid.argmin()}')
    return len(planes)-marks


def entities(path):
    data = json.loads(path.read_bytes())
    check(isinstance(data, list) and data and isinstance(data[0], dict)
          and data[0].get('classname') == 'worldspawn', 'missing worldspawn')
    max_float = np.finfo("f").max.item()
    spawns = 0
    for i, entity in enumerate(data):
        check(isinstance(entity, dict) and 'classname' in entity
              and all(isinstance(v, str) for v in entity.values()), f'bad entity {i}')
        for field in ('origin', 'mins', 'maxs'):
            if field in entity:
                vector = entity[field].split()
                check(len(vector) == 3 and all(abs(float(v)) <= max_float for v in vector),
                      f'entity {i}: invalid {field}')
        if entity['classname'] in SPAWNS and entity.get('notfree') != '1' and entity.get('origin'):
            spawns += 1
    check(spawns, 'no usable player spawns')
    return spawns


def motion(folder, vertices, used):
    if not folder.name.startswith('player'):
        return
    if (folder/'rig.bin').exists():
        used.add(folder/'rig.bin')
        check((folder/'rig.bin').read_bytes()[:4] == b'CSR1', 'invalid player rig')
        return
    packed = folder/'motion.bin.lzma'
    used.add(packed)
    count = 49 if folder.parent.name == '0' else 32
    frames = np.frombuffer(unpack(packed), '<i2').reshape(count, len(vertices), 3)
    check(np.allclose(frames[0]/64, vertices[:, :3], atol=1/128, rtol=0),
          'motion frame zero differs from mesh')


def mesh(folder, root, used, warnings, spans):
    table = folder/'materials.tsv'
    path = folder/'mesh.bin'
    if path.exists():
        data = path.read_bytes()
    else:
        path = folder/'mesh.bin.lzma'
        data = unpack(path)
    used.update((path, table))
    rows = table.read_text().splitlines()
    check(data and len(data) % 96 == 0 and rows, 'empty materials or malformed mesh')
    vertices = np.frombuffer(data, '<f4').reshape(-1, 8)
    check(np.isfinite(vertices[:, :7]).all(), 'nonfinite vertex or UV')
    ids = vertices.view('<u4')[:, 7].reshape(-1, 3)
    check(ids.max() < len(rows), f'material {ids.max()} outside {len(rows)} rows')
    check((ids == ids[:, :1]).all(), 'mixed material IDs within triangle')
    unused = len(rows) - np.count_nonzero(np.bincount(ids[:, 0]))
    if unused:
        warnings.append(f'{folder.relative_to(root)}: {unused} unused materials')
    references = {}
    for i, row in enumerate(rows):
        stems = row.split('\t')
        check(len(stems) == 2 and all(stems), f'bad material {i}')
        for stem in stems:
            if stem.startswith('@'):
                check(re.fullmatch(r'@[0-9]+:[0-9]+', stem), 'malformed bank reference')
                spans.add(tuple(map(int, stem[1:].split(':'))))
                continue
            tex = Path(os.path.normpath(folder / (stem+'.avif')))
            check(not os.path.isabs(stem) and tex.is_relative_to(root), f'invalid texture path {stem}')
            references.setdefault(tex, i)
    used.update(references)
    for tex, i in references.items():
        if not tex.is_file():
            raise ValueError(f'material {i} missing {tex.relative_to(root)}')
    motion(folder, vertices, used)
    return len(ids)


def sky(folder, ident, used):
    desc, params = folder/f'{ident}.sky', folder/f'{ident}.params'
    w, h, key = desc.read_text().split()
    w, h = int(w), int(h)
    check(w > 0 and h > 0 and re.fullmatch('[0-9a-f]{64}', key), 'bad sky descriptor')
    atlas = atlas_path(folder, key)
    check(len(pixels(atlas)) == w*h*4, 'sky atlas size mismatch')
    used.update((desc, params, atlas))
    check(params.stat().st_size == 160, 'invalid sky parameter size')
    values = struct.unpack('<40f', params.read_bytes())
    side, _, layers, _ = values[:4]
    check(np.isfinite(values).all() and 0 <= side <= min(w/3, h/2)
          and layers in range(4), 'invalid sky parameters')
    for i in range(int(layers)):
        x, y, width, height = values[4+i*12:8+i*12]
        check(0 < x < x+width < w and 0 < y < y+height < h, 'sky layer outside atlas')


def sounds(path):
    data = (ROOT/'client/res/sounds.z').read_bytes() + path.read_bytes()
    keys = set()
    at = 0
    while at < len(data):
        size, channels, frames, count = struct.unpack_from('<BBIH', data, at)
        at += 8
        key = data[at:at+size].decode()
        at += size
        check(size and key not in keys and channels in (1, 2) and frames and count,
              f'invalid or duplicate sound {key}')
        keys.add(key)
        for _ in range(count):
            size, = struct.unpack_from('<H', data, at)
            at += 2 + size
            check(size and at <= len(data), f'empty or truncated packet in {key}')
    expected = {name for name, _, _ in effects.entries()}
    actual = {key for key in keys if re.match(r'(gun|fx)\d+_', key)}
    check(expected == actual, f'missing effects {sorted(expected-actual)}, extra {sorted(actual-expected)}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dist', type=Path, default=ROOT/'dist')
    parser.add_argument('--strict', action='store_true')
    parser.add_argument('--jobs', type=int, default=8)
    args = parser.parse_args()
    # Parallelise across files instead of launching a decoder pool per image.
    AvifImagePlugin.DEFAULT_MAX_THREADS = 1
    start = time.monotonic()
    root = args.dist.resolve()/'compact/Games'
    server = args.dist.resolve()/'server/Games'
    try:
        maps = manifest()
    except (ValueError, OSError) as exc:
        parser.error(f'map manifest: {exc}')
    errors, warnings, triangles, spawns = [], [], [], []
    used = set()
    spans = set()

    def map_data(path):
        ident = path.name
        folder = server/ident
        used.update((folder/'collision.bin', folder/'entities.json',
                     path/'collision.bin.lzma', path/'preview.jpg'))
        data = (folder/'collision.bin').read_bytes()
        check(unpack(path/'collision.bin.lzma') == data, 'client/server collision mismatch')
        planes = collision(data)
        spawns.append(entities(folder/'entities.json'))
        if 512 <= int(ident) < 768:
            used.update((folder/'surfaces.bin', folder/'et-places.bin', path/'et-places.bin', path/'surfaces.bin'))
            check((folder/'surfaces.bin').read_bytes() == (path/'surfaces.bin').read_bytes(), 'client/server ET surfaces mismatch')
            check((folder/'et-places.bin').read_bytes() == (path/'et-places.bin').read_bytes(), 'client/server ET places mismatch')
            check((folder/'surfaces.bin').stat().st_size == planes, 'ET surfaces do not match the collision')
        if 256 <= int(ident) < 512:
            from cszones import encode_zones
            zones = path/'cs-zones.bin'
            used.add(zones)
            check(zones.read_bytes() == encode_zones(folder/'entities.json'), 'movement zones mismatch')
            from cszones import surfaces
            used.update((folder/'cs-zones.bin',folder/'cs-materials.bin',*(server/f'cs-rig{i}.bin' for i in range(1, 9))))
            check((folder/'cs-zones.bin').read_bytes() == zones.read_bytes(), 'server CS zones mismatch')
            check((folder/'cs-materials.bin').read_bytes() == surfaces(folder/'entities.json'), 'CS materials mismatch')
            check(all((server/f'cs-rig{i}.bin').read_bytes()[:4] == b'CSR1' for i in range(1, 9)), 'CS player rig mismatch')
        if int(ident) >= 768:
            from cszones import encode_zones, surfaces
            used.update((path/'cs-zones.bin',path/'cs-materials.bin',folder/'cs-zones.bin',folder/'cs-materials.bin'))
            check((path/'cs-zones.bin').read_bytes() == encode_zones(folder/'entities.json'), 'TFC movement zones mismatch')
            check((path/'cs-materials.bin').read_bytes() == surfaces(folder/'entities.json'), 'TFC materials mismatch')
        with Image.open(path/'preview.jpg', formats=['JPEG']) as image:
            image.load()

    def audit(path):
        try:
            if path == args.dist.resolve()/'Games/effects.z':
                sounds(path)
            elif path.suffix == '.sky':
                sky(path.parent, path.stem, used)
            elif path.parent == server:
                map_data(root/path.name)
            elif path.suffix == '.avif':
                if not path.is_file():
                    return  # Missing references are reported with their material above.
                with Image.open(path, formats=['AVIF']) as image:
                    image.load()
            elif path.name.endswith(('.rgba', '.rgba.lzma')):
                if path.parent.name == 'sky':
                    check(sha256(pixels(path)).hexdigest() == path.name.split('.')[0], 'sky digest mismatch')
                else:
                    check(len(pixels(path)) == 512*512*4, 'bad HUD atlas size')
            else:
                triangles.append(mesh(path, root, used, warnings, spans))
        except Exception as exc:
            errors.append(f'{path.relative_to(args.dist.resolve())}: {exc}')

    jobs = [root/ident for ident in maps]
    for game, (players, guns) in enumerate(zip((1, 2, 5, 10), (9, 28, 24, 25))):
        folder = root/'actors'/str(game)
        for prefix, count in [('player', players), ('gun', guns)]:
            jobs.extend(folder/f'{prefix}{i+1}' for i in range(count))
        if folder.exists():
            jobs.extend(p for p in folder.iterdir() if re.fullmatch(r'(item|missile)\d+(_\d+)?', p.name))
        if (root/'hud').exists():
            used.add(atlas_path(root/'hud', str(game)))
    with ThreadPoolExecutor(args.jobs) as pool:
        extra = [server/ident for ident in maps] + [args.dist.resolve()/'Games/effects.z']
        if (root/'sky').exists():
            extra.extend(root/'sky'/f'{ident}.sky' for ident in maps)
        list(pool.map(audit, jobs + extra))
        images = [p for p in used if p.name.endswith(('.avif', '.rgba', '.rgba.lzma'))]
        list(pool.map(audit, images))
        if spans:
            bank = root/'textures.bin'
            used.add(bank)
            try:
                blob = bank.read_bytes()
                end = 0
                for pos, size in sorted(spans):
                    check(pos == end and size > 0 and pos+size <= len(blob), 'invalid bank layout')
                    end += size
                check(end == len(blob), 'trailing texture bank data')
                def image_range(span):
                    pos, size = span
                    with Image.open(BytesIO(blob[pos:pos+size]), formats=['AVIF']) as image:
                        image.load()
                list(pool.map(image_range, spans))
            except Exception as exc:
                errors.append(f'textures.bin: {exc}')
    # A malformed mesh or descriptor can hide live references. Never recommend
    # cleaning those files until the entire reference graph has been read.
    complete = not errors
    for folder in (root, server):
        for path in folder.rglob('*'):
            if path.is_symlink():
                errors.append(f'unexpected symlink {path}')
            elif complete and path.is_file() and path not in used:
                warnings.append(f'unreferenced {path.relative_to(args.dist.resolve())}')
            elif path.is_dir() and path.parent == folder and path.name.isdigit() and path.name not in maps:
                errors.append(f'unlisted map {path}')
    for message in sorted(warnings):
        print('warning:', message, file=sys.stderr)
    for message in sorted(errors):
        print('error:', message, file=sys.stderr)
    print(f'{len(spawns)}/{len(maps)} maps, {sum(spawns)} spawns, {len(triangles)}/{len(jobs)} meshes, '
          f'{sum(triangles):,} triangles, {len(images)+len(spans)} textures, {len(warnings)} warnings, '
          f'{len(errors)} errors in {time.monotonic()-start:.2f}s')
    return int(bool(errors or (args.strict and warnings)))


if __name__ == '__main__':
    sys.exit(main())
