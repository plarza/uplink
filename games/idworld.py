"""Offline IBSP 46/47 compiler. Requires numpy and Pillow. Coordinates are Z-up."""
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
import json
from pathlib import Path
import re
import struct
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageChops

import idrails

ROOT = Path.home() / "Downloads/games"
Q3 = ROOT / "retail/q3a/disc/Quake3/baseq3"
TEAM = ROOT / "retail/teamarena/disc/Setup"
ET = ROOT / "wolf-et/etmain"
SOLID = 1 | 0x10000  # CONTENTS_SOLID or PLAYERCLIP


class Brushes:
    """collision.bin and surfaces.bin, by what a brush stops: 15 everything, 9 bodies
    (PLAYERCLIP), 4 missiles (MISSILECLIP), and 16 for a facet of a curve. See Terrain.new in wire/game_move.blood."""

    def __init__(self):
        self.kinds, self.spans = {}, {}

    def add(self, contents, brushes, ground, curve=False, owner=-1):
        """`owner` is a model that can be shot to pieces: its brushes stay together, at the end."""
        stops = 16*curve | (15 if contents & 1 else 9 * bool(contents & 0x10000) | bool(contents & 0x80) << 2)
        hulls, floor = self.kinds.setdefault((owner, stops), (bytearray(), bytearray()))
        hulls += brushes
        floor += ground

    def write(self):
        hulls, floor = bytearray(), bytearray()
        number, mark = 0, 15
        for (owner, stops), (a, b) in sorted(self.kinds.items(), key=lambda kind: (kind[0][0], kind[0][1] != 15, kind[0][1])):
            count, at = 0, 0
            while at < len(a):
                at += 4 + 16 * struct.unpack_from("<I", a, at)[0]
                count += 1
            if owner >= 0:
                first, had = self.spans.get(owner, (number, 0))
                self.spans[owner] = first, had + count
            number += count
            if stops != mark:
                mark = stops
                hulls += struct.pack("<I16f", 4, *[0, 0, 1, 65536 + stops] * 4)
            hulls += a
            floor += b
        return bytes(hulls), bytes(floor)
NODRAW = 0x80
SKY = 4


def canonical(s):
    return s.strip('"').lower().replace("\\", "/")


@lru_cache(None)
def archives(game, mission):
    folders = {"et": [ET], "q3": [Q3, TEAM / "baseq3"]}[game]
    if mission:
        folders.append(TEAM / "missionpack")
    files, shaders = {}, {}
    for folder in folders:
        for path in sorted(folder.glob("pak*.pk3")):
            z = ZipFile(path)
            for key in z.namelist():
                files[canonical(key)] = z, key
    for path, (z, key) in files.items():
        if not path.startswith("scripts/") or not path.endswith(".shader"):
            continue
        text = z.read(key).decode("latin1").lower()
        text = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
        for match in re.finditer(r'([^\s{}]+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}', text):
            shaders[canonical(match[1])] = match[2]
    return files, shaders


def read(files, path):
    z, key = files[path]
    return z.read(key)


def texture(files, name):
    stem = re.sub(r"\.(tga|jpg|png|jpeg)$", "", canonical(name))
    return next((p for p in [stem + ext for ext in (".tga", ".jpg", ".png", ".jpeg")]
                 if p in files), None)


def picture(files, path):
    data = read(files, path)
    # The footer of a few TGAs says they hold no alpha, and Pillow obeys. The
    # engine never looks there. Push it out of the place it is looked for.
    if path.endswith(".tga"):
        data += bytes(26)
    return Image.open(BytesIO(data), formats=("JPEG", "PNG", "TGA")).convert("RGBA")


def wave(stage, clamp=True):
    match = re.search(r"\brgbgen\s+wave\s+(\w+)\s+(\S+)\s+(\S+)\s+(\S+)", stage)
    if not match:
        return 1
    base, amplitude, phase = map(float, match.groups()[1:])
    t = phase % 1
    value = {"sin": np.sin(2*np.pi*t), "square": 1 if t < .5 else -1,
             "triangle": 1 - 4*abs(((t+.25) % 1)-.5),
             "sawtooth": t, "inversesawtooth": 1-t}.get(match[1], 0)
    result = base + amplitude*value
    return float(np.clip(result, 0, 1)) if clamp else result


def coordinates(stage):
    # Row-vector texture transform at time zero, in script order.
    matrix = np.eye(3, dtype=np.float32)
    for op, args in re.findall(r"\btcmod\s+(scale|transform|stretch)\s+(.+?)(?=\btcmod\b|$)", stage, re.S):
        tokens = args.split()
        if op == "scale":
            x, y = map(float, tokens[:2])
            matrix[:, :2] *= (x, y)
        elif op == "transform":
            matrix[:, :2] = matrix @ np.array(tokens[:6], np.float32).reshape(3, 2)
        else:
            # Stretch uses the reciprocal of the wave, about the image centre.
            value = wave("rgbgen wave " + args, clamp=False)
            if value:
                matrix[:, :2] = (matrix[:, :2] - matrix[:, 2:]*.5)/value + matrix[:, 2:]*.5
    return matrix


def resample(image, size, matrix, clamp):
    if np.array_equal(matrix, np.eye(3)):
        return image.resize(size) if image.size != size else image
    w, h = size
    u, v = np.meshgrid((np.arange(w)+.5)/w, (np.arange(h)+.5)/h)
    x, y = [np.floor((u*a + v*b + c)*n).astype(int)
            for (a, b, c), n in zip(matrix.T, image.size)]
    if clamp:
        x = x.clip(0, image.width-1)
        y = y.clip(0, image.height-1)
    return Image.fromarray(np.asarray(image)[y % image.height, x % image.width])


def diffuse(files, name, shader, *, uv=None, vertex_alpha=None):
    """Bake colour stages. The world can carry the first stage transform in UVs."""
    layers = []
    for stage in re.findall(r"\{([^{}]*)\}", shader):
        source = re.search(r"\b(?:clampmap|map|animmap\s+\S+)\s+(\S+)", stage)
        if not source or source[1].startswith("$") or re.search(r"tcgen\s+lightmap", stage):
            continue
        path = texture(files, source[1])
        if path and not path.startswith("maps/"):
            layers.append((path, stage))
    implicit = re.search(r"\bimplicit(?:map|mask|blend)\s+(\S+)", shader)
    if implicit and implicit[1] != "-":
        layers.insert(0, (texture(files, implicit[1]) or texture(files, name), ""))
    if not layers:
        editor = re.search(r"\bqer_editorimage\s+(\S+)", shader)
        layers.append((texture(files, name) or (texture(files, editor[1]) if editor else None), ""))
    if not layers[0][0]:
        return None
    if uv is not None:
        base = next((stage for _, stage in layers if "environment" not in stage), "")
        uv[:] = coordinates(base)
    inverse = np.eye(3)
    if uv is not None and not np.array_equal(uv, inverse) and np.linalg.det(uv):
        inverse = np.linalg.inv(uv)
    image = None
    for index, (path, stage) in enumerate(layers):
        if image and "environment" in stage:
            continue
        overlay = picture(files, path)
        if index == 1 and "environment" in layers[0][1]:
            image = image.resize(overlay.size)
        overlay = resample(overlay, image.size if image else overlay.size,
                           inverse @ coordinates(stage), "clampmap" in stage)
        gain = wave(stage)
        if gain != 1:
            overlay = overlay.point([round(x*gain) for x in range(256)]*3 + list(range(256)))
        if image is None:
            image = overlay
            continue
        blend = re.search(r"\bblendfunc\s+(\w+)(?:\s+(gl_\w+))?", stage)
        mode = " ".join(blend.groups("")).strip() if blend else ""
        alpha = image.getchannel("A")
        if mode in ("add", "gl_one gl_one", "gl_src_alpha gl_one"):
            if mode.startswith("gl_src_alpha"):
                overlay = Image.composite(overlay, Image.new("RGBA", image.size), overlay)
            image = ImageChops.add(image, overlay)
        elif mode in ("filter", "gl_dst_color gl_zero", "gl_zero gl_src_color", "gl_dst_color gl_src_color"):
            image = ImageChops.multiply(image, overlay)
            if mode == "gl_dst_color gl_src_color":
                image = ImageChops.add(image, image)
        elif mode in ("blend", "gl_src_alpha gl_one_minus_src_alpha"):
            if re.search(r"alphagen\s+vertex", stage) and vertex_alpha is not None:
                image = Image.blend(image, overlay, vertex_alpha)
            else:
                image = Image.composite(overlay, image, overlay)
        elif mode in ("", "gl_one gl_zero"):
            image = overlay
            continue
        image.putalpha(alpha)
    if re.search(r"alphafunc\s+gt0\b", shader):
        image.putalpha(image.getchannel("A").point([0] + [255]*255))
    elif re.search(r"alphafunc\s+lt128\b", shader):
        image.putalpha(ImageChops.invert(image.getchannel("A")))
    elif not re.search(r"alphafunc|implicitmask|implicitblend|surfaceparm\s+trans", shader):
        image.putalpha(255)
    return image


def save(out, stem, image):
    image.save(out / (stem + ".png"), compress_level=1)
    return stem


def overbright(rgb):
    # Map overbright bits 2, display overbright bits 1. Preserve hue at saturation.
    values = rgb.astype(np.float32) * 2
    values *= 255 / np.maximum(255, values.max(axis=-1, keepdims=True))
    return values


def lighting(rgb):
    return Image.fromarray(overbright(rgb).astype(np.uint8))


@lru_cache(None)
def basis(size):
    spans = (size - 1) // 2
    t = np.arange(spans * 4 + 1) / 4
    segment = np.minimum(t.astype(int), spans - 1)
    t -= segment
    weights = np.zeros((len(t), size), np.float32)
    weights[np.arange(len(t))[:, None], segment[:, None] * 2 + np.arange(3)] = np.stack(
        ((1 - t)**2, 2*t*(1 - t), t*t), axis=1)
    return weights


@lru_cache(None)
def grid(width, height):
    corners = np.arange(width * height).reshape(height, width)[:-1, :-1]
    return (corners[..., None] + [0, width, 1, 1, width, width + 1]).ravel()


def patch(control, width, height):
    u, v = basis(width), basis(height)
    points = control.reshape(height, width, -1).transpose(2, 0, 1)
    surface = (v @ points @ u.T).transpose(1, 2, 0)
    # Straight spans with linear attributes need only their endpoints. Keep the
    # samples along curved boundaries and discard collapsed pole triangles.
    for axis in (0, 1):
        keep = np.ones(surface.shape[axis], bool)
        for start in range(0, len(keep)-1, 4):
            span = surface.take(range(start, start+5), axis=axis)
            delta = np.diff(span, axis=axis)
            if (np.all(np.abs(np.diff(delta, axis=axis)) < 1/1024) and
                    np.all(np.abs(np.diff(delta[..., :3], axis=1-axis)) < 1/1024)):
                keep[start+1:start+4] = False
        surface = surface.compress(keep, axis=axis)
    h, w, stride = surface.shape
    triangles = surface.reshape(-1, stride)[grid(w, h)].reshape(-1, 3, stride)
    edges = np.diff(triangles[:, :, :3], axis=1)
    valid = np.linalg.norm(np.cross(edges[:, 0], edges[:, 1]), axis=1) > 1e-6
    return triangles[valid].reshape(-1, stride)


def footing(flags):
    """One byte for what a face is made of, in the order BG_FootstepForSurface
    asks. 16: silent underfoot, 32: swallows bullets, 64: takes no mark."""
    kinds = (0x1000, 0x40000, 0x80000, 0x100000, 0x800000, 0x400000, 0x2000000, 0x200000)
    kind = next((i for i, bit in enumerate(kinds, 1) if flags & bit), 0)
    if flags & 0x80000000 and kind in (3, 4, 6):  # SURF_LANDMINE: ground a mine can be buried in
        kind += 8
    return kind | bool(flags & 0x2000) << 4 | bool(flags & (SKY | 0x10)) << 5 | bool(flags & 0x20) << 6


def places(lumps, shaders, guns=(), waving=()):
    """ET's water by its planes, ladder faces with the box they belong to, and mounted guns."""
    planes = np.frombuffer(lumps[2], "<f4").reshape(-1, 4)
    sides = np.frombuffer(lumps[9], "<i4").reshape(-1, 2)
    first, count = struct.unpack_from("<2i", lumps[7], 32)
    out = bytearray()
    for side, n, shader in list(struct.iter_unpack("<3i", lumps[8]))[first:first+count]:
        hull = planes[sides[side:side+n, 0]]
        if shaders[shader][2] & 0x20:
            out += struct.pack("<II", 32, n) + hull.tobytes()
        rungs = [i for i, s in enumerate(sides[side:side+n, 1]) if shaders[s][1] & 8]
        if not rungs or not shaders[shader][2] & SOLID:
            continue
        # Every brush carries its box as six axial planes.
        low = [-next(p[3] for p in hull if p[a] == -1) for a in range(3)]
        high = [next(p[3] for p in hull if p[a] == 1) for a in range(3)]
        for i in rungs:
            if abs(hull[i][2]) < .7:
                out += struct.pack("<II12f", 8, 3, *hull[i], *low, 0, *high, 0)
    for e in guns:  # mg42_spawn: the barrel turns 24 over the origin
        x, y, z = map(float, e["origin"].split())
        harc = float(e.get("harc", 0))
        out += struct.pack("<II12f", 16, 3, x, y, z+24, float(e.get("angle", 0)), max(45, harc) if harc else 57.5,
                           float(e.get("varc", 0)) or 45, int(e.get("spawnflags", 0)) & 1, 0, 0, 0, 0, 0)
    for e in waving:
        out += struct.pack("<II12f", 64, 3, *map(float, e["origin"].split()), float(e.get("angles", "0 "+e.get("angle", "0")).split()[1]),
                           flag(e), *[0]*7)
    return bytes(out)


# Animated scenery the client moves: actors/2/item<number>, see etactors.py.
FLAGS = {"axis_cflag": 201, "allied_cflag": 202, "neutral_cflag": 203, "flag_fg": 204}


def flag(entity):
    """The number of a flag that waves, or 0."""
    path = entity.get("model" if entity.get("classname") == "misc_gamemodel" else "model2", "")
    if entity.get("classname") not in ("misc_gamemodel", "props_decoration") or not int(entity.get("frames", 0) or 0):
        return 0
    return next((n for key, n in FLAGS.items() if key in path.lower() or "cmarker_flag" in path.lower() and key in entity.get("skin", "").lower()), 0)


CHAIRS = {"props_chair": "models/furniture/chair/chair_office3.md3", "props_chair_hiback": "models/furniture/chair/hiback5.md3",
          "props_chair_side": "models/furniture/chair/sidechair3.md3", "props_chair_chat": "models/furniture/chair/chair_chat.md3",
          "props_chair_chatarm": "models/furniture/chair/chair_chatarm.md3"}


# CG_Cabinet: a stand, and on its tags what it hands out.
CABINETS = {"misc_cabinet_health": ("models/mapobjects/supplystands/stand_health.md3", "tag_medikit_0", "models/multiplayer/supplies/healthbox_wm.md3"),
            "misc_cabinet_supply": ("models/mapobjects/supplystands/stand_ammo.md3", "tag_ammo0", "models/multiplayer/supplies/ammobox_wm.md3")}


def standing(files, name, entities):
    """The mounted guns, chairs and cabinets that are there when a map starts."""
    gone, state = spawned(files, name)
    return [e for e in entities if e.get("classname") == "misc_mg42" or e.get("classname") in CHAIRS or e.get("classname") in CABINETS
            if not (e.get("scriptname", "").lower() in gone or state.get(e.get("targetname", "").lower()) in ("invisible", "underconstruction"))]


def posts(entities):
    """Boxes of what stands there: tripods and chairs."""
    out = bytearray()
    for e in entities:
        gun = e["classname"] == "misc_mg42"
        if gun and int(e.get("spawnflags", 0)) & 2:
            continue
        x, y, z = map(float, e["origin"].split())
        r, low, high = (8, z-32, z+24) if gun else (20, z, z+60) if e["classname"] in CABINETS else (12, z, z+48)
        out += struct.pack("<I24f", 6, 1, 0, 0, x+r, -1, 0, 0, r-x, 0, 1, 0, y+r, 0, -1, 0, r-y, 0, 0, 1, high, 0, 0, -1, -low)
    return bytes(out)


def curve_shape(control, width, height):
    """What id's collision makes of a curve, as triangles. It is coarser than the
    drawn one: CM_GeneratePatchCollide splits a span only while it bows sixteen units off its chord."""
    grid = np.asarray(control, np.float32).reshape(height, width, 3).transpose(1, 0, 2)
    for _ in range(2):
        columns, i = list(grid), 0
        while i < len(columns)-2:
            a, b, c = columns[i:i+3]
            if (np.linalg.norm((a+b+b+c)/4-(a+c)/2, axis=1) >= 16).any():
                left, right = (a+b)/2, (b+c)/2
                columns[i+1:i+2] = [left, (left+right)/2, right]
            else:
                del columns[i+1]
                i += 1
        kept = columns[:1]
        for column in columns[1:]:
            if (np.abs(column-kept[-1]) > .1).any():
                kept.append(column)
        grid = np.stack(kept).transpose(1, 0, 2)
    # id builds its planes on the grid turned once. Wound like the drawn triangles,
    # whose own normal looks away from the side a shot can hit.
    grid = grid.transpose(1, 0, 2)
    a, b, c, d = grid[:-1, :-1], grid[1:, :-1], grid[1:, 1:], grid[:-1, 1:]
    return np.stack([a, b, c, c, d, a], axis=2).reshape(-1, 3)


def patch_collision(triangles):
    # Represent each curved facet as a thin closed convex prism.
    p = np.concatenate(triangles).reshape(-1, 3, 3)
    edges = np.roll(p, -1, axis=1) - p
    normal = np.cross(edges[:, 0], edges[:, 1])
    length = np.linalg.norm(normal, axis=1)
    valid = length > 1e-6
    normal = normal[valid] / length[valid, None]
    p = p[valid]
    sides = np.cross(edges[valid], normal[:, None])
    sides /= np.linalg.norm(sides, axis=2, keepdims=True)
    planes = np.empty((len(p), 5, 4), dtype="<f4")
    planes[:, 0, :3], planes[:, 1, :3], planes[:, 2:, :3] = normal, -normal, sides
    distance = (normal * p[:, 0]).sum(axis=1)
    planes[:, 0, 3], planes[:, 1, 3] = distance + 0.125, -distance + 0.125
    planes[:, 2:, 3] = (sides * p).sum(axis=2)
    records = np.empty((len(p), 21), dtype="<f4")
    records.view("<u4")[:, 0] = 5
    records[:, 1:] = planes.reshape(len(p), 20)
    return records.tobytes(), valid


def models_and_brushes(lumps, entities, shaders, stream, moving=(), gone=()):
    planes = np.frombuffer(lumps[2], "<f4").reshape(-1, 4)
    sides, skins = np.frombuffer(lumps[9], "<i4").reshape(-1, 2).T
    brushes = list(struct.iter_unpack("<3i", lumps[8]))
    owners = {e["model"]: e for e in entities if e.get("model", "").startswith("*")}
    offsets = np.zeros((len(lumps[13]) // 104, 3), np.float32)
    for i, model in enumerate(struct.iter_unpack("<6f4i", lumps[7])):
        first, count, start, size = model[6:]
        entity = owners.get(f"*{i}", {})
        offset = np.array(entity.get("origin", "0 0 0").split(), np.float32)
        offsets[first:first+count] = offset
        if entity:
            for key, pos in (("mins", model[:3]), ("maxs", model[3:6])):
                entity[key] = " ".join(format(float(x), ".9g") for x in pos + offset)
        # InitTrigger gives a trigger CONTENTS_TRIGGER, whatever its shader says.
        crumbles = i in moving and entity.get("classname") == "func_explosive"
        if (i in moving and not crumbles) or i in gone or entity.get("classname", "").startswith("trigger_"):
            continue
        for side, n, shader in brushes[start:start+size]:
            if n and shaders[shader][2] & SOLID:
                hull = planes[sides[side:side+n]]
                if i:
                    hull[:, 3] += hull[:, :3] @ offset
                stream.add(shaders[shader][2], struct.pack("<I", n)+hull.tobytes(), bytes(footing(shaders[k][1]) for k in skins[side:side+n]), owner=i if crumbles else -1)
    return offsets


def vertex_light(out, batches):
    # A 2x2 bilinear cell per triangle interpolates its three vertex colours.
    n = sum(len(a) for (_, light), parts in batches.items() if light < 0 for a in parts) // 3
    if not n:
        return
    width = 1 << ((n - 1).bit_length() // 2)
    height = (n + width - 1) // width
    cells = np.zeros((height * width, 4, 3), np.float32)
    start = 0
    for (_, light), parts in batches.items():
        if light >= 0:
            continue
        for a in parts:
            end = start + len(a) // 3
            indices = np.arange(start, end)
            xy = np.stack((indices % width, indices // width), axis=1)
            a[:, 5:7] = ((xy[:, None] + [[.25,.25],[.75,.25],[.25,.75]]) /
                         (width, height)).reshape(-1, 2)
            cells[start:end, :3] = a[:, 7:10].reshape(-1, 3, 3)
            start = end
    # Extrapolate in display space. Applying overbright to the fourth corner
    # afterwards would skew the bilinear gradient on saturated triangles.
    cells[:, :3] = overbright(cells[:, :3])
    cells[:, 3] = np.clip(cells[:, 1] + cells[:, 2] - cells[:, 0], 0, 255)
    rgb = cells.reshape(height, width, 2, 2, 3).transpose(0, 2, 1, 3, 4)
    save(out, "vertex", Image.fromarray(rgb.reshape(height*2, width*2, 3).astype(np.uint8)))


def skybox(files, shader, out, batches, lights):
    # Q3 names the positive X, negative X, positive Y and negative Y faces
    # rt, lf, bk, ft. Sample the outer texels at their centers to avoid seams.
    env = re.findall(r"skyparms\s+(\S+)", shader)
    base = env[-1] if env else "-"
    fallback = diffuse(files, "", shader)
    axes = {"rt": (1,-2,3), "lf": (-1,2,3), "bk": (2,1,3), "ft": (-2,-1,3),
            "up": (3,-2,-1), "dn": (-3,-2,1)}
    for side, directions in axes.items():
        path = texture(files, base + "_" + side)
        image = picture(files, path) if path else fallback
        if image is None:
            continue
        image = image.convert("RGB")
        stem = save(out, "sky_" + side, image)
        quad = []
        for u, v in ((-1,-1), (1,-1), (1,1), (-1,1)):
            xyz = [0] * 3
            for axis, value in zip(directions, (1, u, v)):
                xyz[abs(axis)-1] = value * (16384 if axis > 0 else -16384)
            quad.append([*xyz, .5 + u*(.5-.5/image.width), .5 - v*(.5-.5/image.height), .5, .5])
        batches[stem, None].append(np.array(quad, np.float32)[[0,1,2,0,2,3]])
    if any(light is None for _, light in batches):
        lights[None] = save(out, "white", Image.new("RGB", (1, 1), "white"))


def grid_light(lumps, world, et=False):
    """Trilinear light-grid sampler, omitting the empty samples inside solid walls."""
    step = np.array(world.get("gridsize", "64 64 128").split(), float)
    low, high = np.frombuffer(lumps[7], "<f4", 6).reshape(2, 3)
    start = np.ceil(low / step)
    dims = (np.floor(high / step) - start + 1).astype(int)
    grid = np.frombuffer(lumps[15], "u1").reshape(-1, 8)
    corners = np.indices((2, 2, 2)).reshape(3, -1).T

    def sample(origin, normals=None):
        if len(grid) != dims.prod():
            return np.full(3, 128.)
        position = np.clip(origin / step - start, 0, dims-1)
        cell = position.astype(int)
        t = position - cell
        xyz = np.minimum(cell + corners, dims-1)
        values = grid[np.ravel_multi_index(xyz.T, dims, order="F")]
        weights = np.where(corners, t, 1-t).prod(axis=1) * values[:, :3].any(axis=1)
        if not weights.sum():
            return np.full(3, 128.)
        if normals is not None:
            # RB_CalcDiffuseColor: the grid's light from its own direction.
            lng, lat = values[:, 6]*np.pi/128, values[:, 7]*np.pi/128
            way = weights @ np.stack([np.cos(lat)*np.sin(lng), np.sin(lat)*np.sin(lng), np.cos(lng)], 1)
            way /= max(np.linalg.norm(way), 1e-9)
            facing = np.clip(normals @ way, 0, None)[:, None]
            ambient, beam = values[:, :3].astype(float), values[:, 3:6].astype(float)
            if et:
                # Each sample is full at 255 after two overbright bits, and
                # r_ambientScale keeps half of the ambient part.
                ambient, beam = (v*(63.75/np.maximum(63.75, v.max(1, keepdims=True))) for v in (ambient, beam))
                ambient *= .5
            return (weights @ ambient + facing*(weights @ beam)) / weights.sum()
        # Without normals: the average over a sphere.
        return weights @ (values[:, :3] + .25*values[:, 3:6]) / weights.sum()
    return sample


def smooth(points):
    """Outward normals, shared where vertices are. id winds its fronts clockwise."""
    t = points.reshape(-1, 3, 3)
    face = np.repeat(np.cross(t[:, 2]-t[:, 0], t[:, 1]-t[:, 0]), 3, 0)
    _, which = np.unique(points.round(2), axis=0, return_inverse=True)
    which = np.ravel(which)
    total = np.zeros((which.max()+1, 3))
    np.add.at(total, which, face)
    total = total[which]
    return total/np.maximum(np.linalg.norm(total, axis=1, keepdims=True), 1e-9)


def gloss(image):
    white = Image.new("RGBA", image.size, "white")
    white.putalpha(image.convert("RGBA").getchannel("A"))
    return white


def spinning(points):
    """autosprite2: a quad that turns about its long axis. Each corner becomes
    the middle of its short edge and how far it lies to one side of it."""
    points = points.copy()
    for quad in points.reshape(-1, 6, points.shape[1]):
        corners, which = np.unique(quad[:, :3].round(3), axis=0, return_inverse=True)
        if len(corners) != 4:
            continue
        pairs = sorted((np.linalg.norm(corners[a]-corners[b]), a, b) for a in range(4) for b in range(a))[:2]
        ends = {}
        for length, a, b in pairs:
            ends[a] = ends[b] = (corners[a]+corners[b])/2, length/2
        if len(ends) != 4:
            continue
        axis = ends[pairs[1][1]][0]-ends[pairs[0][1]][0]
        axis = axis*np.sign(axis[np.abs(axis).argmax()])
        normal = np.cross(quad[1, :3]-quad[0, :3], quad[2, :3]-quad[0, :3])
        side = np.cross(axis, normal)
        for row, corner in enumerate(np.ravel(which)):
            middle, half = ends[corner]
            quad[row, 5:7] = np.sign(np.dot(corners[corner]-middle, side))*half, 0
            quad[row, :3] = middle
    return points


def facing(points):
    """Quads that always face the camera: the middle, and each corner's way out of it."""
    points = points.copy()
    for quad in points.reshape(-1, 6, points.shape[1]):
        corners = np.unique(quad[:, :3], axis=0)
        middle = corners.mean(0)
        reach = np.linalg.norm(quad[0, :3]-middle)*.7071
        side = np.sign(quad[:, 3:5]-quad[:, 3:5].mean(0))
        quad[:, :3] = middle
        quad[:, 5:7] = side*(reach, -reach)
        quad[:, 3:5] = .5+.5*side
    return points


def mover_models(files, name, entities, lumps, moving):
    """The model an id mover carries in place of its brush, in its resting pose."""
    order = {id(e): i for i, e in enumerate(moving.values())}
    carried = [e for e in entities if id(e) in order and e.get("model2")]
    for entity, (key, points) in owned_models(files, entities, lumps, carried):
        yield order[id(entity)], key, points


def owned_models(files, entities, lumps, carried):
    from idactors import Actor, axis
    sample = grid_light(lumps, entities[0])
    for entity in carried:
        actor = Actor("q3")
        actor.model(canonical(entity["model2"]))
        origin = np.array(entity.get("origin", "0 0 0").split(), float)
        turn = axis(*(np.array([0, float(entity.get("angle", 0)) if entity["classname"] == "func_pendulum" else 0, 0]) * (32768 / 180)))
        for key, parts in actor.parts.items():
            part = np.concatenate(parts)
            points = np.zeros((len(part), 11), np.float32)
            points[:, :3] = part[:, :3] @ turn + origin
            points[:, 3:5] = part[:, 3:5]
            points[:, 7:10] = sample(origin, smooth(points[:, :3]))
            points[:, 10] = 255
            yield entity, (re.sub(r"\.(tga|jpg)$", "", key), points)


def absent(files, name, entities):
    """Brush models an ET map script deletes or hides as the map starts."""
    gone, state = spawned(files, name)
    # Buildings wait for an engineer unless flagged as built, and their stages are loose brushes.
    unbuilt = {"func_constructible": lambda f: not f & 1, "func_brushmodel": lambda f: True,
               "func_static": lambda f: f & 1, "func_explosive": lambda f: f & 1, "func_rotating": lambda f: f & 2}
    return {int(e["model"][1:]) for e in entities if e.get("model", "").startswith("*")
            and (e.get("classname") in unbuilt and unbuilt[e["classname"]](int(e.get("spawnflags", 0) or 0)) or e.get("scriptname", "").lower() in gone or state.get(e.get("targetname", "").lower()) == "invisible")}


def spawned(files, name):
    """Script names a map removes, and the state it sets by target name, before play.

    G_Script runs every spawn event, and those set off triggers of their own."""
    script = f"maps/{name}.script"
    if script not in files:
        return set(), {}
    text = re.sub(r"/\*.*?\*/|//[^\n]*", "", read(files, script).decode("latin1").lower(), flags=re.S)
    owners, stack, head = {}, [], ""
    for line in text.splitlines():
        for word in re.findall(r"[{}]|[^{}]+", line.strip()):
            word = word.strip()
            if word == "{":
                stack.append(" ".join(head.split()))
                head = ""
            elif word == "}":
                stack and stack.pop()
            elif word and len(stack) == 2:
                owners.setdefault(stack[0], {}).setdefault(stack[1], []).append(word.replace('"', "").split())
            elif word:
                head = word
    gone, state, memory, busy = set(), {}, defaultdict(int), []

    def run(owner, event):
        if (owner, event) in busy or event not in owners.get(owner, {}):
            return
        busy.append((owner, event))
        for verb, *args in owners[owner][event]:
            if verb == "remove":
                gone.add(owner)
            elif verb == "setstate" and len(args) == 2:
                state[args[0]] = args[1]
            elif verb == "trigger" and len(args) == 2:
                run(owner if args[0] == "self" else args[0], "trigger " + args[1])
            elif verb == "wait" and args and args[0].isdigit() and int(args[0]) > 2000:
                break  # long after everyone has spawned
            elif verb in ("accum", "globalaccum") and len(args) == 3:
                key = (verb == "accum" and owner, args[0])
                op, value = args[1], int(args[2]) if args[2].lstrip("-").isdigit() else 0
                now = memory[key]
                if op == "set":
                    memory[key] = value
                elif op == "inc":
                    memory[key] += value
                elif op == "bitset":
                    memory[key] |= 1 << value
                elif op == "bitreset":
                    memory[key] &= ~(1 << value)
                elif {"abort_if_less_than": now < value, "abort_if_greater_than": now > value,
                      "abort_if_not_equal": now != value, "abort_if_equal": now == value,
                      "abort_if_bitset": now >> max(value, 0) & 1, "abort_if_not_bitset": not now >> max(value, 0) & 1}.get(op):
                    break
        busy.pop()

    for owner in owners:
        run(owner, "spawn")
    return gone, state


def switched(files, name, entities):
    """Battery's sliding gates and hatch: a script moves them when somebody works the switch."""
    if name != "battery":
        return
    script = read(files, f"maps/{name}.script").decode("latin1").lower()
    speed = {k: float(v) for k, v in re.findall(r"gotomarker\s+(\S+)\s+([\d.]+)", script)}
    spot = {e["targetname"].lower(): np.array(e["origin"].split(), float) for e in entities if e.get("targetname") and e.get("origin")}
    for e in entities:
        key = e.get("scriptname", "").lower()
        if m := re.fullmatch(r"(front|left|right)door_invtrig1|(hatch)_controller", key):
            e.update(classname="script_switch", part=m[1] or m[2])
        elif m := re.fullmatch(r"(front|left|right)door_(lever1|left|right)", key):
            # The gates start shut with the lever up; down it opens them.
            rest, end = ("_uppos", "_uppos") if m[2] == "lever1" else ("_pc1", "_pc2")
            home = np.array(e["origin"].split(), float)
            e.update(classname="script_slide", part=m[1], sort="1" if m[2] == "lever1" else "2", speed=str(speed[key + end]),
                     delta=" ".join(map(str, spot[key + end] - home)), wait="0" if m[2] == "lever1" else "0.85", initial=str(int(m[2] == "lever1")))
        elif key == "hatch":
            e.update(classname="script_slide", part="hatch", sort="4", speed="180", turns="270 0 0", wait="0.05", initial="0")


def game_models(files, name, entities, lumps):
    # Q3 misc_model is already in the BSP triangle soup. ET spawns these separately.
    from idactors import Actor, axis
    script = f"maps/{name}.script"
    states = {}
    if script in files:
        text = re.sub(r"/\*.*?\*/|//[^\n]*", "", read(files, script).decode("latin1").lower(), flags=re.S)
        states = spawned(files, name)[1]
        # What each mover does before play starts: turn, or ride another model's tag.
        turned, riding = {}, {}
        for owner, block in re.findall(r"(?m)^\s*([\w.\-]+)\s*\{\s*[^{}]*?\bspawn\s*\{([^{}]*)\}", text):
            if found := re.search(r"\bfaceangles\s+(\S+)\s+(\S+)\s+(\S+)", block):
                turned[owner] = np.array([float(v) for v in found.groups()])
            if found := re.search(r"\battachtotag\s+(\S+)\s+(\S+)", block):
                riding[owner] = found.groups()
    else:
        turned, riding = {}, {}
    sample = grid_light(lumps, entities[0], True)
    cache = {}
    there = standing(files, name, entities)
    named = {e["targetname"].lower(): e for e in entities if "targetname" in e}

    def model_path(entity):
        if entity.get("classname") in CHAIRS:
            return CHAIRS[entity["classname"]]
        if entity.get("classname") in CABINETS:
            return CABINETS[entity["classname"]][0]
        if entity.get("classname") == "misc_mg42":  # the tripod; the barrel turns and is drawn by the client
            return "" if int(entity.get("spawnflags", 0)) & 2 else "models/mapobjects/weapons/mg42b.md3"
        return canonical(entity.get("model" if entity.get("classname") == "misc_gamemodel" else "model2", ""))

    def spot(entity, depth=0):
        """Origin and row axes after the spawn script has run."""
        owner = entity.get("scriptname", "").lower()
        parent = named.get(riding.get(owner, ("", ""))[0]) if depth < 4 else None
        if parent is not None and model_path(parent):
            origin, turn = spot(parent, depth + 1)
            tags = Actor("et").model(model_path(parent))
            if riding[owner][1] in tags:
                at, tilt = tags[riding[owner][1]]
                return at @ turn + origin, tilt @ turn
        origin = np.array(entity.get("origin", "0 0 0").split(), float)
        angles = turned.get(owner)
        if angles is None:
            angles = np.array(entity.get("angles", "0 " + entity.get("angle", "0") + " 0").split(), float)
        return origin, axis(*(angles * (32768 / 180)))

    for entity in entities:
        path = model_path(entity)
        if not path or states.get(entity.get("targetname", "").lower()) == "invisible" or flag(entity):
            continue
        if (entity["classname"] == "misc_mg42" or entity["classname"] in CABINETS) and entity not in there:
            continue
        skin = canonical(entity.get("skin", ""))
        if (path, skin) not in cache:
            actor = Actor("et")
            tags = actor.model(path, skin=actor.skin(skin) if skin in files else None)
            if entity["classname"] in CABINETS:
                _, tag, box = CABINETS[entity["classname"]]
                for key, place in tags.items():
                    if key.lower().startswith(tag):
                        actor.model(box, transform=place)
            cache[path, skin] = [(key, np.concatenate(parts)) for key, parts in actor.parts.items()]
        origin, turn = spot(entity)
        if entity["classname"] == "misc_mg42":
            origin = origin - np.array([0, 0, 24.0])
        scale = np.array(entity.get("modelscale_vec", entity.get("modelscale", "1")).split(), float)
        transform = scale[:, None] * turn
        for key, part in cache[path, skin]:
            points = np.zeros((len(part), 11), np.float32)
            points[:, :3] = part[:, :3] @ transform + origin
            points[:, 3:5] = part[:, 3:5]
            points[:, 7:10] = sample(origin, smooth(points[:, :3]))
            points[:, 10] = 255
            yield re.sub(r"\.(tga|jpg)$", "", key), points


def cables(entities, lumps):
    """misc_beam: a line from one mover to another, as a square rod two units across."""
    from idactors import axis
    named = {e["targetname"]: e for e in entities if "targetname" in e}
    sample = grid_light(lumps, entities[0], True)
    for e in entities:
        if e.get("classname") != "misc_beam" or e.get("target") not in named:
            continue
        a = np.array(named.get(e.get("message"), e)["origin"].split(), float)
        b = np.array(named[e["target"]]["origin"].split(), float)
        along = (b-a)/max(np.linalg.norm(b-a), 1e-6)
        side = np.cross(along, [0, 0, 1] if abs(along[2]) < .9 else [1, 0, 0])
        side /= np.linalg.norm(side)
        other = np.cross(along, side)
        ring = [side+other, other-side, -side-other, side-other]
        points = np.zeros((24, 11), np.float32)
        for i in range(4):
            p, q = ring[i], ring[(i+1) % 4]
            for j, (at, off, u) in enumerate(((a, p, 0), (a, q, 1), (b, p, 0), (b, p, 0), (a, q, 1), (b, q, 1))):
                points[i*6+j, :3] = at+off
                points[i*6+j, 3:5] = u, np.linalg.norm(at-a)/64
        points[:, 7:10] = sample((a+b)/2, np.tile([0, 0, 1.0], (24, 1)))
        points[:, 10] = 255
        yield canonical(e["shader"]), points


def terrain_layers(points):
    # The renderer has one diffuse sampler. Subdivide transition triangles once
    # and share five preblended materials, preserving both endpoint textures.
    triangles = points.reshape(-1, 3, points.shape[1])
    mixed = np.ptp(triangles[:, :, 10], axis=1) > 0
    a, b, c = triangles[mixed].transpose(1, 0, 2)
    ab, bc, ca = (a+b)/2, (b+c)/2, (c+a)/2
    split = np.stack([a, ab, ca, ab, b, bc, ca, bc, c, ab, bc, ca], axis=1)
    triangles = np.concatenate((triangles[~mixed], split.reshape(-1, 3, points.shape[1])))
    weights = np.rint(triangles[:, :, 10].mean(axis=1) * (4/255))
    for level in np.unique(weights):
        yield level / 4, triangles[weights == level].reshape(-1, points.shape[1])


def compile_map(game, name, out):
    name = name.lower()
    files, scripts = archives(game, game == "q3" and name.startswith(("mp", "texturegrab")))
    data = read(files, f"maps/{name}.bsp")
    if struct.unpack_from("<4si", data) != (b"IBSP", {"q3": 46, "et": 47}[game]):
        raise ValueError(f"Unexpected BSP format for {name}")
    lumps = [memoryview(data)[o:o+n] for o, n in struct.iter_unpack("<ii", data[8:144])]
    shaders = [(canonical(s.split(b"\0")[0].decode("latin1")), flags, contents)
               for s, flags, contents in struct.iter_unpack("<64sII", lumps[1])]
    text = bytes(lumps[0]).decode("latin1")
    entities = [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block))
                for block in re.findall(r'\{([^{}]*)\}', text)]
    if game == "et":
        switched(files, name, entities)
        idrails.scripted(name, entities)
    raw = np.frombuffer(lumps[10], "<f4").reshape(-1, 11)
    verts = np.column_stack((raw[:, :7], raw.view("u1")[:, 40:44]))
    indices = np.frombuffer(lumps[11], "<i4")
    lightmaps = np.frombuffer(lumps[14], "u1").reshape(-1, 128, 128, 3)
    batches = defaultdict(list)
    textures, lights, curved = {}, {}, []
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    skies = defaultdict(int)
    terrain = {key for key, _, _ in shaders
               for stage in re.findall(r"\{([^{}]*)\}", scripts.get(key, ""))
               if re.search(r"alphagen\s+vertex", stage)
               and re.search(r"blendfunc\s+(?:blend|gl_src_alpha\s+gl_one_minus_src_alpha"
                             + (r"|gl_src_alpha\s+gl_one\b)" if game == "et" else ")"), stage)}
    faded = set()

    unlit = {key for key, shader in scripts.items()
             if re.search(r"surfaceparm\s+nolightmap", shader)
             and not re.search(r"rgbgen\s+(?:exactvertex|vertex|lightingdiffuse)", shader)}

    import worldstages, worldmovers, worldlight
    (out/"lighting.lzma").write_bytes(worldlight.encode(lumps,entities[0],scripts))
    moving = worldmovers.collect(entities, absent(files, name, entities) if game == "et" else ())
    movers = list(moving.values())
    owners = {}
    model_faces = list(struct.iter_unpack("<6f4i", lumps[7]))
    for owner, model in enumerate(moving):
        first, count = model_faces[model][6:8]
        owners.update(dict.fromkeys(range(first,first+count),owner))
    owned = {}
    programs, sources = {}, {}

    def resolve(name, alpha=True):
        # Many textures carry an alpha channel nothing reads, some all zero.
        # A stage that ignores it must not be multiplied by it.
        path = texture(files, name)
        if name in ("$whiteimage", "*white"):
            path, alpha = "$whiteimage", False
            if (path, alpha) not in sources:
                sources[path, alpha] = save(out, "white_stage", Image.new("RGB", (1, 1), "white"))
        if not path:
            return None
        if (path, alpha) not in sources:
            image = picture(files, path)
            sources[path, alpha] = save(out, f"stage{len(sources)}", gloss(image) if alpha == "gloss" else image if alpha else image.convert("RGB"))
        return sources[path, alpha]

    def emit(key, light, points, owner=-1):
        if not len(points):
            return
        shader = scripts.get(key, "")
        if re.search(r"deformvertexes\s+autosprite\s", shader) and len(points) % 6 == 0:
            points = facing(points)
            if "$lightmap" not in shader:
                light = -1
        elif re.search(r"deformvertexes\s+autosprite2", shader) and len(points) % 6 == 0:
            points = spinning(points)
            if "$lightmap" not in shader:
                light = -1
        if not len(lightmaps) and game == "q3":
            light = -1
        if key in unlit:
            light = -1
            points[:, 7:10] = 128
        fade = game == "et" and key in terrain and bool(worldstages.program(shader, resolve, True))
        variants = terrain_layers(points) if key in terrain and not fade else [(None, points)]
        for alpha, a in variants:
            if (key, alpha, owner) not in textures:
                uv = np.eye(3, dtype=np.float32)
                stages = worldstages.program(shader, resolve, fade, game == "q3") if alpha is None else []
                stem = f"tex{len(textures)}"
                if stages:
                    programs[stem] = stages
                else:
                    image = diffuse(files, key, shader, uv=uv, vertex_alpha=alpha)
                    if image and not shader:
                        image = image.convert("RGB")
                    stem = save(out, stem, image) if image else None
                textures[key, alpha, owner] = stem, None if np.array_equal(uv, np.eye(3)) else uv
            stem, uv = textures[key, alpha, owner]
            if not stem:
                continue
            if uv is not None:
                a[:, 3:5] = a[:, 3:5] @ uv[:2, :2] + uv[2, :2]
            if light not in lights:
                if light < 0:
                    lights[light] = "vertex"
                else:
                    rgb = (lightmaps[light] if len(lightmaps) else
                           np.asarray(picture(files, f"maps/{name}/lm_{light:04}.tga"))[:, :, :3])
                    lights[light] = save(out, f"lm{light}", lighting(rgb))
            batches[stem, light].append(a)
            owned[stem] = owner
            if fade:
                faded.add(stem)

    windows = []
    stream = Brushes()
    hidden = absent(files, name, entities) if game == "et" else set()
    offsets = models_and_brushes(lumps, entities, shaders, stream, moving, hidden)
    print(name, "starts without", len(hidden), "brush models") if hidden else None
    hidden = {i for m in hidden for i in range(model_faces[m][6], model_faces[m][6]+model_faces[m][7])}
    for i, face in enumerate(struct.iter_unpack("<26i", lumps[13])):
        if i in hidden:
            continue
        sid, _, kind, first, count, start, size, light = face[:8]
        width, height = face[-2:]
        key, flags, contents = shaders[sid]
        if kind == 2:
            a = patch(verts[first:first+count], width, height)
            a[:, :3] += offsets[i]
            if i in owners:
                worldmovers.turn(a, movers[owners[i]])
            if contents & SOLID and i not in owners:
                shape = a[:, :3]
                if game == "q3":
                    shape = curve_shape(verts[first:first+count, :3], width, height) + offsets[i]
                curved.append((contents, shape, footing(flags)))
        if flags & SKY:
            skies[key] += size
        if flags & (SKY | NODRAW) or kind == 4:
            continue
        if kind != 2:
            if not size:
                continue
            a = verts[first + indices[start:start+size]]
            if kind == 5:
                instances = verts[first+height:first+height+width]
                a = np.tile(a, (width, 1, 1))
                a[:, :, :3] += instances[:, None, :3]
                a[:, :, 7:] = instances[:, None, 7:]
                a = a.reshape(-1, verts.shape[1])
            a[:, :3] += offsets[i]
            if i in owners:
                worldmovers.turn(a, movers[owners[i]])
        if re.search(r"(?m)^\s*(?:surfaceparm\s+)?portal\s*$|sort\s+portal", scripts.get(key, "")):
            windows.append((key, a[:, :3].reshape(-1, 3, 3).astype(float)))
        if game == "et" and re.search(r"rgbgen\s+lightingdiffuse", scripts.get(key, "")):
            # Lit only on entities. In the map itself it comes out black.
            key += "|dark"
            scripts[key] = "{\nmap $whiteimage\nblendfunc gl_one gl_zero\nrgbgen const ( 0 0 0 )\n}"
        emit(key, light, a, owners.get(i,-1))
    for contents, points, floor in curved:
        if not len(points):
            continue
        hulls, valid = patch_collision([points])
        stream.add(contents, hulls, bytes([floor]) * int(valid.sum()) * 5, True)
    if game == "et":
        boxes = posts(standing(files, name, entities))
        stream.add(1, boxes, bytes([1]) * (len(boxes)//100*6))
    hulls, ground = stream.write()
    spans = stream.spans
    (out / "collision.bin").write_bytes(hulls)
    if game == "et":
        (out / "surfaces.bin").write_bytes(ground)
        (out / "et-places.bin").write_bytes(places(lumps, shaders, [e for e in standing(files, name, entities) if e["classname"] == "misc_mg42"],
                                                    [e for e in entities if flag(e) and spawned(files, name)[1].get(e.get("targetname", "").lower()) != "invisible"]))
        for key, points in game_models(files, name, entities, lumps):
            emit(key, -1, points)
        for key, points in cables(entities, lumps):
            emit(key, -1, points)
    if game == "q3":
        for owner, key, points in mover_models(files, name, entities, lumps, moving):
            emit(key, -1, points, owner)
    vertex_light(out, batches)
    if skies:
        skybox(files, scripts.get(max(skies, key=skies.get), ""), out, batches, lights)
    materials = []
    with (out / "mesh.bin").open("wb") as stream:
        for (tex, light), parts in batches.items():
            points = np.concatenate(parts)
            packed = np.empty((len(points), 8), "<f4")
            packed[:, :7] = points[:, :7]
            if tex in faded:  # the layer's share of 255, then half the light coordinate
                packed[:, 5] = np.clip(packed[:, 5], 0, 1)*.5 + points[:, 10]
            packed.view("<u4")[:, 7] = len(materials)
            stream.write(packed.tobytes())
            materials.append([tex, lights[light]])
    models = list(struct.iter_unpack("<6f4i", lumps[7]))
    brushes = list(struct.iter_unpack("<3i", lumps[8]))
    def kinds(model):
        start, size = models[model][8:]
        return {shaders[s][2] & SOLID for _, n, s in brushes[start:start+size] if n} - {0}
    worldmovers.write(out,game,entities,moving,{m for m in moving if kinds(m) == {SOLID & ~1}}, spans,
                      idrails.hulls(lumps, SOLID, shaders, moving) if game == "et" else {})
    if windows:
        import worldportals
        stems = {stem: key for (key, _, _), (stem, _) in textures.items() if key in {w[0] for w in windows}}
        rows = {stems[tex]: i for i, (tex, _) in reversed(list(enumerate(materials))) if tex in stems}
        ranges = {k: float(m[1]) for k in {w[0] for w in windows}
                  if (m := re.search(r"alphagen\s+portal\s+([\d.]+)", scripts.get(k, "")))}
        worldportals.write(out, entities, windows, rows, ranges)
    worldstages.write(out, materials, programs, {i:owned.get(row[0],-1) for i,row in enumerate(materials)})
    for row in materials[:len(batches)]:
        if row[0] in programs:
            row[0] = programs[row[0]][0][0][0]
    if game == "et":  # nobody is healed by a cabinet that is not there
        gone, state = spawned(files, name)
        entities = [e for e in entities if not e.get("classname", "").startswith(("trigger_heal", "trigger_ammo"))
                    or not (e.get("scriptname", "").lower() in gone or state.get(e.get("targetname", "").lower()) == "invisible")]
    entities = [{k: v for k, v in e.items() if isinstance(v, str)} for e in entities]
    for stem, value in (("materials", materials), ("entities", entities)):
        (out / (stem + ".json")).write_text(json.dumps(value, ensure_ascii=False), encoding="utf8")
