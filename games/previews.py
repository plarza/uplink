"""Bake the right pane gallery from retail level shots and packed map geometry.
uv run --with embreex --with numpy --with pillow python games/previews.py
"""

import json
import lzma
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
from PIL import Image, ImageOps

root = Path.home() / "Downloads/games"
dist = Path(__file__).resolve().parents[1] / "dist"
shots = {}
for archive in [
    root / "retail/q3a/disc/Quake3/baseq3/pak0.pk3",
    root / "wolf-et/etmain/pak0.pk3",
]:
    with ZipFile(archive) as z:
        for n in z.namelist():
            if n.lower().startswith("levelshots/") and n.lower().endswith(
                (".jpg", ".tga")
            ):
                shots[Path(n).stem.lower()] = z.read(n)


def camera(pose, size):
    x, y, z, yaw, pitch = pose
    a, b = np.radians([yaw, pitch])
    c, s = np.cos(a), np.sin(a)
    forward = np.array([c * np.cos(b), s * np.cos(b), np.sin(b)])
    right = np.array([s, -c, 0])
    up = np.cross(right, forward)
    v, u = (np.mgrid[:size, : size * 2].reshape(2, -1).T + 0.5).T / size
    rays = forward + (u[:, None] - 1) * right + (0.5 - v[:, None]) * up
    return np.array([x, y, z], dtype="f"), rays.astype("f")


# Gallery cameras in map coordinates (x, y, z, yaw, pitch in degrees).
CAMERAS = {
    "256": (592, -640, 296, 225, -10),  # as_oilrig
    "257": (-344, -192, -412, 135, -10),  # awp_map
    "258": (1120, 352, 752, -123.4, -40.1),  # cs_747
    "259": (-384, 2496, 352, 337.5, -10),  # cs_assault
    "260": (-112, 2240, -136, 225, -10),  # cs_backalley
    "261": (-640, -1792, -272, 65, -12),  # cs_estate
    "262": (-160, 602, 351, 337.5, -10),  # cs_havana
    "263": (304, 1984, 352, 180, -10),  # cs_italy
    "264": (400, -240, 48, 106, -12),  # cs_militia
    "265": (-1432, -724, -82, 17.8, -13.4),  # cs_office
    "266": (1328, 704, 80, 180, 0),  # cs_siege
    "267": (512, -192, 272, 202.5, -10),  # de_airstrip
    "268": (128, -1216, 16, 143, -9.2),  # de_aztec
    "269": (-456, -1208, 236, 37.7, -3.3),  # de_cbble
    "270": (1350, 2816, 160, 248, -4),  # de_chateau
    "271": (-1728, -1536, 528, 45, -10),  # de_cpl_fire
    "272": (96, 2704, 256, -127.9, -11.6),  # de_cpl_mill
    "273": (-688, -816, 224, 337.5, -10),  # de_cpl_strike
    "274": (1344, 464, 160, 54.5, -13.1),  # de_dust
    "275": (-2080, 1824, 208, 59.2, -11),  # de_dust2
    "276": (-64, -136, 336, 22.5, -10),  # de_inferno
    "277": (1072, -2416, 16, 102.8, -11.3),  # de_nuke
    "278": (736, -768, 672, 135, -10),  # de_piranesi
    "279": (1776, 568, -316, 45, -10),  # de_prodigy
    "280": (-24, -812, 80, 315, -10),  # de_storm
    "281": (2624, 2176, 192, 202.5, -10),  # de_survivor
    "282": (1076, -932, 16, 337.5, -10),  # de_torn
    "283": (128, 304, 80, 337.5, -10),  # de_train
    "284": (-96, -1424, 352, 153.4, -16.1),  # de_vertigo
    "285": (-304, 48, -144, 315, -10),  # fy_iceworld
    "286": (128, 1034, 80, 292.5, -10),  # fy_iceworld2k
    "768": (384, -640, -224, 135, -10),  # 2fort
    "769": (816, 3248, 512, 225, -10),  # avanti
    "770": (1680, 896, 320, 90, -10),  # badlands
    "771": (-1120, -2688, 176, 225, -10),  # casbah
    "772": (272, 288, 208, 225, -10),  # crossover2
    "773": (-381, 1732, 6, 157.5, -10),  # cz2
    "774": (544, -240, 128, 67.5, -10),  # dustbowl
    "775": (1023, -336, 384, 112.5, -10),  # epicenter
    "776": (-1798, -280, 256, 157.5, -10),  # flagrun
    "777": (504, -72, -1192, 247.5, -10),  # hunted
    "778": (-248, 520, 200, 315, -10),  # push
    "779": (-384, -1728, 464, 337.5, -10),  # ravelin
    "780": (-336, 176, 800, 315, -10),  # rock2
    "781": (192, 0, 640, 337.5, -10),  # warpath
    "782": (-64, 0, 380, 270, -10),  # well
}


def lighting(image, uv):
    # GoldSrc atlas UVs run between luxel centers. Bilinear interpolation
    # keeps the shadow gradients without bleeding across adjacent charts.
    x, y = (uv * image.shape[1::-1] - 0.5).T
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    dx, dy = (x - i)[:, None], (y - j)[:, None]
    i1 = np.minimum(i + 1, image.shape[1] - 1)
    j1 = np.minimum(j + 1, image.shape[0] - 1)
    return (1 - dy) * ((1 - dx) * image[j, i] + dx * image[j, i1]) + dy * (
        (1 - dx) * image[j1, i] + dx * image[j1, i1]
    )


def spawn_view(index):
    path = dist / "Games" / index
    mesh = np.frombuffer(
        lzma.decompress((path / "mesh.bin.lzma").read_bytes()), "<f4"
    ).reshape(-1, 3, 8)
    scene = EmbreeScene()
    _geometry = TriangleMesh(scene, np.ascontiguousarray(mesh[:, :, :3]))
    entities = json.loads((dist / "server/Games" / index / "entities.json").read_text())
    points = [
        np.fromstring(e["origin"], sep=" ", dtype="f") + [0, 0, 24]
        for e in entities
        if "origin" in e
        and (e["classname"].startswith("info_player") or e["classname"] == "i_p_t")
    ]

    def cast(point, angle, size):
        y, x = np.mgrid[0:size, 0 : size * 2].reshape(2, -1) / size
        c, s = np.cos(angle), np.sin(angle)
        rays = np.stack([c + s * (x - 1), s - c * (x - 1), 0.42 - y], 1).astype("f")
        return scene.run(np.tile(point, (len(rays), 1)).astype("f"), rays, output=1)

    def score(pair):
        r = cast(*pair, 8)
        d = r["tfar"]
        return np.log1p(np.where(d < 8192, d, 0)).mean() + np.log1p(
            len(np.unique(r["primID"]))
        )

    pos, angle = max(
        (
            (p, a)
            for p in points[:: max(1, len(points) // 8)]
            for a in np.arange(8) * np.pi / 4
        ),
        key=score,
    )
    hit = cast(pos, angle, 128)
    ids = hit["primID"]
    tris = mesh[ids]
    u, v = hit["u"], hit["v"]
    uv = np.einsum("ij,ijk->ik", np.stack([1 - u - v, u, v], 1), tris[:, :, 3:7])
    mat = tris[:, 0, 7].view("u4")
    pixels = np.full((len(ids), 3), [124, 159, 195], dtype="f")
    lines = (path / "materials.tsv").read_text().splitlines()
    for key in np.unique(mat):
        sel = (mat == key) & (ids >= 0)
        if not sel.any():
            continue
        rgb = 1.0
        for i, stem in enumerate(lines[key].split()):
            im = np.asarray(Image.open(path / (stem + ".avif")).convert("RGB"))
            x, y = (uv[sel, 2 * i : 2 * i + 2] * im.shape[1::-1]).astype(int).T
            rgb = rgb * im[y % len(im), x % im.shape[1]]
        pixels[sel] = rgb * (2 / 255)
    return Image.fromarray(pixels.clip(0, 255).astype("uint8").reshape(128, 256, 3))


def view(index):
    gold = 256 <= int(index) < 512 or int(index) >= 768
    if index not in CAMERAS:
        return spawn_view(index)
    path = dist / "Games" / index
    mesh = np.frombuffer(
        lzma.decompress((path / "mesh.bin.lzma").read_bytes()), "<f4"
    ).reshape(-1, 3, 8)
    scene = EmbreeScene()
    _geometry = TriangleMesh(scene, np.ascontiguousarray(mesh[:, :, :3]))
    lines = (path / "materials.tsv").read_text().splitlines()
    cache = {}

    def texture(stem):
        if stem not in cache:
            with Image.open(path / (stem + ".avif")) as image:
                cache[stem] = np.asarray(
                    image.convert("RGBA" if "A" in image.getbands() else "RGB")
                )
        return cache[stem]

    pos, rays = camera(CAMERAS[index], 512)
    pixels = np.full((len(rays), 3), [124, 159, 195], dtype="f")
    active = np.arange(len(rays))
    origins = np.tile(pos, (len(rays), 1))
    # Continue through cutouts in fences, foliage and grates.
    while len(active):
        hit = scene.run(origins, rays[active], output=1)
        valid = hit["primID"] >= 0
        if not valid.all():
            hit = {k: hit[k][valid] for k in ("primID", "u", "v", "tfar")}
            active, origins = active[valid], origins[valid]
        tris = mesh[hit["primID"]]
        u, v = hit["u"], hit["v"]
        uv = np.einsum("ij,ijk->ik", np.stack([1 - u - v, u, v], 1), tris[:, :, 3:7])
        mat = tris[:, 0, 7].view("u4")
        order = np.argsort(mat, kind="stable")
        through = np.zeros(len(active), dtype=bool)
        for sel in np.split(order, np.flatnonzero(np.diff(mat[order])) + 1):
            if not len(sel):
                continue
            diffuse, light = lines[mat[sel[0]]].split()
            image = texture(diffuse)
            x, y = np.floor(uv[sel, :2] * image.shape[1::-1]).astype(int).T
            color = image[y % image.shape[0], x % image.shape[1]]
            if color.shape[1] == 4:
                through[sel] = color[:, 3] < 128
            shade = lighting(texture(light)[:, :, :3], uv[sel, 2:])
            if gold:
                shade = np.minimum(shade * 2, 255)
            pixels[active[sel]] = color[:, :3] * (shade / 255)
        active = active[through]
        origins = origins[through] + rays[active] * (hit["tfar"][through, None] + 0.125)

    # Quake's atlases include the overbright multiplier, GoldSrc's do not.
    # Lift dark interiors while retaining detail in snow and sunlit stone.
    pixels = 255 * (pixels / 255) ** 0.8
    return Image.fromarray(pixels.clip(0, 255).astype("uint8").reshape(512, 1024, 3))


def build(output):
    for line in Path(__file__).with_name("maps.tsv").read_text().splitlines():
        index, _game, name = line.split()
        image = Image.open(BytesIO(shots[name])) if name in shots else view(index)
        image = ImageOps.fit(
            image.convert("RGB"), (256, 128), method=Image.Resampling.LANCZOS
        )
        target = output / index
        target.mkdir(parents=True, exist_ok=True)
        image.save(target / "preview.jpg", quality=88)
        print(name, flush=True)


if __name__ == "__main__":
    build(dist / "Games")
