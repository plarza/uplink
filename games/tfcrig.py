"""Team Fortress players and the weapons they carry, as original Studio data.

The file is csrig's, so one renderer poses both games. Ten hold slots take
the ten animation sets the retail weapons deploy with, in the order that
wire.tfc_hold expects. Aims blend two pitches where Counter-Strike has nine.
"""
import hashlib
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import compact
import csrig
from goldactors import ROOT

CLASSES = "scout sniper soldier demo medic hvyweapon pyro spy engineer civilian".split()
HOLDS = "onehanded shotgun mp5 rpg egon autosniper medkit knife crowbar ac".split()
# csrig's twenty-one base slots, filled from the sequences TFC plays.
BASE = """look_idle crouch_idle walk2handed run2 crawl jump long_jump swim treadwater
look_idle look_idle die_simple die_backwards die_forwards headshot gutshot die_spin die_spin die_backwards
die_forwards die_backwards1""".split()
HELD = "crowbar smallshotgun shotgun nailgun snailgun srpg glauncher glauncher mini sniper sniper egon rpg spygun knife 9mmhandgun spanner medkit".split()


def rig(path):
    data, h = csrig.load(path)
    # The Civilian's simpler skeleton names its forearms as arm joints.
    anchors = csrig.ANCHORS
    if anchors[2] not in csrig.names(data, h):
        anchors = ["Bip01 R Hand", "Bip01 L Hand", "Bip01 R Arm2", "Bip01 L Arm2"]
    was = csrig.BASE, csrig.HOLDS, csrig.ANCHORS
    csrig.BASE, csrig.HOLDS, csrig.ANCHORS = BASE, HOLDS, anchors
    try:
        return csrig.rig(data, h)
    finally:
        csrig.BASE, csrig.HOLDS, csrig.ANCHORS = was


def bake(actors):
    pool = actors/'studio'
    pool.mkdir(parents=True, exist_ok=True)

    def save(image):
        rgba = image.convert('RGBA')
        tag = hashlib.sha256(rgba.tobytes()+struct.pack('<II', *image.size)).hexdigest()
        path = pool/(tag+'.avif')
        if not path.exists():
            rgba.save(path, quality=96, subsampling='4:4:4', speed=8, max_threads=1)
        return '../studio/'+tag

    white = save(Image.new('RGB', (1, 1), 'white'))

    def write(folder, mesh, paints):
        folder.mkdir(parents=True, exist_ok=True)
        (folder/'materials.tsv').write_text(''.join(f'{p}\t{white}\n' for p in paints))
        (folder/'mesh.bin.lzma').write_bytes(compact.encode(mesh.tobytes()))

    models = ROOT/'tfc/tfc/models'
    for n, name in enumerate(CLASSES, 1):
        path = models/f'player/{name}/{name}.mdl'
        write(actors/f'player{n}', *csrig.meshes(*csrig.load(path), save))
        (actors/f'player{n}/rig.bin').write_bytes(rig(path))
    for n, name in enumerate(HELD, 1):
        data, h = csrig.load(models/f'p_{name}.mdl')
        mesh, paints = csrig.meshes(data, h, save)
        normal = mesh.view('<u4')[:, 6]
        axes = np.stack([((normal >> s & 1023).astype(int) ^ 512)-512 for s in (0, 10, 20)], 1)/511
        rest = csrig.held(data, h)
        for b in np.unique(mesh[:, 5]).astype(int):
            pick = mesh[:, 5] == b
            anchor, m = rest[b]
            mesh[pick, :3] = mesh[pick, :3] @ m[:3, :3].T+m[:3, 3]
            normal[pick] = csrig.pack_normal(axes[pick] @ m[:3, :3].T)
            mesh[pick, 5] = 56+anchor
        write(actors/f'held{n}', mesh, paints)


if __name__ == '__main__':
    bake(Path(sys.argv[1]))
