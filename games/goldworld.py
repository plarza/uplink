"""Compile retail GoldSrc BSP30 worlds to Uplink's static map format (Pillow)."""

from io import BytesIO
import json
import math
import re
import struct
from functools import lru_cache
from itertools import product
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

ROOT = Path.home() / "Downloads/games"
MODS = {"cs": "cs16/cstrike", "tfc": "tfc/tfc"}
VERTEX = struct.Struct("<7fI")
PLANE = struct.Struct("<4f")
UV = struct.Struct("<2f")
SOLIDS = {
    "worldspawn",
    "func_wall",
    "func_wall_toggle",
    "func_breakable",
    "func_door",
    "func_door_rotating",
    "func_button",
    "func_rot_button",
    "func_pendulum",
    "func_train",
    "func_tracktrain",
    "func_plat",
    "func_rotating",
    "func_pushable",
    "func_conveyor",
}
VISIBLE = SOLIDS | {"func_illusionary", "func_water"}


# Spawnflag bits are local to each brush class.
PASSABLE = {
    "func_door": 8,
    "func_door_rotating": 8,
    "func_pendulum": 8,
    "func_rotating": 64,
    "func_rot_button": 1,
    "func_train": 8,
    "func_tracktrain": 8,
    "func_conveyor": 2,
}


def solid(kind, flags, entity):
    if kind == "func_door" and int(entity.get("skin", 0)):
        return False  # liquid contents
    return kind in SOLIDS and not flags & PASSABLE.get(kind, 0)


def rotation(pitch, yaw, roll):
    # GoldSrc AngleVectors basis (forward, left, up). Snap quarter turns
    # so axial collision planes stay exactly axial in the terrain index.
    def trig(angle):
        rad = math.radians(angle)
        return round(math.cos(rad), 15), round(math.sin(rad), 15)

    cp, sp = trig(pitch)
    cy, sy = trig(yaw)
    cr, sr = trig(roll)

    def rotate(x, y, z):
        y, z = cr * y - sr * z, sr * y + cr * z
        x, z = cp * x + sp * z, cp * z - sp * x
        return cy * x - sy * y, sy * x + cy * y, z

    return rotate


def pose(entity, model, flags):
    # Without live movers, bake both hull and surface at the open endpoint.
    # BSP bounds are unpadded (the engine adds a unit on load). Texture
    # projection and lightmap extents must stay in the original local space.
    origin = tuple(map(float, entity.get("origin", "0 0 0").split()))
    kind = entity.get("classname")
    if kind not in ("func_door", "func_door_rotating"):
        return origin, None
    angles = list(map(float, entity.get("angles", "0 0 0").split()))
    if "angle" in entity:
        yaw = float(entity["angle"])
        angles = [90 * (1 if yaw == -2 else -1), 0, 0] if yaw in (-1, -2) else [0, yaw, 0]
    if not solid(kind, flags, entity) and not flags & 1:
        return origin, rotation(*angles) if kind == "func_door_rotating" else None
    if kind == "func_door_rotating":
        axis = 2 if flags & 64 else 0 if flags & 128 else 1
        angles[axis] += (-1 if flags & 2 else 1) * float(entity.get("distance", 90))
        return origin, rotation(*angles)
    direction = rotation(*angles)(1, 0, 0)
    travel = sum(abs(d) * (model[i + 3] - model[i]) for i, d in enumerate(direction))
    travel -= float(entity.get("lip", 0))
    return tuple(o + d * travel for o, d in zip(origin, direction)), None


def cname(s):
    return s.partition(b"\0")[0].lower()


@lru_cache(None)
def archives(mod):
    """Index directories only. Read the needed miptex records on demand."""
    wads, skies = {}, {}
    for folder in (mod, mod.parent / "valve"):
        for path in sorted(folder.glob("*.[Ww][Aa][Dd]")):
            with path.open("rb") as f:
                magic, count, offset = struct.unpack("<4sii", f.read(12))
                if magic != b"WAD3":
                    continue
                f.seek(offset)
                entries = {}
                for pos, size, _, kind, compression, name in struct.iter_unpack(
                    "<iiiBB2x16s", f.read(count * 32)
                ):
                    if kind == 67 and not compression:
                        entries[cname(name)] = path, pos, size
                wads.setdefault(path.name.lower(), entries)
        for path in (folder / "gfx/env").glob("*.tga"):
            skies.setdefault(path.stem.lower(), path)
    return wads, skies


def miptex(data, start, name, width, height):
    last = struct.unpack_from("<I", data, start + 36)[0]
    first = struct.unpack_from("<I", data, start + 24)[0]
    palette = start + last + width * height // 64 + 2
    pixels = start + first
    image = Image.frombytes(
        "P", (width, height), bytes(data[pixels : pixels + width * height])
    )
    image.putpalette(bytes(data[palette : palette + 768]))
    if name.startswith(b"{"):
        # The palette key is usually pure blue. Extend neighbouring colour
        # into the cutout before linear filtering and mip generation, keeping
        # the original binary alpha coverage.
        image.info["transparency"] = 255
        image = image.convert("RGBA")
        alpha = image.getchannel("A")
        bleed = image.convert("RGBa").filter(ImageFilter.BoxBlur(2)).convert("RGBA")
        bleed.paste(image, mask=alpha)
        bleed.putalpha(alpha)
        return bleed
    return image


def texture(mod, world, lump, offset):
    raw, w, h, embedded = struct.unpack_from("<16sIII", lump, offset)
    name = cname(raw)
    if embedded:
        return miptex(lump, offset, name, w, h)
    wads, _ = archives(mod)
    priority = [
        path.replace("\\", "/").split("/")[-1].lower()
        for path in world.get("wad", "").split(";")
    ]
    for wad in dict.fromkeys([*priority, *wads]):
        record = wads.get(wad, {}).get(name)
        if record:
            path, pos, size = record
            with path.open("rb") as f:
                f.seek(pos)
                data = f.read(size)
            if struct.unpack_from("<II", data, 16) == (w, h):
                return miptex(data, 0, name, w, h)
    raise ValueError(f"Missing WAD texture {name!r} ({w}x{h})")


def collision(stream, root, nodes, leaves, planes, origin, model, rotate=None):
    # Hull zero partitions space in point coordinates. Front children retain
    # n.p >= d, so their outward normals point opposite the BSP plane.
    # Start with model bounds to close the unbounded exterior world cells.
    bounds = {}
    for axis in range(3):
        for sign in (-1, 1):
            normal = tuple(sign * int(i == axis) for i in range(3))
            bounds[normal] = sign * model[axis + (3 if sign > 0 else 0)] + 1
    stack = [(root, bounds)]
    while stack:
        index, cell = stack.pop()
        if index < 0:
            if leaves[~index][0] not in (-2, -6):  # solid or sky
                continue
            stream.write(struct.pack("<I", len(cell)))
            for normal, d in cell.items():
                x, y, z = rotate(*normal) if rotate else normal
                stream.write(
                    PLANE.pack(
                        x, y, z, d + x * origin[0] + y * origin[1] + z * origin[2]
                    )
                )
            continue
        plane, front, back = nodes[index]
        x, y, z, d = planes[plane]
        for child, normal, limit in ((front, (-x, -y, -z), -d), (back, (x, y, z), d)):
            sub = cell.copy()
            if normal not in sub or limit < sub[normal]:
                sub[normal] = limit
            stack.append((child, sub))


def atlas(rects, lighting, out, layers=None):
    # Pack tall surfaces first. UVs run from the center of the first luxel
    # to the center of the last, with no samples outside the rectangle.
    rects.sort(key=lambda r: (-r[0], -r[1]))
    size = 1 << (math.isqrt(sum(h * w for h, w, *_ in rects))).bit_length()
    while True:
        x = y = row = 0
        coords = {}
        for h, w, face, offset in rects:
            if x + w > size:
                x, y, row = 0, y + row, 0
            if y + h > size or w > size:
                break
            coords[face] = x, y
            row = max(row, h)
            x += w
        else:
            break
        size *= 2
    image = Image.new("RGB", (size, size))
    for h, w, face, offset in rects:
        if layers and face in layers and isinstance(layers[face], tuple):
            # Steady light, and beside it the light that flickers.
            half = w // 2
            stride = half * h * 3
            patch = Image.new("RGB", (w, h))
            for left, chosen in zip((0, half), layers[face]):
                total = Image.new("RGB", (half, h))
                for layer in chosen:
                    start = offset + layer * stride
                    total = ImageChops.add(total, Image.frombytes("RGB", (half, h), bytes(lighting[start:start + stride])))
                patch.paste(total, (left, 0))
        elif layers and face in layers:
            # Each style owns a complete consecutive RGB rectangle.
            stride = w * h * 3
            patch = Image.new("RGB", (w, h))
            for layer in layers[face]:
                start = offset + layer * stride
                sample = Image.frombytes("RGB", (w, h), bytes(lighting[start:start + stride]))
                patch = ImageChops.add(patch, sample)
        else:
            patch = Image.frombytes(
                "RGB", (w, h), bytes(lighting[offset : offset + w * h * 3])
            )
        image.paste(patch, coords[face])
    # The renderer doubles these. Doubling here clips sunlight to white, and
    # GoldSrc keeps its colour. lighting.lzma carries the mark for it.
    image.save(out / "light.png", compress_level=1)
    Image.new("RGB", (1, 1), (128,) * 3).save(out / "white.png")
    return coords, size


def skybox(mod, world, out, batches):
    _, skies = archives(mod)
    sky = world.get("skyname", "desert").lower()
    # Signed world axes for the image center, right and top.
    for side, axes in [
        ("rt", (1, -2, 3)),
        ("lf", (-1, 2, 3)),
        ("bk", (2, 1, 3)),
        ("ft", (-2, -1, 3)),
        ("up", (3, -2, -1)),
        ("dn", (-3, -2, 1)),
    ]:
        stem = "sky_" + side
        with Image.open(skies[sky + side]) as image:
            image.convert("RGB").save(out / (stem + ".png"), compress_level=1)
            du, dv = 0.5 / image.width, 0.5 / image.height
        quad = []
        for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            xyz = [0] * 3
            for axis, value in zip(axes, (1, s, t)):
                xyz[abs(axis) - 1] = math.copysign(16384, axis) * value
            quad.append((*xyz, 0.5 + s * (0.5 - du), 0.5 - t * (0.5 - dv), 0.5, 0.5))
        batches[stem, "white"] = [quad]


@lru_cache
def tiling():
    """Textures named -0 to -9 show one picture a face, off a table the engine
    fills at random each time it starts. Ours is the same for everyone."""
    from random import Random

    rng = Random(20)
    return [[rng.randrange(32768) for _ in range(20)] for _ in range(20)]


def tile(names, key, left, top, w, height):
    """Which of a random texture's pictures a face with this corner shows."""
    frames = [names[k] for k in sorted(names) if k[:1] == b"-" and k[1:2].isdigit() and k[2:] == key[2:]]
    column = (left * 16 + (w << 16)) // w % 20
    row = (top * 16 + (height << 16)) // height % 20
    return frames[tiling()[column][row] % len(frames)]


def compile_map(game, name, out):
    mod = ROOT / MODS[game]
    if game == "cs" and not (mod / "maps" / (name + ".bsp")).is_file():
        mod = ROOT / "retail/cs16/client-v25/cstrike"
    bsp = memoryview((mod / "maps" / (name + ".bsp")).read_bytes())
    if struct.unpack_from("<i", bsp)[0] != 30:
        raise ValueError(f"{name} is not BSP30")
    lumps = [bsp[p : p + n] for p, n in struct.iter_unpack("<ii", bsp[4:124])]

    def records(index, fmt):
        return list(struct.iter_unpack("<" + fmt, lumps[index]))

    text = bytes(lumps[0]).decode("latin1")
    entities = [
        dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
        for block in re.findall(r'\{((?:[^{}"]|"[^"]*")*)\}', text)
    ]
    world = entities[0]
    brushes = {
        e.get("model"): e for e in entities if e.get("model", "").startswith("*")
    }
    brushes["*0"] = world
    disabled = {
        int(e["style"]) for e in entities
        if e.get("classname") in ("light", "light_spot", "light_environment")
        and int(e.get("style", 0)) >= 32 and int(e.get("spawnflags", 0)) & 1
    }
    layers, mixed = {}, []
    planes = records(1, "4f4x")
    textures = lumps[2]
    count = struct.unpack_from("<i", textures)[0]
    offsets = struct.unpack_from(f"<{count}i", textures, 4)
    vertices = records(3, "3f")
    nodes = records(5, "ihh16x")
    infos = records(6, "8fii")
    faces = records(7, "HhiHH4si")
    leaves = records(10, "i24x")
    edges = records(12, "HH")
    surfedges = [v for (v,) in records(13, "i")]
    models = records(14, "9f7i")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    import worldmovers, worldstages
    moving = worldmovers.collect(entities)
    owners = {model:i for i,model in enumerate(moving)}
    batches, images, rects, surfaces = {}, set(), [], []
    aliases, programs, owned = {}, {}, {}
    names = {cname(struct.unpack_from("<16s",textures,o)[0]):i
             for i,o in enumerate(offsets) if o >= 0}

    def load(i):
        key = f"tex_{i}"
        if i not in images:
            image = texture(mod,world,textures,offsets[i])
            image.save(out / (key+".png"),compress_level=1)
            images.add(i)
        return key

    shapes, things = BytesIO(), []
    with (out / "collision.bin").open("wb") as stream:
        for index, model in enumerate(models):
            entity = brushes.get(f"*{index}", {})
            kind = entity.get("classname")
            flags = int(entity.get("spawnflags", 0))
            origin, rotate = (worldmovers.xyz(entity),rotation(*worldmovers.xyz(entity,"angles")) if kind == "func_pendulum" else None) if index in moving else pose(entity, model, flags)
            if index:
                bounds = tuple(zip(model[:3], model[3:6]))
                if rotate:
                    bounds = tuple(zip(*(rotate(*v) for v in product(*bounds))))
                for key, limit in (("mins", min), ("maxs", max)):
                    entity[key] = " ".join(
                        f"{limit(axis) + o:g}" for axis, o in zip(bounds, origin)
                    )
            if kind not in VISIBLE or (kind == "func_wall_toggle" and flags & 1):
                continue
            if index not in moving and solid(kind, flags, entity):
                # Turned things have no hulls that fit them: their shape stops everybody.
                collision(stream if rotate else shapes, model[9], nodes, leaves, planes, origin, model, rotate)
                if not rotate:
                    things.append((index, origin))
            # Invisible brushes can still block movement (e.g. player barriers).
            if int(entity.get("rendermode", 0)) and not float(entity.get("renderamt", 0)):
                continue
            for face in range(model[-2], model[-2] + model[-1]):
                _, _, first, n, info, styles, light = faces[face]
                a, b, c, d, e, f, g, h, tex, _ = infos[info]
                offset = offsets[tex]
                if offset < 0 or n < 3:
                    continue
                raw, w, height = struct.unpack_from("<16sII", textures, offset)
                if cname(raw).startswith(b"sky") and index == 0:
                    # Kept without paint: the sky hides the geometry behind it.
                    ring = [vertices[edges[abs(e_)][e_ < 0]] for e_ in surfedges[first : first + n]]
                    batches.setdefault(("skymask", "white"), []).append([(*p, 0.5, 0.5, 0.5, 0.5) for p in ring])
                    if "skymask" not in programs:
                        programs["skymask"] = worldstages.surface("white", blend=2, alpha=0)
                        programs["skymask"][0][2][2] += 512
                        aliases["skymask"] = "white"
                    continue
                if cname(raw).startswith(b"sky") or cname(raw) in (
                    b"bevel",
                    b"null",
                    b"clip",
                    b"origin",
                    b"aaatrigger",
                    b"hint",
                    b"skip",
                ):
                    continue
                key = cname(raw)
                if key.startswith(b"-") and key[1:2].isdigit():
                    corner = [vertices[edges[abs(e_)][e_ < 0]] for e_ in surfedges[first : first + n]]
                    tex = tile(names, key, *(math.floor(min(p[0] * s[0] + p[1] * s[1] + p[2] * s[2] + s[3] for p in corner) / 16)
                                             for s in ((a, b, c, d), (e, f, g, h))), w, height)
                source = load(tex)
                mode = int(entity.get("rendermode",0))
                style = styles[0] if styles[0] in range(1,13) else 0
                animated = key.startswith(b"+") and key[1:2].isdigit()
                water = key.startswith(b"!") or kind=="func_water"
                scrolling = kind=="func_conveyor" or key.startswith(b"scroll")
                stem = source
                # Steady light with one that flickers on top: 132 faces in four maps.
                second = next((s for s in styles[1:] if 1 <= s <= 12), 0) if light >= 0 and not style else 0
                luxels = 0
                if second:
                    reach = [p[0] * a + p[1] * b + p[2] * c + d for p in
                             (vertices[edges[abs(e_)][e_ < 0]] for e_ in surfedges[first : first + n])]
                    reach = [UV.unpack(UV.pack(r, 0))[0] / 16 for r in reach]
                    luxels = math.ceil(max(reach)) - math.floor(min(reach)) + 1
                if mode or animated or water or scrolling or style or second or index in moving:
                    stem = f"{source}_{index}_{style}" + (f"_{second}_{luxels}" if second else "")
                    if stem not in programs:
                        frames = [load(names[k]) for k in sorted(names) if k.startswith(b"+")
                                  and k[1:2].isdigit() and k[2:] == key[2:]] if animated else None
                        alpha = float(entity.get("renderamt",255))/255 if mode else 1
                        blend = 4 if mode in (3,5) else 2 if mode in (1,2) else 0
                        scroll = -float(entity.get("speed",100))/w if scrolling else 0
                        programs[stem] = worldstages.surface(source,5 if animated else 0,frames,
                                                             scroll,water,blend,alpha,style)
                        # Glass and light shafts are seen through, not lit.
                        if blend or water:
                            programs[stem][0][2][1] = 0
                        # Render mode 4 cuts holes: test alpha, never blend.
                        if mode == 4 or key.startswith(b"{"):
                            programs[stem][0][2][2] += 8
                        if second:
                            programs[stem][0][2][40:42] = [second, luxels]
                            mixed.append(programs[stem][0][2])
                        aliases[stem] = source
                        owned[stem] = owners.get(index,-1)
                poly = []
                for edge in surfedges[first : first + n]:
                    x, y, z = vertices[edges[abs(edge)][edge < 0]]
                    # BSP30 computes extents after storing texture coordinates
                    # in float32. Double precision here adds spurious luxels.
                    u, v = UV.unpack(
                        UV.pack(a * x + b * y + c * z + d, e * x + f * y + g * z + h)
                    )
                    if rotate:
                        x, y, z = rotate(x, y, z)
                    poly.append(
                        (
                            x + origin[0],
                            y + origin[1],
                            z + origin[2],
                            u / w,
                            v / height,
                            u / 16,
                            v / 16,
                        )
                    )
                if light < 0 or styles[0] == 255:
                    batches.setdefault((stem, "white"), []).append(
                        [(*p[:5], 0.5, 0.5) for p in poly]
                    )
                    continue
                if styles[1] != 255 or styles[0] in disabled:
                    layers[face] = [
                        i for i, style in enumerate(styles)
                        if style != 255 and style not in disabled
                    ]
                if second:
                    layers[face] = tuple(
                        [i for i, s in enumerate(styles) if s != 255 and s not in disabled and (1 <= s <= 12) == late]
                        for late in (False, True))
                us, vs = zip(*(p[-2:] for p in poly))
                left, top = math.floor(min(us)), math.floor(min(vs))
                rects.append(
                    (
                        math.ceil(max(vs)) - top + 1,
                        (math.ceil(max(us)) - left + 1) * (2 if second else 1),
                        face,
                        light,
                    )
                )
                surfaces.append((stem, face, left, top, poly))
    import goldclip
    with (out / "collision.bin").open("ab") as stream:
        for mark, brushes in [(goldclip.SHOTS, shapes.getvalue()), *goldclip.walls(lambda i: lumps[i], things)]:
            if brushes:
                stream.write(struct.pack("<I16f", 4, *[0, 0, 1, 65536 + mark] * 4) + brushes)
    coords, size = atlas(rects, lumps[8], out, layers)
    for params in mixed:
        params[41] /= size
    for stem, face, left, top, poly in surfaces:
        x, y = coords[face]
        batches.setdefault((stem, "light"), []).append(
            [
                (*p[:5], (p[5] - left + x + 0.5) / size, (p[6] - top + y + 0.5) / size)
                for p in poly
            ]
        )
    import worldsprites
    worldsprites.decals(mod,entities,out,batches,surfaces)
    for stem,light in batches:
        if stem.startswith('decal'):
            programs[stem] = worldstages.surface(stem,blend=2)
    worldsprites.billboards(mod,entities,out,batches,programs,aliases)
    worldsprites.beams(mod,entities,out,batches,programs,aliases)
    import compact, goldlight, worldprops
    light = goldlight.encode(bytes(bsp))
    worldprops.place(mod,entities,out,batches,programs,aliases,light)
    skybox(mod, world, out, batches)
    with (out / "mesh.bin").open("wb") as stream:
        for material, polygons in enumerate(batches.values()):
            for polygon in polygons:
                packed = [VERTEX.pack(*v, material) for v in polygon]
                for i in range(2, len(packed)):
                    stream.write(packed[0] + packed[i - 1] + packed[i])
    materials = list(batches)
    worldmovers.write(out,game,entities,moving)
    worldstages.write(out,materials,programs,{i:owned.get(row[0],-1) for i,row in enumerate(materials)})
    materials = [(aliases.get(k,k),light) for k,light in materials]
    (out / "materials.json").write_text(json.dumps(materials))
    (out / "lighting.lzma").write_bytes(compact.encode(light))
    (out / "entities.json").write_text(json.dumps(entities))
