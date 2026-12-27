"""Compile the ET character animation script and skeleton for the renderer.

anim.bin, little endian:
  u32 bones, frames, clips, 0
  bones   x (i32 parent, f32 torso weight, f32 distance, f32 0)
  bones   x 12 f32, inverse bind rows
  12 f32, tag_head in the bind pose, for the head that turns on its own (bone 53)
  clips   x (u32 first, u32 length, u32 loop frames, f32 fps, u32 reversed, f32 ground speed)
  states  31 weapons x 13 movements x 2 (idle, firing) x (u8 legs, u8 torso)
  events  31 weapons x 9 (fire, fire crouched, fire running, fire backwards, fire prone,
          raise, raise prone, reload, reload prone) u8
  extra   16 x u8: jump running, jump standing, jump running one handed, death, dead, swim, climb
  then zero padding to 4 bytes, then frames as columns:
  root x, y, z f32, and for each bone pitch, yaw, roll, offset pitch, offset yaw i16
Clip numbers are one based. Zero means none.
"""
import re
from struct import pack, unpack_from

import numpy as np

from idactors import axis
from idworld import read

WEAPONS = ('knife', 'luger', 'mp40', 'thompson', 'panzerfaust', 'mobile mg42', 'flamethrower', 'mortar', 'grenade',
           'k43 rifle', 'fg42 paratroop rifle', 'sten', 'garand', 'colt', 'k43', 'm1 garand', 'dynamite weapon',
           'landmine', 'satchel charge', 'syringe', 'medicheal', 'ammo pack', 'smokegrenade', 'gpg40',
           # Scoped or deployed forms of 10, 11, 13, 8 and 6.
           'k43 rifle scope', 'fg42 scope', 'm1 garand scope', 'mounted mortar', 'mobile mg42 bipod',
           # The engineer's pliers and somebody looking through binoculars.
           'special', 'binoculars')
MOVES = ('idle', 'idlecr', 'walk', 'walkbk', 'walkcr', 'walkcrbk', 'run', 'runbk', 'straferight', 'strafeleft',
         'idleprone', 'prone', 'pronebk')
EVENTS = (('fireweapon', 'idle'), ('fireweapon', 'idlecr'), ('fireweapon', 'run'), ('fireweapon', 'runbk'),
          ('fireweaponprone', 'idleprone'), ('raiseweapon', 'idle'), ('raiseweaponprone', 'idleprone'),
          ('reload', 'idle'), ('reloadprone', 'idleprone'))


def tree(text):
    """Nested braces to (heading, children or None) pairs, comments removed."""
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    root = []
    stack = [root]
    for line in text.splitlines():
        line = line.split('//')[0].strip().lower()
        for token in re.findall(r'[{}]|[^{}]+', line):
            token = token.strip()
            if token == '{':
                stack.append(stack[-1][-1][1])
            elif token == '}':
                stack.pop()
            elif token:
                stack[-1].append((token, []))
    return root


class Script:
    def __init__(self, files):
        text = read(files, 'animations/scripts/human_base.script').decode('latin1')
        self.sets = {}
        for kind, name, value in re.findall(r'(?im)^set (\w+) ([\w ]+?) = (.+)$', text):
            self.sets[kind.lower(), name.lower()] = [v.strip().lower() for v in re.split(r'\band\b', value, flags=re.I)]
        self.state, self.event = {}, {}
        section = None
        for head, body in tree(text[text.index('STATE COMBAT'):]):
            if head == 'state combat':
                self.state = dict(body)
            elif head == 'events':
                section = self.event
            if section is not None and body:
                section[head] = body

    def names(self, kind, value):
        out = set()
        for v in re.split(r'\s+and\s+', value):
            out.update(self.sets.get((kind, v), [v]))
        return out

    def matches(self, condition, weapon, move, firing):
        if condition == 'default':
            return True
        for part in condition.split(','):
            part = part.strip()
            kind, _, value = part.partition(' ')
            if part == 'firing':
                if not firing:
                    return False
            elif kind == 'weapons':
                if weapon not in self.names(kind, value):
                    return False
            elif kind == 'movetype':
                if move not in self.names(kind, value):
                    return False
            elif part == 'gen_bitflag zooming':
                if weapon != 'binoculars':
                    return False
            else:
                return False
        return True

    def pick(self, rows, weapon, move, firing=False):
        legs = torso = None
        for condition, commands in rows:
            if not commands or not self.matches(condition, weapon, move, firing):
                continue
            words = commands[0][0].split()
            for part, clip in zip(words, words[1:]):
                if part in ('legs', 'both'):
                    legs = clip
                if part in ('torso', 'both'):
                    torso = clip
            break
        return legs, torso


def ground_speed(raw, hierarchy, fps):
    """CG_CalcMoveSpeeds: how fast the planted foot slides under a body that stands still."""
    feet = []
    for frame in raw:
        angles = frame[52:].copy().view('<i2').reshape(-1, 6)
        at = []
        for (parent, distance), a in zip(hierarchy, angles):
            at.append(frame[40:52].copy().view('<f4').astype(float) if parent < 0
                      else at[parent] + distance*axis(*a[4:])[0])
        feet.append((at[47], at[51]))
    total = 0.0
    for old, new in zip(feet, feet[1:] + feet[:1]):
        low = 0 if old[0][2] < old[1][2] else 1
        total += np.linalg.norm((new[low] - old[low])[:2])*fps
    return total/len(feet)


def build(files, bind, head):
    group = read(files, 'animations/human_base.anim').decode('latin1')
    banks, table = [], {}
    for path in re.findall(r'animfile "([^"]+)\.mdx"', group):
        path = path.lower()
        data = read(files, path + '.mdx')
        magic, version, total, count, start, info = unpack_from('<4sI64x4i', data)
        assert (magic, version, count) == (b'MDXW', 2, 53)
        for line in read(files, path + '.aninc').decode('latin1').splitlines():
            f = line.partition('//')[0].split()
            if len(f) >= 5 and f[1].isdigit():
                table.setdefault(f[0].lower(), (len(banks), f[1:]))
        size = 52 + count*12
        raw = np.frombuffer(data, np.uint8, total*size, start).reshape(total, size)
        banks.append(raw)
        if len(banks) == 1:
            hierarchy = [unpack_from('<i4xf', data, info + i*80 + 64) for i in range(count)]
            bones = b''.join(pack('<iff4x', *unpack_from('<iff', data, info + i*80 + 64)) for i in range(count))
    script = Script(files)
    clips, order = {}, []

    def clip(name):
        if name is None:
            return 0
        if name not in table:
            raise ValueError(f'unknown clip {name}')
        if name not in clips:
            order.append(name)
            clips[name] = len(order)
        return clips[name]

    states = bytearray()
    for weapon in WEAPONS:
        for move in MOVES:
            for firing in (False, True):
                legs, torso = script.pick(script.state[move], weapon, move, firing)
                if not legs and not torso:  # never in this state in the original
                    legs, torso = script.pick(script.state[move], 'mp40', move, firing)
                torso = torso or legs
                legs = legs or torso
                states += bytes((clip(legs), clip(torso)))
    events = bytearray()
    for weapon in WEAPONS:
        for event, move in EVENTS:
            events.append(clip(script.pick(script.event.get(event, []), weapon, move)[1]))
    extra = [clip(n) for n in ('jump_1step_2h', 'jump_nostep_1h', 'jump_1step_1h', 'death_machinegun_1',
                               'death_gut', 'e_swim_1h', 'climb_up', 'pain_chest', 'pain_cr_head',
                               'firing_mg42', 'stand_mg42', 'e_swim_2h', 'climb_down')]
    assert len(order) < 256
    frames, rows, used = [], b'', 0
    for name in order:
        bank, fields = table[name]
        first, length, loop, fps, *rest = (int(float(v)) for v in fields)
        backwards = rest[2] if len(rest) > 2 else 0
        length = max(1, length)
        part = banks[bank][first:first+length]
        pace = ground_speed(part, hierarchy, fps) if rest and rest[0] < 0 else 0.0
        rows += pack('<3IfIf', used, length, min(max(loop, 0), length), max(1, fps), backwards, pace)
        assert first+length <= len(banks[bank]), name
        frames.append(banks[bank][first:first+length])
        used += length
    raw = np.concatenate(frames)
    root = raw[:, 40:52].copy().view('<f4')
    angles = raw[:, 52:].copy().view('<i2').reshape(used, count, 6)[:, :, [0, 1, 2, 4, 5]]
    out = pack('<4I', count, used, len(order), 0) + bones
    for pos, rot in bind:
        out += np.column_stack((rot, -rot @ pos)).astype('<f4').tobytes()
    out += np.column_stack((head[1].T, head[0])).astype('<f4').tobytes()
    out += rows + states + events + bytes(extra + [0]*(16-len(extra)))
    out += bytes(-len(out) % 4)
    out += root.T.tobytes() + angles.reshape(used, -1).T.tobytes()
    return out, order
