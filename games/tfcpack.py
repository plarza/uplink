"""Build Uplink's TFC resource directory from the supplied GoldSrc installation."""
import re
import sys
import shutil
import subprocess
import wave
from struct import unpack_from
from pathlib import Path

import numpy as np
from PIL import Image
import effects
import tfcrig
from goldsprites import decals, export, sprite

ROOT = Path.home() / "Downloads/games/tfc"
CLASSES = "scout sniper soldier demoman medic hwguy pyro spy engineer civilian randompc".split()


def tokens(path):
    return {k.lower(): v for k, v in re.findall(r'"([^"]+)"\s*"([^"]*)"', path.read_text("utf-16"))}


def bitmap(src, out, name):
    # GoldSrc VGUI stores coverage in RGB and leaves the fourth byte zero.
    mask = Image.open(src).convert("L")
    cell, height = mask.width // 256, mask.height
    advances = bytearray([cell, height])
    for i in range(256):
        bounds = mask.crop((cell*i, 0, cell*(i+1), height)).getbbox()
        advances.append(bounds[2] if bounds else height // 4)
    sheet = Image.new("RGBA", mask.size, "white")
    sheet.putalpha(mask)
    sheet.save(out / f"{name}.png")
    (out / f"{name}.bin").write_bytes(advances)


def overlay(root, dest):
    # Shared GoldSrc HUD rectangle addressing uses 10 bits for x and 9 for y.
    atlas = Image.new("L", (1024, 512))
    cache = {}

    def entries(name):
        rows = (root / f"tfc/sprites/{name}.txt").read_text("latin1").splitlines()
        return {f[0]: f[2:7] for row in rows if len(f := row.split()) >= 7 and f[1] == "640"}

    def crop(row):
        name, *rect = row
        if name not in cache:
            path = root / f"tfc/sprites/{name}.spr"
            if not path.exists():
                path = root / f"valve/sprites/{name}.spr"
            image, mode, _ = next(sprite(path))
            cache[name] = image.convert("RGBA").getchannel("A") if mode == "test" else image.convert("L")
        x, y, w, h = map(int, rect)
        return cache[name].crop((x, y, x+w, y+h))

    hud = entries("hud")
    guns = "axe shotgun supershotgun ng superng rpg gl pl ac sniperrifle autorifle flamethrower ic tranq knife railgun spanner medikit"
    for i, name in enumerate(guns.split()):
        icon = crop(entries("tf_weapon_" + name)["weapon_s"])
        atlas.paste(icon, (i % 5 * 192, i // 5 * 48))
    for i in range(5):
        atlas.paste(crop(hud[f"bucket{i+1}"]), (i*24, 336))
    names = "axe shotgun supershotgun nails supernails rocket gl_grenade pipebomb ac sniperrifle autorifle flames rocket nails knife railgun spanner medikit grenade concussiongrenade mirvgrenade napalmgrenade empgrenade caltrop gasgrenade nailgrenade grenade sentrygun"
    for i, name in enumerate(names.split()):
        icon = crop(hud["d_" + name])
        atlas.paste(icon, (i % 16 * 64 + (64-icon.width)//2, 288 + i//16 * 24))
    atlas.paste(crop(hud["d_skull"]), (128,336))
    font = Image.open(root / "valve/gfx/vgui/fonts/1024_Scoreboard Text.tga").convert("L")
    for ch in range(32, 127):
        atlas.paste(font.crop((ch*21, 0, ch*21+16, 16)), (ch%32*16, 370+ch//32*24))
    dot, mode, _ = next(sprite(root / "valve/sprites/laserdot.spr"))
    atlas.paste(dot.convert("L"), (192, 336))
    out = dest / "files/hud"
    out.mkdir(exist_ok=True, parents=True)
    (out / "tfc.rgba").write_bytes(Image.merge("RGBA", (atlas,)*4).tobytes())


def combat(root, dest):
    """Every frame the retail event handlers draw, exact pixels, premultiplied.

    Additive pictures keep alpha zero. client/game_tfc_fx.blood holds the same
    rectangles. smoke has only its first frame because beams never animate it.
    """
    atlas = Image.new("RGBA", (1024, 512))

    def put(image, mode, x, y):
        rgba = image.convert("RGBA")
        if mode == "add":
            rgba.putalpha(0)
        atlas.paste(Image.frombytes("RGBA", rgba.size, rgba.convert("RGBa").tobytes())
                    if mode != "add" else rgba, (x, y))

    for x, y, mod, stem, count in [
        (0, 0, "tfc", "explode01", 15), (0, 64, "valve", "bloodspray", 10), (640, 64, "valve", "blood", 9),
        (800, 64, "valve", "shockwave", 1), (864, 64, "valve", "muzzleflash1", 2), (0, 128, "tfc", "fthrow", 16),
        (768, 128, "tfc", "playerflame", 12), (0, 208, "valve", "muzzleflash2", 2), (128, 208, "tfc", "muzzleflash3", 2),
        (256, 208, "valve", "laserdot", 1), (272, 208, "tfc", "saveme", 2), (304, 208, "valve", "bubble", 1),
        (320, 208, "valve", "smoke", 1),
    ]:
        for i, (image, mode, _) in enumerate(sprite(root / mod / "sprites" / f"{stem}.spr")):
            if i < count:
                put(image, mode, x+i*image.width, y)
    atlas.paste((255, 255, 255, 0), (400, 212, 408, 220))
    # Four sides of 640_pain: front and rear are wide, right and left tall.
    for (x, y), (image, mode, _) in zip([(0, 368), (256, 368), (128, 368), (304, 368)],
                                        sprite(root / "valve/sprites/640_pain.spr")):
        put(image, "add", x, y)
    marks = {name.lower(): image for name, image, _ in decals(root / "valve/decals.wad")}
    marks |= {name.lower(): image for name, image, _ in decals(root / "tfc/decals.wad")}
    x = 0
    for name in [*(f"{{shot{i}" for i in range(1, 6)), *(f"{{blood{i}" for i in range(1, 7))]:
        put(marks[name], "blend", x, 272)
        x += marks[name].width
    for x, name in [(400, "{scorch1"), (496, "{scorch2"), (592, "hwshot1")]:
        put(marks[name], "blend", x, 272)
    for model, index, x, y in [("shotgunshell", 0, 700, 272), ("shell", 1, 760, 272), ("shell", 0, 760, 340)]:
        data = (root / f"valve/models/{model}.mdl").read_bytes()
        table, = unpack_from("<i", data, 184)
        w, h, start = unpack_from("<3i", data, table+index*80+68)
        skin = Image.frombytes("P", (w, h), data[start:start+w*h])
        skin.putpalette(data[start+w*h:start+w*h+768])
        atlas.paste(skin.convert("RGBA"), (x, y))
    # Four boards and cases of computergibs, which every wrecked building throws.
    data = (root / "valve/models/computergibs.mdl").read_bytes()
    table, = unpack_from("<i", data, 184)
    for index, x in [(1, 450), (0, 516), (9, 566), (6, 600)]:
        w, h, start = unpack_from("<3i", data, table+index*80+68)
        skin = Image.frombytes("P", (w, h), data[start:start+w*h])
        skin.putpalette(data[start+w*h:start+w*h+768])
        atlas.paste(skin.convert("RGBA"), (x, 372))
    (dest / "files/hud/tfc_fx.rgba").write_bytes(atlas.tobytes())


# Every file the event layer in client/game_tfc_sound.blood can name.
VOICES = """
weapons/asscan1 weapons/asscan2 weapons/asscan3 weapons/asscan4 weapons/ax1 weapons/airgun_1 weapons/spike2 weapons/sbarrel1
weapons/shotgn2 weapons/scock1 weapons/reload1 weapons/reload3 weapons/rocketfire1 weapons/glauncher weapons/sniper ambience/rifle1
weapons/flmfire2 weapons/sgun1 weapons/dartgun weapons/railgun weapons/cbar_hit1 weapons/cbar_hit2 weapons/cbar_miss1
weapons/cbar_hitbod1 weapons/cbar_hitbod2 weapons/cbar_hitbod3 weapons/ric1 weapons/ric2 weapons/ric3 weapons/ric4 weapons/ric5
weapons/explode3 weapons/explode4 weapons/explode5 weapons/debris1 weapons/debris2 weapons/debris3 weapons/concgren_blast1
weapons/concgren_blast2 weapons/concgren_blast3 weapons/emp_1 weapons/mortarhit weapons/mine_activate weapons/mine_charge
weapons/grenade_hit1 weapons/grenade_hit2 weapons/grenade_hit3 weapons/timer weapons/building weapons/turrset weapons/turrspot
weapons/turridle weapons/pl_gun3 ambience/fire1 speech/saveme1 speech/saveme2 player/pl_step1 player/pl_step2 player/pl_step3
player/pl_step4 player/pl_fallpain3 player/pl_metal1 player/pl_metal2 player/pl_metal3 player/pl_metal4 player/pl_dirt1 player/pl_dirt2 player/pl_dirt3 player/pl_dirt4 player/pl_duct1 player/pl_duct2 player/pl_duct3 player/pl_duct4 
player/pl_grate1 player/pl_grate2 player/pl_grate3 player/pl_grate4 player/pl_tile1 player/pl_tile2 player/pl_tile3 player/pl_tile4 player/pl_slosh1 player/pl_slosh2 player/pl_slosh3 player/pl_slosh4 player/pl_ladder1 player/pl_ladder2 player/pl_ladder3 player/pl_ladder4 player/pl_wade1 player/pl_wade2 player/pl_wade3 player/pl_wade4 player/pl_swim1 player/pl_swim2 player/pl_swim3 player/pl_swim4 player/pl_tile5
common/bodysplat player/axhit1 player/pain1 player/pain2 player/pain3 player/pain4 player/pain5 player/pain6
player/death1 player/death2 player/death3 player/death4 items/medshot4 items/smallmedkit1 items/armoron_1 items/gunpickup2 items/itembk2
misc/teleport_ready misc/teleport_out misc/teleport_in misc/r_tele3 misc/r_tele4 misc/talk player/sprayer
ambience/flameburst1 items/ammopickup1 items/ammopickup2
""".split()
# The four deaths are recordings 1, 3, 4 and 5.
DEATHS = {"player/death2": "player/death3", "player/death3": "player/death4", "player/death4": "player/death5"}


def voices(mod, base, out):
    """One bank in effects.z layout: name, then the clip as mono Opus."""
    blob = bytearray()
    for name in VOICES:
        stem = DEATHS.get(name, name)
        src = next(q for q in (mod / f"sound/{stem}.wav", base / f"sound/{stem}.wav") if q.exists())
        # The cannon's loops are played at 125 of 100.
        tune = ["-af", "asetrate=27562.5,aresample=48000:resampler=swr"] if stem in ("weapons/asscan2", "weapons/asscan4") else []
        clip = subprocess.check_output(["ffmpeg", "-v", "error", "-i", src, "-map_metadata", "-1", *tune, "-ar", "48000", "-ac", "1",
                                        "-c:a", "libopus", "-b:a", "64k", "-threads", "1", "-f", "opus", "-"])
        blob += effects.encode("tfc/"+name, clip)
    out.write_bytes(blob)


def pumped(shot, pump, delay, out):
    """A shot, then the pump the weapon plays when its delay runs out."""
    rate, parts = 22050, []
    for path in (shot, pump):
        with wave.open(str(path)) as f:
            raw = np.frombuffer(f.readframes(f.getnframes()), "u1" if f.getsampwidth() == 1 else "<i2").astype(float)
            raw = (raw-128)*256 if f.getsampwidth() == 1 else raw
            raw = raw.reshape(-1, f.getnchannels()).mean(1)
            parts.append(np.interp(np.arange(int(len(raw)*rate/f.getframerate()))*f.getframerate()/rate, np.arange(len(raw)), raw))
    start = int(delay*rate)
    mix = np.zeros(max(len(parts[0]), start+len(parts[1])))
    mix[:len(parts[0])] += parts[0]
    mix[start:start+len(parts[1])] += parts[1]
    with wave.open(str(out), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(np.clip(mix, -32768, 32767).astype("<i2").tobytes())


def build(root, dest):
    overlay(root, dest)
    combat(root, dest)
    tfcrig.bake(dest/"files/actors/3")
    (dest/"drop.txt").write_text("actors/3/player*\nactors/3/held*\n")
    mod, base = root / "tfc", root / "valve"
    out = dest / "files/menu/3"
    out.mkdir(parents=True, exist_ok=True)
    Image.open(mod / "game.tga").save(out / "icon.png")
    layout = (base / "resource/BackgroundLayout.txt").read_text().splitlines()
    bg = Image.new("RGB", tuple(map(int, layout[0].split()[1:])))
    for row in layout[1:]:
        if row.strip():
            path, _, x, y = row.split()
            bg.paste(Image.open(mod / path), (int(x), int(y)))
    bg.save(out / "wall.png")
    for name in ["logo_game", "game_menu", "game_menu_mouseover"]:
        Image.open(mod / f"resource/{name}.tga").save(out / f"{name}.png")
    for name, face in [("command", "CommandMenu Text"), ("title", "Title Font"), ("body", "Briefing Text"), ("button", "Primary Button Text")]:
        bitmap(base / f"gfx/vgui/fonts/1024_{face}.tga", out, name)
    sounds = dest / "sounds"
    sounds.mkdir(exist_ok=True)
    rows = []
    # Later clips replace earlier ones of the same name, so the gun and effect
    # rows here are the exact files each retail event plays.
    wanted = {f"fx3_{stem}": f"UI/{stem}" for stem in ["buttonclick", "buttonrollover", "buttonclickrelease"]}
    wanted |= {f"fx3_{stem}": f"weapons/{stem}" for stem in
               "timer asscan1 asscan3 building turrset turrspot pl_gun3 mortarhit mine_charge scock1 reload1 reload3 "
               "explode4 explode5 debris1 debris2 debris3 ric1 ric2 ric3 ric4 ric5 grenade_hit1 grenade_hit2 grenade_hit3 "
               "cbar_hit1 cbar_hit2 cbar_hitbod1 cbar_hitbod2 cbar_hitbod3 concgren_blast2 concgren_blast3 ax1".split()}
    wanted |= {f"fx3_pain{i}": f"player/pain{i}" for i in range(1, 7)}
    wanted |= {f"fx3_death{i}": f"player/death{n}" for i, n in enumerate([1, 3, 4, 5], 1)}
    wanted |= {"fx3_explode3": "weapons/explode3", "fx3_pickup": "items/gunpickup2", "fx3_armor": "items/armoron_1",
               "fx3_jump": "player/pl_step1", "fx3_saveme1": "speech/saveme1", "fx3_saveme2": "speech/saveme2",
               "gun3_3": "weapons/shotgn2", "gun3_4": "weapons/airgun_1", "gun3_5": "weapons/spike2",
               "gun3_10": "ambience/rifle1", "gun3_11": "weapons/sniper", "gun3_13": "weapons/sgun1"}
    for key, stem in wanted.items():
        src = next((q for q in (mod / f"sound/{stem}.wav", base / f"sound/{stem}.wav") if q.exists()), None)
        if src is None:
            raise ValueError(f"no sound {stem}")
        shutil.copyfile(src, sounds / f"{key}.wav")
        rows.append(f"{key}\t-\t-\t{src.relative_to(root)}\n")
    bank = dest / "files/voices"
    bank.mkdir(exist_ok=True, parents=True)
    voices(mod, base, bank / "tfc.z")
    weapons = "sound/weapons"
    for key, stem, delay in [("gun3_2", "sbarrel1", .5), ("gun3_3", "shotgn2", .7)]:
        shot = next(q for q in (mod / weapons / f"{stem}.wav", base / weapons / f"{stem}.wav") if q.exists())
        pumped(shot, base / weapons / "scock1.wav", delay, sounds / f"{key}.wav")
    rows.append("gun3_2\t-\t-\tvalve/sound/weapons/sbarrel1.wav\n")
    (dest / "sounds.tsv").write_text("".join(rows))
    labels = tokens(base / "resource/gameui_english.txt")
    menu = (mod / "resource/GameMenu.res").read_text()
    for key, cmd in re.findall(r'"label"\s*"#([^"]+)"\s*"command"\s*"([^"]+)"', menu):
        (out / f"{cmd}.txt").write_text(labels[key.lower()])
    names = tokens(mod / "resource/tfc_english.txt")
    titles = dict(re.findall(r'(?m)^Title_(\w+)\s*\{\s*([^}\n]+)', (mod / "Titles.txt").read_text("latin1")))
    (out / "heading.txt").write_text(titles["SelectYourClass"])
    for i, role in enumerate(CLASSES, 1):
        Image.open(mod / f"gfx/vgui/640_{role}blue.tga").save(out / f"{i}.png")
        (out / f"name{i}.txt").write_text(names["random" if role == "randompc" else role])
        (out / f"title{i}.txt").write_text(titles[role])
        for variant in ["short", "long"]:
            path = mod / f"classes/{variant}_{role}.txt"
            if path.exists():
                (out / f"{variant}{i}.txt").write_text(path.read_text("latin1").strip())
    for path in (mod / "maps").glob("*.txt"):
        (out / path.name).write_text(path.read_text("latin1").strip())
    (out / "index.txt").write_text("".join(f"{f.name}\n" for f in sorted(out.iterdir()) if f.name != "index.txt"))


if __name__ == "__main__":
    build(ROOT, Path(sys.argv[1]))
    export(ROOT, Path(sys.argv[1]))
