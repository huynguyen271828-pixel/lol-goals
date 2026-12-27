"""Hlídač: běží na pozadí od přihlášení do Windows a po zapnutí League otevře okno LoL cíle.
Když ho mezitím zavřeš, otevře ho znovu se začátkem hry.

Jen se jednou za pár sekund podívá, jestli mezi procesy je LeagueClient.exe. Riot Client nestačí, ten startuje s Windows.
Zapíná a vypíná se v Nastavení, po vypnutí sám skončí.
"""
from __future__ import annotations

import ctypes
import logging
import socket
import subprocess
import sys
import time
import winreg
from ctypes import wintypes
from pathlib import Path

import core

HERE = Path(__file__).resolve().parent
LEAGUE, GAME = "leagueclient.exe", "league of legends.exe"
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "LoL cile"
EVERY = 3
GONE = 4  # tolikrát po sobě musí klient chybět, aby se další start bral jako nový (kvůli restartu klienta)

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class Entry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]


def find_pid(name: str) -> int | None:
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)
    if snap == wintypes.HANDLE(-1).value:
        return None
    try:
        entry = Entry(dwSize=ctypes.sizeof(Entry))
        more = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while more:
            if entry.szExeFile.lower() == name:
                return entry.th32ProcessID
            more = kernel32.Process32NextW(snap, ctypes.byref(entry))
        return None
    finally:
        kernel32.CloseHandle(snap)


def league_runs(name: str = LEAGUE) -> bool:
    return find_pid(name) is not None


class Watch:
    """Z řady „běží / neběží“ pozná nové zapnutí League."""

    def __init__(self):
        self.open, self.missing = False, 0

    def step(self, running: bool) -> bool:
        if running:
            started, self.open, self.missing = not self.open, True, 0
            return started
        self.missing += 1
        if self.missing >= GONE:
            self.open = False
        return False


def app_runs(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def command() -> list[str]:
    return [str(Path(sys.executable).with_name("pythonw.exe")), str(HERE / "hlidac.py")]


def sync(on: bool):
    """Srovná spouštění s Windows a běžícího hlídače s nastavením. Zavolat ji jde opakovaně."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command()))
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass
    if on:  # druhá kopie hned skončí; vypnutého hlídače ukončí změna v configu
        subprocess.Popen(command(), cwd=HERE)


def main():
    logging.basicConfig(filename=HERE / "overlay.log", level=logging.WARNING, encoding="utf-8",
                        format="%(asctime)s %(message)s")
    mutex = kernel32.CreateMutexW(None, False, "lol-cile-hlidac")  # drží se po celý běh
    if not mutex or ctypes.get_last_error() == 183:
        return
    client, game = Watch(), Watch()
    while True:
        try:
            cfg = core.load_config(HERE / "config.json")
            if not cfg["otevrit_s_lolkem"]:
                return
            opened, started = client.step(league_runs()), game.step(league_runs(GAME))
            # Běžící appka si začátku hry všimne sama. Pouštět ji znovu by vzalo hře klávesnici.
            if opened or started and not app_runs(cfg["port"]):
                subprocess.Popen([command()[0], str(HERE / "app.py")], cwd=HERE)
        except Exception:
            logging.exception("Hlídač")
        time.sleep(EVERY)


if __name__ == "__main__":
    main()
