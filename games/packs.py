"""Build the one pack of all four games: ./build.sh packs [--as-is]

1. Every generator converts the originals in ~/Downloads/games. What changed lands in the authored tree.
2. squeeze.py turns the authored tree into the shipping one, scripts/archive/codec/upa.c into fun.upa.
3. The client's own unpacker opens it again and check.py reads every file.

Only then dist/ gets fun.upa, the unpacked copy in unified/ and the server's maps, and the client's catalog
the new size and digest. The same input gives the same archive, byte for byte. Nothing is published.

The working data is in ~/.cache/uplink-fun/packer:
    Games                 the authored tree: exact geometry, pictures as AVIF
    build/server/Games    the server's half of the same bakes
    sources               the lossless picture behind each AVIF, sources.json maps one to the other
    cache                 the last encoded picture banks
    q3-132                pak5 to pak8 of the Quake III 1.32 point release
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

import check
import compact
import effects
import sound
import stamp

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = Path.home()/'.cache/uplink-fun/packer'
# Each writes OUT/files/<path> as it lies under Games, and OUT/sounds with sounds.tsv for the shared bank.
GENERATORS = dict(q3models='', etpack='', characters='files', q3sounds='', effects='', tfcpack='', cspack='', csmenupack='', csvoices='files',
                  arms='files', q3pack='', q3steel='', sky='files/sky')


def generate(work):
    """Run everything at once, but leave cores to the rest of the Mac."""
    keep = work/'keep'
    # sitecustomize.py keeps the lossless picture behind every AVIF.
    env = dict(os.environ,PYTHONPATH=str(HERE/'keep'),KEEP=str(keep),PYTHONDONTWRITEBYTECODE='1')
    def run(job):
        name, sub = job
        out = work/name
        target = out/sub
        target.mkdir(parents=True)
        start = time.monotonic()
        done = subprocess.run(['nice','-n','15',sys.executable,HERE/f'{name}.py',target],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        if done.returncode: raise RuntimeError(f'{name}.py failed:\n{done.stdout[-1200:]}')
        print(f'{name} {time.monotonic()-start:.0f} s',flush=True)
        return out
    with ThreadPoolExecutor(1) as maps, ThreadPoolExecutor(3) as pool:
        baked = maps.submit(run,('maps',''))
        return [*pool.map(run,GENERATORS.items())], baked.result(), keep


def put(source, dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    part = dest.with_name('.new-'+dest.name)
    shutil.copyfile(source,part)
    part.replace(dest)


def pictures(table, bank):
    """The digest behind every reference of a material table, row by row."""
    out = []
    for row in table.read_text().splitlines():
        for ref in row.split('\t'):
            span = re.fullmatch(r'@(\d+):(\d+)',ref)
            if span:
                at, n = map(int,span.groups())
                out.append(hashlib.sha256(bank[at:at+n]).digest())
            else:
                path = table.parent/(ref+'.avif')
                out.append(hashlib.sha256(path.read_bytes()).digest() if path.is_file() else ref)
        out.append(None)
    return out


def land(new, games, bank=b''):
    """Take the files whose content changed, one rename each."""
    count = 0
    for path in sorted(p for p in new.rglob('*') if p.is_file()):
        rel = path.relative_to(new)
        old = next((q for q in (games/rel,games/f'{rel}.lzma') if q.exists()),None)
        if path.name == 'materials.tsv':
            if old and pictures(path,b'') == pictures(old,bank): continue
            for ref in set(path.read_text().split()): put(path.parent/(ref+'.avif'),games/rel.parent/(ref+'.avif'))
        elif path.suffix == '.avif' and rel.parts[0] != 'arena': continue   # its table brings it
        elif old and compact.read(path) == compact.read(old): continue
        put(path,games/rel)
        if old and old != games/rel: old.unlink()
        count += 1
    return count


def clips(drops, games):
    """Encode the generators' sounds. A clip replaces the one of its name."""
    rows = [(d,*r.split('\t')[:2]) for d in drops if (d/'sounds.tsv').exists() for r in (d/'sounds.tsv').read_text().splitlines()]
    def one(row):
        drop, name, loop = row
        return name, bytes(effects.encode(name,subprocess.check_output(['ffmpeg','-v','error','-i',drop/'sounds'/(name+'.wav'),'-map_metadata','-1','-ar','48000',
            '-c:a','libopus','-b:a','128k' if loop != '-' else '64k','-threads','1','-f','opus','-'])))
    bank = games/'effects.z'
    kept = {r[0]:r[4] for r in sound.records(bank.read_bytes())} if bank.exists() else {}
    with ThreadPoolExecutor(6) as pool: made = dict(pool.map(one,rows))
    fresh = [k for k,v in made.items() if kept.get(k) != v]
    if fresh:
        part = bank.with_name('.new-effects')
        part.write_bytes(b''.join((kept|made).values()))
        part.replace(bank)
    return len(fresh)


def lossless(keep, sources):
    """keep/<sha of the AVIF>.is names the PNG it was made from."""
    listing = sources/'sources.json'
    known = json.loads(listing.read_text()) if listing.exists() else {}
    found = {f.stem:f.read_text() for f in keep.glob('*.is')}
    sources.mkdir(exist_ok=True)
    for name in set(found.values()):
        if not (sources/f'{name}.png').exists(): (keep/f'{name}.png').replace(sources/f'{name}.png')
    if any(known.get(k) != v for k,v in found.items()):
        part = listing.with_name('.new-sources')
        part.write_text(json.dumps(known|found))
        part.replace(listing)


def prune(games):
    """Pictures named by content stay behind when the content changes."""
    skies = {f.read_text().split()[2] for f in games.glob('sky/*.sky')}
    arena = set((games/'arena/images.txt').read_text().split())
    gone = [f for f in games.glob('sky/*.rgba*') if f.name.split('.')[0] not in skies]+[f for f in games.glob('arena/*.avif') if f.stem not in arena]
    for f in gone: f.unlink()
    return len(gone)


def convert(data, work):
    drops, baked, keep = generate(work)
    games, server = data/'Games', data/'build/server/Games'
    games.mkdir(parents=True,exist_ok=True)
    bank = (games/'textures.bin').read_bytes() if (games/'textures.bin').exists() else b''
    changed = {d.name:land(d/'files',games,bank) for d in drops if (d/'files').is_dir()}
    changed['maps'] = land(baked/'Games',games,bank)
    changed['server'] = land(baked/'server/Games',server)
    changed['clips'] = clips(drops,games)
    changed['removed'] = prune(games)
    lossless(keep,data/'sources')
    print('changed:',', '.join(f'{k} {n}' for k,n in changed.items() if n) or 'nothing',flush=True)


def publish(work, dist, server, digest, size):
    dist.mkdir(parents=True,exist_ok=True)
    maps = work/'server/Games'
    shutil.copytree(server,maps)
    stamp.stamp(maps,work/'fun.upa')
    for source, dest in ((work/'unpacked',dist/'unified'),(work/'server',dist/'server')):
        if dest.exists(): dest.rename(work/f'old-{dest.name}')
        source.rename(dest)
    for name in ('upa','fun.upa'): (work/name).replace(dist/name)
    if dist != ROOT/'dist': return
    catalog = ROOT/'client/game_pack_catalog.blood'
    text = catalog.read_text()
    now = re.sub(r'\("fun\.upa", *\d+, *"[0-9a-f]{64}"\)',f'("fun.upa", {size}, "{digest}")',text)
    if now != text: catalog.write_text(now); print('the client now asks for this pack: publish it under a new PACK_TAG with the next release')


def main():
    parser = argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--as-is',action='store_true',help='pack the authored tree as it is, without running the generators')
    parser.add_argument('--data',type=Path,default=DATA,help='working data')
    parser.add_argument('--dist',type=Path,default=ROOT/'dist',help='where the finished pack goes')
    parser.add_argument('--host',default='192.168.6.11',help='Linux machine that encodes the pictures, empty for this one')
    args = parser.parse_args()
    data, dist = args.data.resolve(), args.dist.resolve()
    if shutil.disk_usage(data).free < 4<<30: raise SystemExit('less than 4 GB free')
    server = data/'build/server/Games'
    archive = ROOT/'scripts/archive'
    with TemporaryDirectory(dir=data,prefix='work-') as tmp:
        work = Path(tmp)
        tools = ThreadPoolExecutor(2)
        packer = tools.submit(subprocess.run,['cc','-w','-O2','-o',work/'pack',archive/'codec/upa.c','-lm'],check=True)
        opener = tools.submit(subprocess.run,[archive/'tool.sh',work/'upa'],check=True)
        if not args.as_is: convert(data,work/'made')
        check.walls(data/'Games',server)
        subprocess.run([sys.executable,HERE/'squeeze.py',data/'Games',work/'ship/Games','--sources',data/'sources','--kept',data/'cache',
                        *(['--host',args.host] if args.host else [])],check=True)
        packer.result(); opener.result()
        subprocess.run([work/'pack',work/'ship',work/'fun.upa'],check=True)
        (work/'unpacked').mkdir()
        subprocess.run([work/'upa','--unpack',work/'fun.upa',work/'unpacked'],check=True)
        check.check(work/'upa',work/'ship/Games',work/'unpacked/Games',server)
        size = (work/'fun.upa').stat().st_size
        digest = hashlib.sha256((work/'fun.upa').read_bytes()).hexdigest()
        publish(work,dist,server,digest,size)
    print(f'{dist/"fun.upa"} {size} bytes sha256 {digest}')


if __name__ == '__main__':
    main()
