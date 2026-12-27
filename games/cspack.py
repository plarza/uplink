"""Counter-Strike's models.

games/cspack.py OUT, in the layout of notes/pack-handover.md. Players are
real skeletons (csrig), first-person models carry normals (csview).
"""
import sys
from pathlib import Path

import csrig
import csview
from goldactors import GUNS


def main(out):
    files = Path(out)/'files'
    actors = files/'actors/1'
    csrig.bake(actors)
    for n, model in enumerate(GUNS[1], 1):
        csview.bake(actors, n, model[2:])
    (Path(out)/'drop.txt').write_text('actors/1/player*\nactors/1/view*\nactors/1/held*\nactors/1/item*\n')


if __name__ == '__main__':
    main(sys.argv[1])
