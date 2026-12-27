"""Ceny a recepty itemů z veřejného ceníku Riotu (Data Dragon). Hra sama posílá jen cenu posledního složení."""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
from pathlib import Path

import core

CDN = "https://ddragon.leagueoflegends.com"
FRESH = 86400  # jednou za den se podívat po novém patchi


def _get(url: str):
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read())


def download() -> dict[str, dict]:
    version = _get(f"{CDN}/api/versions.json")[0]
    items = _get(f"{CDN}/cdn/{version}/data/en_US/item.json")["data"]
    return {k: {"cena": v["gold"]["total"], "jmeno": v["name"], "z": v.get("from") or [], "dal": bool(v.get("into")), "druh": v.get("tags") or []}
            for k, v in items.items()}


class Prices:
    def __init__(self, path: Path | None, table: dict[str, int] | None = None):
        self.path = path
        saved = core._read_json(path, {}) if path else {}
        self.items: dict[str, dict] = saved.get("itemy", {})
        self.table: dict[str, int] = table or self._totals() or saved.get("ceny", {})
        self.at = saved.get("kdy", 0) if self.items else 0  # ceník ze starší verze recepty nemá

    def _totals(self) -> dict[str, int]:
        return {k: v["cena"] for k, v in self.items.items()}

    def refresh(self, get=download, retry=60):
        """Běží na pozadí. Bez internetu zůstane poslední uložený ceník a zkusí to znovu."""
        while time.time() - self.at > FRESH:
            try:
                self.items = get()
                self.table = self._totals()
                self.at = time.time()
                core._write_json(self.path, {"kdy": round(self.at), "itemy": self.items})
            except (OSError, ValueError, KeyError, IndexError) as e:
                logging.warning("Ceník itemů se nestáhl: %s", e)
                time.sleep(retry)

    def start(self):
        threading.Thread(target=self.refresh, daemon=True).start()
        return self

    def of(self, item: dict) -> int:
        """Celková cena itemu. Itemy z dočasných režimů mívají před běžným číslem předponu (22 3031 → 3031)."""
        number = int(item["itemID"])
        for key in (number, number % 10000):
            if str(key) in self.table:
                return self.table[str(key)] * int(item.get("count", 1))
        return int(item.get("price", 0)) * int(item.get("count", 1))
