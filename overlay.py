"""Overlay s vlastními cíli do League of Legends.

Čísla čte z oficiálního lokálního Live Client Data API (https://127.0.0.1:2999).
Obraz hry jen nahrává kolem smrtí, rozbor vznikne až po zápase.
Do hry nic nevkládá, nečte její paměť a neposílá do ní žádné vstupy.

Spouští ho app.py s přepínačem --rizeno: overlay jí na výstup píše svůj stav a čeká na pokyn ke konci.
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import queue
import re
import ssl
import sys
import threading
import zlib
import time
import tkinter as tk
import urllib.request
import winsound
from ctypes import wintypes
from pathlib import Path

import buildy
import ceny
import core
import demo
import jazyk
import monitory
import objektivy
import recorder
import report
import zive
from jazyk import t

HERE = Path(__file__).resolve().parent
URL = "https://127.0.0.1:2999/liveclientdata/allgamedata"
DEMO_SPEED = 12

BG, LINE, TEXT, DIM = "#0d1520", "#26364a", "#eef3f8", "#93a4b8"
COLORS = {"ok": "#4fd1a5", "bad": "#ffb454", "neutral": "#93a4b8"}
MARKS = {"ok": "✓", "bad": "!", "neutral": "·"}
HOTKEYS = {1: (0x78, "hide"), 2: (0x79, "move"), 3: (0x7A, "quit")}  # F9, F10, F11

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
GWL_EXSTYLE, GA_ROOT = -20, 2
WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_LAYERED, WS_EX_NOACTIVATE = 0x20, 0x80, 0x80000, 0x8000000


def make_fetcher(url: str):
    # Hra používá vlastní self-signed certifikát. Spojení nikdy neopustí tenhle počítač.
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))

    def fetch() -> dict:
        with opener.open(url, timeout=2) as r:
            return json.loads(r.read())
    return fetch


def make_demo_fetcher():
    t0 = time.time()
    return lambda: demo.snapshot(200 + (time.time() - t0) * DEMO_SPEED)


def poll(fetch, out: queue.Queue, stop: threading.Event):
    while not stop.is_set():
        try:
            out.put(("data", core.parse(fetch())))
        except OSError:  # hra neběží nebo se teprve načítá
            out.put(("offline", None))
        except Exception:
            logging.exception("Nečekaná data z API")
            out.put(("offline", None))
        stop.wait(1.0)


def tell(**message):
    """Řádek JSON pro hlavní okno."""
    data = (json.dumps(message) + "\n").encode()
    try:
        while data:
            data = data[os.write(1, data):]
    except OSError:  # okno mezitím skončilo
        pass


def obey(out: queue.Queue):
    """Hlavní okno poslalo konec, nebo samo skončilo. Čte přímo z roury, sys.stdin by zdržoval ukončení."""
    rest = b""
    try:
        while data := os.read(0, 100):
            *lines, rest = (rest + data).split(b"\n")
            if b"konec" in lines:
                break
            for line in lines:
                if m := re.fullmatch(rb"spell ([0-9]) ([01])", line):  # kliknutí na obrazovce Živě
                    out.put(("spell", (int(m[1]), int(m[2]))))
    except OSError:
        pass
    out.put(("key", "quit"))


class Hotkeys:
    """Globální zkratky. Zkratky na spelly jsou zapnuté jen během hry, jinak by překážely jinde."""

    MOD = 0x0002 | 0x0004 | 0x4000  # Ctrl + Shift, bez opakování
    WM_HOTKEY, WM_APP = 0x0312, 0x8000

    def __init__(self, out: queue.Queue):
        self.out = out
        self.thread_id = None
        self.ready = threading.Event()
        self.wanted = False
        self.spell_keys = {}
        for n in range(5):
            self.spell_keys[11 + n] = (0x31 + n, (n, 0))  # 1 až 5: Flash (nebo první spell)
            self.spell_keys[21 + n] = (0x70 + n, (n, 1))  # F1 až F5: druhý spell

    def set_spell_keys(self, on: bool):
        if on != self.wanted and self.thread_id:
            self.wanted = on
            user32.PostThreadMessageW(self.thread_id, self.WM_APP, int(on), 0)

    def run(self):
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # založí frontu zpráv vlákna
        self.thread_id = kernel32.GetCurrentThreadId()
        for id_, (vk, name) in HOTKEYS.items():
            if not user32.RegisterHotKey(None, id_, self.MOD, vk):
                logging.warning("Zkratku pro %s už používá jiný program", name)
        self.ready.set()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_APP:
                for id_, (vk, _) in self.spell_keys.items():
                    if not msg.wParam:
                        user32.UnregisterHotKey(None, id_)
                    elif not user32.RegisterHotKey(None, id_, self.MOD, vk):
                        logging.warning("Zkratku na spell (kód %#x) už používá jiný program", vk)
            elif msg.message == self.WM_HOTKEY and msg.wParam in HOTKEYS:
                self.out.put(("key", HOTKEYS[msg.wParam][1]))
            elif msg.message == self.WM_HOTKEY and msg.wParam in self.spell_keys:
                self.out.put(("spell", self.spell_keys[msg.wParam][1]))


class Overlay:
    W, SMALL = 268, 196

    def __init__(self, cfg: dict, tracker: core.Tracker, inbox: queue.Queue, position_file: Path | None,
                 rec: recorder.Recorder | None = None, hotkeys: Hotkeys | None = None,
                 notes: core.Notes | None = None, prices: ceny.Prices | None = None,
                 builds: buildy.Builds | None = None):
        self.cfg, self.tracker, self.inbox = cfg, tracker, inbox
        self.position_file = position_file
        self.rec = rec
        self.hotkeys = hotkeys
        self.notes = notes
        self.prices, self.gold_log, self.builds = prices, zive.GoldLog(), builds
        self.note_key, self.note = None, ""
        self.beep = lambda: threading.Thread(target=winsound.Beep, args=(880, 150), daemon=True).start()
        self.chime = lambda *tones: threading.Thread(target=lambda: [winsound.Beep(*t) for t in tones], daemon=True).start()
        self.reminders = objektivy.Reminders(cfg["upozorneni"])
        spells = cfg["casovac_spellu"]
        self.spells = core.SpellTimers(spells["cooldowny"]) if spells["zapnuto"] else None
        self.stats_at = 0.0
        self.stats: core.Stats | None = None
        self.misses = 0
        self.hidden = self.moving = False
        self.idle_since = time.time()
        self.ended_at: float | None = None
        self.shown_alpha = None
        self.find_game, self.game_screen, self.next_look = monitory.game, None, 0.0
        self.on_live, self.sent = None, None
        self.on_state, self.state = lambda **state: None, None

        self.root = tk.Tk()
        self.root.title(t("LoL cíle"))
        self.panel = cfg["panel_pres_hru"]
        if not self.panel:  # okno se vůbec neukáže, zbytek (Živě, nahrávání, časovače) běží dál
            self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=BG)
        self.s = self.root.winfo_fpixels("1i") / 96 * cfg["velikost"]
        self.canvas = tk.Canvas(self.root, bg=BG, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self._grab)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.x, self.y = self._load_position()
        self.draw()
        self.root.update_idletasks()
        self.root.after(0, self.tick)

    # okno -----------------------------------------------------------------
    def _load_position(self):
        default = (int(12 * self.s), int(170 * self.s))
        try:
            x, y = json.loads(self.position_file.read_text())
        except (AttributeError, OSError, ValueError, TypeError):
            return default
        vx, vy, vw, vh = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        visible = vx <= x < vx + vw - 40 and vy <= y < vy + vh - 40
        return (x, y) if visible else default

    def _grab(self, e):
        self.grab = (e.x_root - self.x, e.y_root - self.y)

    def _drag(self, e):
        if self.moving:
            self.x, self.y = e.x_root - self.grab[0], e.y_root - self.grab[1]
            self.root.geometry(f"+{self.x}+{self.y}")

    def apply_window(self, visible: bool):
        # Skrývá se průhledností, protože withdraw/deiconify by hře ukradlo focus.
        alpha = self.cfg["pruhlednost"] if visible else 0.0
        if alpha != self.shown_alpha:
            self.root.attributes("-alpha", alpha)
            self.shown_alpha = alpha
        self.root.attributes("-topmost", True)
        hwnd = user32.GetAncestor(self.root.winfo_id(), GA_ROOT)
        old = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        new = old | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        new = new & ~WS_EX_TRANSPARENT if self.moving else new | WS_EX_TRANSPARENT
        if new != old:
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new)

    # stav -----------------------------------------------------------------
    def handle(self, kind, value):
        if kind == "key":
            if value == "quit":
                self.quit()
            elif not self.panel:
                pass
            elif value == "hide":
                self.hidden = not self.hidden
            elif value == "move":
                self.moving = not self.moving
                if not self.moving and self.position_file:
                    self.position_file.write_text(json.dumps([self.x, self.y]))
        elif kind == "spell":
            if self.spells and self.spells_active():
                self.spells.press(*value, self.game_now())
                self.sent = None  # ať se časovač ukáže hned
        elif kind == "data" and value is not None:
            if self.misses >= 3:
                self.tracker.resume()
            self.misses = 0
            self.stats, self.stats_at = value, time.time()
            self.tracker.update(value)
            if self.spells:
                self.spells.update(value)
            if self.rec:
                self.rec.on_stats(value)
            for what in self.reminders.update(value):  # drak a baron dvěma tóny nahoru, wardy jedním hlubším
                if what == "objektiv" and self.cfg["upozorneni"]["objektiv_zvuk"]:
                    self.chime((660, 120), (990, 160))
                elif what == "wardy" and self.cfg["upozorneni"]["vision_zvuk"]:
                    self.chime((440, 260))
            if value.result:
                self.ended_at = self.ended_at or time.time()
            else:
                self.ended_at = None
        else:
            self.misses += 1
            if self.misses == 3 and self.stats:
                self.tracker.finish()
                if self.rec:
                    self.rec.finish()
                self.ended_at = self.ended_at or time.time()

    def game_now(self) -> float:
        """Herní čas teď. Data chodí jednou za sekundu, zbytek se dopočítá."""
        return self.stats.time + min(time.time() - self.stats_at, 2.0)

    def spells_active(self) -> bool:
        st = self.stats
        return bool(self.spells and st and st.tracked and not st.result and self.ended_at is None
                    and any(e["spells"] for e in st.enemies))

    def cs10_lines(self, st: core.Stats) -> list[str]:
        cs10 = self.tracker.cs10
        if st.mode == "PRACTICETOOL":
            prev, best = self.tracker.practice_ref
            first = t("Rozcvička: farmi do 10. minuty") if cs10 is None else t("Rozcvička: CS v 10. minutě {0}", cs10)
            return [first] + ([t("minule {0} · rekord {1}", prev, best)] if prev is not None else [])
        return [t("CS v 10. minutě: {0}", cs10)] if cs10 is not None and not st.support and not st.aram else []

    def note_for(self, st: core.Stats) -> str:
        """Tvoje poznámka k matchupu, jen na začátku hry."""
        if not self.notes or not st.opponent or st.time > 150 or st.result:
            return ""
        if self.note_key != (st.champion, st.opponent):
            self.note_key = (st.champion, st.opponent)
            self.note = self.notes.get(*self.note_key)
        return self.note

    def follow_game(self):
        """Když se objeví okno hry, sedne si do něj: na uložené místo, nebo vlevo nahoru."""
        if self.moving or time.time() < self.next_look:
            return
        self.next_look = time.time() + 1
        box = self.find_game()
        if box is None:
            self.game_screen = None
            return
        screens = monitory.monitors()
        screen = monitory.host(box, screens)
        if screen is None or screen == self.game_screen:
            return
        self.game_screen = screen
        self.x, self.y = self._load_position()
        here = (self.x, self.y, self.x + self.root.winfo_width(), self.y + self.root.winfo_height())
        if monitory.host(here, screens) != screen or not (self.position_file and self.position_file.exists()):
            self.x, self.y = box[0] + round(12 * self.s), box[1] + round(170 * self.s)

    def send_live(self):
        """Pošle do okna data pro obrazovku Živě, jednou za každou odpověď hry."""
        if self.on_live is None or self.stats is None or self.sent == self.stats_at:
            return
        self.sent, st = self.stats_at, self.stats
        self.gold_log.add(st.time, zive.item_gold(st, self.prices))
        self.on_live(zive.build(
            st, core.metrics(st, self.cfg, self.tracker.averages(), self.tracker.cs_recent()) if st.tracked else [],
            timers=self.spells.rows(self.game_now()) if self.spells_active() else None,
            cooldown=self.spells.total if self.spells else None,
            team_timers=self.spells.rows(self.game_now(), team=True) if self.spells_active() else None,
            notes=self.notes.get if self.notes else None,
            gold_alert=self.tracker.gold_alert(self.cfg["goldy"]["po_sekundach"]),
            prices=self.prices, gold_log=self.gold_log.points, item_build=self.builds.of(st) if self.builds else None, wards=self.reminders.wards(st),
            lines=self.cs10_lines(st), recording=(self.rec.status if self.rec else "") or ""))

    def tick(self):
        try:
            while True:
                self.handle(*self.inbox.get_nowait())
        except queue.Empty:
            pass
        if self.ended_at and time.time() - self.ended_at > 60:
            self.stats, self.ended_at, self.idle_since = None, None, 0
        if self.hotkeys:
            self.hotkeys.set_spell_keys(self.spells_active())
        if self.spells_active() and self.spells.pop_expired(self.game_now()) and self.cfg["casovac_spellu"]["zvuk"]:
            self.beep()
        playing = self.stats is not None and self.ended_at is None
        state = {"stav": "hra" if playing else "cekam", "nahrava": (self.rec.status if playing and self.rec else "") or ""}
        if state != self.state:
            self.state = state
            self.on_state(**state)
        idle_hint = self.stats is None and time.time() - self.idle_since < 15
        self.send_live()
        if self.panel:
            self.follow_game()
            self.draw()
            self.apply_window(self.moving or (not self.hidden and (self.stats is not None or idle_hint)))
        self.root.after(250, self.tick)

    def quit(self):
        self.tracker.finish()
        if self.rec:
            self.rec.finish()
        self.root.destroy()

    # kreslení -------------------------------------------------------------
    def text(self, x, y, s, size, color=TEXT, anchor="w", bold=False):
        font = ("Segoe UI", -round(size * self.s), "bold" if bold else "normal")
        return self.canvas.create_text(x * self.s, y * self.s, text=s, fill=color, anchor=anchor, font=font)

    def draw_small(self) -> float:
        """Malý panel přes hru: cíle na jeden řádek, goldy a běžící časovače. Vrací výšku."""
        st, w = self.stats, self.SMALL
        m, sec = divmod(int(st.time), 60)
        head = {"Win": t("Výhra"), "Lose": t("Prohra")}.get(st.result, f"{st.kills}/{st.deaths}/{st.assists}")
        self.text(10, 15, head, 13, bold=True)
        self.text(w - 10, 15, f"{m}:{sec:02d}", 12, DIM, "e")
        y = 37
        for met in core.metrics(st, self.cfg, None) if st.tracked else []:
            color = COLORS[met.status]
            self.text(10, y, MARKS[met.status], 12, color, bold=True)
            self.text(24, y, met.label, 11.5)
            self.text(w - 10, y, met.value, 13, color, "e", bold=True)
            y += 20
        for line in self.cs10_lines(st):
            self.text(10, y, line, 10.5, DIM)
            y += 17
        lead = zive.item_gold(st, self.prices)
        if lead is not None:
            sign, color = ("+", COLORS["ok"]) if lead > 0 else ("−", COLORS["bad"]) if lead < 0 else ("", TEXT)
            self.text(24, y, t("Goldy týmu"), 11.5)
            self.text(w - 10, y, sign + jazyk.thousands(abs(lead)), 13, color, "e", bold=True)
            y += 20
        gold = self.tracker.gold_alert(self.cfg["goldy"]["po_sekundach"])
        if gold and not st.result:
            self.text(10, y, "!", 12, COLORS["bad"], bold=True)
            self.text(24, y, t("V kapse") + " " + jazyk.thousands(gold), 11.5)
            y += 20
        if self.spells_active():
            for n, (champion, spells) in enumerate(self.spells.rows(self.game_now()) + self.spells.rows(self.game_now(), team=True), 1):
                number = f"{n} " if n <= len(self.spells.enemies) else ""  # číslo je klávesa zkratky
                for name, left, back in spells:
                    if back or left is not None:
                        m, sec = divmod(int(left or 0), 60)
                        self.text(10, y, f"{number}{champion[:9]} {name[:7]}", 11)
                        self.text(w - 10, y, "✓" if back else f"{m}:{sec:02d}", 11.5, COLORS["ok" if back else "bad"], "e", bold=True)
                        y += 19
        return y - 5

    def draw(self):
        c, s, w = self.canvas, self.s, self.W
        c.delete("all")
        st = self.stats
        small = st is not None and self.cfg["maly_overlay"]
        if small:
            w, y = self.SMALL, self.draw_small()
        else:
            y = self.draw_full()
        if self.moving:
            self.text(10, y + 10, t("Přetáhni, pak Ctrl+Shift+F10"), 11, COLORS["bad"])
            y += 24
        width, height = round(w * s), round(y * s)
        c.config(width=width, height=height)
        c.create_rectangle(0, 0, width - 1, height - 1, outline=COLORS["bad"] if self.moving else LINE)
        self.root.geometry(f"{width}x{height}+{self.x}+{self.y}")

    def draw_full(self) -> float:
        c, s, w = self.canvas, self.s, self.W
        st = self.stats
        y = 20
        if st is None:
            self.text(12, y, t("LoL cíle"), 14, bold=True)
            self.text(w - 12, y, t("čekám na hru"), 12, DIM, "e")
            y += 22
            self.text(12, y, t("Ctrl+Shift  F9 skrýt · F10 přesunout · F11 konec"), 10.5, DIM)
            y += 16
        else:
            m, sec = divmod(int(st.time), 60)
            head = {"Win": t("Výhra"), "Lose": t("Prohra")}.get(st.result, st.champion)
            self.text(12, y, head, 14, bold=True)
            kp = " · KP " + jazyk.percent(st.kp) if st.kp is not None else ""
            self.text(w - 12, y, f"{st.kills}/{st.deaths}/{st.assists}{kp} · {m}:{sec:02d}", 12, DIM, "e")
            y += 17
            if st.tracked:
                for met in core.metrics(st, self.cfg, self.tracker.averages(), self.tracker.cs_recent()):
                    c.create_line(12 * s, y * s, (w - 12) * s, y * s, fill=LINE)
                    mid = y + 19
                    color = COLORS[met.status]
                    self.text(12, mid, MARKS[met.status], 14, color, bold=True)
                    self.text(28, mid - (7 if met.average else 0), met.label, 12.5)
                    if met.average:
                        self.text(28, mid + 8, met.average, 10.5, DIM)
                    self.text(w - 66, mid, met.value, 18, color, "e", bold=True)
                    self.text(w - 12, mid, met.target, 11, DIM, "e")
                    y += 38
                lines = self.cs10_lines(st)
                if lines:
                    c.create_line(12 * s, y * s, (w - 12) * s, y * s, fill=LINE)
                    for n, line in enumerate(lines):
                        self.text(12, y + 13 + 16 * n, line, 11.5 if n == 0 else 10.5, DIM)
                    y += 10 + 16 * len(lines)
                gold = self.tracker.gold_alert(self.cfg["goldy"]["po_sekundach"])
                if gold and not st.result:
                    c.create_line(12 * s, y * s, (w - 12) * s, y * s, fill=LINE)
                    self.text(12, y + 13, "!", 14, COLORS["bad"], bold=True)
                    self.text(28, y + 13, t("Neutracené goldy") + ": " + jazyk.thousands(gold), 11.5)
                    y += 26
                note = self.note_for(st)
                if note:
                    c.create_line(12 * s, y * s, (w - 12) * s, y * s, fill=LINE)
                    item = c.create_text(12 * s, (y + 7) * s, text=t("Proti {0}", st.opponent) + f": {note[:200]}", fill=TEXT,
                                         anchor="nw", width=(w - 24) * s, font=("Segoe UI", -round(11.5 * s)))
                    y = c.bbox(item)[3] / s + 7
            else:
                self.text(12, y + 8, t("V tomhle režimu cíle nesleduju."), 11.5, DIM)
                y += 22
        if self.spells_active():
            c.create_line(12 * s, y * s, (w - 12) * s, y * s, fill=LINE)
            self.text(12, y + 13, t("Spelly soupeřů"), 11.5, DIM)
            self.text(w - 12, y + 13, "Ctrl+Shift 1–5 · F1–F5", 10, DIM, "e")
            y += 26
            for n, (champion, spells) in enumerate(self.spells.rows(self.game_now()), 1):
                self.text(12, y + 9, str(n), 11.5, DIM, bold=True)
                self.text(27, y + 9, champion[:9], 11.5)
                for x, (name, left, back) in zip((104, 186), spells):
                    if back:
                        self.text(x, y + 9, f"{name[:7]} ✓", 11, COLORS["ok"], bold=True)
                    elif left is None:
                        self.text(x, y + 9, name[:9], 11, DIM)
                    else:
                        m, sec = divmod(int(left), 60)
                        self.text(x, y + 9, f"{name[:5]} {m}:{sec:02d}", 11, COLORS["bad"], bold=True)
                y += 19
            y += 5
        if st is not None and self.rec and self.rec.status and not st.result:
            self.text(12, y + 9, self.rec.status, 10.5, DIM)
            y += 21
        return y


def main():
    is_demo, managed = "--demo" in sys.argv, "--rizeno" in sys.argv
    logging.basicConfig(filename=HERE / "overlay.log", level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    # Jeden overlay na složku, drží se po celý běh. Kopie appky jinde (třeba na testy) se s ním nehádá.
    mutex = kernel32.CreateMutexW(None, False, f"lol-cile-overlay-{zlib.crc32(str(HERE).lower().encode()):08x}")
    if ctypes.get_last_error() == 183:
        user32.MessageBoxW(None, t("Overlay už běží. Ukončíš ho přes Ctrl+Shift+F11."), t("LoL cíle"), 0x40)
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass
    try:
        cfg = core.load_config(HERE / "config.json")
        jazyk.use(cfg["jazyk"])
        history = core.History(None if is_demo else HERE / "historie.json")
        inbox, stop = queue.Queue(), threading.Event()
        fetch = make_demo_fetcher() if is_demo else make_fetcher(URL)
        rec = practice = notes = None
        if not is_demo:
            practice, notes = core.Practice(HERE / "rozcvicka.json"), core.Notes(HERE / "poznamky.json")

        def show_report(session: Path):
            report.build(session)
            if managed:
                tell(rozbor=session.name)

        if cfg["nahravat_smrti"] and not is_demo:
            rec = recorder.Recorder(HERE / "rozbory", show_report)
        hotkeys = Hotkeys(inbox)
        tracker = core.Tracker(history, practice, cfg["goldy"]["od"],
                               core.History(None if is_demo else HERE / "historie_aram.json", core.ARAM))
        app = Overlay(cfg, tracker, inbox, HERE / "pozice.json", rec, hotkeys, notes,
                      ceny.Prices(HERE / "ceny.json").start(), buildy.Builds(HERE / "buildy.json"))
        threading.Thread(target=poll, args=(fetch, inbox, stop), daemon=True).start()
        threading.Thread(target=hotkeys.run, daemon=True).start()
        if managed:
            app.on_state, app.on_live = tell, lambda data: tell(zive=data)
            threading.Thread(target=obey, args=(inbox,), daemon=True).start()
        app.root.mainloop()
        stop.set()
    except Exception as e:
        logging.exception("Overlay spadl")
        user32.MessageBoxW(None, t("Overlay spadl: {0}\nPodrobnosti jsou v overlay.log.", e), t("LoL cíle"), 0x10)
        raise
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(mutex))


if __name__ == "__main__":
    main()
