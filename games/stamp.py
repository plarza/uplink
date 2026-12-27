"""Write Games/pack.txt: which client pack these server maps belong to, and every file with its size.

python3 games/stamp.py dist/server/Games dist/fun.upa
python3 games/stamp.py --pair SERVER_GAMES UNPACKED_PACK/Games
python3 games/stamp.py --check dist/server/Games client/game_pack_catalog.blood
The server reads it before it opens a game (server/game_library.blood).
"""
from hashlib import file_digest
from pathlib import Path
import re
import struct
import sys

NAME = 'pack.txt'


def listing(games):
    files = sorted(p for p in games.rglob('*') if p.is_file() and p.name != NAME and not p.name.startswith('.'))
    return ''.join(f'{p.relative_to(games)} {p.stat().st_size}\n' for p in files)


def stamp(games, archive):
    with archive.open('rb') as f:
        digest = file_digest(f, 'sha256').hexdigest()
    part = games / (NAME + '.part')
    part.write_text(digest + '\n' + listing(games))
    part.replace(games / NAME)
    return digest


def check(games, catalog):
    """The reason these maps cannot be released, or None."""
    try:
        digest, rest = (games / NAME).read_text().split('\n', 1)
    except (OSError, ValueError):
        return f'{games} has no {NAME}. Run: python3 games/stamp.py {games} dist/fun.upa'
    pinned = re.search(r'"fun\.upa", *\d+, *"([0-9a-f]{64})"', catalog.read_text())[1]
    if digest != pinned:
        return f'{games} belongs to pack {digest[:16]}, but the app downloads {pinned[:16]}'
    if rest != listing(games):
        return f'{games} changed after it was stamped'
    return None


def pair(games, client):
    """The maps whose walls differ in size between a server's files and an unpacked pack."""
    wrong = []
    for folder in sorted((p for p in games.iterdir() if p.name.isdigit()), key=lambda p: int(p.name)):
        packed = client / folder.name / 'collision.bin.lzma'
        head = packed.read_bytes()[:8] if packed.is_file() else b'\0' * 8
        size = struct.unpack_from('<I', head, 4)[0] * (4 if head[:4] == b'UTH1' else 1)
        if head[:4] not in (b'UTH1', b'UTP1') or size != (folder / 'collision.bin').stat().st_size:
            wrong.append(folder.name)
    return f'server and client walls differ on {len(wrong)} maps: {" ".join(wrong)}' if wrong else None


if __name__ == '__main__':
    if sys.argv[1] == '--pair':
        sys.exit(pair(Path(sys.argv[2]), Path(sys.argv[3])))
    if sys.argv[1] == '--check':
        sys.exit(check(Path(sys.argv[2]), Path(sys.argv[3])))
    print(stamp(Path(sys.argv[1]), Path(sys.argv[2])))
