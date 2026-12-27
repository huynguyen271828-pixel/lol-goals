"""Data pro velkou obrazovku Živě. Bere jen to, co hra sama ukazuje na tabulce, a tvoje vlastní čísla."""
from __future__ import annotations

import re

import core
import navrh
import objektivy

MODES = {"CLASSIC": "Summoner's Rift", "PRACTICETOOL": "Practice Tool", "ARAM": "ARAM", "KIWI": "ARAM Mayhem"}
DRAKES = {"Air": "cloud", "Earth": "mountain", "Fire": "infernal", "Water": "ocean", "Hextech": "hextech", "Chemtech": "chemtech", "Elder": "elder"}
OBJECTIVES = {"DragonKill": "dragons", "BaronKill": "barons", "HeraldKill": "heralds", "HordeKill": "grubs"}
FEED = 40


def _owner(structure: str) -> str | None:
    """Komu věž nebo inhibitor patří, podle interního názvu (Turret_T1_…, Barracks_TOrder_…)."""
    m = re.search(r"_T(1|2|Order|Chaos)(?=_|\d|$)", structure or "")
    return {"1": "ORDER", "Order": "ORDER", "2": "CHAOS", "Chaos": "CHAOS"}[m[1]] if m else None


def _icon(raw: str) -> str | None:
    m = re.search(r"SummonerSpell_(Summoner\w+?)_DisplayName", raw or "")
    return m[1] if m else "SummonerFlash" if "Flash" in (raw or "") else None  # Flash z augmentu


def unseen(st: core.Stats, p: dict) -> bool:
    """Soupeř, kterého ještě nikdo z týmu neviděl. Hra o něm do té doby hlásí level 1 a žádné itemy."""
    return (p.get("team") != st.player.get("team") and not p.get("items") and p.get("level", 0) <= 1
            and not any((p.get("scores") or {}).get(k) for k in ("kills", "deaths", "assists", "creepScore")))


def item_gold(st: core.Stats, prices) -> int | None:
    """O kolik goldů v itemech má tvůj tým víc než soupeři. None, dokud nejsou vidět všichni."""
    if not prices or not prices.table or any(unseen(st, p) for p in st.raw["allPlayers"]):
        return None
    return sum((1 if p.get("team") == st.player.get("team") else -1) * prices.of(i)
               for p in st.raw["allPlayers"] for i in p.get("items") or [])


class GoldLog:
    """Vývoj rozdílu v goldech. Hra ho zpětně neřekne, tak se sbírá během ní."""

    def __init__(self):
        self.points: list[list[float]] = []

    def add(self, time: float, lead: int | None):
        if self.points and time < self.points[-1][0] - 5:  # nová hra
            self.points = []
        if lead is not None and (not self.points or lead != self.points[-1][1]):
            self.points.append([round(time, 1), lead])


def _compare(teams: dict[bool, list[dict]], aram: bool):
    """Rozdíl v goldech: na Riftu proti soupeři na stejné pozici, v ARAMu proti tobě."""
    everyone = teams[True] + teams[False]
    me = next(p for p in everyone if p["me"])
    for side in (True, False):
        for p in teams[side]:
            if aram:
                rival = None if p["me"] else me
            else:
                rival = next((e for e in teams[not side] if p["position"] in core.ROLE_ORDER
                              and e["position"] == p["position"]), None)
            if rival and p["gold"] is not None and rival["gold"] is not None:
                p["versus"] = {"champion": rival["champion"], "gold": p["gold"] - rival["gold"]}


def _duels(teams: dict[bool, list[dict]], aram: bool) -> dict | None:
    """Dvojice protějšků s rozdílem v goldech. Bez pozic (ARAM) stojí nejbohatší proti nejbohatšímu."""
    ours, theirs = teams[True], teams[False]
    if any(p["gold"] is None for p in ours + theirs):
        return None
    pairs = []
    if not aram:
        pairs = [(p, e) for p in ours for e in theirs if p["position"] in core.ROLE_ORDER and p["position"] == e["position"]]
    by_role = bool(pairs)
    if not by_role:
        rich = lambda team: sorted(team, key=lambda p: -p["gold"])
        pairs = list(zip(rich(ours), rich(theirs)))
    short = lambda p: {k: p[k] for k in ("champion", "key", "gold", "me")}
    return {"by_role": by_role, "pairs": [{"ours": short(p), "theirs": short(e), "diff": p["gold"] - e["gold"]} for p, e in pairs]}


def build(st: core.Stats, metrics: list[core.Metric], *, timers=None, team_timers=None, cooldown=None, notes=None, gold_alert=None,
          lines=(), recording="", prices=None, gold_log=(), item_build=None, wards=None) -> dict:
    """timers a team_timers: řádky z SpellTimers.rows ve stejném pořadí jako st.enemies a st.allies. notes: funkce (já, soupeř) → text.
    item_build: nejčastější build z buildy.Builds.of. wards: z objektivy.Reminders.wards. cooldown: funkce (klíč spellu) → celý cooldown v sekundách."""
    data, me = st.raw, st.player
    players = data["allPlayers"]
    owner = {n: p for p in players for n in core._names(p)}
    mine = me.get("team")
    events = (data.get("events") or {}).get("Events") or []

    def champ(name):
        return owner[name].get("championName", "?") if name in owner else None

    sides = {True: {"kills": 0, "towers": 0, "inhibs": 0, "dragons": 0, "barons": 0, "heralds": 0, "grubs": 0},
             False: {"kills": 0, "towers": 0, "inhibs": 0, "dragons": 0, "barons": 0, "heralds": 0, "grubs": 0}}
    for side in sides.values():
        side["drakes"] = []
    lead, diff, feed, killed_me, killed_by_me = 0, [[0, 0]], [], {}, {}
    for e in events:
        kind, t = e.get("EventName"), round(e.get("EventTime", 0), 1)
        killer = owner.get(e.get("KillerName"))
        good = killer is not None and killer.get("team") == mine
        row = None
        if kind == "ChampionKill":
            victim = owner.get(e.get("VictimName"))
            if victim is None:
                continue
            ours = victim.get("team") != mine
            if killer is not None:
                lead += 1 if ours else -1
                diff.append([t, lead])
            if victim is me and killer is not None:
                killed_me[id(killer)] = killed_me.get(id(killer), 0) + 1
            if killer is me:
                killed_by_me[id(victim)] = killed_by_me.get(id(victim), 0) + 1
            row = {"kind": "kill", "who": champ(e.get("KillerName")) or "věž nebo minioni",
                   "whom": victim.get("championName", "?"), "good": ours,
                   "me": me in (killer, victim) or bool(core._names(me) & set(e.get("Assisters") or []))}
        elif kind in ("TurretKilled", "InhibKilled"):
            team = _owner(e.get(kind, ""))
            if team is None:
                continue
            ours = team != mine
            sides[ours]["towers" if kind == "TurretKilled" else "inhibs"] += 1
            row = {"kind": "tower" if kind == "TurretKilled" else "inhib", "good": ours}
        elif kind in OBJECTIVES and killer is not None:
            sides[good][OBJECTIVES[kind]] += 1
            row = {"kind": OBJECTIVES[kind], "good": good}
            if kind == "DragonKill":
                row["drake"] = DRAKES.get(e.get("DragonType"), "")
                sides[good]["drakes"].append(row["drake"])
        elif kind == "Ace":
            row = {"kind": "ace", "good": e.get("AcingTeam") == mine}
        elif kind == "Multikill" and killer is not None and int(e.get("KillStreak", 0)) >= 3:
            row = {"kind": "multi", "who": champ(e.get("KillerName")), "n": int(e["KillStreak"]), "good": good}
        if row:
            feed.append({"t": t, **row})

    clocks_of = {(ours, e["champion"]): r[1] for ours, group, rows in ((False, st.enemies, timers), (True, st.allies, team_timers))
                 for e, r in zip(group, rows or [])}
    slots = {(ours, e["champion"]): n + first for ours, group, first in ((False, st.enemies, 0), (True, st.allies, 5))
             for n, e in enumerate(group)}
    order = [e["champion"] for e in st.enemies]
    teams = {True: [], False: []}
    for p in players:
        s, ours, name = p.get("scores") or {}, p.get("team") == mine, p.get("championName", "?")
        clocks = None if p is me else clocks_of.get((ours, name))
        spells = []
        for i, spell in enumerate(core.SpellTimers.ordered({"spells": core._spells(p)})):
            left, back = clocks[i][1:] if clocks and i < len(clocks) else (None, False)
            spells.append({"name": spell["name"], "icon": _icon(spell["key"]), "left": None if left is None else round(left),
                           "back": back, "total": round(cooldown(spell["key"])) if cooldown and left is not None else None})
        sides[ours]["kills"] += int(s.get("kills", 0))
        teams[ours].append({
            "champion": name, "slot": None if p is me else slots.get((ours, name)), "key": (p.get("rawChampionName") or "").rsplit("_", 1)[-1], "me": p is me,
            "level": p.get("level", 0), "kda": [int(s.get(k, 0)) for k in ("kills", "deaths", "assists")],
            "cs": int(s.get("creepScore", 0)), "vision": round(float(s.get("wardScore", 0))),
            "dead": bool(p.get("isDead")), "respawn": round(float(p.get("respawnTimer") or 0)),
            "items": [{"id": i["itemID"], "name": i.get("displayName", "?"), "count": i.get("count", 1)}
                      for i in sorted(p.get("items") or [], key=lambda i: i.get("slot", 0))],
            "gold": sum(prices.of(i) for i in p.get("items") or []) if prices and prices.table and not unseen(st, p) else None,
            "unseen": unseen(st, p), "versus": None, "position": p.get("position") or "",
            "spells": spells, "killed_me": killed_me.get(id(p), 0), "by_me": killed_by_me.get(id(p), 0),
            "note": notes(st.champion, name) if notes and not ours else ""})
    teams[False].sort(key=lambda p: order.index(p["champion"]) if p["champion"] in order else 9)
    if all(p["position"] in core.ROLE_ORDER for p in teams[True]):
        teams[True].sort(key=lambda p: core.ROLE_ORDER.index(p["position"]))
    _compare(teams, st.aram)
    for ours, team in teams.items():
        sides[ours]["alive"] = sum(not p["dead"] for p in team)
        sides[ours]["gold"] = sum(p["gold"] for p in team) if team and all(p["gold"] is not None for p in team) else None
        for p in team:
            p["kp"] = round(100 * (p["kda"][0] + p["kda"][2]) / sides[ours]["kills"]) if sides[ours]["kills"] else None
    diff.append([round(st.time, 1), lead])
    gold = [[0, 0], *gold_log]
    gold.append([round(st.time, 1), gold[-1][1]])
    return {
        "mode": MODES.get(st.mode, st.mode), "aram": st.aram, "time": round(st.time), "result": st.result,
        "champion": st.champion, "kda": [st.kills, st.deaths, st.assists], "gold": round(st.gold),
        "gold_alert": gold_alert is not None and not st.result, "recording": recording, "lines": list(lines),
        "metrics": [vars(m) for m in metrics], "ours": {**sides[True], "players": teams[True]},
        "theirs": {**sides[False], "players": teams[False]}, "diff": diff, "gold_diff": gold if gold_log else [],
        "build": navrh.plan(item_build, me.get("items") or [], prices.items if prices else {}) if (item_build or {}).get("state") == "ready" else item_build, "objectives": objektivy.clocks(st), "wards": wards, "duels": _duels(teams, st.aram), "clickable": timers is not None, "feed": feed[-FEED:],
        "deaths": [{**d, "time": round(d["time"], 1)} for d in st.death_list],
    }
