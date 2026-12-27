#!/usr/bin/env python3
"""Counter-Strike with two hidden clients on an isolated server: every gun, zoom, silencer, burst
and reload, all grenades, walls, ladders, water, falls, dropped guns, radio, skins, typed chat,
sprays and the view after death. Every frame
must be the same on the server and on both clients.

    python3 scripts/test-cs.py            all scenarios, four at a time
    python3 scripts/test-cs.py wall       one of them, with every step
"""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import os
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from time import monotonic

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
spec = importlib.util.spec_from_file_location('tf', HERE/'test-fun.py')
tf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tf)
H,G = tf.NAMES


def share(home, cold=False):
    """The pack once unpacked, cloned for every client."""
    ready = Path(os.environ['UPLINK_TEST_PACK'])
    cache = Path(home)/'Fun'
    cache.mkdir(mode=0o700,parents=True,exist_ok=True)
    sp.run(['cp','-cR',ready,cache/ready.name],check=True)
    return cache/ready.name


if 'UPLINK_TEST_PACK' in os.environ:
    tf.seed = share
WALL = {275: ('448 2368 -93','448 1960 -93')}
THIN = {275: ('448 2464 -93','541.8333 2237.4663 -85')}
class Snap:
    def __init__(s,words):
        s.map=int(words[1]);s.tick=int(words[2]);s.hash=words[3];s.p={};s.items=[];s.shots=[]
        for w in words[4:]:
            f=w[1:].split(':')
            if w[0]=='p':s.p[int(f[0])]=dict(zip('flags owned armor weapon ammo health'.split(),map(int,f[1:7])),v=tuple(map(float,f[7:10])),pitch=float(f[10]),skin=int(f[11]))
            elif w[0]=='i':s.items.append((int(f[0]),*map(float,f[1:])))
            else:s.shots.append((int(f[0]),int(f[1]),*map(float,f[2:])))
class CS(tf.Trial):
    def __init__(s):
        super().__init__();s.deadline=monotonic()+170;s.seen={};s.agreed=0;s.now={};s.bad=None;s.raw={};s.typing={};s.heard={H:[],G:[]}
    def sample(s,name,line):
        if line.startswith('typing '):s.typing[name]=line[7:];s.heard[name]=[]
        if line.startswith('heard '):s.heard[name].append(line[6:])
        if not line.startswith('match-state ') or line.split()[1]=='65535':return
        w=line.split();k=(int(w[1]),int(w[2]))
        s.now[name]=Snap(w)
        row=s.seen.setdefault(k,{});row[name]=line
        if len(row)==3:
            if len(set(row.values()))!=1:s.bad=s.bad or (k,row)
            else:s.agreed+=1
            del s.seen[k]
    def drive(s,who,yaw,pitch=0,buttons=0,weapon=0):s.send(who,f'drive {yaw} {pitch} {buttons} {weapon}')
    def until(s,what,test,limit=8):
        # Test the server's own state; the hashes make sure the clients share it.
        end=monotonic()+limit
        def ready():
            if s.bad:raise RuntimeError(f'DISAGREE {what} {s.bad}')
            return monotonic()>end or ('server' in s.now and test())
        while monotonic()<=end and not ready():
            slice_=min(end,monotonic()+4);s.wait(what,lambda:monotonic()>slice_ or ready())
        ok='server' in s.now and test()
        print(('ok   ' if ok else 'FAIL ')+what,flush=True);s.fails+=not ok;return ok
    def pause(s,t):
        end=monotonic()+t;s.wait('pause',lambda:monotonic()>end)
    def me(s,who):return s.now['server'].p.get(s.ids[who],dict(flags=0,owned=0,armor=0,weapon=0,ammo=0,health=0,v=(0,0,0),pitch=0,skin=0))
    def at(s,who):
        v=s.views[H].players.get(s.ids[who]);return (v.x,v.y,v.z) if v else (0,0,0)
    def enter(s,arena):
        s.send(H,f'gallery {arena}');s.wait('create',lambda:s.membership(arena,[H]))
        s.send(G,f'sidebar {arena}');s.wait('join',lambda:s.membership(arena,[H,G]))
        s.until('both alive',lambda:s.me(H)['health'] and s.me(G)['health'])
    def play(s):
        s.fails=0;getattr(s,sys.argv[1])()
        s.pause(.3)
    def shoot(s,w,yaw,pitch,extra=0,label=''):
        before=s.me(H)['ammo'];end=monotonic()+3.4
        def fired():return s.me(H)['ammo']<before and s.me(H)['weapon']==w
        while monotonic()<end and not fired():
            s.drive(H,yaw,pitch,64|extra,0);s.pause(.12);s.drive(H,yaw,pitch,extra,0);s.pause(.06)
        s.until(f'fires {w} {label} {before}->{s.me(H)["ammo"]}',fired,.2)
    def guns(s,ids):
        s.enter(275)
        for w in ids:
            s.drive(H,270,45,0,w);s.until(f'buys {w}',lambda:s.me(H)['weapon']==w);s.drive(H,270,45);s.pause(1.0 if w not in(5,21) else 1.5)
            s.shoot(w,270,45)
            if w in(5,21,24,25,22,23):s.shoot(w,270,45,128,'zoomed')
            if w in(2,4,10,20):
                was=s.me(H)['flags']&4096;s.pause(.3)
                s.drive(H,270,45,128);s.pause(.1);s.drive(H,270,45)
                s.until(f'switches mode {w}',lambda:s.me(H)['flags']&4096!=was);s.pause(3.3 if w in(2,4) else .4)
                s.shoot(w,270,45,0,'other mode')
            if w==3:
                s.drive(H,270,45,256);s.until('reloads',lambda:s.me(H)['flags']&2048);s.drive(H,270,45);s.until('reloaded',lambda:s.me(H)['ammo']==30,4)
    def guns1(s):s.guns([2,3,4,5,6,7,8,10])
    def guns2(s):s.guns([11,12,13,14,15,16,17,18,19])
    def guns3(s):s.guns([20,21,22,23,24,25,26])
    def utility(s):
        s.enter(275)
        s.drive(H,270,0,0,70);s.until('radio heard',lambda:any(a[0]==70 and a[1]==s.ids[H] for a in s.now['server'].shots) and any(a[0]==70 for a in s.now[G].shots) if G in s.now else False)
        s.drive(H,270)
        for w,name in((9,'HE'),(27,'flash'),(28,'smoke')):
            s.drive(H,270,-20,0,w);s.until(f'takes {name}',lambda:s.me(H)['weapon']==w);s.pause(1)
            hp=s.me(H)['health'],s.me(H)['armor']
            s.drive(H,270,-20,64);s.until(f'pin {name}',lambda:s.me(H)['owned']>>29&1);s.pause(.6);s.drive(H,270,-20)
            s.until(f'throws {name}',lambda:any(a[0]==w and a[1] for a in s.now['server'].shots))
            if w==9:s.until(f'HE hurts {hp}',lambda:(s.me(H)['health'],s.me(H)['armor'])!=hp or not any(a[0]==9 for a in s.now['server'].shots) and s.me(H)['health']<100,5)
            if w==27:
                s.until('blinded',lambda:s.me(H)['flags']&64,5)
                t=monotonic();s.until('sight returns',lambda:not s.me(H)['flags']&64,16);print('     blind for %.1f s'%(monotonic()-t))
            if w==28:s.until('cloud stands',lambda:any(a[0]==28 and a[1]==0 for a in s.now['server'].shots),6)
        s.send(H,'character 264');s.pause(.3)
        s.drive(H,90,0,0,3);s.until('AK back',lambda:s.me(H)['weapon']==3);s.pause(1)
        n=len(s.now['server'].items);s.drive(H,90,0,0,31);s.until('drops gun',lambda:s.me(H)['weapon']!=3);s.drive(H,90)
        s.until('no primary',lambda:not s.me(H)['owned']&8);s.pause(1)
        s.drive(H,90,0,1);s.until('picks it up',lambda:s.me(H)['owned']&8 and len(s.now['server'].items)==n,4);s.drive(H,90)
    def wall(s):
        s.enter(275);a,b=s.at(H),s.at(G);import math
        yaw=math.degrees(math.atan2(b[1]-a[1],b[0]-a[0]));print('     from',a,'to',b)
        s.drive(H,yaw,0,0,5);s.until('AWP',lambda:s.me(H)['weapon']==5);s.drive(H,yaw);s.pause(1.6)
        s.drive(H,yaw,-1,192);s.until('hit through the wall',lambda:s.me(G)['health']<100,6);print('     guest',s.me(G)['health'],s.me(G)['armor'])
        s.send(G,'character 260')
        s.until('killed through the wall',lambda:s.me(G)['health']==0,12);s.drive(H,yaw)
        s.until('gun on the ground',lambda:len(s.now['server'].items)>=1,2);print('     items',s.now['server'].items)
        s.until('back with the new skin',lambda:s.me(G)['health']==100 and s.views[H].players[s.ids[G]].skin==4,9)
    def ladder(s):
        s.enter(264);z=s.at(H)[2]
        s.drive(H,90,45,1);s.until(f'climbs from {z}',lambda:s.at(H)[2]>z+230,8);top=s.at(H)[2];print('     top',top,s.me(H)['v'])
        s.drive(H,90,0,2);s.pause(.3);s.drive(H,90,0,18);s.until('falls and is hurt',lambda:s.at(H)[2]<top-150 and s.me(H)['health']<100,5);print('     health',s.me(H)['health'],'at',s.at(H))
    def say(s,who,text,key=16):
        s.open(who,key);s.send(who,f'letters {text}');s.send(who,'gamekey 36')
    def open(s,who,key=16):
        # The key's own letter comes after it, as from a keyboard, and is no part of the line.
        s.send(who,f'gamekey {key}');s.send(who,'letters y')
    def hears(s,who,line,limit=4):
        end=monotonic()+limit;found=False
        while monotonic()<end and not found:
            s.send(who,'chat');s.pause(.1);found=line in s.heard[who]
        return found
    def expect(s,what,ok):
        print(('ok   ' if ok else 'FAIL ')+what,flush=True);s.fails+=not ok
    def talk(s):
        s.enter(275);h,g=s.ids[H],s.ids[G];text='привет, 世界! hello'
        s.open(G);s.send(G,f'letters {text}')
        s.until('a line is typed',lambda:s.send(G,'chat') or s.typing.get(G)==f'false {text}',4)
        s.send(G,'gamekey 36');s.expect('sent to the other',s.hears(H,f'{g} alive all {text}'))
        s.expect('and to oneself',s.hears(G,f'{g} alive all {text}'));s.expect('the line is closed',s.typing[G]=='no')
        s.pause(.7);s.say(H,'one',32);s.say(H,'two',32);s.expect('to the team, which is everybody',s.hears(G,f'{h} alive team one'))
        s.expect('two at once are one',not s.hears(G,f'{h} alive team two',.4))
        s.open(G);s.send(G,'letters never');s.until('another line is open',lambda:s.send(G,'chat') or s.typing[G]=='false never',4)
        s.send(G,'gamekey 53');s.until('Escape drops it',lambda:s.send(G,'chat') or s.typing[G]=='no',4)
        s.expect('sends nothing and opens nothing',not s.hears(H,f'{g} alive all never',.5) and s.views[G].menu==0)
        s.send(H,'gamekey 4');s.until('H opens the command menu',lambda:s.views[H].menu==15,4);s.pause(.3)
        s.expect('and it stays while the key is down',s.views[H].menu==15)
        s.send(H,'gamekeyup 4');s.until('letting go closes it',lambda:s.views[H].menu==0,4)
        # A wall is what a spray needs, and the floor is one.
        s.drive(H,270,-80,0,59);seen=lambda n:n in s.now and any(a[0]==59 and a[1]==h for a in s.now[n].shots)
        s.until('sprays for everyone',lambda:all(map(seen,('server',H,G))),2)
        s.expect('an orange lambda to begin with',all(any(a[0]==59 and a[5:]==(29.,) for a in s.now[n].shots) for n in ('server',G)))
        s.drive(H,270,-80);s.until('is told once',lambda:not seen('server'),2)
        s.drive(H,270,-80,0,59);s.pause(.3);s.expect('waits thirty seconds',not seen('server'));s.drive(H,270)
    def dying(s):
        import math
        s.enter(275);a,b=s.at(H),s.at(G);h,g=s.ids[H],s.ids[G]
        yaw=math.degrees(math.atan2(b[1]-a[1],b[0]-a[0]))
        s.drive(H,yaw,0,0,5);s.until('AWP',lambda:s.me(H)['weapon']==5);s.drive(H,yaw);s.pause(1.6)
        s.drive(G,90,0,512);s.drive(H,yaw,-1,192);s.until('kills',lambda:s.me(G)['health']==0,12);s.drive(H,yaw)
        s.say(G,'from below');s.say(H,'from above')
        s.expect('the dead hear the dead',s.hears(G,f'{g} dead all from below'));s.expect('the living hear the living',s.hears(H,f'{h} alive all from above'))
        s.expect('and not each other',not s.hears(H,f'{g} dead all from below',.3) and not s.hears(G,f'{h} alive all from above',.3))
        s.until('looks around after the fall and three seconds',lambda:s.me(G)['health']==0 and s.me(G)['owned']>>56&1,9)
        s.drive(G,90);s.until('rises once the key is let go',lambda:s.me(G)['health']==100,2)
    def empty(s):
        s.enter(275);s.drive(H,270,45,0,3);s.until('AK',lambda:s.me(H)['weapon']==3);s.drive(H,270,45);s.pause(1)
        s.drive(H,270,45,64);s.until('fires the clip empty',lambda:s.me(H)['ammo']==0,6)
        s.until('clicks for everyone',lambda:all(n in s.now and any(a[0]==97 and a[1]==s.ids[H] for a in s.now[n].shots) for n in ('server',H,G)),2)
        s.pause(.6);s.until('no reload while held',lambda:not s.me(H)['flags']&2048,.2)
        s.drive(H,270,45);s.until('reloads on release',lambda:s.me(H)['flags']&2048,2);s.until('full again',lambda:s.me(H)['ammo']==30,4)
    def swim(s):
        s.enter(256);s.pause(2.5);a=s.at(H);s.log=[]
        old=s.sample
        def sample(n,l):
            old(n,l)
            if n=='server' and l.startswith('match-state 256'):s.log.append((s.now['server'].tick,s.at(H),s.me(H)['v'],s.me(H)['flags'],s.me(H)['health'],s.me(H)['pitch']))
        s.sample=sample
        s.drive(H,0,0,1);s.pause(1.0);b=s.at(H);v=s.me(H)['v'];print('     swims',a,b,v);s.until('moves in water',lambda:((b[0]-a[0])**2+(b[1]-a[1])**2)**.5>60,.2)
        s.drive(H,0,60,1);s.until('swims up',lambda:s.at(H)[2]>b[2]+30,4)
        s.drive(H,0,-60,1);c=s.at(H)[2];s.until('dives',lambda:s.at(H)[2]<c-30,4)
MAPS=dict(wall=THIN,dying=THIN,ladder={264:('-69 -24 -121','250 -1492 -340')},swim={256:('500 -600 -950','500 -900 -950')})
SCENARIOS = ['utility','guns1','guns3','guns2','swim','empty','wall','dying','talk','ladder']  # Longest first.


def one(name):
    run = sp.run([sys.executable,__file__,name],capture_output=True,text=True)
    lines = run.stdout.splitlines()
    print(f"{'ok  ' if run.returncode == 0 else 'FAIL'} {name}: {lines[-1] if lines else run.stderr.strip().splitlines()[-1][:300]}",flush=True)
    for l in lines:
        if l.startswith('FAIL'):
            print('     '+l)
    return run.returncode


if __name__ == '__main__':
    start = monotonic()
    if len(sys.argv) < 2:
        with tempfile.TemporaryDirectory(dir=tf.ROOT) as folder:
            os.environ['UPLINK_TEST_PACK'] = str(tf.seed(folder))
            with ThreadPoolExecutor(4) as pool:
                bad = sum(map(bool,pool.map(one,SCENARIOS)))
        print(f"{'PASS' if not bad else 'FAIL'} Counter-Strike {monotonic()-start:.1f}s")
        sys.exit(bool(bad))
    tf.SPAWNS.clear()
    tf.SPAWNS.update(MAPS.get(sys.argv[1],WALL))
    with tempfile.TemporaryDirectory() as folder:
        trial = CS()
        trial.run(Path(folder))
    print(f'{trial.agreed} frames alike, {trial.fails} steps failed, {monotonic()-start:.1f}s')
    sys.exit(bool(trial.fails or trial.bad or not trial.agreed))
