"""Compile the CS retail VGUI resources into Uplink's menu pack."""

import re
import shutil
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from hud import CS

ROOT = Path.home() / "Downloads/games/cs16"
MOD = ROOT / "cstrike"
RES = MOD / "resource"
VALVE = ROOT / "valve"
FONTS = Path("/System/Library/Fonts/Supplemental")
SCALE = 2


def fields(text):
    return {k.lower(): v for k, v in re.findall(r'"([^"\r\n]+)"\s*"([^"\r\n]*)"', text)}


def controls(path):
    return [
        fields(block) for block in re.findall(r"\{([^{}]*)}", path.read_text("latin1"))
    ]


def ui(name):
    return controls(RES / "UI" / (name + ".res"))


def font(name, size):
    return ImageFont.truetype(FONTS / (name + ".ttf"), size * SCALE)


strings = {}
for path in (VALVE / "resource/gameui_english.txt", VALVE / "resource/valve_english.txt", RES / "cstrike_english.txt"):
    strings.update(fields(path.read_text("utf16")))


def label(ctrl):
    key = ctrl.get("labeltext") or ctrl["label"]
    text = strings.get(key[1:].lower(), key).replace("&", "").replace(r"\n", " ")
    return " ".join(text.split())


def picture(path):
    return Image.open(path).convert("RGBA")


def info(dest, name):
    """Render the static ItemInfo children at double density, retaining each .res layout."""
    pane = Image.new("RGBA", (640, 640))
    draw = ImageDraw.Draw(pane)
    children = controls(MOD / "classes" / (name + ".res"))
    # Weapon cards sit in the running client's frame: a two to one picture
    # with a heavy border, and close lines of small type under it.
    weapon = any("price" in c.get("labeltext", "").lower() for c in children)
    rows = sorted({int(c["ypos"]) for c in children if c.get("labeltext")})
    face = font("Verdana", 7.5 if weapon else 10)
    for c in children:
        x, y, w, h = (int(c[k]) * SCALE for k in ("xpos", "ypos", "wide", "tall"))
        if weapon:
            if c.get("image"):
                art = picture(MOD / (c["image"] + ".tga"))
                w, h = 500, 500 * art.height // art.width
                x, y = 4, 129 - h // 2
            elif c.get("fieldname") == "imageBorder":
                draw.rectangle((0, 0, 507, 257), outline="#ffb000", width=4)
                continue
            elif c.get("labeltext"):
                x, y = x * 254 // 280, 284 + rows.index(y // SCALE) * 20
        if c.get("image"):
            art = picture(MOD / (c["image"] + ".tga"))
            pane.alpha_composite(art.resize((w, h), Image.Resampling.LANCZOS), (x, y))
        elif c.get("fieldname", "").lower() == "imageborder":
            draw.rectangle((x, y, x + w - 1, y + h - 1), outline="#ffb000", width=SCALE)
        elif c.get("labeltext"):
            text = label(c)
            if "price" in c["labeltext"].lower() and x:
                text = ": FREE"
            line = ""
            for word in text.split():
                if line and face.getlength(line + " " + word) > min(w, pane.width - x):
                    draw.text((x, y), line, font=face, fill="#ffb000")
                    y += 20 if weapon else 24
                    line = ""
                line = (line + " " + word).strip()
            draw.text((x, y), line, font=face, fill="#ffb000")
    pane.save(dest / (name + ".png"))


def hud_art(out):
    """Keep native pixels for weapon selection and the death notice overlay."""
    from struct import unpack_from
    from functools import lru_cache

    @lru_cache(None)
    def entries(name):
        rows = (MOD / "sprites" / (name + ".txt")).read_text("latin1").splitlines()
        return {
            r[0]: r[2:7]
            for line in rows
            if len(r := line.split()) >= 7 and r[1] == "640"
        }

    @lru_cache(None)
    def sprite(name):
        path = MOD / "sprites" / (name + ".spr")
        data = (path if path.exists() else VALVE / "sprites" / path.name).read_bytes()
        assert data[:4] == b"IDSP"
        off = 42 + 3 * unpack_from("<H", data, 40)[0]
        group, _, _, w, h = unpack_from("<5i", data, off)
        assert not group
        im = Image.frombytes("P", (w, h), data[off + 20 : off + 20 + w * h])
        im.putpalette(data[42:off])
        return im.convert("L")

    def crop(row):
        name, *rect = row
        x, y, w, h = map(int, rect)
        return sprite(name).crop((x, y, x + w, y + h))

    atlas = Image.new("L", (1024, 512))
    hud = entries("hud")
    for i, name in enumerate(CS):
        weapon = crop(entries("weapon_" + name)["weapon_s"])
        atlas.paste(weapon, (i % 5 * 192, i // 5 * 48))
        icon = crop(hud.get("d_" + name, hud["d_grenade"]))
        atlas.paste(icon, (i % 16 * 64 + (64 - icon.width) // 2, 288 + i // 16 * 24))
    for i in range(4):
        atlas.paste(crop(hud[f"bucket{i + 1}"]), (i * 24, 336))
    atlas.paste(crop(hud["bucket5"]), (226, 336))
    atlas.paste(crop(hud["d_skull"]), (112, 336))
    atlas.paste(crop(hud["d_headshot"]), (160, 336))
    atlas.paste(crop(hud["selection"]), (576, 240))
    atlas.paste(255, (200, 336, 220, 356))
    for i, name in enumerate(("flash_empty", "flash_full", "flash_beam")):
        atlas.paste(crop(hud[name]), (256 + i * 32, 336))
    # Names and speech are drawn below row 512 by the app.
    path = out / "files/hud/cs.rgba"
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(Image.merge("RGBA", (atlas,) * 4).tobytes())
    scope = Image.new("L", (512, 512))
    for suffix, pos in [
        ("_nw", (0, 0)),
        ("_ne", (256, 0)),
        ("_sw", (0, 256)),
        ("", (256, 256)),
    ]:
        scope.paste(
            picture(MOD / f"sprites/scope_arc{suffix}.tga").getchannel("A"), pos
        )
    (path.parent / "cs_scope.mask").write_bytes(scope.tobytes())
    sprays(path.parent / "sprays.mask")


def sprays(path):
    """The logos a player may choose, eight to a row. A pixel is how much ink is there."""
    sheet = Image.new("L", (512, 512))
    logos = sorted((VALVE / "logos").glob("*.[bB][mM][pP]"), key=lambda p: p.name.lower())
    for i, logo in enumerate(logos):
        with Image.open(logo) as im:
            sheet.paste(Image.frombytes("L", im.size, im.tobytes()), (i % 8 * 64, i // 8 * 64))
    path.write_bytes(sheet.tobytes())
    print(len(logos), "logos")


def overviews(out):
    """The pictures the original flies over, by the number of the map. Pure green is a hole."""
    import numpy as np

    for row in (Path(__file__).parent / "maps.tsv").read_text().splitlines():
        ident, game, stem = row.split()[:3]
        text = MOD / f"overviews/{stem}.txt"
        if game != "cs" or not text.exists():
            continue
        words = re.sub(r"//.*", "", text.read_text("latin1")).split()
        at = {w.lower(): i for i, w in reversed(list(enumerate(words)))}
        put = [words[at["zoom"] + 1], *words[at["origin"] + 1:at["origin"] + 4], words[at["rotated"] + 1], words[at["height"] + 1]]
        art = np.array(Image.open(MOD / f"overviews/{stem}.bmp").convert("RGBA"))
        art[(art[:, :, 0] < 16) & (art[:, :, 1] > 239) & (art[:, :, 2] < 16)] = 0
        if art.shape != (768, 1024, 4):
            raise ValueError(stem)
        dest = out / "files" / ident
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "overview.rgba").write_bytes(art.tobytes())
        (dest / "overview.txt").write_text(" ".join(put) + "\n")


def spray_menu(dest):
    """What Options, Multiplayer lists: the logos as white ink, their names, the colours."""
    sprays(dest / "logos.png")
    ink = Image.frombytes("L", (512, 512), (dest / "logos.png").read_bytes())
    Image.merge("RGBA", [Image.new("L", ink.size, 255)] * 3 + [ink]).save(dest / "logos.png")
    logos = sorted((p.stem for p in (VALVE / "logos").glob("*.[bB][mM][pP]")), key=lambda s: s.lower())
    inks = [strings["valve_" + c] for c in "orange yellow blue ltblue green red brown ltgray dkgray".split()]
    (dest / "logos.txt").write_text("\t".join(logos) + "\n" + "\t".join(inks) + "\n")


def command_menu(dest):
    """commandmenu.txt as rows of depth, key, words, order and the one map it is for."""
    text = re.sub(r"^\s*//.*$", "", (MOD / "commandmenu.txt").read_text("latin1"), flags=re.M)
    words = re.findall(r'"([^"\r\n]*)"|([{}]|\w+)', text)
    said = {k.lower(): v for k, v in strings.items()}
    orders = {"!MAPBRIEFING": "brief", "timeleft": "time", "adjust_crosshair": "cross", "cl_righthand 0": "left",
              "cl_righthand 1": "right", "chooseteam": "team", "drop": "drop"}
    rows, depth, line, place = [], 0, [], ""

    def put(order):
        key, label = line[0], line[1]
        rows.append("\t".join([str(depth), key, said.get(label[1:].lower(), label.lstrip("#")).strip("'").replace("&", ""), order, place]))

    for quoted, bare in words:
        if bare == "MAP":
            place = None
        elif bare and place is None:
            place = bare
        elif bare == "{":
            put("open")
            depth, line, place = depth + 1, [], ""
        elif bare == "}":
            depth, line = depth - 1, []
        elif quoted:
            line.append(quoted)
            order = orders.get(quoted) or ("say " + quoted[9:] if quoted.startswith("say_team ") else None)
            if len(line) == 3 and order:
                put(order)
                line, place = [], ""
    (dest / "commands.txt").write_text("\n".join(rows) + "\n")
    # What showbriefing puts up, by the number of the map.
    briefs = []
    for row in (Path(__file__).parent / "maps.tsv").read_text().splitlines():
        ident, game, stem = row.split()[:3]
        path = MOD / f"maps/{stem}.txt"
        if game == "cs" and path.exists():
            lines = [" ".join(s.split()) for s in path.read_text("latin1").splitlines()]
            briefs.append(ident + "\t" + "\t".join(lines).rstrip("\t"))
    (dest / "briefs.txt").write_text("\n".join(briefs) + "\n")


def combat_art(out):
    from goldsprites import sprite, decals
    from struct import unpack_from

    atlas = Image.new("RGBA", (1024, 1024))
    index = 0
    for i in range(1, 5):
        for im, _, _ in sprite(MOD / f"sprites/muzzleflash{i}.spr"):
            atlas.paste(
                im.convert("RGBA"),
                (128 * index + (128 - im.width) // 2, (128 - im.height) // 2),
            )
            index += 1
    assert index == 8
    for i, (im, _, _) in enumerate(sprite(VALVE / "sprites/bloodspray.spr")):
        atlas.paste(im.convert("RGBA"), (i * 64, 128))
    for i, (im, _, _) in enumerate(sprite(VALVE / "sprites/blooddrop.spr")):
        atlas.paste(im.convert("RGBA"), (i * 16, 192))
    # Side wall texture coordinates from the three shell models.
    for i, name in enumerate(["pshell", "rshell", "rshell_big"]):
        data = (MOD / f"models/{name}.mdl").read_bytes()
        table = unpack_from("<I", data, 184)[0]
        w, h, start = unpack_from("<III", data, table + 68)
        im = Image.frombytes("P", (w, h), data[start : start + w * h])
        im.putpalette(data[start + w * h : start + w * h + 768])
        atlas.paste(im.convert("RGBA"), (128 * i, 256))
    for key, im, _ in decals(MOD / "decals.wad"):
        spot = {f"{{shot{i + 1}": (16 * i, 320) for i in range(5)} | {
            "{bproof1": (80, 320), "{scorch1": (640, 128), "{scorch2": (736, 128)}
        if at := spot.get(key.lower()):
            atlas.paste(im.convert("RGBA"), at)
    atlas.paste(next(iter(sprite(MOD / "sprites/effects/rain.spr")))[0].convert("RGBA"), (960, 336))
    # The round shadow under a player: black, as deep as its index says.
    disc = (MOD / "sprites/shadow_circle.spr").read_bytes()[42+768+20:][:4096]
    atlas.paste(Image.merge("RGBA", [Image.new("L", (64, 64))] * 3 + [Image.frombytes("L", (64, 64), disc)]), (832, 128))
    # Who is where on the overview.
    for x, name in ((896, "iplayerblue"), (928, "iplayerred")):
        atlas.paste(next(iter(sprite(VALVE / f"sprites/{name}.spr")))[0].convert("RGBA"), (x, 128))
    for i, (im, _, _) in enumerate(sprite(VALVE / "sprites/wsplash3.spr")):
        atlas.paste(im.convert("RGBA"), (128 + 64 * i, 800))
    for i, (im, _, _) in enumerate(sprite(VALVE / "sprites/steam1.spr")):
        atlas.paste(im.convert("RGBA"), (640 + 32 * (i % 12), 224 + 48 * (i // 12)))
    # Grenade and impact sprites, one grid each, in the order they play.
    for name, folder, count, step, y, columns in [
        ("eexplo", VALVE, 24, 1, 336, 12),
        ("fexplo", VALVE, 30, 1, 512, 12),
        ("gas_puff_01", MOD, 2, 1, 800, 2),
        ("wall_puff1", MOD, 14, 2, 864, 14),
        ("black_smoke1", MOD, 14, 2, 936, 14),
    ]:
        frames = [f[0].convert("RGBA") for f in sprite(folder / f"sprites/{name}.spr")][::step]
        for i, im in enumerate(frames[:count]):
            atlas.paste(im, (i % columns * im.width, y + i // columns * im.height))
    (out / "files/hud/cs_fx.rgba").write_bytes(atlas.convert("RGBa").tobytes())


def ambience(dest):
    """Continuous ambient_generic entities. Scripted and one-shot emitters require trigger events."""
    from struct import pack_into, unpack_from

    paths = {
        p.relative_to(folder).as_posix().lower(): p
        for folder in [VALVE / "sound", MOD / "sound"]
        for p in folder.rglob("*.wav")
    }
    samples = {}
    rows = []
    for row in Path(__file__).with_name("maps.tsv").read_text().splitlines():
        number, game, name = row.split("\t")[:3]
        if game != "cs":
            continue
        bsp = MOD / "maps" / (name + ".bsp")
        if not bsp.is_file():
            bsp = ROOT.parent / "retail/cs16/client-v25/cstrike/maps" / (name + ".bsp")
        data = bsp.read_bytes()
        start, size = unpack_from("<II", data, 4)
        for block in re.findall(
            r"\{([^{}]*)}", data[start : start + size].decode("latin1")
        ):
            c = fields(block)
            if c.get("classname") != "ambient_generic":
                continue
            key = c.get("message", "").lower().replace("\\", "/")
            flags = int(c.get("spawnflags", 0))
            if flags & 48 or key not in paths:
                continue
            # The wire holds a pitch in one byte. Faster is a higher sample rate.
            pitch = int(float(c.get("pitch", 100))) & 255 or 100
            source, key = paths[key], (key, pitch)
            if key not in samples:
                samples[key] = len(samples)
                wav = bytearray(source.read_bytes())
                pack_into("<I", wav, 24, min(48000, unpack_from("<I", wav, 24)[0] * pitch // 100))
                (dest / f"amb{samples[key]}.wav").write_bytes(wav)
            decay = 0 if flags & 1 else 2 if flags & 2 else 0.8 if flags & 12 == 8 else 1.25
            rows.append(
                f"{number} {samples[key]} {c['origin']} {c.get('health', 10)} {decay}"
            )
    (dest / "ambient.txt").write_text("\n".join(rows))


def build(out):
    hud_art(out)
    combat_art(out)
    overviews(out)
    dest = out / "files/menu/1"
    dest.mkdir(parents=True, exist_ok=True)
    layout = (VALVE / "resource/BackgroundLayout.txt").read_text().splitlines()
    scene = Image.new("RGB", tuple(map(int, layout[0].split()[1:])))
    for line in layout[1:]:
        if line.strip():
            path, _, x, y = line.split()
            scene.paste(picture(MOD / path), (int(x), int(y)))
    scene.save(dest / "back.png")
    for key, path in [
        ("logo", MOD / "gfx/vgui/CS_logo"),
        ("word", RES / "game_menu"),
        ("armed", RES / "game_menu_mouseover"),
    ]:
        im = picture(path.with_suffix(".tga"))
        if key == "logo":
            yellow = Image.new("RGBA", im.size, "#ffb000")
            yellow.putalpha(im.getchannel("A"))
            im = yellow
        im.save(dest / (key + ".png"))
    rows = []
    for i, (family, size) in enumerate(
        [
            ("Verdana", 11),
            ("Verdana Bold", 18),
            ("Trebuchet MS Bold", 24),
            ("Tahoma", 13),
        ]
    ):
        face = font(family, size)
        atlas = Image.new("RGBA", (1024, 512))
        draw = ImageDraw.Draw(atlas)
        widths = []
        for code in range(128):
            ch = chr(code) if 32 <= code < 127 else " "
            draw.text(
                (code % 16 * 64 + 4, code // 16 * 64 + 32),
                ch,
                anchor="lm",
                font=face,
                fill="white",
            )
            widths.append(str(round(face.getlength(ch) * 32)))
        atlas.save(dest / f"font{i}.png")
        rows.append("\t".join(widths))
    commands = {
        c["command"]: label(c) for c in controls(RES / "GameMenu.res") if c.get("label")
    }
    for page in (0, 3):
        if page:
            for action, cmd in [
                (0, "ResumeGame"),
                (255, "Disconnect"),
                (1, "OpenPlayerListDialog"),
            ]:
                rows.append(f"{page}\t{action}\t0\t{commands[cmd]}\t-")
        rows.append(f"{page}\t5\t0\t{commands['OpenServerBrowser']}\t-")
        rows.append(f"{page}\t2\t0\t{strings['cstrike_join_class'].title()}\t-")
        rows.append(f"{page}\t17\t0\t{commands['OpenOptionsDialog']}\t-")
        if page:
            rows.append("3\t4\t0\tBuy Menu\t-")
        else:
            rows.append(f"0\t255\t0\t{commands['Quit']}\t-")
    ids = dict(zip(CS, range(1, len(CS) + 1)))
    for alias, orig in [
        ("usp45", "usp"),
        ("deserteagle", "deagle"),
        ("mp5", "mp5navy"),
        ("elites", "elite"),
    ]:
        ids[alias] = ids[orig]

    def add(page, action, c, pic="-", num=0):
        text = label(c)
        if num:
            text = re.sub(r"^\d+\s*", f"{num % 10} ", text)
        rows.append(f"{page}\t{action}\t{c['ypos']}\t{text}\t{pic}")

    for c in ui("Teammenu"):
        if c.get("command") in ("jointeam 1", "jointeam 2", "jointeam 5"):
            if c["command"] == "jointeam 5":
                rows.append(f"2\t8\t{c['ypos']}\t5 {strings['cstrike_random'].upper()}\t-")
                continue
            add(2, {"jointeam 1": 6, "jointeam 2": 7}[c["command"]], c)
    for side, team in enumerate(["TER", "CT"]):
        for c in ui("Classmenu_" + team):
            key = c.get("fieldname", "").lower()
            if key in (
                "terror",
                "leet",
                "arctic",
                "guerilla",
                "urban",
                "gsg9",
                "sas",
                "gign",
            ):
                add(6 + side, 2 * int(c["command"][-1]) - 1 + side, c, key)
                info(dest, key)
    for g, group in enumerate(
        ["Pistols", "Shotguns", "SubMachineguns", "Rifles", "Machineguns", "Equipment"]
    ):
        category = next(
            c
            for c in ui("MainBuyMenu")
            if c.get("fieldname", "").lower() == group.lower()
        )
        if group == "Equipment":
            # Ammunition is a request to the server, not a page.
            for action, kind in ((29, "primammo"), (30, "secammo")):
                add(4, action, next(c for c in ui("MainBuyMenu") if kind in (c.get("fieldname", "") + c.get("command", "")).lower()))
        add(4, 8 + g, category)
        seen = set()
        for team in ("TER", "CT"):
            for c in ui(f"Buy{group}_{team}"):
                key = c.get("fieldname", "").lower()
                if key not in ids or key in seen:
                    continue
                seen.add(key)
                c["ypos"] = 116 + (len(seen) - 1) * 32
                add(8 + g, ids[key], c, key, len(seen))
                info(dest, key)
    assert {
        int(r.split("\t")[1]) for r in rows[4:] if int(r.split("\t")[0]) >= 8
    } == set(range(2, 29))
    for page, resource in [
        (2, "Teammenu"),
        (6, "Classmenu_TER"),
        (7, "Classmenu_CT"),
        (4, "MainBuyMenu"),
    ] + [
        (8 + i, "Buy" + g + "_TER")
        for i, g in enumerate(
            [
                "Pistols",
                "Shotguns",
                "SubMachineguns",
                "Rifles",
                "Machineguns",
                "Equipment",
            ]
        )
    ]:
        title = next(c for c in ui(resource) if c.get("font") == "Title")
        if page == 2:
            title["labeltext"] = "#Cstrike_Join_Class"
        add(page, 254, title)
    (dest / "menu.txt").write_text("\n".join(rows) + "\n")
    samples = sorted((VALVE / "sound/UI").glob("button*.wav"))
    samples += [
        MOD / "sound" / (key + ".wav")
        for key in [
            "radio/ct_fireinhole",
            "radio/ct_coverme",
            "radio/takepoint",
            "radio/position",
            "radio/regroup",
            "radio/followme",
            "radio/fireassis",
            "radio/com_go",
            "radio/fallback",
            "radio/sticktog",
            "radio/com_getinpos",
            "radio/stormfront",
            "radio/com_reportin",
            "radio/ct_affirm",
            "radio/ct_enemys",
            "radio/ct_backup",
            "radio/clear",
            "radio/ct_inpos",
            "radio/ct_reportingin",
            "radio/blow",
            "radio/negative",
            "radio/enemydown",
            "player/pl_step3",
            "player/pl_step4",
            "weapons/knife_stab",
            "weapons/knife_deploy1",
            "weapons/elite_deploy",
            "weapons/m4a1_deploy",
            "weapons/awp_deploy",
        ]
    ]
    for wav in samples:
        shutil.copyfile(wav, dest / wav.name)
    (dest / "audio.txt").write_text("\n".join(w.stem for w in samples))
    ambience(dest)
    command_menu(dest)
    spray_menu(dest)
    (dest / "index.txt").write_text(
        "\n".join(sorted(p.name for p in dest.iterdir() if p.name != "index.txt"))
        + "\n"
    )
    sounds = []
    for wav in samples:
        key = "cs/sound/" + wav.parent.name + "/" + wav.stem
        target = out / "sounds" / (key + ".wav")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(wav, target)
        sounds.append(f"{key}\t-\t-\t{wav.relative_to(ROOT)}")
    (out / "sounds.tsv").write_text("\n".join(sounds) + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
