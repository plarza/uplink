"""GoldSrc IDSP v2 sprites and WAD3 decals, with frame offsets and palette modes."""
from hashlib import sha256
from struct import pack, unpack_from

from PIL import Image


def indexed(data, size, palette, mode):
    image = Image.frombytes("P", size, data)
    image.putpalette(palette)
    if mode == 3:
        image.info["transparency"] = 255
    elif mode == 2:
        image.putpalette(palette[-3:] * 256)
        image.info["transparency"] = bytes(range(256))
    return image


def sprite(path):
    data = path.read_bytes()
    magic, version, orientation, mode, radius, w, h, count, beam, sync, colors = unpack_from("<4s3If3IfIH", data)
    if magic != b"IDSP" or version != 2 or mode > 3 or colors > 256:
        raise ValueError(path)
    offset = 42 + colors * 3
    palette = data[42:offset]
    for i in range(count):
        group, = unpack_from("<I", data, offset)
        offset += 4
        durations = [0.]
        if group:
            n, = unpack_from("<I", data, offset)
            durations = unpack_from(f"<{n}f", data, offset+4)
            offset += 4+n*4
        for j, duration in enumerate(durations):
            x, y, width, height = unpack_from("<4i", data, offset)
            offset += 16
            image = indexed(data[offset:offset+width*height], (width, height), palette, mode)
            offset += width*height
            yield image, ("opaque", "add", "blend", "test")[mode], (orientation, mode, i, j, duration, x, y, beam, sync)


def decals(path):
    data = path.read_bytes()
    magic, count, directory = unpack_from("<4sII", data)
    if magic != b"WAD3":
        raise ValueError(path)
    for i in range(count):
        start, size, _, kind, compression, name = unpack_from("<IIIBBxx16s", data, directory + i*32)
        if kind != 67 or compression:
            raise ValueError((path, name))
        w, h, first, _, _, final = unpack_from("<6I", data, start+16)
        offset = start+final+(w//8)*(h//8)
        colors, = unpack_from("<H", data, offset)
        palette = data[offset+2:offset+2+colors*3]
        if colors != 256 or offset+2+len(palette) > start+size:
            raise ValueError((path, name, colors))
        # Decals ending in blue are ordinary masked textures. Others tint the
        # surface with the final palette colour, using indices as coverage.
        mode = 3 if palette[-3:] == bytes([0, 0, 255]) else 2
        image = indexed(data[start+first:start+first+w*h], (w, h), palette, mode)
        yield name.split(b"\0")[0].decode("latin1"), image, "test" if mode == 3 else "blend"


def export(root, dest):
    images = dest / "images"
    images.mkdir(exist_ok=True, parents=True)
    files = dest / "files/gold"
    files.mkdir(exist_ok=True, parents=True)
    rows, frames, marks = {}, [], []

    def save(image, alpha, source):
        w, h = image.size
        key = sha256(pack("<II", w, h) + image.convert("RGBA").tobytes()).hexdigest()[:16]
        if key not in rows:
            image.save(images / f"{key}.png")
            rows[key] = f"{key}\t{w}\t{h}\t{alpha}\teffect\t{source}\n"
        return key

    for mod in ("valve", "tfc"):
        for path in sorted((root / mod / "sprites").glob("*.spr")):
            src = path.relative_to(root).as_posix()
            for image, alpha, fields in sprite(path):
                key = save(image, alpha, src)
                frames.append("\t".join(map(str, (src, key, *fields)))+"\n")
        path = root / mod / "decals.wad"
        for name, image, alpha in decals(path):
            key = save(image, alpha, f"{mod}/decals.wad:{name}")
            marks.append(f"{mod}\t{name}\t{key}\n")
    (dest / "images.tsv").write_text("".join(rows.values()))
    (files / "sprites.tsv").write_text("".join(frames))
    (files / "decals.tsv").write_text("".join(marks))
