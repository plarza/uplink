#!/usr/bin/env python3
"""Frame times with 64 people fighting, offscreen at the display's own size.

The server's code runs 64 armed, running players for a while and records every
snapshot it would send. The client then receives those at 32 a second and draws
through its real path (interpolation, prediction, effects, HUD) from
inside the crowd. No window, no network.
Usage: python3 scripts/bench-crowd.py --games UNPACKED/Games [--size 2880 1864] [--maps 13 275 514 768]
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess as sp
import tempfile

ROOT = Path(__file__).resolve().parents[1]
WORLD = """
namespace uplinkd
pub fn main() -> u8 {
    provide { std.sys.Host } {
        let map = (std.num.parse_u64(std.sys.Env.var("MAP_ID") ?? "") ?? 0).to_u16()
        let s = Sim.new(map,std.sys.Env.var("WORLD_DIR") ?? "") catch { wire.Bad { why } => { std.sys.Stdio.eprintln(why); return 1 } }
        for i in 1u16..65u16 { s.join(i) }
        let out = std.bytes.Bytes.new()
        for k in 0..1792u64 {
            if k%4 == 0 {
                for i in 1..65u64 {
                    // Everybody heads for the middle of the crowd and shoots at whoever is nearest.
                    let me = s.people[i-1].b
                    let (best,far) = (0u64,1.0e12f32)
                    for j in 0..64u64 { if j != i-1 && s.people[j].p.health > 0 { let (dx,dy,dz) = (s.people[j].b.x-me.x,s.people[j].b.y-me.y,s.people[j].b.z-me.z); let d = dx*dx+dy*dy+4.0*dz*dz; if d < far { far = d; best = j } } }
                    let q = s.people[best].b
                    let yaw = std.f32.atan2(q.y-me.y,q.x-me.x)*57.29578
                    let buttons: u16 = if (k/16+i)%5 == 0 { 81 } else { 65 }
                    s.input(i.to_u16(),wire.pack(wire.GameInput { seq: k.to_u32()+1, buttons, yaw: if (k/64+i)%4 == 0 { yaw+70.0 } else { yaw } }))
                }
            }
            s.tick()
            if k >= 256 && k%4 == 3 { let f = s.snapshot(); out.push_u32_le(f.len().to_u32()); out.push_bytes(f) }
        }
        let ok = try { std.sys.Fs.write("frames.bin",std.bytes.Bytes.into_vec(move out))?; true } catch { _ => false }
        if ok { 0 } else { 1 }
    }
}
"""
MAIN = """
namespace uplink
pub fn main() -> u8 {
    provide { std.sys.Host, std.tasks.PoolTasks, mac.Sys, gamerender.Metal, gamerender.Timing } {
        let pool = mac.Sys.pool_push()
        defer mac.Sys.pool_pop(pool)
        let data = std.sys.Fs.read("frames.bin") catch { _ => return 1 }
        let map = (std.num.parse_u64(std.sys.Env.var("MAP_ID") ?? "") ?? 0).to_u16()
        let .Ok(slot) = std.hot.try_box_new_shared<MatchSlot>(MatchSlot { conn: 1, map, you: 1, dir: std.sys.Env.var("MAP_DIR") ?? "", guns: et_guns(std.sys.Env.var("MAP_DIR") ?? "", map) }) else { return 1 }
        mac.Sys.keep(mac.Sys.c_object(),MATCH_SLOT,slot,0)
        let size = gamerender.trial_size()
        let drawn = 0u64
        scope {
            let worker = fork { gamerender.benchmark(size,true) }
            let at = 0u64
            // The first is shown until the map is open.
            let due = std.sys.Clock.now()
            let turn = 0u64
            while at+4 <= data.len() {
                let n = std.bytes.load_u32_le(data,at).to_u64()
                let .Some(f) = wire.decode_frame(data[at+4..at+4+n]) else { break }
                let shown = f.players.len()
                let _ = std.hot.try_with_box_mut<MatchSlot, ()>(slot,{ mut m =>
                    m.snapshot = f.clone()
                    m.tick = f.tick; m.tick_at = std.perf.now_ns()
                    m.others.clear()
                    for p in f.players {
                        if p.id == 1 { m.local = p; m.local.seq = p.seq.wrapping_sub(8); m.active = true }
                        else if p.health > 0 && p.flags&32 == 0 { m.others.push(gamerender.Pose { x: p.x, y: p.y, z: p.z, yaw: p.yaw, pitch: p.pitch, role: if p.skin != 0 { p.skin } else { p.role }, flags: p.flags, speed: p.vx*p.vx+p.vy*p.vy }) }
                    }
                    for it in f.items { m.others.push(gamerender.Pose { x: it.x, y: it.y, z: it.z, yaw: 0.0, pitch: 0.0, kind: 1, color: 0xffffff, role: it.kind }) }
                    for q in f.shots { m.others.push(gamerender.Pose { x: q.x, y: q.y, z: q.z, yaw: 0.0, pitch: 0.0, kind: 2, color: 0xff9c24, role: q.weapon }) }
                })
                if turn == 0 { std.sys.Clock.sleep(std.time.millis(4096)); due = std.sys.Clock.now() }
                drawn = std.num.max(drawn,shown)
                turn += 1
                at += 4+n
                due += 31250000
                let now = std.sys.Clock.now()
                if due > now { std.sys.Clock.sleep(std.time.nanos(due-now)) }
            }
            mac.Sys.keep(mac.Sys.c_object(),MATCH_SLOT,0,0)
            worker.join_ok()
        }
        std.sys.Stdio.eprintln("crowd $drawn")
        let _ = std.hot.try_box_take<MatchSlot>(slot)
        0
    }
}
"""

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--games", type=Path, required=True, help="unpacked client Games")
parser.add_argument("--worlds", type=Path, default=ROOT / "dist/server/Games")
parser.add_argument("--size", nargs=2, default=("2880", "1864"))
parser.add_argument("--maps", nargs="+", default=["13", "275", "514", "768"])
parser.add_argument("--hz", default="", help="default: the display's own")
parser.add_argument("--slow", type=int, default=0, help="list this many slow frames")
parser.add_argument("--keep", type=Path, help="copy the built benchmark here")
args = parser.parse_args()
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    for folder in ("client", "server", "wire"):
        shutil.copytree(ROOT / folder, work / folder)
    shutil.copy(ROOT / "workspace.blood", work)
    blood = Path.home() / ".blood/bin/blood"
    (work / "server/main.blood").write_text(WORLD)
    sp.run([blood, "build", "uplinkd.main", "--release", "-o", "world"], cwd=work, check=True, stdout=sp.DEVNULL)
    (work / "client/main.blood").write_text(MAIN)
    sp.run([blood, "build", "uplink.main", "-o", "bench"], cwd=work, check=True, stdout=sp.DEVNULL)
    sp.run(["python3", ROOT / "scripts/game-shaders.py", work / "arena.metallib"], check=True, stdout=sp.DEVNULL)
    for m in args.maps:
        env = dict(os.environ, MAP_ID=m, WORLD_DIR=str((args.worlds / m).resolve()), MAP_DIR=str((args.games / m).resolve()),
                   UPLINK_BENCH_RENDER="1", UPLINK_BENCH_HZ=args.hz, UPLINK_BENCH_WIDTH=args.size[0], UPLINK_BENCH_HEIGHT=args.size[1])
        sp.run([work / "world"], cwd=work, env=env, check=True)
        if args.keep: shutil.copytree(work, args.keep, dirs_exist_ok=True, ignore=shutil.ignore_patterns("client", "wire", "server", "target"))
        r = sp.run([work / "bench"], cwd=work, env=env, stderr=sp.PIPE, text=True, timeout=60)
        lines = [l for l in r.stderr.splitlines() if l.startswith(("render:", "pace:", "ours:", "crowd"))]
        slow = [l for l in r.stderr.splitlines() if l.startswith("slow:")]
        print(*slow[:args.slow], sep="\n")
        print(f"map {m} {args.size[0]}x{args.size[1]}", " | ".join(lines) or r.stderr[-1500:], flush=True)
