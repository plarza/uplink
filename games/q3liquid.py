"""Store convex liquid brushes directly from the world submodel of each retail BSP."""
from pathlib import Path
import struct
import idworld

def brushes(bsp):
    def lump(i):
        at,n=struct.unpack_from('<II',bsp,8+i*8)
        return memoryview(bsp)[at:at+n]
    planes,sides,solids,shaders=lump(2),lump(9),lump(8),lump(1)
    start,count=struct.unpack_from('<II',lump(7),32)
    out=bytearray()
    for i in range(start,start+count):
        side,n,shader=struct.unpack_from('<III',solids,i*12)
        contents=struct.unpack_from('<I',shaders,shader*72+68)[0]&56
        if not contents: continue
        out.extend(struct.pack('<II',contents,n))
        for j in range(side,side+n):
            plane=struct.unpack_from('<I',sides,j*8)[0]
            out.extend(planes[plane*16:plane*16+16])
    return bytes(out)

def sidecar(name,*folders):
    """Client prediction and the server both swim, so both get the file."""
    out=brushes(idworld.read(idworld.archives('q3',False)[0],'maps/'+name+'.bsp'))
    for folder in folders:
        if out: (Path(folder)/'q3-liquid.bin').write_bytes(out)
    return len(out)

def export(root):
    for line in Path(__file__).with_name('maps.tsv').read_text().splitlines():
        index,game,name=line.split()[:3]
        if game!='q3': continue
        folder=root/index
        folder.mkdir(exist_ok=True,parents=True)
        print(index,name,sidecar(name,folder))

if __name__=='__main__':
    import sys
    export(Path(sys.argv[1]))
