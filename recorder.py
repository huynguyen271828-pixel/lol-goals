"""Nahrává okno hry do paměti a po každé tvojí smrti uloží posledních pár sekund.

Bere jen obsah okna hry (Windows Graphics Capture), ne obrazovku. Co okno překrývá
nebo co děláš po alt-tabu, se do záznamu nedostane.
Během hry se z obrazu nic nečte ani neukazuje. Rozbor dělá až report.py po zápase.
"""
from __future__ import annotations

import ctypes
import json
import logging
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from ctypes import wintypes
from pathlib import Path

import core
from jazyk import t

GAME_TITLE = "League of Legends (TM) Client"
BEFORE, AFTER = 15, 2  # sekundy kolem smrti
FPS = 20
KEEP_GAMES = 20  # starší rozbory se mažou, ať nezaplní disk
NO_WINDOW = 0x08000000
ENCODERS = [
    ("h264_nvenc", ["-preset", "p3", "-tune", "ull", "-delay", "0", "-cq", "26"]),
    ("h264_amf", ["-usage", "ultralowlatency", "-quality", "speed"]),
    ("h264_qsv", ["-preset", "veryfast", "-async_depth", "1"]),
    ("libx264", ["-preset", "ultrafast", "-tune", "zerolatency", "-crf", "24", "-threads", "2"]),
]

user32 = ctypes.WinDLL("user32")
user32.FindWindowW.restype = wintypes.HWND
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]


def game_window(title: str = GAME_TITLE):
    """(hwnd, šířka, výška) okna hry, nebo None, když neexistuje nebo je minimalizované."""
    hwnd = user32.FindWindowW(None, title)
    if not hwnd or user32.IsIconic(hwnd):
        return None
    r = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    return (hwnd, r.right, r.bottom) if r.right > 200 and r.bottom > 200 else None


# ffmpeg ---------------------------------------------------------------------------
def pick_encoder(ffmpeg: str):
    for name, opts in ENCODERS:
        cmd = [ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=s=640x360:r=20:d=0.3", "-pix_fmt", "yuv420p",
               "-c:v", name, *opts, "-f", "null", "-"]
        try:
            if subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=15,
                              creationflags=NO_WINDOW).returncode == 0:
                return name, opts
        except subprocess.TimeoutExpired:
            pass
    raise RuntimeError("ffmpeg neumí H.264")


class Stream:
    """Běžící ffmpeg. Obraz teče rourou do paměti, takže s koncem appky skončí i nahrávání."""

    def __init__(self, ffmpeg, encoder, window, log):
        name, opts = encoder
        self.window = window
        self.chunks: deque[tuple[float, bytes]] = deque()
        self.lock = threading.Lock()
        grab = (f"gfxcapture=hwnd={window[0]}:max_framerate={FPS}:width=-2:height=-2,"
                f"hwdownload,format=bgra,fps={FPS},format=yuv420p")
        self.proc = subprocess.Popen(
            [ffmpeg, "-v", "error", "-filter_complex", grab, "-c:v", name, *opts, "-g", str(FPS), "-bf", "0",
             "-flush_packets", "1", "-mpegts_flags", "resend_headers", "-pat_period", "0.5", "-f", "mpegts", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, creationflags=NO_WINDOW)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while data := self.proc.stdout.read1(65536):
            now = time.time()
            with self.lock:
                self.chunks.append((now, data))
                while self.chunks[0][0] < now - BEFORE - AFTER - 6:
                    self.chunks.popleft()

    def since(self, wall: float) -> tuple[bytes, float]:
        with self.lock:
            part = [c for c in self.chunks if c[0] >= wall]
        return b"".join(c[1] for c in part), part[-1][0] if part else 0.0

    @property
    def alive(self):
        return self.proc.poll() is None

    def stop(self):
        self.proc.kill()
        self.proc.wait()


class Recorder:
    def __init__(self, folder: Path, on_report=None, title=GAME_TITLE, ffmpeg=None):
        self.folder, self.on_report, self.title = folder, on_report, title
        self.ffmpeg = shutil.which("ffmpeg") if ffmpeg is None else ffmpeg
        self.status = "" if self.ffmpeg else t("Nahrávání: chybí ffmpeg")
        self.stream: Stream | None = None
        self.session: Path | None = None
        self.meta: dict = {}
        self.resumed = False  # navazuje se na hru nahrávanou před restartem overlaye
        self.known: set[float] = set()
        self.dead_log: deque[tuple[float, list[str], list[str]]] = deque(maxlen=40)  # čas, mrtví soupeři, mrtví spoluhráči
        self.was_dead, self.alive_since = False, None  # herní čas posledního návratu do hry
        self.jobs: list[threading.Thread] = []
        self.lock = threading.Lock()
        self.retry_at = 0.0
        self.fails = 0
        self.encoder = None
        self.log = None
        if self.ffmpeg:
            threading.Thread(target=self._prepare, daemon=True).start()

    def _prepare(self):
        try:
            self.encoder = pick_encoder(self.ffmpeg)
        except Exception:
            logging.exception("Nahrávání nejde připravit")
            self.status = t("Nahrávání nejde spustit, viz overlay.log")

    # volá se z overlaye zhruba jednou za sekundu
    def on_stats(self, st: core.Stats):
        if not self.encoder or st.result:
            return
        now = time.time()
        self._ensure_session(st, now - st.time)
        self._ensure_stream(now)
        self.dead_log.append((now, [e["champion"] for e in st.enemies if e["dead"]],
                              [a["champion"] for a in st.allies if a["dead"]]))
        if self.was_dead and not st.dead:
            self.alive_since = st.time
        self.was_dead = st.dead
        for d in st.death_list:
            if d["time"] in self.known:
                continue
            self.known.add(d["time"])
            wall = now - (st.time - d["time"])
            if now - wall < 5 and self.stream:  # starší smrti už v paměti nejsou
                since = self.alive_since
                known = {"enemies": len(st.enemies), "allies": len(st.allies), "gold": round(st.gold),
                         "alive_for": round(d["time"] - since, 1) if since is not None and since < d["time"] else None,
                         "spells": core._spells(st.player)}
                job = threading.Thread(target=self._save_death, args=(self.stream, self.session, self.meta, d, wall, known))
                self.jobs.append(job)
                job.start()

    def _ensure_session(self, st, start):
        m = self.meta
        if m and m["champion"] == st.champion and abs(m["start"] - start) < 300:
            return
        if m:
            self.finish()
        self.dead_log.clear()
        self.was_dead, self.alive_since = False, None
        self.fails = 0
        self.resumed = self._resume(st, start)
        if self.resumed:
            return
        stamp = time.strftime("%Y-%m-%d_%H%M", time.localtime(start))
        safe = "".join(c for c in st.champion if c.isalnum()) or "hra"
        self.session = self.folder / f"{stamp}_{safe}"
        self._prune()
        self.meta = {"champion": st.champion, "start": round(start), "mode": st.mode, "deaths": []}
        self.known = set()

    def _resume(self, st, start) -> bool:
        """Overlay se uprostřed hry pustil znovu: pokračuje ve stejné složce, jinak by přepsal uložené smrti."""
        for file in self.folder.glob("*/smrti.json"):
            try:
                meta = json.loads(file.read_text(encoding="utf-8"))
                same = meta["champion"] == st.champion and abs(meta["start"] - start) < 300
            except (OSError, ValueError, KeyError):
                continue
            if same:
                meta["mode"] = st.mode
                self.session, self.meta, self.known = file.parent, meta, {d["time"] for d in meta["deaths"]}
                return True
        return False

    def _prune(self):
        """Smaže nejstarší složky her, které vytvořila tahle appka."""
        if not self.folder.is_dir():
            return
        games = sorted(p for p in self.folder.iterdir()
                       if p.is_dir() and re.fullmatch(r"\d{4}-\d\d-\d\d_\d{4}_\w+", p.name)
                       and (p / "smrti.json").exists())
        for old in games[:-KEEP_GAMES]:
            shutil.rmtree(old, ignore_errors=True)

    def _ensure_stream(self, now):
        if self.stream and not self.stream.alive:
            self.stream, self.retry_at, self.fails = None, now + 5, self.fails + 1
        window = game_window(self.title)
        if window is None:
            if not self.stream:
                self.status = t("Nahrávání: nevidím okno hry")
            return
        if self.stream and self.stream.window != window:  # změna velikosti nebo nové okno
            self.stream.stop()
            self.stream = None
        if not self.stream and now >= self.retry_at:
            if self.fails >= 5:
                self.status = t("Nahrávání selhalo, viz ffmpeg.log")
                return
            self.folder.mkdir(parents=True, exist_ok=True)
            self.log = self.log or open(self.folder / "ffmpeg.log", "ab")
            self.stream = Stream(self.ffmpeg, self.encoder, window, self.log)
        if self.stream:
            self.status = t("● nahrávám smrti ({0})", len(self.meta["deaths"]))

    def _save_death(self, stream, session, meta, d, wall, known):
        try:
            time.sleep(max(0.0, wall + AFTER - time.time()))
            data, end = stream.since(wall - BEFORE - 1)
            if not data:
                return
            session.mkdir(parents=True, exist_ok=True)
            m, s = divmod(int(d["time"]), 60)
            clip = session / f"smrt_{m:02d}-{s:02d}.mp4"
            subprocess.run([self.ffmpeg, "-v", "error", "-y", "-f", "mpegts", "-i", "-", "-c", "copy",
                            "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", str(clip)],
                           input=data, check=True, capture_output=True, creationflags=NO_WINDOW)
            log = [(round(t - wall, 1), e, a) for t, e, a in list(self.dead_log) if t >= wall - BEFORE - 2]
            with self.lock:
                meta["deaths"].append({**d, "clip": clip.name, "end_after_death": round(end - wall, 2),
                                       **known, "dead_log": [(t, e) for t, e, _ in log],
                                       "ally_log": [(t, a) for t, _, a in log]})
                meta["deaths"].sort(key=lambda x: x["time"])
                (session / "smrti.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        except subprocess.CalledProcessError as e:
            logging.error("Klip se neuložil: %s", e.stderr.decode(errors="replace"))
        except Exception:
            logging.exception("Klip se neuložil")

    def finish(self):
        """Konec hry: zastaví nahrávání a na pozadí připraví rozbor."""
        stream, self.stream = self.stream, None
        session, jobs, resumed = self.session, self.jobs, self.resumed
        self.jobs, self.resumed = [], False
        if not stream and not jobs:
            return

        def work():
            for j in jobs:
                j.join(30)
            if stream:
                stream.stop()
            if (jobs or resumed) and (session / "smrti.json").exists() and self.on_report:
                try:
                    self.on_report(session)
                except Exception:
                    logging.exception("Rozbor se nepovedl")
        threading.Thread(target=work).start()  # ne daemon: dodělá se i po zavření overlaye
