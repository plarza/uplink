#!/usr/bin/env python3
"""Play Quake III live: two hidden clients, one real server, all three agreeing.

test-q3.py                               all parts side by side, under a minute
test-q3.py weapons | items | world | walls       one part
"""
import json
import math
from pathlib import Path
import runpy
import subprocess as sp
import sys
import tempfile
from time import monotonic

fun = runpy.run_path(str(Path(__file__).with_name('test-fun.py')))
Trial, require, NAMES = (fun[k] for k in ('Trial', 'require', 'NAMES'))
FIRE = 64
HOST, GUEST = (240, -1000, 352), (560, -1000, 352)
GUNS = {2: 'machinegun', 3: 'shotgun', 4: 'grenadelauncher', 5: 'rocketlauncher',
        6: 'lightning', 7: 'railgun', 8: 'plasmagun', 9: 'bfg'}
# classname, the code the pickup must announce
ITEMS = [('weapon_'+n, w) for w, n in GUNS.items() if w != 2] + [
    ('ammo_bullets', 10), ('ammo_shells', 11), ('ammo_grenades', 12), ('ammo_rockets', 13), ('ammo_lightning', 14),
    ('ammo_slugs', 15), ('ammo_cells', 16), ('ammo_bfg', 17), ('item_health_small', 18), ('item_health', 19),
    ('item_health_large', 20), ('holdable_medkit', 32), ('item_health_mega', 21), ('item_armor_shard', 22),
    ('item_armor_combat', 23), ('item_armor_body', 24), ('holdable_teleporter', 31), ('item_quad', 25),
    ('item_haste', 26), ('item_invis', 27), ('item_regen', 28), ('item_flight', 29), ('item_enviro', 30)]
CELLS = [(208+72*(c if r % 2 == 0 else 6-c), -840+70*r) for r in range(5) for c in range(7)]
FLAG = {25: 8, 26: 16, 27: 32, 28: 1024, 29: 256, 30: 512}


class Play(Trial):
    limit = 32+16+8  # the whole check stays under a minute

    def __init__(self):
        super().__init__()
        self.deadline = monotonic()+self.limit
        self.extra = {}
        self.last = {}
        self.pressing = set()
        self.heard = self.missed = 0

    def spots(self):
        return {13: (HOST, GUEST)}

    def entities(self, arena):
        return []

    def prepare(self, games, client_games):
        for arena, pair in self.spots().items():
            path = games/str(arena)/'entities.json'
            keep = [e for e in json.loads(path.read_text())
                    if not e['classname'].startswith(('info_player', 'team_CTF', 'item_', 'weapon_', 'ammo_', 'holdable_'))]
            keep += [dict(classname='info_player_deathmatch', origin=' '.join(map(str, p))) for p in pair]
            path.write_text(json.dumps(keep+self.entities(arena)))

    def sample(self, name, line):
        if line.startswith('fun:'):
            rows = line.split(' players', 1)[1].split()
            self.extra[name] = {int(f[0]): dict(zip(('armor', 'role', 'owned', 'flags'), map(int, f[12:16])))
                                for f in (r.split(':') for r in rows)}
            view = self.views[name]
            arena, tick = self.last.get(name, (None, 0))
            if arena == view.arena != 65535 and view.tick > tick:
                # Every fourth tick is sent. A gap draws a red bar on the lag meter.
                self.heard += 1
                self.missed += max(0, (view.tick-tick)//4-1)
            self.last[name] = view.arena, view.tick

    def join(self, arena):
        self.arena = arena
        self.seen = {n: {} for n in NAMES}
        self.checked = 0
        for n in NAMES:
            self.send(n, 'drive 90 0 0 0')
        self.send(NAMES[0], f'gallery {arena}')
        self.wait(f'{arena} create', lambda: self.membership(arena, NAMES[:1]))
        self.send(NAMES[1], f'sidebar {arena}')
        self.wait(f'{arena} join', lambda: self.membership(arena, NAMES))
        self.a, self.b = (self.ids[n] for n in NAMES)

    def leave(self):
        for n in NAMES:
            self.send(n, 'arena 65535')
        self.wait('leave', lambda: self.membership(self.arena, []))

    def until(self, what, test, seconds=8):
        """Wait for a tick both clients and the server report alike and that passes."""
        end = monotonic()+seconds

        def shared():
            if not self.membership(self.arena, NAMES):
                return False
            for name, view in self.views.items():
                self.seen[name][view.tick] = (view.players, self.extra[name])
            for tick in sorted(self.seen[NAMES[0]].keys() & self.seen[NAMES[1]].keys()):
                if (self.arena, tick) not in self.frames:
                    continue
                server = self.frames[self.arena, tick][1]
                x, y = (self.seen[n].pop(tick) for n in NAMES)
                # Minutes and water depth ride above the death count on the wire.
                plain = {i: (*p[:3], p.deaths & 65535, *p[4:6]) for i, p in x[0].items()}
                require(server == plain, f'{what}: server differs at {tick}: {server} {plain}')
                require(x == y, f'{what}: clients differ at {tick}')
                self.checked += 1
                self.now = x
                # The dead come back by pressing fire. Let go again once alive.
                for n in NAMES:
                    dead = x[0][self.ids[n]].hp == 0
                    if dead != (n in self.pressing):
                        self.send(n, f'drive 90 0 {FIRE if dead else 0} 0')
                        self.pressing ^= {n}
                if test(x[0][self.a], x[0][self.b], x[1][self.a], x[1][self.b]):
                    return True
            return False
        while True:
            try:
                self.wait(f'{self.arena} {what}', shared)
                return self.now[0][self.a], self.now[0][self.b], self.now[1][self.a], self.now[1][self.b]
            except (TimeoutError, RuntimeError) as error:
                if not isinstance(error, TimeoutError) and str(error) != f'{self.arena} {what}':
                    raise
                if monotonic() > end:
                    p = self.now
                    raise RuntimeError(f'{what} never happened. Last: {p[0][self.a]} {p[1][self.a]} | {p[0][self.b]} {p[1][self.b]}') from None

    def drive(self, yaw=90, pitch=0, buttons=0, weapon=0, who=0):
        self.send(NAMES[who], f'drive {yaw} {pitch} {buttons} {weapon}')

    def aim(self, p, q):
        dx, dy, dz = q.x-p.x, q.y-p.y, q.z-p.z
        return math.degrees(math.atan2(dy, dx)), math.degrees(math.atan2(dz-10, math.hypot(dx, dy)))

    def walk(self, x, y, stop, what, seconds=8):
        """Steer to a point, correcting on every shared tick."""
        def step(p, q, u, v):
            if stop(p, q, u, v):
                return True
            if self.checked % 3 == 0:
                gone = math.hypot(x-p.x, y-p.y) < 12
                self.drive(math.degrees(math.atan2(y-p.y, x-p.x)), 0, 0 if gone else 513)  # walking, so it never skids into the next item
            return False
        return self.until(what, step, seconds)


class Weapons(Play):
    # A level hall of q3dm6. The wall behind the target catches what a blast throws.
    def spots(self):
        return {20: ((-24, -232, 24), (260, -232, 24))}

    def entities(self, arena):
        return [dict(classname='weapon_'+GUNS[w], origin=f'{(w-6)*8} -152 24') for w in GUNS if w != 2]+[
            dict(classname='item_health_large', origin=f'{i*2-35} -232 24') for i in range(12)]

    def play(self):
        self.join(20)
        everything = sum(1 << w for w in range(1, 10))
        self.until('spawn', lambda p, q, u, v: p.hp and q.hp)
        self.walk(-8, -152, lambda p, q, u, v: u['owned'] & everything == everything, 'collect every weapon')
        print('weapons: all nine carried', flush=True)
        self.drive(0)
        for w in (2, 3, 4, 5, 6, 7, 8, 9, 1):
            # Home is clear of the respawning guns and holds spare health.
            self.walk(-24, -232, lambda p, q, u, v: math.hypot(p.x+24, p.y+232) < 20, 'go home')
            self.drive(0, 0, 0, w)
            p, q, u, v = self.until(f'raise {w}', lambda p, q, u, v: p.weapon == w and q.hp > 0 and p.hp > 60, 12)
            if w == 1:
                p, q, u, v = self.walk(q.x, q.y, lambda p, q, u, v: q.hp == 0 or math.hypot(p.x-q.x, p.y-q.y) < 44, 'close in')
            yaw, pitch = self.aim(p, q)
            before = q.hp+v['armor']
            hits = u['owned'] >> 18 & 31
            self.drive(yaw, pitch, FIRE)

            def hurts(a, b, c, d):
                if self.checked % 4 == 0:
                    self.drive(*self.aim(a, b), FIRE)
                return b.hp+d['armor'] < before-3 or b.hp == 0
            p2, q2, u2, v2 = self.until(f'weapon {w} hurts', hurts)
            self.drive(yaw, pitch)
            require(w == 1 or p2.ammo < p.ammo, f'weapon {w} used no ammunition')
            print(f'weapon {w}: target {before} -> {q2.hp+v2["armor"]}, ammo {p.ammo} -> {p2.ammo}', flush=True)
        self.drive(0)
        self.until('both alive', lambda p, q, u, v: p.hp > 0 and q.hp > 0 and p.weapon > 1 or self.drive(0, 0, 0, 2), 12)
        kills = self.now[0][self.a].kills

        def hunt(p, q, u, v):
            if self.checked % 4 == 0 and q.hp:
                self.drive(*self.aim(p, q), FIRE)
            return q.hp == 0 and p.kills > kills
        p, q, u, v = self.until('last kill', hunt, 24)
        require(v['owned'] & 0xffff == self.a and v['owned'] >> 32 & 255 in (p.weapon, p.weapon+16), f'obituary {v}')
        self.drive(0)
        self.until('respawn', lambda p, q, u, v: q.hp > 100 and q.deaths & 0xffff)
        print(f'kill, obituary and respawn agree, {self.checked} ticks compared', flush=True)


class Items(Play):
    def entities(self, arena):
        # Power-ups first appear 30 to 60 s in, at random: of eight, one is early.
        rows = [dict(classname=n, origin=f'{x} {y} 352') for (n, code), (x, y) in zip(ITEMS, CELLS)
                for _ in range(8 if code in FLAG else 1)]
        # Something to heal from: the first step onto the grid hurts, four or five
        # times by where the pulse falls. Neither may kill.
        return rows+[dict(classname='trigger_hurt', dmg='16', mins='150 -905 328', maxs='420 -895 340')]

    def play(self):
        start = monotonic()
        self.join(13)
        p, q, u, v = self.until('spawn', lambda p, q, u, v: p.hp and q.hp)
        got, seen = [], set()
        for (name, code), (x, y) in zip(ITEMS, CELLS):
            slow = code in FLAG
            hp, armor = p.hp, u['armor']
            def taken(a, b, c, d):
                # A runner overshoots corners, so an item may already be in hand.
                seen.add(c['role'] & 63)
                return code in seen or (code in (18, 19, 20, 21) and a.hp > hp+4)
            p, q, u, v = self.walk(x, y, taken, name,
                                   max(8, 48-(monotonic()-start)) if slow else 8)
            if code in GUNS:
                require(u['owned'] >> code & 1, name)
            if slow:
                p, q, u, v = self.until(name+' takes hold', lambda a, b, c, d: c['flags'] & FLAG[code])
            if code == 31:
                require(u['owned'] & 1, 'teleporter not carried')
                here = p.x, p.y
                self.drive(90, 0, 1024)
                p, q, u, v = self.until('personal teleporter', lambda a, b, c, d: not c['owned'] & 1 and math.hypot(a.x-here[0], a.y-here[1]) > 100)
                self.drive(90)
            if code == 32:
                require(u['flags'] & 16384, 'medkit not carried')
                self.drive(90, 0, 1024)
                p, q, u, v = self.until('medkit', lambda a, b, c, d: not c['flags'] & 16384 and a.hp >= 124)
                self.drive(90)
            got.append(name)
            print(f'{name}: health {hp}->{p.hp} armor {armor}->{u["armor"]}', flush=True)
        print(f'{len(got)} items collected, {self.checked} ticks compared', flush=True)


class World(Play):
    def spots(self):
        return {20: ((-1490, 320, 40), (-1454, 320, 40)), 8: ((-358, -1378, -120), (-358, -1378, -60)),
                22: ((600, 1000, -300), (700, 1100, -300)), 9: ((100, -400, -100), (300, -400, -100)),
                13: ((3000, -1400, 300), (3000, -1300, 300))}

    def play(self):
        self.join(20)
        low = self.until('on the pad', lambda p, q, u, v: p.hp and q.hp)
        high = [0]

        def fly(p, q, u, v):
            high[0] = max(high[0], p.z)
            return high[0] > low[0].z+150 and u['flags'] & 1
        self.until('jump pad throws and lands', fly)
        print(f'jump pad: rose {high[0]-low[0].z:.0f}', flush=True)
        self.leave()
        self.join(8)
        self.until('teleporter', lambda p, q, u, v: p.hp and math.hypot(p.x+358, p.y+1378) > 300)
        print('teleporter: moved', flush=True)
        self.leave()
        self.join(22)
        p, q, u, v = self.until('under water', lambda p, q, u, v: p.deaths >> 30 == 3)
        self.drive(90, 60, 1)
        top = self.until('swims up', lambda a, b, c, d: a.z > p.z+100)[0]
        print(f'water: swam from {p.z:.0f} to {top.z:.0f}', flush=True)
        self.drive(90)
        p = self.until('drowning', lambda a, b, c, d: a.hp < 90 or b.hp < 90, 20)
        print('water: drowning hurts', flush=True)
        self.leave()
        self.join(9)
        p, q, u, v = self.until('lava', lambda p, q, u, v: p.hp == 0)
        require(u['owned'] >> 32 & 255 == 43 and u['owned'] & 0xffff == 0, f'lava obituary {u}')
        print('lava: killed, named', flush=True)
        self.leave()
        self.join(13)
        p, q, u, v = self.until('the void', lambda p, q, u, v: p.hp == 0, 12)
        require(u['owned'] >> 32 & 255 == 44, f'void obituary {u}')
        self.until('respawn after the void', lambda p, q, u, v: p.hp > 100)
        print(f'void: killed, named, respawned, {self.checked} ticks compared', flush=True)


class Walls(Play):
    """Walls that only players meet: every weapon has to reach through them."""
    PAIRS = {5: ((734, 1586, 24), (558, 1837, 28)), 21: ((1242, -919, -424), (1015, -779, -424))}

    def spots(self):
        return self.PAIRS

    def entities(self, arena):
        x, y, z = self.PAIRS[arena][0]
        return [dict(classname='weapon_'+GUNS[w], origin=f'{x} {y} {z}') for w in GUNS if w != 2]

    @staticmethod
    def lob(p, q):
        """The pitch that drops a grenade on somebody: it leaves a fifth steeper, at 700."""
        d, rise = math.hypot(q.x-p.x, q.y-p.y), q.z-p.z-26

        def miss(degrees):
            x, z = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))+.2
            t = d*math.hypot(x, z)/(700*x)
            return abs(700*z/math.hypot(x, z)*t-400*t*t-rise)
        return min(range(-60, 40), key=miss)

    def play(self):
        for arena, (_, (gx, gy, _)) in self.PAIRS.items():
            self.join(arena)
            self.shoot(gx, gy)
            self.leave()

    def shoot(self, gx, gy):
        def home(q):
            return q.hp > 0 and math.hypot(q.x-gx, q.y-gy) < 40
        all_guns = sum(1 << w for w in range(2, 10))
        self.until('armed', lambda p, q, u, v: home(q) and u['owned'] & all_guns == all_guns)
        for w in (2, 6, 8, 3, 4, 7, 5, 9):
            def ready(p, q, u, v):
                if home(q):
                    self.drive(who=1)
                elif self.checked % 3 == 0 and q.hp:
                    self.drive(math.degrees(math.atan2(gy-q.y, gx-q.x)), 0, 513, 0, 1)
                return home(q) and p.hp > 0 and p.weapon == w
            self.drive(0, 0, 0, w)
            _, q, _, v = self.until(f'weapon {w} ready', ready, 10)
            before, deaths = q.hp+v['armor'], q.deaths & 65535

            def hurts(a, b, c, d):
                if self.checked % 3 == 0:
                    yaw, pitch = self.aim(a, b)
                    self.drive(yaw, self.lob(a, b) if w == 4 else pitch, FIRE)
                return b.hp+d['armor'] < before-4 or b.deaths & 65535 > deaths
            q = self.until(f'weapon {w} reaches through the wall', hurts, 5)[1]
            self.drive()
            print(f'{self.arena} weapon {w}: {before} -> {q.hp}', flush=True)


def everything():
    began = monotonic()
    parts = {k: sp.Popen([sys.executable, __file__, k], stdout=sp.PIPE, stderr=sp.STDOUT, text=True) for k in PARTS}
    failed = []
    for name, part in parts.items():
        lines = part.communicate()[0].strip().splitlines()
        if part.returncode:
            failed.append(name)
            print(f'{name} failed', *lines[-24:], sep='\n')
    print(f'{"FAIL "+" ".join(failed) if failed else "PASS"} Quake III {monotonic()-began:.1f}s')
    return bool(failed)


PARTS = dict(weapons=Weapons, items=Items, world=World, walls=Walls)
if __name__ == '__main__':
    if len(sys.argv) == 1:
        sys.exit(everything())
    kind = PARTS[sys.argv[1]]
    fun['fixtures'].__globals__['SPAWNS'] = {m: ('0 0 0', '0 0 0') for m in kind.spots(kind)}
    with tempfile.TemporaryDirectory() as directory:
        began = monotonic()
        trial = kind()
        trial.run(Path(directory))
        print(f'{trial.missed} of {trial.heard} updates missed', flush=True)
        print(f'PASS {sys.argv[1]} {monotonic()-began:.1f}s')
