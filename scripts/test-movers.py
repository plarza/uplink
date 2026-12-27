#!/usr/bin/env python3
"""Ride, open, shut and break everything that moves on every packed map, in the server's own code.

Usage: python3 scripts/test-movers.py [--games dist/server/Games]
Prints each fault, then the totals. About a second once built.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--games", type=Path, default=ROOT / "dist/server/Games")
games = parser.parse_args().games.resolve()
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    for folder in ("client", "server", "wire"):
        shutil.copytree(ROOT / folder, work / folder)
    shutil.copy(ROOT / "workspace.blood", work)
    shutil.copy(ROOT / "scripts/movers/main.blood", work / "server/main.blood")
    subprocess.run([Path.home() / ".blood/bin/blood", "build", "uplinkd.main", "-o", "movers"], cwd=work, check=True)
    lines = subprocess.run([work / "movers"], env=dict(os.environ, WORLDS=str(games)), check=True,
                           stderr=subprocess.PIPE, text=True).stderr.splitlines()
print(*lines, sep="\n")
if not lines or any(line.startswith(("BAD", "deck ")) for line in lines):
    raise SystemExit(1)
