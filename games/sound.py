"""Sound for the shipping tree, at half the bits of the authored bank and the same level in every band."""
import struct
import subprocess

import effects


def _crc(b):
    c = 0
    for x in b:
        c = (c<<8 & 0xffffffff) ^ TABLE[(c>>24) ^ x]
    return c


TABLE = []
for i in range(256):
    r = i << 24
    for _ in range(8): r = (r<<1 ^ 0x04c11db7 if r & 0x80000000 else r<<1) & 0xffffffff
    TABLE.append(r)


def _ogg(channels, packets, frames, skip=312):
    """Just enough Ogg for a decoder to read packets the bank keeps bare."""
    out = bytearray()
    def page(data, flags, grain, seq):
        lace = []
        for p in data: lace += [255]*(len(p)//255)+[len(p)%255]
        h = struct.pack('<4sBBqIIIB',b'OggS',0,flags,grain,1,seq,0,len(lace))+bytes(lace)+b''.join(data)
        out.extend(h[:22]+struct.pack('<I',_crc(h))+h[26:])
    page([b'OpusHead'+struct.pack('<BBHIhB',1,channels,skip,48000,0,0)],2,0,0)
    page([b'OpusTags'+struct.pack('<II',0,0)],0,0,1)
    for i, p in enumerate(packets):
        last = i == len(packets)-1
        page([p],4 if last else 0,frames+skip if last else (i+1)*960,i+2)
    return bytes(out)


def _encode(name, args, data, channels, rate):
    """Low delay keeps Opus on its transform coder. Below about 52 kbit/s the other modes
    lose 1 to 3.5 dB across the middle of the band. Its shorter lead is made up with silence."""
    ogg = subprocess.run(['ffmpeg','-v','error',*args,'-i','-','-map_metadata','-1','-ar','48000','-ac',str(channels),'-af','aresample=48000,adelay=192S:all=1',
        '-c:a','libopus','-application','lowdelay','-b:a',rate,'-vbr','on','-compression_level','10','-threads','1','-f','opus','-'],input=data,capture_output=True,check=True).stdout
    head = ogg.index(b'OpusHead')+10
    if struct.unpack_from('<H',ogg,head)[0] != 120: raise ValueError(f'{name}: unexpected lead')
    return effects.encode(name,ogg[:head]+struct.pack('<H',312)+ogg[head+2:])


def records(b):
    i = 0
    while i < len(b):
        start = i
        w, channels, frames, n = struct.unpack_from('<BBIH',b,i); i += 8
        name = b[i:i+w].decode(); i += w
        packets = []
        for _ in range(n):
            k, = struct.unpack_from('<H',b,i); packets.append(b[i+2:i+2+k]); i += 2+k
        yield name, channels, frames, packets, b[start:i]


def bank(b, rate=40):
    from concurrent.futures import ThreadPoolExecutor
    def one(r):
        name, channels, frames, packets, whole = r
        if sum(map(len,packets))*8*48000/frames < 1200*rate*channels: return whole
        new = _encode(name,['-f','ogg'],_ogg(channels,packets,frames),channels,f'{rate*channels*3//4 if channels == 2 else rate}k')
        w, c, f, n = struct.unpack_from('<BBIH',new)
        if c != channels or f != frames: return whole
        return min(new,whole,key=len)
    with ThreadPoolExecutor(6) as pool: return b''.join(pool.map(one,records(b)))


def wave(b):
    """UTS1: rate, frames, sample bytes, the other chunks, then one record of the bank format."""
    at, other, data, fmt = 12, b'', None, None
    while at+8 <= len(b):
        kind, n = struct.unpack_from('<4sI',b,at)
        body = b[at+8:at+8+n]
        if kind == b'data': data = body
        elif kind == b'fmt ': fmt = struct.unpack_from('<HHIIHH',body)
        elif kind in (b'cue ',b'smpl'): other += b[at:at+8+n+(n&1)]
        at += 8+n+(n&1)
    code, channels, rate, _, stride, bits = fmt
    if code != 1 or channels != 1 or bits not in (8,16): return b
    frames = len(data)//stride
    raw = b[:12]+struct.pack('<4sIHHIIHH',b'fmt ',16,1,1,rate,rate*stride,stride,bits)+struct.pack('<4sI',b'data',frames*stride)+data[:frames*stride]
    new = b'UTS1'+struct.pack('<IIHI',rate,frames,stride,len(other))+other+_encode('a',['-f','wav'],raw,1,'32k')
    return min(new,b,key=len)
