"""Čísla pro stránku s přehledem. Čisté funkce, bez sítě a bez souborů."""
from __future__ import annotations

from jazyk import t

# klíč, popisek, klíč cíle v configu, je víc lepší?
METRICS = [
    ("cs", "CS za minutu", "cs_za_minutu", True),
    ("early_deaths", "Smrti do 10. minuty", "smrti_do_10_min", False),
    ("deaths", "Smrti celkem", "smrti_celkem", False),
    ("vision", "Vision za minutu", "vision_za_minutu", True),
]
METRICS_ARAM = [
    ("kda", "KDA", "kda", True),
    ("kp", "Účast na zabitích", "ucast_na_zabitich", True),
    ("deaths", "Smrti celkem", "smrti_celkem", False),
]


def damage_row(players: list[dict] | None, minutes: float) -> dict | None:
    me = next((p for p in players or [] if p["me"]), None)
    if not me:
        return None
    mine = sorted((p for p in players if p["team"] == me["team"]), key=lambda p: -p["dealt"])
    theirs = sorted((p for p in players if p["team"] != me["team"]), key=lambda p: -p["dealt"])
    return {"dealt": me["dealt"], "taken": me["taken"], "per_min": round(me["dealt"] / minutes), "rank": mine.index(me) + 1,
            "share": round(100 * me["dealt"] / max(1, sum(p["dealt"] for p in mine))), "teams": [mine, theirs]}


def game_row(g: dict, cfg: dict, aram: bool = False) -> dict:
    minutes = g["time"] / 60
    if aram:
        goals, metrics = cfg["cile_aram"], METRICS_ARAM
        values = {"kda": (g["kills"] + g["assists"]) / max(1, g["deaths"]), "deaths": g["deaths"]}
        if g.get("kp") is not None:
            values["kp"] = 100 * g["kp"]
    else:
        goals, metrics = cfg["cile_support"] if g["role"] == "UTILITY" else cfg["cile"], METRICS
        values = {"cs": g["cs"] / minutes, "early_deaths": g["early_deaths"], "deaths": g["deaths"],
                  "vision": g["vision"] / minutes}
    met = {}
    for key, _, goal, higher in metrics:
        if goal in goals and key in values:
            met[key] = round(values[key], 1) >= goals[goal] if higher else values[key] <= goals[goal]
    return {"start": g["start"], "champion": g["champion"], "role": g["role"], "result": g.get("result"), "aram": aram,
            "minutes": round(minutes, 1), "kda": [g["kills"], g["deaths"], g["assists"]],
            "values": {k: round(v, 2) for k, v in values.items()}, "met": met,
            "goals": {key: goals[goal] for key, _, goal, _ in metrics if goal in goals}, "cs10": g.get("cs10"),
            "opponent": g.get("opponent"), "enemies": g.get("enemies") or [], "damage": damage_row(g.get("damage"), minutes)}


def _mean(xs):
    xs = list(xs)
    return round(sum(xs) / len(xs), 2) if xs else None


def _block(rows: list[dict], metrics) -> dict:
    known = [r for r in rows if r["result"]]
    return {"games": len(rows), "wins": sum(r["result"] == "Win" for r in known), "decided": len(known),
            "avg": {key: _mean(r["values"][key] for r in rows if key in r["met"]) for key, *_ in metrics}}


def mode(games: list[dict], cfg: dict, aram: bool) -> dict:
    """Souhrn her jednoho režimu. ARAM má jiné cíle než Summoner's Rift."""
    metrics = METRICS_ARAM if aram else METRICS
    rows = [game_row(g, cfg, aram) for g in games if g.get("time", 0) > 0]
    recent = rows[-10:]

    focus = None
    for key, *_ in metrics:
        scored = [r for r in recent if key in r["met"]]
        if len(scored) < 3:
            continue
        hit = sum(r["met"][key] for r in scored)
        if hit < len(scored) and (focus is None or hit / len(scored) < focus["hit"] / focus["of"]):
            focus = {"key": key, "hit": hit, "of": len(scored)}

    champions = []
    for name in sorted({r["champion"] for r in rows}):
        mine = [r for r in rows if r["champion"] == name]
        checks = [v for r in mine for v in r["met"].values()]
        champions.append({"champion": name, **_block(mine, metrics),
                          "goals": round(sum(checks) / len(checks), 2) if checks else None})
    champions.sort(key=lambda c: -c["games"])
    return {"games": rows, "focus": focus, "champions": champions, "recent": _block(recent, metrics),
            "metrics": [{"key": key, "label": t(label), "higher": higher} for key, label, _, higher in metrics]}


def summary(games: list[dict], aram: list[dict], deaths: list[dict], cfg: dict) -> dict:
    return {"rift": mode(games, cfg, False), "aram": mode(aram, cfg, True), "deaths": deaths}
