#!/usr/bin/env python3
"""Run two hidden Metal clients against an isolated UDP server. Requires ./build.sh server and Docker."""
from collections import deque
from dataclasses import dataclass
from typing import NamedTuple
import json
import math
import os
from pathlib import Path
from fun_cache import seed
from queue import Empty, Queue
import re
import socket
import subprocess as sp
import tempfile
from threading import Thread
from time import monotonic

ROOT = Path(__file__).resolve().parents[1] / 'dist'
APP = ROOT / 'Uplink.app/Contents'
NAMES = ('Alpha', 'Beta')
LOBBY = 65535
ERROR = re.compile(r'\b(?:errors?|panic|fatal|failed|failure|denied|could not|cannot|crash|trap)\b', re.I)
INVITE = re.compile(r'uplink://127\.0\.0\.1:\d+\?key=\w+&code=\w+')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Player(NamedTuple):
    seq: int
    kills: int
    skin: int
    deaths: int
    hp: int
    weapon: int
    x: float
    y: float
    z: float
    yaw: float
    ammo: int


# Keep release collision and entities except for spawn selection. Each pair
# faces across an open patch, so a shot cannot depend on random spawn order.
SPAWNS = {
    0: ('288 88 128', '384 88 128'),
    275: ('352 2464 -88', '448 2464 -88'),
    514: ('3048 -1000 -432', '3048 -936 -432'),
    768: ('-1536 -1280 -196', '-1664 -1280 -196'),
}


def fixtures(tmp):
    games = tmp / 'Games'
    games.mkdir()
    spawns = {'info_player_deathmatch', 'info_player_start', 'info_player_teamspawn',
              'team_CTF_redspawn', 'team_CTF_bluespawn', 'team_CTF_redplayer', 'team_CTF_blueplayer'}
    for arena, pair in SPAWNS.items():
        for number in (arena, arena + 1):
            folder = games / str(number)
            sp.run(['cp', '-cR', ROOT / 'server/Games' / str(number), folder], check=True)
            if number != arena:
                continue
            path = folder / 'entities.json'
            entities = [e for e in json.loads(path.read_text()) if e['classname'] not in spawns]
            entities.extend(dict(classname='info_player_deathmatch', origin=pos) for pos in pair)
            path.write_text(json.dumps(entities))
    return games


@dataclass
class View:
    people: int
    me: int
    arena: int
    tick: int
    menu: int
    overlay: bool
    roster: dict
    players: dict

    @classmethod
    def parse(cls, line):
        words = line.split()
        split = words.index('players')
        require(words[7] == 'roster', line)
        roster = {}
        players = {}
        for entry in words[8:split]:
            who, arena = map(int, entry.split(':'))
            require(who not in roster, line)
            roster[who] = arena
        for entry in words[split + 1:]:
            fields = entry.split(':')
            who, seq, kills, skin, deaths, hp, weapon = map(int, fields[:7])
            require(who not in players and seq >= 0 and 0 <= kills < 2**32, line)
            players[who] = Player(seq, kills, skin, deaths, hp, weapon, *map(float, fields[7:11]), int(fields[11]))
        return cls(*map(int, words[1:6]), words[6] == "true", roster, players)


class Trial:
    trace = False

    def __init__(self):
        self.deadline = monotonic() + 32 + 16 + 8  # Reserve time for cleanup.
        self.events = Queue()
        self.processes = {}
        self.views = {}
        self.frames = {}
        self.rendered = dict.fromkeys(NAMES, 0)
        self.history = deque(maxlen=16)
        self.invite = None
        self.finished = set()

    def remaining(self):
        left = self.deadline - monotonic()
        require(left > 0, 'trial deadline exceeded')
        return left

    def docker(self, *args):
        return sp.check_output(['docker', *args], text=True, timeout=self.remaining()).strip()

    def start(self, name, args, **kwargs):
        proc = sp.Popen(args, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, errors='replace', **kwargs)
        self.processes[name] = proc

        def read():
            with proc.stdout:
                for line in proc.stdout:
                    self.events.put((name, line.strip()))
            self.events.put((name, None))

        Thread(target=read, daemon=True).start()

    def send(self, name, command):
        stream = self.processes[name].stdin
        stream.write(command + '\n')
        stream.flush()

    def sample(self, name, line):
        pass

    def wait(self, phase, ready, quitting=False):
        limit = min(self.deadline, monotonic() + 8)
        while not ready():
            try:
                name, line = self.events.get(timeout=max(0,limit - monotonic()))
                require(monotonic() <= limit, phase)
            except Empty:
                raise TimeoutError(phase) from None
            if line is None:
                code = self.processes[name].wait(timeout=self.remaining())
                require(quitting and name in NAMES and code == 0, f'{name} exited {code} during {phase}')
                self.finished.add(name)
                continue
            if match := INVITE.search(line):
                self.invite = match[0]  # Exclude the single-use admin token.
                continue
            self.history.append(f'{name} {line}')
            require(not ERROR.search(line), f'{name} during {phase}: {line}')
            if line.startswith('render:'):
                require(re.match(r'render: [1-9]\d* completed\b', line), line)
                self.rendered[name] += 1
            if name == 'server' and line.startswith('match-frame '):
                _, arena, tick, size, *players = line.split()
                self.frames[int(arena), int(tick)] = (int(size), {
                    int(fields[0]): tuple(map(int, fields[1:]))
                    for fields in (row.split(':') for row in players)
                })
            if line.startswith('fun:'):
                self.views[name] = View.parse(line)
            self.sample(name, line)

    def membership(self, arena, members):
        expected = {self.ids[n]: arena for n in members}
        return all(v.people == 2 and v.me == self.ids[n] and v.roster == expected
                   and v.arena == expected.get(v.me, LOBBY)
                   and v.players.keys() == (expected.keys() if n in members else set())
                   for n, v in self.views.items()) and len(self.views) == len(NAMES)

    def match(self, arena):
        host, guest = NAMES
        before = self.rendered.copy()
        game = arena // 256
        skin = (23, 8, 4, 9)[game]
        unchosen = (70, 1, 1, 1)[game]  # Quake III starts everyone as Sarge.
        primary = (2, 4, 4, 3)[game]  # An Allied character carries the Thompson.
        alternate = (1, 1, 1, 17)[game]
        self.send(host, f'character {game * 256 + skin}\ngallery {arena}')
        self.wait(f'{arena} create', lambda: self.membership(arena, [host]))
        h, g = self.ids[host], self.ids[guest]
        require(self.views[host].players[h].kills == 0, 'new map inherited kills')
        self.send(guest, f'sidebar {arena}')

        def agree(phase, test):
            seen = {n: {} for n in NAMES}

            def shared():
                if not self.membership(arena, NAMES):
                    return False
                for name, view in self.views.items():
                    seen[name][view.tick] = view.players
                for tick in sorted(seen[host].keys() & seen[guest].keys()):
                    if (arena, tick) not in self.frames:
                        continue
                    size, server = self.frames[arena, tick]
                    players = seen[host].pop(tick)
                    require(server == {i: p[:6] for i,p in players.items()},
                            f'{arena} server mismatch at {tick}: {server} {players}')
                    require(players == seen[guest].pop(tick), f'{arena} divergent state at {tick}')
                    if test(players[h], players[g]):
                        print(arena, phase, tick, size, *players.values(), flush=True)
                        return True
                return False
            self.wait(f'{arena} {phase}', shared)

        agree('spawn', lambda a,b: a.seq and b.seq and a.hp and b.hp and a.skin == skin and b.skin == unchosen)
        for key, page in ((53, 3), (53, 0), (48, 1), (48, 0)):
            self.send(host, f'gamekey {key}')
            self.wait(f'{arena} menu {page}', lambda: self.views[host].menu == page and
                      self.views[host].overlay == bool(page))
        a, b = (self.views[host].players[i] for i in (h,g))
        angle = math.degrees(math.atan2(b.y - a.y, b.x - a.x))
        self.send(host, f'drive {angle} 0 1 {alternate}')
        agree('move', lambda p,q: math.hypot(p.x-a.x,p.y-a.y) > 2)
        self.send(host, f'drive {angle} 0 0 {alternate}')
        agree('switch', lambda p,q: p.weapon == alternate)
        self.send(host, f'drive {angle} 0 0 {primary}')
        agree('armed', lambda p,q: p.weapon == primary)
        a, b = (self.views[host].players[i] for i in (h,g))
        angle = math.degrees(math.atan2(b.y - a.y, b.x - a.x))
        # Level from the eye: knockback carries the target away, and a slope would meet the floor.
        pitch = math.degrees(math.atan2(b.z - a.z, math.hypot(b.x - a.x, b.y - a.y)))
        self.send(guest, f'character {game * 256 + 2}')
        self.send(host, f'drive {angle} {pitch} 64 0')
        agree('hit', lambda p,q: q.hp < b.hp and p.ammo < a.ammo)
        agree('kill', lambda p,q: p.kills == 1 and q.deaths == 1 and q.hp == 0)
        self.send(host, 'drive 0 0 0 0')
        if game == 0:  # Quake III waits for the dead to press fire.
            self.send(guest, 'drive 90 0 64 0')
        agree('respawn', lambda p,q: p.kills == 1 and q.deaths == 1 and q.hp > 0 and q.skin == 2)
        if game == 0:  # And in Counter-Strike whoever holds a key stays down.
            self.send(guest, 'drive 90 0 0 0')
        self.send(host, f'gallery {arena + 1}')
        self.wait('switch map', lambda: self.views[host].arena == arena + 1 and
                  h in self.views[host].players and self.views[host].players[h].kills == 0 and
                  self.views[guest].players.keys() == {g})
        self.send(host, f'join_map {arena}')
        agree('rejoin', lambda p,q: p.kills == 1 and q.deaths == 1)
        # Inspect direct children, including zombies, while the container stays live.
        end = monotonic() + 1
        children = self.children()
        while len(children) > 1 and monotonic() < end:
            children = self.children()
        require(len(children) == 1 and f'--match {arena} ' in children[0], f'unexpected workers {children}')
        require(re.search(r'cpu=\d+ nice=16$', children[0]), f'worker isolation {children}')
        print(arena, 'worker', children[0], flush=True)
        self.send(guest, f'arena {LOBBY}')
        self.wait(f'{arena} solo', lambda: self.membership(arena, [host]))
        self.send(host, f'arena {LOBBY}')
        self.wait(f'{arena} leave and render', lambda: self.membership(arena, []) and
                  all(self.rendered[n] > before[n] for n in NAMES))
        # The launcher reaps asynchronously every 125 ms. An empty roster
        # precedes waitpid, so observe completion with a bounded deadline.
        end = monotonic() + 1
        survivors = self.children()
        while survivors and monotonic() < end:
            survivors = self.children()
        require(not survivors, f'{arena} workers survived empty match: {survivors}')

        self.send(host, f'gallery {arena}')
        self.wait('empty reset', lambda: self.membership(arena, [host]))
        require(self.views[host].players[h].kills == 0, 'score survived empty arena')
        self.send(host, f'arena {LOBBY}')
        self.wait('reset exit', lambda: self.membership(arena, []))
        print(arena, 'reset verified', flush=True)

    def children(self):
        # Docker exec is outside uplinkd's process tree. Read Linux's child
        # list for every thread so an unreaped worker also fails the test.
        rows = self.docker('exec', self.cid, 'sh', '-ec', r"""
            for pid in $(cat /proc/1/task/*/children); do
                # A PID can disappear between children, cmdline and stat.
                # If still present, include it even if it became a zombie.
                cmd=$(tr '\000' ' ' 2>/dev/null < "/proc/$pid/cmdline") || cmd=
                cpu=$(awk '/^Cpus_allowed_list:/ {print $2}' "/proc/$pid/status" 2>/dev/null) || cpu=
                level=$(awk '{print $19}' "/proc/$pid/stat" 2>/dev/null) || level=
                if [ -d "/proc/$pid" ]; then
                    printf '%s %s cpu=%s nice=%s\n' "$pid" "$cmd" "$cpu" "$level"
                fi
            done
        """)
        return rows.splitlines()

    def connect(self, name, port):
        return self.invite

    def play(self):
        for arena in SPAWNS:
            self.match(arena)

    def prepare(self, games, client_games):
        pass

    def run(self, tmp):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind(('127.0.0.1', 0))
            port = str(sock.getsockname()[1])
        games = fixtures(tmp)
        self.cid = self.docker('run', '--rm', '-d', '--entrypoint', '/uplinkd',
            '-p', f'127.0.0.1:{port}:{port}/udp', '-v', f'{ROOT}/uplinkd-linux-arm64:/uplinkd:ro',
            '-v', f'{games}:/data/Games:ro', 'postgres:18', '--no-router', '--trace-matches',
            '--dir', '/data', '--address', '127.0.0.1:' + port, '--port', port)
        try:
            self.start('server', ['docker', 'logs', '-f', self.cid])
            self.wait('server invite', lambda: self.invite)
            # Unpack once, then clone separate writable caches for both profiles.
            ready = seed(tmp / NAMES[0], cold=bool(os.getenv("UPLINK_TEST_DOWNLOAD")))
            self.prepare(tmp / 'Games', ready / 'Games')
            if games.is_relative_to(tmp):
                # As a release has it: the server compares this pack with the players'.
                sp.run(['python3', ROOT.parent / 'games/stamp.py', games, ROOT / 'fun.upa'], check=True, stdout=sp.DEVNULL)
            sp.run(['cp', '-cR', tmp / NAMES[0], tmp / NAMES[1]], check=True)
            for name in NAMES:
                env = dict(PATH=os.environ['PATH'], USER=name, HOME=str(tmp), UPLINK_SCRIPT='-',
                           UPLINK_BENCH_RENDER='1', UPLINK_BENCH_HZ='128',
                           UPLINK_TEST_TRACE='1' if self.trace else '0',
                           UPLINK_HOME=str(tmp / name), UPLINK_RES=str(APP / 'Resources'))
                self.start(name, [APP / 'MacOS/Uplink'], stdin=sp.PIPE, env=env)
                self.send(name, f'observe\nconnect {self.connect(name, int(port))}')
            self.wait('both clients online', lambda: len(self.views) == 2 and
                      all(v.people == 2 and v.arena == LOBBY for v in self.views.values()))
            self.ids = {n: v.me for n, v in self.views.items()}
            require(len(set(self.ids.values())) == 2, 'duplicate identity')
            self.play()
            for name in NAMES:
                self.send(name, 'quit')
                self.processes[name].stdin.close()
            self.wait('shutdown', lambda: len(self.finished) == 2, quitting=True)
        except Exception:
            print(*self.history, sep='\n', flush=True)
            raise
        finally:
            for proc in self.processes.values():
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
            sp.run(['docker', 'rm', '-f', '-v', self.cid], timeout=64, stdout=sp.DEVNULL, stderr=sp.DEVNULL)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        started = monotonic()
        Trial().run(Path(directory))
        print(f"PASS {monotonic() - started:.3f}s")
