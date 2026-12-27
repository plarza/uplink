#!/usr/bin/env python3
"""Capture a local renderer frame without launching the application."""
import argparse
import math
import os
from pathlib import Path
import shutil
import sys
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path.home() / ".cache/uplink-fun"
WORLD = """
namespace uplinkd
pub fn main() -> u8 {
    provide { std.sys.Host } {
        let dir = std.sys.Env.var("WORLD_DIR") ?? ""
        let map = (std.num.parse_u64(std.sys.Env.var("MAP_ID") ?? "") ?? 0).to_u16()
        let sim = Sim.new(map,dir) catch { wire.Bad { why } => { std.sys.Stdio.eprintln(why); return 1 } }
        // Run the empty map on to the tick asked for, so that whatever moves by itself has.
        for _ in 0..std.num.min(std.num.parse_u64(std.sys.Env.var("TICK") ?? "") ?? 0,8192) { sim.tick() }
        let data = sim.snapshot()
        let ok = try { std.sys.Fs.write("world.bin", data)?; true } catch { _ => false }
        if ok { 0 } else { 1 }
    }
}
"""
MAIN = """
namespace uplink
pub fn main() -> u8 {
    provide { std.sys.Host, mac.Sys, gamerender.Metal, gamerender.Timing } {
        gamerender.capture_frame()
    }
}
"""
CAPTURE = """
namespace gamerender
priv fn number(key: str) -> u64 needs { std.sys.Env } {
    std.num.parse_u64(std.sys.Env.var(key) ?? "") ?? 0
}
priv fn coord(key: str) -> f32 needs { std.sys.Env } {
    (std.num.parse_f64(std.sys.Env.var(key) ?? "") ?? 0.0).to_f32()
}
pub fn capture_frame() -> u8 needs { std.sys.Env, std.sys.Fs, std.sys.Clock, std.sys.Stdio, mac.Sys, Metal, Timing } {
    let pool = mac.Sys.pool_push()
    defer mac.Sys.pool_pop(pool)
    let .Some(device) = mac.Sys.gpu() else { return 2 }
    defer mac.Sys.release(device)
    let (w,h) = (number("WIDTH"),number("HEIGHT"))
    let desc = mac.Sys.describe_texture(mac.Sys.c_texture(), 80, w, h, false)
    mac.Sys.set_usage(desc, 4)
    mac.Sys.set_storage(desc, 0)
    let .Some(target) = mac.Sys.texture(device, desc) else { return 3 }
    defer mac.Sys.release(target)
    let dir = std.sys.Env.var("MAP_DIR") ?? ""
    let eye = Pose { x: coord("X"), y: coord("Y"), z: coord("Z"), yaw: coord("YAW"), pitch: coord("PITCH"), projection: coord("PROJECTION") }
    let player = wire.GamePlayer { id: 1, owned: number("OWNED"), health: number("HEALTH").to_u16(), armor: number("ARMOR").to_u16(),
        weapon: number("WEAPON").to_u8(), ammo: number("AMMO").to_u16(), role: number("ROLE").to_u8(), flags: number("FLAGS").to_u16(),
        x: eye.x, y: eye.y, z: eye.z, yaw: eye.yaw, pitch: eye.pitch }
    let tick = number("TICK").to_u32()
    let snapshot = wire.GameFrame { tick }
    if std.sys.Env.var("CAPTURE_WORLD").is_some() {
        let data = std.sys.Fs.read("world.bin") catch { _ => return 8 }
        let .Some(decoded) = wire.decode_frame(data) else { return 8 }
        snapshot = move decoded
    }
    let others: Vec<Pose> = []
    for p in snapshot.players {
        if p.id != player.id && p.health > 0 && p.flags&32 == 0 {
            others.push(Pose { x: p.x, y: p.y, z: p.z, yaw: p.yaw, pitch: p.pitch, role: if p.skin != 0 { p.skin } else { p.role }, flags: p.flags, speed: p.vx*p.vx+p.vy*p.vy, id: p.id })
        }
    }
    for it in snapshot.items {
        let color: u32 = match it.kind {
            64 | 70 => 0x44ff88, 65 | 71 => 0xffc322, 66 => 0x427bff,
            67 | 68 | 72 | 73 | 74 => 0xb745ff, 69 => 0xcccccc, _ => 0xff5734,
        }
        others.push(Pose { x: it.x, y: it.y, z: it.z, yaw: 0.0, pitch: 0.0, kind: 1, color, role: it.kind })
    }
    for shot in snapshot.shots {
        others.push(Pose { x: shot.x, y: shot.y, z: shot.z, yaw: 0.0, pitch: 0.0, kind: 2, color: 0xff9c24, role: shot.weapon })
    }
    // Stand-ins, side by side ahead of the camera, for judging how characters are lit.
    let stand = number("ACTORS")
    for i in 0..stand {
        let a = (eye.yaw+(i.to_f32()-(stand-1).to_f32()*0.5)*20.0)*0.01745329252
        others.push(Pose { x: eye.x+std.f32.cos(a)*112.0, y: eye.y+std.f32.sin(a)*112.0, z: eye.z-coord("ACTOR_DROP"),
            yaw: eye.yaw+120.0+90.0*i.to_f32(), pitch: 0.0, flags: 1, role: (i+1).to_u8() })
    }
    if snapshot.players.is_empty() { snapshot.players.push(player) }
    std.sys.Stdio.eprintln("items=${snapshot.items.len()} shots=${snapshot.shots.len()} actors=${snapshot.players.len()}")
    let scene = game_host.Scene { dir: dir.clone(), eye, player, players: others, game: number("GAME").to_u8(), tick,
        cmd: wire.GameInput { yaw: eye.yaw, pitch: eye.pitch }, weapon: player.weapon.to_u32(),
        snapshot }
    if number("WARM") == 1 {
        let before = std.sys.Clock.now()
        let cold = open(device, dir) catch { wire.Bad { why } => { std.sys.Stdio.eprintln(why); return 4 } }
        std.sys.Stdio.eprintln("initial_open_us=${(std.sys.Clock.now()-before)/1000}")
        close(move cold)
    }
    if std.sys.Env.var("AHEAD").is_some() {
        // As a menu does: point at the map, then choose it this much later.
        let from = std.sys.Clock.now()
        warm(device,dir)
        while std.sys.Clock.now()-from < number("AHEAD")*1000000 { let _ = Metal.sky_time() }
    }
    let start = std.sys.Clock.now()
    let r = open(device, dir) catch { wire.Bad { why } => { std.sys.Stdio.eprintln(why); return 4 } }
    let opened = std.sys.Clock.now()
    let gpu = 0u64
    let least = std.u64.MAX
    let frames = number("FRAMES")
    for i in 0..frames {
        let frame = mac.Sys.pool_push()
        defer mac.Sys.pool_pop(frame)
        let .Some(cmd) = encode(mut r, target, eye, scene) else { close(move r); return 5 }
        mac.Sys.commit(cmd)
        mac.Sys.wait_done(cmd)
        if Timing.status(cmd) != 4 { close(move r); return 6 }
        let took = ((Timing.end(cmd) - Timing.begin(cmd)) * 1000000.0).to_u64()
        gpu += took
        least = std.num.min(least,took)
        if i == 0 { std.sys.Stdio.eprintln("open_us=${(opened-start)/1000} first_frame_us=${(std.sys.Clock.now()-start)/1000}") }
    }
    std.sys.Stdio.eprintln("frames=$frames gpu_us_per_frame=${gpu/frames} gpu_us_least=$least wall_us_per_frame=${(std.sys.Clock.now()-opened)/1000/frames}")
    close(move r)
    let px: Vec<u8> = Vec.filled(w*h*4,0u8)
    mac.Sys.read(target, mut px, w*4, mac.Region { x: 0, y: 0, z: 0, w, h, d: 1 }, 0)
    let ok = try { std.sys.Fs.write("frame.bgra", px)?; true } catch { _ => false }
    if ok { 0 } else { 7 }
}
"""


def build(work):
    for folder in ("client", "server", "wire"):
        shutil.copytree(ROOT / folder, work / folder)
    shutil.copy(ROOT / "workspace.blood", work)
    (work / "server/main.blood").write_text(WORLD)
    subprocess.run([Path.home() / ".blood/bin/blood", "build", "uplinkd.main", "-o", "capture.world"],
                   cwd=work, check=True)
    (work / "client/main.blood").write_text(MAIN)
    (work / "client/game_capture.blood").write_text(CAPTURE)
    subprocess.run([Path.home() / ".blood/bin/blood", "build", "uplink.main", "-o", "capture"],
                   cwd=work, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=int, choices=range(4))
    parser.add_argument("map", type=int)
    parser.add_argument("output", type=Path)
    parser.add_argument("--games", type=Path, default=CACHE / "packer/Games")
    parser.add_argument("--worlds", type=Path, default=CACHE / "inputs/engine/server/Games")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--snapshot", type=Path, help="wire.encode_frame file for remote actors, shots, items and movers")
    source.add_argument("--empty-world", action="store_true", help="explicitly skip spawn state")
    parser.add_argument("--position", nargs=3, type=float, required=True, metavar=("X","Y","Z"))
    parser.add_argument("--angles", nargs=2, type=float, required=True, metavar=("YAW","PITCH"))
    parser.add_argument("--projection", type=float, default=1.0)
    parser.add_argument("--size", nargs=2, type=int, default=(1024,768))
    parser.add_argument("--frames", type=int, default=1)
    parser.add_argument("--actors", type=int, default=0, help="characters to stand ahead of the camera")
    parser.add_argument("--actor-drop", type=float, default=54.0, help="how far below the eye they stand")
    parser.add_argument("--ahead", type=int, help="milliseconds the map is highlighted in a menu before it is opened")
    parser.add_argument("--warm", action="store_true", help="open and close the same map before timing")
    parser.add_argument("--binary", type=Path, help="reuse a previously built capture executable")
    parser.add_argument("--save-binary", type=Path)
    values = dict(game=(0,8), health=(100,16), armor=(0,16), weapon=(0,8),
                  ammo=(0,16), role=(1,8), owned=(0,64), flags=(0,16), tick=(0,32))
    for key, (default, _) in values.items():
        if key != "game":
            parser.add_argument("--" + key, type=int, default=default)
    args = parser.parse_args()
    directory = (args.games / str(args.map)).resolve()
    if not directory.is_dir():
        parser.error(f"missing map directory {directory}")
    if args.output.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        parser.error("choose a PNG or JPEG output")
    if not all(0 < n <= 4096 for n in args.size) or not 0 < args.frames <= 4096:
        parser.error("dimensions and frame count must be between 1 and 4096")
    env = dict(os.environ, MAP_DIR=str(directory), WARM=str(int(args.warm)), ACTORS=str(args.actors), ACTOR_DROP=str(args.actor_drop))
    if args.ahead is not None:
        env["AHEAD"] = str(args.ahead)
    for key, (_, bits) in values.items():
        value = getattr(args,key)
        if not 0 <= value < 1 << bits:
            parser.error(f"invalid {key}")
        env[key.upper()] = str(value)
    for key, value in zip("X Y Z YAW PITCH PROJECTION WIDTH HEIGHT FRAMES".split(),
                          [*args.position,*args.angles,args.projection,*args.size,args.frames]):
        if not math.isfinite(value) or abs(value) > 2**32 or args.projection <= 0:
            parser.error("invalid camera")
        env[key] = str(value)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.binary:
            exe = args.binary.resolve()
        else:
            build(work)
            exe = work / "capture"
            if args.save_binary:
                shutil.copy2(exe, args.save_binary)
                shutil.copy2(work / "capture.world", str(args.save_binary) + ".world")
        env.pop("CAPTURE_WORLD", None)
        if args.binary and not Path(str(exe) + ".world").is_file() and not args.empty_world:
            if args.snapshot:
                parser.error("external snapshot requires a rebuilt capture binary")
            print("Legacy capture executable: empty scene. Rebuild with --save-binary for spawn state.", file=sys.stderr)
        elif args.snapshot:
            shutil.copyfile(args.snapshot, work / "world.bin")
            env["CAPTURE_WORLD"] = "1"
        elif not args.empty_world:
            helper = Path(str(exe) + ".world")
            if not helper.exists():
                parser.error("capture binary lacks .world helper, rebuild or request --empty-world")
            env.update(WORLD_DIR=str((args.worlds / str(args.map)).resolve()), MAP_ID=str(args.map), CAPTURE_WORLD="1")
            subprocess.run([helper], cwd=work, env=env, check=True)
        result = subprocess.run([exe], env=env, cwd=work)
        if result.returncode:
            failures = {2: "no Metal device", 3: "texture allocation failed", 4: "map open failed",
                        5: "encoding failed", 6: "GPU failure", 7: "readback write failed", 8: "invalid world snapshot"}
            raise SystemExit(failures.get(result.returncode, f"renderer exited with {result.returncode}"))
        w,h = args.size
        subprocess.run(["ffmpeg","-v","error","-y","-f","rawvideo","-pix_fmt","bgra",
                        "-s",f"{w}x{h}","-i",work / "frame.bgra","-frames:v","1",
                        "-threads","1","-q:v","2",args.output.resolve()], check=True)


if __name__ == "__main__":
    main()
