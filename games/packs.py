"""Bake all four titles into one deterministic content tree for the Blood archiver."""
import argparse
import hashlib
import filecmp
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor

from check_packs import check
import characters
import compact
import effects
import handovers

ROOT = Path(__file__).resolve().parents[1]


def extras(raw, out):
    jobs = []
    for table in raw.glob('actors/*/*/materials.tsv'):
        folder = table.parent
        dst = out / folder.relative_to(raw)
        dst.mkdir(parents=True)
        for kind, name in ((32,'mesh'),(6,'motion')):
            src = folder/(name+'.bin.lzma')
            if src.exists():
                jobs.append((src,dst/src.name,None,kind))
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(compact.compress, jobs))
    for file in raw.glob('hud/*.rgba'):
        dst = out/'hud'/(file.name+'.lzma')
        dst.parent.mkdir(exist_ok=True)
        compact.compress((file,dst,None,4))


def build(maps, root, raw, extra, dest, optimized, arms):
    files = {}
    bank = bytearray()
    lookup = {}
    encoded = {}
    replacements = 0
    shared = (root/'textures.bin').read_bytes()
    def ref(blob):
        nonlocal replacements
        key = hashlib.sha256(blob).digest()
        if key not in lookup:
            if optimized:
                candidate = optimized/(key.hex()+'.avif')
                if candidate.is_file() and candidate.stat().st_size < len(blob):
                    blob = candidate.read_bytes()
                    replacements += 1
            final = hashlib.sha256(blob).digest()
            if final not in encoded:
                encoded[final] = f'@{len(bank)}:{len(blob)}'
                bank.extend(blob)
            lookup[key] = encoded[final]
        return lookup[key]
    def model(src, baked):
        rel = baked.relative_to(root if baked.is_relative_to(root) else extra)
        for path in baked.iterdir():
            if path.name == 'materials.tsv': continue
            files[str(rel/path.name)] = path.read_bytes()
        def material(stem):
            if stem.startswith('@'):
                i,n = map(int,stem[1:].split(':'))
                blob = shared[i:i+n]
                if len(blob)!=n: raise ValueError(stem)
            else:
                blob = (src/(stem+'.avif')).read_bytes()
            return ref(blob)
        lines = ['\t'.join(material(s) for s in row.split('\t'))
                 for row in (src/'materials.tsv').read_text().splitlines()]
        files[str(rel/'materials.tsv')] = ('\n'.join(lines)+'\n').encode()
    for ident, _, _ in maps:
        model(root/ident, root/ident)
        sky = root/'sky'/(ident+'.sky')
        for file in [sky, sky.with_suffix('.params'), sky.parent/(sky.read_text().split()[2]+'.rgba.lzma')]:
            files['sky/'+file.name] = file.read_bytes()
    for game in range(4):
        for tree in [root,extra]:
            for folder in sorted((tree/'actors'/str(game)).glob('*')):
                model(folder if tree==root else raw/folder.relative_to(tree), folder)
        for portrait in (raw/'faces'/str(game)).glob('*.png'):
            files[f'faces/{game}/'+portrait.name] = portrait.read_bytes()
        hud = f'hud/{game}.rgba.lzma'
        files[hud] = ((extra if game==3 else root)/hud).read_bytes()
    files['textures.bin'] = bytes(bank)
    files['effects.z'] = b''.join(effects.encode(k,(ROOT/'dist/Games/sounds'/g/(s+'.opus')).read_bytes())
                                  for k,g,s in effects.entries())
    print(replacements, 'optimized replacements', flush=True)
    for overlay in arms:
        if not (overlay/'actors').is_dir():
            raise ValueError(f'Expected Games directory with actors: {overlay}')
        for path in sorted(overlay.rglob('*')):
            if path.is_symlink(): raise ValueError(path)
            if path.is_file():
                name = str(path.relative_to(overlay))
                if name in files and name != 'hud/1.rgba.lzma': raise ValueError(name)
                files[name] = path.read_bytes()
    for name, data in sorted(files.items()):
        path = dest/'Games'/name
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
    print(len(files), 'files',len(encoded),'textures',len(bank),'texture bytes',sum(map(len,files.values())),'total bytes',flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--characters',type=Path)
    parser.add_argument('--optimized',type=Path)
    parser.add_argument('--arms',type=Path,action='append',default=[],help='Additional Games tree, repeatable')
    parser.add_argument('--hud',type=Path,action='append',default=[],help='Replacement N.rgba.lzma, repeatable')
    parser.add_argument('--cs-effects',type=Path)
    parser.add_argument('--visual',type=Path,help='Source-matched sky, geometry and motion overlay')
    parser.add_argument('--full',action='store_true',help='Require all first-person rigs and extra audio')
    parser.add_argument('--sources',type=Path,help='Pictures from before AVIF, with sources.json')
    parser.add_argument('--stage-only',action='store_true')
    args=parser.parse_args()
    if args.optimized and not args.optimized.is_dir():
        parser.error(f'Missing optimized texture directory: {args.optimized}')
    dest = ROOT/'dist/unified'
    maps = [line.split() for line in (ROOT/'games/maps.tsv').read_text().splitlines()]
    with TemporaryDirectory(dir=ROOT/'dist') as tmp:
        raw = args.characters or Path(tmp)/'source'
        if not args.characters: characters.main(raw)
        extra = Path(tmp)/'compact'
        extras(raw/'Games',extra)
        staged = Path(tmp)/'tree'
        build(maps,ROOT/'dist/compact/Games',raw/'Games',extra,staged,args.optimized,args.arms)
        for hud in args.hud:
            if hud.name not in {f'{i}.rgba.lzma' for i in range(4)}:
                raise ValueError(hud)
            (staged/'Games/hud'/hud.name).write_bytes(hud.read_bytes())
        if args.cs_effects:
            with (staged/'Games/effects.z').open('ab') as bank:
                bank.write(args.cs_effects.read_bytes())
        if args.visual:
            visual = Path(tmp)/'visual'
            stage = runpy.run_path(str(ROOT/'scripts/archive/stage_visual.py'))['stage']
            stage(staged,args.visual,visual,['sky','mesh','motion'])
            staged = visual
        handovers.generate(staged/'Games', Path.home()/'.cache/uplink-fun/inputs')
        if not args.stage_only:
            check(staged,args.full)
            authored, staged = staged, Path(tmp)/'ship'
            squeeze = [sys.executable,ROOT/'games/squeeze.py',authored/'Games',staged/'Games']
            subprocess.run(squeeze+(['--sources',args.sources] if args.sources else []),check=True)
            tool = Path(tmp)/'upa'
            archive = Path(tmp)/'fun.upa'
            subprocess.run([ROOT/'scripts/archive/pack.sh','--build',tool],check=True)
            subprocess.run([ROOT/'scripts/archive/pack.sh',staged,archive],check=True)
            extracted = Path(tmp)/'unpacked'
            extracted.mkdir()
            subprocess.run([tool,'--unpack',archive,extracted],check=True)
            def inventory(tree):
                return {p.relative_to(tree) for p in tree.rglob('*') if p.is_file()}
            names = inventory(staged)
            if inventory(extracted) != names or any(
                    not filecmp.cmp(staged/p, extracted/p, shallow=False) for p in names):
                raise ValueError('Native archive round trip failed')
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            size = archive.stat().st_size
            catalog = Path(tmp)/'game_pack_catalog.blood'
            catalog.write_text(
                '/// Generated by games/packs.py. One verified archive for all of Fun.\nnamespace uplink\n\n'
                'const PACK_TAG: str = "fun-v2"\n'
                f'const PACK: (str,u64,str) = ("fun.upa", {size}, "{digest}")\n')
        if dest.exists(): dest.rename(Path(tmp)/'previous')
        staged.rename(dest)
        if not args.stage_only:
            tool.replace(ROOT/'dist/upa')
            archive.replace(ROOT/'dist/fun.upa')
            catalog.replace(ROOT/'client/game_pack_catalog.blood')
            print('fun.upa',size,digest)


if __name__=='__main__':
    main()
