"""Ověří chování skutečného okna (na chvilku se ukáže na obrazovce)."""
import json
import queue
import tempfile
import time
import unittest
from pathlib import Path

import ceny
import core
import demo
import monitory
import overlay


def config() -> dict:
    cfg = core.load_config(Path("neexistuje"))
    cfg["casovac_spellu"]["zapnuto"] = True  # ve výchozím stavu je vypnutý
    return cfg


class Window(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            pos = Path(tmp) / "p.json"
            h = core.History(None)
            for i in range(3):
                h.save(core.parse(demo.snapshot(1200)), 60, now=i * 5000 + 5000)
            q = queue.Queue()
            cfg = config()
            cfg["maly_overlay"], cfg["panel_pres_hru"] = False, True
            app = overlay.Overlay(cfg, core.Tracker(h), q, pos)
            app.find_game = lambda: None

            def step(*msgs):
                for m in msgs:
                    q.put(m)
                end = time.time() + 0.6
                while time.time() < end:
                    app.root.update()
                    time.sleep(0.01)

            def click_through():
                hwnd = overlay.user32.GetAncestor(app.root.winfo_id(), overlay.GA_ROOT)
                return bool(overlay.user32.GetWindowLongPtrW(hwnd, -20) & overlay.WS_EX_TRANSPARENT)

            def texts():
                return [app.canvas.itemcget(i, "text") for i in app.canvas.find_all()
                        if app.canvas.type(i) == "text"]

            step()
            self.assertIn("čekám na hru", texts())
            app.notes = core.Notes(None)
            app.notes.set("Ahri", "Annie", "pozor na stun")
            step(("data", core.parse(demo.snapshot(60))))
            self.assertIn("Proti Annie: pozor na stun", texts())
            step(("data", core.parse(demo.snapshot(595))), ("data", core.parse(demo.snapshot(601))))
            self.assertIn("CS v 10. minutě: 60", texts())
            self.assertTrue(any(t.startswith("průměr") for t in texts()))
            self.assertTrue(click_through())
            live = []
            app.on_live = live.append
            app.cfg["maly_overlay"] = True
            step(("data", core.parse(demo.snapshot(602))))
            self.assertIn("CS za minutu", texts())
            self.assertNotIn("Spelly soupeřů", texts())
            self.assertNotIn("Goldy týmu", texts())  # bez ceníku
            for price, shown in ((3000, "+3 000"), (0, "0"), (-3000, "−3 000")):
                app.prices = ceny.Prices(None, {"1": abs(price), "2": 400})
                snap = demo.snapshot(602)
                for p in snap["allPlayers"]:
                    p["items"] = [{"itemID": 2, "count": 1}]
                snap["allPlayers"][0 if price > 0 else -1]["items"].append({"itemID": 1, "count": 1})
                step(("data", core.parse(snap)))
                self.assertIn("Goldy týmu", texts())
                self.assertIn(shown, texts())
            app.prices, live[1:] = None, []
            self.assertEqual(app.root.winfo_width(), round(app.SMALL * app.s))
            self.assertEqual([d["champion"] for d in live], ["Ahri"])  # jednou za odpověď hry
            app.cfg["maly_overlay"] = False
            step()

            self.assertIn("Spelly soupeřů", texts())
            beeps = []
            app.beep = lambda: beeps.append(1)
            app.spells.ready[("Annie", "x")] = 0
            step()
            self.assertEqual(len(beeps), 1)
            rich = demo.snapshot(601)
            rich["activePlayer"]["currentGold"] = 2345.6
            for t in (601, 700):
                rich["gameData"]["gameTime"] = float(t)
                step(("data", core.parse(rich)))
            self.assertIn("Neutracené goldy: 2 346", texts())
            step(("spell", (2, 0)), ("spell", (0, 1)))
            timers = [t for t in texts() if t.startswith(("Flash ", "Telep "))]
            self.assertEqual(len(timers), 2)
            self.assertRegex(timers[0] + timers[1], r"Telep 5:5\d")
            self.assertRegex(timers[0] + timers[1], r"Flash 4:5\d")

            m = monitory.monitors()[-1]  # hra na jiném monitoru: overlay se přesune do jejího okna
            app.find_game, app.next_look = lambda: (m.left + 50, m.top, m.right, m.bottom), 0
            step()
            self.assertEqual((app.x, app.y), (m.left + 50 + round(12 * app.s), m.top + round(170 * app.s)))
            self.assertFalse(pos.exists())
            app.find_game = lambda: None

            step(("key", "hide"))
            self.assertEqual(app.shown_alpha, 0.0)
            step(("key", "hide"), ("key", "move"))
            self.assertFalse(click_through())
            app.x, app.y = 300, 200
            step(("key", "move"))
            self.assertTrue(click_through())
            self.assertEqual(json.loads(pos.read_text()), [300, 200])

            step(("data", core.parse(demo.snapshot(demo.END))))
            self.assertIn("Výhra", texts())
            self.assertNotIn("Spelly soupeřů", texts())
            self.assertEqual(len(h.games), 4)
            step(*[("offline", None)] * 4)
            self.assertEqual(len(h.games), 4)
            app.ended_at -= 61
            step()
            self.assertEqual(app.shown_alpha, 0.0)
            app.quit()


class NoPanel(unittest.TestCase):
    def test_live_without_spell_timer(self):
        """Tak to mají noví uživatelé: časovač vypnutý, zbytek obrazovky Živě jede."""
        q, live = queue.Queue(), []
        app = overlay.Overlay(core.load_config(Path("neexistuje")), core.Tracker(core.History(None)), q, None)
        app.on_live = live.append
        q.put(("data", core.parse(demo.snapshot(601))))
        q.put(("spell", (0, 0)))
        end = time.time() + 0.5
        while time.time() < end:
            app.root.update()
            time.sleep(0.01)
        app.quit()
        self.assertFalse(live[-1]["clickable"])
        self.assertFalse(any(s["left"] for p in live[-1]["theirs"]["players"] for s in p["spells"]))

    def test_nothing_is_drawn_over_the_game(self):
        q, live, states = queue.Queue(), [], []
        app = overlay.Overlay(config(), core.Tracker(core.History(None)), q, None)
        app.on_live, app.on_state = live.append, lambda **s: states.append(s["stav"])
        hwnd = overlay.user32.GetAncestor(app.root.winfo_id(), overlay.GA_ROOT)
        q.put(("data", core.parse(demo.snapshot(601))))
        q.put(("spell", (0, 0)))
        for key in ("hide", "move", "move"):  # zkratky panelu nic nevytáhnou
            q.put(("key", key))
        seen, end = False, time.time() + 1
        while time.time() < end:
            app.root.update()
            seen = seen or bool(overlay.user32.IsWindowVisible(hwnd))
            time.sleep(0.01)
        app.quit()
        self.assertFalse(seen)
        self.assertEqual(states[-1], "hra")
        self.assertTrue(any(s["left"] for p in live[-1]["theirs"]["players"] for s in p["spells"]))  # časovače běží dál


class AramWindow(unittest.TestCase):
    def test_aram(self):
        with tempfile.TemporaryDirectory() as tmp:
            pos = Path(tmp) / "p.json"
            screen = next((m for m in monitory.monitors() if not m.primary and m.left > 0), monitory.monitors()[0])
            pos.write_text(json.dumps([screen.left + 40, screen.top + 40]))
            q = queue.Queue()
            app = overlay.Overlay(config() | {"panel_pres_hru": True}, core.Tracker(core.History(None)), q, pos)
            app.cfg["maly_overlay"], app.find_game = False, lambda: None
            snap = demo.snapshot(601)
            snap["gameData"]["gameMode"] = "KIWI"
            for p in snap["allPlayers"]:
                p["position"] = "NONE"
            snap["allPlayers"][0]["isDead"], snap["activePlayer"]["currentGold"] = True, 2345.6
            q.put(("data", core.parse(snap)))
            q.put(("spell", (0, 0)))
            end = time.time() + 0.6
            while time.time() < end:
                app.root.update()
                time.sleep(0.01)
            texts = [app.canvas.itemcget(i, "text") for i in app.canvas.find_all() if app.canvas.type(i) == "text"]
            app.quit()
        for wanted in ("KDA", "Účast na zabitích", "Smrti celkem", "Neutracené goldy: 2 346", "Spelly soupeřů"):
            self.assertIn(wanted, texts)
        self.assertNotIn("Vision za minutu", texts)
        self.assertTrue(any(t.startswith("Flash 2:5") for t in texts), texts)


class GlobalKeys(unittest.TestCase):
    def test_spell_keys_only_while_enabled(self):
        import threading
        u = overlay.user32
        mod, one = overlay.Hotkeys.MOD, 0x31

        def free():  # jde zkratku zabrat odjinud? Pak ji overlay nedrží.
            ok = bool(u.RegisterHotKey(None, 900, mod, one))
            if ok:
                u.UnregisterHotKey(None, 900)
            return ok

        if not free():
            self.skipTest("Ctrl+Shift+1 už drží jiný program")
        q = queue.Queue()
        keys = overlay.Hotkeys(q)
        threading.Thread(target=keys.run, daemon=True).start()
        self.assertTrue(keys.ready.wait(5))

        # Mezi přepnutím a zkouškou se čeká, jinak by zkouška zabrala zkratku dřív než overlay.
        self.assertTrue(free())
        keys.set_spell_keys(True)
        time.sleep(0.6)
        self.assertFalse(free())
        keys.set_spell_keys(False)
        time.sleep(0.6)
        self.assertTrue(free())
        u.PostThreadMessageW(keys.thread_id, 0x0012, 0, 0)  # WM_QUIT


if __name__ == "__main__":
    unittest.main()
