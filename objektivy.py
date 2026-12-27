"""Kdy se objeví další drak a co přijde do jámy barona, a připomenutí wardů.

Bere jen události, které hra ukázala všem, a tvoje vlastní vision score. Časy platí pro Summoner's Rift, sezóna 2026.
"""
from __future__ import annotations

import core

DRAKE, DRAKE_AGAIN, ELDER_AGAIN = 300, 300, 360
GRUBS, GRUBS_GONE, GRUBS_COUNT = 480, 885, 3
HERALD, HERALD_GONE = 900, 1185
BARON, BARON_AGAIN = 1200, 360
SOUL = 4
CONTROL_WARD = 2055
WARDS_FROM = 90  # dřív se warduje málokdy, čas bez wardů se počítá až odtud


def _dragon(kills: list[dict], ours) -> dict | None:
    at, score, elder = DRAKE, {True: 0, False: 0}, False
    for e in kills:
        t = e["EventTime"]
        if t < at - 3:  # padl dřív, než měl vůbec být na mapě: časy se po patchi změnily
            return None
        side = ours(e)
        if e.get("DragonType") != "Elder" and side is not None:
            score[side] += 1
        elder = elder or e.get("DragonType") == "Elder" or max(score.values()) >= SOUL
        at = t + (ELDER_AGAIN if elder else DRAKE_AGAIN)
    soul = [] if elder else [side for side in (True, False) if score[side] == SOUL - 1]
    return {"kind": "elder" if elder else "drake", "at": at, "soul": soul}


def _pit(now: float, grubs: list[dict], heralds: list[dict], barons: list[dict]) -> dict | None:
    if any(e["EventTime"] < start - 3 for group, start in ((grubs, GRUBS), (heralds, HERALD), (barons, BARON)) for e in group):
        return None
    if now < GRUBS_GONE and len(grubs) < GRUBS_COUNT:
        return {"kind": "grubs", "at": GRUBS}
    if now < HERALD_GONE and not heralds:
        return {"kind": "herald", "at": HERALD}
    at = BARON
    for e in barons:
        if e["EventTime"] < at - 3:
            return None
        at = e["EventTime"] + BARON_AGAIN
    return {"kind": "baron", "at": at}


def clocks(st: core.Stats) -> list[dict]:
    """Co se objeví příště a za kolik sekund, 0 = už je na mapě. Mimo Summoner's Rift nic."""
    if st.mode != "CLASSIC" or st.result:
        return []
    events = sorted((e for e in (st.raw.get("events") or {}).get("Events") or [] if "EventTime" in e), key=lambda e: e["EventTime"])
    team = {n: p.get("team") for p in st.raw["allPlayers"] for n in core._names(p)}
    ours = lambda e: team[e["KillerName"]] == st.player.get("team") if e.get("KillerName") in team else None
    of = lambda kind: [e for e in events if e.get("EventName") == kind]
    found = (_dragon(of("DragonKill"), ours), _pit(st.time, of("HordeKill"), of("HeraldKill"), of("BaronKill")))
    return [{**c, "left": max(0, round(c["at"] - st.time))} for c in found if c]


class Reminders:
    """Co má pípnout. Každý objektiv jednou, wardy jednou za dobu, kdy vision neroste."""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.reset()

    def reset(self):
        self.time, self.score, self.since = 0.0, None, None
        self.told: set = set()
        self.told_wards = False

    def update(self, st: core.Stats) -> list[str]:
        """Volat s každou odpovědí hry. Vrací, na co teď upozornit: "objektiv", "wardy"."""
        if st.time < self.time - 5:  # nová hra
            self.reset()
        self.time, out = st.time, []
        for c in clocks(st):
            key = (c["kind"], round(c["at"]))
            if 0 < c["left"] <= self.cfg["objektiv_predem"] and key not in self.told:
                self.told.add(key)
                out.append("objektiv")
        if self.score is None or st.vision > self.score + 0.05:
            self.score, self.since, self.told_wards = st.vision, max(st.time, WARDS_FROM), False
        wards = self.wards(st)
        if wards and wards["alert"] and not st.dead and not self.told_wards:
            self.told_wards = True
            out.append("wardy")
        return out

    def wards(self, st: core.Stats) -> dict | None:
        if st.mode != "CLASSIC" or st.result or self.since is None:
            return None
        quiet = max(0, st.time - self.since)
        return {"minutes": int(quiet // 60), "alert": quiet >= 60 * self.cfg["vision_po_minutach"],
                "control": any(i.get("itemID") == CONTROL_WARD for i in st.player.get("items") or [])}
