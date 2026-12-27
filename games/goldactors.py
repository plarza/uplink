"""Bake a standing frame of the supplied GoldSrc Studio v10 models."""

import lzma
import struct
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from goldworld import MODS, ROOT
from pack import publish, texture

DIST = Path(__file__).resolve().parents[1] / "dist"
GAMES = {1: "cs", 3: "tfc"}
PLAYERS = {
    1: ["terror", "urban"],
    3: [
        "scout",
        "sniper",
        "soldier",
        "demo",
        "medic",
        "hvyweapon",
        "pyro",
        "spy",
        "engineer",
        "civilian",
    ],
}
GUNS = {
    1: [
        "p_" + s
        for s in [
            "knife",
            "usp",
            "ak47",
            "m4a1",
            "awp",
            "deagle",
            "mp5",
            "m3",
            "hegrenade",
            "glock18",
            "p228",
            "fiveseven",
            "elite",
            "mac10",
            "tmp",
            "p90",
            "ump45",
            "xm1014",
            "galil",
            "famas",
            "scout",
            "sg552",
            "aug",
            "g3sg1",
            "sg550",
            "m249",
            "flashbang",
            "smokegrenade",
        ]
    ],
    3: [
        "p_crowbar",
        "p_smallshotgun",
        "p_shotgun",
        "p_nailgun",
        "p_snailgun",
        "p_srpg",
        "p_glauncher",
        "p_glauncher",
        "p_mini",
        "p_sniper",
        "p_sniper",
        "p_egon",
        "p_rpg",
        "p_spygun",
        "p_knife",
        "p_9mmhandgun",
        "p_spanner",
        "p_medkit",
        "p_grenade",
        "conc_grenade",
        "mirv_grenade",
        "napalm",
        "emp_grenade",
        "caltrop",
        "spy_grenade",
    ],
}


def pose(data, header, player):
    # All selected sequences are in group zero. At frame zero each nonempty
    # channel starts with a valid/total run header and a signed sample.
    seq = header[7] + 176 * int(player)
    name = data[seq : seq + 32].split(b"\0")[0]
    if player and name not in (b"idle", b"idle1"):
        raise ValueError(name)
    blends, anim = struct.unpack_from("<ii", data, seq + 120)
    anim += (blends // 2) * 12 * header[0]
    matrices = []
    for i in range(header[0]):
        bone = header[1] + 112 * i
        (parent,) = struct.unpack_from("<i", data, bone + 32)
        values = np.array(struct.unpack_from("<6f", data, bone + 64))
        scales = struct.unpack_from("<6f", data, bone + 88)
        channel = anim + i * 12
        for j, offset in enumerate(struct.unpack_from("<6H", data, channel)):
            if offset:
                (sample,) = struct.unpack_from("<h", data, channel + offset + 2)
                values[j] += sample * scales[j]
        x, y, z = np.sin(values[3:])
        a, b, c = np.cos(values[3:])
        m = np.eye(4)
        m[:3, 3] = values[:3]
        m[:3, :3] = [
            [b * c, c * y * x - z * a, c * y * a + z * x],
            [b * z, z * y * x + c * a, z * y * a - c * x],
            [-y, b * x, b * a],
        ]
        matrices.append(m if parent < 0 else matrices[parent] @ m)
    return np.array(matrices)


def triangles(data, offset):
    while True:
        (count,) = struct.unpack_from("<h", data, offset)
        if not count:
            return
        offset += 2
        corners = np.frombuffer(data, "<i2", abs(count) * 4, offset).reshape(-1, 4)
        offset += 8 * abs(count)
        for i in range(2, abs(count)):
            if count < 0:
                yield corners[0], corners[i - 1], corners[i]
            elif i % 2:
                yield corners[i - 1], corners[i - 2], corners[i]
            else:
                yield corners[i - 2], corners[i - 1], corners[i]


def load(game, name, player):
    folder = ROOT / MODS[GAMES[game]] / "models"
    if player:
        folder = folder / "player" / name
    data = (folder / (name + ".mdl")).read_bytes()
    if data[:8] != b"IDST\x0a\0\0\0":
        raise ValueError(name)
    header = struct.unpack_from("<18i", data, 140)
    matrices = pose(data, header, player)
    images = {}
    groups = {}
    for part in range(header[16]):
        # Default bodygroup and skin. The alternate CS bodygroup adds a bomb.
        (model,) = struct.unpack_from("<i", data, header[17] + 76 * part + 72)
        meshes, table, n, indices, vertices = struct.unpack_from(
            "<5i", data, model + 72
        )
        bones = np.frombuffer(data, "u1", n, indices)
        points = np.frombuffer(data, "<f4", 3 * n, vertices).reshape(n, 3)
        xyz = (
            np.einsum("nij,nj->ni", matrices[bones, :3, :3], points)
            + matrices[bones, :3, 3]
        )
        if not player:
            xyz = orient(game, name, xyz, matrices[bones[0], :3, :3])
        for mesh in range(meshes):
            offset, ref = struct.unpack_from("<ii", data, table + 20 * mesh + 4)
            (skin,) = struct.unpack_from("<H", data, header[15] + ref * 2)
            flags, w, h, tex = struct.unpack_from(
                "<4i", data, header[11] + 80 * skin + 64
            )
            if skin not in images:
                end = tex + w * h
                image = Image.frombytes("P", (w, h), data[tex:end])
                image.putpalette(data[end : end + 768])
                if flags & 0x40:
                    image.info["transparency"] = 255
                images[skin] = image
            corners = np.asarray(list(triangles(data, offset))).reshape(-1, 4)
            if len(corners):
                uv = corners[:, 2:] / [w, h]
                groups.setdefault(skin, []).append(
                    np.column_stack((xyz[corners[:, 0]], uv))
                )
    return [(images[k], np.concatenate(groups[k])) for k in sorted(groups)]


# Signed forward and up axes of each weapon's local attachment bone.
# Keep the posed relative transforms of multipart models (e.g. spinning barrels).
AXES = {
    1: {
        "p_knife": (-2, -3),
        "p_ak47": (-3, -2),
        "p_m4a1": (3, 2),
        "p_awp": (3, 2),
        "p_m3": (-2, 3),
        "p_fiveseven": (1, 2),
        "p_mac10": (3, 2),
        "p_tmp": (3, 2),
        "p_p90": (3, 2),
        "p_ump45": (3, 2),
        "p_xm1014": (-2, 3),
        "p_galil": (1, 2),
        "p_famas": (-1, 3),
        "p_scout": (3, 2),
        "p_sg552": (3, 2),
        "p_aug": (1, 2),
        "p_g3sg1": (3, 2),
        "p_sg550": (3, 2),
        "p_m249": (1, 2),
    },
    3: {
        "p_crowbar": (-3, 1),
        "p_smallshotgun": (-2, 3),
        "p_shotgun": (-2, 3),
        "p_nailgun": (-2, -3),
        "p_snailgun": (-2, -3),
        "p_rpg": (1, 3),
        "p_srpg": (1, 3),
        "p_glauncher": (3, 2),
        "p_mini": (-2, 3),
        "p_sniper": (2, 3),
        "p_spygun": (1, -3),
        "p_knife": (-3, -1),
        "p_9mmhandgun": (3, 2),
        "p_spanner": (3, -1),
        "p_medkit": (3, -2),
        "p_grenade": (2, -1),
    },
}


def orient(game, name, xyz, rotation):
    if name in AXES[game]:
        f, u = AXES[game][name]
        forward = rotation[:, abs(f) - 1] * np.sign(f)
        up = rotation[:, abs(u) - 1] * np.sign(u)
        aligned = xyz @ np.column_stack((forward, np.cross(up, forward), up))
        # These receivers are pitched relative to their attachment axes.
        if name in ("p_p90", "p_ump45"):
            return pitch(aligned, 16)
        return aligned
    x, y, z = xyz.T
    if game == 1 and name == "p_elite":
        # The idle pose points the pistols in opposite directions.
        return pitch(np.column_stack((abs(y), np.sign(y) * (3 + z - 55), x)), -5)
    if game == 1 and name in ("p_glock18", "p_p228", "p_usp", "p_deagle"):
        return pitch(np.column_stack((-y, -z, x)), 11 if name == "p_usp" else 8)
    if name == "p_egon":
        return pitch(xyz, 24)
    return xyz


def pitch(xyz, degrees):
    x, y, z = xyz.T
    angle = np.deg2rad(degrees)
    c, s = np.cos(angle), np.sin(angle)
    return np.column_stack((x * c - z * s, y, x * s + z * c))


def export(dist, game, key, name):
    player = key.startswith("player")
    groups = load(game, name, player)
    xyz = np.concatenate([v[:, :3] for _, v in groups])
    low, high = xyz.min(0), xyz.max(0)
    axis = 2 if player else 0
    origin = (low + high) / 2
    origin[axis] = low[axis]
    scale = (64 if player else 24) / (high[axis] - low[axis])
    pool = dist / "Games/textures"
    pool.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist) as work:
        stage = Path(work) / key
        stage.mkdir()

        def save(image):
            path = Path(work) / "image.png"
            image.save(path, compress_level=1)
            return "../../" + texture(path, pool)

        white = save(Image.new("RGB", (1, 1), "white"))
        with (
            lzma.open(stage / "mesh.bin.lzma", "wb", preset=0) as mesh,
            (stage / "materials.tsv").open("w") as table,
        ):
            for material, (image, v) in enumerate(groups):
                print(save(image), white, sep="\t", file=table)
                packed = np.empty((len(v), 8), dtype="<f4")
                packed[:, :3] = (v[:, :3] - origin) * scale
                packed[:, 3:5] = v[:, 3:5]
                packed[:, 5:7] = 0.5
                packed.view("<u4")[:, 7] = material
                mesh.write(packed.tobytes())
        publish(stage, dist / "Games/actors" / str(game) / key)


def main(dist=DIST):
    for game in GAMES:
        for kind, models in (("player", PLAYERS[game]), ("gun", GUNS[game])):
            for index, name in enumerate(models, 1):
                export(dist, game, f"{kind}{index}", name)


if __name__ == "__main__":
    main()
