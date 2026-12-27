"""Jak pokračovat v buildu podle toho, co už máš postavené.

Bere nejčastější itemy z buildy.py a tvoje vlastní itemy, nic jiného ze zápasu. Vyřadí, co už máš nebo co k tomu nejde koupit,
dopředu dá rozestavěný item a spočítá, kolik na každý chybí. Vždycky nabízí víc možností.
"""
from __future__ import annotations

from collections import Counter

import buildy

FINISHED = 1500  # levnější věci (Doran's, komponenty) nejsou hotový item
STARTED = 600    # za tolik goldů součástek už se item bere jako rozestavěný
SLOTS, NEXT, OTHERS = 5, 3, 5  # pět itemů a boty
SAME_STYLE = 2   # od kolika itemů stejného druhu se podle nich řadí zbytek
# Z každé skupiny jde mít jen jeden (skupiny itemů z herních dat, patch 16.24)
EXCLUSIVE = [{3033, 3036, 3071, 3302, 6694}, {3135, 3137, 3302, 8010}, {3074, 3748, 6631, 6698}, {2525, 3003, 3053, 3156, 6673},
             {2510, 3078, 3100, 3508, 6662}, {3003, 3004, 3119}, {3102, 3814}, {3068, 6664}]
_STACKED = {stacked: bought for stacked, (bought, _) in buildy.BOUGHT_AS.items()}


def base_id(n: int) -> int:
    """Itemy z dočasných režimů mívají před číslem předponu (223031 → 3031), nastackované se jmenují jinak než v obchodě."""
    n = n % 10000 if n > 99999 else n
    return _STACKED.get(n, n)


class Shop:
    def __init__(self, items: dict[str, dict]):
        self.items = items

    def get(self, n: int) -> dict:
        return self.items.get(str(n)) or {}

    def boots(self, n: int) -> bool:
        x = self.get(n)
        return "Boots" in x.get("druh", []) or any(self.boots(int(p)) for p in x.get("z", []))

    def finished(self, n: int) -> bool:
        x = self.get(n)
        return x.get("cena", 0) >= FINISHED and not x["dal"] and not self.boots(n)

    def style(self, n: int) -> str | None:
        tags = set(self.get(n).get("druh", []))
        if {"Damage", "SpellDamage"} <= tags:
            return None  # hodí se k obojímu
        return "ad" if "Damage" in tags else "ap" if "SpellDamage" in tags else "tank" if tags & {"Armor", "SpellBlock", "Health"} else None

    def left(self, n: int, have: Counter) -> int | None:
        """Kolik zbývá doplatit. Součástky, které se použijí, z have ubydou."""
        if have[n] > 0:
            have[n] -= 1
            return 0
        x = self.get(n)
        if not x:
            return None
        parts = [int(p) for p in x["z"]]
        return x["cena"] - sum(self.get(p).get("cena", 0) for p in parts) + sum(self.left(p, have) or 0 for p in parts)


def clash(a: int, b: int) -> bool:
    return any(a in group and b in group for group in EXCLUSIVE)


def plan(build: dict, mine: list[dict], items: dict[str, dict]) -> dict:
    """mine: tvoje itemy z Live Client Data API. items: recepty z ceny.Prices.items."""
    shop, have = Shop(items), Counter()
    for i in mine:
        have[base_id(int(i["itemID"]))] += int(i.get("count", 1))
    common = buildy._distinct(build["core"] + build["later"], [i["id"] for i in build["boots"]])
    known = {i["id"] for i in common}
    done = [n for n in have if shop.finished(n) or not items and n in known]
    boots = any(shop.boots(n) and shop.get(n)["cena"] > 300 for n in have) or any(have[i["id"]] for i in build["boots"])

    styles = Counter(filter(None, map(shop.style, done)))
    style = next((s for s, n in styles.items() if n >= SAME_STYLE and n * 2 > styles.total()), None)
    fits = lambda i: not style or shop.style(i["id"]) in (None, style)
    rest = [i for i in common if i["id"] not in done and not any(clash(i["id"], n) for n in done)]
    rest.sort(key=lambda i: not fits(i))

    parts = Counter({n: k for n, k in have.items() if n not in done})

    def priced(i: dict, parts: Counter) -> dict:
        total, left = shop.get(i["id"]).get("cena"), shop.left(i["id"], parts)
        return {"id": i["id"], "name": i["name"], "gold": total, "left": left}
    spent = lambda i: (lambda p: (p["gold"] or 0) - (p["left"] or 0))(priced(i, parts.copy()))
    started = max(rest, key=spent, default=None)  # při shodě vyhrává častější item
    if started and spent(started) >= STARTED:
        rest.remove(started)
        rest.insert(0, started)

    following, room = [], min(NEXT, max(0, SLOTS - len(done)))
    for i in rest:
        if len(following) < room and not any(clash(i["id"], n["id"]) for n in following):
            following.append(i)
    others = [i for i in rest if i not in following][:OTHERS]
    after = parts.copy()
    names = {i["id"]: i["name"] for i in common}
    return {**{k: v for k, v in build.items() if k not in ("core", "later", "ordered")},
            "start": [] if done else [priced(i, Counter()) for i in build["start"]],
            "boots": [] if boots else [priced(i, parts.copy()) for i in build["boots"]],
            "have": [{"id": n, "name": names.get(n) or shop.get(n).get("jmeno", "?"), "usual": n in known} for n in done],
            "next": [priced(i, after) for i in following], "others": [priced(i, parts.copy()) for i in others],
            "full": len(done) >= SLOTS, "off_style": bool(style and rest and not any(map(fits, rest)))}
