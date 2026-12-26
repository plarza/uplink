"""Draws assets/Uplink.icns. Run: uv run --with pillow --with resvg-py --with numpy art/appicon.py"""
import io, os, re, subprocess, sys
import resvg_py
from PIL import Image
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
logo = open(f'{here}/logo.svg').read()
def svg(s, w): return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=s, width=w, height=w)))).convert('RGBA')
# The glass of the window, as a button one could press: Aero blue, a hard line of light half way, a pale rim.
base = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><defs>
<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#e9f3fd"/><stop offset=".5" stop-color="#a9cdf3"/><stop offset=".5" stop-color="#7fb2ea"/><stop offset="1" stop-color="#cfe6fb"/></linearGradient>
<linearGradient id="r" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset="1" stop-color="#fff" stop-opacity=".45"/></linearGradient>
<radialGradient id="w" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#fff" stop-opacity=".9"/><stop offset=".7" stop-color="#fff" stop-opacity=".5"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient></defs>
<rect x="100" y="100" width="824" height="824" rx="186" fill="url(#g)" stroke="#33507a" stroke-width="5"/><rect x="109" y="109" width="806" height="806" rx="178" fill="none" stroke="url(#r)" stroke-width="10"/><circle cx="512" cy="512" r="390" fill="url(#w)"/></svg>'''
im = svg(base, 1024); face = svg(logo, 600)
px = face.load(); out = Image.new('RGBA', face.size); q = out.load()
for y in range(600):
    for x in range(600):
        r, g, b, a = px[x, y]
        if not a: continue
        l = (r * .3 + g * .59 + b * .11) / 255
        ear = ((x / 600 - .195) ** 2 + (y / 600 - .525) ** 2) ** .5 < .2 and not (r > 120 and abs(r - b) < 90)
        q[x, y] = ((int(40 + 90 * l), int(120 + 130 * l), int(50 + 90 * l)) if ear else tuple(int(v) for v in (24 + 150 * l, 38 + 154 * l, 74 + 150 * l))) + (a,)
im.alpha_composite(out, (212, 212)); os.makedirs(f'{here}/../assets', exist_ok=True); im.save(f'{here}/../assets/icon.png')
d = f'{here}/../deps/build/Uplink.iconset'; os.makedirs(d, exist_ok=True)
for s in (16, 32, 128, 256, 512):
    for k in (1, 2): im.resize((s * k, s * k), Image.LANCZOS).save(f'{d}/icon_{s}x{s}{"@2x" if k == 2 else ""}.png')
subprocess.run(['iconutil', '-c', 'icns', d, '-o', f'{here}/../assets/Uplink.icns'], check=True)
