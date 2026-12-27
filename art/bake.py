"""Packs every picture the app uses into client/res/art.rgba and writes client/art.blood, which says where each one is.
Run: uv run --with pillow --with resvg-py art/bake.py"""
import glob, io, os, re, sys
import resvg_py
from PIL import Image
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
from icons import DEFS, ICONS
W, H = 1024, 768
code = ''.join(open(f).read() for f in glob.glob(f'{here}/../client/*.blood') if not f.endswith('art.blood'))
def svg(s, w, h=None): return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=s, width=w, height=h or w)))).convert('RGBA')
items = []
for n, (pt, view, body) in ICONS.items():
    # Drawn at four times the size and brought down, which keeps thin lines even.
    items.append((n, svg(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {view} {view}" width="{view}" height="{view}">{DEFS}{body}</svg>', pt * 8).resize((pt * 2, pt * 2), Image.LANCZOS)))
logo = open(f'{here}/logo.svg').read()
def recolour(s, table):
    for a, b in table: s = re.sub(a, b, s, flags=re.I)
    return s
old = svg(logo, 1024)
def tone(im, f):
    px = im.load(); out = Image.new('RGBA', im.size); q = out.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b, a = px[x, y]
            if a: q[x, y] = f(x / im.width, y / im.height, r, g, b) + (a,)
    return out
def classic(x, y, r, g, b):
    l = (r * .3 + g * .59 + b * .11) / 255
    ear = ((x - .195) ** 2 + (y - .525) ** 2) ** .5 < .2
    band = r > 120 and abs(r - b) < 90
    if ear and not band: return (int(40 + 90 * l), int(110 + 130 * l), int(50 + 90 * l))
    return tuple(int(v) for v in ((30 + 165 * l), (42 + 168 * l), (74 + 160 * l)))
c = tone(old.resize((512, 512), Image.LANCZOS), classic)
items += [('logo', c.resize((44, 44), Image.LANCZOS)), ('logo_big', c.resize((128, 128), Image.LANCZOS))]
def faint(im, k, tint=None):
    out = im.copy(); out.putalpha(im.getchannel('A').point(lambda v: int(v * k))); return out
items.append(('water', faint(tone(old.resize((512, 512), Image.LANCZOS), lambda x, y, r, g, b: (150, 160, 190) if not (((x - .195) ** 2 + (y - .525) ** 2) ** .5 < .2 and r < 120) else (150, 190, 160)), .30).resize((240, 240), Image.LANCZOS)))
tile = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 110 100"><defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#d9d9de"/></linearGradient></defs><path d="M44 0 H104 L82 72 Q77 88 58 90 H4 Z" fill="url(#g)"/><path d="M104 14 L83 76 Q78 90 58 92 H4" fill="none" stroke="#b9bac0" stroke-width="1.4"/></svg>'
items.append(('water_chat', faint(svg(tile, 220, 200), .8)))
for f in sorted(glob.glob(f'{here}/flags/*.png')):
    items.append(('flag_' + os.path.basename(f)[:2], Image.open(f).convert('RGBA').resize((42, 28), Image.LANCZOS)))
best = {}
for f in glob.glob(f'{here}/original/*.png'):
    m = re.match(r'(\d+)x(\d+)_(.+)\.png', os.path.basename(f))
    if not m: best[os.path.basename(f)[:-4]] = (16, f); continue
    s = int(m[1])
    if s <= 32 and s > best.get(m[3], (0,))[0]: best[m[3]] = (s, f)
for n, (s, f) in sorted(best.items()):
    if f'"o_{n}"' in code: items.append(('o_' + n, Image.open(f).convert('RGBA').resize((36, 36), Image.LANCZOS)))
for name in ("q3", "cs", "et", "tfc"):
    items.append(("fun_" + name, Image.open(f"{here}/fun/{name}.png").convert("RGBA")))

sheet = Image.new('RGBA', (W, H)); x = y = 2; row = 0; rows = []
for n, im in sorted(items, key=lambda i: -i[1].height):
    if x + im.width + 2 > W: x = 2; y += row + 2; row = 0
    assert y + im.height < H, 'the sheet is full'
    sheet.paste(im, (x, y)); rows.append((n, x, y, im.width, im.height)); x += im.width + 2; row = max(row, im.height)
b = bytearray(sheet.tobytes())
import numpy as np
a = np.frombuffer(bytes(b), np.uint8).reshape(H, W, 4).astype(np.uint16); a[..., :3] = (a[..., :3] * a[..., 3:] + 127) // 255
import zlib; z = zlib.compressobj(9, zlib.DEFLATED, -15); open(f'{here}/../client/res/art.z', 'wb').write(z.compress(a.astype(np.uint8).tobytes()) + z.flush()); sheet.save(f'{here}/sheet.png')
rows.sort()
with open(f'{here}/../client/art.blood', 'w') as o:
    o.write('/// Where each picture is on the art sheet. Written by art/bake.py.\nnamespace art\n\n')
    o.write(f'pub const PLACES: [(str, u32, u32, u32, u32); {len(rows)}] = [\n' + ''.join(f'    ("{n}", {x}, {y}, {w}, {h}),\n' for n, x, y, w, h in rows) + ']\n')
    o.write('''
/// Left, top, width and height of the picture called `name`, in pixels.
pub fn find(name: str) -> (u32, u32, u32, u32) {
    let (a, b) = (0u64, PLACES.len())
    while a < b {
        let m = (a + b) / 2
        if PLACES[m].0 == name { return (PLACES[m].1, PLACES[m].2, PLACES[m].3, PLACES[m].4) }
        if PLACES[m].0 < name { a = m + 1 } else { b = m }
    }
    (0, 0, 0, 0)
}
''')
print(len(rows), 'pictures, down to row', y + row)
