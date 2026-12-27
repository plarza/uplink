#!/usr/bin/env python3
"""Two hidden clients and a Linux server, real maps with one synthetic lift.

Install the same temporary UMV1 deck on both ends. Check server positions
decoded by both clients, and compare their frame-rate cameras to the actual
render-phase deck. No claim that a retail map has a lift at these coordinates.
"""
from pathlib import Path
import argparse
import json
import runpy
import struct
import tempfile
from time import monotonic

fun = runpy.run_path(str(Path(__file__).with_name('test-fun.py')))
Trial, require, NAMES, SPAWNS = (fun[k] for k in ('Trial', 'require', 'NAMES', 'SPAWNS'))


class Lifts(Trial):
    trace = True
    switch = False
    travel = 16
    duration = 384
    tolerance = 1
    tracking = False

    def prepare(self, games, client_games):
        self.bottom = {}
        self.deck_ids = {}
        self.tracking = False
        for arena, pair in SPAWNS.items():
            folder = games / str(arena)
            entities = json.loads((folder / 'entities.json').read_text())
            offset = 35 if arena//256 in (1, 3) else 23
            x, y, z = zip(*(tuple(map(float, p.split())) for p in pair))
            deck = self.bottom[arena] = z[0] + 8 - offset
            for e in entities:
                if e['classname'] == 'info_player_deathmatch':
                    a, b, _ = e['origin'].split()
                    e['origin'] = f'{a} {b} {deck + offset + 16}'
            (folder / 'entities.json').write_text(json.dumps(entities))
            blob = struct.pack('<4sI4I20f', b'UMV1', 1, 2, 0, 0, 0xffffffff,
                               min(x)-32, min(y)-32, deck-8, max(x)+32, max(y)+32, deck,
                               0, 0, 16, 0, 0, 0, 0, 0, 0, 16, 0.5, 0, 0, 0)
            path = folder / 'movers.bin'
            source = path.read_bytes() if path.exists() else struct.pack('<4sI', b'UMV1', 0)
            magic, count = struct.unpack_from('<4sI', source)
            require(magic == b'UMV1' and len(source) == 8 + 96*count, f'invalid movers {arena}')
            self.deck_ids[arena] = str(count)
            combined = struct.pack('<4sI', magic, count+1) + source[8:] + blob[8:]
            for root in (folder, client_games / str(arena)):
                (root / 'movers.bin').write_bytes(combined)

    def sample(self, name, line):
        if not self.tracking or name not in NAMES:
            return
        if line.startswith('ride '):
            _, tick, mover, phase, z, eye = line.split()
            if mover == self.deck:
                self.samples[name].append((int(tick), float(phase), float(z), float(eye)))
        if line.startswith('fun:'):
            v = self.views[name]
            if len(v.players) == 2:
                self.frames_seen[name][v.tick] = {i:p.z for i,p in v.players.items()}

    def match(self, arena):
        host, guest = NAMES
        self.send(host, f'gallery {arena}')
        self.wait('create', lambda: self.membership(arena, [host]))
        self.send(guest, f'sidebar {arena}')
        self.wait('join', lambda: self.membership(arena, NAMES))
        # V2 texture decode can outlast joining. Start the observation
        # interval once both renderers are delivering input.
        self.wait('warm renderers', lambda: all(v.players[v.me].seq >= 16
                  for v in self.views.values()))
        self.samples = {n: [] for n in NAMES}
        self.frames_seen = {n: {} for n in NAMES}
        self.tracking = True
        self.deck = self.deck_ids[arena]
        start = self.views[host].tick
        self.wait('round trip', lambda: all(v.tick >= start + self.duration for v in self.views.values()))
        self.tracking = False
        left, right = (self.frames_seen[n] for n in NAMES)
        common = left.keys() & right.keys()
        require(len(common) >= 64, f'too few shared ticks {len(common)}')
        for t in common:
            require(left[t] == right[t], f'{arena} disagreement at {t}')
        for name in NAMES:
            zs = [left[t][self.ids[name]] for t in common]
            require(max(zs)-min(zs) >= self.travel-1, f'{arena} stationary {name} {min(zs)}..{max(zs)}')
            samples = self.samples[name]
            require(len(samples) >= 128, f'{arena} missing render samples {name}')
            height = {0: 50, 1: 53}.get(arena // 256, 64)
            errors = sorted(abs(eye-height-self.bottom[arena]-self.travel*phase) for _,phase,_,eye in samples)
            p95 = errors[len(errors)*95//100]
            print(arena, name, 'ticks',len(common),'frames',len(errors),'range',min(zs),max(zs),
                  'camera-deck error p95/max',round(p95,3),round(errors[-1],3),flush=True)
            require(p95 < self.tolerance, f'{arena} camera drift {p95}')
        for name in NAMES:
            self.send(name, 'arena 65535')
        self.wait('leave', lambda: self.membership(arena, []))


class Native(Lifts):
    # Keep the converted platform, collision, mesh and all linked targets.
    # Only the spawn locations change. Both feet start above platform 0.
    pairs = {782: ('-32 -1592 459', '32 -1592 459')}
    duration = 1024
    travel = 200
    tolerance = 2

    def prepare(self, games, client_games):
        server = (games / '782/movers.bin').read_bytes()
        require(server == (client_games / '782/movers.bin').read_bytes(), 'different native lifts')
        row = struct.unpack_from('<4I20f', server, 8)
        require(row[0] == 2 and row[9] == 216 and row[12] == self.travel, 'map 782 changed')
        self.bottom = {782: row[9]}
        self.deck_ids = {782: '0'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true', help='ride the original platform on map 782')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        start = monotonic()
        (Native if options.native else Lifts)().run(Path(directory))
        print(f'PASS {monotonic()-start:.3f}s')
