"""Na kterém monitoru běží League a kam vedle něj dát overlay a okno aplikace."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

GAME = ("RiotWindowClass", "League of Legends (TM) Client")
CLIENT = ("RCLIENT", "League of Legends")

user32 = ctypes.WinDLL("user32")
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_ENUM_MONITORS = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)


class _Info(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


user32.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), _ENUM_MONITORS, wintypes.LPARAM]
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_Info)]
user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.mouse_event.argtypes = [wintypes.DWORD] * 4 + [ctypes.c_size_t]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
for _f in (user32.IsWindowVisible, user32.IsIconic, user32.IsZoomed):
    _f.argtypes = [wintypes.HWND]


@dataclass(frozen=True)
class Monitor:
    left: int
    top: int
    right: int
    bottom: int
    primary: bool = False

    def overlap(self, box) -> int:
        w = min(self.right, box[2]) - max(self.left, box[0])
        h = min(self.bottom, box[3]) - max(self.top, box[1])
        return max(0, w) * max(0, h)


def monitors() -> list[Monitor]:
    """Pracovní plochy monitorů, tedy bez hlavního panelu."""
    out = []

    def add(handle, *_):
        info = _Info(cbSize=ctypes.sizeof(_Info))
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            r = info.rcWork
            out.append(Monitor(r.left, r.top, r.right, r.bottom, bool(info.dwFlags & 1)))
        return True
    user32.EnumDisplayMonitors(None, None, _ENUM_MONITORS(add), 0)
    return out


def rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def windows(kind: str, title) -> list[int]:
    """Viditelná neminimalizovaná okna dané třídy, kterým sedí název."""
    out = []

    def look(hwnd, _):
        name, cls = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(80)
        if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            user32.GetClassNameW(hwnd, cls, 80)
            if cls.value == kind:
                user32.GetWindowTextW(hwnd, name, 200)
                if title(name.value):
                    out.append(hwnd)
        return True
    user32.EnumWindows(_ENUM(look), 0)
    return out


def game() -> tuple[int, int, int, int] | None:
    """Kde je okno rozehrané hry."""
    boxes = [rect(h) for h in windows(GAME[0], lambda t: t == GAME[1])]
    return next((b for b in boxes if b[2] - b[0] > 300), None)


def league() -> tuple[int, int, int, int] | None:
    """Kde je hra. Když ještě neběží, tak kde je klient."""
    boxes = [rect(h) for h in windows(CLIENT[0], lambda t: t == CLIENT[1])]
    return game() or next((b for b in boxes if b[2] - b[0] > 300), None)


def playing() -> bool:
    """Hraješ právě teď, tedy je okno hry v popředí?"""
    return user32.GetForegroundWindow() in windows(GAME[0], lambda t: t == GAME[1])


def focus_game(ours: int | None) -> bool:
    """Přepne z našeho okna zpátky do hry. Když je v popředí cokoli jiného, nedělá nic."""
    game_hwnd = next(iter(windows(GAME[0], lambda t: t == GAME[1])), None)
    if not game_hwnd or not ours or user32.GetForegroundWindow() != ours:
        return False
    # Okno v popředí smí měnit jen ten, od koho přišel poslední vstup. Stačí prázdná událost myši: nic nestiskne
    # ani neposune a hra ji nedostane, protože v popředí je v tu chvíli naše okno.
    user32.mouse_event(0, 0, 0, 0, 0)
    return bool(user32.SetForegroundWindow(game_hwnd))


def host(box, screens: list[Monitor]) -> Monitor | None:
    """Monitor, na kterém je většina okna."""
    best = max(screens, key=lambda m: m.overlap(box), default=None)
    return best if best and best.overlap(box) else None


def other(busy: Monitor, screens: list[Monitor]) -> Monitor | None:
    """Volný monitor: hlavní, jinak první vpravo od hry, jinak nejbližší vlevo."""
    rest = [m for m in screens if m != busy]
    return min(rest, key=lambda m: (not m.primary, m.left < busy.left, abs(m.left - busy.left)), default=None)


def moved(box, league_box, screens: list[Monitor]) -> tuple[int, int, int, int] | None:
    """Nové místo pro okno (x, y, šířka, výška), když překáží na monitoru s League. Jinak None."""
    busy = host(league_box, screens)
    if busy is None or host(box, screens) != busy:
        return None
    to = other(busy, screens)
    if to is None:  # jediný monitor
        return None
    w, h = min(box[2] - box[0], to.right - to.left), min(box[3] - box[1], to.bottom - to.top)
    x = min(max(to.left + box[0] - busy.left, to.left), to.right - w)
    y = min(max(to.top + box[1] - busy.top, to.top), to.bottom - h)
    return x, y, w, h


def filled(box, league_box, screens: list[Monitor]) -> tuple[int, int, int, int] | None:
    """Celá plocha monitoru vedle hry: ten, kde okno už je, jinak volný. None, když je monitor jen jeden."""
    busy, here = host(league_box, screens), host(box, screens)
    to = here if here and here != busy else other(busy, screens) if busy else None
    if to is None:
        return None
    edge = 7  # Windows počítají do okna i neviditelný okraj
    return to.left - edge, to.top, to.right - to.left + 2 * edge, to.bottom - to.top + edge


def start_place(league_box, screens: list[Monitor], size=(1240, 880)) -> tuple[int, int, int, int] | None:
    """Kam otevřít nové okno: vedle League. Když neběží, tak vedle hlavního monitoru, protože tam se hraje."""
    busy = (host(league_box, screens) if league_box else None) or next((m for m in screens if m.primary), None)
    to = other(busy, screens) if busy else None
    if to is None:
        return None
    w, h = min(size[0], to.right - to.left), min(size[1], to.bottom - to.top)
    return to.left + (to.right - to.left - w) // 2, to.top + (to.bottom - to.top - h) // 2, w, h


def move_window(hwnd: int, place):
    """Přesune cizí okno, ale nevezme přitom hře fokus."""
    zoomed = user32.IsZoomed(hwnd)
    if zoomed:
        user32.ShowWindow(hwnd, 4)  # obnovit bez aktivace
    user32.SetWindowPos(hwnd, None, *place, 0x4 | 0x10)
    if zoomed and not windows(*GAME[:1], lambda t: t == GAME[1]):  # maximalizace bere fokus, během hry ne
        user32.ShowWindow(hwnd, 3)


class Keeper:
    """Uhne jednou, když se League objeví na stejném monitoru. Když okno potom přetáhneš zpátky, nechá ho být."""

    def __init__(self):
        self.done = None

    def step(self, league_box, box, who=None, screens=None, fill=False) -> tuple[int, int, int, int] | None:
        if league_box is None:
            return None
        screens = screens or monitors()
        key = (host(league_box, screens), who)
        if key[0] is None or key == self.done:
            return None
        self.done = key
        return (filled if fill else moved)(box, league_box, screens)
