#!/usr/bin/env python3
"""Two hidden clients, synthetic voice, offscreen Metal and an isolated Linux server.

Requires ./build.sh server, packed assets and Docker with postgres:18 cached.
Use --dist to test saved builds.
CPU is percent of one core. Render totals span map open to exit, including the
rendered part of warmup. Voice and CPU use the two 16.384 s report intervals.
"""
import argparse
import json
import os
from pathlib import Path
from fun_cache import seed
import re
import socket
import subprocess as sp
import tempfile
import time

NAMES = ("Alpha", "Beta")
WINDOW = 16.384
SOUND = re.compile(r"sound: mouth to ear (\d+) ms \(95%: (\d+) ms\) over (\d+) words, "
                   r"(\d+) of (\d+) pieces not ready")
RENDER = re.compile(r"render: (\d+) completed, (\d+) skipped, 640x742 at 120(?:\.0+)? Hz, "
                    r"(\d+) ms elapsed, (\d+) us GPU/frame")


def docker(*args):
    return sp.check_output(["docker", *args], text=True, stderr=sp.STDOUT if args[0] == "logs" else None,
                           timeout=8).strip()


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


def linux_cpu(cid, loaded):
    # PID 1 launches /proc/self/exe --match. Only sample that executable,
    # excluding the docker exec shell and its helpers. Use the guest clock.
    rows = docker("exec", cid, "sh", "-ec", """
        getconf CLK_TCK
        cat /proc/uptime
        cat /proc/1/stat
        for proc in /proc/[0-9]*; do
            if [ "$proc" != /proc/1 ] && [ "$proc/exe" -ef /proc/1/exe ]; then
                cat "$proc/stat"
            fi
        done
    """).splitlines()
    hz = int(rows[0])
    at = float(rows[1].split()[0])
    ids, times = [], []
    for row in rows[2:]:
        pid, fields = row.split(" (", 1)
        # State is field 3. utime/stime are 14/15 and starttime is 22.
        fields = fields.rsplit(") ", 1)[1].split()
        ids.append((int(pid), int(fields[19])))
        times.append((int(fields[11]) + int(fields[12])) / hz)
    if len(ids) != 1 + int(loaded) or ids[0][0] != 1:
        raise RuntimeError(f"Unexpected server/worker processes {ids}, loaded={loaded}")
    return ids, (at, times)


def command(clients, line):
    for client in clients:
        client.stdin.write((line + '\n').encode())
        client.stdin.flush()


def phase(tmp, cid, clients, loaded):
    start = 3 if loaded else 1
    samples = []
    for report in (start, start + 1):
        if report == start:
            time.sleep(4.096)
        else:
            time.sleep(max(0, end - time.monotonic()))
        end = time.monotonic() + WINDOW
        command(clients, 'state\n' + ('score\n' if loaded else '') + 'sounds')
        deadline = time.monotonic() + 4
        boundary(tmp, clients, report, deadline)
        local = cpu(clients)
        ids, guest = linux_cpu(cid, loaded)
        samples.append((ids, guest, local))
    (ids, guest, local), (end_ids, end_guest, end_local) = samples
    if ids != end_ids:
        raise RuntimeError("Server or worker restarted during measurement")
    server, *worker = percentages(guest, end_guest)
    usage = dict(zip(NAMES, percentages(local, end_local)))
    print("voice + q3dm17" if loaded else "voice",
          dict(server=server, worker=worker[0] if worker else 0, **usage),
          f"% of one core, guest {end_guest[0]-guest[0]:.3f}s, clients {end_local[0]-local[0]:.3f}s",
          flush=True)


def report(name, log):
    baseline, match = voice(log, 4)
    print(name, re.findall(r"timing: .*", log)[1::2], flush=True)
    effects = list(map(int, re.findall(r"effects: (\d+)", log)))
    if (len(effects) != 4 or effects[1] or not effects[3]):
        raise RuntimeError(f"{name} missing isolated game mix activity {effects}")
    scores = re.findall(r"arena: 13 tick (\d+) players 2 input (\d+) kills \d+", log)
    if len(scores) != 2:
        raise RuntimeError(f"{name} missing two-player snapshots")
    (tick, seq), (end_tick, end_seq) = [tuple(map(int, row)) for row in scores]
    if not (0 < seq < end_seq and 0 < tick < end_tick and end_tick - tick >= 2048):
        raise RuntimeError(f"{name} stale simulation or input {scores}")
    draws = list(RENDER.finditer(log))
    if len(draws) != 1 or log.count("render: ") != 1:
        raise RuntimeError(f"{name} missing or interrupted Metal run")
    draw = draws[0]
    frames, skipped, elapsed, gpu = map(int, draw.groups())
    if (elapsed < WINDOW * 1000 or not gpu or not frames or
            abs(frames + skipped - elapsed * .120) > 4):
        raise RuntimeError(f"{name} incomplete frame accounting {draw[0]}")
    print(name, "voice", baseline)
    print(name, "voice + q3dm17", match, f"{effects[3]} game audio pieces")
    print(name, f"{end_tick-tick} ticks, input sequence +{end_seq-seq}",
          draw[0], f"({1000 * frames / elapsed:.2f} fps)", flush=True)
    for line in re.findall(r'^pace: .*', log, re.M):
        print(name, line)


def repeated(tmp, cid, clients, pairs):
    # ABBA / BAAB balances linear drift. Count every measured interval,
    # including scheduler stalls and cold renderer delays, in the JSON log.
    order = ([False, True, True, False, True, False, False, True] * pairs)[:pairs*2]
    current = False
    for index, loaded in enumerate(order):
        if loaded != current:
            command(clients, 'arena 13' if loaded else 'arena 65535')
            current = loaded
        time.sleep(4.096)
        readings = []
        for edge in range(2):
            if edge:
                time.sleep(max(0, end-time.monotonic()))
            end = time.monotonic()+WINDOW
            command(clients, 'state\n'+('score\n' if loaded else '')+'sounds')
            boundary(tmp, clients, index*2+edge+1, time.monotonic()+8)
            local = cpu(clients)
            ids, guest = linux_cpu(cid, loaded)
            readings.append((ids, guest, local))
        (ids, guest, local),(ids2,g2,l2) = readings
        if ids != ids2:
            raise RuntimeError('worker changed during measurement')
        def usage(a,b):
            seconds = b[0]-a[0]
            return [seconds]+[100*(q-p)/seconds for p,q in zip(a[1],b[1])]
        row = dict(index=index, match=loaded, linux=usage(guest,g2), mac=usage(local,l2))
        for name in NAMES:
            log = (tmp/name).read_text()
            spans = SOUND.findall(log)
            timing = re.findall(r'timing: p99 (\d+) ms, (\d+) callbacks late, longest gap (\d+), (\d+) missed',log)
            packets = re.findall(r'speaker \d+: waits \d+ ms, (\d+) of (\d+) pieces made up',log)
            effects = re.findall(r'effects: (\d+)',log)
            if min(len(spans),len(timing),len(packets),len(effects),log.count('on, 2 people')) != 2*index+2:
                raise RuntimeError('incomplete synchronized report '+name)
            p50,p95,words,missed,total = map(int,spans[-1])
            p99,late,gap,own = map(int,timing[-1])
            hidden,played = [int(b)-int(a) for a,b in zip(*packets[-2:])]
            scores = re.findall(r'arena: 13 tick (\d+) players 2 input (\d+)',log)
            if loaded:
                if len(scores) < 2 or int(scores[-1][1]) <= int(scores[-2][1]):
                    raise RuntimeError('no active simulation')
            row[name] = dict(p50=p50,p95=p95,p99=p99,words=words,late=late,gap=gap,
                             missing=missed,own=own,blocks=total,concealed=hidden,played=played,effects=int(effects[-1]))
        print(json.dumps(row), flush=True)
    command(clients, 'quit')
    for client in clients:
        if client.wait(timeout=8):
            raise RuntimeError('client failed')


def run(tmp, root, pairs=0):
    app = root / "Uplink.app/Contents"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    clients = []
    cid = docker("run", "--rm", "-d", "--entrypoint", "/uplinkd",
                 "-p", f"127.0.0.1:{port}:{port}/udp",
                 "-v", str(root / "uplinkd-linux-arm64") + ":/uplinkd:ro",
                 "-v", str(root / "server/Games") + ":/data/Games:ro",
                 "postgres:18", "--no-router", "--dir", "/data", "--address",
                 "127.0.0.1:" + port, "--port", port)
    try:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            invite = re.search(r"uplink://127\.0\.0\.1:\d+\?key=\w+&code=\w+", docker("logs", cid))
            if invite:
                break
            time.sleep(.032)
        else:
            raise RuntimeError("Server failed to start")
        for name in NAMES:
            seed(tmp / (name + ".home"), root)
        for name in NAMES:
            env = dict(PATH=os.environ["PATH"], USER=name, HOME=str(tmp),
                       UPLINK_BENCH_RENDER="1", UPLINK_BENCH_HZ="120",
                       UPLINK_BENCH_WIDTH="640", UPLINK_BENCH_HEIGHT="742",
                       UPLINK_HOME=str(tmp / (name + ".home")), UPLINK_SCRIPT="-",
                       UPLINK_RES=str(app / "Resources"))
            with (tmp / name).open("w") as log:
                clients.append(sp.Popen([app / "MacOS/Uplink"], env=env, stdin=sp.PIPE, stdout=log, stderr=sp.STDOUT))
        command(clients, "connect " + invite[0])
        if pairs:
            return repeated(tmp, cid, clients, pairs)
        phase(tmp, cid, clients, False)
        command(clients, "arena 13")
        phase(tmp, cid, clients, True)
        command(clients, "arena 65535")
        time.sleep(1.024)
        command(clients, "quit")
        for client in clients:
            if client.wait(timeout=8):
                raise RuntimeError("Uplink exited unsuccessfully")
        for name in NAMES:
            report(name, (tmp / name).read_text())
    except Exception:
        for name in NAMES:
            if (tmp / name).exists():
                print(name, (tmp / name).read_text()[-2048:], flush=True)
        raise
    finally:
        for client in clients:
            if client.poll() is None:
                client.terminate()
                try:
                    client.wait(timeout=2)
                except sp.TimeoutExpired:
                    client.kill()
                    client.wait()
        docker("rm", "-f", "-v", cid)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=Path(__file__).resolve().parents[1] / "dist")
    parser.add_argument('--pairs', type=int, choices=(4,8,16), default=0, help='counterbalanced repeated measurements, JSON lines')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        run(Path(d), options.dist.resolve(), options.pairs)
