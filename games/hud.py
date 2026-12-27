"""Pack per-game, premultiplied RGBA sprite sheets for game_hud.blood."""
from io import BytesIO
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile

from PIL import Image

DIGITS = "zero one two three four five six seven eight nine".split()
CS = """knife usp ak47 m4a1 awp deagle mp5navy m3 hegrenade glock18 p228
        fiveseven elite mac10 tmp p90 ump45 xm1014 galil famas scout sg552
        aug g3sg1 sg550 m249 flashbang smokegrenade""".split()
TF = """axe shotgun supershotgun ng superng rpg gl pl ac sniperrifle autorifle
        flamethrower ic tranq knife railgun spanner medikit""".split()
ET = """knife luger MP40 thompson panzerfaust mg42 flamethrower mortar grenade
        mauser fg42 sten m1_garand colt kar98 m1_garand dynamite landmine
        satchel syringe medheal ammopack smokegrenade kar98_gren""".split()


def sheet(dest, game, sprites):
    atlas = Image.new("RGBA", (512, 512))
    sprites[63] = Image.new("RGBA", (1, 1), "white")
    for i, sprite in sprites.items():
        if not sprite.getbbox() or not 0 <= i < 64:
            raise ValueError(f"bad HUD sprite {game}/{i}")
        atlas.paste(sprite.resize((64, 64), Image.Resampling.LANCZOS),
                    (i % 8 * 64, i // 8 * 64))
    (dest / f"{game}.rgba").write_bytes(atlas.convert("RGBa").tobytes())


def gold(root, mod, weapons, prefix):
    folder = root / mod / "sprites"
    cache = {}

    def read(name):
        entries = {}
        for row in (folder / (name + ".txt")).read_text(encoding="latin1").splitlines():
            fields = row.split()
            if len(fields) >= 7 and fields[1] == "640":
                entries[fields[0]] = fields[2:7]
        return entries

    def crop(entry):
        name, *rect = entry
        if name not in cache:
            file = folder / (name + ".spr")
            if not file.exists():
                file = root / "valve/sprites" / file.name
            data = file.read_bytes()
            if data[:4] != b"IDSP" or unpack_from("<I", data, 4)[0] != 2:
                raise ValueError(file)
            start = 42 + 3 * unpack_from("<H", data, 40)[0]
            group, _, _, w, h = unpack_from("<5i", data, start)
            if group:
                raise ValueError(file)
            image = Image.frombytes("P", (w, h), data[start + 20:start + 20 + w*h])
            image.putpalette(data[42:start])
            # GoldSrc additive sprites store brightness against black.
            mask = image.convert("L")
            if mod == "tfc" and unpack_from("<I", data, 12)[0] == 3:
                # SPR_ALPHTEST reserves palette index 255 for transparent pixels.
                # Crosshairs use grey there, and orange for full intensity.
                mask = image.point([max(image.getpalette()[3*i:3*i+3]) for i in range(255)] + [0], "L")
            cache[name] = Image.new("RGBA", image.size, "white")
            cache[name].putalpha(mask)
        x, y, w, h = map(int, rect)
        return cache[name].crop((x, y, x+w, y+h))

    hud = read("hud")
    keys = [f"number_{i}" for i in range(10)]
    keys += ["cross", "suit_empty", "suit_full", "divider", "dmg_heat", "dmg_bio"]
    sprites = {i: crop(hud[k]) for i, k in enumerate(keys)}
    for i, name in enumerate(weapons, 1):
        fields = read(prefix + name)
        if mod == "tfc":
            if "crosshair" in fields:
                sprites[42+i] = crop(fields["crosshair"])
            if name == "sniperrifle":
                sprites[61] = crop(fields["zoom"])
            sprites[62] = Image.new("RGBA", (1, 1), "white")
        if "ammo" in fields:
            sprites[16+i] = crop(fields["ammo"])
    if mod == "cstrike":
        sprites[11] = crop(hud["suithelmet_empty"])
        sprites[12] = crop(hud["suithelmet_full"])
        sprites[48] = crop(hud["radar"])
        data = (root / "valve/sprites/640_pain.spr").read_bytes()
        start = 42 + 3 * unpack_from("<H", data, 40)[0]
        for i in range(4):
            group, _, _, w, h = unpack_from("<5i", data, start)
            if group:
                raise ValueError("unexpected damage sprite group")
            image = Image.frombytes("P", (w,h), data[start+20:start+20+w*h])
            image.putpalette(data[42:42+768])
            sprite = Image.new("RGBA", image.size, "white")
            sprite.putalpha(image.convert("L"))
            sprites[49+i] = sprite
            start += 20+w*h
    if mod == "tfc":
        for i, k in enumerate("grenade d_concussiongrenade d_mirvgrenade d_napalmgrenade d_empgrenade dmg_caltrop d_gasgrenade d_nailgrenade".split(), 19):
            sprites[16+i] = crop(hud[k])
        # The status column. A primed hand grenade shows its death notice icon.
        for i, k in [(16, "d_caltrop"), (34, "d_normalgrenade"), (43, "dmg_tranq"), (59, "dmg_concuss"), (60, "dmg_haluc")]:
            sprites[i] = crop(hud[k])
    return sprites


def build_hud(source, dest):
    dest.mkdir(parents=True, exist_ok=True)
    for game, pak in [(0, "quake3/baseq3"), (2, "wolf-et/etmain")]:
        with ZipFile(source / pak / "pak0.pk3") as archive:
            def sprite(path):
                return Image.open(BytesIO(archive.read(path + ".tga"))).convert("RGBA")

            sprites = {i: sprite(f"gfx/2d/numbers/{n}_32b") for i, n in enumerate(DIGITS)}
            if game == 0:
                sprites[10] = sprite("models/players/sarge/icon_default")
                sprites[12] = sprite("gfx/2d/crosshairb")
                sprites[13] = sprite("gfx/2d/select")
                sprites[14] = sprite("icons/noammo")
                sprites[15] = Image.new("RGBA", (1, 1), "white")  # extended Q3 atlas marker
                for i, n in enumerate("gauntlet machinegun shotgun grenade rocket lightning railgun plasma bfg".split(), 1):
                    sprites[32+i] = sprite("icons/iconw_" + n)
                sprites[11] = sprite("icons/iconr_yellow")
                sprites[54] = sprite("icons/teleporter")
                sprites[55] = sprite("icons/medkit")
                with ZipFile(source/'retail/q3a/disc/Quake3/baseq3/pak0.pk3') as retail:
                    for i, name in enumerate("iconh_green iconh_yellow iconh_red iconh_mega iconr_shard iconr_red".split(),56):
                        sprites[i] = Image.open(BytesIO(retail.read(f"icons/{name}.tga"))).convert("RGBA")
                for i, n in enumerate("machinegun shotgun grenade rocket lightning railgun plasma bfg".split(), 2):
                    sprites[16+i] = sprite("icons/icona_" + n)
                for i, n in enumerate("quad haste invis flight envirosuit regen".split(), 48):
                    sprites[i] = sprite("icons/" + n)
            else:
                sprites[10] = sprite("gfx/hud/ic_health")
                sprites[11] = sprite("gfx/hud/ic_power")
                for i, n in enumerate(ET, 1):
                    suffix = "_select" if n == "medheal" else "_1_select"
                    sprites[16+i] = sprite("icons/iconw_" + n + suffix)
                sprites[43] = sprite("gfx/limbo/skill_roll").crop((0, 0, 64, 32))
                for i, cell in enumerate((*range(54, 63), 41), 2):
                    sprites[cell] = sprite(f"gfx/hud/ranks/rank{i}")
                sprites[44] = sprite("icons/iconw_smokegrenade_1_select")
                sprites[45] = sprite("icons/iconw_silencer_1_select")
                sprites[46] = sprite("sprites/active_uniform_allied")
                sprites[47] = sprite("sprites/active_uniform_axis")
                sprites[42] = sprite("icons/iconw_pliers_1_select")
                for i, n in enumerate("soldier medic engineer fieldops covertops".split(), 1):
                    sprites[48+i] = sprite("gfx/limbo/ic_" + n)
            sheet(dest, game, sprites)
    sheet(dest, 1, gold(source / "cs16", "cstrike", CS, "weapon_"))
    sheet(dest, 3, gold(source / "tfc", "tfc", TF, "tf_weapon_"))


if __name__ == "__main__":
    import sys
    build_hud(Path.home() / "Downloads/games", Path(sys.argv[1]))
