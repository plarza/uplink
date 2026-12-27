"""Turn an authored Games tree into the shipping one: every picture becomes a UTX
image that shares one set of tables, sound becomes Opus, unread files are left out.

squeeze.py GAMES OUT [--sources DIR...]   authored tree, new folder, pre-AVIF PNGs named by AVIF sha256
"""
import argparse, hashlib, io, json, lzma, math, os, re, shutil, struct, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from PIL import Image
import relight
import sound
from compact import restore

HERE = Path(__file__).resolve().parent
CODEC = HERE.parent/'scripts/archive/codec'
REF = re.compile(r'@(\d+):(\d+)')
# Quantiser steps are 2^((q-16)/8). Lightmaps, skies and art get no grain. Light is coded as its square root:
# it multiplies the walls, so what counts is the error against its own brightness.
LIGHT, GOLD, SKY, ART, HUD, NEAR, FAR, WALL = 33, 30, 28, 36, 27, 37, 42, 44
# Maps seen from above, stretched over the screen: joints between flagstones blur from 40 on.
PLAN = 38
# How many steps finer a picture gets each time its darkness doubles.
LIFT = 4


def pixels(blob):
    im = Image.open(io.BytesIO(blob))
    a = np.asarray(im.convert('RGBA' if im.mode in ('P','LA','PA','RGBA') or 'transparency' in im.info else 'RGB'))
    return opaque(a)


def opaque(a):
    return np.ascontiguousarray(a[:,:,:3] if a.shape[2] == 4 and a[:,:,3].min() == 255 else a)


def name(table, stem):
    """A table names a span of the bank or a loose file beside it."""
    return stem if stem.startswith('@') else str((table.parent/(stem+'.avif')).resolve())


def density(games):
    """Smallest texels per world unit at which each picture covers a good share of its area."""
    found = {}
    for table in games.glob('[0-9]*/materials.tsv'):
        size = {}
        rows = [name(table,r.split('\t')[0]) for r in table.read_text().splitlines()]
        v = np.frombuffer(restore(lzma.decompress((table.parent/'mesh.bin.lzma').read_bytes())),'<f4').reshape(-1,8)
        ids = v[:,7].view('<u4')[::3]
        p, uv = v[:,:3].reshape(-1,3,3).astype('f8'), v[:,3:5].reshape(-1,3,2).astype('f8')
        a, b = p[:,1]-p[:,0], p[:,2]-p[:,0]
        c, d = uv[:,1]-uv[:,0], uv[:,2]-uv[:,0]
        area = np.bincount(ids,np.linalg.norm(np.cross(a,b),axis=1),len(rows))
        span = np.bincount(ids,np.abs(c[:,0]*d[:,1]-c[:,1]*d[:,0]),len(rows))
        for r, s, u in zip(rows,area,span):
            if s > 0 and u > 0: found.setdefault(r,[]).append((s,u/s))
    return {k: min(u for s,u in v if s >= max(v)[0]*.125) for k,v in found.items()}


class Bank:
    def __init__(self): self.items, self.keys = [], {}
    def add(self, a, q, grain=0, keep=0):
        key = hashlib.sha256(struct.pack('<4I',*a.shape,keep)+a.tobytes()).hexdigest()[:32]
        if key in self.keys:
            it = self.items[self.keys[key]]; it[1] = min(it[1],q); it[2] &= grain
        else:
            self.keys[key] = len(self.items); self.items.append([a,q,grain,keep])
        return self.keys[key]
    def encode(self, work, host, kept=None):
        seen = hashlib.sha256((CODEC/'utx.c').read_bytes())
        with (work/'c.raw').open('wb') as raw, (work/'c.idx').open('w') as idx:
            at = 0
            for i,(a,q,g,k) in enumerate(self.items):
                raw.write(a.tobytes()); seen.update(a.tobytes()+struct.pack('<4I',a.shape[1],q,g,k)); print(i,a.shape[1],a.shape[0],a.shape[2],at,q,g|k<<1,file=idx); at += a.nbytes
                self.items[i][0] = None
        # The same pictures under the same rules give the same bank.
        old = kept/seen.hexdigest() if kept else None
        flags = '-O3 -ffast-math'
        if old and old.is_dir():
            for f in ('c.utx','c.out'): shutil.copyfile(old/f,work/f)
            print('picture bank kept from an earlier round',flush=True)
        elif host:
            where = 'uplink-fun/utx/squeeze'
            subprocess.run(['ssh',host,f'mkdir -p {where}'],check=True)
            subprocess.run(['rsync','-q',str(work/'c.idx'),str(CODEC/'utx.c'),f'{host}:{where}/'],check=True)
            subprocess.run(f"zstd -q -3 -T4 -c '{work/'c.raw'}' | ssh {host} 'zstd -q -d -f -o {where}/c.raw'",shell=True,check=True)
            subprocess.run(['ssh',host,f'cd {where} && $(ls -d /nix/store/*gcc-wrapper-15*/bin/gcc | head -1) {flags} -march=native -o utx utx.c -lm -lpthread && rm -f c.utx && OUT=c.utx nice -n 19 ./utx c.idx c.raw -1 - 12 3 > c.out && rm -f c.raw'],check=True)
            subprocess.run(['rsync','-q',f'{host}:{where}/c.utx',f'{host}:{where}/c.out',str(work)+'/'],check=True)
        else:
            subprocess.run(['cc',*flags.split(),'-o',work/'utx',CODEC/'utx.c','-lm'],check=True)
            with (work/'c.out').open('w') as out:
                subprocess.run(['nice','-n','19',work/'utx','c.idx','c.raw','-1','-',str(os.cpu_count()),'3'],cwd=work,env=dict(os.environ,OUT='c.utx'),stdout=out,check=True)
        if old and not old.is_dir():
            old.mkdir(parents=True)
            for f in ('c.utx','c.out'): shutil.copyfile(work/f,old/f)
            for d in sorted(kept.iterdir(),key=lambda d:-d.stat().st_mtime)[2:]: shutil.rmtree(d)
        data = (work/'c.utx').read_bytes()
        spans = [tuple(map(int,r.split()[3:5])) for r in (work/'c.out').read_text().splitlines()]
        self.head = data[:min(at for n,at in spans)]
        self.blobs = [data[at:at+n] for n,at in spans]


def geometry(tool, tmp, f, raw=None):
    raw = raw or restore(lzma.decompress(f.read_bytes()))
    a, b, c = (tmp/f'{f.parent.name}-{f.name}.{k}' for k in 'abc')
    a.write_bytes(raw)
    subprocess.run([tool,f.name[0],a,b,c],check=True)
    back = c.read_bytes()
    if f.name[0] == 'm':
        x, y = (np.frombuffer(z,'<f4').reshape(-1,8) for z in (raw,back))
        far = np.abs(x[:,:7]-y[:,:7]).max(0)
        if (x[:,7].view('<u4') != y[:,7].view('<u4')).any() or (far[:3] > .02).any() or (far[3:5] > .0005).any() or (far[5:] > .0001).any():
            raise ValueError(f'{f}: {far}')
    else:
        # Same hulls, same planes. Facets of curves are rebuilt from their triangle, so slivers may turn a little.
        x, y = (np.frombuffer(z,'<u4') for z in (raw,back))
        if len(x) != len(y): raise ValueError(f)
        at, starts = 0, []
        n = x.tolist()
        while at < len(n): starts.append(at); at += 1+4*n[at]
        if (x[starts] != y[starts]).any(): raise ValueError(f'{f}: hulls differ')
        keep = np.ones(len(x),bool); keep[starts] = False
        p, q = (z[keep].view('<f4').reshape(-1,4).astype(float) for z in (x,y))
        flat = np.repeat(x[starts] != 5,x[starts])   # a facet's distance is measured at its corners, by utg itself
        if np.abs(p[:,:3]-q[:,:3]).max() > .0101 or (flat.any() and np.abs(p[flat,3]-q[flat,3]).max() > .02): raise ValueError(f'{f}: planes moved')
    out = b.read_bytes()
    if len(out) < 24: raise ValueError(f'{f}: nothing was coded')
    for p in (a,b,c): p.unlink()
    return out


def motion(tool, tmp, games, f):
    """Vertex animation of one arena character. The model table knows each part's frames and vertices."""
    m = (games/'arena/models.bin').read_bytes()
    count, = struct.unpack_from('<I',m,4)
    rows = [tuple(map(int,struct.unpack_from('<13f',m,48+52*i))) for i in range(count)]
    parts, at, group = [], 0, int(f.name[1:-5])
    while part := next((r for r in rows if r[1] == group and r[3] > 0 and r[4] == at),None):
        parts.append((max(part[2],1),part[3])); at += parts[-1][0]*part[3]
    raw = lzma.decompress(f.read_bytes())
    if at*8 != len(raw): raise ValueError(f'{f}: {at*8} bytes in the table, {len(raw)} in the file')
    a, b, c = (tmp/f'{f.name}.{k}' for k in 'abc')
    a.write_bytes(raw)
    subprocess.run([tool,'a'+','.join(f'{x},{y}' for x,y in parts),a,b,c],check=True)
    x, y, at = np.frombuffer(raw,'u1'), np.frombuffer(c.read_bytes(),'u1'), 0
    for frames, verts in parts:
        n = frames*verts
        p, q = (np.cumsum((z[at:at+3*n].astype('i4')|z[at+3*n:at+6*n].astype('i4')<<8).reshape(3,verts,frames),2).astype('<i2') for z in (x,y))
        if np.abs(p.astype(int)-q).max() > 2: raise ValueError(f'{f}: moved by more than 1/32 unit')
        at += 8*n
    return b.read_bytes()


def skeleton(tool, tmp, f):
    """Clips of rigid bones as half-float matrices: views (sixteen slots of 16 bytes ahead) and arms (four)."""
    raw = lzma.decompress(f.read_bytes())
    head, bones = (256,struct.unpack_from('<I',raw,8)[0]) if f.name == 'studio.lzma' else (64,struct.unpack_from('<I',raw,12)[0])
    a, b, c = (tmp/f'{f.parent.parent.name}{f.parent.name}{f.name}.{k}' for k in 'abc')
    a.write_bytes(raw)
    done = subprocess.run([tool,f'k{bones},{head}',a,b,c]).returncode
    if done: return b'UTR1'+raw
    x, y = (np.frombuffer(z,'<f2',offset=head).reshape(-1,3,4).astype(float) for z in (raw,c.read_bytes()))
    turn, place = np.abs(x-y)[:,:,:3].max(), np.abs(x-y)[:,:,3].max()
    if turn > .004 or place > .04 or not np.isfinite(y).all():
        print(f.parent.name,'clip kept as it is',round(turn,4),round(place,4),flush=True); return b'UTR1'+raw
    return b.read_bytes()


def dimmer(raw):
    """Character light in steps of 8 of 256, each cell's direction in steps of 8. Empty cells stay empty."""
    b = bytearray(raw)
    if raw[:4] == b'ULG1':
        fog, = struct.unpack_from('<I',raw,28)
        a = np.frombuffer(b,'u1',offset=48+48*fog).reshape(-1,8)
        dark = (a[:,3:6] == 0).all(1)
        a[:,:6] = np.minimum(255,(a[:,:6].astype(int)+4)//8*8)
        a[:,6:] = np.where(dark[:,None],0,(a[:,6:].astype(int)+4)//8*8&255)
    elif raw[:4] == b'UGL1':
        nx, ny = struct.unpack_from('<2I',raw,4)
        a = np.frombuffer(b,'u1',offset=80+4*(nx*ny+1)).reshape(-1,8)
        a[:,4:7] = np.minimum(255,(a[:,4:7].astype(int)+4)//8*8)
        d = a[:,2:4].view('i1'); d[:] = np.clip(np.rint(d/8)*8,-127,127)
    return bytes(b)


def premultiplied(raw, w, h):
    """An atlas as uploaded. Straight colour codes smaller when nothing is additive."""
    a = np.frombuffer(raw,'u1').reshape(h,w,4)
    if a[:,:,3].min() == 255: return opaque(a), 0
    if (a[:,:,:3].max(2) > a[:,:,3]).any(): return np.ascontiguousarray(a), 1
    s = a.astype(np.uint32); al = np.maximum(s[:,:,3:],1)
    s[:,:,:3] = np.minimum(255,(s[:,:,:3]*255+al//2)//al)
    return np.ascontiguousarray(s.astype('u1')), 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('games',type=Path); p.add_argument('out',type=Path)
    p.add_argument('--sources',type=Path); p.add_argument('--kept',type=Path,help='folder for the last picture banks'); p.add_argument('--host',default=os.environ.get('UTX_HOST'))
    args = p.parse_args()
    games, out = args.games, args.out
    out.mkdir(parents=True)
    source = {}
    if args.sources: source = json.loads((args.sources/'sources.json').read_text())
    def best(blob):
        name = source.get(hashlib.sha256(blob).hexdigest())
        return pixels((args.sources/(name+'.png')).read_bytes()) if name else pixels(blob)
    shared = (games/'textures.bin').read_bytes()
    dense = density(games)
    bank, uses = Bank(), {}
    tables = sorted(games.rglob('materials.tsv'))
    for t in tables:
        where = str(t.parent.relative_to(games))
        for line in t.read_text().splitlines():
            for col, s in enumerate(line.split('\t')):
                uses.setdefault(name(t,s),set()).add((col,where))
    def level(s, blob_uses, a):
        q, how = place(s,blob_uses,a.shape[1],a.shape[0])
        if how != 1: return q, how
        # The game lights walls and skins up to four times brighter. A dark picture shows its errors that much more.
        seen = a[:,:,:3].max(2)[a[:,:,3] > 0] if a.shape[2] == 4 else a[:,:,:3].max(2)
        lift = np.clip(200/max(np.percentile(seen,95),1),1,4) if seen.size else 1
        return round(max(26,q-LIFT*math.log2(lift))), how
    def place(s, blob_uses, w, h):
        if not any(c == 0 for c,_ in blob_uses):
            return (GOLD if any(d.isdigit() and int(d)//256 in (1,3) for _,d in blob_uses) else LIGHT), 4
        if any('/view' in d or '/arm' in d for _,d in blob_uses): return NEAR, 1
        if all(d.startswith('actors') for _,d in blob_uses): return FAR, 1
        k = math.sqrt(dense.get(s,4/(w*h))*w*h)
        # Fewer texels per unit means each one covers more of the screen. Clouds sit at the far end.
        return round(min(46,max(SKY,WALL+4*math.log2(max(k,.01)/2)))), int(k > .3)
    refs, files = {}, {}
    def load(s):
        if s in lit: return s, lit[s]
        if not s.startswith('@'): return s, best(Path(s).read_bytes())
        i, n = map(int,REF.fullmatch(s).groups()); return s, best(shared[i:i+n])
    listed = {str(p.resolve()) for p in games.glob('arena/*.avif')}
    skip = lambda rel: rel.parts[0] == 'images' or (rel.suffix == '.avif' and str((games/rel).resolve()) not in listed) or rel.name in ('textures.bin','preview.jpg','thumbs.lzma') or rel.parts[0] == 'gold' or rel.name.startswith('.') or rel.name == 'cs-hit.bin'
    lit, meshes = {}, {}
    def light(folder):
        rows = [name(folder/'materials.tsv',r.split('\t')[1]) for r in (folder/'materials.tsv').read_text().splitlines()]
        rgb = lambda s: best(Path(s).read_bytes() if not s.startswith('@') else shared[slice(*(lambda a,n:(a,a+n))(*map(int,REF.fullmatch(s).groups())))])[:,:,:3]
        return (folder/'mesh.bin.lzma').relative_to(games), relight.relight(restore(lzma.decompress((folder/'mesh.bin.lzma').read_bytes())),rows,rgb)
    with ThreadPoolExecutor(6) as pool:
        for rel, (mesh, made) in pool.map(light,[d for d in games.iterdir() if d.name.isdigit() and int(d.name)//256 in (1,3)]):
            if made: meshes[rel] = mesh; lit.update(made)
    print(len(lit),'light atlases repacked',flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        tool = Path(tmp)/'utg'
        subprocess.run(['cc','-w','-O2','-ffp-contract=off','-o',tool,CODEC/'utg.c','-lm'],check=True)
        work = [f for k in ('mesh','collision') for f in games.glob(f'[0-9]*/{k}.bin.lzma')]
        clips = {f.relative_to(games):motion(tool,Path(tmp),games,f) for f in sorted(games.glob('arena/p[0-9]*.lzma'))}
        with ThreadPoolExecutor(6) as pool:
            bones = dict(pool.map(lambda f:(f.relative_to(games),skeleton(tool,Path(tmp),f)),[*games.glob('actors/*/*/studio.lzma'),*games.glob('actors/*/arm*/rig.lzma')]))
        with ThreadPoolExecutor(6) as pool: shapes = dict(pool.map(lambda f:(f.relative_to(games),geometry(tool,Path(tmp),f,meshes.get(f.relative_to(games)))),work))
    print(sum(map(len,shapes.values())),'bytes of geometry',flush=True)
    with ThreadPoolExecutor(8) as pool:
        for s, a in pool.map(load,sorted(uses)):
            q, g = level(s,uses[s],a)
            refs[s] = bank.add(a,q,g)
        rest = [f for f in sorted(games.rglob('*')) if f.is_file() and not skip(f.relative_to(games))]
        for f in rest:
            rel = f.relative_to(games); top = rel.parts[0]; blob = f.read_bytes()
            if f.name == 'materials.tsv': continue
            if f.suffix == '.avif':
                files[rel] = bank.add(best(blob),NEAR,1)
            elif f.suffix == '.png' and top in ('menu','faces'):
                a = pixels(blob)
                if top == 'faces':   # photo.texture shows a centred square of 256
                    n = min(a.shape[:2]); side = min(n,256); y, x = (a.shape[0]-n)//2, (a.shape[1]-n)//2
                    a = np.asarray(Image.fromarray(a[y:y+n,x:x+n]).resize((side,side),Image.Resampling.BICUBIC))
                files[rel] = bank.add(opaque(a),ART)
            elif f.name.endswith(('.rgba','.rgba.lzma')):
                if f.suffix == '.rgba': raw = blob
                elif f.with_suffix('').exists(): continue   # a fresh plain atlas replaces the older packed one
                else: raw = restore(lzma.decompress(blob))
                plain = rel if f.suffix == '.rgba' else rel.with_suffix('')
                if top == 'et' and plain.stem.isdigit(): continue   # the chart reads the menu's copy
                if top == 'sky': w, h = shape(games,plain.stem)
                else: w = width(raw); h = len(raw)//4//w
                a, keep = premultiplied(raw,w,h)
                files[plain.with_name(plain.name+'.utx')] = bank.add(a,SKY if top == 'sky' else PLAN if f.name.startswith('overview.') else HUD,0,keep)
            elif f.name in ('mesh.bin.lzma','collision.bin.lzma') and rel.parts[0].isdigit():
                files[rel] = shapes[rel]
            elif top == 'arena' and re.fullmatch(r'p\d+\.lzma',f.name):
                files[rel] = clips[rel]
            elif rel in bones: files[rel] = bones[rel]
            elif f.name == 'lighting.lzma':
                files[rel] = b'UTR1'+dimmer(lzma.decompress(blob))
            elif f.suffix == '.lzma':
                files[rel] = b'UTR1'+lzma.decompress(blob)   # the archive's shared history does better
            elif f.suffix == '.wav' and blob[8:12] == b'WAVE' and len(blob) > 16384:
                files[rel] = sound.wave(blob)
            elif f.name == 'effects.z' or (top in ('arena','voices') and f.suffix == '.z'):
                files[rel] = sound.bank(heard(blob) if f.name == 'effects.z' else blob)
            else: files[rel] = blob
    print(len(bank.items),'pictures',flush=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        bank.encode(Path(tmp),args.host,args.kept)
    data, place = bytearray(bank.head), {}
    def spot(i):
        if i not in place:
            place[i] = f'@{len(data)}:{len(bank.blobs[i])}'; data.extend(bank.blobs[i])
        return place[i]
    for t in tables:
        rows = ['\t'.join(spot(refs[name(t,s)]) for s in line.split('\t')) for line in t.read_text().splitlines()]
        files[t.relative_to(games)] = ('\n'.join(rows)+'\n').encode()
    files[Path('textures.bin')] = bytes(data)
    kinds = {}
    for rel, v in files.items():
        blob = b'UTXI'+bank.blobs[v] if isinstance(v,int) else v
        dst = out/rel; dst.parent.mkdir(parents=True,exist_ok=True); dst.write_bytes(blob)
        k = re.sub(r'\d+','#',str(rel.parent)); k = k+'/*'+rel.suffix if rel.suffix in ('.png','.avif','.wav','.utx','.txt') else re.sub(r'\d+','#',str(rel))
        kinds[k] = kinds.get(k,0)+len(blob)
    for k, n in sorted(kinds.items(),key=lambda x:-x[1])[:24]: print(f'{n:>10} {k}')
    print(sum(kinds.values()),'bytes in',len(files),'files')


def heard(bank):
    """Quake, Counter-Strike and Fortress play their own banks. Of the older shared clips keep those the client still names."""
    code = ''.join(f.read_text() for d in ('client','wire') for f in sorted((HERE.parent/d).glob('*.blood')))
    radio = re.search(r'const CLIPS: \[str; \d+\] = \[(.*?)\]',code,re.S)
    keep = set(re.findall(r'"((?:fx|gun)[013]_\w+)"',code)) | {'fx1_'+n for n in re.findall(r'"(\w+)"',radio[1])}
    if len(keep) < 30: raise ValueError('the client names too few clips')
    return b''.join(r[4] for r in sound.records(bank) if not re.match(r'(fx|gun)[013]_',r[0]) or r[0] in keep)


def width(raw):
    """Atlases carry no size. At the right width, rows resemble their neighbours."""
    a = np.frombuffer(raw,'u1').astype('i2')
    fits = [w for w in (256,512,1024,2048) if len(raw)%(w*4) == 0 and len(raw) >= w*w]
    return min(fits,key=lambda w:float(np.abs(a[w*4:]-a[:-w*4]).mean()))


def shape(games, key):
    for f in (games/'sky').glob('*.sky'):
        w, h, k = f.read_text().split()
        if k == key: return int(w), int(h)
    raise ValueError(key)


if __name__ == '__main__':
    main()
