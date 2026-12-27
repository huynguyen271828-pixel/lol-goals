"""Hlavní aplikace pouští a vypíná skutečný overlay (na chvilku se ukáže na obrazovce)."""
import ctypes
import tempfile
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

import app
import core
import hlidac

FAKE = """import json, os, sys
def say(**m): os.write(1, (json.dumps(m) + "\\n").encode())
say(stav="hra", nahrava="")
while b"konec" not in os.read(0, 100): pass
say(rozbor="2026-12-20_1800_Ahri")
"""


def wait(check, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def overlay_runs_here() -> bool:
    """Z jedné složky běží jen jeden overlay. Druhý by místo testu ukázal hlášku přes rozehranou hru."""
    name = f"lol-cile-overlay-{zlib.crc32(str(app.HERE).lower().encode()):08x}"
    handle = ctypes.windll.kernel32.OpenMutexW(0x100000, False, name)
    return bool(handle and ctypes.windll.kernel32.CloseHandle(handle))


@unittest.skipIf(overlay_runs_here(), "overlay odsud už běží, pusť testy z kopie složky")
class RealOverlay(unittest.TestCase):
    def test_demo_on_off_and_crash_of_host(self):
        c = app.Control()
        self.addCleanup(lambda: c.proc and c.proc.kill())  # po nepovedeném testu nic nezůstane viset
        self.assertTrue(c.set("ukazka"))
        self.assertTrue(wait(lambda: c.status()["stav"] == "hra"))
        first = c.proc
        c.apply()  # nové nastavení ukázku pustí znovu
        self.assertTrue(wait(lambda: c.proc not in (None, first) and c.status()["stav"] == "hra"))
        self.assertEqual(c.status()["rezim"], "ukazka")
        self.assertTrue(wait(lambda: c.live))
        clock = lambda: c.live["theirs"]["players"][3]["spells"][0]["left"]
        self.assertIsNone(clock())
        if c.live["clickable"]:  # jen se zapnutým časovačem, ve výchozím stavu je vypnutý
            self.assertTrue(c.spell(3, 0))  # kliknutí na spell spustí odpočet, druhé ho zruší
            self.assertTrue(wait(lambda: clock() is not None))
            self.assertTrue(c.spell(3, 0))
            self.assertTrue(wait(lambda: clock() is None))
        last = c.proc
        last.stdin.close()  # jako když hlavní aplikace spadne
        self.assertTrue(wait(lambda: c.status()["rezim"] is None))
        self.assertEqual(last.returncode, 0)


class Switching(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "overlay.py").write_text(FAKE, encoding="utf-8")
        patch = mock.patch.object(app, "HERE", Path(tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        self.shown = []
        self.c = app.Control(self.shown.append)
        self.addCleanup(lambda: (self.c.set(None), wait(lambda: self.c.proc is None)))

    def test_game_is_not_interrupted(self):
        c = self.c
        c.set("overlay")
        self.assertTrue(wait(c.playing))
        proc = c.proc
        self.assertFalse(c.set("ukazka"))
        c.apply()
        self.assertIs(c.proc, proc)
        self.assertTrue(c.stale)
        c.set(None)
        self.assertIsNone(c.status()["rezim"])
        self.assertTrue(wait(lambda: c.proc is None))
        self.assertEqual(self.shown, ["2026-12-20_1800_Ahri"])
        self.assertEqual((c.status()["rozbor"], c.status()["rozboru"]), ("2026-12-20_1800_Ahri", 1))

    def test_overlay_returns_after_demo(self):
        c = self.c
        c.set("overlay")
        c.info = {"stav": "cekam"}
        wait(c.playing)
        c.info = {"stav": "cekam"}
        self.assertTrue(c.set("ukazka"))
        self.assertTrue(wait(lambda: c.mode == "ukazka"))
        c.set(None)
        self.assertEqual(c.status()["rezim"], "overlay")
        self.assertTrue(wait(lambda: c.mode == "overlay"))


    def test_every_game_turns_overlay_on(self):
        c = self.c
        c.follow(False)
        self.assertIsNone(c.proc)
        c.follow(True)  # vypnutý overlay se s hrou zapne
        self.assertTrue(wait(c.playing))
        proc = c.proc
        c.follow(True)
        self.assertIs(c.proc, proc)
        c.set(None)  # vypnutí během hry platí do jejího konce
        self.assertTrue(wait(lambda: c.proc is None))
        c.follow(True)
        self.assertIsNone(c.proc)
        c.follow(False)
        c.set("ukazka")  # ukázka hře ustoupí
        self.assertTrue(wait(lambda: c.mode == "ukazka" and c.info))
        c.follow(True)
        self.assertTrue(wait(c.playing))
        c.proc.kill()  # pád: zapne se znovu
        self.assertTrue(wait(lambda: c.proc is None))
        c.follow(True)
        self.assertTrue(wait(c.playing))

    def test_shortcut_keeps_it_off_until_next_game(self):
        c = self.c
        c.follow(True)
        self.assertTrue(wait(c.playing))
        c.proc.stdin.write(b"konec")  # skončí sám, jako po Ctrl+Shift+F11
        self.assertTrue(wait(lambda: c.proc is None))
        c.follow(True)
        self.assertIsNone(c.proc)
        c.follow(False)
        c.follow(True)
        self.assertTrue(wait(c.playing))


class Watcher(unittest.TestCase):
    def test_opens_once_per_league_start(self):
        w = hlidac.Watch()
        seen = [w.step(c == "1") for c in "0011101100000110"]  # krátký výpadek je restart klienta
        self.assertEqual([i for i, s in enumerate(seen) if s], [2, 13])

    def test_sees_processes(self):
        self.assertTrue(hlidac.league_runs("explorer.exe"))
        self.assertFalse(hlidac.league_runs("tohle-nebezi.exe"))

    def test_settings_reach_the_watcher(self):
        calls = []
        app.Control(on_settings=lambda: calls.append(1)).apply()
        self.assertEqual(calls, [1])
        with mock.patch.object(hlidac, "sync") as sync, mock.patch.object(core, "load_config", return_value={"otevrit_s_lolkem": True}):
            app.sync_watcher()
        sync.assert_called_once_with(True)


if __name__ == "__main__":
    unittest.main()
