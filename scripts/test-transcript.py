#!/usr/bin/env python3
"""What two people say in a call, in writing: the real server, scribe and app, hidden, with voices this Mac reads out.

Each line has to come to the right name, in the order it was said, soon after it was finished; be there for whoever
joins later; stay away from guests; and come out of an export."""
import json, os, re, socket, subprocess as sp, sys, tempfile
from pathlib import Path
from threading import Thread
from time import monotonic, sleep, time

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / 'dist'
os.environ['PATH'] += ':/usr/local/bin:/opt/homebrew/bin'
SAID = {
    'ann': ['Are we playing on the new map tonight, or should we wait for the others?', 'All right, then let us start with two against two.', 'My microphone was muted the whole time, sorry about that.'],
    'bob': ['Give me five minutes, I still have to finish my dinner.', 'The server feels a lot faster than it did last week.', 'I will send you the screenshot in the chat.'],
}
VOICE = {'ann': 'Samantha', 'bob': 'Daniel'}
plain = lambda s: re.sub(r'[^a-z0-9 ]', '', s.lower().replace('five', '5').replace('two', '2')).split()


def wrong(want, got):
    row = list(range(len(got) + 1))
    for i, a in enumerate(want, 1):
        new = [i]
        for j, b in enumerate(got, 1):
            new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + (a != b)))
        row = new
    return row[-1]


def speech(name, folder):
    """Their lines, turn about, on one recording."""
    out = bytearray()
    for n in range(3):
        for who in SAID:
            wav = folder / f'{who}{n}.pcm'
            if not wav.exists():
                sp.run(['say', '-v', VOICE[who], '-o', folder / f'{who}{n}.wav', '--data-format=LEI16@48000', SAID[who][n]], check=True)
                data = (folder / f'{who}{n}.wav').read_bytes()
                wav.write_bytes(data[data.index(b'data') + 8:])
            pcm = wav.read_bytes()
            out += pcm if who == name else bytes(len(pcm))
            out += bytes(int(96000 * .9) // 2 * 2)
    return bytes(out)


class Test:
    def __init__(self, tmp):
        self.tmp, self.apps, self.fails = tmp, {}, 0

    def check(self, what, ok, more=''):
        self.fails += not ok
        print('ok  ' if ok else 'FAIL', what, more, flush=True)

    def app(self, name, **more):
        home = self.tmp / name
        home.mkdir(exist_ok=True)
        env = dict(PATH=os.environ['PATH'], USER=name, HOME=str(home), UPLINK_SCRIPT='-', UPLINK_HOME=str(home / 'Uplink'), UPLINK_RES=str(DIST / 'Uplink.app/Contents/Resources'), **more)
        p = sp.Popen([DIST / 'Uplink.app/Contents/MacOS/Uplink'], stdin=sp.PIPE, stderr=sp.PIPE, text=True, env=env)
        log = []
        Thread(target=lambda: [log.append((monotonic(), l.rstrip())) for l in p.stderr], daemon=True).start()
        self.apps[name] = (p, log)

    def send(self, name, *lines):
        p, _ = self.apps[name]
        p.stdin.write('\n'.join(lines) + '\n')
        p.stdin.flush()

    def lines(self, name):
        """The transcript as this app shows it."""
        _, log = self.apps[name]
        n = len(log)
        self.send(name, 'state')
        sleep(.1)
        return [m[1] for _, l in log[n:] if (m := re.match(r'\s+\[Transcript\] [\d:]+ (.*)', l))]

    def run(self, cid, port):
        docker = lambda *a: sp.check_output(['docker', *a], text=True, stderr=sp.STDOUT).strip()
        until = monotonic() + 8
        while not (link := re.search(r'uplink://127\.0\.0\.1:\d+\?key=\w+&code=\w+', docker('logs', cid))):
            assert monotonic() < until, docker('logs', cid)
            sleep(.03)
        link = link[0]
        self.check('the server found its scribe', 'uplinkd: transcripts:' in docker('logs', cid))
        for name in SAID:
            pcm = speech(name, self.tmp)
            (self.tmp / f'{name}.speech').write_bytes(pcm)
        sleep(1)
        for name in SAID:
            self.app(name, UPLINK_SPEECH=str(self.tmp / f'{name}.speech'))
        for name in SAID:
            self.send(name, 'quiet', f'connect {link}')
        start = monotonic()
        want = [f'{who}: {SAID[who][n]}' for n in range(3) for who in SAID]
        self.send('ann', 'tab 2')
        seen, unfinished = {}, 0
        length = len(pcm) / 96000
        while monotonic() < start + length + 6 and len(seen) < 6:
            sleep(.15)
            self.send('ann', 'tab 2')
            now = self.lines('ann')
            unfinished = max(unfinished, sum(l.endswith(' ...') for l in now))
            for l in now:
                if not l.endswith(' ...') and l not in seen:
                    seen[l] = time()
        got = [l for l in self.lines('ann') if not l.endswith(' ...')]
        self.check('six things were said and six written down', len(got) == 6, '\n     '.join([''] + got))
        self.check('each by the right one, in order', [l.split(':')[0] for l in got] == [l.split(':')[0] for l in want])
        errors, words = sum(wrong(plain(a), plain(b)) for a, b in zip(want, got)), sum(len(plain(a)) for a in want)
        self.check('in their words', errors <= words // 16, f'{errors} of {words} wrong')
        self.check('and read along while they were said', unfinished > 0)
        self.check('for the other one too', [l for l in self.lines('bob') if not l.endswith(' ...')] == got)
        # Someone who comes later finds all of it; a guest none.
        self.app('late'); self.app('guest')
        self.send('late', f'connect {link}'); self.send('guest', f'connect {link.split("&code")[0]}&code=wrong')
        sleep(1)
        self.check('whoever comes later reads it all', self.lines('late') == got)
        self.check('a guest reads nothing', self.lines('guest') == [])
        for form, name in enumerate(('txt', 'md', 'srt', 'json')):
            path = self.tmp / f'out.{name}'
            # The form is the second choice of the dialog; Return saves.
            self.send('late', 'open export')
            sleep(.2)
            self.send('late', f'form {form}', 'key 36', f'picked 5 {path}')
            until = monotonic() + 4
            while not path.exists() and monotonic() < until:
                sleep(.05)
            text = path.read_text() if path.exists() else ''
            good = len(json.loads(text)) == 6 if name == 'json' and text else text.count('muted the whole time') == 1
            self.check(f'saved as {name}', good, f'{len(text)} bytes')
        # A piece ends a quarter of a second after its last sound.
        late = [round(seen[f"{l['name']}: {l['text']}"] - (l['at'] + l['ms'] - 240) / 1000, 2) for l in json.loads(text)]
        self.check('each was there soon after it was said', max(late) < 2, f'seconds: {late}')
        # The scribe falls over; the call goes on, and so does the writing.
        docker('exec', cid, 'sh', '-c', 'kill -9 $(grep -l uplinkd-scribe /proc/[0-9]*/cmdline | grep -v self | head -1 | cut -d/ -f3)')
        sleep(3)
        self.check('a scribe that fails is started again', 'starting it again' in docker('logs', cid) and docker('exec', cid, 'sh', '-c', 'grep -l uplinkd-scribe /proc/[0-9]*/cmdline | wc -l') != '0')
        self.check('and nothing written down is lost', self.lines('late') == got)


if __name__ == '__main__':
    began = monotonic()
    sp.run([ROOT / 'scripts/scribe.sh', 'model'], check=True)
    arch = 'arm64' if os.uname().machine == 'arm64' else 'x86_64'
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(('127.0.0.1', 0))
        port = str(s.getsockname()[1])
    with tempfile.TemporaryDirectory(dir=DIST) as tmp:
        tmp = Path(tmp)
        (tmp / 'data').mkdir()
        cid = sp.check_output(['docker', 'run', '--rm', '-d', '--entrypoint', '/bin/uplinkd', '-p', f'127.0.0.1:{port}:{port}/udp', '-v', f'{DIST}/uplinkd-linux-{arch}:/bin/uplinkd:ro',
                               '-v', f'{DIST}/uplinkd-scribe-linux-{arch}:/bin/uplinkd-scribe:ro', '-v', f'{DIST}/scribe.gguf:/bin/scribe.gguf:ro', 'postgres:18', '--no-router', '--dir', '/data',
                               '--address', f'127.0.0.1:{port}', '--port', port], text=True).strip()
        t = Test(tmp)
        try:
            t.run(cid, port)
        finally:
            for p, _ in t.apps.values():
                p.kill()
            print(sp.run(['docker', 'logs', cid], capture_output=True, text=True).stderr[-1500:] if t.fails else '', end='')
            sp.run(['docker', 'rm', '-f', '-v', cid], stdout=sp.DEVNULL)
    print(f"{'FAIL' if t.fails else 'PASS'} {monotonic() - began:.1f}s")
    sys.exit(bool(t.fails))
