import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import core
import reasons
import recorder
import spells

R, C, B = spells.READY, spells.COOLDOWN, spells.BLOCKED
ROLES = {"role": "BOTTOM", "enemies": ["Garen", "Lee Sin", "Ahri", "Jinx", "Lux"]}


def death(time=600, killer="Jinx", assists=(), **more):
    return {"time": time, "killer": killer, "assists": list(assists), "enemies": 5, "dead_log": [], **more}


def one(d, mode="CLASSIC", **kw):
    return reasons.suggest([d], mode, **kw)[d["time"]]


def icons(d, f=(C,) * 5, flash=True):
    return {600: [{"states": list(d), "flash": flash}, {"states": list(f), "flash": False}]}


class Icons(unittest.TestCase):
    """Skutečné výřezy ze hry, i rozmazané hned po začátku klipu."""

    def test_real_frames(self):
        raw, n = (Path(__file__).parent / "test_ikony.rgb").read_bytes(), spells.W * spells.H * 3
        want = [((R, True), (C, False)), ((B, False), (B, False)), ((R, True), (C, False)),
                ((C, False), (C, False)), ((C, False), (C, False)), ((C, False), (R, False))]
        self.assertEqual([tuple(spells.slot(raw[i * n:(i + 1) * n], x) for x in spells.SLOTS) for i in range(6)], want)

    def test_other_picture_is_unknown(self):
        for colour in ((0, 0, 0), (30, 60, 40), (90, 70, 50)):
            self.assertEqual(spells.slot(bytes(colour) * spells.W * spells.H, 28), (None, False))

    def test_verdict(self):
        for states, want in (([C, R, R, R], "nepouzity"), ([R, B, B, R], "nepouzity"), ([R, B, B, B], "zakazany"),
                             ([R, R, C, C], "pouzity"), ([C, C, C], "odpocet"), ([C, C, R], None), ([R, None, R], None), ([R], None)):
            self.assertEqual(spells.verdict(states), want, states)


class Reasons(unittest.TestCase):
    def test_nothing_known(self):
        self.assertEqual(one(death(assists=["Lux"])), {"tag": None, "facts": [], "flash": False})

    def test_flash(self):
        got = one(death(assists=["Lux"]), seen=icons([R] * 5, [R, R, C, C, C]))
        self.assertEqual(got["tag"], "Nepoužitý Flash")
        self.assertEqual(got["facts"], ["Flash: volný, nepoužil jsi ho.", "Spell na F: použil jsi ho asi 3 s před smrtí."])
        self.assertIsNone(one(death(assists=["Lux"]), seen=icons([R, R, B, B, B]))["tag"])  # ve stunu to není tvoje chyba
        self.assertIsNone(one(death(assists=["Lux"]), seen=icons([R] * 5, flash=False))["tag"])

    def test_flash_slot_is_shared_in_game(self):
        seen = {600: icons([R] * 5)[600], 900: icons([C] * 5, flash=False)[600]}
        got = reasons.suggest([death(), death(900)], "CLASSIC", seen=seen)
        self.assertIn("Flash: ještě se nabíjel.", got[900]["facts"])

    def test_names_from_game(self):
        d = death(assists=["Lux"], spells=[{"key": "x_SummonerDot_y", "name": "Ignite"}, {"key": "x_SummonerFlash_y", "name": "Flash"}])
        got = one(d, seen=icons([C] * 5, [R] * 5, flash=False))
        self.assertEqual((got["tag"], got["facts"][0]), ("Nepoužitý Flash", "Ignite: ještě se nabíjel."))

    def test_outnumbered(self):
        logs = {"allies": 4, "ally_log": [[-5, ["Ashe"]], [-3, ["Ashe", "Braum"]], [1, []]], "dead_log": [[-3, []]]}
        got = one(death(assists=["Lux"], **logs))
        self.assertEqual((got["tag"], got["facts"]), ("Přesila", ["Naživu vás bylo 3, soupeřů 5."]))
        logs["dead_log"] = [[-3, ["Ahri"]]]
        self.assertIsNone(one(death(assists=["Lux"], **logs))["tag"])

    def test_back_in_game(self):
        self.assertEqual(one(death(assists=["Lux"], alive_for=12))["tag"], "Hned po návratu")
        two = [death(560, assists=["Lux"]), death(600, assists=["Lux"])]
        self.assertEqual(reasons.suggest(two, "KIWI")[600]["tag"], "Hned po návratu")
        two[1]["alive_for"] = 30  # přesný údaj má přednost před odhadem z předchozí smrti
        self.assertIsNone(reasons.suggest(two, "KIWI")[600]["tag"])

    def test_gank_only_in_lane_and_on_rift(self):
        d = death(assists=["Lee Sin"])
        self.assertEqual(one(d, game=ROLES)["tag"], "Gank")
        self.assertIsNone(one({**d, "time": 1200}, game=ROLES)["tag"])
        self.assertIsNone(one(d, "KIWI", game=ROLES)["tag"])

    def test_rest(self):
        self.assertEqual(one(death(killer=reasons.TOWER))["tag"], "Dive pod věž")
        self.assertEqual(one(death())["tag"], "Špatný trade")
        self.assertEqual(one(death(assists=["Lux"], gold=2100))["tag"], "Goldy v kapse")
        self.assertIsNone(one(death(assists=["Lux"], gold=2100), "KIWI")["tag"])  # v ARAMu se nakupuje jen po smrti
        self.assertEqual(one(death(assists=["Lux"]), before={600: {"alive": 5, "seen": 1}})["tag"], "Bez wardu")
        self.assertEqual(one(death(assists=["Lux", "Ahri", "Garen"]), "KIWI")["tag"], "Přesila")
        many = [death(t, assists=["Lux"]) for t in (300, 600, 900)]
        self.assertEqual(reasons.suggest(many, "KIWI")[900]["tag"], "Stejný soupeř")

    def test_every_tag_can_be_saved(self):
        for mode in ("CLASSIC", "KIWI"):
            self.assertIn("Nepoužitý Flash", reasons.tags(mode))


class Recorded(unittest.TestCase):
    def test_death_carries_what_the_reasons_need(self):
        def stats(t, dead, deaths=()):
            return core.Stats("Ahri", "", "KIWI", t, 0, len(deaths), 0, 0, 0, 0, None, None, death_list=list(deaths), gold=812.4, dead=dead,
                              enemies=[{"champion": "Jinx", "dead": False}], allies=[{"champion": "Lux", "dead": True}],
                              player={"summonerSpells": {"summonerSpellOne": {"rawDisplayName": "SummonerFlash", "displayName": "Flash"}}})
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(recorder.shutil, "which", return_value=None):
            rec = recorder.Recorder(Path(tmp))
            rec.ffmpeg, rec.encoder, rec.stream = "ffmpeg", ("x", []), SimpleNamespace(since=lambda wall: (b"x", time.time()))
            with mock.patch.object(rec, "_ensure_stream"), mock.patch.object(recorder.subprocess, "run"), mock.patch.object(recorder, "AFTER", 0):
                rec.on_stats(stats(100, True))
                rec.on_stats(stats(101, False))
                rec.on_stats(stats(120, True, [{"time": 119.5, "killer": "Jinx", "assists": []}]))
                for job in rec.jobs:
                    job.join()
            d = json.loads(next(Path(tmp).glob("*/smrti.json")).read_text(encoding="utf-8"))["deaths"][0]
        self.assertEqual((d["gold"], d["alive_for"], d["allies"], d["enemies"]), (812, 18.5, 1, 1))
        self.assertEqual((d["ally_log"][-1][1], d["dead_log"][-1][1], d["spells"][0]["name"]), (["Lux"], [], "Flash"))
        self.assertEqual(reasons.suggest([d], "KIWI")[119.5]["tag"], "Hned po návratu")


if __name__ == "__main__":
    unittest.main()
