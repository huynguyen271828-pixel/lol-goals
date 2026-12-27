import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import buildy
import ceny
import core
import demo
import zive

ANSWER = '''class LolGetChampionAnalysis: data
class Data: summary,core_items,boots,starter_items,last_items,fourth_items,skill_masteries
class Summary: positions
class CoreItems: ids,ids_names,play,pick_rate

LolGetChampionAnalysis(Data(Summary(null),CoreItems([3032],["Yun Tal"],58,0.19),CoreItems([3006],["Berserker's Greaves"],39443,0.93),null,[CoreItems([3085],["Runaan's \\"Hurricane\\""],4415,0.68)],[],null))'''


def row(*ids, play=5000, rate=.5):
    return {"ids": list(ids), "ids_names": [f"item {i}" for i in ids], "play": play, "pick_rate": rate}


def stats(core_play=5000, boots=5000, **more):
    return {"boots": row(3006, play=boots), "core_items": row(1, 2, 3, play=core_play), "last_items": [row(5), row(6), row(7), row(8)],
            "fourth_items": [row(3), row(10), row(11, play=20)], "fifth_items": [row(10), row(3006), row(12)], **more}


def game(mode="ARAM", key="MissFortune", position=""):
    return SimpleNamespace(mode=mode, player={"rawChampionName": f"game_character_displayname_{key}", "position": position})


class Data(unittest.TestCase):
    def test_parse(self):
        d = buildy.parse(ANSWER)["data"]
        self.assertEqual((d["summary"], d["boots"]["ids"], d["last_items"][0]["ids_names"]), ({"positions": None}, [3006], ['Runaan\'s "Hurricane"']))

    def test_answer_is_never_run(self):
        for text in ("", "__import__('os').system('x')", "class A: b\n\nA(open('x'))", "class A: b\n\nA(1+1)", "Neznama(1)", "(" * 5000):
            with self.assertRaises(ValueError):
                buildy.parse(text)

    def test_order_needs_enough_games(self):
        ids = lambda key, d: [i["id"] for i in d[key]]
        many, few = buildy.digest(stats()), buildy.digest(stats(core_play=58))
        self.assertEqual((ids("core", many), many["ordered"], ids("later", many)), ([1, 2, 3], True, [10, 5, 6, 7, 8, 12]))
        self.assertEqual((ids("core", few), few["ordered"], ids("later", few)), ([5, 6, 7], False, [3, 10, 8, 12]))
        self.assertIsNone(buildy.digest(stats(boots=50)))
        self.assertIsNone(buildy.digest({}))

    def test_stacked_items_are_shown_as_bought(self):
        d = buildy.digest(stats(core_items=row(3070, 6657, 3040)))
        self.assertEqual([i["name"] for i in d["core"]], ["item 6657", "Archangel's Staff"])

    def test_rare_position_falls_back_to_the_main_one(self):
        home = {"summary": {"positions": [{"name": "TOP", "stats": {"role_rate": .1}}, {"name": "ADC", "stats": {"role_rate": .9}}]}}
        asked = []

        def ask(champion, mode, position):
            asked.append(position)
            return stats(boots=5000 if position == "adc" else 10, **home)
        self.assertEqual([buildy.download("JINX", "ranked", p, ask)["position"] for p in ("jungle", None, "adc")], ["adc"] * 3)
        self.assertEqual(asked, ["jungle", "adc", "mid", "adc", "adc"])
        self.assertIsNone(buildy.download("JINX", "aram", None, lambda *a: stats(boots=10, **home)))

    def test_names(self):
        self.assertEqual([buildy.name_for(k) for k in ("MissFortune", "JarvanIV", "Kaisa", "KSante")], ["MISS_FORTUNE", "JARVAN_IV", "KAISA", "KSANTE"])


class Cache(unittest.TestCase):
    def finish(self):
        for t in threading.enumerate():
            if t is not threading.main_thread():
                t.join(5)

    def test_loads_in_background_and_is_kept_on_disk(self):
        gate, asked = threading.Event(), []

        def get(*args):
            asked.append(args)
            gate.wait(5)
            return {"core": []}
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "buildy.json"
            b = buildy.Builds(file, get)
            self.assertEqual([b.of(game())["state"] for _ in range(3)], ["loading"] * 3)
            gate.set()
            self.finish()
            self.assertEqual((b.of(game("KIWI"))["state"], asked), ("ready", [("MISS_FORTUNE", "aram", None)]))  # Mayhem bere ARAM

            def offline(*a):
                raise OSError
            again = buildy.Builds(file, offline)
            with mock.patch.object(buildy, "FRESH", -1), self.assertLogs(level="WARNING"):
                self.assertEqual(again.of(game())["state"], "ready")  # bez internetu platí poslední uložený
                self.finish()
                self.assertEqual(again.of(game())["state"], "ready")

    def test_offline_and_unknown_modes(self):
        def get(*a):
            raise ValueError
        b = buildy.Builds(None, get)
        with self.assertLogs(level="WARNING") as log:
            b.of(game("CLASSIC", position="UTILITY"))
            self.finish()
            self.assertEqual([b.of(game("CLASSIC", position="UTILITY"))["state"] for _ in range(3)], ["offline"] * 3)
        self.assertEqual(len(log.output), 1)  # nezkouší to každou vteřinu
        self.assertIsNone(b.of(game("CHERRY")))

    def test_older_format_is_downloaded_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "buildy.json"
            core._write_json(file, {"aram/-/MISS_FORTUNE": {"kdy": 9e9, "build": None}})
            self.assertEqual(buildy.Builds(file, None).saved, {})

    def test_prices_reach_the_live_screen(self):
        b = buildy.Builds(None, lambda *a: buildy.digest(stats()))
        st = core.parse(demo.snapshot(600))
        b.of(st)
        self.finish()
        prices = ceny.Prices(None)
        prices.items = {"1": {"cena": 3100, "jmeno": "x", "z": [], "dal": False, "druh": []}}
        d = zive.build(st, [], prices=prices, item_build=b.of(st))["build"]
        self.assertEqual(([i["gold"] for i in d["next"]], d["state"], d["asked"]), ([3100, None, None], "ready", "mid"))
        self.assertEqual(zive.build(st, [], item_build={"state": "loading"})["build"], {"state": "loading"})
        self.assertIsNone(zive.build(st, [])["build"])


if __name__ == "__main__":
    unittest.main()
