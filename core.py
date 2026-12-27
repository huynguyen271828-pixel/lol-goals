"""Výpočty nad daty z Live Client Data API. Bez UI a bez sítě, ať se dají testovat."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import jazyk
from jazyk import dec as _num, t

EARLY = 600  # "early" = prvních 10 minut
MIN_SAVED_GAME = 600  # kratší hry (remake) se do historie neukládají
AVG_GAMES = 10

DEFAULT_CONFIG = {
    "jazyk": "auto",  # auto = podle Windows, jinak cs nebo en
    "cile": {
        "cs_za_minutu": 7.0,
        "smrti_do_10_min": 1,
        "smrti_celkem": 5,
        "vision_za_minutu": 0.8,
    },
    "cile_support": {
        "smrti_do_10_min": 1,
        "smrti_celkem": 6,
        "vision_za_minutu": 2.0,
    },
    "cile_aram": {"kda": 3.0, "ucast_na_zabitich": 60, "smrti_celkem": 10},  # účast v procentech
    "overlay_po_startu": True,  # zapnout overlay hned s oknem
    "panel_pres_hru": False,  # vypnuté: všechno je jen v okně na druhém monitoru, přes hru se nekreslí nic
    "maly_overlay": True,  # přes hru jen to hlavní, zbytek je na obrazovce Živě
    "jiny_monitor": True,  # okno dávat na jiný monitor, než na kterém běží League
    "otevrit_s_lolkem": False,  # hlidac.py otevře okno, jakmile se zapne League
    "pruhlednost": 0.88,
    "velikost": 1.0,
    "goldy": {"od": 1500, "po_sekundach": 90},  # upozornění na neutracené goldy
    "upozorneni": {"objektiv_zvuk": True, "objektiv_predem": 60, "vision_zvuk": True, "vision_po_minutach": 3},
    "port": 8377,  # místní stránky s přehledem, jen pro tenhle počítač
    "nahravat_smrti": True,
    "minimapa": {"velikost": 0.26, "vlevo": False},
    "casovac_spellu": {
        "zapnuto": False,  # proti pravidlům Riotu pro appky, zapíná si ho každý sám
        "zvuk": True,  # pípnutí, když časovač doběhne
        # Základní cooldowny v sekundách podle interního názvu spellu. 0 = neměřit (Smite má nabití).
        "cooldowny": {
            "SummonerFlash": 300, "SummonerDot": 180, "SummonerHeal": 240, "SummonerBarrier": 180,
            "SummonerExhaust": 240, "SummonerHaste": 240, "SummonerBoost": 240,
            "SummonerTeleport": 360, "SummonerTeleportUpgrade": 300, "SummonerSmite": 0,
            "SummonerSnowball": 80, "ostatni": 300,
        },
    },
}

ARAM = ("ARAM", "KIWI")  # KIWI je ARAM Mayhem
ARAM_SPELL_HASTE = 70  # na Howling Abyss se spelly vrací rychleji
ROLE_ORDER = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"]


@dataclass
class Metric:
    label: str
    value: str
    target: str
    status: str  # "ok" | "bad" | "neutral"
    average: str = ""


@dataclass
class Stats:
    champion: str
    role: str
    mode: str
    time: float
    kills: int
    deaths: int
    assists: int
    cs: int
    vision: float
    early_deaths: int
    kp: float | None
    result: str | None  # "Win" | "Lose" | None
    death_list: list[dict] = field(default_factory=list)  # moje smrti: time, killer, assists
    enemies: list[dict] = field(default_factory=list)  # champion, dead, position, spells
    allies: list[dict] = field(default_factory=list)  # spoluhráči bez tebe, stejný tvar jako enemies
    gold: float = 0.0
    opponent: str | None = None  # soupeř na stejné pozici jako ty
    dead: bool = False
    raw: dict = field(default_factory=dict, repr=False)  # celá odpověď hry a v ní tvůj hráč, pro obrazovku Živě
    player: dict = field(default_factory=dict, repr=False)

    @property
    def minutes(self) -> float:
        return max(self.time / 60, 1e-9)

    @property
    def support(self) -> bool:
        return self.role == "UTILITY"

    @property
    def tracked(self) -> bool:
        """Režimy, pro které jsou cíle. Aréna a další dočasné režimy ne."""
        return self.mode in ("CLASSIC", "PRACTICETOOL") or self.aram

    @property
    def aram(self) -> bool:
        return self.mode in ARAM

    @property
    def kda(self) -> float:
        return (self.kills + self.assists) / max(1, self.deaths)


def load_config(path: Path) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path.exists():
        for key, value in json.loads(path.read_text(encoding="utf-8-sig")).items():
            if isinstance(value, dict) and isinstance(cfg.get(key), dict):
                for k, v in value.items():
                    if isinstance(v, dict) and isinstance(cfg[key].get(k), dict):
                        cfg[key][k].update(v)
                    else:
                        cfg[key][k] = v
            else:
                cfg[key] = value
    return cfg


def _settings() -> dict:
    """Co jde změnit z okna: cesta v configu → rozsah (od, do), výčet slov, nebo None pro ano/ne."""
    out = {"jazyk": jazyk.LANGUAGES, "overlay_po_startu": None, "otevrit_s_lolkem": None, "jiny_monitor": None, "panel_pres_hru": None, "maly_overlay": None, "nahravat_smrti": None, "casovac_spellu.zapnuto": None, "casovac_spellu.zvuk": None,
           "minimapa.vlevo": None, "minimapa.velikost": (0.1, 0.5), "velikost": (0.7, 2.0), "pruhlednost": (0.3, 1.0),
           "goldy.od": (300, 10000), "goldy.po_sekundach": (10, 600),
           "upozorneni.objektiv_zvuk": None, "upozorneni.objektiv_predem": (10, 180), "upozorneni.vision_zvuk": None, "upozorneni.vision_po_minutach": (1, 15)}
    limits = {"cs_za_minutu": (0, 15), "smrti_do_10_min": (0, 10), "smrti_celkem": (0, 30), "vision_za_minutu": (0, 10),
              "kda": (0, 20), "ucast_na_zabitich": (0, 100)}
    for group in ("cile", "cile_support", "cile_aram"):
        out.update({f"{group}.{k}": limits[k] for k in DEFAULT_CONFIG[group]})
    out.update({f"casovac_spellu.cooldowny.{k}": (0, 900) for k in DEFAULT_CONFIG["casovac_spellu"]["cooldowny"]})
    return out


SETTINGS = _settings()


def _find(cfg: dict, path: str):
    for key in path.split("."):
        cfg = cfg[key]
    return cfg


def settings(cfg: dict) -> dict:
    return {path: _find(cfg, path) for path in SETTINGS}


def save_settings(file: Path, changes: dict) -> bool:
    """Zapíše změny do configu. Když je některá hodnota mimo rozsah, nezapíše nic."""
    for path, value in changes.items():
        if path not in SETTINGS:
            return False
        limits = SETTINGS[path]
        if limits is None:
            ok = isinstance(value, bool)
        elif isinstance(limits[0], str):
            ok = value in limits
        else:
            whole = isinstance(_find(DEFAULT_CONFIG, path), int)
            ok = (isinstance(value, (int, float)) and not isinstance(value, bool) and limits[0] <= value <= limits[1]
                  and (not whole or value == int(value)))
        if not ok:
            return False
    cfg = load_config(file)
    for path, value in changes.items():
        *parents, last = path.split(".")
        node = cfg
        for key in parents:
            node = node[key]
        node[last] = int(value) if isinstance(_find(DEFAULT_CONFIG, path), int) and not isinstance(value, bool) else value
    tmp = file.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(file)
    return True


def _names(player: dict) -> set[str]:
    names = {player.get(k) for k in ("riotId", "riotIdGameName", "summonerName")}
    names = {n for n in names if n}
    return names | {n.split("#")[0] for n in names}


def _spells(player: dict) -> list[dict]:
    spells = player.get("summonerSpells") or {}
    return [{"key": s.get("rawDisplayName", ""), "name": s.get("displayName") or "?"}
            for s in (spells.get("summonerSpellOne"), spells.get("summonerSpellTwo")) if s]


def parse(data: dict) -> Stats | None:
    """Vrátí statistiky hráče, nebo None (načítání, replay, divácký režim)."""
    active = data.get("activePlayer") or {}
    players = data.get("allPlayers") or []
    game = data.get("gameData") or {}
    if "error" in active or not players or "gameTime" not in game:
        return None

    me = None
    for key in ("riotId", "summonerName"):  # celé Riot ID má přednost před jménem
        if active.get(key):
            me = me or next((p for p in players if p.get(key) == active[key]), None)
    if me is None:
        mine = _names(active)
        me = next((p for p in players if mine & _names(p)), None)
    if me is None:
        return None

    my_names = _names(me)
    events = (data.get("events") or {}).get("Events") or []
    champions = {n: p.get("championName", n) for p in players for n in _names(p)}
    death_list = [
        {"time": e.get("EventTime", 0), "killer": champions.get(e.get("KillerName"), "věž nebo minioni"),
         "assists": [champions.get(a, a) for a in e.get("Assisters") or []]}
        for e in events
        if e.get("EventName") == "ChampionKill" and e.get("VictimName") in my_names
    ]
    early_deaths = sum(d["time"] < EARLY for d in death_list)
    result = next((e.get("Result") for e in events if e.get("EventName") == "GameEnd"), None)

    enemies = [{"champion": p.get("championName", "?"), "dead": bool(p.get("isDead")),
                "position": p.get("position") or "", "spells": _spells(p)}
               for p in players if p.get("team") != me.get("team")]
    if all(e["position"] in ROLE_ORDER for e in enemies):  # stejné pořadí jako na tabulce ve hře
        enemies.sort(key=lambda e: ROLE_ORDER.index(e["position"]))

    s = me.get("scores") or {}
    kills, deaths, assists = (int(s.get(k, 0)) for k in ("kills", "deaths", "assists"))
    team_kills = sum(
        int((p.get("scores") or {}).get("kills", 0))
        for p in players if p.get("team") == me.get("team")
    )
    return Stats(
        champion=me.get("championName", "?"),
        role=me.get("position") or "",
        mode=game.get("gameMode", ""),
        time=float(game["gameTime"]),
        kills=kills, deaths=deaths, assists=assists,
        cs=int(s.get("creepScore", 0)),
        vision=float(s.get("wardScore", 0)),
        early_deaths=early_deaths,
        kp=min((kills + assists) / team_kills, 1.0) if team_kills else None,
        result=result,
        death_list=death_list,
        enemies=enemies,
        allies=[{"champion": p.get("championName", "?"), "id": "tym:" + p.get("championName", "?"), "spells": _spells(p),
                 "dead": bool(p.get("isDead"))}
                for p in players if p.get("team") == me.get("team") and p is not me],
        gold=float(active.get("currentGold") or 0),
        opponent=next((e["champion"] for e in enemies if me.get("position") in ROLE_ORDER and e["position"] == me["position"]), None),
        dead=bool(me.get("isDead")),
        raw=data, player=me,
    )


class SpellTimers:
    """Ruční časovače summoner spellů. Pozice 0 až 4 jsou soupeři, od 5 spoluhráči. Čas spouštíš ty zkratkou, appka nic nepozná sama."""

    def __init__(self, cooldowns: dict):
        self.cooldowns = cooldowns
        self.enemies: list[dict] = []
        self.allies: list[dict] = []
        self.ready: dict[tuple[str, str], float] = {}  # (šampion, spell) -> herní čas, kdy bude zpět
        self.back: dict[tuple[str, str], float] = {}  # právě doběhlé, chvíli se ukazují zeleně
        self.last_time = 0.0
        self.haste = 0

    def update(self, st: Stats):
        new_game = st.time < self.last_time - 5 or (
            {e["champion"] for e in st.enemies} != {e["champion"] for e in self.enemies})
        if new_game:
            self.ready.clear()
            self.back.clear()
        self.enemies, self.allies, self.last_time = st.enemies, st.allies, st.time
        self.haste = ARAM_SPELL_HASTE if st.aram else 0

    def cooldown(self, key: str) -> float:
        for name in sorted(self.cooldowns, key=len, reverse=True):
            if name != "ostatni" and name in key:
                return self.cooldowns[name]
        return self.cooldowns.get("ostatni", 0)

    def total(self, key: str) -> float:
        """Celý cooldown v téhle hře, v ARAMu kratší."""
        return self.cooldown(key) * 100 / (100 + self.haste)

    @staticmethod
    def ordered(enemy: dict) -> list[dict]:
        """Flash vždycky první, ať je na stejné zkratce u všech."""
        return sorted(enemy["spells"], key=lambda s: "Flash" not in s["key"])

    def press(self, slot: int, which: int, now: float) -> bool:
        """Spustí časovač. Druhý stisk běžící časovač zruší (překlep)."""
        group, n = (self.enemies, slot) if slot < 5 else (self.allies, slot - 5)
        if n >= len(group) or which >= len(self.ordered(group[n])):
            return False
        enemy = group[n]
        spell = self.ordered(enemy)[which]
        cd = self.total(spell["key"])
        if not cd:
            return False
        k = (self._id(enemy), spell["key"])
        if self.ready.get(k, 0) > now:
            del self.ready[k]
        else:
            self.ready[k] = now + cd
        return True

    @staticmethod
    def _id(player: dict) -> str:
        return player.get("id", player["champion"])  # stejný šampion může být v obou týmech

    def pop_expired(self, now: float) -> list[tuple[str, str]]:
        """Časovače, které právě doběhly. Každý vrátí jen jednou."""
        done = [k for k, t in self.ready.items() if t <= now]
        for k in done:
            del self.ready[k]
            self.back[k] = now
        return done

    def rows(self, now: float, team: bool = False) -> list[tuple[str, list[tuple[str, float | None, bool]]]]:
        """[(šampion, [(název spellu, zbývající sekundy nebo None, právě se vrátil)])]"""
        out = []
        for e in self.allies if team else self.enemies:
            spells = []
            for s in self.ordered(e):
                left = self.ready.get((self._id(e), s["key"]), 0) - now
                back = 0 <= now - self.back.get((self._id(e), s["key"]), -99) < 10
                spells.append((s["name"], left if left > 0 else None, back))
            out.append((e["champion"], spells))
        return out


class History:
    """Tvoje odehrané hry, uložené lokálně v jednom JSON souboru."""

    def __init__(self, path: Path | None, modes: tuple[str, ...] = ("CLASSIC",)):
        self.path, self.modes = path, modes
        self.games: list[dict] = []
        if path and path.exists():
            self.games = json.loads(path.read_text(encoding="utf-8"))

    def save(self, st: Stats, cs10: int | None, now: float | None = None) -> bool:
        if st.mode not in self.modes or st.time < MIN_SAVED_GAME:
            return False
        start = (now or time.time()) - st.time
        row = {
            "start": round(start), "champion": st.champion, "role": st.role,
            "time": round(st.time), "kills": st.kills, "deaths": st.deaths,
            "assists": st.assists, "cs": st.cs, "cs10": cs10,
            "vision": round(st.vision, 1), "early_deaths": st.early_deaths,
            "kp": st.kp, "result": st.result,
            "opponent": st.opponent, "enemies": [e["champion"] for e in st.enemies],
        }
        # Po reconnectu jde o stejnou hru: přepiš ji, nepřidávej druhou.
        if self.games:
            last = self.games[-1]
            if last["champion"] == st.champion and abs(last["start"] - start) < 300:
                if row["cs10"] is None:
                    row["cs10"] = last["cs10"]
                self.games.pop()
        self.games.append(row)
        if self.path:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.games, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        return True

    def averages(self, support: bool) -> dict | None:
        games = [g for g in self.games if (g["role"] == "UTILITY") == support][-AVG_GAMES:]
        if len(games) < 3:  # z jedné dvou her průměr nic neříká
            return None
        n = len(games)
        return {
            "cs": sum(g["cs"] / (g["time"] / 60) for g in games) / n,
            "vision": sum(g["vision"] / (g["time"] / 60) for g in games) / n,
            "deaths": sum(g["deaths"] for g in games) / n,
            "early_deaths": sum(g["early_deaths"] for g in games) / n,
        }


    def aram_averages(self) -> dict | None:
        games = self.games[-AVG_GAMES:]
        if len(games) < 3:
            return None
        shares = [g["kp"] for g in games if g["kp"] is not None]
        return {"kda": sum((g["kills"] + g["assists"]) / max(1, g["deaths"]) for g in games) / len(games),
                "kp": sum(shares) / len(shares) if shares else None,
                "deaths": sum(g["deaths"] for g in games) / len(games)}


class Tracker:
    """Pamatuje si, co API samo neumí říct zpětně: CS v 10. minutě, tempo farmení, neutracené goldy."""

    def __init__(self, history: History, practice: "Practice | None" = None, gold_from: float = 1500,
                 aram: History | None = None):
        self.aram = aram
        self.history, self.practice, self.gold_from = history, practice, gold_from
        self.reset()

    def reset(self):
        self.last: Stats | None = None
        self.cs10: int | None = None
        self.cs10_final = False
        self.crossed = False
        self.edges: list[tuple[float, int]] = []  # (herní čas, CS) ve chvíli, kdy se CS změnilo
        self.gold_since: float | None = None
        self.saved = False
        self.practice_ref = (self.practice.previous(), self.practice.best()) if self.practice else (None, None)

    def update(self, st: Stats):
        if self.last and (st.time < self.last.time - 5 or st.champion != self.last.champion):
            self.finish()
            self.reset()
        last = self.last
        if last is None or st.cs != last.cs:
            self.edges.append((st.time, st.cs))
            del self.edges[:-60]
        if last and last.time < EARLY <= st.time and st.time - last.time < 15:
            self.crossed, self.cs10 = True, st.cs
        if self.crossed and not self.cs10_final:
            self._refine_cs10(st)
        if st.gold >= self.gold_from:
            self.gold_since = st.time if self.gold_since is None else self.gold_since
        else:
            self.gold_since = None
        self.last = st
        if st.result:
            self.finish()

    def _refine_cs10(self, st: Stats):
        """Hra může CS hlásit po skocích, tak se hodnota v 10:00 dopočítá mezi dvěma změnami."""
        before = [e for e in self.edges if e[0] < EARLY]
        after = [e for e in self.edges if e[0] >= EARLY]
        if before and after:
            (t0, c0), (t1, c1) = before[-1], after[0]
            self.cs10 = round(c0 + (EARLY - t0) / (t1 - t0) * (c1 - c0))
            self.cs10_final = True
        elif st.time >= EARLY + 90:
            self.cs10_final = True
        if self.cs10_final and self.practice and st.mode == "PRACTICETOOL":
            self.practice.add(st.champion, self.cs10)

    def cs_recent(self) -> float | None:
        """CS za minutu za posledních 5 minut. Dřív než v 8. minutě by se skoro nelišilo od celku."""
        st = self.last
        if not st or st.time < 480:
            return None
        window = [e for e in self.edges if e[0] >= st.time - 300]
        if len(window) >= 2:
            (ta, ca), (tb, cb) = window[0], window[-1]
            gap = (tb - ta) / (len(window) - 1)
            end = tb if st.time - tb <= 1.5 * gap else st.time  # dlouho nic: tempo padá
            return (cb - ca) / ((end - ta) / 60)
        older = [e for e in self.edges if e[0] < st.time - 300]
        base = older[-1][1] if older else window[0][1] if window else st.cs
        return (st.cs - base) / 5

    def gold_alert(self, after: float) -> float | None:
        """Kolik goldů máš, pokud jich je hodně už aspoň `after` sekund."""
        st = self.last
        if st and st.aram:  # v ARAMu se nakupuje až po smrti, dřív by upozornění nemělo smysl
            return st.gold if st.dead and st.gold >= self.gold_from else None
        if st and self.gold_since is not None and st.time - self.gold_since >= after:
            return st.gold
        return None

    def finish(self):
        """Hra skončila, nebo zmizelo spojení. Volat opakovaně je v pořádku."""
        if self.last and not self.saved:
            self.saved = True
            if self.last.aram:
                if self.aram:
                    self.aram.save(self.last, None)
            else:
                self.history.save(self.last, self.cs10)

    def averages(self) -> dict | None:
        if self.last and self.last.aram:
            return self.aram.aram_averages() if self.aram else None
        return self.history.averages(bool(self.last and self.last.support))

    def resume(self):
        """Spojení se vrátilo uprostřed hry, na konci ji ulož znovu."""
        if self.last and not self.last.result:
            self.saved = False


def _write_json(path: Path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path | None, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (AttributeError, OSError, ValueError):
        return default


class Notes:
    """Tvoje poznámky k matchupům. Čte se vždy z disku, zapisovat může i stránka s přehledem."""

    def __init__(self, path: Path | None):
        self.path = path
        self.memory: dict[str, str] = {}

    def all(self) -> dict[str, str]:
        return _read_json(self.path, {}) if self.path else self.memory

    @staticmethod
    def _same(a: str, b: str) -> bool:
        """„lee sin“ i „LeeSin“ je Lee Sin."""
        def norm(s):
            return "".join(c for c in s.lower() if c.isalnum() or c == "|")
        return norm(a) == norm(b)

    def get(self, me: str, enemy: str) -> str:
        return next((v for k, v in self.all().items() if self._same(k, f"{me}|{enemy}")), "")

    def set(self, me: str, enemy: str, text: str):
        key = f"{me.strip()}|{enemy.strip()}"
        data = {k: v for k, v in self.all().items() if not self._same(k, key)}
        if text.strip():
            data[key] = text.strip()
        if self.path:
            _write_json(self.path, data)
        else:
            self.memory = data


class Practice:
    """Výsledky rozcvičky v Practice Tool: CS v 10. minutě."""

    def __init__(self, path: Path | None):
        self.path = path
        self.runs: list[dict] = _read_json(path, [])

    def add(self, champion: str, cs10: int, now: float | None = None):
        self.runs.append({"date": round(now or time.time()), "champion": champion, "cs10": cs10})
        if self.path:
            _write_json(self.path, self.runs)

    def previous(self) -> int | None:
        return self.runs[-1]["cs10"] if self.runs else None

    def best(self) -> int | None:
        return max((r["cs10"] for r in self.runs), default=None)


def aram_metrics(st: Stats, goals: dict, avg: dict | None) -> list[Metric]:
    warm = st.time >= 180

    def note(key, show):
        return t("průměr {0}", show(avg[key])) if avg and avg[key] is not None else ""

    out = [Metric("KDA", _num(st.kda) if warm else "–", t("cíl {0}", _num(goals["kda"])),
                  "neutral" if not warm else "ok" if round(st.kda, 1) >= goals["kda"] else "bad", note("kda", _num))]
    known = warm and st.kp is not None
    out.append(Metric(t("Účast na zabitích"), jazyk.percent(st.kp) if known else "–", t("cíl {0}", jazyk.percent(goals["ucast_na_zabitich"] / 100)),
                      "neutral" if not known else "ok" if round(st.kp * 100) >= goals["ucast_na_zabitich"] else "bad",
                      note("kp", jazyk.percent)))
    out.append(Metric(t("Smrti celkem"), str(st.deaths), f"max {goals['smrti_celkem']}",
                      "ok" if st.deaths <= goals["smrti_celkem"] else "bad", note("deaths", _num)))
    return out


def metrics(st: Stats, cfg: dict, avg: dict | None, cs_recent: float | None = None) -> list[Metric]:
    if st.aram:
        return aram_metrics(st, cfg["cile_aram"], avg)
    goals = cfg["cile_support"] if st.support else cfg["cile"]
    warm = st.time >= 180  # první minuty by poměry jen skákaly
    out: list[Metric] = []

    def rate(label, value, goal, key):
        per_min = value / st.minutes
        status = "neutral" if not warm else "ok" if round(per_min, 1) >= goal else "bad"
        notes = [f"5 min {_num(cs_recent)}"] if key == "cs" and cs_recent is not None else []
        notes += [t("průměr {0}", _num(avg[key]))] if avg else []
        out.append(Metric(label, _num(per_min) if warm else "–", t("cíl {0}", _num(goal)), status, " · ".join(notes)))

    def limit(label, value, goal, key):
        out.append(Metric(label, str(value), f"max {goal}", "ok" if value <= goal else "bad",
                          t("průměr {0}", _num(avg[key])) if avg else ""))

    if "cs_za_minutu" in goals:
        rate(t("CS za minutu"), st.cs, goals["cs_za_minutu"], "cs")
    limit(t("Smrti do 10. min"), st.early_deaths, goals["smrti_do_10_min"], "early_deaths")
    limit(t("Smrti celkem"), st.deaths, goals["smrti_celkem"], "deaths")
    rate(t("Vision za minutu"), st.vision, goals["vision_za_minutu"], "vision")
    return out
