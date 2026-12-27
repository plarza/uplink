"""Seed isolated profiles from the local, release-pinned Fun archive."""
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def seed(home, dist=ROOT / 'dist', *, cold=False):
    catalog = (ROOT / 'client/game_pack_catalog.blood').read_text()
    match = re.search(r'\("fun\.upa",\s*(\d+),\s*"([a-f0-9]{64})"\)', catalog)
    if not match:
        raise ValueError('Missing Fun release pin. Run ./build.sh packs')
    size, digest = match.groups()
    archive = dist / 'fun.upa'
    cache = Path(home) / 'Fun'
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if cache.is_symlink():
        raise ValueError(cache)
    root = cache / digest
    with TemporaryDirectory(dir=cache) as tmp:
        stage = Path(tmp)
        data = archive.read_bytes()
        if len(data) != int(size) or sha256(data).hexdigest() != digest:
            raise ValueError(f'Local archive differs from the client catalog: {archive}')
        source = stage / 'fun.upa'
        source.write_bytes(data)
        if cold:
            source.replace(root.with_suffix('.upa'))
            return root
        # An unpacker older than the format it reads is no unpacker.
        tool = ROOT / 'dist/upa'
        sources = [p for p in (ROOT / 'scripts/archive/encoder.blood', ROOT / 'client/game_archive.blood') if p.is_file()]
        if sources and (not tool.is_file() or tool.stat().st_mtime < max(p.stat().st_mtime for p in sources)):
            tool.parent.mkdir(exist_ok=True)
            subprocess.run([ROOT / 'scripts/archive/pack.sh', '--build', tool], check=True)
        command = tool
        subprocess.run([command, '--unpack', source, stage], check=True)
        source.unlink()
        (stage / 'ready').write_text(digest)
        stage.rename(root)
    return root
