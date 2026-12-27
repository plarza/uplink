"""Build the actual decoder, time both directions, verify every file and test staging."""
import argparse
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from time import perf_counter
from zipfile import ZIP_DEFLATED, ZipFile


def measure(label, action, path):
    start = perf_counter()
    action()
    seconds = perf_counter() - start
    print(f"{label:16} {path.stat().st_size:12,} bytes {seconds:8.3f}s", flush=True)


def compare(root, stage):
    def files(path):
        return sorted(p.relative_to(path) for p in path.rglob("*") if p.is_file())

    names = files(root / "Games")
    assert names == files(stage / "Games")
    for name in names:
        assert (root / "Games" / name).read_bytes() == (stage / "Games" / name).read_bytes(), name
    print(f"{len(names)} files match byte for byte")


def benchmark(root, tmp, exe):
    archive = tmp / "games.upa"
    stage = tmp / "stage"
    stage.mkdir()
    files = sorted(p for p in (root / "Games").rglob("*") if p.is_file())
    print(f"source           {sum(p.stat().st_size for p in files):12,} bytes")
    measure("UPA1 pack", lambda: run([exe, root, archive], check=True), archive)
    extract = [exe, "--unpack", archive, stage]
    measure("UPA1 unpack", lambda: run(extract, check=True), archive)
    compare(root, stage)

    reference = tmp / "reference.zip"

    def compress():
        with ZipFile(reference, "w", ZIP_DEFLATED) as z:
            for f in files:
                z.write(f, f.relative_to(root))

    def expand():
        with ZipFile(reference) as z:
            z.extractall(tmp / "reference")

    measure("ZIP deflate", compress, reference)
    measure("ZIP extract", expand, reference)

    def reject():
        assert run(extract, capture_output=True).returncode == 1

    reject()  # Already installed
    stage.rename(tmp / "original")
    stage.mkdir()
    outside = tmp / "outside"
    outside.mkdir()
    (stage / "Games").symlink_to(outside)
    reject()
    assert not list(outside.iterdir())
    (stage / "Games").unlink()
    with archive.open("r+b") as f:
        f.seek(archive.stat().st_size // 2)
        byte = f.read(1)[0]
        f.seek(-1, 1)
        f.write(bytes([byte ^ 1]))
    reject()
    assert not list(stage.iterdir())
    print("Existing tree, symlink and corrupt payload rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        binary = args.exe or folder / "upa"
        if not args.exe:
            run([Path(__file__).with_name("pack.sh"), "--build", binary], check=True)
        benchmark(args.root.resolve(), folder, binary.resolve())
