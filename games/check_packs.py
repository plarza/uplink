"""Validate the complete unified Games tree before pinning a release."""
from hashlib import sha256
from io import BytesIO
import lzma
from pathlib import Path
import re
import struct
import sys

import numpy as np
from PIL import AvifImagePlugin, Image

from compact import restore
import effects

AvifImagePlugin.DEFAULT_MAX_THREADS = 1
ROOT = Path(__file__).resolve().parents[1]


def require(condition, label):
    if not condition:
        raise ValueError(f'Invalid Fun asset: {label}')


def decode(path):
    return restore(lzma.decompress(path.read_bytes()))


def image(source, fmt):
    with Image.open(source) as im:
        require(im.format == fmt, source)
        im.load()


def clips(data):
    keys = set()
    pos = 0
    while pos < len(data):
        width, channels, frames, count = struct.unpack_from('<BBIH', data, pos)
        pos += 8
        key = data[pos:pos+width].decode('ascii')
        pos += width
        require(width and channels in (1, 2) and frames and count and key not in keys, key)
        keys.add(key)
        for _ in range(count):
            size, = struct.unpack_from('<H', data, pos)
            pos += 2 + size
            require(size and pos <= len(data), key)
    return keys


def check(root, full=False):
    games = root / 'Games'
    for path in games.rglob('*'):
        require(not path.is_symlink() and (path.is_dir() or path.is_file()), path)
    maps = {line.split()[0] for line in (ROOT/'games/maps.tsv').read_text().splitlines()}
    require({p.name for p in games.iterdir() if p.is_dir() and p.name.isdigit()} == maps, 'maps')
    skies = {}
    models = {games / ident for ident in maps}
    for ident in sorted(maps):
        folder = games / ident
        image(folder/'preview.jpg', 'JPEG')
        require(decode(folder/'collision.bin.lzma') ==
                (ROOT/'dist/server/Games'/ident/'collision.bin').read_bytes(), folder)
        w, h, digest = (games/'sky'/f'{ident}.sky').read_text().split()
        require(re.fullmatch('[a-f0-9]{64}', digest), digest)
        require((games/'sky'/f'{ident}.params').stat().st_size > 0, ident)
        if digest not in skies:
            sky = decode(games/'sky'/f'{digest}.rgba.lzma')
            require(len(sky) == int(w)*int(h)*4 and sha256(sky).hexdigest() == digest, digest)
            skies[digest] = (w, h)
        require(skies[digest] == (w, h), ident)
    for game, count in enumerate((23, 8, 5, 10)):
        hud = decode(games/'hud'/f'{game}.rgba.lzma')
        require(len(hud) == 512*512*4, game)
        # Mirror the renderer's extended-atlas probes.
        if full and game == 0:
            require(hud[(64*512+7*64)*4] == 255, 'Quake HUD')
        if full and game == 3:
            require(hud[(7*64*512+6*64)*4] != 0, 'TFC sights')
        actors = games/'actors'/str(game)
        for n in range(1, count+1):
            image(games/'faces'/str(game)/f'{n}.png', 'PNG')
            models.add(actors/f'player{n}')
        for n in range(1, len(list(effects.sounds.values())[game].split())+1):
            models.add(actors/f'gun{n}')
    expected = b''.join(effects.encode(key, (ROOT/'dist/Games/sounds'/game/(stem+'.opus')).read_bytes())
                        for key, game, stem in effects.entries())
    audio = (games/'effects.z').read_bytes()
    require(audio.startswith(expected), 'effects.z')
    keys = clips(audio)
    if full or len(audio) > len(expected):
        require({'fx0_hit', 'fx1_loud4'} <= keys and len(keys) >= len(clips(expected))+79, 'extended audio')
    for game, count in enumerate((9, 28, 24, 18)):
        actors = games/'actors'/str(game)
        prefix = 'view' if game == 1 else 'arm'
        if full or any(actors.glob(prefix+'[0-9]*')):
            models.update(actors/f'{prefix}{n}' for n in range(1, count+1))
    folders = {f.parent for f in games.rglob('materials.tsv')}
    require(models <= folders, models - folders)
    require(folders == {f.parent for f in games.rglob('mesh.bin.lzma')}, 'mesh tables')
    spans, external = set(), set()
    for folder in sorted(folders):
        rows = (folder/'materials.tsv').read_text().splitlines()
        mesh = decode(folder/'mesh.bin.lzma')
        require(mesh and len(mesh)%96 == 0 and
                np.frombuffer(mesh, '<u4').reshape(-1, 8)[:,7].max() < len(rows), folder)
        if (folder/'rig.bin').exists():
            require((folder/'rig.bin').read_bytes()[:4] == b'CSR1', folder)
        elif folder.name.startswith('player'):
            motion = decode(folder/'motion.bin.lzma')
            require(len(motion) == len(mesh)//32*6*(49 if folder.parent.name == '0' else 32), folder)
        first = re.fullmatch(r'(arm|view)\d+', folder.name)
        if first:
            rig = 'rig.lzma' if first[1] == 'arm' else 'studio.lzma'
            require(lzma.decompress((folder/rig).read_bytes()), folder)
        for row in rows:
            pair = row.split('\t')
            require(len(pair) == 2, folder)
            for stem in pair:
                if first and re.fullmatch(r'\.\./(arms|studio)/[a-f0-9]{64}', stem):
                    external.add(folder.parent/(stem[3:]+'.avif'))
                else:
                    require(re.fullmatch(r'@\d+:\d+', stem), (folder, stem))
                    spans.add(tuple(map(int, stem[1:].split(':'))))
    for path in external:
        image(path, 'AVIF')
    bank = (games/'textures.bin').read_bytes()
    end = 0
    seen = set()
    for offset, size in sorted(spans):
        require(offset == end and size > 0, offset)
        end += size
        blob = bank[offset:end]
        digest = sha256(blob).digest()
        require(digest not in seen, offset)
        seen.add(digest)
        image(BytesIO(blob), 'AVIF')
    require(end == len(bank) and spans, 'texture bank coverage')
    print(f'{len(maps)} maps, {len(folders)} meshes, {len(spans)} unique textures, '
          f'{len(external)} first-person textures, {len(keys)} clips OK', flush=True)


if __name__ == '__main__':
    check(Path(sys.argv[1]), '--full' in sys.argv)
