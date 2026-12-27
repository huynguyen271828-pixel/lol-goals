import unittest

import monitory
from monitory import Monitor

LEFT, MAIN, RIGHT = Monitor(-1920, -397, 0, 635), Monitor(0, 0, 1920, 1032, True), Monitor(1920, -260, 3840, 772)
ALL = [LEFT, MAIN, RIGHT]
GAME = (112, 0, 1808, 1032)


class Placing(unittest.TestCase):
    def test_leaves_the_game_monitor(self):
        self.assertEqual(monitory.moved((12, 170, 280, 540), GAME, ALL), (1932, -90, 268, 370))
        on_right = (2000, -200, 3000, 700)
        self.assertEqual(monitory.moved((1932, -90, 2200, 280), on_right, ALL), (12, 170, 268, 370))
        self.assertEqual(monitory.other(MAIN, [LEFT, MAIN]), LEFT)

    def test_stays_when_not_in_the_way_or_nowhere_to_go(self):
        self.assertIsNone(monitory.moved((-1900, 0, -1600, 300), GAME, ALL))
        self.assertIsNone(monitory.moved((12, 170, 280, 540), GAME, [MAIN]))

    def test_window_fits_on_smaller_monitor(self):
        small = Monitor(1920, 0, 3286, 728)
        x, y, w, h = monitory.moved((500, 100, 1900, 1000), GAME, [MAIN, small])
        self.assertTrue(small.left <= x and x + w <= small.right and small.top <= y and y + h <= small.bottom)

    def test_window_fills_the_monitor_beside_the_game(self):
        self.assertEqual(monitory.filled((12, 10, 1250, 890), GAME, ALL), (1913, -260, 1934, 1039))
        self.assertEqual(monitory.filled((-1900, 0, -900, 500), GAME, ALL)[0], -1927)  # zůstane, kde je
        self.assertIsNone(monitory.filled((12, 10, 1250, 890), GAME, [MAIN]))

    def test_new_window_opens_beside_the_game(self):
        self.assertEqual(monitory.start_place(None, ALL), (2260, -184, 1240, 880))  # League neběží
        self.assertEqual(monitory.start_place((2000, -200, 3000, 700), ALL), (340, 76, 1240, 880))
        self.assertIsNone(monitory.start_place(GAME, [MAIN]))

    def test_moves_once_so_the_user_can_drag_it_back(self):
        k, box = monitory.Keeper(), (12, 170, 280, 540)
        self.assertIsNone(k.step(None, box, screens=ALL))
        self.assertIsNotNone(k.step(GAME, box, screens=ALL))
        self.assertIsNone(k.step(GAME, box, screens=ALL))
        self.assertIsNotNone(k.step((2000, -200, 3000, 700), (2000, 0, 2300, 300), screens=ALL))


if __name__ == "__main__":
    unittest.main()
