#!/usr/bin/env python3
"""What a friend meets: an empty Mac and an invitation, and versions that do not fit.

friend   no profile and no pack: invitation, one click on a lobby, download from
         this machine (cut off once on the way), playing
bare     a server without game files
other    a server with the maps of another pack
damaged  a server with a map file missing
old      the released 0.3.3 server with this app
older    the released 0.3.3 app and this app on this server
Usage: python3 scripts/test-first.py [--old dist/release] [case ...]. Needs ./build.sh server and Docker.
All cases run at once. The app is hidden: no window, no sound, no network but loopback.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import runpy
import subprocess as sp
import tempfile
from threading import Thread
from time import monotonic

fun = runpy.run_path(str(Path(__file__).with_name('test-fun.py')))
Trial, require, NAMES, ROOT, APP, seed = (fun[k] for k in ('Trial', 'require', 'NAMES', 'ROOT', 'APP', 'seed'))
HOST, GUEST = NAMES
MAP = 275


class Files(BaseHTTPRequestHandler):
    """The archive with ranges. The first request breaks off in the middle."""
    def do_GET(self):
        data = (ROOT / 'fun.upa').read_bytes()
        start = int(self.headers['Range'].removeprefix('bytes=').split('-')[0]) if 'Range' in self.headers else 0
        self.server.asked.append(start)
        self.send_response(206 if start else 200)
        self.send_header('Content-Length', len(data) - start)
        if start:
            self.send_header('Content-Range', f'bytes {start}-{len(data)-1}/{len(data)}')
        self.end_headers()
        end = len(data) if len(self.server.asked) > 1 else len(data) // 2
        self.wfile.write(data[start:end])

    def log_message(self, *_):
        pass


class Case(Trial):
    def __init__(self, tmp, old):
        super().__init__()
        self.tmp, self.old = tmp, old
        self.log, self.problem, self.states, self.installed = [], None, [], False

    def sample(self, name, line):
        if name == 'server':
            self.log.append(line)
        if name == GUEST and line == 'step pack ready':
            self.installed = True
        if name == GUEST and line.startswith('games: '):
            self.problem = line[7:]
        if line.startswith('state: ') or ', ping ' in line:
            self.states.append((name, line))

    def serve(self, program, games=None, stamp=None):
        port = self.port = fun['socket'].socket(fun['socket'].AF_INET, fun['socket'].SOCK_DGRAM)
        port.bind(('127.0.0.1', 0))
        number = port.getsockname()[1]
        port.close()
        volumes = ['-v', f'{program}:/uplinkd:ro'] + (['-v', f'{games}:/data/Games:ro'] if games else [])
        self.cid = self.docker('run', '--rm', '-d', '--entrypoint', '/uplinkd', '-p', f'127.0.0.1:{number}:{number}/udp',
                               *volumes, 'postgres:18', '--no-router', '--dir', '/data', '--address', f'127.0.0.1:{number}', '--port', str(number))
        self.start('server', ['docker', 'logs', '-f', self.cid])
        self.wait('server invite', lambda: self.invite)

    def app(self, name, app=APP, script='-', **more):
        home = self.tmp / name
        home.mkdir(exist_ok=True)
        env = dict(PATH=os.environ['PATH'], USER=name, HOME=str(home), UPLINK_SCRIPT=str(script), UPLINK_HOME=str(home / 'Uplink'),
                   UPLINK_RES=str(app / 'Resources'), UPLINK_BENCH_RENDER='1', UPLINK_BENCH_HZ='60', **more)
        self.start(name, [app / 'MacOS/Uplink'], stdin=sp.PIPE, env=env)
        if script == '-':
            self.send(name, f'observe\nconnect {self.invite}')

    def online(self, name):
        self.wait(f'{name} online', lambda: name in self.views and self.views[name].me)

    def games(self, stamp=True, ident=MAP):
        folder = self.tmp / 'Games'
        folder.mkdir()
        for path in [ROOT / 'server/Games' / str(ident), *(ROOT / 'server/Games').glob('*.bin')]:
            sp.run(['cp', '-cR', path, folder], check=True)
        if stamp:
            sp.run(['python3', ROOT.parent / 'games/stamp.py', folder, ROOT / 'fun.upa'], check=True, stdout=sp.DEVNULL)
        return folder

    def refused(self, why, log=None):
        """One try: a clear reason, nothing downloaded, both sides alive."""
        self.send(GUEST, f'gallery {MAP}\nstate')
        self.wait('reason', lambda: self.problem)
        require(why in self.problem, f'said {self.problem!r}')
        if log:
            self.wait('log line', lambda: any(log in l for l in self.log))
        require(self.docker('inspect', '-f', '{{.State.Running}}', self.cid) == 'true', 'server is gone')
        self.send(GUEST, f'shot {self.tmp}/shot')
        self.send(GUEST, 'say still here\nstate')
        n = len(self.states)
        self.wait('still connected', lambda: len(self.states) > n + 1)
        return self.problem

    def friend(self):
        web = ThreadingHTTPServer(('127.0.0.1', 0), Files)
        web.asked = []
        Thread(target=web.serve_forever, daemon=True).start()
        try:
            self.serve(ROOT / 'uplinkd-linux-arm64', self.games())
            seed(self.tmp / HOST / 'Uplink')
            self.app(HOST)
            self.online(HOST)
            self.send(HOST, f'gallery {MAP}')
            self.wait('host plays', lambda: self.views[HOST].arena == MAP)
            began = monotonic()
            self.app(GUEST, UPLINK_PACKS=f'http://127.0.0.1:{web.server_port}')
            self.online(GUEST)
            self.wait('lobby seen', lambda: MAP in self.views[GUEST].roster.values())
            seen = monotonic()
            self.send(GUEST, f'sidebar {MAP}')
            # 86 MB, checked, unpacked and written: as long as this Mac needs for it.
            until = monotonic() + 32
            self.wait('download', lambda: len(web.asked) == 2)
            while not self.installed and monotonic() < until:
                step = monotonic() + 1
                self.wait('install', lambda: self.installed or monotonic() > step)
            require(self.installed, 'never installed')
            self.wait('playing', lambda: (v := self.views[GUEST]).arena == MAP and v.me in v.players and v.players[v.me].seq > 32)
            require(len(web.asked) == 2 and web.asked[1] > 0, f'requests {web.asked}')
            return f'online after {seen-began:.1f} s, playing {monotonic()-seen:.1f} s after one click, download resumed at {web.asked[1]} bytes'
        finally:
            web.shutdown()

    def bare(self):
        self.serve(ROOT / 'uplinkd-linux-arm64')
        self.app(GUEST)
        self.online(GUEST)
        require(any('no games' in l for l in self.log), self.log)
        return self.refused('No game files')

    def other(self):
        folder = self.games()
        lines = (folder / 'pack.txt').read_text().split('\n', 1)
        (folder / 'pack.txt').write_text('ab' * 32 + '\n' + lines[1])
        self.serve(ROOT / 'uplinkd-linux-arm64', folder)
        self.app(GUEST)
        self.online(GUEST)
        return self.refused('version')

    def damaged(self):
        folder = self.games()
        (folder / str(MAP) / 'movers.bin').unlink()
        self.serve(ROOT / 'uplinkd-linux-arm64', folder)
        seed(self.tmp / GUEST / 'Uplink')
        self.app(GUEST)
        self.online(GUEST)
        self.send(GUEST, 'gallery %d' % MAP)
        self.wait('log line', lambda: any('movers.bin is missing' in l for l in self.log))
        self.send(GUEST, 'state')
        self.wait('reason', lambda: self.problem)
        require('incomplete' in self.problem, self.problem)
        return self.problem

    def old_server(self):
        self.serve(self.old / 'uplinkd-linux-arm64')
        self.app(GUEST)
        self.online(GUEST)
        return self.refused('needs an update')

    def old_app(self):
        self.serve(ROOT / 'uplinkd-linux-arm64', self.games())
        seed(self.tmp / GUEST / 'Uplink')
        # That app reads its script from a file only.
        script = self.tmp / 'script'
        script.write_text(f'connect {self.invite}\nwait 4096\nstate\nwait 8192\nstate\nwait 65536\n')
        self.app(HOST, self.old / 'Uplink.app/Contents', script)
        self.app(GUEST)
        self.online(GUEST)
        self.wait('both here', lambda: self.views[GUEST].people == 2)
        self.send(GUEST, f'gallery {MAP}')
        self.wait('new app plays', lambda: (v := self.views[GUEST]).arena == MAP and v.me in v.players and v.players[v.me].seq > 32)
        self.wait('old app connected', lambda: any(n == HOST and ': on, 2 people' in l for n, l in self.states))
        return 'the 0.3.3 app stays connected while this app plays'

    def close(self):
        for name, proc in self.processes.items():
            if name != 'server':
                proc.kill()
        if hasattr(self, 'cid'):
            sp.run(['docker', 'rm', '-f', '-v', self.cid], stdout=sp.DEVNULL, stderr=sp.DEVNULL)


CASES = dict(friend=Case.friend, bare=Case.bare, other=Case.other, damaged=Case.damaged, old=Case.old_server, older=Case.old_app)


def run(name, old, keep):
    with tempfile.TemporaryDirectory() as tmp:
        case = Case(Path(tmp), old)
        try:
            text = CASES[name](case)
            for shot in Path(tmp).glob('shot*'):
                if keep:
                    keep.mkdir(exist_ok=True, parents=True)
                    sp.run(['cp', shot, keep / f'{name}-{shot.name}'], check=True)
            return True, text
        except Exception as why:
            return False, f'{why!r}\n    ' + '\n    '.join(case.history)
        finally:
            case.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('cases', nargs='*', default=list(CASES))
    parser.add_argument('--old', type=Path, default=ROOT / 'release', help='folder with the released app and servers')
    parser.add_argument('--keep', type=Path, help='folder for the pictures')
    args = parser.parse_args()
    good = True
    with ThreadPoolExecutor() as pool:
        for name, (ok, text) in zip(args.cases, pool.map(lambda n: run(n, args.old.resolve(), args.keep), args.cases)):
            good &= ok
            print(f'{"PASS" if ok else "FAIL"} {name}: {text}', flush=True)
    raise SystemExit(not good)
