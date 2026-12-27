"""Ambient sound for the ET maps: OUT/files/voices/et.z holds each clip once,
OUT/files/et/<map>.air says where it plays and from which rooms it is heard."""
import re
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import effects
from idworld import archives, read

MAPS = ("battery", "fueldump", "goldrush", "oasis", "radar", "railgun")
CELL = 128.0
# Loops the game itself plays, besides the maps'.
OWN = ["weapons/flamethrower/flame_fire", "weapons/flamethrower/flame_pilot", "weapons/grenade/gren_smoke", "weapons/dynamite/dynamite_timer", "weapons/flamethrower/flame_burn",
       "movers/misc/garage_door_loop_01", "vehicles/tug/tug_idle", "vehicles/tug/tug_move"]


def speakers(text):
    """BG_LoadSpeakerScript. Those a script would switch on stay silent, as
    nothing here runs the objectives."""
    text = re.sub(r"//[^\n]*", "", text)
    for block in re.findall(r"speakerDef\s*\{([^}]*)\}", text, re.I):
        keys = {k.lower(): v.strip().strip('"') for k, v in re.findall(r"(\w+)[ \t]+([^\n]+)", block)}
        looped, wait, chance = keys.get("looped", "no"), int(keys.get("wait", 0)), int(keys.get("random", 0))
        if "noise" not in keys or looped == "off" or (looped == "no" and not (wait or chance)):
            continue
        yield (keys["noise"].lower().removeprefix("sound/").removesuffix(".wav"),
               [float(v) for v in keys["origin"].split()], float(keys.get("range", 1250)) or 1250.0,
               min(1.0, float(keys.get("volume", 127))/127), ("no", "global", "nopvs").index(keys.get("broadcast", "no")),
               looped == "on", wait/1000, chance/1000)


def clusters(lumps, points):
    """The visibility cluster of each point, -1 in solid."""
    planes = np.frombuffer(lumps[2], "<f4").reshape(-1, 4)
    nodes = np.frombuffer(lumps[3], "<i4").reshape(-1, 9)
    leafs = np.frombuffer(lumps[4], "<i4").reshape(-1, 12)
    at = np.zeros(len(points), int)
    while (live := at >= 0).any():
        n = nodes[at[live]]
        side = (planes[n[:, 0], :3]*points[live]).sum(1) - planes[n[:, 0], 3] < 0
        at[live] = np.where(side, n[:, 2], n[:, 1])
    return leafs[-at-1, 0]


def air(files, name, names):
    data = read(files, f"maps/{name}.bsp")
    lumps = [memoryview(data)[o:o+n] for o, n in struct.iter_unpack("<ii", data[8:144])]
    # Radar names a wolf that was never shipped. The original skips it too.
    rows = [r for r in speakers(read(files, f"sound/maps/{name}.sps").decode("latin1")) if f"sound/{r[0]}.wav" in files]
    low, high = np.frombuffer(lumps[7], "<f4", 6).reshape(2, 3)
    low = np.floor(low/CELL)*CELL
    size = np.ceil((high-low)/CELL).astype(int)
    # Eight ears in each cell. A cell hears what any of them could see.
    corner = np.stack(np.meshgrid(*[np.arange(n*2) for n in size], indexing="ij"), -1).reshape(-1, 3)
    ears = clusters(lumps, low+(corner+.5)*CELL/2).reshape(size*2)
    spots = clusters(lumps, np.array([r[1] for r in rows]))
    count, stride = struct.unpack_from("<ii", lumps[16])
    table = np.unpackbits(np.frombuffer(lumps[16], "u1", count*stride, 8).reshape(count, stride), axis=1, bitorder="little").astype(bool)
    heard = np.zeros((count+1, len(rows)), bool)
    for i, (row, spot) in enumerate(zip(rows, spots)):
        heard[:count, i] = True if row[4] else (table[:, spot] if spot >= 0 else False)
        heard[count, i] = row[4] != 0  # in solid, or outside
    cells = heard[ears].reshape(size[0], 2, size[1], 2, size[2], 2, len(rows)).any((1, 3, 5))
    # Few rooms differ, so each cell names a shared row.
    kinds, which = np.unique(np.packbits(cells, axis=-1, bitorder="little").reshape(-1, (len(rows)+7)//8), axis=0, return_inverse=True)
    assert len(kinds) < 65536
    out = struct.pack("<5I4f", len(rows), *size, len(kinds), *low, CELL)
    for noise, origin, reach, volume, cast, loop, wait, chance in rows:
        names.setdefault(noise, len(names))
        out += struct.pack("<10f", *origin, reach, volume, names[noise], cast, loop, wait, chance)
    return out + kinds.tobytes() + which.astype("<u2").tobytes()


def build(out):
    files, _ = archives("et", False)
    names = {name: i for i, name in enumerate(OWN)}
    (out/"files/et").mkdir(parents=True, exist_ok=True)
    (out/"files/voices").mkdir(parents=True, exist_ok=True)
    for i, name in enumerate(MAPS):
        (out/f"files/et/{512+i}.air").write_bytes(air(files, name, names))

    def clip(name):
        ogg = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-map_metadata", "-1", "-ar", "48000", "-ac", "1",
                              "-c:a", "libopus", "-b:a", "64k", "-threads", "1", "-f", "opus", "-"],
                             input=read(files, f"sound/{name}.wav"), capture_output=True, check=True).stdout
        return effects.encode("air/"+name, ogg)
    with ThreadPoolExecutor(4) as pool:
        (out/"files/voices/et.z").write_bytes(b"".join(pool.map(clip, names)))
    (out/"files/et/air.txt").write_text("".join(f"air/{name}\n" for name in names))
    print(len(names), "ambient clips")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
