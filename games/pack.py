"""Offline game asset build. Run from the repository root with
./build.sh assets (maps, sounds, previews and actors)
uv run --with numpy --with pillow python games/pack.py --maps-only 13
Requires ffmpeg with libopus. Pass decimal map IDs for a partial rebuild.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
import lzma
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

from PIL import Image

HERE = Path(__file__).resolve().parent
SOURCE = Path.home() / "Downloads/games"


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


def collision(source, dest):
    if 256 <= int(source.parent.name) < 512 or 768 <= int(source.parent.name):
        dest.mkdir(parents=True, exist_ok=True)
    data = lzma.compress(source.read_bytes(), preset=0)
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        path = Path(tmp) / "collision.bin.lzma"
        path.write_bytes(data)
        path.replace(dest / path.name)
        if 256 <= int(source.parent.name) < 512 or 768 <= int(source.parent.name):
            from cszones import encode_zones, surfaces
            zones = Path(tmp) / "cs-zones.bin"
            zones.write_bytes(encode_zones(source.with_name("entities.json")))
            shutil.copyfile(zones, source.parent / zones.name)
            (source.parent / "cs-materials.bin").write_bytes(surfaces(source.with_name("entities.json")))
            # The client hears by them what feet and rounds land on.
            shutil.copyfile(source.parent / "cs-materials.bin", dest / "cs-materials.bin")
            zones.replace(dest / zones.name)
            if int(source.parent.name) >= 768:
                # What feet sound like. The Fortress client reads it beside the map.
                shutil.copyfile(source.parent / "cs-materials.bin", dest / "cs-materials.bin")


def pack_map(job):
    dist, ident, game, name = job
    if game in ("q3", "et"):
        from idworld import compile_map
    else:
        from goldworld import compile_map

    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=dist) as work:
        raw = Path(work) / "raw"
        client = Path(work) / "client"
        server = Path(work) / "server"
        client.mkdir()
        server.mkdir()
        compile_map(game, name, raw)
        for sidecar in ("stages.bin", "movers.bin", "lighting.lzma", "portals.bin", "paths.bin", "props.bin", "knocks.txt"):
            if (raw / sidecar).exists():
                shutil.copyfile(raw / sidecar, client / sidecar)
                if sidecar == "movers.bin":
                    shutil.copyfile(raw / sidecar, server / sidecar)
        mesh = raw / "mesh.bin"
        size = mesh.stat().st_size
        if not size or size % 96:
            raise ValueError(f"{name}: invalid triangle stream ({size} bytes)")
        with mesh.open("rb") as source, lzma.open(client / "mesh.bin.lzma", "wb", preset=0) as out:
            shutil.copyfileobj(source, out)
        materials = json.loads((raw / "materials.json").read_text())
        stems = dict.fromkeys(stem for pair in materials for stem in pair)
        for stem in stems:
            # The renderer doubles GoldSrc light, and with it any tint from coding.
            # Light is doubled on screen, and with it every blotch.
            fine = 100 if stem in ("light", "vertex") or re.fullmatch(r"lm\d+", stem) else 80
            stems[stem] = texture(raw / (stem + ".png"), dist / "Games/textures", fine)
        with (client / "materials.tsv").open("w") as out:
            for tex, light in materials:
                print(stems[tex], stems[light], sep="\t", file=out)
        for file in ("et-places.bin", "surfaces.bin"):  # prediction swims and climbs too, effects know the ground
            if (raw / file).exists():
                shutil.copyfile(raw / file, client / file)
        for file in ("collision.bin", "entities.json", "surfaces.bin", "et-places.bin"):
            if (raw / file).exists():
                (raw / file).rename(server / file)
        if game == "q3":
            import q3liquid
            q3liquid.sidecar(name, client, server)
        publish(server, dist / "server/Games" / ident)
        collision(dist / "server/Games" / ident / "collision.bin", client)
        target = dist / "Games" / ident
        target.mkdir(exist_ok=True)
        for path in client.iterdir():
            path.replace(target / path.name)
        print(f"{ident} {name}: {size:,} mesh bytes, {len(stems)} images, "
              f"{time.monotonic() - start:.2f}s", flush=True)


def sound_sources(game):
    if game in ("q3", "et"):
        from idworld import archives
        files, _ = archives(game, False)
        for key, (archive, member) in files.items():
            if key.startswith("sound/") and key.endswith(".wav"):
                yield Path(key[6:]), partial(archive.read, member)
    else:
        from goldworld import MODS
        mod = SOURCE / MODS[game]
        files = {}
        for folder in (mod.parent / "valve/sound", mod / "sound"):
            for path in folder.rglob("*"):
                if path.suffix.lower() == ".wav":
                    files[Path(str(path.relative_to(folder)).lower())] = path
        for key, path in files.items():
            yield key, path.read_bytes


def encode(batch):
    # Amortize ffmpeg process startup across independent input/output pairs.
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["ffmpeg", "-nostdin", "-v", "error"]
        for i, (path, read) in enumerate(batch):
            wav = Path(tmp) / f"{i}.wav"
            wav.write_bytes(read())
            cmd.extend(["-i", str(wav)])
        for i, (path, _) in enumerate(batch):
            path.parent.mkdir(parents=True, exist_ok=True)
            cmd.extend(["-map", f"{i}:a:0", "-map_metadata", "-1", "-ac", "1",
                        "-ar", "48000", "-c:a", "libopus", "-b:a", "64k", str(path)])
        subprocess.run(cmd, check=True)


def sounds(dist, game, jobs):
    with tempfile.TemporaryDirectory(dir=dist) as tmp:
        root = Path(tmp) / game
        sources = [(root / path.with_suffix(".opus"), read)
                   for path, read in sound_sources(game)
                   if path.parts[0] in {"weapons", "player", "items", "feedback", "teamplay"}]
        with ThreadPoolExecutor(jobs) as pool:
            list(pool.map(encode, (sources[i:i+32] for i in range(0, len(sources), 32))))
        publish(root, dist / "Games/sounds" / game)
        print(f"{game}: {len(sources)} sounds", flush=True)


def extras(dist, rows):
    # These compilers write relative to their script. Give them a private
    # output tree and expose only the inputs required to render missing shots.
    games = dist.resolve() / "Games"
    with tempfile.TemporaryDirectory(dir=dist) as tmp:
        root = Path(tmp).resolve()
        scripts = root / "games"
        shutil.copytree(HERE, scripts, ignore=shutil.ignore_patterns("__pycache__"))
        output = root / "dist/Games"
        output.mkdir(parents=True)
        missing = [row for row in rows if not (games / row[0] / "preview.jpg").exists()]
        if missing:
            (root / "dist/server").symlink_to(dist.resolve() / "server")
            (output / "textures").symlink_to(games / "textures")
            for ident, _, _ in missing:
                (output / ident).mkdir()
                for name in ("mesh.bin.lzma", "materials.tsv"):
                    (output / ident / name).symlink_to(games / ident / name)
            manifest = scripts / "maps.tsv"
            manifest.write_text("".join("\t".join(row) + "\n" for row in missing))
            subprocess.run([sys.executable, "games/previews.py"], cwd=root, check=True)
            (output / "textures").unlink()
            shutil.copyfile(HERE / "maps.tsv", manifest)
        for tool in ("idactors", "goldactors", "goldmotion", "etmotion"):
            subprocess.run([sys.executable, f"games/{tool}.py"], cwd=root, check=True)
        player = output / "actors/0/player1"
        for tool, args in (
            ("q3motion", [player, "--mesh", player / "mesh.bin.lzma"]),
            ("items", [output / "actors"]),
            ("sky", [output / "sky"]),
            ("hud", [output / "hud"]),
        ):
            subprocess.run([sys.executable, f"games/{tool}.py", *args], cwd=root, check=True)
        for name in ("actors", "sky", "hud"):
            publish(output / name, games / name)
        for path in [*output.glob("textures/*.avif"), *output.glob("*/preview.jpg")]:
            dest = games / path.relative_to(output)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if not dest.exists():
                path.rename(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--dist", type=Path, default=HERE.parent / "dist")
    parser.add_argument("--jobs", type=int, default=4)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true", help="also bake missing previews and actors")
    group.add_argument("--extras-only", action="store_true", help="bake missing previews and actors")
    group.add_argument("--maps-only", action="store_true")
    group.add_argument("--sounds-only", action="store_true")
    group.add_argument("--collision-only", action="store_true")
    args = parser.parse_args()
    rows = [line.split("\t") for line in (HERE / "maps.tsv").read_text().splitlines()]
    ids = {ident for ident, _, _ in rows if str(int(ident)) == ident}
    if len(ids) != len(rows) or set(args.ids) - ids:
        parser.error("duplicate or unknown map ID")
    if args.all and args.ids:
        parser.error("--all requires the complete map list")
    tasks = [(args.dist, *row) for row in rows if not args.ids or row[0] in args.ids]
    (args.dist / "Games/textures").mkdir(parents=True, exist_ok=True)
    if not args.sounds_only and any(task[2] == "cs" for task in tasks):
        import csrig
        server = args.dist / "server/Games"
        server.mkdir(parents=True, exist_ok=True)
        csrig.server(server)
    if args.extras_only:
        extras(args.dist, [task[1:] for task in tasks])
        return
    if args.collision_only:
        def compress(task):
            dist, ident, _, _ = task
            collision(dist / "server/Games" / ident / "collision.bin", dist / "Games" / ident)
        with ThreadPoolExecutor(args.jobs) as pool:
            list(pool.map(compress, tasks))
        return
    if not args.sounds_only:
        with ProcessPoolExecutor(args.jobs) as pool:
            list(pool.map(pack_map, tasks))
    if not args.maps_only:
        for game in dict.fromkeys(task[2] for task in tasks):
            sounds(args.dist, game, args.jobs)
        import effects
        root = args.dist / "Games/sounds"
        if all((root / game).is_dir() for game in effects.sounds):
            effects.pack(root)
    if args.all:
        extras(args.dist, rows)


if __name__ == "__main__":
    main()
