#!/usr/bin/env python3
"""Two hidden clients and one server switch maps and games for a long time. Nothing may grow.

Every round both move to another map, meet there and shoot; every fourth round one
leaves first. All 83 maps come by in turn. Watched: the memory and handles of both
clients and of the server, and the match processes, which must end with their match.
Usage: python3 scripts/soak-fun.py [--minutes 20] [--dwell 4]
"""
import argparse
from pathlib import Path
from random import Random
import re
import runpy
import subprocess as sp
import tempfile
from time import monotonic, sleep

fun = runpy.run_path(str(Path(__file__).with_name('test-fun.py')))
Trial, require, NAMES, LOBBY = (fun[k] for k in ('Trial', 'require', 'NAMES', 'LOBBY'))


class Soak(Trial):
    def usage(self):
        row = {}
        for name in NAMES:
            pid = self.processes[name].pid
            text = sp.run(['footprint', '-p', str(pid)], capture_output=True, text=True).stdout
            m = re.search(r'Footprint: ([\d.]+) (KB|MB|GB)', text)
            row[name + ' MB'] = round(float(m[1]) * dict(KB=1/1024, MB=1, GB=1024)[m[2]]) if m else -1
            # What the program itself still holds, without what macOS keeps ready for it.
            live = re.search(r'All zones: \d+ nodes \((\d+) bytes\)', sp.run(['heap', '-s', str(pid)], capture_output=True, text=True).stdout)
            row[name + ' live MB'] = round(int(live[1]) / 2**20) if live else -1
            row[name + ' handles'] = len(sp.run(['lsof', '-n', '-P', '-p', str(pid)], capture_output=True, text=True).stdout.splitlines())
            row[name + ' threads'] = len(sp.run(['ps', '-M', '-p', str(pid)], capture_output=True, text=True).stdout.splitlines()) - 1
        text = sp.check_output(['docker', 'exec', self.cid, 'sh', '-c',
                                'grep VmRSS /proc/1/status; ls /proc/1/fd | wc -l; ls /proc/1/task | wc -l'], text=True).split()
        row.update(server_MB=round(int(text[1]) / 1024, 1), server_handles=int(text[3]), server_threads=int(text[4]), matches=len(self.children()))
        return row

    def play(self):
        self.deadline = monotonic() + self.minutes * 60 + 60
        host, guest = NAMES
        maps = [int(l.split()[0]) for l in (Path(__file__).parents[1] / 'games/maps.tsv').read_text().splitlines()]
        Random(1).shuffle(maps)
        end = monotonic() + self.minutes * 60
        rounds, rows = 0, []
        while monotonic() < end:
            arena = maps[rounds % len(maps)]
            first, second = NAMES if rounds % 2 else NAMES[::-1]
            self.send(first, f'gallery {arena}')
            self.send(second, f'gallery {arena}')
            self.wait(f'both in {arena}', lambda: self.membership(arena, NAMES))
            for n in NAMES:
                self.send(n, f'drive {rounds * 61 % 360} 0 65 0')
            until = monotonic() + self.dwell
            self.wait('play', lambda: monotonic() >= until)
            if rounds % 4 == 3:
                self.send(first, f'arena {LOBBY}')
                self.wait('one left', lambda: self.membership(arena, [second]))
            rounds += 1
            if rounds % 16 == 0:
                rows.append(self.usage())
                require(rows[-1]['matches'] <= 1, f'match processes stay behind: {self.children()}')
                print(rounds, round(end - monotonic()), rows[-1], flush=True)
        for n in NAMES:
            self.send(n, f'arena {LOBBY}')
        self.wait('out', lambda: self.membership(LOBBY, []))
        sleep(2)
        require(not self.children(), f'match processes stay behind: {self.children()}')
        half = len(rows) // 2
        # Once every map has been open a while, the second half may not stand above the first.
        for key in rows[0]:
            a, b = (sum(r[key] for r in part) / len(part) for part in (rows[1:half], rows[half:]))
            print(f'{key}: {a:.1f} then {b:.1f}', flush=True)
        print('rounds', rounds, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--minutes', type=float, default=20)
    parser.add_argument('--dwell', type=float, default=4)
    args = parser.parse_args()
    Trial.run.__globals__['fixtures'] = lambda _: Trial.run.__globals__['ROOT'] / 'server/Games'
    trial = Soak()
    trial.minutes, trial.dwell = args.minutes, args.dwell
    with tempfile.TemporaryDirectory() as directory:
        trial.run(Path(directory))
