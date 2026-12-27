"""Shared moving-brush table. Client draw calls address the same IDs as collision."""
import math
import struct

KINDS = dict(func_door=1, func_plat=2, func_train=3, func_door_rotating=4,
             func_rotating=5, func_breakable=6, func_button=7,
             trigger_multiple=8, trigger_once=8, func_bobbing=9, func_pendulum=10,
             func_tracktrain=12, func_pushable=13, func_explosive=16, script_slide=17, script_switch=18, script_path=19)
# fxSounds: what flies apart, and how it sounds.
CRUMBLE = dict(wood=0, glass=1, metal=2, gibs=3, brick=4, rock=5)
RECORD = struct.Struct('<4I20f')


def xyz(e, key='origin'):
    return tuple(map(float, e.get(key, '0 0 0').split()))


def collect(entities, gone=()):
    # What only dynamite or a script brings down stays up: there are no objectives.
    entities = [e for e in entities if e.get('classname') != 'func_explosive'
                or float(e.get('health',100)) > 0 and e.get('model','').startswith('*') and int(e['model'][1:]) not in gone]
    # A GoldSrc pendulum (it alone gives a distance) hangs still until started.
    return {int(e['model'][1:]): e for e in entities
            if e.get('classname') in KINDS and e.get('model','').startswith('*')
            and not ('distance' in e and e['classname'] == 'func_pendulum' and not int(e.get('spawnflags',0)) & 1)}


def heading(e):
    """How far round an id pendulum's brush is turned before it swings."""
    if e.get('classname') != 'func_pendulum' or 'distance' in e:
        return 0.
    return float(e.get('angle', xyz(e,'angles')[1]))


def turn(points, e):
    """Turns world points about the pendulum's hinge, in place."""
    yaw = math.radians(heading(e))
    if yaw:
        ox,oy,_ = xyz(e)
        c,s = round(math.cos(yaw),12),round(math.sin(yaw),12)
        x,y = points[...,0]-ox,points[...,1]-oy
        points[...,0],points[...,1] = c*x-s*y+ox,s*x+c*y+oy


BUST = {0: 'glass', 1: 'crate', 2: 'metal', 3: 'flesh', 4: 'concrete', 5: 'ceiling', 6: 'metal', 8: 'concrete'}


def knocks(out, moving):
    """What a Counter-Strike door sounds like moving and stopping, and what breaks how."""
    rows = []
    for i,e in enumerate(moving.values()):
        move = stop = bust = '-'
        if e['classname'] in ('func_door','func_door_rotating'):
            move = f"doors/doormove{int(e['movesnd'])}" if 0 < int(e.get('movesnd',0)) < 11 else '-'
            stop = f"doors/doorstop{int(e['stopsnd'])}" if 0 < int(e.get('stopsnd',0)) < 9 else '-'
        elif e['classname'] == 'func_breakable':
            bust = BUST.get(int(e.get('material',0)),'-')
        if (move,stop,bust) != ('-',)*3:
            middle = [(a+b)/2 for a,b in zip(xyz(e,'mins'),xyz(e,'maxs'))]
            rows.append(f"{i} {move} {stop} {bust} {middle[0]:g} {middle[1]:g} {middle[2]:g}")
    if rows:
        (out/'knocks.txt').write_text('\n'.join(rows)+'\n')


def write(out, game, entities, moving, bodies=(), spans={}, shapes={}):
    import idrails
    extra, tracks = idrails.rows(moving, RECORD, shapes, len(moving))
    gold = game in ('cs', 'tfc')
    if game == 'cs':
        knocks(out,moving)
    ids = {e['targetname']: i for i,e in enumerate(moving.values()) if e.get('targetname')}
    names = {e['targetname']: e for e in entities if e.get('targetname')}
    rows = []
    for model,e in moving.items():
        kind = KINDS[e['classname']]
        flags = int(e.get('spawnflags',0)) & 0x7fffffff
        if model in bodies:
            flags |= 0x80000000  # nothing but clip brushes: it stops bodies, no shots
        hinged = game == 'et' and kind == 4
        target = e.get('target')
        lo,hi,origin = xyz(e,'mins'),xyz(e,'maxs'),xyz(e)
        dims = [b-a for a,b in zip(lo,hi)]
        delta = [0.,0.,0.]
        rotation = [0.,0.,0.]
        if kind in (1,7):
            pitch,yaw,_ = xyz(e,'angles')
            yaw = float(e.get('angle',yaw))
            if yaw in (-1,-2):
                direction = (0,0,1 if yaw==-1 else -1)
            else:
                p,y = math.radians(pitch),math.radians(yaw)
                direction = (math.cos(p)*math.cos(y), math.cos(p)*math.sin(y), -math.sin(p))
            lip = float(e.get('lip',0 if gold else 4 if kind==7 else 8))
            travel = sum(abs(d)*width for d,width in zip(direction,dims))-lip
            delta = [d*travel for d in direction]
        elif kind == 2:
            travel = float(e.get('height',0)) or dims[2]-float(e.get('lip',8))
            delta[2] = travel
            lo,hi = (tuple(a-b for a,b in zip(bound,delta)) for bound in (lo,hi))
        elif kind == 3:
            first = names.get(target,{})
            second = names.get(first.get('target'),{})
            if first and second:
                delta = [b-a for a,b in zip(xyz(first),xyz(second))]
        elif kind in (4,5):
            if kind == 4:
                axis = 0 if flags&64 else 1 if flags&128 else 2
                rotation[axis] = float(e.get('distance',90))*(-1 if flags&2 else 1)
            else:
                axis = 0 if flags&4 else 1 if flags&8 else 2
                rotation[axis] = -360 if flags&2 else 360
        # These two follow a sine for ever: phase -1..1 either side of rest,
        # speed in cycles a second, wait the part of a cycle they start behind.
        if kind in (12,13):
            # Placed freely: a train by paths.bin, a crate by the two rows after
            # all others that carry its second and third axis.
            delta = [4096.,0.,0.]
        if kind == 9:
            axis = 0 if flags&1 else 1 if flags&2 else 2
            delta[axis] = float(e.get('height',32))
        if kind == 10 and gold:
            axis = 0 if flags&64 else 1 if flags&128 else 2
            rotation[axis] = float(e.get('distance',90))/2
        elif kind == 10:
            yaw = math.radians(heading(e))
            swing = float(e.get('speed',30))
            rotation = [swing*math.cos(yaw),swing*math.sin(yaw),0.]
            corners = [(x,y) for x in (lo[0],hi[0]) for y in (lo[1],hi[1])]
            c,s = math.cos(yaw),math.sin(yaw)
            corners = [(c*(x-origin[0])-s*(y-origin[1])+origin[0],s*(x-origin[0])+c*(y-origin[1])+origin[1]) for x,y in corners]
            lo = (*map(min,zip(*corners)),lo[2])
            hi = (*map(max,zip(*corners)),hi[2])
        speed = float(e.get('speed',0)) or (100 if gold else 400)
        wait = float(e.get('wait',-1 if e['classname']=='trigger_once' else 3 if kind==7 else 2))
        if kind == 9:
            speed,wait = 1/float(e.get('speed',4)),float(e.get('phase',0))
        elif kind == 10 and gold:
            # It accelerates evenly towards the middle: a quarter swing takes sqrt(2) d/v.
            speed,wait = speed/(4*2**.5*max(.001,abs(float(e.get('distance',90))))),.25
        elif kind == 10:
            hang = max(8,abs(lo[2]-origin[2]))
            speed,wait = math.sqrt(800/(3*hang))/(2*math.pi),float(e.get('phase',0))
        initial = float(kind==2 or (kind in (1,4) and flags&1))
        if hinged:
            # SP_func_door_rotating: so many degrees in so many milliseconds.
            kind,initial = 15,0.
            turn = float(e.get('angle',0)) or 90.
            rotation = [0.,0.,0.]
            rotation[2 if not flags&12 else 0 if flags&4 else 1] = turn*(-1 if flags&16 else 1)
            speed = abs(turn)*1000/(float(e.get('speed',0)) or 1000)
        if kind == 16:
            origin = (*map(float,spans.get(model,(0,0))),float(CRUMBLE.get(e.get('type','wood').lower(),0)))
            speed,wait,e = 1.,0.,dict(e,health=e.get('health',100))
        if kind == 17:
            place = [i for i,m in enumerate(moving.values()) if m['classname'] == 'script_switch' and m['part'] == e['part']]
            rows.append(RECORD.pack(kind,model,int(e['sort']),place[0],*lo,*hi,*xyz(e,'delta'),*origin,*xyz(e,'turns'),
                                    float(e['speed']),float(e['wait']),0.,0.,float(e['initial'])))
            continue
        if kind == 19:
            place = [i for i,m in enumerate(moving.values()) if m['classname'] == 'script_switch' and m['part'] == e['part']]
            rows.append(RECORD.pack(kind,model,tracks[model],place[0] if place else 0xffffffff,*lo,*hi,*e['way'],len(e['track']),*origin,*xyz(e,'turns'),
                                    float(e['speed']),float(e['wait']),float(e['group']),idrails.STEP,float(e['initial'])))
            continue
        rows.append(RECORD.pack(kind,model,flags,ids.get(target,0xffffffff),
                    *lo,*hi,*delta,*origin,*rotation,speed,wait,float(e.get('health',0)),
                    float(e.get('dmg',2)),initial))
    for i,e in enumerate(moving.values()):
        if KINDS[e['classname']] == 13:
            row = bytearray(rows[i])
            struct.pack_into('<I', row, 12, len(rows))
            rows[i] = bytes(row)
            for axis in ((0.,4096.,0.),(0.,0.,4096.)):
                rows.append(RECORD.pack(14,0,0,0xffffffff, 0,0,0,0,0,0, *axis, 0,0,0, 0,0,0, 0,-1,0,0,0))
    for e in entities:
        # A belt that pushes stays where it is; only who stands on it moves.
        if e.get('classname') == 'func_conveyor' and not int(e.get('spawnflags',0)) & 3 and e.get('mins'):
            pitch,yaw,_ = xyz(e,'angles')
            p,y = math.radians(pitch),math.radians(yaw)
            speed = float(e.get('speed',0) or 100)
            push = [speed*math.cos(p)*math.cos(y),speed*math.cos(p)*math.sin(y),0.]
            rows.append(RECORD.pack(11,int(e['model'][1:]),0,0xffffffff,*xyz(e,'mins'),*xyz(e,'maxs'),*push,
                                    0,0,0, 0,0,0, speed,-1,0,0,0))
    trains = [(i,e) for i,e in enumerate(moving.values()) if KINDS[e['classname']] == 12]
    paths = []
    for i,e in trains:
        stops,at = [],e.get('target')
        while at in names and at not in stops:
            stops.append(at)
            at = names[at].get('target')
        if len(stops) > 1:
            points = [c for n in stops for c in xyz(names[n])]
            paths.append(struct.pack('<2I6f', i, len(stops), float(e.get('startspeed',0) or e.get('speed',100)),
                                     float(e.get('height',4)), float(e.get('wheels',50)), *xyz(e))+struct.pack(f'<{len(points)}f', *points))
    if paths:
        (out/'paths.bin').write_bytes(struct.pack('<4sI', b'UPP1', len(paths))+b''.join(paths))
    rows += extra
    if rows:
        (out/'movers.bin').write_bytes(struct.pack('<4sI',b'UMV1',len(rows))+b''.join(rows))
