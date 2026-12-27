"""Po zápase přečte minimapu z klipů a uloží rozbor smrtí do rozbor.json.

Stránku z něj dělá web.py. Ručně znovu: python report.py rozbory/2026-12-23_1530_Ahri
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import core
import minimap
import spells

HERE = Path(__file__).resolve().parent
LOOKBACK = 8  # kolik sekund před smrtí se počítá, kdo byl vidět
VERSION = 2  # po změně toho, co se z klipů čte, se starší rozbory udělají znovu
NO_WINDOW = 0x08000000
# Každý ffmpeg musí mít stdin=DEVNULL. Jinak zdědí rouru z app.py a navždy se na ní zasekne.


def probe(ffmpeg: str, clip: Path) -> tuple[int, int, float]:
    err = subprocess.run([ffmpeg, "-hide_banner", "-i", str(clip)], capture_output=True, stdin=subprocess.DEVNULL,
                         creationflags=NO_WINDOW).stderr.decode(errors="replace")
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err).groups()
    w, v = re.search(r"Video:.*?[ ,](\d{3,5})x(\d{3,5})", err).groups()
    return int(w), int(v), int(h) * 3600 + int(m) * 60 + float(s)


def analyse(ffmpeg: str, session: Path, death: dict, cfg: dict) -> dict:
    clip = session / death["clip"]
    w, h, duration = probe(ffmpeg, clip)
    side = round(h * cfg["velikost"])
    x, y = 0 if cfg["vlevo"] else w - side, h - side
    size = min(side, 300)
    raw = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(clip), "-vf", f"fps=1:start_time=0:round=up,crop={side}:{side}:{x}:{y},scale={size}:{size}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, stdin=subprocess.DEVNULL, check=True, creationflags=NO_WINDOW).stdout
    step = size * size * 3
    death_at = duration - death["end_after_death"]
    frames, last = [], b""
    for i in range(len(raw) // step):
        if i > death_at + 0.5:
            break
        last = raw[i * step:(i + 1) * step]
        spots = minimap.find_enemies(last, size)
        rel = i - death_at
        past = [dead for t, dead in death["dead_log"] if t <= rel + 0.5]
        dead = past[-1] if past else death["dead_log"][0][1] if death["dead_log"] else []
        alive = death["enemies"] - len(dead)
        frames.append({"t": i, "alive": alive, "seen": min(len(spots), alive),
                       "spots": [[round(v / size, 4) for v in s] for s in spots]})
    before = min(frames, key=lambda f: abs(f["t"] - (death_at - LOOKBACK)), default=None)
    return {"time": death["time"], "killer": death["killer"], "assists": death["assists"], "clip": death["clip"],
            "death_at": round(death_at, 2), "map": [x, y, side], "frames": frames,
            "spells": spells.read(ffmpeg, clip, w, h, death_at),
            "auto_pos": minimap.find_camera(last, size) if last else None,
            "before": before and {"t": before["t"], "seen": before["seen"], "alive": before["alive"]}}


def build(session: Path, ffmpeg: str | None = None, config: Path = HERE / "config.json") -> Path:
    ffmpeg = ffmpeg or shutil.which("ffmpeg")
    cfg = core.load_config(config)["minimapa"]
    meta = json.loads((session / "smrti.json").read_text(encoding="utf-8"))
    data = {"champion": meta["champion"], "start": meta["start"], "lookback": LOOKBACK, "verze": VERSION, "minimapa": cfg,
            "deaths": [analyse(ffmpeg, session, d, cfg) for d in meta["deaths"]]}
    if data["deaths"]:  # obrázek minimapy jako podklad pro mapu smrtí
        d = data["deaths"][0]
        x, y, side = d["map"]
        subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", str(max(0, d["death_at"] - 0.2)), "-i", str(session / d["clip"]),
                        "-vf", f"crop={side}:{side}:{x}:{y},scale=400:400", "-frames:v", "1", "-q:v", "4",
                        str(session / "mapa.jpg")], capture_output=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    out = session / "rozbor.json"
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out)
    return out


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
