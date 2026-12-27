#!/usr/bin/env python3
"""Enemy Territory with two hidden clients on an isolated server: five classes, every weapon and
tool, prone, lean, sprint, ladder, water, falling, mounted gun, death and return. Every frame must
be the same on the server and on both clients.

    python3 scripts/test-et.py            all scenarios, four groups at a time
    python3 scripts/test-et.py medic      one of them, with every step (join several with +)
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import math
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import monotonic, sleep

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location('cs', HERE/'test-cs.py')
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
tf, H, G = cs.tf, cs.H, cs.G
FORWARD, BACK, LEFT, RIGHT, JUMP, CROUCH, FIRE, ALT, RELOAD, SPRINT, PRONE = (1 << n for n in range(11))
LEAN_LEFT, LEAN_RIGHT, USE, BINOCULARS = 2048, 4096, 8192, 16384
ALLIED, AXIS = 512, 517  # character ids, plus the class: soldier 1, medic, engineer, field ops, covert
NAMES = {1: 'knife', 2: 'Luger', 3: 'MP40', 4: 'Thompson', 5: 'panzerfaust', 6: 'MG42', 7: 'flamethrower', 8: 'mortar', 9: 'grenade', 10: 'K43',
         11: 'FG42', 12: 'Sten', 13: 'Garand', 14: 'Colt', 15: 'Kar98', 16: 'carbine', 17: 'dynamite', 18: 'mine', 19: 'satchel', 20: 'syringe',
         21: 'health pack', 22: 'ammo pack', 23: 'air strike marker', 24: 'rifle grenade', 26: 'pliers', 28: 'smoke grenade'}


class ET(cs.CS):
    def play(s):
        s.fails = 0
        for n, name in enumerate(sys.argv[1].split('+')):
            if n:  # An empty match starts over, with everyone new.
                for who in (H, G):
                    s.drive(who, 0); s.send(who, f'arena {tf.LOBBY}')
                s.wait('leaves', lambda: s.membership(tf.LOBBY, []))
                s.now.clear(); s.seen.clear(); sleep(.5)
            print(name, flush=True); getattr(s, name)()
        s.pause(.3)

    def stamina(s, who): return (s.me(who)['owned'] >> 32 & 511)*4
    def charge(s, who): return s.me(who)['owned'] >> 41 & 255
    def heat(s, who): return s.me(who)['owned'] >> 49 & 127
    def reserve(s, who): return s.me(who)['owned'] >> 56
    def shots(s, *kinds): return [a for a in s.now['server'].shots if a[0] in kinds]
    def items(s, kind): return [a for a in s.now['server'].items if a[0] == kind and math.dist(a[1:3], s.at(H)[:2]) < 200]

    def begin(s, arena, host, guest=ALLIED+1, gun=0):
        # A gun is handed over only in the first four seconds, so it is asked for with the first command.
        s.drive(H, 0, 0, 0, gun)
        s.send(H, f'character {host}'); s.send(G, f'character {guest}'); s.enter(arena)
        a, b = s.at(H), s.at(G)
        s.yaw = math.degrees(math.atan2(b[1]-a[1], b[0]-a[0])); s.level = math.degrees(math.atan2(b[2]-a[2]-24, math.dist(a[:2], b[:2])))
        s.look()

    def look(s, pitch=0, buttons=0, weapon=0): s.drive(H, s.yaw, pitch, buttons, weapon)

    def tap(s, pitch, button):
        # An app that stalls for an eighth of a second skips that time, and a shorter press with it.
        s.look(pitch, button); s.pause(.25); s.look(pitch)

    def until(s, label, ready, limit=4):
        # A player's time is their app's own, and slower than the clock on a busy machine.
        return super().until(label, ready, limit*2 if limit >= 2 else limit)

    def take(s, w):
        s.look(0, 0, w); s.until(f'takes the {NAMES[w]}', lambda: s.me(H)['weapon'] == w, 4); s.look(); s.pause(.7)

    def spend(s, w, pitch=0, extra=0):
        """Press until a round is gone, then let go."""
        had = s.me(H)['ammo']; s.look(pitch, FIRE | extra)
        s.until(f'fires the {NAMES[w]}', lambda: s.me(H)['weapon'] != w or s.me(H)['ammo'] < had, 4); s.look(pitch, extra)

    def said(s, code): return any(a[2] == code for a in s.shots(97))  # wire.ET_SAY_*

    def tend(s, w, label, code, limit):
        """Creep up to a charge and turn the pliers on it until the server says so."""
        s.take(26)
        def off():
            (x, y, z), a = s.shots(w)[0][2:5], s.at(H)
            return x-a[0], y-a[1], z+6-a[2]-40
        def face(extra=0):
            x, y, z = off(); s.yaw = math.degrees(math.atan2(y, x)); s.look(math.degrees(math.atan2(z, math.hypot(x, y))), CROUCH | extra)
        def near():
            close = math.hypot(*off()[:2]) < 40; face(0 if close else FORWARD); return close
        s.until('gets to it', near, 5); s.pause(.3); face(); s.pause(.1); face(FIRE); s.until(label, lambda: s.said(code), limit); s.look()

    def reloads(s, w):
        had = s.me(H)['ammo']; s.look(0, RELOAD)
        s.until(f'reloads the {NAMES[w]}', lambda: s.me(H)['flags'] & 2048); s.look()
        s.until('has a full clip', lambda: s.me(H)['ammo'] > had and not s.me(H)['flags'] & 2048, 5)

    def revived(s, who=G): s.until('is back', lambda: s.me(who)['health'] >= 100, 12)

    def gun(s, w, scope=False, again=True):
        s.take(w); s.spend(w, 60)
        if scope:
            s.look(60, ALT); s.until('looks through the scope', lambda: s.me(H)['flags'] & 4096); s.pause(.6); s.spend(w, 60, ALT); s.look(); s.pause(.6)
        if again: s.reloads(w)

    def soldier(s):
        s.begin(514, AXIS+1)
        s.gun(3); s.gun(2); s.take(1); s.look(-10, FIRE | FORWARD)
        s.until('the knife cuts', lambda: s.me(G)['health'] < 100, 5); s.look()
        s.take(9); s.look(70, FIRE); s.until('the fuse burns in the hand', lambda: s.heat(H) > 0, 2); s.pause(1); s.look(70)
        s.until('the grenade flies', lambda: s.shots(9)); s.until('and bursts', lambda: not s.shots(9), 6)
        s.take(3); s.look(s.level, FIRE); s.until('kills', lambda: s.me(G)['health'] == 0, 8); s.look(); s.revived()

    def heavy(s):
        s.begin(514, AXIS+1, gun=6); s.take(6); s.look(60, FIRE)
        s.until('the MG42 overheats', lambda: s.heat(H) >= 126, 6); had = s.me(H)['ammo']; s.pause(1)
        s.until('and must rest', lambda: s.me(H)['ammo'] >= had-1, .2); s.look()
        s.look(0, PRONE); s.until('lies down', lambda: s.me(H)['armor'] & 1, 3); s.pause(1)
        s.look(0, ALT | PRONE); s.until('plants it', lambda: s.me(H)['flags'] & 4096, 3); s.pause(1.4); s.spend(6, 0, ALT | PRONE); s.look(); s.until('gets up', lambda: not s.me(H)['armor'] & 1, 3); s.pause(1)
        s.look(s.level, FIRE); s.until('kills', lambda: s.me(G)['health'] == 0, 9); s.look(); s.revived()

    def fire(s):
        s.begin(514, AXIS+1, gun=7); s.take(7); s.look(0, FIRE)
        s.until('the flame burns', lambda: s.me(G)['health'] < 100 and s.me(G)['flags'] & 128, 4)
        s.until('to death', lambda: s.me(G)['health'] == 0, 6); s.look(); s.revived()

    def rockets(s):
        s.begin(514, AXIS+1, gun=5); s.take(5); s.look(60, FIRE); s.pause(.3); s.look(60)
        s.until('the panzerfaust launches', lambda: s.shots(5), 3); s.until('the bar is empty', lambda: s.charge(H) < 16, 2)

    def mortar(s):
        s.begin(514, AXIS+1, gun=8); s.take(8); s.look(45, ALT); s.pause(2); s.look(45, ALT | FIRE); s.pause(.3); s.look(45, ALT)
        s.until('the mortar launches', lambda: s.shots(8), 3); s.until('the shell lands', lambda: not s.shots(8), 8)

    def medic(s):
        s.begin(514, AXIS+2); s.until('has more health', lambda: s.me(H)['health'] >= 110, 5)
        s.gun(3, again=False); s.look(s.level, FIRE); s.until('wounds', lambda: s.me(G)['health'] < 100, 4); s.look()
        hurt = s.me(G)['health']; s.pause(.3); s.take(21); had = s.charge(H); s.tap(0, FIRE)
        s.until('throws a health pack', lambda: s.items(64)); print('     pack', s.items(64), 'from', s.at(H), 'to', s.at(G)); s.until('it costs charge', lambda: s.charge(H) < had, 1)
        s.drive(G, s.yaw+180, 0, FORWARD); s.until(f'the wounded take it at {hurt}', lambda: s.me(G)['health'] > hurt, 6); s.drive(G, s.yaw+180)
        s.take(20); s.look(0, FIRE); s.pause(1); s.look()
        s.until('the bar is full', lambda: s.charge(H) == 255, 14); s.look(0, ALT); s.until('adrenaline', lambda: s.me(H)['flags'] & 16384, 3); s.look()

    def engineer(s):
        s.begin(514, AXIS+3, gun=15); s.take(15); s.take(17); s.look(-30, FIRE); s.until('sets dynamite', lambda: s.shots(17), 3); s.look(-30); s.pause(1)
        s.until('the bar is empty', lambda: s.charge(H) < 24, 2); s.tend(17, 'arms it', 3, 3); lit = monotonic(); s.yaw += 180; s.look(0, FORWARD); s.pause(1.5); s.gun(15); s.until('the bar is half full', lambda: s.charge(H) >= 130, 20)
        s.tap(20, ALT); s.until('fits the rifle grenade', lambda: s.me(H)['weapon'] == 24, 4); s.pause(2.5); s.look(20, FIRE); s.pause(.3); s.look(20)
        s.until('fires it', lambda: s.shots(24), 3); s.until('it bursts', lambda: not s.shots(24), 6)
        s.until('the dynamite goes off', lambda: not s.shots(17), 34); wait = monotonic()-lit; s.until(f'after 30 seconds ({wait:.1f})', lambda: 29 < wait < 32, .1)

    def mines(s):
        s.begin(515, AXIS+3); s.take(18); s.look(-30, FIRE)
        s.until('lays a mine', lambda: s.shots(18), 3); s.look(-30); s.pause(1.5); s.tend(18, 'buries it', 6, 3); ahead = s.yaw
        s.yaw += 180; s.look(0, FORWARD | SPRINT); s.pause(1.6); s.look(); s.yaw = ahead; s.pause(1); health = s.me(G)['health']
        s.drive(G, s.yaw+180, 0, FORWARD); s.until('it goes off behind the enemy', lambda: s.me(G)['health'] < health, 8); s.drive(G, 0)
        s.until('both are back', lambda: s.me(G)['health'] >= 100 and s.me(H)['health'] >= 100, 12); s.pause(1)

    def fieldops(s):
        s.begin(514, AXIS+4); s.gun(3); s.take(22); s.tap(0, FIRE); s.until('throws an ammo pack', lambda: s.items(69))
        s.drive(G, s.yaw+180, 0, FIRE); s.pause(1); s.drive(G, s.yaw+180, 0, FORWARD); s.until('someone takes it', lambda: not s.items(69), 6); s.drive(G, s.yaw+180)

    def airstrike(s):
        s.begin(512, AXIS+4); s.yaw = 180 if s.at(H)[1] < -400 else 270; s.take(23); s.tap(0, FIRE)
        s.until('the marker flies', lambda: s.shots(23), 3); s.until('the aircraft is heard', lambda: s.shots(96), 6); s.until('bombs fall', lambda: s.shots(26), 3); s.until('and stop', lambda: not s.shots(26, 23), 4)

    def artillery(s):
        s.begin(512, AXIS+4); s.yaw = 180 if s.at(H)[1] < -400 else 270; s.pause(.5); s.look(-12, BINOCULARS)
        s.until('looks through binoculars', lambda: s.me(H)['flags'] & 8); s.look(-12, BINOCULARS | FIRE); s.until('calls the guns', lambda: s.said(15), 2); s.look()
        s.until('the first shell comes', lambda: s.shots(27), 7); s.until('and lands', lambda: not s.shots(27), 2)

    def covert(s):
        s.begin(514, AXIS+5, gun=10); s.gun(10, True); s.look(0, 0, 19); s.until('takes the satchel', lambda: s.me(H)['weapon'] == 19, 4); s.look(); s.pause(.7)
        s.tap(-20, FIRE); s.until('lays it', lambda: s.shots(19), 3); s.pause(2)
        s.look(0, ALT); s.until('sets it off', lambda: not s.shots(19), 3); s.look()
        s.until('it hurts whoever is near', lambda: s.me(H)['health'] < 100 or s.me(G)['health'] < 100, 1); s.pause(3)

    def smoke(s):
        s.begin(514, ALLIED+5, AXIS+1, gun=12); s.gun(12); s.take(28); s.until('the bar is full', lambda: s.charge(H) == 255, 32)
        s.look(20, FIRE); s.pause(.2); s.look(20); s.until('the smoke grenade flies', lambda: any(a[1] for a in s.shots(28)), 3); s.until('the smoke stands', lambda: any(not a[1] for a in s.shots(28)), 6)

    def rifles(s):
        s.begin(514, ALLIED+5, AXIS+1, gun=13); s.gun(13, True, False); s.gun(14); s.send(H, f'character {ALLIED+3}'); s.take(9); s.look(-80, FIRE)
        s.until('dies by a grenade in the hand', lambda: s.me(H)['health'] == 0, 9); s.look(0, 0, 16)
        s.until('returns as an engineer', lambda: s.me(H)['health'] and s.me(H)['owned'] >> 18 & 1, 9); s.gun(16, again=False)

    def aimed(s):
        """Shoot whoever is ahead until they fall."""
        def falls():
            a, b = s.at(H), s.at(G)
            s.yaw = math.degrees(math.atan2(b[1]-a[1], b[0]-a[0])); s.look(math.degrees(math.atan2(b[2]-a[2]-24, math.dist(a[:2], b[:2]))), FIRE)
            return s.me(G)['health'] == 0
        s.until('the enemy falls', falls, 8); s.look()

    def uniform(s):
        """From a soldier killed on his way: he comes back where he set out, away from his own body."""
        s.begin(514, ALLIED+5, AXIS+1, gun=12); s.pause(3.2)
        s.drive(G, s.yaw+180, 0, FORWARD); s.pause(.8); s.drive(G, s.yaw+180); s.aimed(); x, y, z = s.at(G)
        def near(extra=0):
            a = s.at(H); far = math.dist(a[:2], (x, y)); s.yaw = math.degrees(math.atan2(y-a[1], x-a[0]))
            s.look(math.degrees(math.atan2(z+6-a[2]-60, max(far, 1))), extra or (FORWARD if far > 50 else 0)); return far <= 50
        s.until('gets to the body', near, 6); s.pause(.2); near(USE); s.until('wears his uniform', lambda: s.me(H)['skin'] >> 4 == 6, 4); s.look()

    def fg42(s):
        s.begin(514, AXIS+5, gun=11); s.gun(11, True)

    def thompson(s):
        s.begin(514, ALLIED+1, AXIS+1, gun=4); s.gun(4); had = s.reserve(H); s.look(60, FIRE); s.until('empties the clip', lambda: s.me(H)['ammo'] == 0, 8); s.look()
        s.until('loads by itself', lambda: s.me(H)['ammo'] == 30, 5); s.until('from the reserve', lambda: s.reserve(H) < had, .2)

    def moves(s):
        s.begin(514, ALLIED+1); speed = lambda: math.hypot(*s.me(H)['v'][:2]); s.yaw += 180
        s.look(0, LEAN_LEFT); s.until('leans left', lambda: s.me(H)['armor'] & 32768 and s.me(H)['armor'] >> 8 & 127 > 80); s.look(); s.pause(.4)
        s.look(0, LEAN_RIGHT); s.until('leans right', lambda: not s.me(H)['armor'] & 32768 and s.me(H)['armor'] >> 8 & 127 > 80); s.look(); s.pause(.4)
        s.look(0, PRONE); s.until('lies down', lambda: s.me(H)['armor'] & 1); s.pause(.8); s.look(0, PRONE | FORWARD); s.pause(.5)
        s.until(f'crawls at {speed():.0f}', lambda: 50 < speed() < 75, 1); s.look(); s.until('gets up', lambda: not s.me(H)['armor'] & 1); s.pause(.8)
        s.look(0, CROUCH | BACK); s.until('crouches', lambda: s.me(H)['flags'] & 2); s.until('at 80', lambda: abs(speed()-80) < 4, 1); s.look(); s.pause(.3)
        s.look(0, SPRINT | FORWARD); s.until('sprints', lambda: speed() > 300, 2); s.until('and tires', lambda: s.stamina(H) < 1000, 2); s.look(0, SPRINT | BACK); s.pause(.7); s.look()
        s.until('rests', lambda: s.stamina(H) >= 1020, 12); s.look(0, JUMP); s.until('jumps', lambda: s.me(H)['v'][2] > 150, 2); s.look(); s.until('pays for it', lambda: s.stamina(H) < 1000, 1)

    def fall(s):
        s.begin(514, ALLIED+1); s.yaw = 0; z = s.at(H)[2]; s.pause(3)  # Nothing hurts a new arrival for three seconds.
        s.look(0, FORWARD); s.until('steps off', lambda: s.at(H)[2] < z-100, 6)
        s.until('is hurt by the fall', lambda: s.me(H)['health'] < 100, 5); print('     health', s.me(H)['health'], 'after', z-s.at(H)[2])
        s.look(); s.revived(H) if not s.me(H)['health'] else s.pause(.5)

    def ladder(s):
        s.begin(512, ALLIED+1); z = s.at(H)[2]; s.yaw = -45 if s.at(H)[0] > 3200 else -135; s.look(-24, FORWARD)  # Slowly, or a late order finds him over the top.
        s.until('climbs', lambda: s.at(H)[2] > z+40, 6); print('     from', z, 'to', s.at(H)[2]); s.look(-60, FORWARD); s.until('comes down', lambda: s.at(H)[2] < z+30, 6)

    def mount(s):
        s.begin(512, ALLIED+1); s.yaw = 0; s.look(0); s.pause(.3); s.look(0, USE); s.until('mans the MG42', lambda: s.me(H)['weapon'] == 25); s.look(0)
        s.look(0, FIRE); s.until('fires it', lambda: s.me(H)['ammo'] < 990, 3); s.until('it overheats', lambda: s.heat(H) >= 126, 6); s.look(0); s.pause(.3)
        s.look(0, USE); s.until('lets go', lambda: s.me(H)['weapon'] == 4); s.look()

    def water(s):
        s.begin(512, ALLIED+1); s.yaw = 0; a = s.at(H); s.look(0, FORWARD); s.until('moves in water', lambda: math.dist(a, s.at(H)) > 60); b = s.at(H); s.look(-20)
        s.until('runs out of air', lambda: s.me(H)['health'] < 100, 20); s.look(60, FORWARD); s.until('swims up', lambda: s.at(H)[2] > b[2]+20, 4)


FIELD = {514: ('3048 -1000 -432', '3048 -936 -432')}
FAR = {514: ('3048 -1000 -432', '3048 -680 -432')}
NEAR = {514: ('3048 -1000 -432', '3048 -872 -432')}
MAPS = dict(mines={515: ('7708 3416 -464', '7708 3672 -464')}, artillery={512: ('4372 -304 153', '4412 -600 153')}, moves=FAR, medic=NEAR, fieldops=NEAR, airstrike={512: ('4372 -304 153', '4412 -600 153')},
            fall={514: ('3028 -1116 -32', '3048 -168 -223')}, ladder={512: ('3883 -3035 940', '2517 -3035 940')},
            mount={512: ('943 -2216 800', '1097 -2672 1056')}, water={512: ('-5600 600 24', '-5600 1000 24')})
# Together where nobody needs another spot on the same map, longest first.
GROUPS = ['engineer', 'covert+thompson+fg42+smoke', 'soldier+rifles+airstrike', 'medic+fieldops+water', 'mines+mount+fire', 'moves', 'heavy+rockets+artillery+uniform+mortar', 'ladder+fall']


def one(name):
    run = sp.run([sys.executable, __file__, name], capture_output=True, text=True)
    lines = run.stdout.splitlines()
    print(f"{'ok  ' if run.returncode == 0 else 'FAIL'} {name}: {(run.stderr.strip().splitlines() or lines)[-1][:300]}", flush=True)
    for line in lines:
        if line.startswith('FAIL'):
            print('     '+line)
    return run.returncode


if __name__ == '__main__':
    start = monotonic()
    if len(sys.argv) < 2:
        with tempfile.TemporaryDirectory(dir=tf.ROOT) as folder:
            os.environ['UPLINK_TEST_PACK'] = str(tf.seed(folder))
            with ThreadPoolExecutor(4) as pool:
                bad = sum(map(bool, pool.map(one, GROUPS)))
        print(f"{'PASS' if not bad else 'FAIL'} Enemy Territory {monotonic()-start:.1f}s")
        sys.exit(bool(bad))
    tf.SPAWNS.clear()
    for name in sys.argv[1].split('+'):
        for arena, spots in MAPS.get(name, FIELD).items():
            if tf.SPAWNS.setdefault(arena, spots) != spots:
                sys.exit(f'{name} needs other starting spots on map {arena}: put it in another group')
    with tempfile.TemporaryDirectory() as folder:
        trial = ET()
        trial.run(Path(folder))
    print(f'{trial.agreed} frames alike, {trial.fails} steps failed, {monotonic()-start:.1f}s')
    sys.exit(bool(trial.fails or trial.bad or not trial.agreed))
