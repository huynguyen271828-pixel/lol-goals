"""Navrhuje důvod smrti z toho, co appka uložila. Čisté funkce, bez sítě a bez souborů.

Je to odhad: pozná, kolik vás bylo a kdo tě zabil, ale ne, jestli byl dobrý nápad tam vůbec jít. Potvrzuješ ho ty.
"""
from __future__ import annotations

import core
import spells
from jazyk import t

TOWER = "věž nebo minioni"
LANE_END = 14 * 60
SOON, SOON_GAP = 25, 60  # sekundy od návratu do hry, u starších záznamů od předchozí smrti
FLASH = "SummonerFlash"
RIFT = ["Gank", "Špatný trade", "Bez wardu", "Přesila", "Chycený sám", "Fight o objektiv", "Dive pod věž",
        "Hned po návratu", "Nepoužitý Flash", "Stejný soupeř", "Goldy v kapse", "Jiné"]
ARAM = ["Přesila", "Hned po návratu", "Nepoužitý Flash", "Stejný soupeř", "Špatný trade", "Chycený sám", "Dive pod věž", "Jiné"]


def tags(mode: str | None) -> list[str]:
    return ARAM if mode in core.ARAM else RIFT


def _down(log, at=-2.0) -> int | None:
    """Kolik jich bylo mrtvých těsně před tvou smrtí. None, když se to neví."""
    past = [dead for t, dead in log or [] if t <= at]
    return len(past[-1]) if past else None


def spell_facts(d: dict, seen: list[dict] | None) -> tuple[bool, list[str]]:
    """(zůstal ti Flash nepoužitý?, věty o tvých spellech). `seen` je čtení ikon D a F z klipu."""
    unused, facts = False, []
    for i, one in enumerate(seen or []):
        saved = (d.get("spells") or [])[i:i + 1]
        flash = FLASH in saved[0]["key"] if saved else one["flash"]
        name = "Flash" if flash else saved[0]["name"] if saved else t("Spell na {0}", "DF"[i])
        state = spells.verdict(one["states"])
        if state == "nepouzity":
            unused = unused or flash
            facts.append(t("{0}: volný, nepoužil jsi ho.", name))
        elif state == "zakazany":
            facts.append(t("{0}: volný, ale nešel použít (třeba kvůli stunu).", name))
        elif state == "pouzity":
            ago = one["states"][::-1].index(spells.READY)  # stav se čte jednou za sekundu
            facts.append(t("{0}: použil jsi ho asi {1} s před smrtí.", name, ago))
        elif state == "odpocet":
            facts.append(t("{0}: ještě se nabíjel.", name))
    return unused, facts


def _one(d: dict, earlier: list[dict], aram: bool, before: dict | None, jungler: str | None, gold_from: float, unused: bool) -> list[tuple[str, str]]:
    """Všechno, co o smrti platí, od nejsilnějšího důvodu."""
    out = []
    if d["killer"] == TOWER:
        out.append(("Dive pod věž", t("Poslední ránu ti dala věž nebo minioni.")))
    alive_for, gap = d.get("alive_for"), d["time"] - earlier[-1]["time"] if earlier else None
    if alive_for is not None:
        if alive_for <= SOON:
            out.append(("Hned po návratu", t("Umřel jsi {0} s po návratu do hry.", round(alive_for))))
    elif gap is not None and gap <= SOON_GAP:
        out.append(("Hned po návratu", t("Umřel jsi {0} s po předchozí smrti.", round(gap))))
    ours, theirs = _down(d.get("ally_log")), _down(d.get("dead_log"))
    if ours is not None and theirs is not None:
        ours, theirs = 1 + d["allies"] - ours, d["enemies"] - theirs
        if theirs - ours >= 2:
            out.append(("Přesila", t("Naživu vás bylo {0}, soupeřů {1}.", ours, theirs)))
    group = [d["killer"], *d["assists"]]
    if jungler in group and d["time"] < LANE_END:
        out.append(("Gank", t("Byl u toho jejich jungler {0}.", jungler)))
    if unused:
        out.append(("Nepoužitý Flash", None))  # větu o něm přidá spell_facts
    if not d["assists"] and d["killer"] != TOWER:
        out.append(("Špatný trade", t("Souboj jeden na jednoho, {0} bez cizí pomoci.", d["killer"])))
    if not aram and d.get("gold", 0) >= gold_from:
        out.append(("Goldy v kapse", t("Měl jsi u sebe {0} neutracených goldů.", round(d["gold"]))))
    same = 1 + sum(e["killer"] == d["killer"] for e in earlier)
    if same >= 3 and d["killer"] != TOWER:
        out.append(("Stejný soupeř", t("{0} už {1}× v téhle hře.", d["killer"], same)))
    if not aram and before and before["alive"] - before["seen"] >= 3:
        out.append(("Bez wardu", t("Soupeři, kteří nebyli vidět na mapě: {0} z {1}.", before["alive"] - before["seen"], before["alive"])))
    if len(group) >= (4 if aram else 3) and "Přesila" not in [tag for tag, _ in out]:
        out.append(("Přesila", t("Zabíjeli tě {0} soupeři najednou.", len(group)) if len(group) < 5 else t("Zabíjelo tě všech 5 soupeřů najednou.")))
    return out


def suggest(deaths: list[dict], mode: str | None, before: dict | None = None, game: dict | None = None,
            gold_from: float = 1500, seen: dict | None = None) -> dict[float, dict]:
    """Čas smrti → {"tag": navržený důvod nebo None, "facts": věty, "flash": zůstal nepoužitý?}.

    `before`: čas smrti → kolik soupeřů bylo vidět, `seen`: čas smrti → čtení tvých spellů.
    """
    aram, jungler = mode in core.ARAM, None
    if game and not aram and len(game.get("enemies") or []) == 5 and game["role"] in core.ROLE_ORDER and game["role"] != "JUNGLE":
        jungler = game["enemies"][core.ROLE_ORDER.index("JUNGLE")]  # soupeři se ukládají v pořadí z tabulky
    # Flash poznám jen volný. Když je na D nebo F v jedné smrti, je tam celou hru.
    flash = [any(s and s[i]["flash"] for s in (seen or {}).values()) for i in (0, 1)]
    seen = {t: [{**one, "flash": f} for one, f in zip(s, flash)] for t, s in (seen or {}).items() if s}
    deaths, out = sorted(deaths, key=lambda d: d["time"]), {}
    for i, d in enumerate(deaths):
        unused, own = spell_facts(d, seen.get(d["time"]))
        found = _one(d, deaths[:i], aram, (before or {}).get(d["time"]), jungler, gold_from, unused)
        out[d["time"]] = {"tag": found[0][0] if found else None, "facts": [text for _, text in found if text] + own,
                          "flash": unused}
    return out
