"""uv run --with pillow python games/test_goldworld_static.py"""

import struct
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import goldworld as world


def occupied(data, point):
    """A standing 32 × 32 × 72 player against the serialized half-spaces."""
    offset = 0
    while offset < len(data):
        count, = struct.unpack_from("<I", data, offset)
        offset += 4
        end = offset + count * world.PLANE.size
        if all(
            x * point[0] + y * point[1] + z * point[2]
            < d + 16 * (abs(x) + abs(y)) + 36 * abs(z)
            for x, y, z, d in world.PLANE.iter_unpack(data[offset:end])
        ):
            return True
        offset = end
    return False


class GoldWorld(unittest.TestCase):
    def test_flags_are_class_specific(self):
        for kind, flag in world.PASSABLE.items():
            self.assertTrue(world.solid(kind, 0, {}))
            self.assertFalse(world.solid(kind, flag, {}))
        self.assertTrue(world.solid("func_button", 1, {}))
        self.assertFalse(world.solid("func_door", 0, {"skin": "-3"}))
        self.assertTrue(world.solid("func_pendulum", 64, {}))

    def test_styles_keep_original_offsets(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            lighting = bytes([16, 0, 0, 0, 128, 0, 128, 0, 32])
            coords, _ = world.atlas([(1, 1, 0, 0)], lighting, out, {0: [0, 2]})
            with Image.open(out / "light.png") as image:
                self.assertEqual(image.getpixel(coords[0]), (144, 0, 32))

    def test_retail_door_clearance(self):
        for game, name, points in (
            ("cs", "cs_assault", [(696, 2208, 40), (-696, 2560, 376)]),
            ("tfc", "2fort", [(960, 3688, -644), (-1160, 1888, -196)]),
        ):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                if not (world.ROOT / world.MODS[game] / "maps" / (name + ".bsp")).exists():
                    self.skipTest("retail map unavailable")
                out = Path(tmp)
                world.compile_map(game, name, out)
                data = (out / "collision.bin").read_bytes()
                for point in points:
                    self.assertFalse(occupied(data, point), point)
                # The open panels still have collision.
                panel = (728, 2236, 40) if game == "cs" else (960, 3688, -716)
                self.assertTrue(occupied(data, panel))
                for path in out.glob("tex_*.png"):
                    with Image.open(path) as image:
                        if image.mode != "RGBA" or image.getextrema()[3] != (0, 255):
                            continue
                        encoded = out / "cutout.avif"
                        image.save(encoded, quality=80, speed=8, subsampling="4:4:4")
                        with Image.open(encoded) as decoded:
                            self.assertEqual(decoded.getextrema()[3], (0, 255))
                        break
                else:
                    self.fail("missing masked texture")


if __name__ == "__main__":
    unittest.main()
