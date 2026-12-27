"""Bake the maps of all four games from the originals.

maps.py OUT [--jobs N] [ID...]
OUT/Games/<id> is what the client draws and predicts, OUT/Games/textures the pictures,
OUT/server/Games what the server needs of the same bake.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import shutil
import tempfile
import time

from PIL import Image

LIST = Path(__file__).with_name("maps.tsv")


def texture(src, pool, quality=80):
    # Include encoder settings in the key so a quality change invalidates the cache.
    options = dict(quality=quality, speed=8, max_threads=1, subsampling="4:4:4")
    key = sha256(str(options).encode() + src.read_bytes()).hexdigest()
    dest = pool / (key + ".avif")
    if not dest.exists():
        # Other map workers may be encoding the same texture concurrently.
        tmp = src.with_suffix(".avif")
        with Image.open(src) as image:
            image.save(tmp, **options)
        tmp.replace(dest)
    return "../textures/" + key


def publish(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    old = src.parent / ("old-" + src.name)
    if dest.exists():
        dest.rename(old)
    try:
        src.rename(dest)
    except BaseException:
        if old.exists():
            old.rename(dest)
        raise


def bake(job):
    out, ident, game, name = job
    if game in ("q3", "et"):
        from idworld import compile_map
    else:
        from goldworld import compile_map

    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=out) as work:
        raw, client, server = (Path(work) / d for d in ("raw", "client", "server"))
        client.mkdir()
        server.mkdir()
        compile_map(game, name, raw)
        mesh = (raw / "mesh.bin").read_bytes()
        if not mesh or len(mesh) % 96:
            raise ValueError(f"{name}: invalid triangle stream ({len(mesh)} bytes)")
        (client / "mesh.bin.lzma").write_bytes(lzma.compress(mesh, preset=0))
        (client / "collision.bin.lzma").write_bytes(lzma.compress((raw / "collision.bin").read_bytes(), preset=0))
        materials = json.loads((raw / "materials.json").read_text())
        stems = dict.fromkeys(stem for pair in materials for stem in pair)
        for stem in stems:
            # Light is doubled on screen, and with it every blotch.
            fine = 100 if stem in ("light", "vertex") or re.fullmatch(r"lm\d+", stem) else 80
            stems[stem] = texture(raw / (stem + ".png"), out / "Games/textures", fine)
        (client / "materials.tsv").write_text("".join(f"{stems[tex]}\t{stems[light]}\n" for tex, light in materials))
        if game == "q3":
            import q3liquid
            q3liquid.sidecar(name, client, server)
        if game in ("cs", "tfc"):
            from cszones import encode_zones, surfaces
            # The client hears by the materials what feet and rounds land on.
            for folder in (client, server):
                (folder / "cs-zones.bin").write_bytes(encode_zones(game, name, raw / "entities.json"))
                (folder / "cs-materials.bin").write_bytes(surfaces(game, name))
        for folder, files in ((client, ("stages.bin", "movers.bin", "lighting.lzma", "portals.bin", "paths.bin", "props.bin",
                                        "knocks.txt", "et-places.bin", "surfaces.bin")),
                              (server, ("collision.bin", "entities.json", "movers.bin", "et-places.bin", "surfaces.bin"))):
            for file in files:
                if (raw / file).exists():
                    shutil.copyfile(raw / file, folder / file)
        publish(client, out / "Games" / ident)
        publish(server, out / "server/Games" / ident)
        print(f"{ident} {name}: {len(mesh):,} mesh bytes, {len(stems)} images, {time.monotonic() - start:.2f}s", flush=True)


def rows():
    return [line.split("\t") for line in LIST.read_text().splitlines()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if set(args.ids) - {row[0] for row in rows()}:
        parser.error("unknown map")
    (args.out / "Games/textures").mkdir(parents=True, exist_ok=True)
    (args.out / "server/Games").mkdir(parents=True, exist_ok=True)
    import csrig
    csrig.server(args.out / "server/Games")
    with ProcessPoolExecutor(args.jobs) as pool:
        list(pool.map(bake, [(args.out, *row) for row in rows() if not args.ids or row[0] in args.ids]))


if __name__ == "__main__":
    main()
