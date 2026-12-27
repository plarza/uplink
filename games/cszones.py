"""CS movement cells and server-only bullet surfaces from BSP30 hull zero."""
import json
import struct
from pathlib import Path


def bsp(path):
    if not path.parent.name.isdecimal():
        return None
    rows = Path(__file__).with_name("maps.tsv").read_text().splitlines()
    name = next((s.split()[2] for s in rows if s.split()[0] == path.parent.name), None)
    if not name:
        return None
    for mod in ("cs16/cstrike", "retail/cs16/client-v25/cstrike") if int(path.parent.name) < 768 else ("tfc/tfc",):
        file = Path.home()/"Downloads/games"/mod/"maps"/(name+".bsp")
        if file.exists():
            raw = memoryview(file.read_bytes())
            return [raw[i:i+n] for i,n in struct.iter_unpack("<ii",raw[4:124])]
    return None


def volume(data,kind,lo,hi,planes=()):
    if len(lo) != 3 or len(hi) != 3 or not all(
        -(1 << 20) <= x < y <= 1 << 20 for x,y in zip(lo,hi)
    ):
        raise ValueError("Invalid CS movement bounds")
    data.extend(struct.pack("<I6f", kind | len(planes)<<8, *lo, *hi))
    for plane in planes:
        data.extend(struct.pack("<4f", *plane))


def liquid(data,lumps,model,origin,forced=0):
    # A BSP leaf's integer bounds are conservative. Clip to every path
    # plane as well, including non-axial pool walls and sloping bottoms.
    root = struct.unpack_from("<i",lumps[14],model*64+36)[0]
    stack = [(root,())]
    while stack:
        index, planes = stack.pop()
        if index >= 0:
            plane, front, back = struct.unpack_from("<ihh",lumps[5],index*24)
            x,y,z,d = struct.unpack_from("<4f",lumps[1],plane*20)
            d += x*origin[0]+y*origin[1]+z*origin[2]
            stack.append((front,(*planes,(-x,-y,-z,-d))))
            stack.append((back,(*planes,(x,y,z,d))))
            continue
        content,*limits = struct.unpack_from("<i4x6h",lumps[10],(~index)*28)
        if forced and content == -2:
            content = forced
            bounds = struct.unpack_from("<6f",lumps[14],model*64)
        elif content == -3 or -14 <= content <= -9:
            bounds = limits
        else:
            continue
        lo = [a+b-1 for a,b in zip(bounds,origin)]
        hi = [a+b+1 for a,b in zip(bounds[3:],origin)]
        volume(data,1 if content == -3 else -content-7,lo,hi,planes)


def encode_zones(path):
    data = bytearray()
    lumps = bsp(path)
    if lumps:
        liquid(data,lumps,0,(0,0,0))
    for ent in json.loads(path.read_bytes()):
        kind = ent.get("classname")
        skin = int(ent.get("skin") or 0)
        wet = kind == "func_water" or (kind == "func_door" and (skin == -3 or -14 <= skin <= -9))
        if (kind != "func_ladder" and not wet) or ent.get("notfree") == "1":
            continue
        if not ent.get("mins") or not ent.get("maxs"):
            continue
        lo,hi = (tuple(map(float,ent[k].split())) for k in ("mins","maxs"))
        if wet and lumps and ent.get("model","").startswith("*"):
            start = len(data)
            origin = tuple(map(float,ent.get("origin","0 0 0").split()))
            liquid(data,lumps,int(ent["model"][1:]),origin,skin if -14 <= skin <= -9 else -3)
            if len(data) > start:
                continue
        volume(data,int(wet),lo,hi)
    return data


def surfaces(path):
    lumps = bsp(path)
    if not lumps:
        return b""
    tags = {}
    tfc = int(path.parent.name) >= 768
    for mod in ("tfc/valve",) if tfc else ("cs16/valve","cs16/cstrike"):
        for line in (Path.home()/f"Downloads/games/{mod}/sound/materials.txt").read_bytes().splitlines():
            fields = line.split()
            if len(fields) >= 2 and len(fields[0]) == 1:
                tags[fields[1][:12].lower()] = fields[0].upper()
    textures = lumps[2]
    kinds = []
    for i in range(struct.unpack_from("<i",textures)[0]):
        pos = struct.unpack_from("<i",textures,4+i*4)[0]
        name = bytes(textures[pos:pos+16]).split(b"\0")[0].lower()
        if name[:1] in (b"+",b"-"):
            name = name[2:]
        kinds.append(tags.get(name.lstrip(b"{!~ ")[:12],b"C"))
    info = [k for k, in struct.iter_unpack("<32xi4x",lumps[6])]
    edges = list(struct.iter_unpack("<HH",lumps[12]))
    points = list(struct.iter_unpack("<3f",lumps[3]))
    sides = [s for s, in struct.iter_unpack("<i",lumps[13])]
    data = bytearray()
    for plane,_,first,n,tex in struct.iter_unpack("<HhiHH8x",lumps[7]):
        kind = kinds[info[tex]]
        if kind not in ((b"M",b"G",b"V",b"T",b"D",b"S") if tfc else (b"M",b"W",b"G",b"V",b"T",b"P",b"Y")) or n < 3:
            continue
        coords = list(zip(*(points[edges[abs(i)][i<0]] for i in sides[first:first+n])))
        wall = struct.unpack_from("<4f",lumps[1],plane*20)
        data.extend(struct.pack("<I10f",kind[0],*map(min,coords),*map(max,coords),*wall))
    return data
