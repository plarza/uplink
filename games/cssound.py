"""Generate the CS reload event clock and additional indexed effects.

Run python games/cssound.py dist/Games/sounds/cs /tmp/cs-effects.z
and append the result once to Games/effects.z in the staging tree.
"""
from pathlib import Path
import struct
import sys
from effects import encode
from goldactors import ROOT, GUNS


def events(name):
    model = (ROOT/'cs16/cstrike/models'/f'v_{name}.mdl').read_bytes()
    n, table = struct.unpack_from('<ii', model, 164)
    for i in range(n):
        seq = table + i*176
        label = model[seq:seq+32].split(b'\0')[0]
        if label not in (b'reload', b'insert'):
            continue
        fps, = struct.unpack_from('<f', model, seq+32)
        count, first = struct.unpack_from('<ii', model, seq+48)
        for j in range(count):
            frame, kind, _, sample = struct.unpack_from('<iii64s', model, first+j*76)
            if kind == 5004:
                yield round(frame*128/fps), sample.split(b'\0')[0].decode().removesuffix('.wav')
        if name == 'xm1014' and count == 0:
            yield 0, 'weapons/m3_insertshell'


def generate(source, dest):
    clips = dict(head='player/headshot1', helmet='player/bhit_helmet-1',
                 loud2='weapons/usp_unsil-1', loud4='weapons/m4a1_unsil-1')
    for w, name in [(2,'usp'),(4,'m4a1')]:
        for action in ['on','off']:
            clips[f'{action}{w}'] = f'weapons/{name}_silencer_{action}'
    rows = []
    for w, model in enumerate(GUNS[1],1):
        cues = list(events(model[2:]))
        if not cues:
            continue
        assert len(cues) < 8
        row = '0'
        for index, (tick, sample) in enumerate(cues,1):
            clips[f'r{w}_{index}'] = sample
            row = f'if age >= {tick} {{ {index} }} else {{ {row} }}' if tick else str(index)
        rows.append(f'        {w} => {row},')
    dest.write_bytes(b''.join(encode('fx1_'+k,(source/(v+'.opus')).read_bytes()) for k,v in clips.items()))
    clock = Path(__file__).resolve().parents[1]/'server/game_sim_cs_events.blood'
    clock.write_text('''namespace uplinkd

// Generated from Studio event 5004 by games/cssound.py. Age is in server ticks.
fn cs_reload_event(w: u8, age: u64) -> u16 {
    match w {
''' + '\n'.join(rows) + '''
        _ => 0,
    }
}
''')


if __name__ == '__main__':
    generate(Path(sys.argv[1]),Path(sys.argv[2]))
