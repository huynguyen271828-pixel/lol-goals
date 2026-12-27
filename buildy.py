"""Nejčastější buildy pro championa, za kterého hraješ. Statistiky zveřejňuje OP.GG, posílá se jen champion, režim a pozice.

Jsou to obecná čísla známá už před hrou: nijak nereagují na to, co se v zápase děje. Win rate se schválně neukazuje,
u augmentů a Areny to pravidla Riotu zakazují a u itemů by sváděl k jediné „správné“ volbě.
"""
from __future__ import annotations

import ast
import json
import logging
import re
import threading
import time
import urllib.request
from pathlib import Path

import core

URL = "https://mcp-api.op.gg/mcp"
FRESH = 86400  # po dni se podívat po novějších číslech
RETRY = 60
MODES = {"CLASSIC": "ranked", "SWIFTPLAY": "ranked", "PRACTICETOOL": "ranked", "ARAM": "aram", "KIWI": "aram"}
POSITIONS = {"TOP": "top", "JUNGLE": "jungle", "MIDDLE": "mid", "BOTTOM": "adc", "UTILITY": "support"}
ENOUGH = 200  # z méně her se pořadí itemů ani volby neberou
VERSION = 2  # podoba uložených buildů, se změnou se stáhnou znovu
# Itemy, které se v obchodě koupí pod jiným číslem a promění se až nastackováním
BOUGHT_AS = {3040: (3003, "Archangel's Staff"), 3042: (3004, "Manamune"), 3121: (3119, "Winter's Approach")}
TEAR = 3070
_ITEMS = "{ids[],ids_names[],pick_rate,play}"
FIELDS = [f"data.{k}.{_ITEMS}" for k in ("boots", "core_items", "starter_items", "last_items[]", "fourth_items[]", "fifth_items[]", "sixth_items[]")] + [
    "data.skill_masteries.ids[]", "data.summary.positions[].name", "data.summary.positions[].stats.role_rate"]


def parse(text: str) -> dict:
    """OP.GG posílá „class X: pole,pole“ a pod tím X(hodnota, …). Text se jen čte, nic z něj se nespouští."""
    names = {m[1]: m[2].split(",") for m in re.finditer(r"^class (\w+): (\S+)$", text, re.M)}

    def value(node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.List):
            return [value(x) for x in node.elts]
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            return dict(zip(names[node.func.id], map(value, node.args)))
        if isinstance(node, ast.Name):
            return {"true": True, "false": False}.get(node.id)
        raise ValueError(f"nečekaná hodnota {type(node).__name__}")

    try:
        return value(ast.parse(text.strip().rsplit("\n", 1)[-1], mode="eval").body)
    except (SyntaxError, RecursionError, KeyError) as e:
        raise ValueError(f"nečitelná odpověď: {e!r}") from e


def ask(champion: str, mode: str, position: str) -> dict:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "lol_get_champion_analysis",
        "arguments": {"champion": champion, "game_mode": mode, "position": position, "desired_output_fields": FIELDS}}}).encode()
    request = urllib.request.Request(URL, body, {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(request, timeout=15) as r:
        answer = json.loads(r.read(500_000))
    if "result" not in answer or answer["result"].get("isError"):
        raise ValueError(f"OP.GG: {str(answer.get('error') or answer.get('result'))[:200]}")
    return parse(answer["result"]["content"][0]["text"]).get("data") or {}


def _items(row: dict | None) -> list[dict]:
    """Itemy z jednoho řádku statistik."""
    row = row or {}
    out = []
    for n, name in zip(row.get("ids") or [], row.get("ids_names") or []):
        n, name = BOUGHT_AS.get(n, (n, name))
        out.append({"id": int(n), "name": str(name), "share": round(100 * (row.get("pick_rate") or 0))})
    return out


def _distinct(items: list[dict], skip=()) -> list[dict]:
    seen, out = set(skip), []
    for i in items:
        if i["id"] not in seen:
            seen.add(i["id"])
            out.append(i)
    return out


def digest(data: dict) -> dict | None:
    """Ze statistik udělá: začátek, boty, základ a z čeho vybírat potom, od nejčastějšího. None, když je her málo."""
    boots = data.get("boots") or {}
    if (boots.get("play") or 0) < ENOUGH:
        return None
    many = lambda key: [i for row in data.get(key) or [] if (row.get("play") or 0) >= ENOUGH for i in _items(row)]
    whole = data.get("core_items") or {}
    ordered = (whole.get("play") or 0) >= ENOUGH
    # V ARAMu je stejných celých trojic jen pár desítek, tak se berou nejčastější jednotlivé itemy
    base = _distinct(_items(whole) if ordered else many("last_items")[:3])
    if any(i["id"] in [n for n, _ in BOUGHT_AS.values()] for i in base):
        base = [i for i in base if i["id"] != TEAR]
    if not base:
        return None
    shoes = _items(boots)
    later = _distinct(many("fourth_items") + many("last_items") + many("fifth_items") + many("sixth_items"), [i["id"] for i in base + shoes])
    skills = [str(s) for s in (data.get("skill_masteries") or {}).get("ids") or []]
    return {"start": _items(data.get("starter_items")), "boots": shoes, "core": base, "ordered": ordered,
            "later": later, "skills": skills}


def main_position(data: dict) -> str | None:
    rows = (data.get("summary") or {}).get("positions") or []
    best = max(rows, key=lambda p: (p.get("stats") or {}).get("role_rate") or 0, default=None)
    name = str(best["name"]).lower() if best else None
    return name if name in POSITIONS.values() else None


def download(champion: str, mode: str, position: str | None, ask=ask) -> dict | None:
    """Bez pozice (Practice Tool), nebo když se tam champion skoro nehraje, platí jeho hlavní pozice."""
    data = ask(champion, mode, position or "mid")
    build = digest(data) if position or mode == "aram" else None
    if mode == "aram":
        return build and {**build, "position": None}
    if build is None and (home := main_position(data)):
        position, build = home, digest(ask(champion, mode, home))
    return build and {**build, "position": position}


def name_for(key: str) -> str:
    """MissFortune → MISS_FORTUNE"""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", key).upper()


class Builds:
    """Buildy na disku i v paměti. Stahuje na pozadí, takže hru ani okno nikdy nezdrží."""

    def __init__(self, path: Path | None, get=download):
        self.path, self.fetch = path, get
        saved = core._read_json(path, {}) if path else {}
        self.saved: dict[str, dict] = {k: v for k, v in saved.items() if v.get("verze") == VERSION}
        self.tried: dict[str, float] = {}
        self.running: set[str] = set()
        self.lock = threading.Lock()

    def load(self, slot: str, champion: str, mode: str, position: str | None):
        try:
            build = self.fetch(champion, mode, position)
            with self.lock:
                self.saved[slot] = {"kdy": round(time.time()), "verze": VERSION, "build": build}
                if self.path:
                    core._write_json(self.path, self.saved)
        except Exception as e:  # cizí služba může vrátit cokoli, hra kvůli tomu nesmí spadnout
            logging.warning("Build pro %s se nestáhl: %s", champion, e)
        finally:
            self.tried[slot] = time.time()
            self.running.discard(slot)

    def of(self, st: core.Stats) -> dict | None:
        """{"state": "ready" | "loading" | "none" | "offline", …}. None v režimech, pro které statistiky nejsou."""
        mode, key = MODES.get(st.mode), (st.player.get("rawChampionName") or "").rsplit("_", 1)[-1]
        if not mode or not key:
            return None
        champion, position = name_for(key), None if mode == "aram" else POSITIONS.get(st.player.get("position") or "")
        slot = f"{mode}/{position or '-'}/{champion}"
        have, now = self.saved.get(slot), time.time()
        if (not have or now - have["kdy"] > FRESH) and slot not in self.running and now - self.tried.get(slot, 0) > RETRY:
            self.running.add(slot)
            threading.Thread(target=self.load, args=(slot, champion, mode, position), daemon=True).start()
        if have:
            return {"state": "ready", "mode": mode, "asked": position, **have["build"]} if have["build"] else {"state": "none"}
        return {"state": "loading" if slot in self.running else "offline"}
