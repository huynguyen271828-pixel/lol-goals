"""Místní stránky: přehled, tahák a rozbor smrtí.

Běží jen na tomhle počítači (127.0.0.1) a nic neposílá ven.
Server spouští app.py, která přes `control` ovládá i overlay.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import core
import damage
import jazyk
import reasons
import recap
import report
import summary
from jazyk import t

HERE = Path(__file__).resolve().parent
SESSION = r"\d{4}-\d\d-\d\d_\d{4}_\w+"
MEDIA = r"smrt_\d\d-\d\d\.mp4|mapa\.jpg"
TYPES = {".mp4": "video/mp4", ".jpg": "image/jpeg"}
STATIC = {"/panel.js": "text/javascript; charset=utf-8", "/panel.css": "text/css; charset=utf-8", "/ikona.ico": "image/x-icon"}


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _key(death_time: float) -> str:
    return f"{death_time:.2f}"


class Site:
    """Data pro stránky. Vše čte z disku při každém dotazu, aby sedělo s tím, co overlay zrovna uložil."""

    def __init__(self, root: Path, control=None):
        self.root, self.control = root, control
        self.config = root / "config.json"
        self.games_dir = root / "rozbory"
        self.notes = core.Notes(root / "poznamky.json")
        self.lock = threading.Lock()
        self.last_request = time.time()

    def settings(self) -> dict:
        cfg = core.load_config(self.config)
        jazyk.use(cfg["jazyk"])
        return cfg

    def sessions(self) -> list[str]:
        if not self.games_dir.is_dir():
            return []
        return sorted(p.name for p in self.games_dir.iterdir()
                      if re.fullmatch(SESSION, p.name) and (p / "smrti.json").exists())

    def games(self) -> list[dict]:
        return _read(self.root / "historie.json", [])

    def _game(self, meta: dict, games: list[dict]) -> dict | None:
        return next((g for g in games if g["champion"] == meta["champion"] and abs(g["start"] - meta["start"]) < 300), None)

    @staticmethod
    def _guesses(meta: dict, analysed: list[dict], game: dict | None, cfg: dict) -> dict[float, dict]:
        return reasons.suggest(meta["deaths"], meta.get("mode"), {d["time"]: d.get("before") for d in analysed}, game,
                               cfg["goldy"]["od"], {d["time"]: d.get("spells") for d in analysed})

    def session(self, name: str) -> dict | None:
        folder = self.games_dir / name
        meta = _read(folder / "smrti.json", None)
        if meta is None:
            return None
        with self.lock:
            old = _read(folder / "rozbor.json", None)
            cfg = self.settings()
            now = cfg["minimapa"]
            stale = old is None or old.get("verze") != report.VERSION or old.get("minimapa", now) != now or len(old["deaths"]) != len(meta["deaths"])
            if stale:  # i po změně výřezu minimapy, nebo když rozbor vznikl uprostřed hry
                report.build(folder, config=self.config)
        data = _read(folder / "rozbor.json", None)
        if data is None:
            return None
        marks = _read(folder / "znacky.json", {})
        game = self._game(meta, self.games())
        guesses = self._guesses(meta, data["deaths"], game, cfg)
        for d in data["deaths"]:
            d["guess"] = guesses.get(d["time"])
            m = marks.get(_key(d["time"]), {})
            d["tag"] = m.get("tag")
            d["pos"] = m.get("pos") or d.get("auto_pos")
            d["pos_manual"] = bool(m.get("pos"))
        opponent = game.get("opponent") if game else None
        data.update(tags=reasons.tags(meta.get("mode")), session=name, opponent=opponent,
                    note=self.notes.get(meta["champion"], opponent) if opponent else "")
        return data

    def mark(self, name: str, death_time: float, **fields) -> bool:
        folder = self.games_dir / name
        meta = _read(folder / "smrti.json", None)
        if meta is None or not any(_key(d["time"]) == _key(death_time) for d in meta["deaths"]):
            return False
        with self.lock:
            marks = _read(folder / "znacky.json", {})
            entry = marks.setdefault(_key(death_time), {})
            for k, v in fields.items():
                if v is None:
                    entry.pop(k, None)
                else:
                    entry[k] = v
            core._write_json(folder / "znacky.json", marks)
        return True

    def _all_games(self) -> tuple[list[dict], list[dict]]:
        """Hry z Riftu a z ARAMu i s damage, když už je stažený."""
        rift, howling, records = self.games(), _read(self.root / "historie_aram.json", []), _read(self.root / "damage.json", [])
        for g in rift + howling:
            g["damage"] = (damage.find(records, g) or {}).get("players")
        return rift, howling

    def _deaths(self, name: str, games: list[dict], cfg: dict) -> dict | None:
        """Smrti jedné hry s důvody. Klipy nečte, bere jen to, co už je spočítané."""
        folder = self.games_dir / name
        meta, marks = _read(folder / "smrti.json", None), _read(folder / "znacky.json", {})
        if meta is None:
            return None
        done = _read(folder / "rozbor.json", {})
        analysed = {d["time"]: d for d in done.get("deaths", [])}
        guesses = self._guesses(meta, list(analysed.values()), self._game(meta, games), cfg)
        rows = []
        for d in meta["deaths"]:
            m, g = marks.get(_key(d["time"]), {}), guesses[d["time"]]
            rows.append({"time": d["time"], "killer": d["killer"], "tag": m.get("tag"), "guess": g["tag"], "flash": g["flash"],
                         "facts": g["facts"], "pos": m.get("pos") or analysed.get(d["time"], {}).get("auto_pos")})
        return {"start": meta["start"], "champion": meta["champion"], "session": name, "aram": meta.get("mode") in core.ARAM,
                "ready": done.get("verze") == report.VERSION and len(analysed) == len(rows), "deaths": rows}

    def recap(self, which: str = "") -> dict | None:
        """Shrnutí hry podle času začátku nebo složky s klipy, bez údaje té poslední."""
        cfg = self.settings()
        rift, howling = self._all_games()
        rows = [summary.game_row(g, cfg, aram) for games, aram in ((rift, False), (howling, True)) for g in games if g.get("time", 0) > 0]
        rows.sort(key=lambda r: r["start"])
        clips = [c for c in (self._deaths(n, rift, cfg) for n in self.sessions()) if c]

        def clip(row):
            return next((c for c in clips if c["champion"] == row["champion"] and abs(c["start"] - row["start"]) < 300), None)
        if which.isdigit():
            at = next((i for i, r in enumerate(rows) if r["start"] == int(which)), None)
        elif which:
            at = next((i for i, r in enumerate(rows) if (clip(r) or {}).get("session") == which), None)
        else:
            at = len(rows) - 1 if rows else None
        if at is None:
            return None
        row, mine = rows[at], clip(rows[at])
        earlier = [r for r in rows[:at] if r["aram"] == row["aram"]]
        tops = [recap.top(c["deaths"]) for c in map(clip, reversed(earlier)) if c]
        return {"game": row, "clips": mine, "recap": recap.build(row, earlier, mine["deaths"] if mine else [], [one and one[0] for one in tops]),
                "previous": rows[at - 1]["start"] if at else None, "next": rows[at + 1]["start"] if at + 1 < len(rows) else None}

    def overview(self) -> dict:
        cfg = self.settings()
        deaths, links, maps = [], [], {}
        rift, howling = self._all_games()
        for name in self.sessions():
            one = self._deaths(name, rift, cfg)
            if one is None:
                continue
            links.append({k: one[k] for k in ("start", "champion", "session", "aram")})
            deaths += [{**links[-1], **d} for d in one["deaths"]]
            if (self.games_dir / name / "mapa.jpg").exists():
                maps["aram" if one["aram"] else "rift"] = f"/hra/{name}/mapa.jpg"
        out = summary.summary(rift, howling, deaths, cfg)
        latest = self.recap()
        out.update(last=latest and latest["recap"], sessions=links, notes=self.notes.all(), maps=maps, settings=core.settings(cfg), limits=core.SETTINGS,
                   practice=core.Practice(self.root / "rozcvicka.json").runs[-20:])
        return out


    def state(self) -> dict:
        """Pro panel v okně: co dělá overlay a jestli od načtení stránky přibyla data."""
        files = [self.root / n for n in ("historie.json", "historie_aram.json", "rozcvicka.json", "damage.json")]
        out = {"verze": [f.stat().st_mtime_ns // 10**6 if f.exists() else 0 for f in files]}
        return {**out, **(self.control.status() if self.control else {})}


class Handler(BaseHTTPRequestHandler):
    site: Site
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _local(self) -> bool:
        """Jen dotazy mířené přímo na tenhle počítač, ne přes cizí doménu."""
        port = self.server.server_address[1]
        return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def _send(self, code: int, body: bytes = b"", ctype: str = "text/plain; charset=utf-8", extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _page(self, name: str, data: dict):
        blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
        html = (HERE / name).read_text(encoding="utf-8").replace("/*DATA*/null", blob)
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def _file(self, path: Path):
        size = path.stat().st_size
        ctype = TYPES[path.suffix]
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        if m and int(m[1]) < size:
            a, b = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
            with open(path, "rb") as f:
                f.seek(a)
                body = f.read(b - a + 1)
            return self._send(206, body, ctype, [("Accept-Ranges", "bytes"), ("Content-Range", f"bytes {a}-{b}/{size}")])
        self._send(200, path.read_bytes(), ctype, [("Accept-Ranges", "bytes")])

    def do_GET(self):
        if not self._local():
            return self._send(403, b"forbidden")
        path = self.path.split("?")[0]
        try:
            if path == "/ping":
                return self._send(200, b"lol-cile")
            self.site.last_request = time.time()
            if path == "/api/stav":
                return self._send(200, json.dumps(self.site.state()).encode(), "application/json")
            if path == "/api/zive":
                control = self.site.control
                return self._send(200, json.dumps(control.live if control else None, ensure_ascii=False).encode(),
                                  "application/json")
            if path == "/zive":
                return self._send(200, (HERE / "zive.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/jazyk.js":
                self.site.settings()
                blob = json.dumps(jazyk.words(), ensure_ascii=False)
                script = (HERE / "jazyk.js").read_text(encoding="utf-8").replace("/*WORDS*/null", blob)
                return self._send(200, script.encode("utf-8"), STATIC["/panel.js"])
            if path in STATIC:
                return self._send(200, (HERE / path[1:]).read_bytes(), STATIC[path])
            if path == "/":
                return self._page("prehled.html", self.site.overview())
            if m := re.fullmatch(rf"/souhrn/(?:(\d+|{SESSION})/)?", path):
                data = self.site.recap(m[1] or "")
                if data is None and m[1]:  # krátká hra není v historii, ale klipy má
                    return self._send(302, extra=[("Location", f"/hra/{m[1]}/" if re.fullmatch(SESSION, m[1]) else "/")])
                return self._page("souhrn.html", data)
            if m := re.fullmatch(f"/hra/({SESSION})/", path):
                data = self.site.session(m[1])
                return self._page("report.html", data) if data else self._send(404, b"not found")
            if m := re.fullmatch(f"/hra/({SESSION})/({MEDIA})", path):
                file = self.site.games_dir / m[1] / m[2]
                return self._file(file) if file.is_file() else self._send(404, b"not found")
            self._send(404, b"not found")
        except ConnectionError:
            pass
        except Exception:  # třeba poškozený klip nebo chybějící ffmpeg
            logging.exception("stránka %s", path)
            self._send(500, t("Rozbor se nepovedl načíst. Podrobnosti jsou v overlay.log.").encode())

    def do_POST(self):
        self.site.last_request = time.time()
        port = self.server.server_address[1]
        origin = self.headers.get("Origin")
        length = int(self.headers.get("Content-Length") or 0)
        if (not self._local() or origin not in (None, f"http://127.0.0.1:{port}", f"http://localhost:{port}")
                or not self.headers.get("Content-Type", "").startswith("application/json") or length > 20000):
            return self._send(403, b"forbidden")
        try:
            body = json.loads(self.rfile.read(length))
            ok = self._change(self.path, body)
        except (ValueError, KeyError, TypeError):
            ok = False
        self._send(200 if ok else 400, b"ok" if ok else b"bad request")

    def _change(self, path: str, body: dict) -> bool:
        if path == "/api/poznamka":
            me, enemy, text = str(body["me"]), str(body["enemy"]), str(body["text"])
            if not (0 < len(me) <= 40 and 0 < len(enemy) <= 40) or "|" in me + enemy or len(text) > 2000:
                return False
            self.site.notes.set(me, enemy, text)
            return True
        control = self.site.control
        if path == "/api/nastaveni":
            if not core.save_settings(self.site.config, dict(body)):
                return False
            if control:
                control.apply()
            return True
        if path == "/api/overlay":
            return control is not None and body["rezim"] in ("overlay", "ukazka", None) and control.set(body["rezim"])
        if path == "/api/spell":
            slot, which = body["slot"], body["spell"]
            return control is not None and slot in range(10) and which in range(2) and control.spell(slot, which)
        if path == "/api/fokus":
            return control is not None and control.back_to_game()
        if path == "/api/okno":
            if control:
                control.show()
            return control is not None
        name, when = str(body["session"]), float(body["time"])
        if not re.fullmatch(SESSION, name):
            return False
        if path == "/api/znacka":
            tag = body["tag"]
            return (tag is None or tag in reasons.RIFT + reasons.ARAM) and self.site.mark(name, when, tag=tag)
        if path == "/api/poloha":
            pos = body["pos"]
            if pos is not None:
                pos = [round(float(pos[0]), 4), round(float(pos[1]), 4)]
                if len(body["pos"]) != 2 or not all(0 <= v <= 1 for v in pos):
                    return False
            return self.site.mark(name, when, pos=pos)
        return False


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # na Windows by jinak šlo port obsadit dvakrát
    daemon_threads = True


def start(root: Path, port: int, control=None) -> Server | None:
    """Spustí server na pozadí. Vrátí None, když port drží někdo jiný."""
    handler = type("BoundHandler", (Handler,), {"site": Site(root, control)})
    try:
        server = Server(("127.0.0.1", port), handler)
    except OSError:
        return None
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def running(port: int) -> bool:
    """Běží už na portu naše stránky (třeba v overlayi)?"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/ping", timeout=1) as r:
            return r.read() == b"lol-cile"
    except OSError:
        return False


def url(port: int, session: str | None = None) -> str:
    return f"http://127.0.0.1:{port}/" + (f"souhrn/{session}/" if session else "")
