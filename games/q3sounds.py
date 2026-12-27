"""Pack every Arena game sound: s0 for the world and weapons, s<k> per voice.

uv run --with numpy --with pillow games/q3sounds.py OUT
Packets use the effects.z layout, so the client decodes them the same way.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import sys

import effects
import idworld
from q3models import patched, roster

COMMON = ('weapons/', 'items/', 'misc/', 'feedback/', 'world/', 'player/footsteps/', 'movers/')


def opus(files, path):
    pcm = idworld.read(files, path)
    return subprocess.run(['ffmpeg', '-v', 'error', '-f', 'wav', '-i', '-', '-map_metadata', '-1', '-ar', '48000',
                           '-ac', '1', '-c:a', 'libopus', '-b:a', '56k', '-threads', '1', '-f', 'opus', '-'],
                          input=pcm, stdout=subprocess.PIPE, check=True).stdout


def speakers(files):
    """map name x y z global for every speaker that loops from the start."""
    for row in (Path(__file__).with_name('maps.tsv')).read_text().splitlines():
        ident, stem = row.split()[0], None
        if int(ident) >= 256:
            break
        stem = next((w for w in row.split()[1:] if f'maps/{w}.bsp' in files), None)
        if stem is None:
            stem = Path(row.split()[-1]).stem
        data = idworld.read(files, f'maps/{stem}.bsp')
        at, size = (int.from_bytes(data[8+i*4:12+i*4], 'little') for i in range(2))
        for block in re.findall(r'\{(.*?)\}', data[at:at+size].decode('latin1'), re.S):
            e = dict(re.findall(r'"([^"]*)"\s+"([^"]*)"', block))
            flags = int(e.get('spawnflags', 0))
            noise = e.get('noise', '').lower().replace('\\', '/')
            if e.get('classname') != 'target_speaker' or not flags & 1 or not noise:
                continue
            noise = re.sub(r'^sound/|\.wav$', '', noise)
            if f'sound/{noise}.wav' in files:
                yield ident, noise, *map(float, e['origin'].split()), int(bool(flags & 4))


def main(root):
    files, _ = patched()
    out = root/'files/arena'
    out.mkdir(parents=True, exist_ok=True)
    (root/'files/menu/0').mkdir(parents=True, exist_ok=True)
    rows = list(speakers(files))
    (root/'files/menu/0/speakers.txt').write_text(''.join(' '.join(map(str, r))+'\n' for r in rows))
    ambient = {r[1] for r in rows}
    groups = {0: []}
    for path in sorted(files):
        if not path.startswith('sound/') or not path.endswith('.wav'):
            continue
        key = path[6:-4]
        shared = key.startswith(COMMON) or re.fullmatch(r'player/[^/]+', key)
        if key.startswith('world/') and key not in ambient and not key.endswith(('telein', 'teleout', 'jumppad')):
            continue
        if shared or key in ambient:
            groups[0].append(key)
    for k, (model, _) in enumerate(roster(files), 1):
        found = [p[6:-4] for p in sorted(files) if re.fullmatch(f'sound/player/{model}/[^/]+\\.wav', p)]
        if found:
            groups[k] = found
    jobs = [(k, key) for k, keys in groups.items() for key in keys]
    with ThreadPoolExecutor(4) as pool:
        blobs = list(pool.map(lambda j: effects.encode('q3/'+j[1], opus(files, f'sound/{j[1]}.wav')), jobs))
    for k in groups:
        (out/f's{k}.z').write_bytes(b''.join(b for (g, _), b in zip(jobs, blobs) if g == k))
    print(len(jobs), 'sounds', sum(map(len, blobs)), 'bytes', len(rows), 'speakers')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
