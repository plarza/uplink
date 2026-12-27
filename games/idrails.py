"""What ET's scripts move: gates and levers that slide or turn, and what follows a path of splines."""
import math
import re
import struct

import numpy as np

STEP = 8.0  # units between two samples of a path


def place(e):
    return np.array(e.get("origin", "0 0 0").split(), float)


def bezier(points, t):
    points = [np.array(p, float) for p in points]
    while len(points) > 1:
        points = [a+(b-a)*t for a, b in zip(points, points[1:])]
    return points[0]


class Path:
    """Splines one after another, measured along their length as BG_BuildSplineList does."""
    def __init__(self, named, first):
        self.dots, self.nodes, at = [], {}, first
        while at in named:
            e = named[at]
            self.nodes[at] = len(self.dots)
            follow = named.get(e.get("target"))
            controls = [place(named[e[k]]) for k in ("control", "control2") if e.get(k) in named and e.get(k) != at]
            if follow is None:
                self.dots.append(place(e))
                break
            self.dots += [bezier([place(e), *controls, place(follow)], i/64) for i in range(64)]
            at = e["target"]
        self.dots = np.array(self.dots)
        self.along = np.concatenate([[0], np.linalg.norm(np.diff(self.dots, axis=0), axis=1).cumsum()])

    def node(self, name):
        return float(self.along[self.nodes[name]])

    def at(self, s):
        # Beyond either end it runs on straight.
        s = np.asarray(s, float)
        p = np.stack([np.interp(s, self.along, self.dots[:, k]) for k in range(3)], -1)
        for end, near, far in ((0, 0, 1), (self.along[-1], -1, -2)):
            out = (self.dots[near]-self.dots[far])/np.linalg.norm(self.dots[near]-self.dots[far])
            beyond = np.where(s < 0, -s, 0) if near == 0 else np.where(s > end, s-end, 0)
            p = p+beyond[..., None]*out
        return p

    def samples(self, start, end, wheels, upright):
        """x, y, z and the turn at every step: between two axles `wheels` apart."""
        s = np.arange(int(math.ceil((end-start)/STEP))+1)*STEP+start
        p = self.at(s)
        # The second axle stands where a sphere about the first meets the path.
        ahead = np.zeros_like(p)
        for i, v in enumerate(s):
            lo, hi = 0, abs(wheels)*2
            for _ in range(32):
                mid = (lo+hi)/2
                lo, hi = (mid, hi) if np.linalg.norm(self.at(v+math.copysign(mid, wheels))-p[i]) < abs(wheels) else (lo, mid)
            ahead[i] = self.at(v+math.copysign(hi, wheels))
        d = (ahead-p)*math.copysign(1, wheels)
        turn = np.degrees(np.arctan2(d[:, 1], d[:, 0]) if upright else np.arctan2(-d[:, 2], np.hypot(d[:, 0], d[:, 1])))
        return np.column_stack((p, np.degrees(np.unwrap(np.radians(turn)))))


def follow(e, part, group, path, start, end, wheels, speed, wait, initial, upright):
    """Along `path` from start to end, which are 0 and 1 of its way."""
    e.update(classname="script_path", part=part, group=str(group), speed=str(speed), wait=str(wait), initial=str(initial),
             turns="0 0 1" if upright else "0 1 0", track=path.samples(min(start, end), max(start, end), wheels, upright),
             way=(start-min(start, end), end-start))


def slide(e, part, sort, speed, wait=0, delta="0 0 0", turns="0 0 0", initial=0):
    e.update(classname="script_slide", part=part, sort=str(sort), speed=str(speed), wait=str(wait), delta=delta, turns=turns, initial=str(initial))


def garage(named):
    """Two doors of nine leaves, rolled up at the start, each on a lever."""
    for door in (1, 2):
        key, part = f"tbdoor{door}", f"garage{door}"
        path = Path(named, f"tbdrspln{door}-4")
        away = path.node(f"tbdrspln{door}-2")
        named[key+"_invtrig1"].update(classname="script_switch", part=part)
        lift = place(named[key+"_lever1_uppos"])-place(named[key+"_lever1"])
        slide(named[key+"_lever1"], part, 1, 16, delta=" ".join(f"{v:g}" for v in lift), initial=1)
        seconds = away/50
        slide(named[f"tbflywheel{door}"], part, 8, 360, turns=f"{360*seconds:g} 0 0", initial=1)
        for leaf in range(1, 10):
            e, trail = named[f"{key}-{leaf}"], 16*(9-leaf)
            follow(e, part, door, path, away+trail, trail, 16, 50, .05, 1, False)
            # It is drawn, lit and culled where it hangs at the start.
            e["origin"] = " ".join(f"{v:g}" for v in path.at(trail))


def railway(named):
    """The first tug, and the switch that shuts the track to it."""
    named["switch_invtrig1"].update(classname="script_switch", part="track")
    slide(named["switchlever"], "track", 1, 90, turns="0 90 0")
    slide(named["switchbarrier"], "track", 8, 45, turns="0 -90 0", initial=1)
    for side in ("left", "right"):
        slide(named[side+"switchrail"], "track", 32 if side == "left" else 8, 1, turns="0 0 1", initial=1)
    path = Path(named, "spln_4")
    for key in ("train1", "train1_back"):
        # From the building site, where it stands, to the depot.
        follow(named[key], "tug", 3, path, path.node("spln68"), 0, 224 if key == "train1" else -224, 200, 0, 0, True)
    named["train1"]["guard"] = (36, -44, 20, 112, 44, 112, path.node("spln23"), path.node("spln31"))


def scripted(name, entities):
    named = {e["targetname"].lower(): e for e in entities if "targetname" in e and not e["classname"].startswith("trigger_")}
    if name == "fueldump":
        garage(named)
    if name == "railgun":
        railway(named)


def hulls(lumps, solid, shaders, moving):
    """The true shape of all that a script moves: a list of brushes, each its planes, where it rests."""
    planes = np.frombuffer(lumps[2], "<f4").reshape(-1, 4)
    sides = np.frombuffer(lumps[9], "<i4").reshape(-1, 2)[:, 0]
    brushes = list(struct.iter_unpack("<3i", lumps[8]))
    out = {}
    for model, e in moving.items():
        if e["classname"] not in ("script_slide", "script_path"):
            continue
        start, size = struct.unpack_from("<2i", lumps[7], 40*model+32)
        for side, n, shader in brushes[start:start+size]:
            if n and shaders[shader][2] & solid:
                hull = planes[sides[side:side+n]].astype(float)
                hull[:, 3] += hull[:, :3] @ place(e)
                out.setdefault(model, []).append(hull)
    return out


def rows(moving, record, shapes, count):
    """Rows after all others: 20 five planes of a brush, 21 five samples of a path, 22 who drives a tug and where a switch stops it."""
    out, tracks = [], {}
    index = {model: i for i, model in enumerate(moving)}
    for model, brushes in shapes.items():
        for b, hull in enumerate(brushes):
            for i in range(0, len(hull), 5):
                part = hull[i:i+5]
                out.append(record.pack(20, len(part), b, index[model], *part.ravel(), *[0]*(20-part.size)))
    for model, e in moving.items():
        if e["classname"] != "script_path":
            continue
        tracks[model] = sum(1 for r in out if r[0] == 21)*5
        # Whole rows only, so that a sample is found by counting.
        track = np.concatenate([e["track"], np.repeat(e["track"][-1:], -len(e["track"]) % 5, 0)])
        for i in range(0, len(track), 5):
            part = track[i:i+5]
            out.append(record.pack(21, len(part), 0, index[model], *part.ravel(), *[0]*(20-part.size)))
        if "guard" in e:
            place_ = next(i for i, m in enumerate(moving.values()) if m["classname"] == "script_switch")
            out.append(record.pack(22, 0, place_, index[model], *e["guard"], *[0]*12))
    return out, tracks
