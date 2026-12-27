"""Po hře přečte z klipu smrti, jestli jsi měl volné svoje summoner spelly (ikony D a F dole uprostřed).

Čte jen tvoji lištu a jen z uložených klipů, nikdy ne během hry. Kde si obrázkem není jisté, vrátí None.
"""
from __future__ import annotations

import subprocess

NO_WINDOW = 0x08000000
W, H = 100, 52  # výřez kolem obou ikon v okně vysokém 992 px, jinak přepočtený
SLOTS = (28, 75)  # střed ikony D a F ve výřezu
FLASH = (135, 130, 59)  # průměrná barva volného Flashe
READY, COOLDOWN, BLOCKED = "volny", "odpocet", "nejde"
LAST = 3  # kolik posledních sekund rozhoduje


def crop(w: int, h: int) -> str:
    k = h / 992
    return f"crop={round(W * k)}:{round(H * k)}:{round(w / 2 + 32 * k)}:{round(h - 126 * k)},scale={W}:{H}"


def slot(rgb: bytes, cx: int) -> tuple[str | None, bool]:
    """(stav, je to Flash?) jedné ikony. Volná má zlatý rámeček, odpočítávaná bílé číslo na tmavém, zakázaná červený kříž."""
    def px(x, y):
        i = 3 * (y * W + x)
        return rgb[i:i + 3]

    def gold(p):
        return p[0] > 140 and p[0] > p[1] * 1.05 and p[1] > p[2] * 1.25

    cy = H // 2
    frame = sum(any(gold(px(cx + k, cy - 19 + d)) for d in (-1, 0, 1)) for k in range(-16, 17)) / 33
    icon = [px(x, y) for x in range(cx - 16, cx + 17) for y in range(cy - 15, cy + 16)]
    mean = [sum(p[i] for p in icon) / len(icon) for i in range(3)]
    middle = [px(x, y) for x in range(cx - 12, cx + 13) for y in range(cy - 9, cy + 10)]
    white = sum(min(p) > 215 for p in middle) / len(middle)
    red = sum(p[0] > 150 and p[1] < 70 and p[2] < 70 for p in middle) / len(middle)
    if frame > 0.8 or sum(mean) > 300:
        return READY, all(abs(a - b) < 10 for a, b in zip(mean, FLASH))
    if red > 0.12:
        return BLOCKED, False
    return (COOLDOWN, False) if 0.03 < white < 0.25 else (None, False)


def read(ffmpeg: str, clip, w: int, h: int, death_at: float) -> list[dict]:
    """Pro D a F stav po sekundách až do smrti."""
    raw = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(clip), "-vf", f"fps=1:start_time=0:round=up,{crop(w, h)}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, stdin=subprocess.DEVNULL, check=True,
        creationflags=NO_WINDOW).stdout
    step, out = W * H * 3, [{"states": [], "flash": False} for _ in SLOTS]
    for i in range(len(raw) // step):
        if i > death_at - 0.3:  # po smrti jsou ikony zakázané vždycky
            break
        for one, cx in zip(out, SLOTS):
            state, flash = slot(raw[i * step:(i + 1) * step], cx)
            one["states"].append(state)
            one["flash"] = one["flash"] or flash
    return out


def verdict(states: list[str | None]) -> str | None:
    """"nepouzity" = na konci šel použít, "zakazany" = byl volný, ale nešel, "pouzity" = padl v klipu, "odpocet", None = nevím."""
    end = states[-LAST:]
    if len(end) < LAST or None in end:
        return None
    if COOLDOWN not in end:
        return "nepouzity" if READY in end else "zakazany"
    if end[-1] != COOLDOWN:
        return None  # doběhl až těsně před smrtí
    return "pouzity" if READY in states else "odpocet"
