"""LoL cíle: jedno okno pro všechno. Spouští ho spustit.bat.

Drží místní stránky (web.py), ukazuje je v okně bez lišt prohlížeče a spouští overlay jako vedlejší proces.
Po zavření okna běží dál, jen dokud je zapnutý overlay.
"""
from __future__ import annotations

import ctypes
import io
import json
import logging
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
import winreg
from ctypes import wintypes
from pathlib import Path

import core
import damage
import hlidac
import jazyk
import monitory
import web
from jazyk import t

HERE = Path(__file__).resolve().parent
TITLES = ("LoL cíle", "LoL Goals")  # názvy okna v obou jazycích
CHECK, IDLE_CHECKS = 5, 36  # po 3 minutách bez okna a bez overlaye skončí; minimalizované okno se hlásí po minutě
NO_WINDOW = 0x08000000

user32 = ctypes.WinDLL("user32")
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [ENUM, wintypes.LPARAM]
user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
for _f in (user32.IsWindowVisible, user32.IsIconic, user32.SetForegroundWindow):
    _f.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]


class Control:
    """Zapíná a vypíná overlay. Režim je "overlay" (ostrý), "ukazka" nebo None (vypnuto)."""

    def __init__(self, show=lambda session=None: None, on_settings=lambda: None):
        self.show, self.on_settings = show, on_settings
        self.lock = threading.RLock()
        self.proc: subprocess.Popen | None = None
        self.mode = self.next = None
        self.back = False  # po ukázce zase zapnout ostrý overlay
        self.stale = False  # nastavení se změnilo během hry
        self.stopping = False
        self.info: dict = {}
        self.in_game, self.declined, self.tries = False, False, 0
        self.live: dict | None = None  # poslední data pro obrazovku Živě
        self.report, self.reports = None, 0

    def status(self) -> dict:
        with self.lock:
            return {"rezim": None if self.stopping and not self.next else self.next or self.mode,
                    "stav": self.info.get("stav", "cekam"), "nahrava": self.info.get("nahrava", ""),
                    "rozbor": self.report, "rozboru": self.reports}

    def playing(self) -> bool:
        return self.mode == "overlay" and self.info.get("stav") == "hra"

    def set(self, mode: str | None) -> bool:
        with self.lock:
            now = self.status()["rezim"]
            if mode == now:
                return True
            if mode == "ukazka" and self.playing():  # rozehranou hru ukázka nepřeruší
                return False
            if mode == "ukazka":
                self.back = now == "overlay"
            elif mode is None and now == "overlay":
                self.declined = True
            elif mode is None and now == "ukazka" and self.back:
                mode, self.back = "overlay", False
            self._switch(mode)
            return True

    def follow(self, game_runs: bool):
        """Volá se každou vteřinu. S každou hrou se overlay zapne, i když byl vypnutý nebo běžela ukázka.

        Když ho během hry vypneš, zůstane do jejího konce vypnutý. Když spadne, zkusí se párkrát pustit znovu."""
        with self.lock:
            if not game_runs:
                self.in_game = False
                return
            if not self.in_game:
                self.in_game, self.declined, self.back, self.tries = True, False, False, 0
                if self.status()["rezim"] != "overlay":
                    self._switch("overlay")
            elif self.status()["rezim"] is None and not self.stopping and not self.declined and self.tries < 3:
                self.tries += 1
                self._switch("overlay")

    def spell(self, slot: int, which: int) -> bool:
        """Kliknutí na spell: časovač drží overlay, tak mu to předá."""
        with self.lock:
            if not self.proc or self.stopping or self.info.get("stav") != "hra":
                return False
            try:
                self.proc.stdin.write(f"spell {slot} {which}\n".encode())
            except (OSError, ValueError):
                return False
            return True

    @staticmethod
    def back_to_game() -> bool:
        """Po kliknutí na obrazovce Živě vrátí klávesnici hře. Jen když ji má naše okno."""
        return monitory.focus_game(find_window())

    def apply(self):
        """Nové nastavení: overlay se pustí znovu, během hry až po ní."""
        self.on_settings()
        with self.lock:
            if self.proc and self.playing():
                self.stale = True
            elif self.proc and not self.stopping:
                self._switch(self.mode)

    def _switch(self, mode):
        if self.proc is None:
            if mode:
                self._launch(mode)
            return
        self.next, self.stopping = mode, True
        try:
            self.proc.stdin.write(b"konec\n")
        except (OSError, ValueError):  # už končí sám
            pass

    def _launch(self, mode):
        args = [sys.executable, str(HERE / "overlay.py"), "--rizeno"] + (["--demo"] if mode == "ukazka" else [])
        self.proc = subprocess.Popen(args, cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0,
                                     stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        self.mode, self.next, self.stopping, self.stale, self.info = mode, None, False, False, {}
        self.live = None
        threading.Thread(target=self._listen, args=(self.proc,), daemon=True).start()

    def _listen(self, proc):
        with io.BufferedReader(proc.stdout) as lines:
            for line in lines:
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if "zive" in message:
                    self.live = message["zive"]
                    continue
                if "rozbor" in message:
                    with self.lock:
                        self.report, self.reports = message["rozbor"], self.reports + 1
                    self.show(message["rozbor"])
                    continue
                with self.lock:
                    self.info = message
                    if self.stale and not self.playing():
                        self.stale = False
                        self._switch(self.mode)
        proc.wait()
        with self.lock:
            proc.stdin.close()
            proc.stdout.close()
            following = self.next
            if not self.stopping and proc.returncode == 0:  # vypnutý zkratkou Ctrl+Shift+F11
                self.declined = True
            self.proc, self.mode, self.next, self.stopping, self.info = None, None, None, False, {}
            if following:
                self._launch(following)


def find_window() -> int | None:
    found = []

    def look(hwnd, _):
        name, kind = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(60)
        user32.GetWindowTextW(hwnd, name, 200)
        user32.GetClassNameW(hwnd, kind, 60)
        if user32.IsWindowVisible(hwnd) and kind.value == "Chrome_WidgetWin_1" and name.value.startswith(TITLES):
            found.append(hwnd)
        return True
    user32.EnumWindows(ENUM(look), 0)
    return found[0] if found else None


def focus(hwnd: int):
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)
    user32.SetForegroundWindow(hwnd)


def edge() -> str | None:
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            path = winreg.QueryValue(hive, key)
        except OSError:
            continue
        if Path(path).exists():
            return path
    return None


def open_window(url: str):
    """Okno Edge bez lišt a s vlastním profilem, takže se neplete do běžného prohlížení."""
    exe = edge()
    if not exe:
        webbrowser.open(url)
        return
    profile = Path(os.environ["LOCALAPPDATA"]) / "LoL-cile"
    place = None
    if core.load_config(HERE / "config.json")["jiny_monitor"]:
        place = monitory.start_place(monitory.league(), monitory.monitors())
    where = [f"--window-position={place[0]},{place[1]}", f"--window-size={place[2]},{place[3]}"] if place else ["--window-size=1240,880"]
    subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={profile}", *where, "--no-first-run",
                      "--no-default-browser-check", "--disable-sync", "--disable-background-mode"])


def show(port: int, session: str | None = None):
    hwnd = find_window()  # otevřené okno si na nový rozbor přejde samo
    if hwnd:
        if not monitory.playing():  # rozehrané hře okno nevezme klávesnici
            focus(hwnd)
    else:
        open_window(web.url(port, session))


def hand_over(port: int):
    """Aplikace už běží: jen ukázat její okno."""
    hwnd = find_window()
    if hwnd:
        return focus(hwnd)
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(
        web.url(port) + "api/okno", b"{}", {"Content-Type": "application/json"}), timeout=5).close()


def keep_aside(keeper: monitory.Keeper):
    """Okno patří na jiný monitor než League. Jakmile začne hra, roztáhne se tam přes celou plochu."""
    hwnd = find_window()
    if not hwnd or user32.IsIconic(hwnd):
        return
    game = monitory.game()
    box = game or monitory.league()
    if box and core.load_config(HERE / "config.json")["jiny_monitor"]:
        place = keeper.step(box, monitory.rect(hwnd), (hwnd, bool(game)), fill=bool(game))
        if place:
            monitory.move_window(hwnd, place)


def sync_watcher():
    try:
        hlidac.sync(core.load_config(HERE / "config.json")["otevrit_s_lolkem"])
    except OSError:
        logging.exception("Otevírání s League se nepovedlo nastavit")


def main():
    logging.basicConfig(filename=HERE / "overlay.log", level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(message)s")
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass
    try:
        cfg = core.load_config(HERE / "config.json")
        jazyk.use(cfg["jazyk"])
        port = cfg["port"]
        if web.running(port):
            return hand_over(port)
        control = Control(lambda session=None: show(port, session), sync_watcher)
        server = web.start(HERE, port, control)
        if server is None:
            time.sleep(1)
            if web.running(port):  # dvojí spuštění těsně po sobě
                return hand_over(port)
            raise RuntimeError(t("Port {0} používá jiný program. Změň \"port\" v config.json.", port))
        control.show()
        sync_watcher()
        damage.Collector(HERE).start()
        if cfg["overlay_po_startu"]:
            control.set("overlay")
        keeper = monitory.Keeper()
        site, idle, seen = server.RequestHandlerClass.site, 0, 0.0
        while idle < IDLE_CHECKS or control.proc:
            for _ in range(CHECK):
                time.sleep(1)
                control.follow(hlidac.league_runs(hlidac.GAME))
                keep_aside(keeper)
            idle, seen = (idle + 1 if site.last_request == seen else 0), site.last_request
    except Exception as e:
        logging.exception("Aplikace spadla")
        ctypes.windll.user32.MessageBoxW(None, f"{e}\n" + t("Podrobnosti jsou v overlay.log."), t("LoL cíle"), 0x10)
        raise


if __name__ == "__main__":
    main()
