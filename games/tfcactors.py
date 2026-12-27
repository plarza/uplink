"""Extra non-selectable poses for the Fortress model bank."""
import colorsys
from struct import unpack_from

import numpy as np
import goldactors
import goldmotion
import items


def feign(root):
    data = (goldactors.ROOT / 'tfc/tfc/models/player/spy/spy.mdl').read_bytes()
    header = unpack_from('<18i', data, 140)
    offsets = (header[7] + i * 176 for i in range(header[6]))
    seq = next(i for i in offsets if data[i:i+32].partition(b'\0')[0] == b'die_backwards1')
    points, bones, order = goldmotion.geometry(data, header)
    matrices = goldmotion.skeleton(data, header, *goldmotion.sequence(data, header, seq, False))[-1]
    pos = (np.einsum('nij,nj->ni', matrices[bones,:3,:3], points) + matrices[bones,:3,3])[order]
    groups = goldactors.load(3, 'spy', True)
    first = 0
    for _, vertices in groups:
        vertices[:,:3] = pos[first:first+len(vertices)]
        first += len(vertices)
    assert first == len(pos) and np.ptp(pos[:, 2]) < 24
    items.write(root, 3, 'player11', groups)
    return np.ptp(pos, axis=0)


def remap(image, top, bottom):
    """PaletteHueReplace: entries 160 to 191 take one hue, 192 to 223 the other."""
    image = image.copy()
    palette = image.getpalette()
    for low, colour in ((160, top), (192, bottom)):
        for i in range(low, low + 32):
            _, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in palette[3*i:3*i+3]))
            palette[3*i:3*i+3] = [int(c * 255) for c in colorsys.hsv_to_rgb(colour / 255, s, v)]
    image.putpalette(palette)
    return image


def team(groups, top, bottom):
    """The first texture of every building is its DM_Base."""
    image, points = groups[0]
    return [(remap(image, top, bottom), points), *groups[1:]]
