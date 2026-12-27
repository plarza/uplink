#!/usr/bin/env python3
"""Measure real hidden client prediction and UDP transport through seeded loopback delays.

Each client gets a private relay. Delay is one-way, jitter is uniform ±ms and
loss applies independently in both directions. Usage: test-network.py [0|275|514|768]
plays that map, one of each game; without a number all four at once. Includes encrypted voice and
control overhead in UDP counts. No traffic to public addresses.
"""
from collections import Counter
from heapq import heappop, heappush
import math
from pathlib import Path
from random import Random
import runpy
from select import select
import socket
import subprocess
import sys
import tempfile
from threading import Event, Thread
from time import monotonic

fun = runpy.run_path(str(Path(__file__).with_name('test-fun.py')))
Trial, require, NAMES, SPAWNS = (fun[k] for k in ('Trial', 'require', 'NAMES', 'SPAWNS'))


class Relay:
    def __init__(self, port, seed):
        self.server = ('127.0.0.1', port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('127.0.0.1', 0))
        self.port = self.sock.getsockname()[1]
        self.random = Random(seed)
        self.profile = (0, 0, 0)
        self.counts = Counter()
        self.stop = Event()
        self.worker = Thread(target=self.run, daemon=True)
        self.worker.start()

    def run(self):
        pending = []
        client = None
        while not self.stop.is_set():
            while pending and pending[0][0] <= monotonic():
                _, dest, data = heappop(pending)
                self.sock.sendto(data, dest)
            wait = min(.032, max(0, pending[0][0] - monotonic())) if pending else .032
            if not select([self.sock], [], [], wait)[0]:
                continue
            data, addr = self.sock.recvfrom(65536)
            if addr == self.server:
                dest = client
                direction = 'down'
            else:
                if client is None:
                    client = addr
                if client != addr:
                    continue
                dest = self.server
                direction = 'up'
            if dest is None:
                continue
            delay, jitter, loss = self.profile
            counters = self.counts
            counters[direction] += len(data)
            counters['packets'] += 1
            if self.random.random() < loss:
                counters['drops'] += 1
                continue
            due = monotonic() + max(0, delay + self.random.uniform(-jitter, jitter)) / 1000
            heappush(pending, (due, dest, data))

    def close(self):
        self.stop.set()
        self.worker.join()
        self.sock.close()


def stats(values):
    v = sorted(values)
    require(v, 'empty distribution')
    return tuple(round(v[min(len(v)-1, len(v)*p//100)], 2) for p in (50, 95, 99))


class Network(Trial):
    trace = True

    def __init__(self, arena):
        super().__init__()
        self.arena = arena
        self.jumps = []
        self.relays = {}
        self.sent = {}
        self.acks = {}
        self.errors = {}
        self.sizes = {}
        self.server = {}

    def connect(self, name, port):
        relay = self.relays[name] = Relay(port, NAMES.index(name))
        return self.invite.replace(f':{port}?', f':{relay.port}?')

    def sample(self, name, line):
        if name != NAMES[0]:
            return
        if line.startswith('prediction '):
            _, seq, tick, error = line.split()
            self.sent[int(seq)] = monotonic()
            if float(error) >= 0:
                self.errors.setdefault(int(tick), float(error))
                if float(error) > 4:
                    self.jumps.append((round(monotonic()-self.began, 2), round(float(error), 1)))
        if line.startswith('fun:'):
            view = self.views[name]
            if view.me in view.players:
                player = view.players[view.me]
                if player.seq in self.sent:
                    self.acks.setdefault(player.seq, (monotonic()-self.sent[player.seq])*1000)
                if (view.arena, view.tick) in self.frames:
                    self.sizes[view.tick] = self.frames[view.arena, view.tick][0]

    def play(self):
        host, guest = NAMES
        arena = self.arena
        gun = (2, 4, 4, 9)[arena // 256]
        self.began = monotonic()
        if arena == 768:
            self.send(host, f'character {arena+6}')  # The heavy: a scout's hundred nails do not last four rounds.
        self.send(host, f'gallery {arena}')
        self.wait('map', lambda: self.membership(arena, [host]))
        self.send(guest, f'join_map {arena}')
        h, g = self.ids[host], self.ids[guest]
        self.wait('warm renderer', lambda: self.membership(arena, NAMES) and
                  all(v.players[v.me].seq >= 64 for v in self.views.values()))
        for delay, jitter, loss in [(0, 0, 0), (32, 4, 1/128), (64, 8, 1/64), (150, 16, 1/32)]:
            for relay in self.relays.values():
                relay.profile = delay, jitter, loss
            start = self.views[host].tick
            self.wait('settle', lambda: self.views[host].tick >= start + 64)
            self.acks.clear()
            self.sizes.clear()
            self.errors.clear()
            self.jumps.clear()
            self.began = monotonic()
            for relay in self.relays.values():
                relay.counts = Counter()
            a,b = (self.views[host].players[i] for i in (h,g))
            angle = math.degrees(math.atan2(b.y-a.y,b.x-a.x))
            start = monotonic()
            # One short strafe and its return. Wait on the local clock, not
            # an acknowledgement that arrives one round trip later.
            for buttons in (4, 8, 0):
                self.send(host, f'drive {angle} 0 {buttons} {gun}')
                until = monotonic() + (.128 if buttons else .256 + .002*delay)
                self.wait('strafe', lambda: monotonic() >= until)
            # Aim only once both have stood still for a while, on a busy Mac too.
            still = [None, 0]
            def stands():
                view = self.views[host]
                spots = [(view.players[i].x, view.players[i].y, view.players[i].z) for i in (h,g)]
                if spots != still[0]:
                    still[:] = spots, view.tick
                return view.tick >= still[1] + 32
            self.wait('stand', stands)
            p,q = (self.views[host].players[i] for i in (h,g))
            require(math.hypot(p.x-q.x, p.y-q.y) > 0, 'coincident spawns')
            yaw = math.degrees(math.atan2(q.y-p.y, q.x-p.x))
            pitch = math.degrees(math.atan2(q.z-p.z-8, math.hypot(q.x-p.x,q.y-p.y)))
            fire = monotonic()
            self.send(host, f'drive {yaw} {pitch} 64 {gun}')
            self.wait('damage', lambda: self.views[host].players[g].hp + 4 < q.hp)
            hit = (monotonic()-fire)*1000
            self.wait('lethal hit', lambda: all(v.players[h].kills == a.kills+1 and
                      v.players[g].deaths == b.deaths+1 for v in self.views.values()))
            self.send(host, 'drive 0 0 0 0')
            if arena < 256:
                self.send(guest, 'drive 0 0 64 0')  # Quake III waits for the dead to press fire, Counter-Strike until they press nothing.
            self.wait('respawn', lambda: all(v.players[g].hp > 0 for v in self.views.values()))
            self.send(guest, 'drive 0 0 0 0')
            elapsed = monotonic()-start
            c = self.relays[host].counts
            print(arena, dict(one_way_ms=delay, jitter_ms=jitter, loss=loss, packets=c['packets'],
                       lost=c['drops'], up_Bps=round(c['up']/elapsed), down_Bps=round(c['down']/elapsed),
                       samples=len(self.acks), ack_ms=stats(self.acks.values()), hit_ms=round(hit,2),
                       snapshot_bytes=stats(self.sizes.values()), correction_units=stats(self.errors.values()),
                       peak_correction=max(self.errors.values()), jumps=self.jumps[:8], kills=a.kills+1), flush=True)


def play(arena):
    trial = Network(arena)
    try:
        with tempfile.TemporaryDirectory() as directory:
            trial.run(Path(directory))
    finally:
        for relay in trial.relays.values():
            relay.close()


if __name__ == '__main__':
    if len(sys.argv) > 1:
        play(int(sys.argv[1]))
    else:
        runs = [subprocess.Popen([sys.executable, __file__, str(arena)]) for arena in SPAWNS]
        sys.exit(max([abs(run.wait()) for run in runs]))
