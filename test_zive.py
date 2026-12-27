import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ceny
import core
import demo
import report
import zive


class Live(unittest.TestCase):
    def build(self, t=1300, **kw):
        st = core.parse(demo.snapshot(t))
        return zive.build(st, core.metrics(st, core.DEFAULT_CONFIG, None), **kw)

    def test_board(self):
        d = json.loads(json.dumps(self.build()))
        self.assertEqual((d["champion"], d["mode"], len(d["ours"]["players"]), len(d["theirs"]["players"])),
                         ("Ahri", "Summoner's Rift", 5, 5))
        self.assertEqual([p["champion"] for p in d["theirs"]["players"]], ["Garen", "Lee Sin", "Annie", "Jinx", "Leona"])
        garen = d["theirs"]["players"][0]
        self.assertEqual((garen["killed_me"], garen["by_me"]), (3, 3))
        self.assertEqual(d["diff"][-1], [1300, 0])
        self.assertEqual([p["me"] for p in d["ours"]["players"]], [False, False, True, False, False])
        self.assertEqual(garen["spells"][0]["icon"], "SummonerFlash")

    def test_timers_and_notes_belong_to_the_right_enemy(self):
        st = core.parse(demo.snapshot(600))
        timers = core.SpellTimers(core.DEFAULT_CONFIG["casovac_spellu"]["cooldowny"])
        timers.update(st)
        timers.press(3, 0, 600)
        d = zive.build(st, [], timers=timers.rows(600), notes=lambda me, enemy: "pozor" if enemy == "Jinx" else "")
        self.assertEqual([p["spells"][0]["left"] for p in d["theirs"]["players"]], [None, None, None, 300, None])
        timers.press(5, 0, 600)  # první spoluhráč, má stejný Flash
        self.assertFalse(timers.press(9, 0, 600))  # spoluhráči jsou jen čtyři
        d = zive.build(st, [], timers=timers.rows(600), team_timers=timers.rows(600, team=True),
                       notes=lambda me, enemy: "pozor" if enemy == "Jinx" else "")
        self.assertEqual([(p["champion"], p["slot"], p["spells"][0]["left"]) for p in d["ours"]["players"]],
                         [("Malphite", 5, 300), ("Vi", 6, None), ("Ahri", None, None), ("Caitlyn", 7, None), ("Nautilus", 8, None)])
        self.assertEqual([p["slot"] for p in d["theirs"]["players"]], [0, 1, 2, 3, 4])
        self.assertEqual([p["note"] for p in d["theirs"]["players"]], ["", "", "", "pozor", ""])

    def test_gold_from_items(self):
        prices = ceny.Prices(None, {"1056": 400, "3020": 1100, "3031": 3500})
        self.assertEqual(prices.of({"itemID": 223031, "price": 5}), 3500)  # item z dočasného režimu
        self.assertEqual(prices.of({"itemID": 777777, "price": 50, "count": 2}), 100)
        snap = demo.snapshot(400)
        next(p for p in snap["allPlayers"] if p["championName"] == "Annie")["items"] = [{"itemID": 1056, "count": 1}]
        st = core.parse(snap)
        d = zive.build(st, [], prices=prices, gold_log=[[60, 200]])
        self.assertEqual((d["ours"]["gold"], d["theirs"]["gold"], zive.item_gold(st, prices)), (7500, 6400, 1100))
        self.assertEqual(d["ours"]["players"][2]["versus"], {"champion": "Annie", "gold": 1100})
        self.assertEqual(d["theirs"]["players"][2]["versus"], {"champion": "Ahri", "gold": -1100})
        self.assertEqual(d["gold_diff"], [[0, 0], [60, 200], [400, 200]])
        self.assertTrue(d["duels"]["by_role"])
        self.assertEqual([(x["ours"]["champion"], x["theirs"]["champion"], x["diff"]) for x in d["duels"]["pairs"]],
                         [("Malphite", "Garen", 0), ("Vi", "Lee Sin", 0), ("Ahri", "Annie", 1100), ("Caitlyn", "Jinx", 0), ("Nautilus", "Leona", 0)])
        snap["gameData"]["gameMode"] = "KIWI"
        d = zive.build(core.parse(snap), [], prices=prices)
        self.assertEqual({p["versus"] and p["versus"]["champion"] for p in d["theirs"]["players"]}, {"Ahri"})
        self.assertIsNone(next(p for p in d["ours"]["players"] if p["me"])["versus"])
        self.assertFalse(d["duels"]["by_role"])  # ARAM: podle pořadí v goldech
        self.assertEqual([x["diff"] for x in d["duels"]["pairs"]], [0, 0, 0, 0, 1100])
        self.assertEqual(d["duels"]["pairs"][-1]["theirs"]["champion"], "Annie")
        self.assertIsNone(self.build()["duels"])
        self.assertIsNone(self.build()["ours"]["gold"])  # bez ceníku

    def test_unseen_enemy_has_no_gold(self):
        prices = ceny.Prices(None, {"1": 400})
        for mode in ("CLASSIC", "KIWI"):
            snap = demo.snapshot(400)
            snap["gameData"]["gameMode"] = mode
            for p in snap["allPlayers"]:
                p["items"] = [{"itemID": 1, "count": 1, "slot": 0}]
            hidden = snap["allPlayers"][-1]
            hidden["items"], hidden["level"] = [], 1
            hidden["scores"] = dict.fromkeys(hidden["scores"], 0)
            st = core.parse(snap)
            d = zive.build(st, [], prices=prices)
            self.assertIsNone(zive.item_gold(st, prices))
            self.assertEqual((d["ours"]["gold"], d["theirs"]["gold"], d["duels"]), (2000, None, None))
            self.assertEqual([p["champion"] for p in d["theirs"]["players"] if p["unseen"]], [hidden["championName"]])
            hidden["scores"]["deaths"] = 1  # už ho někdo viděl, jen nemá itemy
            self.assertEqual(zive.item_gold(core.parse(snap), prices), 400)

    def test_gold_log(self):
        log = zive.GoldLog()
        for t, lead in ((10, 0), (11, 0), (12, None), (13, 500), (14, 500), (2, 100)):
            log.add(t, lead)
        self.assertEqual(log.points, [[2, 100]])

    def test_price_list_is_kept_when_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "ceny.json"
            ceny.Prices(file).refresh(lambda: {"1001": {"cena": 300, "jmeno": "Boots", "z": [], "dal": True, "druh": ["Boots"]}})
            again = ceny.Prices(file)
            again.refresh(lambda: self.fail("ceník je čerstvý"))
            self.assertEqual(again.table, {"1001": 300})

    def test_drakes_by_team_and_type(self):
        snap = demo.snapshot(1300)
        for who, kind in (("Demo Hráč", "Fire"), ("Soupeř 1", "Air"), ("Soupeř 1", "Elder"), ("Demo Hráč", "Novy")):
            snap["events"]["Events"].append({"EventName": "DragonKill", "EventTime": 900, "DragonType": kind, "KillerName": who, "Assisters": []})
        d = zive.build(core.parse(snap), [])
        self.assertEqual((d["ours"]["drakes"], d["theirs"]["drakes"], d["ours"]["dragons"]), (["infernal", ""], ["cloud", "elder"], 2))
        self.assertEqual([e["drake"] for e in d["feed"] if e["kind"] == "dragons"], ["infernal", "cloud", "elder", ""])

    def test_objectives(self):
        snap = demo.snapshot(1300)
        snap["events"]["Events"] += [
            {"EventName": "TurretKilled", "EventTime": 1000, "TurretKilled": "Turret_T2_L_03_A", "KillerName": "Minion"},
            {"EventName": "TurretKilled", "EventTime": 1010, "TurretKilled": "Turret_TOrder_L0_P3", "KillerName": "Soupeř 1"},
            {"EventName": "DragonKill", "EventTime": 1020, "KillerName": "Soupeř 2"},
            {"EventName": "Neznámé", "EventTime": 1030}]
        d = zive.build(core.parse(snap), [])
        self.assertEqual((d["ours"]["towers"], d["theirs"]["towers"], d["theirs"]["dragons"]), (1, 1, 1))


@unittest.skipUnless(shutil.which("ffmpeg"), "chybí ffmpeg")
class ReportUnderApp(unittest.TestCase):
    def test_ffmpeg_never_gets_the_control_pipe(self):
        """Overlay má na stdin rouru z app.py. ffmpeg, který ji zdědí, se u delšího klipu navždy zasekne."""
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=640x400:r=10:d=5", "-pix_fmt", "yuv420p",
                            str(game / "a.mp4")], check=True, stdin=subprocess.DEVNULL)
            death = {"time": 9, "killer": "Annie", "assists": [], "clip": "a.mp4", "end_after_death": 2,
                     "dead_log": [], "enemies": 5}
            (game / "smrti.json").write_text(json.dumps({"champion": "Ahri", "start": 0, "deaths": [death]}))
            with mock.patch.object(report.subprocess, "run", wraps=subprocess.run) as run:
                report.build(game)
            self.assertEqual([c.kwargs.get("stdin") for c in run.call_args_list], [subprocess.DEVNULL] * 4)
            self.assertTrue((game / "rozbor.json").exists())


if __name__ == "__main__":
    unittest.main()
