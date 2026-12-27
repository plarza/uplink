"""What players meet in a GoldSrc map.

The compiler keeps every model three times: drawn (hull 0, what shots meet) and grown by a
standing and by a crouching player (hulls 1 and 3). Only those two know the mapper's clip
brushes, and only the first knows what one walks through. Each solid cell of the two is
written as a brush, shrunk so that Terrain.sweep, which grows it by the player again, meets
the cell itself. Cells of one posture say nothing about the other, hence the two marks.
"""
import struct

import numpy as np

SHOTS, STANDING, LOW = 6, 1, 8  # STOPS_SHOT | STOPS_MISSILE, STOPS_BODY and STOPS_LOW in wire/game_move.blood
REACH = 16.0


def split(faces, n, d):
    """One convex solid, a list of (normal, distance, corners), cut by a plane: what is behind and in front."""
    back, front, seam = [], [], []
    for m, e, ring in faces:
        side = ring @ n - d
        if side.max() <= 0.01:
            back.append((m, e, ring))
            continue
        if side.min() >= -0.01:
            front.append((m, e, ring))
            continue
        after, beyond = np.roll(ring, -1, 0), np.roll(side, -1)
        a, b = [], []
        for p, q, s, t in zip(ring, after, side, beyond):
            if s <= 0.01:
                a.append(p)
            if s >= -0.01:
                b.append(p)
            if (s < -0.01 and t > 0.01) or (s > 0.01 and t < -0.01):
                x = p + (q - p) * (s / (s - t))
                a.append(x)
                b.append(x)
                seam.append(x)
            elif abs(s) <= 0.01:
                seam.append(p)
        if len(a) > 2:
            back.append((m, e, np.array(a)))
        if len(b) > 2:
            front.append((m, e, np.array(b)))
    if len(seam) > 2:
        seam = np.array(seam)
        u = np.cross(n, (0, 0, 1) if abs(n[2]) < .9 else (1, 0, 0))
        v, c = np.cross(n, u), seam.mean(0)
        order = np.argsort(np.arctan2((seam - c) @ v, (seam - c) @ u))
        lid = seam[order]
        lid = lid[np.r_[True, np.abs(np.diff(lid, axis=0)).max(1) > 1e-3]]
        if len(lid) > 2:
            back.append((n, d, lid))
            front.append((-n, -d, lid[::-1]))
    return back if len(back) > 3 else None, front if len(front) > 3 else None


def cube(lo, hi):
    faces = []
    for a in range(3):
        for sign, at in ((-1., lo[a]), (1., hi[a])):
            n = np.zeros(3)
            n[a] = sign
            u, v = [k for k in range(3) if k != a]
            ring = np.zeros((4, 3))
            ring[:, a] = at
            ring[:, u] = (lo[u], hi[u], hi[u], lo[u])
            ring[:, v] = (lo[v], lo[v], hi[v], hi[v])
            faces.append((n, sign * at, ring))
    return faces


def cells(planes, clips, head, lo, hi):
    """Every solid cell of one hull inside the map's box."""
    todo, out = [(head, cube(lo, hi))], []
    while todo:
        node, solid = todo.pop()
        if solid is None:
            continue
        if node < 0:
            if node == -2:
                out.append(solid)
            continue
        plane, ahead, behind = clips[node]
        n, d = planes[plane, :3].astype(float), float(planes[plane, 3])
        side = [(ring @ n - d) for _, _, ring in solid]
        if max(s.max() for s in side) <= 0.01:
            todo.append((behind, solid))
        elif min(s.min() for s in side) >= -0.01:
            todo.append((ahead, solid))
        else:
            back, front = split(solid, n, d)
            todo += (behind, back), (ahead, front)
    return out


def walls(lump, things):
    """[(mark, brush records)] of the models in `things`, each a number and where it stands."""
    planes = np.frombuffer(lump(1), '<f4').reshape(-1, 5)[:, :4]
    clips = list(struct.iter_unpack('<ihh', lump(9)))
    models = list(struct.iter_unpack('<9f7i', lump(14)))
    result = []
    for mark, hull, tall in (STANDING, 1, 72.), (LOW, 3, 36.):
        out = bytearray()
        for k, at in things:
            model, at = models[k], np.array(at, float)
            for solid in cells(planes, clips, model[9+hull], np.array(model[:3])-64, np.array(model[3:6])+64):
                corners = np.concatenate([ring for _, _, ring in solid])
                low, high = corners.min(0), corners.max(0)
                if (high-low < .1).any():
                    continue
                faces = [(np.eye(3)[a]*s, s*(high if s > 0 else low)[a]) for a in range(3) for s in (1., -1.)]
                faces += [(n, d) for n, d, _ in solid if np.abs(n).max() < 1-1e-6]
                out += struct.pack('<I', len(faces))
                for n, d in faces:
                    # From the middle of the player to the feet, then back in by the sides.
                    d += n @ at - tall/2*n[2] - REACH*(abs(n[0])+abs(n[1])) - tall*max(0., -n[2])
                    out += struct.pack('<4f', *n, d)
        result.append((mark, bytes(out)))
    return result
