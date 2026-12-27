"""Transform Studio bone-local boxes into the same eight samples as goldmotion."""
import struct
import numpy as np
from goldactors import ROOT, load
from goldmotion import skeleton, sequence


def bake():
    out = bytearray()
    for idx, name in enumerate("terror urban leet gsg9 arctic sas guerilla gign".split()):
        data = (ROOT / f"cs16/cstrike/models/player/{name}/{name}.mdl").read_bytes()
        h = struct.unpack_from("<18i", data, 140)
        seq = {data[i:i+32].split(b"\0")[0].decode().lower(): i
               for i in range(h[7], h[7]+176*h[6], 176)}
        rest = np.concatenate([v[:, :3] for _, v in load(1, name, True)])
        lo, hi = rest.min(0), rest.max(0)
        origin = (lo+hi)/2
        origin[2] = lo[2]
        scale = 64/(hi[2]-lo[2])
        fire = "ref_shoot_carbine" if idx % 2 else "ref_shoot_ak47"
        for clip, label in enumerate(("idle1", "run", "jump", fire)):
            frames = skeleton(data, h, *sequence(data, h, seq[label], clip < 2))
            for frame in frames:
                for j in range(h[4]):
                    bone, group, *bounds = struct.unpack_from("<ii6f", data, h[5]+32*j)
                    low, high = np.array(bounds).reshape(2,3)
                    mat = frame[bone,:3]
                    center = (mat @ [*((high+low)/2),1]-origin)*scale
                    axes = mat[:,:3].T*((high-low)*scale/2)[:,None]
                    out.extend(struct.pack("<I12f", group, *center, *axes.flat))
    return out
