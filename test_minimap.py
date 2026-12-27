import math
import random
import unittest

import minimap

SIZE = 273


def draw(enemies, allies=(), blobs=(), r=12):
    rnd = random.Random(1)
    img = bytearray()
    for _ in range(SIZE * SIZE):
        n = rnd.randrange(20)
        img += bytes((40 + n, 60 + n, 45 + n))

    def put(x, y, c):
        if 0 <= x < SIZE and 0 <= y < SIZE:
            img[(y * SIZE + x) * 3:(y * SIZE + x) * 3 + 3] = bytes(c)

    for group, ring in ((allies, (40, 130, 210)), (enemies, (205, 40, 40))):
        for cx, cy in group:
            for y in range(cy - r, cy + r + 1):
                for x in range(cx - r, cx + r + 1):
                    d = math.hypot(x - cx, y - cy)
                    if d <= r:
                        put(x, y, ring if d > r - 2 else (150, 110 + (x % 5) * 10, 90))
    for cx, cy, h in blobs:  # věže a minioni
        for y in range(cy - h, cy + h + 1):
            for x in range(cx - h, cx + h + 1):
                put(x, y, (220, 40, 40))
    return bytes(img)


class Minimap(unittest.TestCase):
    def test_counts_only_enemies(self):
        enemies = [(60, 60), (200, 90), (130, 210)]
        rgb = draw(enemies, [(100, 100), (30, 240)], [(240, 30, 5), (220, 50, 5), (90, 160, 1), (94, 160, 1), (150, 60, 9)])
        got = minimap.find_enemies(rgb, SIZE)
        self.assertEqual(len(got), 3)
        for e in enemies:
            self.assertLess(min(math.hypot(e[0] - x, e[1] - y) for x, y, _ in got), 3)

    def test_touching_icons_and_corner(self):
        self.assertEqual(len(minimap.find_enemies(draw([(100, 100), (122, 104), (258, 14)]), SIZE)), 3)

    def test_empty_and_red_screen(self):
        self.assertEqual(minimap.find_enemies(draw([]), SIZE), [])
        self.assertEqual(minimap.find_enemies(bytes((200, 30, 30)) * SIZE * SIZE, SIZE), [])


def frame(rgb, x0, y0, x1, y1, fill=False):
    img = bytearray(rgb)
    for y in range(max(0, y0), min(SIZE, y1 + 1)):
        for x in range(max(0, x0), min(SIZE, x1 + 1)):
            if fill or x in (x0, x0 + 1, x1 - 1, x1) or y in (y0, y0 + 1, y1 - 1, y1):
                img[(y * SIZE + x) * 3:(y * SIZE + x) * 3 + 3] = b"\xf5\xf5\xf5"
    return bytes(img)


class Camera(unittest.TestCase):
    def test_center_of_frame(self):
        x, y = minimap.find_camera(frame(draw([(110, 100), (200, 200)]), 80, 90, 150, 132), SIZE)
        self.assertAlmostEqual(x * SIZE, 115, delta=2)
        self.assertAlmostEqual(y * SIZE, 111, delta=2)

    def test_nothing_or_solid_white(self):
        self.assertIsNone(minimap.find_camera(draw([(60, 60)]), SIZE))
        self.assertIsNone(minimap.find_camera(frame(draw([]), 80, 90, 150, 132, fill=True), SIZE))


if __name__ == "__main__":
    unittest.main()
