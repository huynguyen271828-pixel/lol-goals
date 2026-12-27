"""Shrnutí jedné hry: co se povedlo, co stálo nejvíc a jedna věc na příště. Čisté funkce, bez sítě a bez souborů."""
from __future__ import annotations

import jazyk
import summary
from jazyk import t

FLASH = "Nepoužitý Flash"
# důvod smrti → (nadpis, věta). {killer} je soupeř, který tě v téhle hře zabíjel nejčastěji.
TIPS = {
    FLASH: ("Použij Flash dřív", "Když na tebe jde víc lidí, uteč Flashem hned na začátku, ne až s posledním kouskem života."),
    "Přesila": ("Spočítej si lidi před fightem", "Když je vás naživu míň než soupeřů, couvni a počkej na tým."),
    "Hned po návratu": ("Po oživení počkej na tým", "Nechoď do fightu sám hned po návratu, přijď s ostatními."),
    "Stejný soupeř": ("Hlídej si, kde je {killer}", "Než půjdeš dopředu, najdi ho na obrazovce a drž se mimo jeho dosah."),
    "Bez wardu": ("Couvni, když nevidíš soupeře", "Když ti na mapě chybí tři a víc, stáhni se k věži nebo polož ward."),
    "Gank": ("Hlídej si jejich junglera", "Když nevíš, kde je, drž vlnu blíž u svojí věže."),
    "Špatný trade": ("Vybírej si souboje", "Jeden na jednoho jdi, jen když máš víc života nebo volné spelly."),
    "Chycený sám": ("Drž se u týmu", "Když nikdo není poblíž, nechoď dál, než kam vidíš."),
    "Dive pod věž": ("Pod věž jen s minionama", "Než půjdeš pod věž, podívej se, na koho střílí a kdo jde s tebou."),
    "Fight o objektiv": ("Na objektiv přijď dřív", "Buď tam s týmem ještě před soupeřem, ať nejdeš do připraveného fightu."),
    "Goldy v kapse": ("Nakupuj dřív", "Když máš na velký item, vrať se na základnu ještě před dalším fightem."),
}
GOAL_TIPS = {
    "deaths": ("Umírej míň", "Když je fight prohraný, odejdi z něj dřív."),
    "early_deaths": ("Začátek hraj opatrněji", "V prvních deseti minutách radši oželej pár minionů než život."),
    "cs": ("Víc farmi", "Mezi fighty dochytej nejbližší vlnu, než půjdeš dál."),
    "vision": ("Pokládej víc wardů", "Ward polož pokaždé, když ho máš k dispozici."),
    "kda": ("Míň riskuj", "Zůstaň naživu a pomáhej z bezpečné vzdálenosti."),
    "kp": ("Buď u víc fightů", "Když se tým začne bít, jdi k němu."),
}


def why(d: dict) -> str | None:
    """Důvod, který jsi označil, jinak odhad."""
    return d.get("tag") or d.get("guess")


def top(deaths: list[dict], key=why) -> tuple[str, int] | None:
    """Nejčastější hodnota. Při shodě ta, která se ve hře objevila dřív."""
    values = [v for v in map(key, deaths) if v]
    best = max(dict.fromkeys(values), key=values.count, default=None)
    return (best, values.count(best)) if best else None


def show(key: str, value: float) -> str:
    if key == "kp":
        return jazyk.percent(int(value + .5) / 100)
    return str(round(value)) if key in ("deaths", "early_deaths") and value == round(value) else jazyk.dec(value)


def compare(row: dict, earlier: list[dict]) -> list[dict]:
    """Čísla hry vedle cíle a průměru předchozích her stejného režimu."""
    out = []
    for key, label, _, higher in summary.METRICS_ARAM if row["aram"] else summary.METRICS:
        if key not in row["met"]:
            continue
        value, past = row["values"][key], [r["values"][key] for r in earlier[-10:] if key in r["values"]]
        mean = sum(past) / len(past) if past else None
        same = mean is None or show(key, mean) == show(key, value)
        out.append({"key": key, "label": t(label), "value": value, "text": show(key, value), "met": row["met"][key],
                    "goal": t("aspoň {0}" if higher else "nejvýš {0}", show(key, row["goals"][key])),
                    "average": None if mean is None else show(key, mean), "games": len(past),
                    "better": None if same else (value > mean) == higher,
                    "best": len(past) >= 3 and (value > max(past) if higher else value < min(past))})
    return out


def good(row: dict, numbers: list[dict]) -> list[list[str]]:
    """Nejvýš tři věci, které vyšly, jako [nadpis, podrobnost]."""
    out = []
    for n in sorted(numbers, key=lambda n: not n["best"]):
        if n["best"]:
            out.append([f"{n['label']}: {n['text']}", t("Tvoje nejlepší číslo za posledních {0} her", n["games"] + 1)])
        elif n["met"]:
            out.append([f"{n['label']}: {n['text']}", t("Cíl {0}", n["goal"])])
    dmg = row["damage"]
    if dmg and dmg["rank"] <= 2:
        out.insert(1, [t("Nejvíc damage v týmu" if dmg["rank"] == 1 else "Druhý nejvyšší damage v týmu"), t("{0} % damage celého týmu", dmg["share"])])
    return out[:3]


def build(row: dict, earlier: list[dict], deaths: list[dict], past_tops: list[str | None] = ()) -> dict:
    """`deaths`: time, killer, tag, guess, flash. `past_tops`: nejčastější důvody z předchozích her stejného režimu, od nejnovější."""
    numbers = compare(row, earlier)
    reason, killer = top(deaths), top(deaths, lambda d: d["killer"])
    missed = [n for n in numbers if not n["met"]]
    cost = None
    if reason:
        cost = {"tag": reason[0], "count": reason[1], "of": len(deaths), "times": [d["time"] for d in deaths if why(d) == reason[0]],
                "sure": all(d.get("tag") for d in deaths if why(d) == reason[0]),
                "again": next((i for i, tag in enumerate(past_tops) if tag != reason[0]), len(past_tops))}
    tip = TIPS.get(reason[0]) if reason and reason[1] > 1 else None
    tip = tip or (GOAL_TIPS[missed[0]["key"]] if missed else None) or (TIPS.get(reason[0]) if reason else None)
    tip = tip or ("Hraj dál stejně", "Všechny cíle jsi splnil. Můžeš si je v Nastavení zpřísnit.")
    return {"numbers": numbers, "good": good(row, numbers), "cost": cost, "missed": [[n["label"], n["text"], n["goal"]] for n in missed],
            "tip": [t(text).format(killer=t(killer[0]) if killer else "") for text in tip],
            "killer": list(killer) if killer and killer[1] > 1 else None, "flash": sum(bool(d.get("flash")) for d in deaths)}
