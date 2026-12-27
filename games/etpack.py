"""Compile the supplied ET menu resources, in patch order."""
from io import BytesIO
from pathlib import Path
import re
import struct
import sys
import textwrap
import wave
from zipfile import ZipFile

from PIL import Image

ROOT = Path.home() / "Downloads/games/wolf-et/etmain"
MAPS = ("battery", "fueldump", "goldrush", "oasis", "radar", "railgun")


def entities(read, name):
    data = read(f"maps/{name}.bsp")
    at, size = struct.unpack_from("<2i", data, 8)
    return [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', block)) for block in data[at:at+size].decode("latin1").split("}")]


def coronas(read, name):
    """SP_corona: where each lit lamp is, how large its glow and what colour."""
    out = b""
    for e in entities(read, name):
        if e.get("classname") == "corona" and not int(e.get("spawnflags", 0)) & 1:
            colour = [float(v) for v in e.get("_color", "1 1 1").split()]
            out += struct.pack("<8f", *map(float, e["origin"].split()), float(e.get("scale", 1)),
                               *(colour if max(colour) > 0 else [1.0]*3), 0.0)
    return out


def weather(read, name):
    """CG_EffectParse's numbers, then BG_LoadTraceMap's sky and ground heights."""
    world = entities(read, name)[0]
    if "atmosphere" not in world:
        return None
    keys = dict(part.split("=") for part in world["atmosphere"].split(","))
    pair = lambda k, d: [float(v) for v in ((keys.get(k, d)+" ")*2).split()[:2]]
    data = read(f"maps/{name}_tracemap.tga")[18:18+262144]
    heights = struct.unpack_from("<6i", data)
    kind = {"RAIN": 1.0, "SNOW": 2.0}[keys["T"]]
    numbers = [kind, *pair("D", "300"), *pair("BV", "0"), *pair("GV", "100"), *pair("W", "0.7 1.5"),
               *pair("B", "5 10"), *pair("C", "1"), *pair("G", "0 2"),
               *[float(v) for v in (world["mapcoordsmins"]+" "+world["mapcoordsmaxs"]).split()], *heights[2:]]
    assert len(numbers) == 23
    rows = [bytearray(data[(255-y)*1024+c:(255-y)*1024+1024+c:4][:256]) for c in (0, 1) for y in range(256)]
    rows[255][:6] = rows[511][:6] = bytes(6)  # six numbers live in the first pixels
    return struct.pack("<32f", *numbers, *[0.0]*9) + b"".join(rows)


def wrap(text, font, width):
    """CG_FitTextToWidth_Ext: break at the last space that fits."""
    scale, = struct.unpack_from("<f", font, 20480)
    size = lambda s: sum(struct.unpack_from("<i", font, c*80 + 16)[0]*scale for c in s.encode("latin1"))
    lines = [""]
    for word in text.split():
        line = (lines[-1] + " " + word).strip()
        if size(line) > width:
            lines.append(word)
        else:
            lines[-1] = line
    return "\n".join(lines)


def span(data):
    at, size = struct.unpack_from("<ii", data, 8)
    text = data[at:at+size].decode("latin1")
    lo, hi = (re.search(rf'"mapcoords{k}" "([^"]*)"', text)[1].split()[:2] for k in ("mins", "maxs"))
    return " ".join(lo + hi)


def command_map(data):
    """Rows of filter, x, y, image, name in the 352-unit command map."""
    at, size = struct.unpack_from("<ii", data, 8)
    boxes, _ = struct.unpack_from("<ii", data, 8 + 7*8)
    text = data[at:at+size].decode("latin1")
    items = [dict(re.findall(r'"([^"]*)" "([^"]*)"', b)) for b in re.findall(r"\{([^}]*)\}", text)]
    lo, hi = ([float(v) for v in items[0]["mapcoords" + k].split()[:2]] for k in ("mins", "maxs"))
    named = {e["targetname"]: e for e in items if e.get("classname") == "misc_commandmap_marker" and "targetname" in e}

    def spot(e):
        if "origin" in e:
            p = [float(v) for v in e["origin"].split()]
        else:
            box = struct.unpack_from("<6f", data, boxes + int(e["model"][1:])*40)
            p = [(box[i] + box[i+3])/2 for i in range(3)]
        return tuple(352*(p[i]-lo[i])/(hi[i]-lo[i]) for i in (0, 1))

    rows = []
    for e in items:
        kind, flags = e.get("classname"), int(e.get("spawnflags", 0))
        if "_lms" in e.get("targetname", ""):
            continue
        if kind == "team_WOLF_objective":
            rows.append((2, *spot(e), "cm_flagaxis" if flags & 1 else "cm_flagallied", e.get("description", "")))
        elif kind == "trigger_objective_info":
            image = next((e[k] for k in ("customimage", "customalliesimage", "customaxisimage") if k in e), None)
            row = 7 if flags & 16 else 4 if flags & 32 else 3 if flags & 64 else 5
            if row == 3 and not image:
                image = "cm_bo_allied"
            if image:
                rows.append((row, *spot(named.get(e.get("target"), e)), Path(image).stem, e.get("shortname", "")))
    return rows


def build(out):
    source = {}
    for path in sorted(ROOT.glob("pak*.pk3")):
        pak = ZipFile(path)
        for name in pak.namelist():
            source[name.lower()] = pak, name

    def read(key):
        pak, name = source[key]
        return pak.read(name)

    menu = out / "files/menu/2"
    menu.mkdir(parents=True, exist_ok=True)
    index = []

    def put(name, data):
        (menu / name).write_bytes(data)
        index.append(name)

    for directory, stems in [
        ("textures/skies_sd", "wurzburg_clouds ydnar_lightning"),
        ("ui/assets", "background_mask et_logo_huge logo_id logo_sd logo_atvi"),
        ("gfx/loading", "camp_map camp_side pin_neutral pin_shot progressbar_back"),
        ("gfx/2d", "hudchars"),
        ("icons", "iconw_pineapple_1_select"),
        ("gfx/limbo", """limbo_back lightup_bar number_back number_border number_roll
        skill_back_off skill_back_on skill_soldier skill_engineer skill_medic skill_fieldops
        skill_covops objective_back cc_blend weap_card weap_dnarrow weaponcard01 weaponcard02
        redlight_on redlight_off ic_battlesense ic_lightweap ic_soldier ic_engineer ic_medic
        ic_fieldops ic_covertops skill_4pieces_off skill_4pieces filter_back_off filter_back_on
        filter_allied filter_axis filter_bo filter_construction filter_destruction filter_healthammo
        filter_objective filter_spawn butsur_corn butsur_hor butsur_vert but_objective_up
        but_objective_dn but_team_allied but_team_axis but_team_spec but_team_off but_team_on
        but_weap_off but_weap_on redlight_on02 skill_back skill_roll weap_blend medal_back
        spectator cm_flagaxis cm_flagallied cm_healthammo cm_bo_allied cm_bo_axis cm_constaxis
        cm_constallied""" + "".join(f" limbo_frame{i:02}" for i in range(1, 9))),
        ("ui/assets", """filter_ff filter_antilag mp_player_highlight mp_arrow_blue mp_arrow_red mp_gun_blue mp_gun_red mp_health_blue
        mp_health_red mp_wrench_blue mp_wrench_red mp_ammo_blue mp_ammo_red mp_spy_blue mp_spy_red"""),
        ("levelshots", " ".join(m + ext for m in MAPS for ext in ("", "_cc"))),
        ("fonts", " ".join(Path(n).stem for n in source if n.startswith("fonts/") and n.endswith(".tga"))),
    ]:
        for stem in stems.split():
            image = Image.open(BytesIO(read(f"{directory}/{stem}.tga")))
            image.save(menu / (stem + ".png"), compress_level=1)
            index.append(stem + ".png")

    for font in ("ariblk_27", "ariblk_16", "courbd_30", "courbd_21"):
        put(font + ".dat", read("fonts/" + font + ".dat"))
    marks = {}
    for m in MAPS:
        marks[m] = command_map(read(f"maps/{m}.bsp"))
        for name in sorted({row[3] for row in marks[m]}):
            if name + ".png" not in index:
                Image.open(BytesIO(read(f"gfx/limbo/{name}.tga"))).save(menu / (name + ".png"), compress_level=1)
                index.append(name + ".png")
        put(m + "_span.txt", span(read(f"maps/{m}.bsp")).encode())
        put(m + "_marks.txt", "\n".join("%d\t%.2f\t%.2f\t%s\t%s" % row for row in marks[m]).encode())
    for m in MAPS:
        arena = read(f"scripts/{m}.arena").decode("latin1")
        text = re.search(r'(?im)^\s*lmsbriefing\s+"([^"]+)"', arena)[1].replace("*", " ")
        put(m + ".txt", textwrap.fill(text, 48).encode())
        put(m + "_load.txt", wrap(text, read("fonts/courbd_30.dat"), 144/0.2).encode())
        put(m + "_brief.txt", wrap(text, read("fonts/courbd_30.dat"), 224/0.2).encode())
    (menu / "index.txt").write_text("\n".join(index) + "\n")
    # Metal consumes the map and compass directly, without AppKit on the display thread.
    compass = out / "files/et"
    compass.mkdir(exist_ok=True)
    for i, m in enumerate(MAPS):
        image = Image.open(menu / (m + "_cc.png"))
        assert image.size == (512, 512)
        (compass / f"{512+i}.rgba").write_bytes(image.convert("RGBA").tobytes())
    plate = Image.new("RGBA", (512, 256))
    for name, x in (("2d/compass", 0), ("2d/compass2", 256), ("hud/ic_stamina", 384)):
        image = Image.open(BytesIO(read(f"gfx/{name}.tga")))
        plate.paste(image, (x, 0))
    for name, xy in (("gfx/2d/crosshairb", (256, 128)), ("gfx/2d/crosshairb_alt", (320, 128)),
                     ("ui/assets/hudsprint", (416, 0))):
        plate.paste(Image.open(BytesIO(read(name+".tga"))), xy)
    font = read("fonts/ariblk_27.dat")
    for i, ch in enumerate("0123456789/HPX"):
        _, top, _, _, _, w, h, u, v, _, _, _, file = struct.unpack_from("<7i4fi32s", font, ord(ch)*80)
        sheet = Image.open(BytesIO(read(file.split(b"\0")[0].decode())))
        x, y = round(u*sheet.width), round(v*sheet.height)
        plate.paste(sheet.crop((x,y,x+w,y+h)), (256+i%8*32, 192+i//8*32+21-top))
    # What the HUD writes with: Courier for messages, the console set for the
    # middle of the screen, a death's head, and where each letter lies.
    words = Image.new("RGBA", (512, 512))
    courier = read("fonts/courbd_30.dat")
    for i in range(2):
        words.paste(Image.open(BytesIO(read(f"fonts/courbd_{i}_30.tga"))).convert("RGBA"), (i*256, 0))
    words.paste(Image.open(BytesIO(read("gfx/2d/hudchars.tga"))).convert("RGBA"), (0, 256))
    words.paste(Image.open(BytesIO(read("gfx/hud/pm_death.tga"))).convert("RGBA").resize((62, 62), Image.LANCZOS), (256, 256))
    table = bytearray()
    for ch in range(32, 127):
        _, top, _, _, skip, w, h, u, v, _, _, _, file = struct.unpack_from("<7i4fi32s", courier, ch*80)
        page = int(file.split(b"_")[1])
        table += struct.pack("<3I", 1 << 31 | round(u*256)+page*256 | round(v*256) << 9 | w << 18 | h << 24, max(top, 0), max(skip, 0))
    # Arial Black heads the statistics: the capitals of one title large, the rest small.
    titles, x, y, line = bytearray(), 320, 256, 0
    for name, letters in (("ariblk_27", 'PLAYER STATS"TOPSHOT" ACCURACIES'), ("ariblk_16", "".join(map(chr, range(32, 127))))):
        font = read(f"fonts/{name}.dat")
        for ch in range(32, 127):
            _, top, _, pitch, skip, w, h, u, v, _, _, _, file = struct.unpack_from("<7i4fi32s", font, ch*80)
            if chr(ch) not in letters or w == 0 or h == 0:
                titles += struct.pack("<3I", 0, 0, max(skip, 0))
                continue
            if x+w+1 > 512:
                x, y, line = 257 if y+line+1 >= 319 else 320, y+line+1, 0
            assert y+h <= 512 and w < 64 and h < 64
            sheet = Image.open(BytesIO(read(file.split(b"\0")[0].decode()))).convert("RGBA")
            a, b = round(u*sheet.width), round(v*sheet.height)
            words.paste(sheet.crop((a, b, a+w, b+h)), (x, y))
            titles += struct.pack("<3I", 1 << 31 | x | y << 9 | w << 18 | h << 24, max(top, 0), max(skip, 0))
            x, line = x+w+1, max(line, h)
        titles += font[20480:20484]
    (compass / "titles.dat").write_bytes(titles)
    (compass / "text.rgba").write_bytes(words.convert("RGBa").tobytes())
    (compass / "text.dat").write_bytes(table + courier[20480:20484])
    # 64-pixel command map pins, then the numbers that place them.
    pins = Image.new("RGBA", (512, 256))
    names = ["mp_player_highlight", "mp_arrow_blue", "mp_arrow_red"]
    names += [f"mp_{n}_{c}" for c in ("blue", "red") for n in ("gun", "health", "wrench", "ammo", "spy")]
    names += ["ic_battlesense", "ic_lightweap", "iconw_pineapple_1_select"]
    names += sorted({row[3] for rows in marks.values() for row in rows})
    assert len(names) <= 32
    for i, name in enumerate(names):
        pins.paste(Image.open(menu / (name + ".png")).convert("RGBA").resize((64, 64), Image.LANCZOS), (i%8*64, i//8*64))
    (compass / "pins.rgba").write_bytes(pins.convert("RGBa").tobytes())
    for i, m in enumerate(MAPS):
        rows = [v for kind, x, y, name, _ in marks[m] for v in (x/352, y/352, float(names.index(name)), float(kind))]
        assert len(rows) <= 128
        (compass / f"{512+i}.marks").write_bytes(struct.pack("<128f", *rows, *[-1.0]*(128-len(rows))))
    for i, m in enumerate(MAPS):
        lamps = coronas(read, m)
        if lamps:
            (compass / f"{512+i}.lamps").write_bytes(lamps)
        fall = weather(read, m)
        if fall:
            (compass / f"{512+i}.sky").write_bytes(fall)
    # The menus are drawn after the display ramp, so their art goes through it here.
    ramp = [round(255*(v/255)**(1/1.3)) for v in range(256)]
    for path in menu.glob("*.png"):
        image = Image.open(path)
        image = image.convert("RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB")
        bands = image.split()
        Image.merge(image.mode, [*(b.point(ramp) for b in bands[:3]), *bands[3:]]).save(path, compress_level=1)
    # Effect art: 64-texel cells from the top, 128-texel cells from row 320.
    fx = Image.new("RGBA", (1024, 1024))
    small = [f"sprites/explode1/spr{i:03}.tga" for i in range(23)] + [f"sprites/twiltb2/spr{i:03}.jpg" for i in range(45)]
    small += [f"gfx/damage/{n}_mrk.tga" for n in ("bullet", "metal", "wood", "glass")]
    small += ["sprites/spark.tga", "sprites/smokepuff.tga", "gfx/misc/tracer2.jpg"]
    large = ["gfx/misc/smokepuff.tga", "gfx/misc/smokepuffflesh.tga", "sprites/blood_dot4.tga", "gfx/damage/burn_med_mrk.tga",
             "models/weaphits/sand_splash.tga", "models/weaphits/water_splash.tga",
             "models/weapons2/shells/m_shell.tga",
             "gfx/misc/raindrop.tga", "gfx/misc/snowflake.tga", "gfx/misc/flare5.tga",
             *(f"sprites/nozzle/noz{i:03}.tga" for i in range(1, 9)), "sprites/fthrow_firestream2.tga",
             "sprites/shadow_foot.tga", "sprites/shadow_torso.tga", "sprites/splashalpha.tga",
             "gfx/2d/usablehint.tga", "gfx/2d/ladderhint.tga", "gfx/2d/knifehint.tga", "gfx/2d/doorhint.tga",
             "gfx/2d/disarmhint.tga", "gfx/2d/revivehint.tga", "gfx/2d/uniformhint.tga",
             "sprites/icon_shield.tga",
             "models/furniture/chair/wood1.tga", "models/shards/metal.tga", "textures/town_wall/town_c38a.tga", "textures/effects/wdfx4.tga"]
    for names, size, top in ((small, 64, 0), (large, 128, 320)):
        for i, name in enumerate(names):
            name = name if name in source else name[:-4] + ".jpg"
            cell = Image.open(BytesIO(read(name))).convert("RGBA")
            if "splash" in name:  # drawn lying on its side
                cell = cell.transpose(Image.ROTATE_90)
            cell = cell.resize((size, size), Image.LANCZOS)
            fx.paste(cell, (i*size%1024, top + i*size//1024*size))
    (compass / "fx.rgba").write_bytes(fx.tobytes())
    plate.putpixel((511, 255), (255, 255, 255, 255))  # bitmap counter atlas present
    (compass / "ring.rgba").write_bytes(plate.convert("RGBa").tobytes())
    sounds = []
    cues = {"sound/music/menu_server.wav", "sound/misc/bag_toss.wav",
            "sound/weapons/k43/k43_fire_silence.wav", "sound/weapons/garand/m1_fire_silence.wav"}
    for stem in "luger/luger mp40/mp40 thompson/thompson mg42/mg42 k43/k43 fg42/fg42 sten/sten garand/m1 colt/colt".split():
        cues.add(f"sound/weapons/{stem}_reload.wav")
        if stem != "sten/sten":
            cues.add(f"sound/weapons/{stem}_far.wav")
    for stem in "rocket/rocket mortar/mortar grenade/gren dynamite/dynamite landmine/mine satchel/satchel airstrike/airstrike".split():
        cues.add(f"sound/weapons/{stem}_expl_far.wav")
        suffix = "_1" if stem == "airstrike/airstrike" else ""
        cues.add(f"sound/weapons/{stem}_expl{suffix}.wav")
    for surface in ("flesh", "stone", "metal", "wood", "glass", "water"):
        cues.update(f"sound/weapons/impact/{surface}{i}.wav" for i in range(1, 6))
    cues |= {"sound/misc/health_pickup.wav", "sound/misc/am_pkup.wav", "sound/misc/w_pkup.wav", "sound/weapons/misc/change.wav",
             "sound/player/land_hurt.wav", "sound/player/water_in.wav", *(f"sound/movers/doors/door5_{s}.wav" for s in ("open", "close", "endc")), "sound/player/water_out.wav", "sound/player/water_un.wav",
             "sound/weapons/grenade/gren_expl_water.wav", "sound/weapons/dynamite/dynamite_bounce.wav",
             "sound/weapons/satchel/satchel_bounce.wav", "sound/weapons/landmine/mine_bounce.wav",
             *(f"sound/weapons/grenade/bounce_{s}{i}.wav" for s in ("hard", "metal", "wood", "soft") for i in (1, 2)),
             *(f"sound/weapons/misc/shell_{s}{i}.wav" for s in ("stone", "metal", "wood", "soft") for i in (1, 2, 3))}
    cues |= {f"sound/vo/general/{side}/hq_promo{r}.wav" for side, more in (("allies", "genbrig"), ("axis", "genmaj")) for r in ("pfc", "cpl", "sgt", "lt", "cpt", "maj", "col", more, "genlt", "gen")}
    cues |= {f"sound/world/{n}.wav" for n in ("boardbreak", "glassbreak1", "glassbreak2", "glassbreak3", "metalbreak", "debris1")}
    cues |= {"sound/movers/switches/butn2.wav", "sound/movers/switches/switch.wav", "sound/movers/misc/big_gate1.wav", "sound/movers/misc/big_gate3.wav",
             "sound/movers/misc/garage_door_start_01.wav", "sound/movers/misc/garage_door_end_01.wav", "sound/maps/track_move.wav"}
    for side in ("allies", "axis"):  # what the quick message menu says to all
        voice = re.sub(r"//[^\n]*", "", read(f"scripts/wm_{side}_chat.voice").decode("latin1"))
        for word in "Affirmative Negative EnemyWeak Hi Bye GreatShot Cheer Thanks Welcome Oops Sorry HoldFire GoodGame".split():
            cues.update(re.findall(r"(\S+\.wav)", re.search(r"(?i)\b" + word + r"\s*\{([^}]*)\}", voice)[1]))
    cues |= {"sound/misc/rank_up.wav", "sound/misc/skill_up.wav"}
    cues |= {"sound/misc/body_pickup.wav", "sound/weapons/misc/silence_on.wav", "sound/weapons/misc/silence_off.wav",
             "sound/weapons/luger/luger_silence.wav", "sound/weapons/colt/colt_silence.wav",
             "sound/weapons/airstrike/airstrike_plane.wav", "sound/weapons/landmine/mine_on.wav",
             *(f"sound/weapons/airstrike/airstrike_expl_{i}.wav" for i in (2, 3)), "sound/weapons/artillery/artillery_expl_far.wav",
             *(f"sound/weapons/artillery/artillery_{s}_{i}.wav" for s in ("expl", "fly") for i in (1, 2, 3)),
             *(f"sound/vo/general/allies/hq_{s}_{v}.wav" for s in ("airstrike", "airabort", "artillery", "artabort") for v in "ab"),
             *(f"sound/vo/general/axis/hq_{s}.wav" for s in ("airstrike_a", "airstrike_b", "airabort", "artillery_a", "artillery_b", "artabort"))}
    for surface in ("stone", "metal", "wood", "grass", "gravel", "roof", "snow", "carpet", "water"):
        cues.update(f"sound/player/footsteps/{surface}{i}.wav" for i in (1, 2, 3, 4, "_jump"))
    if cues - source.keys():
        raise ValueError(f"Missing ET cues: {cues - source.keys()}")
    for key in sorted(source):
        if not (key.startswith("sound/menu/") or key in cues):
            continue
        if not key.endswith(".wav"):
            continue
        dest = out / "sounds/et" / key
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(read(key))
        loop = "-\t-"
        if key.startswith("sound/music/"):
            with wave.open(str(dest)) as wav:
                loop = f"0\t{wav.getnframes()}"
        sounds.append(f"et/{key[:-4]}\t{loop}\t{Path(source[key][0].filename).name}:{key}\n")
    (out / "sounds.tsv").write_text("".join(sounds))
    import etair
    etair.build(out)
    import etactors  # numpy is only needed for the soldiers
    etactors.build(out)
    (out / "drop.txt").write_text("actors/2/player*\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
