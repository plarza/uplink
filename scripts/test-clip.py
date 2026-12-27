#!/usr/bin/env python3
"""Does every map stop shots and players where the original does?

For each of the 83 maps: 1024 shots from its spawn points and 1024 places, standing and
crouched, answered by the original map file and by our terrain. Doors and curved surfaces
are ours alone here, as are fixed brush entities, so ours may be shut where the file is open.
uv run --with numpy --with pillow --with embreex python scripts/test-clip.py [--games dist/server/Games]
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'games'))
N = 1024


def gold(lump, points, model, hull):
    """Whether the middle of a player is inside the hull the engine moves them in."""
    planes = np.frombuffer(lump(1), '<f4').reshape(-1, 5)[:, :4].astype(float)
    clips = np.array(list(struct.iter_unpack('<ihh', lump(9))))
    at = np.full(len(points), struct.unpack_from('<9f7i', lump(14), 64*model)[9+hull])
    while (live := at >= 0).any():
        p, k = points[live], clips[at[live]]
        q = planes[k[:, 0]]
        at[live] = np.where((p * q[:, :3]).sum(1) >= q[:, 3], k[:, 1], k[:, 2])
    return at == -2


def brushes_id(lump, entities=()):
    """The world's brushes, or those of the solid things that stand in it."""
    planes = np.frombuffer(lump(2), '<f4').reshape(-1, 4).astype(float)
    sides = np.frombuffer(lump(9), '<i4').reshape(-1, 2)[:, 0]
    contents = [c for _, _, c in struct.iter_unpack('<64sII', lump(1))]
    models, brushes = list(struct.iter_unpack('<6f4i', lump(7))), list(struct.iter_unpack('<3i', lump(8)))
    places = [(int(e['model'][1:]), e.get('origin', '0 0 0')) for e in entities if e.get('model', '').startswith('*')] if entities else [(0, '0 0 0')]
    for model, origin in places:
        first, count = models[model][8:]
        for side, n, shader in brushes[first:first+count]:
            if n and contents[shader] & 0x10001:
                hull = planes[sides[side:side+n]].copy()
                hull[:, 3] += hull[:, :3] @ np.array(list(map(float, origin.split())))
                yield bool(contents[shader] & 1), hull


def reach(start, way, hull):
    """How far each shot gets before it enters a brush."""
    u, w = start @ hull[:, :3].T - hull[:, 3], way @ hull[:, :3].T
    with np.errstate(divide='ignore', invalid='ignore'):
        t = -u / w
    enter, leave = np.where(w < 0, t, -np.inf).max(1), np.where(w > 0, t, np.inf).min(1)
    return np.where((enter <= leave) & (leave > 0) & ~((w == 0) & (u > 0)).any(1), np.maximum(enter, 0), 1)


def ask(job):
    ident, title, name, games, folder = job
    game = int(ident) // 256
    rng = np.random.default_rng(int(ident))
    entities = json.loads((Path(games)/ident/'entities.json').read_text())
    spawns = np.array([list(map(float, e['origin'].split())) for e in entities if 'origin' in e and e['classname'] in (
        'info_player_deathmatch', 'info_player_start', 'info_player_teamspawn', 'team_CTF_redspawn', 'team_CTF_bluespawn',
        'team_CTF_redplayer', 'team_CTF_blueplayer')])
    start = spawns[rng.integers(len(spawns), size=N)] + [0, 0, 24]
    turn, rise = rng.uniform(0, 2*np.pi, N), rng.uniform(-.1, .35, N)
    way = np.stack([np.cos(turn)*np.cos(rise), np.sin(turn)*np.cos(rise), np.sin(rise)], 1) * 3000
    spread = np.stack([rng.uniform(-640, 640, N), rng.uniform(-640, 640, N), rng.uniform(-64, 320, N)], 1)
    feet = spawns[rng.integers(len(spawns), size=N)] + spread
    if title in ('cs', 'tfc'):
        import goldworld
        import worldmovers
        turned = 0
        path = goldworld.ROOT/goldworld.MODS[title]/'maps'/(name+'.bsp')
        if not path.is_file():
            path = goldworld.ROOT/'retail/cs16/client-v25/cstrike/maps'/(name+'.bsp')
        data, base = path.read_bytes(), 4
    else:
        import idworld
        files, _ = idworld.archives(title, False)
        data, base = idworld.read(files, f'maps/{name}.bsp'), 8
    lump = lambda k: (lambda o, n: bytes(data[o:o+n]))(*struct.unpack_from('<ii', data, base+8*k))
    solid = np.ones((2, N))
    if title in ('cs', 'tfc'):
        # A place counts only if the original says the same a unit to every side.
        nudges = [(0, 0, 0), *product((-1, 1), repeat=3), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
        # The world, and the solid things in it that never move, each in its own hull.
        text = [dict(re.findall(r'"([^"]*)"\s*"([^"]*)"', b)) for b in re.findall(r'\{((?:[^{}"]|"[^"]*")*)\}', lump(0).decode('latin1'))]
        moving = worldmovers.collect(text)
        things = [(0, np.zeros(3))]
        for e in text:
            k = int(e['model'][1:]) if e.get('model', '').startswith('*') else 0
            flags = int(e.get('spawnflags', 0))
            if k and k not in moving and goldworld.solid(e['classname'], flags, e) and not (e['classname'] == 'func_wall_toggle' and flags & 1):
                shift, turn = goldworld.pose(e, struct.unpack_from('<9f7i', lump(14), 64*k), flags)
                things.append((k, np.array(shift, float)))
                turned += turn is not None
        blocked = np.array([[np.any([gold(lump, feet+[0, 0, z]+d-at, k, h) for k, at in things], 0) for d in nudges] for h, z in ((1, 36), (3, 18))])
        # And only inside the map: beyond its walls the original is solid throughout.
        nodes = np.array(list(struct.iter_unpack('<Ihh16x', lump(5))))
        air = np.array([c for c, in struct.iter_unpack('<i24x', lump(10))])
        planes = np.frombuffer(lump(1), '<f4').reshape(-1, 5)[:, :4].astype(float)
        inside = np.ones(N, bool)
        for z in (2, 18, 34):
            at = np.zeros(N, int)
            while (live := at >= 0).any():
                p, k = (feet+[0, 0, z])[live], nodes[at[live]]
                q = planes[k[:, 0]]
                at[live] = np.where((p * q[:, :3]).sum(1) >= q[:, 3], k[:, 1], k[:, 2])
            inside &= np.isin(air[-1-at], (-1, -3))
        blocked[:, :, ~inside] = [[[True]] + [[False]]*(len(nudges)-1)]
        solid[:] = np.nan
    else:
        sizes = ((15, 56), (15, 40)) if title == 'q3' else ((18, 72), (18, 48))
        blocked = np.zeros((2, 2, N), bool)
        for full, hull in brushes_id(lump):
            row = solid[0 if full else 1]
            np.minimum(row, reach(start, way, hull), out=row)
            for k, (r, tall) in enumerate(sizes):
                grow = r*np.abs(hull[:, :2]).sum(1) + tall*np.maximum(0, -hull[:, 2])
                gap = feet @ hull[:, :3].T - hull[:, 3] - grow
                blocked[k, 0] |= (gap < -1).all(1)
                blocked[k, 1] |= (gap < 1).all(1)
        # A solid thing flush with a player wall stops a shot at the very same place.
        for full, hull in brushes_id(lump, entities):
            if full:
                solid[1, abs(reach(start, way, hull) - solid[1]) < 1e-5] = 1
    (Path(folder)/f'{ident}.ask').write_bytes(struct.pack('<I', N) + np.concatenate([start, way], 1).astype('<f4').tobytes() + feet.astype('<f4').tobytes())
    return ident, name, solid, blocked.all(1), ~blocked.any(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--games', type=Path, default=ROOT/'dist/server/Games')
    parser.add_argument('--maps', nargs='*')
    args = parser.parse_args()
    games = args.games.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for folder in ('client', 'server', 'wire'):
            shutil.copytree(ROOT/folder, work/folder)
        shutil.copy(ROOT/'workspace.blood', work)
        shutil.copy(ROOT/'scripts/clip/main.blood', work/'server/main.blood')
        jobs = [(*l.split()[:3], str(games), tmp) for l in (ROOT/'games/maps.tsv').read_text().splitlines()]
        jobs = [j for j in jobs if not args.maps or j[0] in args.maps]
        subprocess.run([Path.home()/'.blood/bin/blood', 'build', 'uplinkd.main', '-o', 'clip'], cwd=work, stdout=subprocess.DEVNULL, check=True)
        with ProcessPoolExecutor(6) as pool:
            truth = list(pool.map(ask, jobs))
        subprocess.run([work/'clip'], env=dict(os.environ, WORLDS=str(games), ASKS=tmp), check=True)
        bad = 0
        for ident, name, (full, only), shut, free in truth:
            say = (work/f'{ident}.say').read_bytes()
            ours = np.frombuffer(say, '<f4', N)
            fits = np.frombuffer(say, 'u1', offset=4*N).reshape(N, 2).T.astype(bool)
            shots = '' if np.isnan(full).any() else (
                f'shots stopped by a player wall {((only < full-1e-3) & (abs(ours-only) < 1e-5)).mean():6.2%}, '
                f'flying through a wall {(ours > full+2e-3).mean():6.2%} | ')
            through = [(fits[k] & shut[k]).sum()/max(1, shut[k].sum()) for k in (0, 1)]
            closed = [(~fits[k] & free[k]).sum()/max(1, free[k].sum()) for k in (0, 1)]
            wrong = any(through[k] > .002 and (fits[k] & shut[k]).sum() > 1 for k in (0, 1)) or (shots and (ours > full+2e-3).mean() > .002) or (shots and ((only < full-1e-3) & (abs(ours-only) < 1e-5)).mean() > .002)
            bad += bool(wrong)
            print('BAD' if wrong else 'ok ', ident, name, '|', shots + f'standing: open where shut {through[0]:6.2%}, shut where open {closed[0]:6.2%} | crouched: {through[1]:6.2%}, {closed[1]:6.2%}')
        print('FAIL' if bad else 'PASS', f'{len(truth)} maps, {bad} differ')
        raise SystemExit(bool(bad))
