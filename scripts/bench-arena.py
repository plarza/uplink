#!/usr/bin/env python3
"""Run 64 players on every packed level in an isolated Blood release build.

Usage: python3 scripts/bench-arena.py > baseline.csv
       python3 scripts/bench-arena.py --baseline baseline.csv > current.csv

One row per level. CPU covers packed inputs at 32 Hz, simulation at 128 Hz
and snapshot encoding at 32 Hz. Excludes load, probes, joins and decoding.
CPU deltas are observational. Invalid state and stuck spawns fail the run.
"""
import argparse
import csv
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def build(tmp):
    workspace = (ROOT / "workspace.blood").read_text()
    (tmp / "workspace.blood").write_text(workspace.replace(', "client"', ''))
    shutil.copytree(ROOT / "wire", tmp / "wire", ignore=shutil.ignore_patterns("*_tests.blood"))
    shutil.copytree(ROOT / "scripts/arena", tmp / "server")
    for source in [*(ROOT / "server").glob("game_sim*.blood"), ROOT / "server/game_rewind.blood", ROOT / "server/game_line.blood", ROOT / "server/game_movers.blood"]:
        if not source.name.endswith("_tests.blood"):
            shutil.copy(source, tmp / "server")
    blood = shutil.which("blood") or Path.home() / ".blood/bin/blood"
    result = subprocess.run([blood, "build", "uplinkd.main", "--release", "-o", "arena"],
                            cwd=tmp, stdout=sys.stderr)
    if result.returncode:
        sys.exit(result.returncode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=Path, default=ROOT / "dist/server/Games")
    parser.add_argument("--ticks", type=int, default=128)
    parser.add_argument("--baseline", type=Path)
    args = parser.parse_args()
    ticks = args.ticks
    if not 4 <= ticks < 2**32 or ticks & (ticks - 1):
        parser.error("--ticks must be a power of two from 4 through 2^31")
    catalog = {}
    for line in (ROOT / "games/maps.tsv").read_text().splitlines():
        key, title, level = line.split("\t")
        catalog[int(key)] = (title, level)
    packed = {int(p.name) for p in args.games.iterdir() if p.is_dir() and p.name.isdecimal()}
    if packed != catalog.keys():
        parser.error(f"missing maps {sorted(catalog.keys()-packed)}, unknown maps {sorted(packed-catalog.keys())}")
    previous = {}
    if args.baseline:
        with args.baseline.open() as source:
            previous = {int(r["map"]): r for r in csv.DictReader(source)}
        if previous.keys() != packed or any(int(r["ticks"]) != ticks or
                (r["title"], r["level"]) != catalog[k] for k, r in previous.items()):
            parser.error("baseline must have the same maps and tick count")
    env = dict(os.environ, ARENA_DIR=str(args.games.resolve()), ARENA_TICKS=str(ticks),
               ARENA_MAPS=" ".join(map(str, sorted(packed))))
    with tempfile.TemporaryDirectory(prefix="arena-") as folder:
        tmp = Path(folder)
        build(tmp)
        result = subprocess.run([tmp / "arena"], cwd=tmp, env=env, text=True, stdout=subprocess.PIPE)
    rows = {}
    for line in result.stdout.splitlines():
        row = {key: int(value) for key, value in (field.split("=") for field in line.split())}
        key = row["map"]
        title, level = catalog[key]
        row.update(title=title, level=level, ticks=ticks, cpu_us_tick=row["cpu_us"]/ticks,
                   wall_us_tick=row["wall_ns"]/1000/ticks, mean_bytes=row["bytes"]*4/ticks)
        if previous:
            for metric in ("cpu_us_tick", "mean_bytes", "peak", "stuck", "kills", "spawns"):
                row["delta_"+metric] = row[metric] - float(previous[key][metric])
        rows[key] = row
    if rows:
        writer = csv.DictWriter(sys.stdout, next(iter(rows.values())).keys())
        writer.writeheader()
        writer.writerows(rows.values())
        for field in ("cpu_us_tick", "wall_us_tick", "mean_bytes", "peak", "stuck", "kills", "spawns"):
            worst = max(rows.values(), key=lambda row: row[field])
            total = sum(row[field] for row in rows.values())
            summary = f"{field} mean={total/len(rows):.2f} max={worst[field]:.2f} ({worst['level']})"
            if field in ("stuck", "kills", "spawns"):
                summary += f" total={total}"
            delta = "delta_" + field
            if previous and delta in worst:
                change = sum(row[delta] for row in rows.values())
                largest = max(rows.values(), key=lambda row: row[delta])
                summary += (f" mean_change={change/len(rows):+.2f}"
                            f" max_change={largest[delta]:+.2f} ({largest['level']})")
            print(summary, file=sys.stderr)
    if result.returncode or rows.keys() != packed or any(row["stuck"] for row in rows.values()):
        sys.exit(f"arena failed, missing results {sorted(packed-rows.keys())}")


if __name__ == "__main__":
    main()
