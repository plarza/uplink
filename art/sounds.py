"""Packs the sounds the app plays, from art/sounds, into client/res/sounds.z: for each its name, its channels, how many samples it has,
and its packets of Opus. Run: python3 art/sounds.py (needs ffmpeg)"""
import glob, os, re, struct, subprocess, wave
here = os.path.dirname(os.path.abspath(__file__))
code = ''.join(open(f).read() for f in glob.glob(f'{here}/../client/*.blood')).replace('${how}', 'moved') + ''.join(open(f).read() for f in glob.glob(f'{here}/../client/*.blood')).replace('${how}', 'switched')
def packets(ogg):
    at, out, part = 0, [], b''
    while at < len(ogg):
        n = ogg[at + 26]; lace = ogg[at + 27:at + 27 + n]; p = at + 27 + n
        for l in lace:
            part += ogg[p:p + l]; p += l
            if l < 255: out.append(part); part = b''
        at = p
    return out[2:]
o = b''; n = 0
for f in sorted(glob.glob(f'{here}/sounds/*.wav')):
    name = os.path.basename(f)[:-4]
    if f'"{name}"' not in code: continue
    w = wave.open(f); long = round(w.getnframes() * 48000 / w.getframerate())
    ps = packets(subprocess.run(['ffmpeg', '-v', 'error', '-i', f, '-ac', str(w.getnchannels()), '-ar', '48000', '-c:a', 'libopus', '-b:a', '160k' if w.getnchannels() == 2 else '96k', '-frame_duration', '20', '-f', 'ogg', '-'], capture_output=True, check=True).stdout)
    o += struct.pack('<BBIH', len(name), w.getnchannels(), long, len(ps)) + name.encode() + b''.join(struct.pack('<H', len(p)) + p for p in ps); n += 1
open(f'{here}/../client/res/sounds.z', 'wb').write(o); print(n, 'sounds,', len(o), 'bytes')
