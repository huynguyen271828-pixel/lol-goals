import http.client
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import core
import demo
import jazyk
import summary
import report
import web

NAME = "2026-12-20_1800_Ahri"
START = 1_797_786_000


def fill(root: Path, games=4):
    """Vymyšlená historie a jedna hra s rozborem."""
    h = core.History(root / "historie.json")
    for i in range(games):
        h.save(core.parse(demo.snapshot(1200)), 66, now=START + 1200 - (games - 1 - i) * 5000)
    folder = root / "rozbory" / NAME
    folder.mkdir(parents=True)
    deaths = [{"time": t, "killer": "Annie", "assists": [], "clip": f"smrt_{t // 60:02d}-{t % 60:02d}.mp4"} for t in (250, 1000)]
    (folder / "smrti.json").write_text(json.dumps({"champion": "Ahri", "start": START, "deaths": deaths}), encoding="utf-8")
    (folder / "rozbor.json").write_text(json.dumps({"champion": "Ahri", "start": START, "lookback": 8, "verze": report.VERSION, "deaths": [
        {**d, "death_at": 15, "map": [0, 0, 10], "frames": [], "auto_pos": p, "before": None}
        for d, p in zip(deaths, ([0.2, 0.3], None))]}), encoding="utf-8")
    (folder / "smrt_04-10.mp4").write_bytes(bytes(range(100)))
    return folder


class Web(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = fill(self.root)
        windows = mock.patch.object(jazyk, "system", return_value="cs")  # ať nezáleží na jazyku počítače
        windows.start()
        self.addCleanup(jazyk.use, "cs")
        self.addCleanup(windows.stop)
        self.srv = web.start(self.root, 0)
        self.port = self.srv.server_address[1]
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        if body is not None:
            headers = {"Content-Type": "application/json", **headers}
            body = json.dumps(body)
        c.request(method, path, body, headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r.headers

    def data(self, path="/"):
        status, page, _ = self.ask("GET", path)
        self.assertEqual(status, 200)
        return json.loads(page.decode().split("const D=")[1].split(";\n")[0])

    def test_recap_of_the_last_and_older_games(self):
        d = self.data("/souhrn/")
        self.assertEqual((d["clips"]["session"], d["clips"]["ready"], d["next"], len(d["clips"]["deaths"])), (NAME, True, None, 2))
        self.assertEqual(self.data(f"/souhrn/{NAME}/")["game"]["start"], d["game"]["start"])
        old = self.data(f"/souhrn/{d['previous']}/")
        self.assertEqual((old["clips"], old["next"]), (None, d["game"]["start"]))
        self.assertEqual(self.data()["last"], d["recap"])

    def test_recap_without_a_saved_game(self):
        (self.root / "historie.json").unlink()
        self.assertIsNone(self.data("/souhrn/"))
        self.assertIsNone(self.data()["last"])
        status, _, headers = self.ask("GET", f"/souhrn/{NAME}/")  # krátká hra má jen klipy
        self.assertEqual((status, headers["Location"]), (302, f"/hra/{NAME}/"))
        self.assertEqual(self.ask("GET", "/souhrn/123/")[2]["Location"], "/")
        self.assertEqual(self.ask("GET", "/souhrn/../config.json")[0], 404)

    def test_recap_does_not_wait_for_clips(self):
        (self.folder / "rozbor.json").unlink()
        with mock.patch.object(web.report, "build") as build:
            self.assertFalse(self.data("/souhrn/")["clips"]["ready"])
        build.assert_not_called()

    def test_tag_position_and_note_show_up_everywhere(self):
        for path, body in (("/api/znacka", {"session": NAME, "time": 250, "tag": "Gank"}),
                           ("/api/poloha", {"session": NAME, "time": 1000, "pos": [0.5, 0.75]}),
                           ("/api/poznamka", {"me": "Ahri", "enemy": "Annie", "text": "</script> pozor"})):
            self.assertEqual(self.ask("POST", path, body)[0], 200)
        d = self.data()
        self.assertEqual([x["tag"] for x in d["deaths"]], ["Gank", None])
        self.assertEqual([x["aram"] for x in d["deaths"]], [False, False])
        self.assertEqual([x["pos"] for x in d["deaths"]], [[0.2, 0.3], [0.5, 0.75]])
        g = self.data(f"/hra/{NAME}/")
        self.assertEqual((g["opponent"], g["note"]), ("Annie", "</script> pozor"))
        self.assertEqual([(x["tag"], x["pos_manual"]) for x in g["deaths"]], [("Gank", False), (None, True)])
        self.ask("POST", "/api/znacka", {"session": NAME, "time": 250, "tag": None})
        self.ask("POST", "/api/poloha", {"session": NAME, "time": 1000, "pos": None})
        self.assertEqual([(x["tag"], x["pos"]) for x in self.data()["deaths"]], [(None, [0.2, 0.3]), (None, None)])

    def test_bad_requests_change_nothing(self):
        ok = {"session": NAME, "time": 250, "tag": "Gank"}
        for path, body, headers, want in (
                ("/api/znacka", ok, {"Origin": "http://evil.example"}, 403),
                ("/api/znacka", ok, {"Host": "evil.example"}, 403),
                ("/api/znacka", ok, {"Content-Type": "text/plain"}, 403),
                ("/api/znacka", {**ok, "tag": "vymyšlená"}, {}, 400),
                ("/api/znacka", {**ok, "time": 999}, {}, 400),
                ("/api/znacka", {**ok, "session": "../" + NAME}, {}, 400),
                ("/api/poloha", {"session": NAME, "time": 250, "pos": [2, 0]}, {}, 400),
                ("/api/poloha", {"session": NAME, "time": 250, "pos": [float("nan"), 0]}, {}, 400),
                ("/api/poznamka", {"me": "", "enemy": "Zed", "text": "x"}, {}, 400),
                ("/api/poznamka", ["neni slovnik"], {}, 400)):
            self.assertEqual(self.ask("POST", path, body, **headers)[0], want, (path, body, headers))
        self.assertFalse((self.folder / "znacky.json").exists())
        self.assertFalse((self.root / "poznamky.json").exists())

    def test_only_known_files_are_served(self):
        for path in ("/historie.json", f"/hra/{NAME}/smrti.json", f"/hra/{NAME}/../../historie.json",
                     f"/hra/{NAME}/%2e%2e/%2e%2e/historie.json", "/hra/2026-01-01_0000_Nic/", "/config.json"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)
        self.assertEqual(self.ask("GET", "/", Host="evil.example")[0], 403)

    def test_video_can_be_seeked(self):
        status, body, h = self.ask("GET", f"/hra/{NAME}/smrt_04-10.mp4", Range="bytes=10-19")
        self.assertEqual((status, body, h["Content-Range"]), (206, bytes(range(10, 20)), "bytes 10-19/100"))
        self.assertEqual(len(self.ask("GET", f"/hra/{NAME}/smrt_04-10.mp4")[1]), 100)

    def test_settings_are_checked_and_saved(self):
        cfg = self.root / "config.json"
        for bad in ({"cile.smrti_celkem": 99}, {"cile.smrti_celkem": 2.5}, {"port": 80}, {"nahravat_smrti": 1},
                    {"velikost": "1"}, {"velikost": float("nan")}, {"velikost": 1.2, "neznam": 1}):
            self.assertEqual(self.ask("POST", "/api/nastaveni", bad)[0], 400, bad)
        self.assertFalse(cfg.exists())
        cfg.write_text('{"port": 9000, "casovac_spellu": {"cooldowny": {"SummonerFlash": 290}}}', encoding="utf-8")
        good = {"cile.smrti_celkem": 4, "velikost": 1.2, "casovac_spellu.zapnuto": False,
                "casovac_spellu.cooldowny.SummonerDot": 170}
        self.assertEqual(self.ask("POST", "/api/nastaveni", good)[0], 200)
        saved, spells = core.load_config(cfg), core.load_config(cfg)["casovac_spellu"]
        self.assertEqual((saved["port"], saved["cile"]["smrti_celkem"], saved["velikost"]), (9000, 4, 1.2))
        self.assertEqual((spells["zapnuto"], spells["cooldowny"]["SummonerFlash"], spells["cooldowny"]["SummonerDot"],
                          spells["cooldowny"]["SummonerHeal"]), (False, 290, 170, 240))
        self.assertEqual(self.data()["settings"]["cile.smrti_celkem"], 4)
        self.assertEqual(self.ask("POST", "/api/nastaveni", good, Origin="http://evil.example")[0], 403)

    def test_english(self):
        self.assertIn(b"const WORDS=null;", self.ask("GET", "/jazyk.js")[1])
        self.assertEqual(self.ask("POST", "/api/nastaveni", {"jazyk": "de"})[0], 400)
        self.assertEqual(self.ask("POST", "/api/nastaveni", {"jazyk": "en"})[0], 200)
        self.assertIn('"Živě": "Live"', self.ask("GET", "/jazyk.js")[1].decode())
        self.assertEqual(self.data()["rift"]["metrics"][0]["label"], "CS per minute")
        self.assertIn("tag", self.data()["deaths"][0])

    def test_window_files_and_state(self):
        for path in web.STATIC:
            self.assertEqual(self.ask("GET", path)[0], 200, path)
        before = json.loads(self.ask("GET", "/api/stav")[1])["verze"]
        core.History(self.root / "historie.json").save(core.parse(demo.snapshot(1200)), 66, now=START + 90000)
        self.assertNotEqual(json.loads(self.ask("GET", "/api/stav")[1])["verze"], before)
        self.assertEqual(self.ask("POST", "/api/overlay", {"rezim": "overlay"})[0], 400)
        self.assertEqual(self.ask("GET", "/zive")[0], 200)
        site = self.srv.RequestHandlerClass.site
        clicks = []
        site.control = mock.Mock(spell=lambda *a: clicks.append(a) or True)
        for body, code in (({"slot": 2, "spell": 1}, 200), ({"slot": 10, "spell": 0}, 400), ({"slot": "1\nkonec", "spell": 0}, 400)):
            self.assertEqual(self.ask("POST", "/api/spell", body)[0], code)
        self.assertEqual(self.ask("POST", "/api/spell", {"slot": 0, "spell": 0}, Origin="http://evil.example")[0], 403)
        self.assertEqual(clicks, [(2, 1)])

    def test_port_is_not_taken_twice(self):
        self.assertTrue(web.running(self.port))
        self.assertIsNone(web.start(self.root, self.port))


class Summary(unittest.TestCase):
    def game(self, start, role="MIDDLE", result="Win", cs=200, deaths=3):
        return {"start": start, "champion": "Ahri", "role": role, "time": 1500, "kills": 1, "deaths": deaths,
                "assists": 1, "cs": cs, "vision": 30, "early_deaths": 0, "result": result}

    def test_focus(self):
        games = [self.game(1, cs=100), self.game(2, cs=100, result=None), self.game(3, cs=100)]
        s = summary.summary(games, [], [], core.DEFAULT_CONFIG)["rift"]
        self.assertEqual((s["focus"], s["recent"]["avg"]["cs"]), ({"key": "cs", "hit": 0, "of": 3}, 4))
        self.assertEqual((s["recent"]["games"], s["recent"]["wins"], s["recent"]["decided"]), (3, 2, 2))

    def test_support_uses_own_goals_and_empty_history_works(self):
        s = summary.summary([self.game(i, "UTILITY", cs=20) for i in range(3)], [], [], core.DEFAULT_CONFIG)["rift"]
        self.assertEqual((s["focus"]["key"], s["games"][-1]["goals"]["vision"]), ("vision", 2.0))
        self.assertIsNone(s["recent"]["avg"]["cs"])
        empty = summary.summary([], [], [], core.DEFAULT_CONFIG)
        self.assertIsNone(empty["rift"]["focus"])
        self.assertEqual(empty["aram"]["recent"]["games"], 0)

    def test_aram_has_its_own_goals(self):
        games = [dict(self.game(i, "NONE", deaths=12), kp=kp) for i, kp in enumerate((0.625, 0.5, None))]
        s = summary.summary([], games, [], core.DEFAULT_CONFIG)["aram"]
        self.assertEqual(s["games"][0]["met"], {"kda": False, "kp": True, "deaths": False})
        self.assertNotIn("kp", s["games"][2]["met"])
        self.assertEqual(s["recent"]["avg"]["kp"], 56.25)
        good = [dict(self.game(i, "NONE", deaths=1), kills=9, kp=.7) for i in range(3)]
        self.assertIsNone(summary.summary([], good, [], core.DEFAULT_CONFIG)["aram"]["focus"])  # vše splněno


if __name__ == "__main__":
    unittest.main()
