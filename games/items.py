"""Offline world pickup and projectile compiler.

uv run --with numpy --with pillow python games/items.py OUTPUT
main(OUTPUT) writes OUTPUT/<game>/{item<kind>,missile<weapon>}/ in the actor
format. Draw as centered, Z-up actors at unit scale. A suffix _<Prize.value>
selects a variant when available. No other actor directories are replaced.

Uses frame zero and static diffuse materials. The opaque actor pass cannot do
additive blending, environment animation or camera-facing sprites. Bake bright
cutouts and crossed sprite planes instead. TFC darts share the nail model.
"""
import argparse
import lzma
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image

import goldactors
from idactors import Actor, Q3
from idworld import ROOT, diffuse, picture
from pack import publish


def write(root, game, key, groups):
    points = np.concatenate([v for _, v in groups])
    if len(points) % 3 or not np.isfinite(points).all():
        raise ValueError((game, key))
    mesh = np.full((len(points), 8), 0.5, '<f4')
    xyz = points[:, :3]
    mesh[:, :3] = xyz - (xyz.max(0) + xyz.min(0)) / 2
    mesh[:, 3:5] = points[:, 3:]
    options = dict(quality=80, speed=8, max_threads=1, subsampling='4:4:4')
    with TemporaryDirectory(dir=root) as work:
        stage = Path(work) / key
        stage.mkdir()
        Image.new('RGB', (1, 1), 'white').save(stage / 'white.avif', **options)
        with (stage / 'materials.tsv').open('w') as table:
            start = 0
            for i, (image, vertices) in enumerate(groups):
                end = start + len(vertices)
                mesh.view('<u4')[start:end, 7] = i
                start = end
                image.convert('RGBA').save(stage / f'tex{i}.avif', **options)
                print(f'tex{i}\twhite', file=table)
        with lzma.open(stage / 'mesh.bin.lzma', 'wb', preset=0) as stream:
            stream.write(mesh.tobytes())
        publish(stage, root / str(game) / key)


def cutout(image, threshold):
    rgba = image.convert('RGBA')
    brightness = np.asarray(rgba)[:, :, :3].max(axis=2)
    rgba.putalpha(Image.fromarray(np.where(brightness >= threshold, 255, 0).astype('u1')))
    return rgba


def surfaces(actor):
    groups = []
    for shader, parts in actor.parts.items():
        shader = shader.lstrip('/')
        program = actor.shaders.get(re.sub(r'\.(tga|jpg)$', '', shader), '')
        image = diffuse(actor.files, shader, program)
        if image is None:
            raise ValueError(f'missing item shader {shader!r}')
        # Leave the health cross and armor shard visible behind the shell.
        if '_sphere.' in shader or shader.endswith('/health/mega1.tga'):
            # Each reflection map has a different exposure. Retain its
            # brightest eighth, even on the dark armor shard texture.
            brightness = np.asarray(image.convert('RGB')).max(axis=2)
            image = cutout(image, np.quantile(brightness, 7 / 8))
        elif '/rockfl' in shader:
            image = cutout(image, 32)
        groups.append((image, np.concatenate(parts)))
    return groups


def sprite(files, path, radius):
    uv = np.array([[0, 0], [0, 1], [1, 1], [0, 0], [1, 1], [1, 0]])
    xy = (uv * 2 - 1) * radius
    plane = np.column_stack((xy, np.zeros(len(uv))))
    vertices = np.concatenate([np.column_stack((np.roll(plane, i, axis=1), uv))
                               for i in range(3)])
    return [(cutout(picture(files, path), 32), vertices)]


def quake(root):
    import q3icons
    q3icons.bake(root)
    for kind, weapon in enumerate(Q3, 1):
        actor = Actor('q3')
        actor.weapon('q3', weapon)
        write(root, 0, f'item{kind}', surfaces(actor))
    models = {'75': 'holdable/teleporter', '76': 'holdable/medkit',
              '65': 'armor/armor_red', '65_50': 'armor/armor_yel',
              '71': 'armor/shard', '69': 'ammo/rocketam'}
    for kind, size in [('64_5', 'small'), ('64', 'medium'), ('64_50', 'large'), ('70', 'mega')]:
        models[kind] = f'health/{size}_cross'
    for kind, power in zip((66, 67, 68, 72, 73, 74), 'quad haste invis regen flight enviro'.split()):
        models[str(kind)] = 'instant/' + power
    for kind, ammo in enumerate('machinegun shotgun grenade rocket lightning railgun plasma bfg'.split(), 2):
        models[f'69_{kind}'] = f'ammo/{ammo}am'
    for key, model in models.items():
        actor = Actor('q3')
        path = 'models/powerups/' + model
        actor.model(path + '.md3')
        if model.startswith('instant/'):
            actor.model(path + '_ring.md3')
        elif model.endswith('_cross'):
            actor.model(path.removesuffix('_cross') + '_sphere.md3')
        elif model == 'armor/shard':
            actor.model(path + '_sphere.md3')
        write(root, 0, 'item' + key, surfaces(actor))
    for weapon, model in [(4, 'grenade1'), (5, 'rocket/rocket')]:
        actor = Actor('q3')
        actor.model(f'models/ammo/{model}.md3')
        write(root, 0, f'missile{weapon}', surfaces(actor))
    write(root, 0, 'missile8', sprite(actor.files, 'sprites/plasmaa.jpg', 16))
    write(root, 0, 'missile9', sprite(actor.files, 'models/weaphits/bfg01.jpg', 16))


def enemy_territory(root):
    models = {
        'item64': 'multiplayer/medpack/medpack_pickup',
        'item69': 'multiplayer/ammopack/ammopack_pickup',
        'missile5': 'ammo/rocket/rocket', 'missile8': 'multiplayer/mortar/mortar_shell',
        'missile9': 'ammo/grenade1', 'missile17': 'multiplayer/dynamite/dynamite',
        'missile18': 'multiplayer/landmine/landmine', 'missile19': 'multiplayer/satchel/satchel_world',
        'missile23': 'multiplayer/smokegrenade/smokegrenade',
        'missile24': 'multiplayer/kar98/v_kar98_scope',
    }
    for key, model in models.items():
        actor = Actor('et')
        skin = actor.skin('models/multiplayer/satchel/satchel_allied.skin') if key == 'missile19' else None
        actor.model(f'models/{model}.md3', skin=skin)
        write(root, 2, key, surfaces(actor))


def medkit(work):
    # Studio v10 places the textures and skin table of w_medkit in a
    # companion MDL. Rebase its absolute offsets for the actor reader.
    folder = ROOT / 'tfc/valve/models'
    body = bytearray((folder / 'w_medkit.mdl').read_bytes())
    textures = bytearray((folder / 'w_medkitt.mdl').read_bytes())
    n, table, data, refs, skins, index = struct.unpack_from('<6i', textures, 180)
    base = len(body)
    struct.pack_into('<6i', body, 180, n, table + base, data + base, refs, skins, index + base)
    for i in range(n):
        offset = table + i * 80 + 76
        pixel, = struct.unpack_from('<i', textures, offset)
        struct.pack_into('<i', textures, offset, pixel + base)
    path = Path(work) / 'w_medkit.mdl'
    path.write_bytes(body + textures)
    return goldactors.load(3, str(path.with_suffix('')), False)


def main(output):
    root = Path(output)
    root.mkdir(parents=True, exist_ok=True)
    quake(root)
    for weapon, model in [(9, 'w_hegrenade'), (27, 'w_flashbang'), (28, 'w_smokegrenade')]:
        write(root, 1, f'missile{weapon}', goldactors.load(1, model, False))
    enemy_territory(root)
    with TemporaryDirectory() as work:
        write(root, 3, 'item64', medkit(work))
    valve = ROOT / 'tfc/valve/models'
    models = {
        'item65': 'r_armor', 'item65_50': 'g_armor', 'item66': 'quad',
        'item68': 'invis', 'item69': 'backpack',
        'missile4': 'nail', 'missile5': 'nail', 'missile6': str(valve / 'rpgrocket'),
        'missile7': 'pipebomb', 'missile8': 'pipebomb', 'missile13': str(valve / 'rpgrocket'),
        'missile14': 'nail', 'missile16': 'nail', 'missile19': str(valve / 'grenade'),
        'missile20': 'conc_grenade', 'missile21': 'mirv_grenade', 'missile22': 'napalm',
        'missile23': 'emp_grenade', 'missile24': 'caltrop', 'missile25': 'spy_grenade',
    }
    for key, model in models.items():
        write(root, 3, key, goldactors.load(3, model, False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    main(parser.parse_args().output)
