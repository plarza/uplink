"""Checks of a finished pack, made with the client's own decoders."""
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

import compact
import stamp

SHAPES = (b'UTM1',b'UTH1',b'UTP1',b'UTK1',b'UTA1')


def tag(path):
    with path.open('rb') as f: return f.read(4)


def files(tree):
    return {p.relative_to(tree) for p in tree.rglob('*') if p.is_file()}


def shape(tool, source, out):
    return subprocess.run([tool,'--shape',source,out],capture_output=True).returncode == 0


def maps(tree):
    return sorted((d for d in tree.iterdir() if d.name.isdigit()),key=lambda d:int(d.name))


def walls(games, server):
    """Client and server must be baked together: the same collision on every map."""
    a, b = ([d.name for d in maps(t)] for t in (games,server))
    if a != b: raise ValueError(f'client and server hold different maps: {sorted(set(a)^set(b))}')
    with ThreadPoolExecutor(6) as pool:
        bad = [m for m,fine in zip(a,pool.map(lambda m:compact.read(games/m/'collision.bin.lzma') == (server/m/'collision.bin').read_bytes(),a)) if not fine]
    if bad: raise ValueError(f'client and server collision differ on {bad}')


def same(tool, ship, unpacked):
    """What came out of the archive is what went in. Clips are expanded at install, exactly as the decoder gives them."""
    names = files(ship)
    bad = sorted(map(str,names^files(unpacked)))
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(6) as pool:
        def one(job):
            i, r = job
            x, y = (ship/r).read_bytes(), (unpacked/r).read_bytes()
            if x[:4] not in (b'UTK1',b'UTA1'): return x == y
            out = Path(tmp)/str(i)
            return shape(tool,ship/r,out) and y == b'UTR1'+out.read_bytes()
        both = sorted(names&files(unpacked))
        bad += [str(r) for r,fine in zip(both,pool.map(one,enumerate(both))) if not fine]
    if bad: raise ValueError(f'the archive changed {bad[:8]}')
    return len(names)


def decodes(tool, games):
    """Every picture and every shape opens."""
    bank = (games/'textures.bin').read_bytes()
    spans = set()
    for table in games.rglob('materials.tsv'):
        for ref in table.read_text().split():
            found = re.fullmatch(r'@(\d+):(\d+)',ref)
            if not found: raise ValueError(f'{table}: {ref}')
            spans.add(tuple(map(int,found.groups())))
    if any(at+n > len(bank) for at,n in spans): raise ValueError('a table points outside textures.bin')
    data, rows, shapes = bytearray(bank), [f'{at} {n}' for at,n in sorted(spans)], []
    plain = []
    for f in sorted(p for p in games.rglob('*') if p.is_file()):
        kind = tag(f)
        if kind == b'UTXI':
            blob = f.read_bytes()[4:]
            rows.append(f'{len(data)} {len(blob)}'); data += blob
        elif kind in SHAPES: shapes.append(f)
        elif kind == b'UTR1': plain.append(f)
        elif f.suffix == '.lzma': raise ValueError(f'{f} is not coded')
        elif f.suffix in ('.avif','.png','.rgba'): raise ValueError(f'{f} is not coded')
    for m in maps(games):
        for name in ('mesh','collision'):
            if m/f'{name}.bin.lzma' not in shapes: raise ValueError(f'{m.name}: {name} is not coded')
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp/'bank').write_bytes(data)
        lanes = [rows[i::6] for i in range(6)]
        for i, lane in enumerate(lanes): (tmp/f'{i}.txt').write_text('\n'.join(lane)+'\n')
        with ThreadPoolExecutor(6) as pool:
            done = list(pool.map(lambda i:subprocess.run([tool,'--pictures',tmp/'bank',tmp/f'{i}.txt'],capture_output=True,text=True),range(6)))
            if any(d.returncode for d in done): raise ValueError('pictures do not decode: '+' '.join(d.stderr for d in done)[:400])
            good = list(pool.map(lambda job:shape(tool,job[1],tmp/f'{job[0]}.out'),enumerate(shapes)))
            def whole(job):
                out = tmp/f'{job[0]}.raw'
                fine = shape(tool,job[1],out) and out.read_bytes() == compact.restore(job[1].read_bytes()[4:])
                out.unlink(missing_ok=True)
                return fine
            good += pool.map(whole,enumerate(plain))
    shapes += plain
    bad = [str(f.relative_to(games)) for f,fine in zip(shapes,good) if not fine]
    if bad: raise ValueError(f'shapes and resources do not decode: {bad[:8]}')
    return len(spans), len(rows)-len(spans), len(shapes)


def records(data):
    words, out, at = np.frombuffer(data,'<u4'), [], 0
    while at < len(words):
        n = int(words[at])
        out.append(data[4*at+4:4*at+4+16*n]); at += 1+4*n
    return out


def marker(planes):
    """Four times the plane 0 0 1 at 65536 and more: not a wall but a number for the game."""
    if len(planes) != 64: return False
    p = np.frombuffer(planes,'<f4').reshape(4,4)
    return bool((p == p[0]).all() and tuple(p[0,:3]) == (0,0,1) and p[0,3] >= 65536)


def markers(tool, games, server):
    """Packing may move a plane a little. Marker records stay as they are, in the same place."""
    def one(m):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'c'
            if not shape(tool,m/'collision.bin.lzma',out): return m.name, 0
            a, b = records((server/m.name/'collision.bin').read_bytes()), records(out.read_bytes())
        if [len(x) for x in a] != [len(x) for x in b]: return m.name, 0
        marks = [marker(x) for x in a]
        if marks != [marker(x) for x in b] or any(x != y for x,y,k in zip(a,b,marks) if k): return m.name, 0
        return None, sum(marks)
    with ThreadPoolExecutor(6) as pool: found = list(pool.map(one,maps(games)))
    bad = [name for name,_ in found if name]
    if bad: raise ValueError(f'client and server walls do not match on {bad}')
    return sum(n for _,n in found)


def check(tool, ship, unpacked, server):
    jobs = (lambda:same(tool,ship,unpacked), lambda:decodes(tool,unpacked), lambda:markers(tool,unpacked,server), lambda:stamp.pair(server,unpacked))
    with ThreadPoolExecutor(4) as pool: count, (bank, loose, shapes), marks, pair = [f.result() for f in [pool.submit(j) for j in jobs]]
    if pair: raise ValueError(pair)
    print(f'{count} files the same after unpacking, {bank} bank pictures, {loose} picture files and {shapes} shapes and resources decode, {marks} markers in place on {len(maps(server))} maps',flush=True)
