"""Makes the disk image people download: the app beside Applications, on a picture that says what to do.
Run: uv run --with dmgbuild --with pillow art/dmg.py Uplink.app Uplink.dmg"""
import os, sys, tempfile
import dmgbuild
from PIL import Image, ImageDraw
app, out = map(os.path.abspath, sys.argv[1:3]); here = os.path.dirname(os.path.abspath(__file__)); W, H = 560, 360
def paint(k):
    im = Image.new('RGB', (W * k, H * k)); d = ImageDraw.Draw(im)
    for y in range(H * k):
        t = y / (H * k); d.line([(0, y), (W * k, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip((0xe4, 0xf0, 0xfc), (0xb4, 0xd5, 0xf7))))
    x, y, s = W / 2 * k, 176 * k, 11 * k
    d.polygon([(x - 3 * s, y - s), (x + s * .4, y - s), (x + s * .4, y - 2.3 * s), (x + 3 * s, y), (x + s * .4, y + 2.3 * s), (x + s * .4, y + s), (x - 3 * s, y + s)], fill=(0x5b, 0x90, 0xd8), outline=(0x1a, 0x4a, 0x86), width=k)
    return im
t = tempfile.mkdtemp(); paint(1).save(f'{t}/b.png', dpi=(72, 72)); paint(2).save(f'{t}/b@2x.png', dpi=(144, 144))
if os.path.exists(out): os.remove(out)
dmgbuild.build_dmg(out, 'Uplink', settings=dict(files=[app], symlinks={'Applications': '/Applications'}, icon=f'{here}/../assets/Uplink.icns', background=f'{t}/b.png',
    icon_locations={'Uplink.app': (140, 176), 'Applications': (420, 176)}, window_rect=((240, 240), (W, H)), icon_size=112, text_size=13, format='ULFO', filesystem='APFS',
    show_status_bar=False, show_tab_view=False, show_toolbar=False, show_pathbar=False, show_sidebar=False, default_view='icon-view'))
