"""Focused tests for the static IBSP baker. No retail archives required."""
from unittest import TestCase
from unittest.mock import patch as mock_patch

import numpy as np
from PIL import Image

import idworld


class StaticWorld(TestCase):
    def test_linear_patch_and_twisted_patch(self):
        control = np.zeros((9, 11), np.float32)
        control[:, :2] = np.indices((3, 3)).reshape(2, -1).T
        self.assertEqual(len(idworld.patch(control, 3, 3)), 6)
        control[:, 2] = control[:, 0]*control[:, 1]
        self.assertEqual(len(idworld.patch(control, 3, 3)), 4*4*6)
        control[:] = 0
        self.assertEqual(len(idworld.patch(control, 3, 3)), 0)

    def test_stage_coordinates_and_emission(self):
        shader = """{ map a tcmod scale 2 1 tcmod transform 1 0 0 1 .5 0 }
                    { map $lightmap blendfunc filter }
                    { map b blendfunc add rgbgen wave sin .25 .25 .25 1 }"""
        images = {"a.tga": Image.new("RGBA", (2, 2), (32, 64, 0, 255)),
                  "b.tga": Image.new("RGBA", (2, 2), (0, 16, 128, 255))}
        uv = np.eye(3)
        with mock_patch.object(idworld, "picture", lambda f, path: f[path]):
            image = idworld.diffuse(images, "", shader, uv=uv)
        np.testing.assert_allclose([1, 1, 1] @ uv, [2.5, 1, 1])
        self.assertEqual(image.getpixel((0, 0)), (32, 72, 64, 255))

    def test_terrain_retains_area_and_light_coordinates(self):
        points = np.zeros((3, 11), np.float32)
        points[:, :3] = np.eye(3)
        points[:, 5:7] = points[:, :2]
        points[:, 10] = [0, 255, 255]
        layers = list(idworld.terrain_layers(points))
        self.assertGreater(len(layers), 1)
        triangles = np.concatenate([a for _, a in layers]).reshape(-1, 3, 11)
        np.testing.assert_allclose(triangles[:, :, 5:7], triangles[:, :, :2])
        self.assertAlmostEqual(float(np.linalg.det(triangles[:, :, :3]).sum()), 1)

    def test_light_grid_ignores_solid_corners(self):
        lumps = [b""] * 16
        lumps[7] = np.array([0, 0, 0, 64, 64, 128], "<f4").tobytes()
        grid = np.zeros((8, 8), np.uint8)
        grid[0, :3], grid[1, :3] = [16, 16, 16], [48, 16, 16]
        lumps[15] = grid.tobytes()
        sample = idworld.grid_light(lumps, {})
        np.testing.assert_allclose(sample(np.array([32, 32, 64])), [32, 16, 16])
