"""Compile every Arena model, skin, sprite and material program into one table.

uv run --with numpy --with pillow games/q3models.py OUT
writes OUT/files/arena/{models.bin,p<k>.lzma,<key>.avif,images.txt}. The client
reads the layout in client/game_q3_models.blood. Vertices keep the original
1/64 unit positions and every animation frame the game can show.
"""
from concurrent.futures import ProcessPoolExecutor
import hashlib
from pathlib import Path
import re
import struct
import sys
from zipfile import ZipFile

import numpy as np

import compact
from idactors import Q3, Actor, name
from idworld import archives, canonical, picture, read, texture

HIDDEN = 'brandon carmack cash paulj tim xian'.split()
ANIMS = ('BOTH_DEATH1 BOTH_DEAD1 BOTH_DEATH2 BOTH_DEAD2 BOTH_DEATH3 BOTH_DEAD3 '
         'TORSO_ATTACK TORSO_ATTACK2 TORSO_DROP TORSO_RAISE TORSO_STAND TORSO_STAND2 '
         'LEGS_WALKCR LEGS_WALK LEGS_RUN LEGS_BACK LEGS_SWIM LEGS_JUMP LEGS_LAND '
         'LEGS_JUMPB LEGS_LANDB LEGS_IDLE LEGS_IDLECR LEGS_TURN').split()
TAGS = 'tag_torso tag_head tag_weapon tag_barrel tag_flash'.split()
POWERS = 'quad haste invis regen flight enviro'.split()
AMMO = 'machinegun shotgun grenade rocket lightning railgun plasma bfg'.split()
GIBS = 'abdomen arm chest fist foot forearm intestine leg skull brain'.split()
# Shaders drawn without a model of their own. Order is the client's Fx enum.
SPRITES = """powerups/quad powerups/quadweapon powerups/battlesuit powerups/battleweapon
powerups/invisibility powerups/regen teleporteffect markshadow waterbubble smokepuff
hastesmokepuff shotgunsmokepuff raildisc railcore lightningboltnew bloodmark bloodtrail
gfx/damage/bullet_mrk gfx/damage/burn_med_mrk gfx/damage/hole_lg_mrk gfx/damage/plasma_mrk
plasmaexplosion railexplosion lightningexplosion bulletexplosion rocketexplosion
grenadeexplosion bfgexplosion bloodexplosion sprites/plasma1 smokepuffragepro gfx/misc/tracer viewbloodblend gfx/2d/crosshaire
gfx/2d/numbers/one_32b""".split()
FUNCS = 'sin square triangle sawtooth inversesawtooth noise'.split()
FACTORS = {'gl_zero': 0, 'gl_one': 1, 'gl_src_color': 2, 'gl_one_minus_src_color': 3,
           'gl_src_alpha': 4, 'gl_one_minus_src_alpha': 5, 'gl_dst_color': 6,
           'gl_one_minus_dst_color': 7, 'gl_dst_alpha': 8, 'gl_one_minus_dst_alpha': 9,
           'add': (1, 1), 'blend': (4, 5), 'filter': (6, 0)}


def missing_models(files):
    """(id, path) for everything that is not a player."""
    for i, w in enumerate(Q3, 1):
        base = f'models/weapons2/{w}/{w}'
        for group, suffix in ((100, ''), (110, '_barrel'), (120, '_flash'), (130, '_hand')):
            if base+suffix+'.md3' in files:
                yield group+i, base+suffix+'.md3'
    up = 'models/powerups/'
    yield 201, up+'armor/shard.md3'
    yield 251, up+'armor/shard_sphere.md3'
    yield 202, up+'armor/armor_yel.md3'
    yield 203, up+'armor/armor_red.md3'
    for i, size in enumerate(('small', 'medium', 'large', 'mega')):
        yield 204+i, up+f'health/{size}_cross.md3'
        yield 254+i, up+f'health/{size}_sphere.md3'
    for i, power in enumerate(POWERS):
        yield 210+i, up+f'instant/{power}.md3'
        yield 260+i, up+f'instant/{power}_ring.md3'
    yield 216, up+'holdable/teleporter.md3'
    yield 217, up+'holdable/medkit.md3'
    for i, ammo in enumerate(AMMO):
        yield 222+i, up+f'ammo/{ammo}am.md3'
    yield 304, 'models/ammo/grenade1.md3'
    yield 305, 'models/ammo/rocket/rocket.md3'
    yield 309, 'models/weaphits/bfg.md3'
    for i, hit in enumerate(('boom01', 'ring02', 'bullet', 'crackle')):
        yield 310+i, f'models/weaphits/{hit}.md3'
    yield 320, 'models/weapons2/shells/m_shell.md3'
    yield 321, 'models/weapons2/shells/s_shell.md3'
    yield 322, 'models/misc/telep.md3'
    for i, gib in enumerate(GIBS):
        yield 330+i, f'models/gibs/{gib}.md3'


class Programs:
    """Turns shader text into fixed 40-word stage records."""
    def __init__(self, files, shaders):
        self.files, self.text = files, shaders
        self.index, self.shaders, self.stages, self.images = {}, [], [], {}
        self.jobs = []

    def image(self, path, alpha, floor=0):
        found = texture(self.files, path)
        if path in ('$whiteimage', '*white'):
            from PIL import Image
            picture_ = Image.new('RGBA', (1, 1), 'white')
        elif found:
            picture_ = picture(self.files, found)
        else:
            return None
        if not alpha:
            picture_.putalpha(255)
        elif floor:  # a gloss mask must not erase the paint below it
            picture_.putalpha(picture_.getchannel('A').point(lambda a: max(a, floor)))
        key = hashlib.sha256(struct.pack('<II', *picture_.size)+picture_.tobytes()).hexdigest()[:16]
        if key not in self.images:
            self.images[key] = len(self.images)
            self.jobs.append((key, picture_))
        return self.images[key]

    def wave(self, stage, pattern, default):
        m = re.search(pattern+r'\s+(\w+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)', stage)
        if not m:
            return default
        return [FUNCS.index(m[1])+1, *map(float, m.groups()[1:])]

    def stage(self, text, implicit=False):
        m = re.search(r'\b(clampmap|animmap|map)\s+([^\n]+)', text)
        if not m:
            return None
        words = m[2].split()
        fps = 0.
        paths = words[:1]
        if m[1] == 'animmap':
            fps = float(words[0])
            paths = [w for w in words[1:] if re.search(r'\.(tga|jpg)$', w)][:8]
        src, dst = 1, 0
        b = re.search(r'\bblendfunc\s+(\w+)(?:\s+(gl_\w+))?', text)
        if b:
            pair = FACTORS[b[1]]
            src, dst = pair if isinstance(pair, tuple) else (pair, FACTORS[b[2]])
        test = 4 if 'alphafunc gt0' in text else 8 if 'alphafunc' in text else 0
        uses_alpha = src in (4, 5) or dst in (4, 5) or test
        frames = [self.image(p, uses_alpha, 24 if (src, dst) == (6, 4) else 0) for p in paths]
        if any(f is None for f in frames):
            print('missing', paths, file=sys.stderr)
            return None
        # Animated frames must be consecutive in the stage's own list.
        flags = (m[1] == 'clampmap') | 2*('tcgen environment' in ' '.join(text.split())) | test
        flags |= 16*('depthwrite' in text)
        rgb = re.findall(r'rgbgen\s+(\w+)', text)
        # Overbright: plain light is half of what an explicit identity emits.
        rgb = rgb[-1] if rgb else 'diffuse' if implicit else 'identitylighting' if src in (0, 1, 4) else 'identity'
        rgb = {'lightingdiffuse': 1, 'diffuse': 1, 'entity': 2, 'exactvertex': 2, 'wave': 3,
               'identitylighting': 4, 'vertex': 5}.get(rgb, 0)
        alpha = re.search(r'alphagen\s+(\w+)', text)
        alpha = {'entity': 1, 'vertex': 1, 'wave': 2, 'lightingspecular': 3}.get(alpha[1], 0) if alpha else 0
        mods = []
        for op, args in re.findall(r'\btcmod\s+(\w+)\s+([^\n]*?)(?=\btcmod\b|\n|$)', text):
            a = args.split()
            if op == 'rotate': mods.append([1, float(a[0]), 0, 0, 0, 0])
            elif op == 'scale': mods.append([2, float(a[0]), float(a[1]), 0, 0, 0])
            elif op == 'scroll': mods.append([3, float(a[0]), float(a[1]), 0, 0, 0])
            elif op == 'turb': mods.append([4, *map(float, a[-4:]), 0])
            elif op == 'stretch': mods.append([5, FUNCS.index(a[0])+1, *map(float, a[1:5])])
            else: raise ValueError(op)
        assert len(mods) <= 3, text
        mods += [[0]*6]*(3-len(mods))
        row = [len(frames), fps, src, dst, flags, rgb, alpha,
               *self.wave(text, r'rgbgen\s+wave', [0, 1, 0, 0, 0]),
               *self.wave(text, r'alphagen\s+wave', [0, 1, 0, 0, 0]), *sum(mods, []), len(mods)]
        return frames, row

    def shader(self, key):
        key = re.sub(r'\.(tga|jpg)$', '', canonical(key).lstrip('/'))
        if key in self.index:
            return self.index[key]
        text = self.text.get(key)
        implicit = text is None
        if implicit:
            text = '{ map %s.tga\n }' % key
        first = len(self.stages)
        for body in re.findall(r'\{([^{}]*)\}', text):
            made = self.stage(body, implicit)
            if made:
                self.stages.append(made)
        outer = ' '.join(re.sub(r'\{[^{}]*\}', '', text).split())
        cull = 1 if re.search(r'cull (none|disable|twosided)', outer) else 2 if 'cull back' in outer else 0
        rows = self.stages[first:]
        solid = bool(rows) and rows[0][1][2:4] == [1, 0]
        sort = 3 if solid else 4 if 'polygonoffset' in outer else 9
        s = re.search(r'\bsort (\w+)', outer)
        if s:
            sort = {'additive': 10, 'nearest': 16, 'underwater': 8}[s[1]]
        deform = re.search(r'deformvertexes wave (\S+) (\w+) (\S+) (\S+) (\S+) (\S+)', outer)
        wave = [float(deform[1]), FUNCS.index(deform[2])+1, *map(float, deform.groups()[2:])] if deform else [0]*6
        auto = int('deformvertexes autosprite' in outer)
        if not rows:
            print('empty shader', key, file=sys.stderr)
        self.index[key] = len(self.shaders)
        self.shaders.append([first, len(rows), cull | auto*4, sort, *wave])
        return self.index[key]


def surfaces(data):
    offset = struct.unpack_from('<i', data, 100)[0]
    frames = struct.unpack_from('<i', data, 76)[0]
    for _ in range(struct.unpack_from('<i', data, 84)[0]):
        _, _, _, n, count, tri, sh, st, xyz, end = struct.unpack_from('<10i', data, offset+68)
        yield (name(data[offset+4:offset+68]), name(data[offset+sh:offset+sh+64]),
               np.frombuffer(data, '<i2', frames*n*4, offset+xyz).reshape(frames, n, 4),
               np.frombuffer(data, '<f4', n*2, offset+st).reshape(n, 2),
               np.frombuffer(data, '<i4', count*3, offset+tri))
        offset += end


def sockets(data, keep):
    """tag -> frames x 12 floats, origin then rows."""
    frames, count = struct.unpack_from('<2i', data, 76)
    at = struct.unpack_from('<i', data, 96)[0]
    out = {}
    for i in range(count):
        key = name(data[at+i*112:at+i*112+64])
        if key in TAGS:
            rows = [struct.unpack_from('<12f', data, at+(f*count+i)*112+64) for f in keep]
            out[TAGS.index(key)+1] = np.array(rows, '<f4')
    return out


def planar(array):
    a = np.ascontiguousarray(array)
    raw = a.view('u1').reshape(*a.shape, a.itemsize)
    return b''.join(raw[..., i].tobytes() for i in range(a.itemsize))


def pack(models):
    """Time deltas per vertex: x, y, z low bytes, high bytes, then normals."""
    out = []
    for points in models:
        xyz = np.diff(points[:, :, :3], axis=0, prepend=np.zeros_like(points[:1, :, :3])).astype('<i2')
        out.append(planar(xyz.transpose(2, 1, 0)))
        n = np.ascontiguousarray(points[:, :, 3]).view('u1').reshape(*points.shape[:2], 2)
        if len(points) > 1:
            n = ((n.astype(int)+2) >> 2 << 2).astype('u1')
        out.append(np.diff(n, axis=0, prepend=np.zeros_like(n[:1])).transpose(2, 1, 0).tobytes())
    return compact.encode(b''.join(out))


def animations(files, model):
    """Kept frame lists of lower and upper, and (first,count,loop,fps) by part."""
    base = f'models/players/{model}/'
    cfg = read(files, base+'animation.cfg').decode('latin1')
    rows = [tuple(map(int, m)) for m in re.findall(r'(?m)^\s*(\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)', cfg)]
    names = ('BOTH_DEATH1 BOTH_DEAD1 BOTH_DEATH2 BOTH_DEAD2 BOTH_DEATH3 BOTH_DEAD3 TORSO_GESTURE '
             'TORSO_ATTACK TORSO_ATTACK2 TORSO_DROP TORSO_RAISE TORSO_STAND TORSO_STAND2 LEGS_WALKCR '
             'LEGS_WALK LEGS_RUN LEGS_BACK LEGS_SWIM LEGS_JUMP LEGS_LAND LEGS_JUMPB LEGS_LANDB '
             'LEGS_IDLE LEGS_IDLECR LEGS_TURN').split()
    table = dict(zip(names, rows))
    skip = table['LEGS_WALKCR'][0]-table['TORSO_GESTURE'][0]
    parts = []
    out = {}
    for part, prefix in (('lower', 'LEGS_'), ('upper', 'TORSO_')):
        total = struct.unpack_from('<i', read(files, base+part+'.md3'), 76)[0]
        keep = []
        for key in ANIMS:
            if not key.startswith(('BOTH_', prefix)):
                continue
            first, count, loop, fps = table[key]
            if prefix == 'LEGS_' and key.startswith(prefix):
                first -= skip
            keep.extend(min(f, total-1) for f in range(first, first+max(1, abs(count))))
        if prefix == 'TORSO_':
            first, count, loop, fps = table['TORSO_GESTURE']
            taunt = [min(f, total-1) for f in range(first, first+max(1, abs(count)))]
            keep.extend(taunt)
        keep = sorted(set(keep))
        for key in ANIMS:
            if key.startswith(prefix) or (key.startswith('BOTH_') and prefix == 'LEGS_'):
                first, count, loop, fps = table[key]
                if key.startswith('LEGS_'):
                    first -= skip
                out[key] = [keep.index(min(first, total-1)), max(1, abs(count)), loop, fps or 1]
            if key.startswith('BOTH_') and prefix == 'TORSO_':
                first = min(table[key][0], total-1)
                assert keep.index(first) == out[key][0], (model, key)
        parts.append(keep)
    head = re.search(r'headoffset\s+(\S+)\s+(\S+)\s+(\S+)', cfg)
    steps = re.search(r'footsteps\s+(\w+)', cfg)
    sex = re.search(r'(?m)^\s*sex\s+(\w)', cfg)
    extra = [*(map(float, head.groups()) if head else (0, 0, 0)),
             'default normal boot flesh mech energy'.split().index(steps[1].lower())-1 if steps else 0,
             'mfn'.index(sex[1].lower()) if sex else 0, int('fixedlegs' in cfg), int('fixedtorso' in cfg),
             # The gesture: first frame, count and speed in one number a float holds exactly.
             parts[1].index(taunt[0]) | len(taunt) << 12 | (fps or 1) << 18]
    return parts, [out[k] for k in ANIMS], extra


def roster(files):
    icons = {}
    for path in files:
        m = re.match(r'models/players/([^/]+)/icon_([^/]+)\.tga$', path)
        if m:
            icons.setdefault(m[1], []).append(m[2])
    order = HIDDEN+sorted(set(icons)-set(HIDDEN))
    return [(m, sorted(icons[m])) for m in order]


def save(job):
    key, image, out = job
    small = max(image.size) <= 64
    image.save(out/(key+'.avif'), quality=94 if small else 84, speed=4, max_threads=1, subsampling='4:4:4')


def blob(job):
    path, models = job
    path.write_bytes(pack(models))


def patched():
    """The 1.32 point release replaces a few effects of the retail discs."""
    files, shaders = (dict(d) for d in archives('q3', False))
    for path in sorted((Path.home()/'.cache/uplink-fun/packer/q3-132').glob('pak*.pk3')):
        z = ZipFile(path)
        for key in z.namelist():
            files[canonical(key)] = z, key
            if key.lower().startswith('scripts/') and key.lower().endswith('.shader'):
                text = re.sub(r'/\*.*?\*/|//[^\n]*', '', z.read(key).decode('latin1').lower(), flags=re.S)
                for m in re.finditer(r'([^\s{}]+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}', text):
                    shaders[canonical(m[1])] = m[2]
    return files, shaders


def main(root):
    files, shaders = patched()
    out = root/'files/arena'
    out.mkdir(parents=True, exist_ok=True)
    programs = Programs(files, shaders)
    sprites = [programs.shader(s) for s in SPRITES]
    models, table, sockets_, uvs, indices = [], [], [], [], []
    blobs = []

    def add(ident, group, base, data, keep, skin=None, geometry=None):
        """Append one model record. Shared geometry is reused by every skin."""
        rows = list(surfaces(data))
        if geometry is None:
            empty = [np.zeros((max(keep)+1, 0, 4), '<i2')], [np.zeros((0, 2), '<f4')]
            points = np.concatenate([r[2] for r in rows] or empty[0], 1)[keep]
            uv = np.concatenate([r[3] for r in rows] or empty[1]).copy()
            starts, at = [], 0
            for shader_name, r in zip([r[1] for r in rows], rows):
                first = sum(map(len, indices))
                tri = r[4]
                flags = programs.shaders[programs.shader(shader_name)][2] if skin is None else 0
                if flags & 4:  # centre each quad; the normal slot holds its corner
                    points = points.copy()
                    for q in range(0, len(r[3]), 4):
                        quad = points[0, at+q:at+q+4, :3].astype(float)
                        centre = quad.mean(0)
                        radius = np.linalg.norm(quad[0]-centre)*.707/64
                        points[:, at+q:at+q+4, :3] = np.rint(centre)
                        points[:, at+q:at+q+4, 3] = [int(radius*32)*4+c for c in range(4)]
                        uv[at+q:at+q+4] = [[0, 0], [1, 0], [1, 1], [0, 1]]
                    tri = np.array([[q, q+1, q+3, q+3, q+1, q+2] for q in range(0, len(r[3]), 4)]).ravel()
                indices.append(tri.astype('<u2'))
                starts.append((at, len(r[3]), first, len(tri)))
                at += len(r[3])
            tags = sockets(data, keep)
            tag_at = [0]*5
            for t, rows_ in tags.items():
                tag_at[t-1] = sum(map(len, sockets_))+1
                sockets_.append(rows_)
            geometry = (base, points, sum(map(len, uvs)), starts, tag_at)
            uvs.append(uv.astype('<f4'))
        base, points, uv_at, starts, tag_at = geometry
        first = len(table)
        for r, s in zip(rows, starts):
            shader = r[1] if skin is None else skin.get(r[0], '')
            if not shader or 'nodraw' in shader:
                continue
            table.append([*s, programs.shader(shader)])
        models.append([ident, group, len(points), points.shape[1], base, uv_at, first, len(table)-first, *tag_at])
        return geometry

    actor = Actor('q3')
    group0, at = [], 0
    for ident, path in missing_models(files):
        data = read(files, path)
        frames = struct.unpack_from('<i', data, 76)[0]
        g = add(ident, 0, at, data, list(range(frames)))
        group0.append(g[1])
        at += g[1].shape[0]*g[1].shape[1]
    blobs.append((out/'p0.lzma', group0))
    people, anims = [], []
    ident = 0
    for k, (model, skins) in enumerate(roster(files), 1):
        base = f'models/players/{model}/'
        keep, rows, extra = animations(files, model)
        anims.append((rows, extra))
        geometry, at, group = {}, 0, []
        data = {p: read(files, base+p+'.md3') for p in ('lower', 'upper', 'head')}
        for skin in skins:
            ident += 1
            people.append((k, model, skin))
            for p, part in enumerate(('lower', 'upper', 'head')):
                path = f'{base}{part}_{skin}.skin'
                if path not in files:
                    path = f'{base}{part}_default.skin'
                frames = keep[p] if p < 2 else [0]
                g = add(1000+4*ident+p, k, at, data[part], frames, actor.skin(path), geometry.get(part))
                if part not in geometry:
                    geometry[part] = g
                    group.append(g[1])
                    at += g[1].shape[0]*g[1].shape[1]
        blobs.append((out/f'p{k}.lzma', group))
    # Resolve image runs now that every shader is known.
    runs, stages = [], []
    for frames, row in programs.stages:
        stages.append([len(runs), *row])
        runs.extend(frames)
    f = lambda rows, n: np.array(rows, '<f4').reshape(-1, n).tobytes()
    header = struct.pack('<4s11I', b'UQ3M', len(models), len(table), len(programs.shaders), len(stages), len(runs),
                         sum(map(len, sockets_)), sum(map(len, uvs)), sum(map(len, indices)),
                         len(sprites), len(anims), len(people))
    body = b''.join([
        header, f(models, 13), f(table, 5), f(programs.shaders, 10), f(stages, 37), f(runs, 1),
        np.concatenate(sockets_).astype('<f4').tobytes(), np.concatenate(uvs).tobytes(),
        f(sprites, 1), b''.join(f(rows, 4)+f(extra, 8) for rows, extra in anims),
        f([p[0] for p in people], 1), np.concatenate(indices).tobytes()])
    # Raw on disk: the pack compresses it, and opening a map only copies it.
    (out/'models.bin').write_bytes(body)
    (out/'models.lzma').unlink(missing_ok=True)
    (out/'images.txt').write_text(''.join(k+'\n' for k in programs.images))
    faces = root/'files/faces/0'
    faces.mkdir(parents=True, exist_ok=True)
    for i, (_, model, skin) in enumerate(people, 1):
        picture(files, f'models/players/{model}/icon_{skin}.tga').save(faces/f'{i}.png')
    (out/'people.txt').write_text(''.join(f'{m}\t{s}\n' for _, m, s in people))
    with ProcessPoolExecutor(2) as pool:
        list(pool.map(blob, blobs))
        list(pool.map(save, [(k, im, out) for k, im in programs.jobs if not (out/(k+'.avif')).exists()]))
    for path in out.glob('*.avif'):
        if path.stem not in programs.images:
            path.unlink()
    sizes = {s: sum(p.stat().st_size for p in out.glob(s)) for s in ('*.avif', 'p*.lzma', 'models.bin')}
    print(len(models), 'models', len(people), 'skins', len(programs.images), 'images', sizes)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
