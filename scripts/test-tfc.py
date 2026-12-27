#!/usr/bin/env python3
"""Team Fortress Classic with two hidden clients on an isolated server: every class with every gun
and grenade, each row of the command menu, and the lines of text they earn. Every frame must be the
same on the server and on both clients.

    python3 scripts/test-tfc.py             all nine classes, four at a time
    python3 scripts/test-tfc.py engineer    one of them, with every step
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import monotonic

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('cs', HERE/'test-cs.py')
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)
tf, H, G = cs.tf, cs.H, cs.G

FORT = 768
CLASSES = 'scout sniper soldier demoman medic hwguy pyro spy engineer'.split()
GUNS = dict(scout=[1, 2, 4], sniper=[1, 11, 4], soldier=[1, 2, 3, 6], demoman=[1, 2, 7, 8], medic=[2, 3, 5],
            hwguy=[1, 2, 3, 9], pyro=[1, 2, 13], spy=[15, 3, 4], engineer=[16, 3])
SECOND = dict(scout=20, soldier=26, demoman=21, medic=20, hwguy=21, pyro=22, spy=25, engineer=23)
STAYS = (22, 24, 25, 26)
MOST = 1 << 58
SCENARIOS = ['engineer', 'demoman', 'spy', 'soldier', 'hwguy', 'pyro', 'medic', 'sniper', 'scout']  # Longest first.


class Fortress(cs.CS):
    def __init__(s):
        super().__init__()
        s.words = set()

    def prepare(s, games, client_games):
        # A pack at the host's feet that never runs out, for the metal an engineer needs.
        path = games/f'{FORT}/entities.json'
        rows = json.loads(path.read_text())
        rows.append(dict(classname='info_tfgoal', origin='-1536 -1280 -196', ammo_cells='200', g_a='1', g_e='1',
                         mdl='models/backpack.mdl', wait='1'))
        path.write_text(json.dumps(rows))

    def sample(s, name, line):
        super().sample(name, line)
        if name == 'server' and 'server' in s.now:
            s.words |= {(a[1], int(a[2])) for a in s.now['server'].shots if a[0] == 36}

    def shot(s, weapon, owner=None):
        owner = s.ids[H] if owner is None else owner
        return any(a[0] == weapon and a[1] == owner for a in s.now['server'].shots)

    def skin(s):
        v = s.views[H].players.get(s.ids[H])
        return v.skin if v else 0

    def says(s, code, who=H, limit=2):
        me = s.ids[who]
        s.until(f'says {code} to {who}', lambda: (me, code) in s.words or (65535, code) in s.words, limit)

    def tap(s, yaw, what, there):
        """Walk in steps short enough to stop on a spot."""
        for _ in range(32):
            if there():
                break
            s.drive(H, yaw, 0, 1)
            s.pause(.03)
            s.drive(H, yaw)
            s.pause(.2)
        s.until(what, there, .2)

    def order(s, choice, yaw=180.0):
        s.words.clear()
        s.drive(H, yaw, 0, 0, choice)

    def fresh(s, wanted=100):
        s.until('alive', lambda: s.me(H)['health'] >= min(wanted, 1), 8)

    def play(s):
        s.fails = 0
        name = sys.argv[1]
        role = CLASSES.index(name)+1
        s.send(H, f'character {FORT+role}')
        s.send(G, f'character {FORT+3}')
        s.enter(FORT)
        # The class's own tricks first: a grenade may move everyone.
        if hasattr(s, name):
            getattr(s, name)()
        s.guns(name)
        s.grenades(name)
        s.fresh()
        s.drive(H, 180, 0, 0, 57)
        s.until('calls for a medic', lambda: s.me(H)['flags'] & 8, 3)
        s.pause(.3)

    def guns(s, name):
        for w in GUNS[name]:
            s.drive(H, 180, 0, 0, w)
            s.until(f'draws {w}', lambda: s.me(H)['weapon'] == w, 3)
            before = s.me(H)['ammo']
            s.pause(.12)
            s.drive(H, 90, 20, 64)
            s.until(f'fires {w}', lambda: s.me(H)['ammo'] < before or s.me(H)['flags'] & 4, 3)
            s.drive(H, 90)
            s.pause(.15)

    def grenades(s, name):
        for button, want in ((1024, 24 if name == 'scout' else 19), (2048, SECOND.get(name))):
            if want is None:
                continue
            s.pause(.6)
            s.fresh()
            s.words.clear()
            s.drive(H, 90, 30, button)
            s.until('pulls the pin', lambda: s.me(H)['owned'] >> 40 & 511, 3)
            s.drive(H, 90, 30)
            s.until(f'throws {want}', lambda: any(a[0] == want for a in s.now['server'].shots), 6)
            if want == 24:
                s.says(59)
            if want not in STAYS:
                s.until(f'{want} goes off', lambda: not s.shot(want), 6)

    def sniper(s):
        s.drive(H, 180, 0, 0, 10)
        s.until('draws the rifle', lambda: s.me(H)['weapon'] == 10, 3)
        s.pause(.6)
        s.words.clear()
        hp = s.me(G)['health'], s.me(G)['armor']
        s.drive(H, 180, 0, 64)
        s.until('charges', lambda: s.me(H)['flags'] & 8192, 2)
        s.pause(.6)
        s.drive(H, 180)
        s.until(f'hits {hp}', lambda: (s.me(G)['health'], s.me(G)['armor']) != hp, 2)
        s.says(56)
        s.pause(2)
        s.drive(H, 180, 0, 64)
        s.pause(.4)
        s.words.clear()
        s.drive(H, 180, 0, 64 | 16)
        s.pause(.15)
        s.drive(H, 180)
        s.says(65)

    def demoman(s):
        s.pause(.4)
        s.fresh()
        s.order(32)
        s.says(34)
        s.until('sets', lambda: s.me(H)['owned'] & MOST, 1)
        s.order(35)
        s.says(40)
        s.order(32)
        s.until('detpack stands', lambda: s.shot(27), 5)
        for code in (35, 36, 41):
            s.says(code, limit=7)

    def medic(s):
        s.words.clear()
        s.drive(H, 180, 0, 0, 18)
        s.until('draws the kit', lambda: s.me(H)['weapon'] == 18, 3)
        s.drive(H, 180, 0, 65)
        s.until('infects', lambda: s.me(G)['flags'] & 32768, 5)
        s.drive(H, 180)

    def pyro(s):
        s.words.clear()
        s.drive(H, 180, 0, 0, 12)
        s.until('draws the thrower', lambda: s.me(H)['weapon'] == 12, 3)
        s.drive(H, 180, 0, 65)
        s.says(55, G, 5)
        s.drive(H, 180)

    def spy(s):
        s.pause(1)
        s.words.clear()
        s.drive(H, 180, 0, 0, 14)
        s.until('draws the darts', lambda: s.me(H)['weapon'] == 14, 3)
        s.pause(.5)
        s.drive(H, 180, 0, 64)
        s.says(53, G, 3)
        s.drive(H, 180)
        s.pause(.4)
        s.order(43)
        s.says(43)
        s.until('no disguise yet', lambda: s.skin() != 3, .2)
        s.says(44, limit=5)
        s.until('looks like a soldier', lambda: s.skin() == 3, 1)
        s.drive(H, 180, 0, 0, 54)
        s.until('plays dead', lambda: s.skin() == 11, 3)
        s.drive(H, 180, 0, 0, 56)
        s.until('gets up', lambda: s.skin() != 11, 3)
        s.pause(1)
        s.words.clear()
        s.drive(H, 90, 0, 64)
        s.says(45)
        s.drive(H, 90)

    def engineer(s):
        def build(what, order, first, last, yaw):
            s.until('has metal', lambda: s.me(H)['health'] and s.me(H)['owned'] >> 28 & 1, 8)
            s.order(order, yaw)
            if not s.until(f'{what} starts', lambda: s.shot(first) and s.me(H)['owned'] & MOST, 3):
                print('     told', s.words, 'at', s.at(H), s.at(G), s.me(H))
            s.drive(H, yaw)
            s.until(f'{what} stands', lambda: s.shot(last) and not s.me(H)['owned'] & MOST, 7)
        s.pause(.3)
        build('sentry', 50, 31, 17, 90)
        s.order(50, 90)
        s.says(5)
        s.order(21, 90)
        s.says(18)
        s.until('has metal', lambda: s.me(H)['owned'] >> 28 & 1, 8)
        s.words.clear()
        s.drive(H, 90, 0, 0, 17)
        s.until('draws the spanner', lambda: s.me(H)['weapon'] == 17, 3)
        s.drive(H, 90, 0, 65)
        s.says(10, limit=4)
        s.until('level two', lambda: s.shot(29), 1)
        s.order(52, 90)
        s.until('sentry folded', lambda: not s.shot(29) and not s.shot(34), 4)
        s.tap(270, 'back to the pack', lambda: s.at(H)[1] < -1268)
        # The floor is open to the south and west only.
        build('dispenser', 51, 28, 28, 270)
        s.order(53, 270)
        s.until('dispenser folded', lambda: not s.shot(28) and not s.shot(34), 4)
        build('entrance', 24, 32, 32, 270)
        build('exit', 27, 33, 33, 180)
        x, y = s.at(H)[:2]
        s.tap(270, 'steps on', lambda: y-s.at(H)[1] > 44)
        s.until('rides', lambda: s.at(H)[0] < x-48, 6)
        s.order(29)
        s.until('exit goes up', lambda: s.shot(34), 4)


def one(name):
    run = sp.run([sys.executable, __file__, name], capture_output=True, text=True)
    lines = [l for l in run.stdout.splitlines() if l.startswith('FAIL')]
    if run.returncode and not lines:  # It broke off: what everyone last said.
        lines = [l[:200] for l in run.stdout.splitlines() if 'match-' not in l][-8:]
    why = run.stdout.splitlines()[-1] if run.returncode == 0 or not run.stderr.strip() else run.stderr.strip().splitlines()[-1]
    print(f"{'ok  ' if run.returncode == 0 else 'FAIL'} {name}: {why[:300]}", *lines, sep='\n     ', flush=True)
    return run.returncode


if __name__ == '__main__':
    start = monotonic()
    if len(sys.argv) < 2:
        with tempfile.TemporaryDirectory(dir=tf.ROOT) as folder:
            os.environ['UPLINK_TEST_PACK'] = str(tf.seed(folder))
            with ThreadPoolExecutor(4) as pool:
                bad = sum(map(bool, pool.map(one, SCENARIOS)))
        print(f"{'PASS' if not bad else 'FAIL'} Team Fortress Classic {monotonic()-start:.1f}s")
        sys.exit(bool(bad))
    tf.SPAWNS.clear()
    tf.SPAWNS[FORT] = ('-1536 -1280 -196', '-1664 -1280 -196')
    with tempfile.TemporaryDirectory() as folder:
        trial = Fortress()
        trial.run(Path(folder))
    print(f'{trial.agreed} frames alike, {trial.fails} steps failed, {monotonic()-start:.1f}s')
    sys.exit(bool(trial.fails or trial.bad or not trial.agreed))
