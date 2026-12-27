"""Merge generator output into an unpacked Games tree before archiving."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import effects


def merge(games, drops):
    bank = games/'effects.z'
    data = bytearray(bank.read_bytes())
    names = set()
    for drop in drops:
        manifest = drop/'drop.txt'
        if manifest.exists():
            for pattern in manifest.read_text().splitlines():
                if not pattern.strip(): continue
                if '..' in Path(pattern).parts: raise ValueError(pattern)
                for item in games.glob(pattern):
                    if item.is_dir(): shutil.rmtree(item)
                    else: item.unlink()
        for folder in ('files', 'Games'):
            if (drop/folder).is_dir():
                shutil.copytree(drop/folder, games, dirs_exist_ok=True)
        sounds = drop/'sounds.tsv'
        if not sounds.exists(): continue
        for row in sounds.read_text().splitlines():
            name, start, end, source = row.split('\t')
            if name in names or '..' in name or name.startswith('/'): raise ValueError(name)
            names.add(name)
            wav = drop/'sounds'/(name+'.wav')
            blob = subprocess.check_output([
                'ffmpeg','-v','error','-i',str(wav),'-map_metadata','-1','-ar','48000',
                '-c:a','libopus','-b:a','128k' if start != '-' else '64k',
                '-threads','1','-f','opus','-'])
            data.extend(effects.encode(name,blob))
    bank.write_bytes(data)


def generate(games, inputs):
    with tempfile.TemporaryDirectory() as work:
        drops = []
        for generator in ('q3pack','etpack','cspack','tfcpack'):
            if generator == 'q3pack' and (inputs/'drop/q3/sounds.tsv').is_file(): continue
            script = Path(__file__).with_name(generator+'.py')
            if script.exists():
                target = Path(work)/generator
                target.mkdir()
                subprocess.run([sys.executable,script,target],check=True)
                drops.append(target)
            elif generator == 'q3pack' and (inputs/'q3-menu').exists():
                drops.append(inputs/'q3-menu')
        drops.extend(sorted((inputs/'drop').glob('*')))
        merge(games,drops)
