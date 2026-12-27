"""Damage po zápase. Během hry ho League nikde neprozrazuje, po ní ho zná klient League na tomhle počítači.

Klientovi posílá jen dotazy na čtení. Adresu a jednorázové heslo k nim má klient v souboru lockfile a mění je
s každým spuštěním. Heslo se nikam neukládá. Z výsledků se ukládají jen championi a čísla, ne jména hráčů.
"""
from __future__ import annotations

import base64
import ctypes
import json
import logging
import ssl
import threading
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path

import core
import hlidac

EVERY, TRIES = 20, 15  # výsledky bývají v klientovi až chvíli po konci hry
LIST = "/lol-match-history/v1/products/lol/current-summoner/matches?begIndex=0&endIndex=19"
EOG = "/lol-end-of-game/v1/eog-stats-block"

_k = hlidac.kernel32
_k.OpenProcess.restype = wintypes.HANDLE
_k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]


def client_folder() -> Path | None:
    """Složka běžícího klienta League."""
    pid = hlidac.find_pid(hlidac.LEAGUE)
    handle = _k.OpenProcess(0x1000, False, pid) if pid else None
    if not handle:
        return None
    try:
        name, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return Path(name.value).parent if _k.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)) else None
    finally:
        _k.CloseHandle(handle)


class Client:
    def __init__(self, folder: Path):
        _, _, port, password, scheme = (folder / "lockfile").read_text(encoding="utf-8").strip().split(":")
        self.base = f"{scheme}://127.0.0.1:{int(port)}"
        self.auth = "Basic " + base64.b64encode(f"riot:{password}".encode()).decode()
        ctx = ssl.create_default_context()  # klient má vlastní certifikát, spojení nejde mimo počítač
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx))

    def get(self, path: str):
        request = urllib.request.Request(self.base + path, headers={"Authorization": self.auth, "Accept": "application/json"})
        with self.opener.open(request, timeout=10) as r:
            return json.loads(r.read())


def closest(game: dict, matches: list[dict]) -> dict | None:
    """Zápas z klienta, který patří k uložené hře. `matches`: {"at": začátek nebo None, "kda": [k, d, a], ...}"""
    def distance(m):
        return sum(abs(a - b) for a, b in zip(m["kda"], (game["kills"], game["deaths"], game["assists"])))
    # Klient počítá začátek už od načítání hry, uložená hra až od nuly na hodinách.
    fits = [m for m in matches if distance(m) <= 3 and (
        abs(m["length"] - game["time"]) <= 60 if m["at"] is None else -120 <= game["start"] - m["at"] <= 900)]
    return min(fits, key=lambda m: (distance(m), abs(m["length"] - game["time"])), default=None)


def from_history(client, names: dict) -> list[dict]:
    """Poslední zápasy. Seznam obsahuje jen tebe, všech deset hráčů má až detail zápasu."""
    me = client.get("/lol-summoner/v1/current-summoner")["puuid"]

    def players(game_id):
        full = client.get(f"/lol-match-history/v1/games/{int(game_id)}")
        mine = {i["participantId"] for i in full["participantIdentities"] if i["player"].get("puuid") == me}
        return [{"champion": names.get(p["championId"], "?"), "team": p["teamId"], "me": p["participantId"] in mine,
                 "dealt": p["stats"]["totalDamageDealtToChampions"], "taken": p["stats"]["totalDamageTaken"]}
                for p in full["participants"]]
    out = []
    for g in client.get(LIST)["games"]["games"]:
        s = g["participants"][0]["stats"]
        out.append({"at": g["gameCreation"] / 1000, "length": g["gameDuration"], "kda": [s["kills"], s["deaths"], s["assists"]],
                    "players": lambda i=g["gameId"]: players(i)})
    return out


def from_end_screen(client, names: dict) -> list[dict]:
    """Obrazovka po hře, pro režimy, které se v historii zápasů neukážou."""
    try:
        d = client.get(EOG)
    except urllib.error.HTTPError:  # mimo obrazovku po hře neexistuje
        return []
    players, kda = [], None
    for team in d["teams"]:
        for p in team["players"]:
            s, me = p["stats"], bool(p.get("isLocalPlayer"))
            players.append({"champion": names.get(p["championId"], "?"), "team": team["teamId"], "me": me,
                            "dealt": s["TOTAL_DAMAGE_DEALT_TO_CHAMPIONS"], "taken": s["TOTAL_DAMAGE_TAKEN"]})
            if me:
                kda = [s["CHAMPIONS_KILLED"], s["NUM_DEATHS"], s["ASSISTS"]]
    return [{"at": None, "length": d["gameLength"], "kda": kda, "players": lambda: players}] if kda else []


def find(records: list[dict], game: dict) -> dict | None:
    return next((r for r in records if r["champion"] == game["champion"] and abs(r["start"] - game["start"]) < 300), None)


class Collector:
    """Na pozadí doplňuje damage k uloženým hrám, i k těm z doby, kdy appka neběžela."""

    def __init__(self, root: Path, playing=lambda: hlidac.league_runs(hlidac.GAME), connect=None):
        self.root, self.path, self.playing = root, root / "damage.json", playing
        self.connect = connect or (lambda: Client(folder) if (folder := client_folder()) else None)
        self.state, self.tries = None, 0

    def missing(self) -> list[dict]:
        games = [g for name in ("historie.json", "historie_aram.json") for g in core._read_json(self.root / name, [])[-20:]]
        records = core._read_json(self.path, [])
        return [g for g in games if not find(records, g)]

    def step(self):
        games = self.missing()
        if not games or self.playing():
            return
        client = self.connect()
        if not client:
            self.state = None
            return
        state = (client.base, [g["start"] for g in games])
        self.tries = self.tries + 1 if state == self.state else 1
        self.state = state
        if self.tries > TRIES:  # tyhle hry už klient nezná, znovu to zkusí po další hře nebo po restartu klienta
            return
        try:
            self.fill(client, games)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
            if self.tries == TRIES:
                logging.warning("Damage se z klienta nepovedlo načíst: %r", e)

    def fill(self, client, games: list[dict]):
        names = {c["id"]: c["name"] for c in client.get("/lol-game-data/assets/v1/champion-summary.json")}
        try:
            matches = from_history(client, names)
        except (OSError, KeyError, IndexError, TypeError):
            matches = []
            if self.tries == TRIES:
                raise
        newest, failed = max(games, key=lambda g: g["start"]), None
        for g in games:
            try:
                hit = closest(g, matches) or closest(g, from_end_screen(client, names) if g is newest else [])
                players = hit["players"]() if hit else []
            except (OSError, ValueError, KeyError, TypeError) as e:  # jeden vadný zápas nezdrží ostatní
                failed = e
                continue
            mine = next((p for p in players if p["me"]), None)
            if mine and mine["champion"] in (g["champion"], "?"):
                records = core._read_json(self.path, [])
                core._write_json(self.path, records + [{"start": g["start"], "champion": g["champion"], "players": players}])
        if failed:
            raise failed

    def start(self):
        def run():
            while True:
                try:
                    self.step()
                except Exception:
                    logging.exception("Damage")
                time.sleep(EVERY)
        threading.Thread(target=run, daemon=True).start()
        return self
