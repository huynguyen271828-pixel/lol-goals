import unittest

import core
import demo
import objektivy
import zive

US, THEM = "Demo Hráč", "Soupeř 1"
CFG = core.DEFAULT_CONFIG["upozorneni"]


def game(t, *events, mode="CLASSIC", vision=0.0, items=(), dead=False):
    snap = demo.snapshot(t)
    snap["gameData"]["gameMode"] = mode
    snap["events"]["Events"] = [{"EventName": n, "EventTime": at, "KillerName": who, **({"DragonType": kind[0]} if kind else {})}
                                for n, at, who, *kind in events]
    snap["allPlayers"][0].update(isDead=dead, items=[{"itemID": i, "count": 1} for i in items])
    snap["allPlayers"][0]["scores"]["wardScore"] = vision
    return core.parse(snap)


def clocks(*a, **kw):
    return [(c["kind"], c["left"]) for c in objektivy.clocks(game(*a, **kw))]


def drakes(*times, who=US):
    return [("DragonKill", t, who, "Fire") for t in times]


class Clocks(unittest.TestCase):
    def test_start(self):
        self.assertEqual(clocks(60), [("drake", 240), ("grubs", 420)])
        self.assertEqual(clocks(310), [("drake", 0), ("grubs", 170)])  # už je na mapě

    def test_dragon_returns_after_five_minutes(self):
        self.assertEqual(clocks(400, *drakes(348.8))[0], ("drake", 249))

    def test_soul_point_and_elder(self):
        three = drakes(300, 600, 900, who=THEM)
        self.assertEqual(objektivy.clocks(game(950, *three))[0]["soul"], [False])
        self.assertEqual(objektivy.clocks(game(2300, *three, *drakes(1300, 1700, 2100)))[0]["soul"], [True, False])
        soul = three + drakes(1200, who=THEM)
        self.assertEqual(objektivy.clocks(game(1260, *soul))[0], {"kind": "elder", "at": 1560, "soul": [], "left": 300})
        self.assertEqual(clocks(1620, *soul, ("DragonKill", 1600, US, "Elder"))[0], ("elder", 340))

    def test_pit_goes_from_grubs_to_herald_to_baron(self):
        grubs = [("HordeKill", t, THEM) for t in (500, 505, 510)]
        self.assertEqual(clocks(520, *grubs[:2])[1], ("grubs", 0))
        self.assertEqual(clocks(520, *grubs)[1], ("herald", 380))
        self.assertEqual(clocks(890)[1], ("herald", 10))  # gruby nikdo nevzal a zmizely
        self.assertEqual(clocks(1000, ("HeraldKill", 950, US))[1], ("baron", 200))
        self.assertEqual(clocks(1190)[1], ("baron", 10))
        self.assertEqual(clocks(1500, ("BaronKill", 1400, US))[1], ("baron", 260))

    def test_hidden_when_times_do_not_match_the_patch(self):
        self.assertEqual(clocks(700, *drakes(320, 500)), [("grubs", 0)])  # drak po třech minutách být nemůže
        self.assertEqual(clocks(1100, ("BaronKill", 1000, US)), [("drake", 0)])

    def test_only_on_the_rift(self):
        for mode in ("KIWI", "ARAM", "PRACTICETOOL"):
            self.assertEqual(clocks(400, mode=mode), [])


class Reminders(unittest.TestCase):
    def run_game(self, *states):
        r = objektivy.Reminders(CFG)
        return r, [(round(st.time), what) for st in states for what in r.update(st)]

    def test_each_objective_once(self):
        _, told = self.run_game(*(game(t, vision=t) for t in range(200, 480, 5)))
        self.assertEqual(told, [(240, "objektiv"), (420, "objektiv")])

    def test_new_dragon_is_announced_again(self):
        _, told = self.run_game(*(game(t, *(drakes(310) if t >= 310 else []), vision=t) for t in range(545, 560)))
        self.assertEqual(told, [(550, "objektiv")])

    def test_wards(self):
        quiet = [game(t, vision=2 if t < 500 else 3) for t in range(300, 700, 10)]
        r, told = self.run_game(*quiet)
        self.assertEqual([x for x in told if x[1] == "wardy"], [(480, "wardy"), (680, "wardy")])  # 3 minuty od posledního růstu
        self.assertEqual(r.wards(quiet[-1]), {"minutes": 3, "alert": True, "control": False})
        self.assertTrue(r.wards(game(700, vision=3, items=[2055]))["control"])

    def test_start_of_game_and_death(self):
        _, told = self.run_game(*(game(t, dead=270 <= t < 290) for t in range(0, 330, 10)))
        self.assertEqual([x for x in told if x[1] == "wardy"], [(290, "wardy")])  # počítá se od 1:30, mrtvý warda nedá

    def test_new_game_starts_over(self):
        r, _ = self.run_game(game(900, vision=5), game(1200, vision=5))
        r.update(game(10))
        self.assertFalse(r.wards(game(100))["alert"])

    def test_live_screen(self):
        r, _ = self.run_game(st := game(1000))
        d = zive.build(st, [], wards=r.wards(st))
        self.assertEqual(([c["kind"] for c in d["objectives"]], d["wards"]["alert"]), (["drake", "herald"], False))
        aram = game(1000, mode="KIWI")
        self.assertIsNone(r.wards(aram))
        self.assertEqual(r.update(aram), [])


if __name__ == "__main__":
    unittest.main()
