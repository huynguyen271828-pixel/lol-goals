"""Čeština a angličtina. Texty jsou v kódu česky, anglické znění k nim je v en.json.

Uložené záznamy (důvody smrtí, „věž nebo minioni“) zůstávají česky, překládají se až při zobrazení.
"""
from __future__ import annotations

import ctypes
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LANGUAGES = ("auto", "cs", "en")
_words: dict[str, str] = {}
_table: dict[str, str] | None = None


def table() -> dict[str, str]:
    global _table
    if _table is None:
        _table = json.loads((HERE / "en.json").read_text(encoding="utf-8"))
    return _table


def system() -> str:
    """Jazyk Windows: česky pro češtinu a slovenštinu, jinak anglicky."""
    return "cs" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF in (0x05, 0x1B) else "en"


def use(language: str):
    """Přepne celý proces. Dokud se nezavolá, je všechno česky."""
    global _words
    _words = table() if (language if language in ("cs", "en") else system()) == "en" else {}


def words() -> dict[str, str] | None:
    """Slovník pro stránky, v češtině nic."""
    return _words or None


def t(text: str, *values) -> str:
    """t("Umřel jsi {0} s po návratu do hry.", 12)"""
    found = _words.get(text, text)
    return found.format(*values) if values else found


def dec(x: float) -> str:
    """7,4 nebo 7.4"""
    return f"{x:.1f}" if _words else f"{x:.1f}".replace(".", ",")


def thousands(n: float) -> str:
    return f"{n:,.0f}" if _words else f"{n:,.0f}".replace(",", " ")


def percent(x: float) -> str:
    """Podíl 0 až 1 jako 45 % nebo 45%"""
    return f"{x * 100:.0f}" + ("%" if _words else " %")
