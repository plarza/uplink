#!/usr/bin/env python3
"""Launch the local Mac build with a private profile and a temporary loopback server."""
import os
from tempfile import TemporaryDirectory
from fun_cache import seed
from pathlib import Path
import re
import socket
import subprocess as sp
import sys
import time

dist = Path(__file__).resolve().parents[1] / 'dist'
app = dist / 'Uplink.app/Contents'
os.environ['PATH'] += ':/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin'


def docker(*args):
    return sp.check_output(['docker', *args], text=True, stderr=sp.STDOUT, timeout=16).strip()


def play(check, profile):
    if not check:
        seed(profile, dist)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1', 0))
        port = str(sock.getsockname()[1])
    cid = docker('run', '--rm', '-d', '--entrypoint', '/uplinkd',
                 '-p', f'127.0.0.1:{port}:{port}/udp',
                 '-v', f'{dist}/uplinkd-linux-arm64:/uplinkd:ro',
                 '-v', f'{dist}/server/Games:/data/Games:ro', 'postgres:18',
                 '--no-router', '--dir', '/data', '--address', '127.0.0.1:' + port, '--port', port)
    try:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            invite = re.search(r'uplink://127\.0\.0\.1:\d+\?key=\w+&code=\w+', docker('logs', cid))
            if invite:
                break
            time.sleep(.032)
        else:
            raise RuntimeError('Local game server did not return an invite')
        env = {key: value for key, value in os.environ.items() if not key.startswith('UPLINK_')}
        env.update(UPLINK_BACKGROUND='1', UPLINK_HOME=str(profile), UPLINK_RES=str(app / 'Resources'))
        program = app / 'MacOS/Uplink'
        if check:
            sp.run([program, '--version'], check=True, env=env)
            return
        sp.run([program, invite[0]], env=env, check=True)
    finally:
        docker('rm', '-f', '-v', cid)


if __name__ == '__main__':
    with TemporaryDirectory(prefix='uplink-play-') as tmp:
        play('--check' in sys.argv, Path(tmp))
