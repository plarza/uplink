"""Apply only source-matched replacements to a new private staging tree."""
import argparse
import csv
from hashlib import sha256
import lzma
from pathlib import Path
import re
import shutil

import compact

patterns = {
    'mesh': r'Games/[0-9]+/mesh\.bin\.lzma',
    'motion': r'Games/actors/[0-9]+/[a-zA-Z0-9_-]+/motion\.bin\.lzma',
    'sky': r'Games/sky/[0-9a-f]{64}\.rgba\.lzma',
}


def stage(source, overlay, dest, kinds):
    if not (overlay/'ready').exists():
        raise ValueError('overlay is incomplete')
    dest.mkdir()
    shutil.copytree(source/'Games', dest/'Games')
    keys = {}
    savings = 0
    with (overlay/'metrics.csv').open() as report:
        for row in csv.DictReader(report):
            name = row['path']
            kind = row['kind']
            if kind not in kinds or row['original'] == row['result']:
                continue
            if not re.fullmatch(patterns[kind], name):
                raise ValueError(name)
            path = dest/name
            old = path.read_bytes()
            new = (overlay/name).read_bytes()
            if sha256(old).hexdigest() != row['source_sha256'] or sha256(new).hexdigest() != row['result_sha256']:
                raise ValueError(f'stale input or replacement for {name}')
            if kind == 'sky':
                key = path.name.split('.')[0]
                digest = sha256(compact.restore(lzma.decompress(new))).hexdigest()
                keys[key] = digest
                path.unlink()
                path = path.with_name(digest+'.rgba.lzma')
            path.write_bytes(new)
            savings += len(old)-len(new)
    refs = set()
    for desc in (dest/'Games/sky').glob('*.sky'):
        data = desc.read_text()
        key = data.split()[2]
        if key in keys:
            desc.write_text(data.replace(key, keys[key]))
            refs.add(key)
    if refs != keys.keys():
        raise ValueError('unreferenced replacement sky')
    print(f'Staged {dest}, saved {savings:,} payload bytes, rekeyed {len(keys)} skies')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    for arg in ('source', 'overlay', 'dest'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--kinds', nargs='+', choices=patterns, default=list(patterns))
    a = parser.parse_args()
    stage(a.source, a.overlay, a.dest, a.kinds)
