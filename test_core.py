import json
import queue
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import core
import recorder
import demo


def play(tracker, times):
    for t in times:
        tracker.update(core.parse(demo.snapshot(t)))


class Parse(unittest.TestCase):
    def test_own_stats(self):
        st = core.parse(demo.snapshot(1000))
        self.assertEqual((st.champion, st.kills, st.deaths, st.early_deaths), ("Ahri", 2, 3, 2))
        self.assertAlmostEqual(st.kp, (2 + 3) / (2 + 4 * 2))

    def test_death_list_and_enemies(self):
        d = demo.snapshot(600)
        d["allPlayers"][-1]["isDead"] = True
        st = core.parse(d)
        self.assertEqual([(x["time"], x["killer"]) for x in st.death_list], [(250, "Garen"), (520, "Garen")])
        self.assertEqual((len(st.enemies), sum(e["dead"] for e in st.enemies)), (5, 1))

    def test_aram_has_no_lane_opponent(self):
        d = demo.snapshot(100)
        for p in d["allPlayers"]:
            p["position"] = "NONE"
        self.assertIsNone(core.parse(d).opponent)

    def test_old_format_without_riot_id(self):
        d = demo.snapshot(1000)
        for p in [d["activePlayer"], *d["allPlayers"]]:
            p["summonerName"] = p.get("riotIdGameName")
            p.pop("riotId", None), p.pop("riotIdGameName", None)
        self.assertEqual(core.parse(d).early_deaths, 2)

    def test_same_name_different_tag(self):
        d = demo.snapshot(1000)
        d["allPlayers"].insert(0, {"riotId": "Demo Hráč#JINY", "riotIdGameName": "Demo Hráč",
                                   "championName": "Zed", "team": "CHAOS", "scores": {}})
        self.assertEqual(core.parse(d).champion, "Ahri")

    def test_spectator_and_loading(self):
        d = demo.snapshot(100)
        d["activePlayer"] = {"error": "Spectator mode doesn't currently support this feature"}
        self.assertIsNone(core.parse(d))
        self.assertIsNone(core.parse({}))


class Goals(unittest.TestCase):
    def test_status(self):
        got = {m.label: m.status for m in core.metrics(core.parse(demo.snapshot(1000)), core.DEFAULT_CONFIG, None)}
        self.assertEqual(got, {"CS za minutu": "bad", "Smrti do 10. min": "bad",
                               "Smrti celkem": "ok", "Vision za minutu": "bad"})

    def test_support_has_no_cs_goal(self):
        d = demo.snapshot(1000)
        d["allPlayers"][0]["position"] = "UTILITY"
        self.assertNotIn("CS za minutu", [m.label for m in core.metrics(core.parse(d), core.DEFAULT_CONFIG, None)])


class Saving(unittest.TestCase):
    def test_game_saved_once_with_cs10(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "h.json"
            tr = core.Tracker(core.History(path))
            play(tr, range(0, demo.END + 5))
            tr.finish()
            games = core.History(path).games
            self.assertEqual(len(games), 1)
            self.assertEqual((games[0]["result"], games[0]["deaths"], games[0]["cs10"]), ("Win", 4, 66))

    def test_reconnect_does_not_duplicate(self):
        h = core.History(None)
        st = core.parse(demo.snapshot(900))
        h.save(st, 60, now=10_900)
        h.save(core.parse(demo.snapshot(1500)), None, now=11_520)
        self.assertEqual([(g["time"], g["cs10"]) for g in h.games], [(1500, 60)])

    def test_remake_and_late_start(self):
        tr = core.Tracker(core.History(None))
        play(tr, [100, 200])
        tr.finish()
        self.assertEqual(tr.history.games, [])
        play(tr, [900, 901])
        self.assertIsNone(tr.cs10)

    def test_average_needs_three_games(self):
        h = core.History(None)
        st = core.parse(demo.snapshot(1200))
        for i in range(3):
            self.assertIsNone(h.averages(False))
            h.save(st, None, now=i * 5000 + 5000)
        self.assertEqual(h.averages(False)["deaths"], 3)
        self.assertIsNone(h.averages(True))


class Network(unittest.TestCase):
    def test_fetch_and_offline(self):
        import overlay

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200), self.end_headers()
                self.wfile.write(json.dumps(demo.snapshot(1000)).encode())

            def log_message(self, *a): pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}/"
        self.assertEqual(core.parse(overlay.make_fetcher(url)()).champion, "Ahri")
        srv.shutdown(), srv.server_close()
        q, stop = queue.Queue(), threading.Event()
        threading.Thread(target=overlay.poll, args=(overlay.make_fetcher(url), q, stop), daemon=True).start()
        self.assertEqual(q.get(timeout=5), ("offline", None))
        stop.set()


class Spells(unittest.TestCase):
    def setUp(self):
        self.t = core.SpellTimers(core.DEFAULT_CONFIG["casovac_spellu"]["cooldowny"])
        self.t.update(core.parse(demo.snapshot(600)))

    def left(self, now):
        return {(c, n): round(x) for c, sp in self.t.rows(now) for n, x, _ in sp if x is not None}

    def test_order_follows_roles_and_flash_is_first(self):
        rows = self.t.rows(600)
        self.assertEqual([c for c, _ in rows], ["Garen", "Lee Sin", "Annie", "Jinx", "Leona"])
        self.assertTrue(all(sp[0][0] == "Flash" for _, sp in rows))

    def test_timer_runs_and_expires(self):
        self.assertTrue(self.t.press(2, 0, 600))
        self.assertTrue(self.t.press(2, 1, 610))
        self.assertEqual(self.left(700), {("Annie", "Flash"): 200, ("Annie", "Ignite"): 90})
        self.assertEqual(self.left(850), {("Annie", "Flash"): 50})
        self.assertEqual(self.left(900), {})

    def test_expired_timer_is_reported_once(self):
        self.t.press(2, 0, 600)
        self.assertEqual(self.t.pop_expired(899), [])
        self.assertEqual(len(self.t.pop_expired(900)), 1)
        self.assertEqual(self.t.pop_expired(901), [])
        self.assertTrue(self.t.rows(905)[2][1][0][2])
        self.assertFalse(self.t.rows(911)[2][1][0][2])

    def test_second_press_cancels_and_smite_has_no_timer(self):
        self.t.press(0, 0, 600)
        self.t.press(0, 0, 603)
        self.assertEqual(self.left(604), {})
        self.assertFalse(self.t.press(1, 1, 600))  # Smite
        self.assertFalse(self.t.press(9, 0, 600))

    def test_unleashed_teleport_and_unknown_spell(self):
        self.assertEqual(self.t.cooldown("GeneratedTip_SummonerSpell_S12_SummonerTeleportUpgrade_DisplayName"), 300)
        self.assertEqual(self.t.cooldown("GeneratedTip_SummonerSpell_SummonerTeleport_DisplayName"), 360)
        self.assertEqual(self.t.cooldown("NovySpell"), 300)

    def test_new_game_clears_timers(self):
        self.t.press(2, 0, 600)
        self.t.update(core.parse(demo.snapshot(700)))
        self.assertEqual(len(self.left(700)), 1)
        self.t.update(core.parse(demo.snapshot(30)))
        self.assertEqual(self.left(30), {})


class Tempo(unittest.TestCase):
    """CS, které hra hlásí jen po desítkách, a goldy."""

    def run_game(self, rate, until, mode="CLASSIC", practice=None, gold=lambda t: 0):
        tr = core.Tracker(core.History(None), practice)
        total = 0.0
        for t in range(0, until + 1):
            total += rate(t) / 60
            d = demo.snapshot(t)
            d["gameData"]["gameMode"] = mode
            d["allPlayers"][0]["scores"]["creepScore"] = int(total) // 10 * 10
            d["activePlayer"]["currentGold"] = gold(t)
            tr.update(core.parse(d))
        return tr

    def test_cs10_is_interpolated_between_steps(self):
        tr = self.run_game(lambda t: 7.5, 700)
        self.assertLessEqual(abs(tr.cs10 - 75), 1)

    def test_recent_tempo_follows_last_five_minutes(self):
        tr = self.run_game(lambda t: 8 if t < 900 else 4, 1230)
        self.assertAlmostEqual(tr.cs_recent(), 4, delta=0.5)
        self.assertLess(self.run_game(lambda t: 8 if t < 900 else 0, 1230).cs_recent(), 0.5)
        self.assertIsNone(self.run_game(lambda t: 8, 400).cs_recent())

    def test_gold_alert_only_after_a_while(self):
        tr = self.run_game(lambda t: 7, 389, gold=lambda t: 1600 if t >= 300 else 200)
        self.assertIsNone(tr.gold_alert(90))
        tr = self.run_game(lambda t: 7, 390, gold=lambda t: 1600 if t >= 300 else 200)
        self.assertEqual(tr.gold_alert(90), 1600)
        tr = self.run_game(lambda t: 7, 420, gold=lambda t: 1600 if 300 <= t < 400 else 200)
        self.assertIsNone(tr.gold_alert(90))

    def test_practice_run_is_saved_once(self):
        pr = core.Practice(None)
        tr = self.run_game(lambda t: 8, 800, "PRACTICETOOL", pr)
        self.assertEqual(len(pr.runs), 1)
        self.assertLessEqual(abs(pr.best() - 80), 1)
        self.assertEqual(tr.practice_ref, (None, None))
        self.assertEqual(tr.history.games, [])


class Aram(unittest.TestCase):
    def snap(self, t, mode="KIWI", gold=300, dead=False):
        d = demo.snapshot(t)
        d["gameData"]["gameMode"] = mode
        d["activePlayer"]["currentGold"] = gold
        for p in d["allPlayers"]:
            p["position"] = "NONE"
        d["allPlayers"][0]["isDead"] = dead
        return core.parse(d)

    def test_own_goals(self):
        st = self.snap(1000)
        rows = core.metrics(st, core.DEFAULT_CONFIG, None)
        self.assertEqual([r.label for r in rows], ["KDA", "Účast na zabitích", "Smrti celkem"])
        self.assertEqual(rows[0].value, core._num((st.kills + st.assists) / st.deaths))
        self.assertEqual({r.value for r in core.metrics(self.snap(100), core.DEFAULT_CONFIG, None)[:2]}, {"–"})

    def test_games_are_kept_apart(self):
        rift, aram = core.History(None), core.History(None, core.ARAM)
        for mode in ("KIWI", "ARAM", "CLASSIC", "CHERRY"):
            tr = core.Tracker(rift, aram=aram)
            st = self.snap(1200, mode)
            st.champion += mode  # jinak by to byla po reconnectu tatáž hra
            tr.update(st)
            tr.finish()
        self.assertEqual((len(rift.games), len(aram.games)), (1, 2))
        self.assertIsNone(aram.aram_averages())
        aram.games.append(dict(aram.games[0], kp=None))
        self.assertAlmostEqual(aram.aram_averages()["deaths"], 3)

    def test_gold_only_when_dead(self):
        tr = core.Tracker(core.History(None))
        tr.update(self.snap(600, gold=2500))
        tr.update(self.snap(800, gold=2500))
        self.assertIsNone(tr.gold_alert(90))
        tr.update(self.snap(801, gold=2500, dead=True))
        self.assertEqual(tr.gold_alert(90), 2500)

    def test_spells_come_back_faster(self):
        t = core.SpellTimers(core.DEFAULT_CONFIG["casovac_spellu"]["cooldowny"])
        t.update(self.snap(100))
        t.press(0, 0, 100)
        self.assertAlmostEqual(max(t.ready.values()) - 100, 300 / 1.7)


class Resume(unittest.TestCase):
    def test_restart_mid_game_keeps_saved_deaths(self):
        st = core.parse(demo.snapshot(1200))
        with tempfile.TemporaryDirectory() as tmp:
            game = Path(tmp) / "2026-01-01_1000_Ahri"
            game.mkdir()
            saved = {"champion": "Ahri", "start": 5000, "deaths": [{"time": 100.0, "clip": "a.mp4"}]}
            (game / "smrti.json").write_text(json.dumps(saved), encoding="utf-8")
            rec = recorder.Recorder(Path(tmp), ffmpeg="")
            rec._ensure_session(st, 5100)
            self.assertEqual((rec.session, rec.known, len(rec.meta["deaths"])), (game, {100.0}, 1))
            rec = recorder.Recorder(Path(tmp), ffmpeg="")
            rec._ensure_session(st, 9000)  # jiná hra
            self.assertNotEqual(rec.session, game)
            self.assertEqual(rec.meta["deaths"], [])


class NotesTest(unittest.TestCase):
    def test_names_match_loosely(self):
        n = core.Notes(None)
        n.set("Lee Sin", "Zed", "první")
        self.assertEqual(n.get("leesin", "ZED"), "první")
        n.set("lee sin", "zed", "druhá")
        self.assertEqual(list(n.all().values()), ["druhá"])
        n.set("Lee Sin", "Zed", " ")
        self.assertEqual(n.all(), {})


class Recording(unittest.TestCase):
    def test_keeps_only_newest_games(self):

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(recorder.KEEP_GAMES + 3):
                g = root / f"2026-12-{i + 1:02d}_1200_Ahri"
                g.mkdir()
                (g / "smrti.json").write_text("{}")
            (root / "moje poznamky").mkdir()
            rec = recorder.Recorder(root, ffmpeg="")
            rec._prune()
            left = sorted(p.name for p in root.iterdir())
            self.assertEqual(len(left), recorder.KEEP_GAMES + 1)
            self.assertIn("moje poznamky", left)
            self.assertNotIn("2026-12-03_1200_Ahri", left)
            self.assertEqual(rec.status, "Nahrávání: chybí ffmpeg")


if __name__ == "__main__":
    unittest.main()
