#!/usr/bin/env python3
"""Compare Uplink voice alone and alongside synthetic game transport on macOS.

Run scripts/opus.sh first if the static Opus library is missing. Both builds
use the pre-games app. The second overlays the working client network loop,
wire and server core. Only temporary copies are edited. Input is 32 bytes
every 8 ms per client, with a 512-byte synthetic snapshot per input.
Voice p50/p95 and CPU cover 16.384 s after 4.096 s of warmup. Game counts
and p50/p95 round trips span the connection, including warmup.
No renderer, level simulation, physical devices or live server involved.
"""
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess as sp
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = "687eef40ebadab52dca1f4075774a20b305206b5"


def edit(path, old, new):
    file = Path(path)
    text = file.read_text()
    if text.count(old) != 1:
        raise RuntimeError(f"Expected one {old!r} in {path}")
    file.write_text(text.replace(old, new))


def prepare():
    archive = sp.check_output(["git", "-C", ROOT, "archive", BASE])
    sp.run(["tar", "-xf", "-"], input=archive, check=True)
    shutil.copytree(ROOT / "client/lib", "client/lib")
    # Only the local IPv4 listener is necessary. An IPv6 bind to the IPv4
    # address fails and uses the server's existing unbound fallback.
    edit("server/main.blood", "match family { .V4 => std.sys.SocketAddr.unspecified(port), .V6 => std.sys.SocketAddr.unspecified_v6(port) }",
         "std.sys.SocketAddr.localhost(port)")
    # The stock reporter counts every transition out of a playout hole.
    # Keep the first audible block per synthetic second, after warmup.
    edit("client/trial.blood", "pub quiet: bool,", "pub epoch: u64 = 0, pub quiet: bool,")
    edit("client/trial.blood", "if on && e.quiet && speaks(now) {",
         "if on && speaks(now) && now / 1000000000 > e.epoch { e.epoch = now / 1000000000;")
    edit("client/audio.blood", 'pieces not ready") }',
         'pieces not ready"); ear = trial.Ear.new(); ear.epoch = now / 1000000000 }')


def traffic():
    for source in (ROOT / "wire").glob("*.blood"):
        if not source.name.endswith("_tests.blood"):
            shutil.copy(source, "wire")
    shutil.copy(ROOT / "server/core.blood", "server")
    # Stand in for the game worker. Exercise real membership, input parsing,
    # authenticated routing and snapshot encryption with a single test map.
    with open("server/main.blood", "a") as f:
        f.write("\npriv fn valid_map(map: u16) -> bool { map == 0 }\n")
    edit("server/main.blood", "wait = core.tick(std.sys.Clock.now())", """
        let incoming = std.mem.replace(mut core.inputs, [])
        for input in incoming {
            let state = std.bytes.Bytes.with_capacity(512)
            state.push_bytes(input.data)
            while state.len() < 512 { state.push_byte(0) }
            core.snapshot(input.id, input.map, state)
        }
        wait = core.tick(std.sys.Clock.now())""")
    edit("client/logic.blood", ".Health { client, health } =>",
         ".Playing { .. } | .GameDenied { .. } => {}\n        .Health { client, health } =>")
    path = "client/net.blood"
    shutil.copy(ROOT / path, path)
    edit("client/logic.blood", ".Heard { down } =>", ".Game { .. } => {}\n        .Heard { down } =>")
    edit(path, "bells: std.sync.Sink<Bell>) needs {", "bells: std.sync.Sink<Bell>) needs { std.sys.Stdio,")
    edit(path, "let quit = false", """let quit = false
    let next: u64 = 0
    let sent: u64 = 0
    let delays: Vec<u64> = []""")
    edit(path, "let video = hear(l,", "let video = hear(mut delays, l,")
    edit(path, "priv fn hear(l:", "priv fn hear(mut delays: Vec<u64>, l:")
    edit(path, "calls[i].pending = .Some(.Game { map, data: move data })", """
                if map == 0 && data.len() == 512 { delays.push((now - std.bytes.load_u64_le(data, 0)) / 1000) }
                calls[i].pending = .Some(.Game { map, data: move data })""")
    edit(path, "for input in inputs {", """
        if !calls.is_empty() && calls[0].phase is .Live {
            if next == 0 {
                say(mut calls, calls[0].conn, wire.RAIL_TALK, .Play { map: 0 })
                next = now + 256 * MS
            }
            if now >= next {
                let data = std.bytes.Bytes.with_capacity(32)
                data.push_u64_le(now)
                data.push_u64_le(sent)
                data.push_u64_le(0)
                data.push_u64_le(0)
                inputs.push((calls[0].conn, 0, move data))
                sent += 1
                next = now + 8 * MS
            }
        }
        for input in inputs {""")
    edit(path, "wait = 3600000 * MS", "wait = if next > now { next - now } else if next > 0 { 0 } else { 3600000 * MS }")
    edit(path, ".Close { conn, reason } => {", """.Close { conn, reason } => {
                    std.sys.Stdio.eprintln("game: $sent sent, ${delays.len()} snapshots, RTT ${trial.middle(delays)}/${trial.worst(delays)} us")""")


def build():
    for target, name in [("uplinkd.main", "server"), ("uplink.main", "client")]:
        sp.run(["blood", "build", target, "-o", "bench-" + name], check=True)


NAMES = ("Alpha", "Beta")
WINDOW = 16.384
SOUND = re.compile(r"sound: mouth to ear (\d+) ms \(95%: (\d+) ms\) over (\d+) words, "
                   r"(\d+) of (\d+) pieces not ready")


def cpu(processes):
    pids = ",".join(str(p.pid) for p in processes)
    start = time.monotonic()
    rows = sp.check_output(["ps", "-o", "pid=,time=", "-p", pids], text=True, timeout=2)
    at = (start + time.monotonic()) / 2
    times = {}
    for row in rows.splitlines():
        pid, value = row.split()
        minutes, seconds = value.split(":")
        times[int(pid)] = 60 * int(minutes) + float(seconds)
    return at, [times[p.pid] for p in processes]


def percentages(before, after):
    start, previous = before
    end, current = after
    elapsed = end - start
    if abs(elapsed - WINDOW) > .256 or len(previous) != len(current):
        raise RuntimeError(f"Inconsistent CPU sampling window ({elapsed:.3f}s)")
    if any(y <= x for x, y in zip(previous, current)):
        raise RuntimeError(f"No measurable CPU activity {previous} -> {current}")
    return [round(100 * (y - x) / elapsed, 2) for x, y in zip(previous, current)]


def boundary(folder, clients, report, deadline):
    # An audio report resets the word and underrun counters in the actual
    # playout thread. Wait for BOTH clients to cross the same boundary.
    while True:
        logs = [(folder / name).read_text() for name in NAMES]
        counts = [len(SOUND.findall(log)) for log in logs]
        if counts == [report, report]:
            return
        if max(counts) > report or time.monotonic() >= deadline or any(
                p.poll() is not None for p in clients):
            raise RuntimeError(f"Missing audio boundary {report}, saw {counts}\n" +
                               "\n".join(log[-1024:] for log in logs))
        time.sleep(.016)


def voice(log, reports):
    sounds = list(SOUND.finditer(log))
    speakers = re.findall(r"speaker \d+: waits \d+ ms, (\d+) of (\d+) pieces made up", log)
    if (log.count("on, 2 people") != reports or len(sounds) != reports or
            log.count("device: state 2, 0 units") != reports or len(speakers) != reports):
        raise RuntimeError("Incomplete two-way synthetic call\n" + log[-2048:])
    result = []
    for i in range(1, reports, 2):
        median, tail, words, missed, total = map(int, sounds[i].groups())
        hidden, played = (int(x) - int(y) for x, y in zip(speakers[i], speakers[i - 1]))
        # Once per second, allowing a partial word on either boundary.
        if not (int(WINDOW) - 1 <= words <= int(WINDOW) + 1 and
                0 < median <= tail < 500 and 0 <= missed < total and 0 <= hidden < played):
            raise RuntimeError("Invalid voice activity\n" + log[-2048:])
        result.append(f"{sounds[i][0]}, {hidden} of {played} speaker pieces made up")
    return result


def measure(loaded):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    processes = []
    folder = Path(tempfile.mkdtemp(dir=Path.cwd()))

    def launch(command, name, env=None):
        with (folder / name).open("w") as log:
            processes.append(sp.Popen(command, env=env, stdout=log, stderr=sp.STDOUT))

    try:
        launch(["./bench-server", "--no-router", "--address", "127.0.0.1",
                "--port", port, "--dir", folder / "data"], "server")
        deadline = time.monotonic() + 8
        while True:
            match = re.search(r"uplink://127\.0\.0\.1:\d+\?key=\w+&code=\w+",
                              (folder / "server").read_text())
            if match:
                break
            if processes[0].poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Local server failed to issue an invitation")
            time.sleep(.032)

        names = ["Alpha", "Beta"]
        for name in names:
            script = folder / (name + ".trial")
            script.write_text(f"quiet\nconnect {match[0]}\nwait 4096\nstate\nsounds\n"
                              "wait 16384\nsounds\nstate\nwait 512\nquit\n")
            launch(["./bench-client"], name, dict(PATH=os.environ["PATH"], USER=name,
                   HOME=str(folder), UPLINK_SCRIPT=str(script), UPLINK_HOME=str(folder / (name + ".home")),
                   UPLINK_RES=str(Path.cwd() / "client/res")))

        boundary(folder, processes[1:], 1, time.monotonic() + 8)
        before = cpu(processes)
        boundary(folder, processes[1:], 2, time.monotonic() + WINDOW + 2)
        usage = percentages(before, cpu(processes))
        for p in processes[1:]:
            if p.wait(timeout=8):
                raise RuntimeError("Uplink exited unsuccessfully")
        print("voice + game traffic" if loaded else "voice only", flush=True)
        for name, value in zip(["server"] + names, usage):
            print(f"{name} CPU {value:.2f}% of one core")
        for name in names:
            log = (folder / name).read_text()
            print(name, voice(log, 2)[0], flush=True)
            if loaded:
                game = re.search(r"game: (\d+) sent, (\d+) snapshots, RTT (\d+)/(\d+) us", log)
                if not game:
                    raise RuntimeError(log[-2048:])
                sent, received, median, tail = map(int, game.groups())
                if not (1024 <= received <= sent and 0 < median <= tail):
                    raise RuntimeError(game[0])
                print(name, game[0])
    finally:
        for p in processes:
            if p.poll() is None:
                p.terminate()
        for p in processes:
            try:
                p.wait(timeout=2)
            except sp.TimeoutExpired:
                p.kill()
                p.wait()


if __name__ == "__main__":
    os.environ["PATH"] = str(Path.home() / ".blood/bin") + ":" + os.environ["PATH"]
    with tempfile.TemporaryDirectory() as temp:
        os.chdir(temp)
        print(f"Pre-games baseline {BASE}", flush=True)
        prepare()
        build()
        measure(False)
        traffic()
        build()
        measure(True)
