"""Counter-Strike's models.

cspack.py OUT writes OUT/files/actors/1. Players are real skeletons (csrig), first-person models carry normals (csview).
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


if __name__ == '__main__':
    main(sys.argv[1])
