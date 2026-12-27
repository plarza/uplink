"""Compile supplied BSP skies into shared, upload-ready RGBA atlases.

sky.py OUT writes OUT/<map>.sky, <map>.params and the atlases they name.
"""
import hashlib
import re
import struct
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

import goldworld
import idworld

SIDES = ("rt", "lf", "bk", "ft", "up", "dn")


def gold(game, name):
    mod = goldworld.ROOT / goldworld.MODS[game]
    if game == "cs" and not (mod / f"maps/{name}.bsp").exists():
        mod = goldworld.ROOT / "retail/cs16/client-v25/cstrike"
    with (mod / f"maps/{name}.bsp").open("rb") as bsp:
        version, offset, size = struct.unpack("<iii", bsp.read(12))
        assert version == 30
        bsp.seek(offset)
        world = bsp.read(size).decode("latin1").split("}", 1)[0]
    sky = dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', world)).get("skyname", "desert").lower()
    _, images = goldworld.archives(mod)
    faces = []
    for side in SIDES:
        with Image.open(images[sky + side]) as image:
            faces.append(image.convert("RGB").convert("RGBA"))
    return faces, 0, []


def stage_info(stage):
    # tcMod operations compose in source order. Scale after scroll scales velocity too.
    sx, sy, vx, vy = 1, 1, 0, 0
    for op, x, y in re.findall(r"tcmod\s+(scale|scroll)\s+(\S+)\s+(\S+)", stage):
        if op == "scale":
            sx, sy, vx, vy = sx * float(x), sy * float(y), vx * float(x), vy * float(y)
        else:
            vx, vy = vx + float(x), vy + float(y)
    transform = re.search(r"tcmod\s+transform\s+1\s+0\s+0\s+1\s+(\S+)\s+(\S+)", stage)
    offset = tuple(map(float, transform.groups())) if transform else (0, 0)
    blend = 0
    if re.search(r"blendfunc\s+(add|gl_one\s+gl_one)", stage):
        blend = 1
    elif "blendfunc" in stage:
        blend = 2
    return sx, sy, vx, vy, *offset, blend, int("clampmap" in stage)


def ibsp(game, name):
    files, scripts = idworld.archives(game, False)
    bsp = idworld.read(files, f"maps/{name}.bsp")

    def lump(index):
        pos, length = struct.unpack_from("<ii", bsp, 8 + index * 8)
        return memoryview(bsp)[pos:pos + length]

    shaders = list(struct.iter_unpack("<64sII", lump(1)))
    skies = Counter()
    for index, count in struct.iter_unpack("<i20xi76x", lump(13)):
        raw, flags, _ = shaders[index]
        if flags & idworld.SKY:
            skies[raw.split(b"\0")[0].decode("latin1").lower()] += count
    # Space arenas with no sky surfaces expose the original black void.
    shader = scripts[skies.most_common(1)[0][0]] if skies else ""
    parms = re.findall(r"skyparms\s+(\S+)\s+(\S+)", shader)
    base, height = parms[-1] if parms else ("-", "-")
    faces, layers = [], []
    if base not in ("-", "full"):
        faces = [idworld.picture(files, idworld.texture(files, base + "_" + s)) for s in SIDES]
    for stage in re.findall(r"\{([^{}]*)\}", shader):
        source = re.search(r"\b(?:clampmap|map)\s+(\S+)", stage)
        if not source or "alphagen wave noise" in stage:
            continue  # transient lightning is a separate weather effect
        image = idworld.picture(files, idworld.texture(files, source[1]))
        if height == "-" and not faces:
            faces = [image] * 6
            continue
        tint = re.search(r"rgbgen\s+const\s+\(\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)", stage)
        if tint:
            image = Image.merge("RGBA", [c.point(lambda x: x * float(k))
                                         for c, k in zip(image.split(), (*tint.groups(), 1))])
        layers.append((image, stage_info(stage)))
    if not faces and not layers:
        # Railgun defines no runtime sky passes. Its world uses the map's fog colour.
        fog = re.search(r'"_fog"\s+"([^"]+)"', bytes(lump(0)).decode("latin1"))
        rgb = (0, 0, 0)
        if fog:
            values = re.search(r"fogparms\s+\(([^)]+)\)", scripts[fog[1]])[1]
            rgb = tuple(round(float(c) * 255) for c in values.split())
        faces = [Image.new("RGBA", (1, 1), rgb)] * 6
    return faces, 512 if height == "-" else float(height), layers


def bake(dest, ident, faces, height, layers):
    side = faces[0].width if faces else 0
    assert all(face.size == (side, side) for face in faces)
    assert len(layers) <= 3
    width = max([3 * side] + [im.width + 2 for im, _ in layers])
    rows = 2 * side + sum(im.height + 2 for im, _ in layers)
    atlas = Image.new("RGBA", (width, rows))
    for i, face in enumerate(faces):
        atlas.paste(face, (i % 3 * side, i // 3 * side))
    params = [side, height, len(layers), 0]
    y = 2 * side
    for image, info in layers:
        w, h = image.size
        # Periodic gutters allow hardware bilinear filtering across tile boundaries.
        tile = Image.new("RGBA", (w + 2, h + 2))
        for dx in (-w, 0, w):
            for dy in (-h, 0, h):
                tile.paste(image, (1 + dx, 1 + dy))
        atlas.paste(tile, (0, y))
        params.extend((1, y + 1, w, h, *info))
        y += h + 2
    raw = atlas.tobytes()
    digest = hashlib.sha256(raw).hexdigest()
    target = dest / (digest + ".rgba")
    if not target.exists():
        target.write_bytes(raw)
    (dest / f"{ident}.params").write_bytes(struct.pack("<40f", *params, *([0] * (40 - len(params)))))
    (dest / f"{ident}.sky").write_text(f"{width} {rows} {digest}")


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    dest.mkdir(parents=True, exist_ok=True)
    maps = Path(__file__).with_name("maps.tsv").read_text().splitlines()
    for row in maps:
        ident, game, name = row.split()
        bake(dest, ident, *(gold if game in goldworld.MODS else ibsp)(game, name))
    print(f"{len(maps)} maps, {len(list(dest.glob('*.rgba')))} shared sky atlases")
