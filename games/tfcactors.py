"""Team colours of the Fortress buildings."""
import colorsys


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
