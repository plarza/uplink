"""The sounds client/game_cs_events.blood names, and when a gun in hand makes them.

Run python games/csvoices.py OUT for OUT/voices/cs.z. It also rewrites
client/game_cs_handling.blood from the events in the retail view models.
"""
from concurrent.futures import ThreadPoolExecutor
import re
import struct
import subprocess
import sys
from pathlib import Path

import effects
from goldactors import GUNS, ROOT

MOD = ROOT/'cs16/cstrike'
CLIENT = Path(__file__).resolve().parents[1]/'client'
SEQUENCES = {b'draw': 0, b'draw_unsil': 1, b'shoot1': 2, b'add_silencer': 3, b'detach_silencer': 4}


def moves(name):
    """(sequence label, tick, sample) of every sound event of a view model."""
    data = (MOD/f'models/v_{name}.mdl').read_bytes()
    n, table = struct.unpack_from('<ii', data, 164)
    for i in range(n):
        seq = table+176*i
        label = data[seq:seq+32].split(b'\0')[0]
        fps, = struct.unpack_from('<f', data, seq+32)
        count, first = struct.unpack_from('<ii', data, seq+48)
        for j in range(count):
            frame, kind, _, sample = struct.unpack_from('<iii64s', data, first+76*j)
            if kind == 5004:
                yield label, round(frame*128/fps), sample.split(b'\0')[0].decode().removesuffix('.wav')


def handling():
    rows, reloads, names = [], [], set()
    for w, gun in enumerate(GUNS[1], 1):
        clips = {}
        for label, tick, sample in moves(gun[2:]):
            if not any((MOD.parent/mod/f'sound/{sample}.wav').exists() for mod in ('cstrike', 'valve')):
                continue
            names.add(sample)
            if label in SEQUENCES:
                rows.append((w, SEQUENCES[label], tick, sample))
            elif label in (b'reload', b'insert'):
                clips[len(clips)+1] = sample
        if gun == 'p_xm1014' and not clips:
            clips = {1: 'weapons/reload1'}
        for k, sample in clips.items():
            names.add(sample)
            reloads.append(f'        ({w},{k}) => "{sample}",')
    # The server drops events whose file is missing the same way, in order.
    body = '\n'.join(f'    ({w},{what},{tick},"{sample}"),' for w, what, tick, sample in rows)
    (CLIENT/'game_cs_handling.blood').write_text(f'''namespace uplink

// Generated from Studio event 5004 of the view models by games/csvoices.py:
// weapon, what it does (see CsEars.handle), server ticks into it, the file.
const CS_HANDLING: [(u8,u8,u32,str); {len(rows)}] = [
{body}
]

fn cs_reload_clip(w: u8, event: u16) -> str {{
    match (w,event) {{
''' + '\n'.join(reloads) + '''
        _ => "",
    }
}
''')
    return names


def spoken():
    """Every file the event layer can ask for, its choices spelled out."""
    text = ''.join((CLIENT/f).read_text().split('\ntest ')[0] for f in ('game_cs_events.blood', 'game_cs_input.blood'))
    names = set()
    # What doors and breaking things say comes from the map, see worldmovers.knocks.
    for clip in re.findall(r'"((?:weapons|player|debris|items|common)/[^"]*)"', text):
        if clip.startswith('debris/bust'):
            continue
        stem = re.sub(r'\$\{.*?\}|\$\w+', '*', clip)
        folder = [p for mod in ('valve', 'cstrike') for p in (MOD.parent/mod/'sound').glob(stem+'.wav')]
        found = {p.relative_to(p.parents[1]).with_suffix('').as_posix() for p in folder}
        if '*' in stem:
            found = {f for f in found if re.fullmatch(re.escape(stem).replace(r'\*', r'\d')if 'pl_*' not in stem else r'player/pl_(metal|dirt|duct|grate|tile|slosh|snow|step|wade|ladder)[1-5]', f)}
        if not found:
            raise ValueError(clip)
        names |= found
    return names


def main(out):
    around = {p.relative_to(p.parents[1]).with_suffix('').as_posix() for mod in ('valve', 'cstrike') for k in ('doors/doormove', 'doors/doorstop', 'debris/bust')
              for p in (MOD.parent/mod/'sound').glob(k+'*.wav')}
    names = sorted(handling() | spoken() | around)
    def clip(name):
        src = next(p for mod in ('cstrike', 'valve') if (p := MOD.parent/mod/f'sound/{name}.wav').exists())
        return subprocess.check_output(['ffmpeg', '-v', 'error', '-i', src, '-map_metadata', '-1', '-ar', '48000', '-ac', '1',
                                        '-c:a', 'libopus', '-b:a', '64k', '-threads', '1', '-f', 'opus', '-'])
    with ThreadPoolExecutor(8) as pool:
        blob = b''.join(effects.encode('cs/'+name, data) for name, data in zip(names, pool.map(clip, names)))
    (out/'voices').mkdir(parents=True, exist_ok=True)
    (out/'voices/cs.z').write_bytes(blob)
    print(len(names), 'sounds', len(blob), 'bytes')


if __name__ == '__main__':
    main(Path(sys.argv[1]))
