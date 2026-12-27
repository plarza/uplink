#!/usr/bin/env python3
"""From a click on a lobby in the channel list to the first finished frame, in the real client.

One hidden client sits in a lobby. A second, freshly started, sees it in its
channel list, waits as long as asked and clicks the row. Clock: the client's.
Usage: python3 scripts/bench-click.py [--wait 0 4] [--maps 13 275 514 768]
"""
import argparse
import re
import runpy
import tempfile
from pathlib import Path
from time import monotonic, sleep

fun = runpy.run_path(str(Path(__file__).with_name('test-fun.py')))
Trial, NAMES = fun['Trial'], fun['NAMES']


class Click(Trial):
    maps, waits = (), ()

    def sample(self, name, line):
        if name == NAMES[1]:
            if m := re.match(r'(click|opened) (\d+)', line):
                self.at[m[1]] = int(m[2])
            if m := re.match(r'first \S*/(\d+) (\d+)', line):
                self.at['first'] = int(m[2])

    def play(self):
        self.deadline = monotonic() + 600
        host, guest = NAMES
        for pause in self.waits:
            for arena in self.maps:
                self.at = {}
                self.send(host, f'gallery {arena}')
                self.wait('host in', lambda: self.views[host].arena == arena and arena in self.views[guest].roster.values())
                sleep(pause)
                self.send(guest, f'sidebar {arena}')
                self.wait('first frame', lambda: 'first' in self.at)
                ms = lambda k: f"{(self.at[k]-self.at['click'])/1000:.0f}" if k in self.at else '-'
                print(f'lobby seen {pause} s  map {arena}  click to first frame {ms("first")} ms', flush=True)
                for n in (guest, host):
                    self.send(n, 'arena 65535')
                self.wait('out', lambda: self.membership(arena, []))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--maps', type=int, nargs='+', default=[13, 275, 514, 768])
    parser.add_argument('--wait', type=float, nargs='+', default=[0, 4])
    args = parser.parse_args()
    # Every map as packed, not the duel's four with their moved spawns.
    Trial.run.__globals__['fixtures'] = lambda _: Trial.run.__globals__['ROOT'] / 'server/Games'
    trial = Click()
    trial.maps, trial.waits = args.maps, args.wait
    with tempfile.TemporaryDirectory() as directory:
        trial.run(Path(directory))
